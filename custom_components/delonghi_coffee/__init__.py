"""De'Longhi Coffee (Coffee Lounge / Daedalus) integration for Home Assistant.

Communication model:
    Gigya login once -> sessionToken + sessionSecret (password discarded)
        -> accounts.getJWT (90-day JWT rotation, no stored password)
        -> AWS REST GET /devices (Bearer JWT + source header)
        -> persistent AWS IoT Core MQTT5 push connection (awscrt)
        -> MachineStatus / MachineCapabilities / MachineSettings /
           BrewingStatisticsTotals shadows
"""

from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import threading
import time
from typing import Any
import uuid

import voluptuous as vol

from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval

from .api import DeLonghiAPI, DeLonghiApiError, DeLonghiAuthError, extract_owned_devices
from .ble_pairing import DeLonghiBleProvisioner, async_aws_confirm_pairing
from .gigya_auth import jwt_expiry
from .const import (
    COMMAND_EXPIRY_SECONDS,
    COMMAND_RESPONSE_TIMEOUT_SECONDS,
    CONF_ENABLE_STATISTICS,
    CONF_JWT,
    CONF_LAN_CERT_SHA256,
    CONF_MACHINE_NAME,
    CONF_MODEL,
    CONF_POOL,
    CONF_SERIAL_NUMBER,
    CONF_SESSION_SECRET,
    CONF_SESSION_TOKEN,
    CONF_WATER_PULSES_PER_LITER,
    DEFAULT_BREW_PROFILE_ID,
    DEFAULT_ENABLE_STATISTICS,
    DEFAULT_GIGYA_POOL,
    DOMAIN,
    MQTT_AUTHORIZER,
    MQTT_CLIENT_ID_PREFIX,
    MQTT_CONNECT_TIMEOUT_SECONDS,
    MQTT_ENDPOINT,
    MQTT_KEEPALIVE_SECONDS,
    MQTT_RECONNECT_INITIAL_SECONDS,
    MQTT_RECONNECT_MAX_SECONDS,
    MQTT_SUBSCRIBE_TIMEOUT_SECONDS,
    PLATFORMS,
    SERVICE_BREW,
    SERVICE_STOP_BREW,
    SHADOW_BREWING_STATISTICS,
    SHADOW_DRINK_VISIBILITY,
    SHADOW_MACHINE_CAPABILITIES,
    SHADOW_MACHINE_SETTINGS,
    SHADOW_MACHINE_STATUS,
    SIGNAL_UPDATE,
    STATISTICS_REFRESH_SECONDS,
    TURN_OFF,
    TURN_ON,
)
from .lan import (
    Lan2LanClient,
    LanAuthRejectedError,
    LanCommandRejectedError,
    LanConnectionError,
    LanProtocolError,
    LanUncertainOutcomeError,
    async_send_lan_command,
    build_beverage_request_frame,
    build_machine_ui_frame,
    generate_request_id,
    parse_beverage_request_response,
    parse_machine_ui_response,
    validate_lan_host,
)
from .redact import get_logger, mask_serial
from .statistics import (
    build_beverage_parameters,
    get_recipe_spec,
    parse_brewing_statistics,
    parse_drink_visibility,
    resolve_recipe_id,
    validate_brew_preconditions,
)

_LOGGER = get_logger(__name__)

__all__ = [
    "CONFIG_SCHEMA",
    "DOMAIN",
    "DeLonghiAPI",
    "DeLonghiApiError",
    "DeLonghiAuthError",
    "DeLonghiMqttClient",
    "async_setup",
    "async_setup_entry",
    "async_unload_entry",
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def _deep_merge(base: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge `update` into `base`, returning new dicts without mutating inputs.

    Follows AWS IoT Shadow semantics: a `None` value in `update` deletes the key.
    """
    merged: dict[str, Any] = dict(base) if isinstance(base, dict) else {}
    for key, value in update.items():
        if value is None:
            merged.pop(key, None)
            continue
        existing = merged.get(key)
        if isinstance(existing, dict) and isinstance(value, dict):
            merged[key] = _deep_merge(existing, value)
        else:
            merged[key] = value
    return merged


class DeLonghiMqttClient:
    """Persistent awscrt MQTT5 client with shared CRT resources and backoff."""

    _AUTO_RECONNECT_MAX_FAILURES = 3
    _LONG_DISCONNECT_SECONDS = 300.0

    def __init__(
        self,
        hass: HomeAssistant,
        api: DeLonghiAPI,
        machine_name: str,
        *,
        serial_number: str | None = None,
        model: str | None = None,
        enable_statistics: bool = DEFAULT_ENABLE_STATISTICS,
        on_auth_failed: Any = None,
        lan_cert_sha256: str | None = None,
        config_entry: ConfigEntry | None = None,
    ) -> None:
        self.hass = hass
        self.api = api
        self.machine_name = machine_name
        self.serial_number = serial_number
        self.model = model
        self.enable_statistics = enable_statistics
        self._on_auth_failed = on_auth_failed
        self._config_entry = config_entry
        self._lan_cert_sha256: str | None = lan_cert_sha256
        self._cert_mismatch_warned = False

        self.data: dict[str, Any] = {}
        self.connected = False
        self.statistics_supported: bool | None = None
        self.drink_visibility_supported: bool | None = None
        self.selected_recipe: str = "Espresso"
        self.selected_profile_id: int = DEFAULT_BREW_PROFILE_ID

        self._client: Any = None
        self._crt_resources: tuple[Any, Any, Any, Any] | None = None
        self._crt_lock = threading.Lock()
        self._client_id = f"{MQTT_CLIENT_ID_PREFIX}{uuid.uuid4()}"
        self._stopped = False
        self._connect_lock = threading.Lock()
        self._reconnect_timer: asyncio.TimerHandle | None = None
        self._reconnect_delay = MQTT_RECONNECT_INITIAL_SECONDS
        self._reconnect_scheduled = False
        self._connected_at: float = 0.0
        self._disconnected_at: float = 0.0
        self._auto_reconnect_failures: int = 0
        self._long_disconnect_warned = False
        self._force_refresh_next = False
        self._command_lock = asyncio.Lock()
        self._preferred_lan_auth: str | None = None
        self._lan_client = Lan2LanClient(
            lambda: async_get_clientsession(self.hass),
            serial_number=serial_number,
            token_getter=self._async_get_lan_token,
            on_status=self._apply_status_snapshot,
            expected_cert_sha256=lan_cert_sha256,
            on_cert_fingerprint=self._on_lan_cert_fingerprint,
            on_cert_mismatch=self._on_lan_cert_mismatch,
        )
        self._command_waiter_lock = threading.Lock()
        self._command_waiters: dict[str, tuple[threading.Event, dict[str, Any]]] = {}
        self._status_lock = threading.Lock()
        self._status_history: deque[dict[str, Any]] = deque(maxlen=50)
        self._last_status_shadow_version: int | None = None
        self._last_status_shadow_timestamp: float | None = None

    @callback
    def update_lan_cert_sha256(self, cert_sha256: str | None) -> None:
        """Update or reset the pinned LAN TLS certificate fingerprint."""
        self._lan_cert_sha256 = cert_sha256
        if cert_sha256 is None:
            self._cert_mismatch_warned = False
        self._lan_client.update_cert_sha256(cert_sha256)

    @callback
    def _on_lan_cert_fingerprint(self, fingerprint: str) -> None:
        """Persist a newly observed TOFU LAN TLS certificate SHA-256."""
        self._lan_cert_sha256 = fingerprint
        self._cert_mismatch_warned = False
        self._lan_client.update_cert_sha256(fingerprint)
        if self._config_entry is None:
            return
        current = self.hass.config_entries.async_get_entry(self._config_entry.entry_id)
        if current is not None and current.data.get(CONF_LAN_CERT_SHA256) != fingerprint:
            self.hass.config_entries.async_update_entry(
                current,
                data={**current.data, CONF_LAN_CERT_SHA256: fingerprint},
            )

    @callback
    def _on_lan_cert_mismatch(self, _observed: str | None) -> None:
        """Log once and raise a HA Repair issue when the machine TLS certificate changes."""
        if not self._cert_mismatch_warned:
            self._cert_mismatch_warned = True
            _LOGGER.warning(
                "LAN TLS certificate mismatch for %s; refusing local auth and falling back to cloud",
                mask_serial(self.machine_name),
            )
        if self._config_entry is None:
            return
        from homeassistant.helpers import issue_registry as ir

        ir.async_create_issue(
            self.hass,
            DOMAIN,
            f"lan_cert_mismatch_{self._config_entry.entry_id}",
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="lan_cert_mismatch",
            translation_placeholders={"machine": mask_serial(self.machine_name)},
        )

    def _ensure_crt_resources(self, io_mod: Any) -> tuple[Any, Any, Any, Any]:
        with self._crt_lock:
            if self._stopped:
                raise RuntimeError("De'Longhi MQTT client stopped")
            if self._crt_resources is None:
                event_loop_group = io_mod.EventLoopGroup(1)
                host_resolver = io_mod.DefaultHostResolver(event_loop_group)
                client_bootstrap = io_mod.ClientBootstrap(event_loop_group, host_resolver)
                tls_ctx = io_mod.ClientTlsContext(io_mod.TlsContextOptions())
                self._crt_resources = (event_loop_group, host_resolver, client_bootstrap, tls_ctx)
            return self._crt_resources

    async def async_start(self) -> None:
        """Connect initially in the executor and schedule retries on failure."""
        try:
            await self.hass.async_add_executor_job(self._connect_blocking)
        except DeLonghiAuthError:
            self._notify_auth_failed()
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning(
                "De'Longhi initial MQTT connection failed for %s (%s: %s); scheduling retry",
                mask_serial(self.machine_name),
                type(err).__name__,
                err,
            )
            self._schedule_reconnect_on_loop()

    async def _async_get_lan_token(self, force_refresh: bool = False) -> str:
        return await self.hass.async_add_executor_job(
            lambda: self.api.get_fresh_token(force_refresh=force_refresh)
        )

    async def async_stop(self) -> None:
        """Stop reconnects, close the active MQTT & LAN2LAN clients, and release CRT resources."""
        self._stopped = True
        self.connected = False
        if self._reconnect_timer is not None:
            self._reconnect_timer.cancel()
            self._reconnect_timer = None
        await self._lan_client.async_stop()
        await self.hass.async_add_executor_job(self._stop_client_blocking)

    def _stop_client_blocking(self) -> None:
        with self._connect_lock:
            client, self._client = self._client, None
            if client is not None:
                try:
                    client.stop()
                except Exception:  # noqa: BLE001
                    _LOGGER.debug("Error stopping awscrt MQTT client", exc_info=True)
            with self._crt_lock:
                self._crt_resources = None

    def _notify_auth_failed(self) -> None:
        self._stopped = True
        self.connected = False
        self._dispatch_update()
        if self._on_auth_failed is not None:
            self.hass.loop.call_soon_threadsafe(self._on_auth_failed)

    def _dispatch_update(self) -> None:
        self.hass.loop.call_soon_threadsafe(
            async_dispatcher_send,
            self.hass,
            SIGNAL_UPDATE.format(machine_name=self.machine_name),
        )

    def _connect_blocking(self, *, force_token_refresh: bool = False) -> None:
        from awscrt import io, mqtt5

        with self._connect_lock:
            if self._stopped:
                return

            if self._client is not None:
                old_client, self._client = self._client, None
                try:
                    old_client.stop()
                except Exception:  # noqa: BLE001
                    _LOGGER.debug("Error stopping previous MQTT client", exc_info=True)

            token = self.api.get_fresh_token(force_refresh=force_token_refresh)
            _, _, client_bootstrap, tls_ctx = self._ensure_crt_resources(io)

            def ws_handshake_transform(transform_args: Any) -> None:
                request = transform_args.http_request
                request.path = f"{request.path}?x-amz-customauthorizer-name={MQTT_AUTHORIZER}"
                transform_args.set_done()

            connected_future: asyncio.Future[bool] | Any = None
            from concurrent.futures import Future

            connected_future = Future()
            initial_connect_done = False

            def _token_needs_rotation() -> bool:
                exp = jwt_expiry(token)
                if exp is not None and exp - time.time() < 120:
                    return True
                current_jwt = getattr(self.api, "jwt", None)
                return bool(current_jwt and current_jwt != token)

            def _is_auth_failure(data: Any) -> bool:
                connack = getattr(data, "connack_packet", None)
                reason = getattr(connack, "reason_code", None)
                reason_val = getattr(reason, "value", reason)
                if reason_val in (134, 135, 138):
                    return True
                reason_name = str(getattr(reason, "name", reason or "")).upper()
                if any(k in reason_name for k in ("NOT_AUTHORIZED", "BAD_USER_NAME", "BANNED")):
                    return True
                exc_text = str(getattr(data, "exception", "") or "").upper()
                return "NOT_AUTHORIZED" in exc_text or "UNAUTHORIZED" in exc_text

            def on_success(_data: Any) -> None:
                self.connected = True
                self._connected_at = time.monotonic()
                self._disconnected_at = 0.0
                self._auto_reconnect_failures = 0
                self._long_disconnect_warned = False
                self._reconnect_delay = MQTT_RECONNECT_INITIAL_SECONDS
                self._force_refresh_next = False
                if not connected_future.done():
                    connected_future.set_result(True)
                elif initial_connect_done and not self._stopped and client is self._client:
                    # awscrt auto-reconnected: refresh subscriptions & shadows off the CRT thread
                    self.hass.loop.call_soon_threadsafe(self._schedule_resubscribe_on_loop)
                self._dispatch_update()

            def on_failure(data: Any) -> None:
                self.connected = False
                self._dispatch_update()
                if not connected_future.done():
                    self._force_refresh_next = True
                    connected_future.set_exception(getattr(data, "exception", RuntimeError("MQTT connect failed")))
                    return
                if self._stopped or client is not self._client:
                    return
                self._auto_reconnect_failures += 1
                if self._disconnected_at == 0.0:
                    self._disconnected_at = time.monotonic()
                disconnect_elapsed = time.monotonic() - self._disconnected_at
                long_disconnect = disconnect_elapsed > self._LONG_DISCONNECT_SECONDS
                if (
                    _is_auth_failure(data)
                    or _token_needs_rotation()
                    or self._auto_reconnect_failures >= self._AUTO_RECONNECT_MAX_FAILURES
                    or long_disconnect
                ):
                    if long_disconnect and not self._long_disconnect_warned:
                        self._long_disconnect_warned = True
                        _LOGGER.warning(
                            "De'Longhi MQTT disconnected for >5 minutes for %s; refreshing JWT and rebuilding client",
                            mask_serial(self.machine_name),
                        )
                    else:
                        _LOGGER.debug(
                            "De'Longhi MQTT auto-reconnect rejected/expired or failed (%d failures, %.0fs disconnected) for %s; refreshing JWT and rebuilding client",
                            self._auto_reconnect_failures,
                            disconnect_elapsed,
                            mask_serial(self.machine_name),
                        )
                    self._force_refresh_next = True
                    self.hass.loop.call_soon_threadsafe(self._schedule_reconnect_on_loop, 1)
                else:
                    _LOGGER.debug(
                        "De'Longhi MQTT auto-reconnect attempt %d failed: %s",
                        self._auto_reconnect_failures,
                        data,
                    )

            def on_disconnection(data: Any) -> None:
                session_age = time.monotonic() - self._connected_at if self._connected_at else 0.0
                self.connected = False
                if self._disconnected_at == 0.0:
                    self._disconnected_at = time.monotonic()
                self._dispatch_update()
                if self._stopped or client is not self._client:
                    return
                exc = getattr(data, "exception", None)
                if getattr(exc, "name", None) == "AWS_ERROR_MQTT5_USER_REQUESTED_STOP":
                    return
                disconnect_pkt = getattr(data, "disconnect_packet", None)
                reason_code = getattr(disconnect_pkt, "reason_code", None)
                reason_val = getattr(reason_code, "value", reason_code)
                if reason_val == 135 and (_token_needs_rotation() or session_age < 15.0):
                    _LOGGER.debug(
                        "De'Longhi MQTT disconnected with reason 135 (session_age=%.0fs); refreshing JWT",
                        session_age,
                    )
                    self._force_refresh_next = True
                    self.hass.loop.call_soon_threadsafe(self._schedule_reconnect_on_loop, 1)
                else:
                    # Let awscrt handle transport/session-TTL reconnects natively without client churn
                    _LOGGER.debug(
                        "De'Longhi MQTT disconnected (reason=%s, session_age=%.0fs); awscrt auto-reconnect active",
                        reason_val,
                        session_age,
                    )

            def on_publish(publish_packet_data: Any) -> None:
                self._handle_publish(publish_packet_data)

            connect_options = mqtt5.ConnectPacket(
                client_id=self._client_id,
                username=MQTT_AUTHORIZER,
                password=token.encode("utf-8"),
                keep_alive_interval_sec=MQTT_KEEPALIVE_SECONDS,
            )

            client_options = mqtt5.ClientOptions(
                host_name=MQTT_ENDPOINT,
                port=443,
                bootstrap=client_bootstrap,
                tls_ctx=tls_ctx,
                connect_options=connect_options,
                session_behavior=mqtt5.ClientSessionBehaviorType.REJOIN_POST_SUCCESS,
                min_reconnect_delay_ms=1000,
                max_reconnect_delay_ms=60000,
                websocket_handshake_transform=ws_handshake_transform,
                on_lifecycle_event_connection_success_fn=on_success,
                on_lifecycle_event_connection_failure_fn=on_failure,
                on_lifecycle_event_disconnection_fn=on_disconnection,
                on_publish_callback_fn=on_publish,
            )

            client = mqtt5.Client(client_options)
            client.start()
            try:
                connected_future.result(timeout=MQTT_CONNECT_TIMEOUT_SECONDS)
            except Exception:
                try:
                    client.stop()
                except Exception:  # noqa: BLE001
                    pass
                raise

            self._client = client
            self._subscribe_and_request(mqtt5)
            initial_connect_done = True
            _LOGGER.info("De'Longhi MQTT connected for %s", mask_serial(self.machine_name))
            if self._wants_optional_shadows():
                self.hass.loop.call_soon_threadsafe(self._schedule_statistics_fetch_on_loop)

    def _wants_optional_shadows(self) -> bool:
        return bool(
            (self.enable_statistics and self.statistics_supported is not False)
            or self.drink_visibility_supported is not False
        )

    async def _async_fetch_statistics(self) -> None:
        await self.hass.async_add_executor_job(self.request_statistics_refresh)

    def _resubscribe_blocking(self) -> None:
        from awscrt import mqtt5

        with self._connect_lock:
            if self._stopped or self._client is None:
                return
            self._subscribe_and_request(mqtt5)

    async def _async_resubscribe(self) -> None:
        try:
            await self.hass.async_add_executor_job(self._resubscribe_blocking)
            if self._wants_optional_shadows():
                self._schedule_statistics_fetch_on_loop()
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug(
                "De'Longhi MQTT resubscribe after auto-reconnect failed (%s)",
                type(err).__name__,
            )

    @callback
    def _schedule_resubscribe_on_loop(self) -> None:
        if not self._stopped and self._client is not None:
            self.hass.async_create_background_task(
                self._async_resubscribe(),
                f"{DOMAIN} MQTT resubscribe ({mask_serial(self.machine_name)})",
            )

    @callback
    def _schedule_statistics_fetch_on_loop(self) -> None:
        if not self._stopped and self._wants_optional_shadows():
            self.hass.async_create_background_task(
                self._async_fetch_statistics(),
                f"{DOMAIN} statistics fetch ({mask_serial(self.machine_name)})",
            )

    def _subscribe_and_request(self, mqtt5: Any) -> None:
        base = f"$aws/things/{self.machine_name}/shadow/name"
        shadows = (SHADOW_MACHINE_STATUS, SHADOW_MACHINE_CAPABILITIES, SHADOW_MACHINE_SETTINGS)
        topics = [
            f"{base}/{SHADOW_MACHINE_STATUS}/update/accepted",
            f"{base}/{SHADOW_MACHINE_STATUS}/get/accepted",
            f"{base}/{SHADOW_MACHINE_CAPABILITIES}/get/accepted",
            f"{base}/{SHADOW_MACHINE_CAPABILITIES}/update/accepted",
            f"{base}/{SHADOW_MACHINE_SETTINGS}/get/accepted",
            f"{base}/{SHADOW_MACHINE_SETTINGS}/update/accepted",
            f"{self.machine_name}/commands/response",
        ]

        sub_future = self._client.subscribe(
            mqtt5.SubscribePacket(
                subscriptions=[
                    mqtt5.Subscription(topic_filter=t, qos=mqtt5.QoS.AT_LEAST_ONCE)
                    for t in topics
                ]
            )
        )
        sub_future.result(timeout=MQTT_SUBSCRIBE_TIMEOUT_SECONDS)

        for shadow in shadows:
            self._client.publish(
                mqtt5.PublishPacket(
                    topic=f"{base}/{shadow}/get",
                    payload=b"",
                    qos=mqtt5.QoS.AT_LEAST_ONCE,
                )
            )

    def request_statistics_refresh(self) -> None:
        """Read BrewingStatisticsTotals and DrinkVisibility in an isolated one-shot MQTT5 session.

        Kept separate from the main push connection so shadow authorization or
        unsupported-shadow rejections can never interfere with MachineStatus,
        MachineCapabilities, or MachineSettings.
        """
        if self._stopped or not self._wants_optional_shadows():
            return
        from concurrent.futures import Future
        from awscrt import io, mqtt5

        target_shadows: list[str] = []
        if self.enable_statistics and self.statistics_supported is not False:
            target_shadows.append(SHADOW_BREWING_STATISTICS)
        if self.drink_visibility_supported is not False:
            target_shadows.append(SHADOW_DRINK_VISIBILITY)
        if not target_shadows:
            return

        try:
            token = self.api.get_fresh_token()
        except Exception:  # noqa: BLE001
            _LOGGER.debug("De'Longhi optional shadows skipped: token unavailable", exc_info=True)
            return

        if self._stopped:
            return
        try:
            _, _, client_bootstrap, tls_ctx = self._ensure_crt_resources(io)
        except RuntimeError:
            return
        connected_future: Future[bool] = Future()
        done_event = threading.Event()
        pending_lock = threading.Lock()
        pending_shadows: set[str] = set()
        watch_topics: dict[str, str] = {}
        for shadow in target_shadows:
            base_s = f"$aws/things/{self.machine_name}/shadow/name/{shadow}"
            watch_topics[f"{base_s}/get/accepted"] = shadow
            watch_topics[f"{base_s}/get/rejected"] = shadow

        def ws_handshake_transform(transform_args: Any) -> None:
            request = transform_args.http_request
            request.path = f"{request.path}?x-amz-customauthorizer-name={MQTT_AUTHORIZER}"
            transform_args.set_done()

        def on_success(_data: Any) -> None:
            if not connected_future.done():
                connected_future.set_result(True)

        def on_failure(data: Any) -> None:
            if not connected_future.done():
                connected_future.set_exception(getattr(data, "exception", RuntimeError("optional shadows connect failed")))

        def on_publish(publish_packet_data: Any) -> None:
            try:
                self._handle_publish(publish_packet_data)
            finally:
                topic = publish_packet_data.publish_packet.topic
                shadow_name = watch_topics.get(topic)
                if shadow_name is not None:
                    with pending_lock:
                        pending_shadows.discard(shadow_name)
                        if not pending_shadows:
                            done_event.set()

        client = mqtt5.Client(
            mqtt5.ClientOptions(
                host_name=MQTT_ENDPOINT,
                port=443,
                bootstrap=client_bootstrap,
                tls_ctx=tls_ctx,
                connect_options=mqtt5.ConnectPacket(
                    client_id=f"{MQTT_CLIENT_ID_PREFIX}{uuid.uuid4()}",
                    username=MQTT_AUTHORIZER,
                    password=token.encode("utf-8"),
                    keep_alive_interval_sec=30,
                ),
                websocket_handshake_transform=ws_handshake_transform,
                on_lifecycle_event_connection_success_fn=on_success,
                on_lifecycle_event_connection_failure_fn=on_failure,
                on_publish_callback_fn=on_publish,
            )
        )
        try:
            client.start()
            connected_future.result(timeout=10)
            allowed_shadows: list[str] = []
            for shadow in target_shadows:
                base_s = f"$aws/things/{self.machine_name}/shadow/name/{shadow}"
                suback = client.subscribe(
                    mqtt5.SubscribePacket(
                        subscriptions=[
                            mqtt5.Subscription(topic_filter=f"{base_s}/get/accepted", qos=mqtt5.QoS.AT_LEAST_ONCE),
                            mqtt5.Subscription(topic_filter=f"{base_s}/get/rejected", qos=mqtt5.QoS.AT_LEAST_ONCE),
                        ]
                    )
                ).result(timeout=5)
                reason_codes = getattr(suback, "reason_codes", None)
                if reason_codes is not None:
                    code_vals = [getattr(rc, "value", rc) for rc in reason_codes]
                    _LOGGER.debug("De'Longhi %s SUBACK codes: %s", shadow, code_vals)
                    if code_vals and all(isinstance(c, int) and c >= 0x80 for c in code_vals):
                        if shadow == SHADOW_BREWING_STATISTICS:
                            self.statistics_supported = False
                        elif shadow == SHADOW_DRINK_VISIBILITY:
                            self.drink_visibility_supported = False
                        continue
                allowed_shadows.append(shadow)

            if not allowed_shadows:
                return

            with pending_lock:
                pending_shadows.update(allowed_shadows)

            for shadow in allowed_shadows:
                client.publish(
                    mqtt5.PublishPacket(
                        topic=f"$aws/things/{self.machine_name}/shadow/name/{shadow}/get",
                        payload=b"{}",
                        qos=mqtt5.QoS.AT_LEAST_ONCE,
                    )
                )
            done_event.wait(timeout=6)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("De'Longhi optional shadow fetch failed (%s: %s)", type(err).__name__, err)
        finally:
            try:
                client.stop()
            except Exception:  # noqa: BLE001
                pass

    def _handle_publish(self, publish_packet_data: Any) -> None:
        topic = publish_packet_data.publish_packet.topic
        try:
            payload = json.loads(publish_packet_data.publish_packet.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            _LOGGER.debug("Non-JSON payload on shadow topic")
            return

        if not isinstance(payload, dict):
            return

        if topic == f"{self.machine_name}/commands/response":
            req_id = payload.get("RequestId")
            if isinstance(req_id, str):
                with self._command_waiter_lock:
                    waiter = self._command_waiters.get(req_id)
                    if waiter is not None:
                        ev, result_box = waiter
                        result_box.clear()
                        result_box.update(payload)
                        ev.set()
            return

        if f"/{SHADOW_BREWING_STATISTICS}/get/rejected" in topic:
            if self.statistics_supported is not False:
                _LOGGER.debug(
                    "BrewingStatisticsTotals shadow rejected for %s; disabling statistics refresh",
                    mask_serial(self.machine_name),
                )
            self.statistics_supported = False
            return

        if f"/{SHADOW_DRINK_VISIBILITY}/get/rejected" in topic:
            if self.drink_visibility_supported is not False:
                _LOGGER.debug(
                    "DrinkVisibility shadow rejected for %s; disabling visibility refresh",
                    mask_serial(self.machine_name),
                )
            self.drink_visibility_supported = False
            return

        reported = payload.get("state", {}).get("reported", {})
        if not isinstance(reported, dict):
            return

        is_delta_update = "/update/accepted" in topic

        if f"/{SHADOW_MACHINE_STATUS}/" in topic:
            source = "mqtt:update/accepted" if is_delta_update else "mqtt:get/accepted"
            shadow_version = payload.get("version")
            shadow_timestamp = payload.get("timestamp")
            if not self._update_machine_status(
                reported,
                source=source,
                is_delta_update=is_delta_update,
                shadow_version=shadow_version if isinstance(shadow_version, int) else None,
                shadow_timestamp=(
                    float(shadow_timestamp)
                    if isinstance(shadow_timestamp, (int, float))
                    else None
                ),
            ):
                return
            lan_ip = self.data["status"].get("LanIpAddress")
            self.hass.loop.call_soon_threadsafe(
                self._lan_client.update_host,
                lan_ip if isinstance(lan_ip, str) else None,
            )
        elif f"/{SHADOW_MACHINE_CAPABILITIES}/" in topic:
            self.data["capabilities"] = (
                _deep_merge(self.data.get("capabilities", {}), reported)
                if is_delta_update
                else reported
            )
        elif f"/{SHADOW_MACHINE_SETTINGS}/" in topic:
            self.data["settings"] = (
                _deep_merge(self.data.get("settings", {}), reported)
                if is_delta_update
                else reported
            )
        elif f"/{SHADOW_BREWING_STATISTICS}/" in topic:
            self.statistics_supported = True
            self.data["statistics"] = parse_brewing_statistics(reported)
        elif f"/{SHADOW_DRINK_VISIBILITY}/" in topic:
            self.drink_visibility_supported = True
            self.data["drink_visibility"] = parse_drink_visibility(reported)
        else:
            _LOGGER.debug("Unhandled shadow topic: %s", topic)
            return

        self._dispatch_update()

    def _update_machine_status(
        self,
        reported: dict[str, Any],
        *,
        source: str,
        is_delta_update: bool = True,
        shadow_version: int | None = None,
        shadow_timestamp: float | None = None,
    ) -> bool:
        """Apply a MachineStatus update under lock, discarding stale MQTT shadow versions."""
        with self._status_lock:
            if source.startswith("mqtt:") and shadow_version is not None:
                last_ver = self._last_status_shadow_version
                last_ts = self._last_status_shadow_timestamp
                if last_ver is not None and (
                    shadow_version < last_ver
                    or (
                        shadow_version == last_ver
                        and shadow_timestamp is not None
                        and last_ts is not None
                        and shadow_timestamp < last_ts
                    )
                ):
                    _LOGGER.debug(
                        "Ignoring stale %s MachineStatus update (version=%s < %s, ts=%s < %s)",
                        source,
                        shadow_version,
                        last_ver,
                        shadow_timestamp,
                        last_ts,
                    )
                    return False

            old_doc = self.data.get("status")
            old_status_doc = old_doc if isinstance(old_doc, dict) else {}
            new_status_doc = (
                _deep_merge(old_status_doc, reported)
                if is_delta_update
                else dict(reported)
            )
            self.data["status"] = new_status_doc

            if shadow_version is not None:
                self._last_status_shadow_version = shadow_version
            if shadow_timestamp is not None:
                self._last_status_shadow_timestamp = shadow_timestamp

            old_val = old_status_doc.get("Status")
            new_val = new_status_doc.get("Status")
            if old_val != new_val:
                mono = round(time.monotonic(), 3)
                changed_keys = sorted(
                    key
                    for key in (set(old_status_doc) | set(new_status_doc))
                    if old_status_doc.get(key) != new_status_doc.get(key)
                )
                _LOGGER.debug(
                    "De'Longhi Status changed [%s]: %r -> %r (mono=%.3f, shadow_ver=%s, shadow_ts=%s)",
                    source,
                    old_val,
                    new_val,
                    mono,
                    shadow_version,
                    shadow_timestamp,
                )
                self._status_history.append(
                    {
                        "utc": datetime.now(timezone.utc).isoformat(),
                        "monotonic": mono,
                        "source": source,
                        "old": old_val,
                        "new": new_val,
                        "changed_keys": changed_keys,
                    }
                )
            return True

    @callback
    def _apply_status_snapshot(
        self,
        reported: dict[str, Any],
        *,
        source: str = "lan:StatusService(persistent)",
    ) -> None:
        """Merge a live MachineStatus dict pushed over LAN2LAN StatusService."""
        if isinstance(reported, dict):
            self._update_machine_status(reported, source=source, is_delta_update=True)
            self._dispatch_update()

    def _send_cloud_command(
        self,
        *,
        payload_str: str,
        request_id: str,
        response_parser: Any,
        action_label: str,
    ) -> dict[str, Any]:
        """Publish one command via AWS IoT MQTT5 (15s expiry) and await its response."""
        from awscrt import mqtt5

        if self._client is None or not self.connected:
            raise RuntimeError("De'Longhi MQTT is disconnected")

        topic = f"{self.machine_name}/commands/request"
        payload = payload_str.encode("utf-8")

        done = threading.Event()
        result_box: dict[str, Any] = {}
        with self._command_waiter_lock:
            self._command_waiters[request_id] = (done, result_box)

        try:
            self._client.publish(
                mqtt5.PublishPacket(
                    topic=topic,
                    payload=payload,
                    qos=mqtt5.QoS.AT_LEAST_ONCE,
                    retain=False,
                    message_expiry_interval_sec=COMMAND_EXPIRY_SECONDS,
                )
            ).result(timeout=5)
        except Exception as err:
            with self._command_waiter_lock:
                self._command_waiters.pop(request_id, None)
            raise RuntimeError(f"Failed to send cloud {action_label}: {err}") from err

        try:
            if not done.wait(timeout=COMMAND_RESPONSE_TIMEOUT_SECONDS):
                raise LanUncertainOutcomeError(
                    f"Cloud {action_label} sent, but response timed out; check appliance before retrying."
                )
            response_parser(result_box)
            return dict(result_box)
        finally:
            with self._command_waiter_lock:
                self._command_waiters.pop(request_id, None)

    async def _try_lan_command(
        self,
        *,
        lan_ip: str,
        request_id: str,
        frame_builder: Any,
        response_matcher: Any,
        action_label: str,
    ) -> bool:
        """Attempt one LAN2LAN command; returns False if fallback to cloud is safe."""
        if not self.serial_number:
            return False

        self._lan_client.update_host(lan_ip)
        if not self._lan_client.is_connected:
            await self._lan_client.async_wait_connected(timeout=3.0)
        if await self._lan_client.async_send_command(
            request_id=request_id,
            frame_builder=frame_builder,
            response_matcher=response_matcher,
            action_label=action_label,
        ):
            self._preferred_lan_auth = self._lan_client.preferred_auth or self._preferred_lan_auth
            return True

        session = async_get_clientsession(self.hass)
        jwt = await self._async_get_lan_token(False)
        preferred = self._lan_client.preferred_auth or self._preferred_lan_auth
        try:
            used_auth = await async_send_lan_command(
                session,
                host=lan_ip,
                serial_number=self.serial_number,
                jwt=jwt,
                frame_builder=frame_builder,
                response_matcher=response_matcher,
                on_status=lambda s: self._apply_status_snapshot(s, source="lan:StatusService(one-shot)"),
                action_label=action_label,
                preferred_auth=preferred,
                expected_cert_sha256=self._lan_cert_sha256,
                on_cert_fingerprint=self._on_lan_cert_fingerprint,
                on_cert_mismatch=self._on_lan_cert_mismatch,
            )
            self._preferred_lan_auth = used_auth
            self._lan_client.preferred_auth = used_auth
            return True
        except LanAuthRejectedError:
            _LOGGER.debug("LAN2LAN rejected token; refreshing Gigya JWT and retrying handshake once")
            fresh_jwt = await self._async_get_lan_token(True)
            try:
                used_auth = await async_send_lan_command(
                    session,
                    host=lan_ip,
                    serial_number=self.serial_number,
                    jwt=fresh_jwt,
                    frame_builder=frame_builder,
                    response_matcher=response_matcher,
                    on_status=lambda s: self._apply_status_snapshot(s, source="lan:StatusService(one-shot)"),
                    action_label=action_label,
                    preferred_auth=preferred,
                    expected_cert_sha256=self._lan_cert_sha256,
                    on_cert_fingerprint=self._on_lan_cert_fingerprint,
                    on_cert_mismatch=self._on_lan_cert_mismatch,
                )
                self._preferred_lan_auth = used_auth
                self._lan_client.preferred_auth = used_auth
                return True
            except LanConnectionError as err:
                _LOGGER.debug("LAN2LAN unavailable after JWT refresh (%s); falling back to cloud MQTT", err)
                return False
        except LanConnectionError as err:
            _LOGGER.debug("LAN2LAN unreachable (%s); falling back to cloud MQTT", err)
            return False

    async def _async_dispatch_command(
        self,
        *,
        request_id: str,
        frame_builder: Any,
        response_matcher: Any,
        action_label: str,
    ) -> str:
        """Send one serialized command via local LAN2LAN first, falling back to AWS MQTT."""
        lan_ip = self.data.get("status", {}).get("LanIpAddress")
        if isinstance(lan_ip, str) and lan_ip:
            try:
                validate_lan_host(lan_ip)
            except LanProtocolError as err:
                _LOGGER.debug("Ignoring unsafe/non-local LanIpAddress (%s)", err)
            else:
                try:
                    if await self._try_lan_command(
                        lan_ip=lan_ip,
                        request_id=request_id,
                        frame_builder=frame_builder,
                        response_matcher=response_matcher,
                        action_label=action_label,
                    ):
                        _LOGGER.debug("%s succeeded via LAN2LAN", action_label)
                        return "lan"
                except (LanCommandRejectedError, LanUncertainOutcomeError) as err:
                    raise HomeAssistantError(str(err)) from err

        cloud_payload = frame_builder(None)
        try:
            await self.hass.async_add_executor_job(
                lambda: self._send_cloud_command(
                    payload_str=cloud_payload,
                    request_id=request_id,
                    response_parser=response_matcher,
                    action_label=action_label,
                )
            )
        except (LanCommandRejectedError, LanUncertainOutcomeError, RuntimeError) as err:
            raise HomeAssistantError(str(err)) from err

        _LOGGER.debug("%s succeeded via AWS cloud MQTT", action_label)
        return "cloud"

    async def async_set_power(self, *, turn_on: bool) -> str:
        """Explicitly power machine ON (2) or OFF (1): prefer local LAN2LAN, fallback cloud MQTT."""
        async with self._command_lock:
            status_doc = self.data.get("status", {})
            status_val = status_doc.get("Status")
            if isinstance(status_val, str) and status_val.casefold() in {
                "busy",
                "initialization",
                "descaling",
                "rinsing",
                "brewing",
            }:
                raise HomeAssistantError(
                    f"Cannot switch power while machine status is {status_val}."
                )

            if turn_on:
                disable_turn_on = (
                    self.data.get("settings", {})
                    .get("Editable", {})
                    .get("UserConf", {})
                    .get("DisableTurnON")
                )
                if disable_turn_on is True:
                    raise HomeAssistantError(
                        "Remote power-on is disabled in machine settings (DisableTurnON)."
                    )

            turn_on_off = TURN_ON if turn_on else TURN_OFF
            request_id = generate_request_id()
            return await self._async_dispatch_command(
                request_id=request_id,
                frame_builder=lambda conn_id: build_machine_ui_frame(
                    turn_on_off=turn_on_off,
                    request_id=request_id,
                    connection_id=conn_id,
                ),
                response_matcher=lambda reply: parse_machine_ui_response(
                    reply,
                    expected_request_id=request_id,
                    expected_turn_on_off=turn_on_off,
                ),
                action_label=f"power command (TurnOnOff={turn_on_off})",
            )

    async def async_brew_beverage(
        self,
        *,
        recipe: int | str,
        water: int | None = None,
        water_qty2: int | None = None,
        milk: int | None = None,
        aroma: int | None = None,
        length_index: int | None = None,
        profile_id: int = DEFAULT_BREW_PROFILE_ID,
        custom: bool = False,
        save: bool = False,
    ) -> str:
        """Validate safety/accessories and start brewing one beverage recipe."""
        async with self._command_lock:
            recipe_id = resolve_recipe_id(self.model, recipe)
            if recipe_id is None:
                raise HomeAssistantError(f"Unknown recipe: {recipe!r}")

            spec = get_recipe_spec(self.model, recipe_id)
            status_doc = self.data.get("status")
            try:
                validate_brew_preconditions(status_doc, spec=spec)
                overrides = {
                    key: val
                    for key, val in (
                        ("Water", water),
                        ("WaterQty2", water_qty2),
                        ("MilkQty", milk),
                        ("Aroma", aroma),
                        ("LengthIndex", length_index),
                    )
                    if val is not None
                }
                beverage_params = build_beverage_parameters(spec, overrides=overrides)
            except ValueError as err:
                machine_status = status_doc.get("Status") if isinstance(status_doc, dict) else None
                status_low = machine_status.casefold() if isinstance(machine_status, str) else ""
                if "Machine must be Idle before brewing" in str(err):
                    if status_low == "initialization":
                        raise HomeAssistantError(
                            translation_domain=DOMAIN,
                            translation_key="brew_heating_up",
                        ) from err
                    if status_low in ("standby", "off"):
                        raise HomeAssistantError(
                            translation_domain=DOMAIN,
                            translation_key="brew_standby",
                        ) from err
                    if status_low == "busy":
                        raise HomeAssistantError(
                            translation_domain=DOMAIN,
                            translation_key="brew_busy",
                        ) from err
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="brew_not_idle",
                        translation_placeholders={"status": str(machine_status or "unknown")},
                    ) from err
                raise HomeAssistantError(str(err)) from err

            request_id = generate_request_id()
            return await self._async_dispatch_command(
                request_id=request_id,
                frame_builder=lambda conn_id: build_beverage_request_frame(
                    recipe_id=recipe_id,
                    request_id=request_id,
                    profile_id=profile_id,
                    custom=custom,
                    save=save,
                    stop_step=0,
                    stop_brew=False,
                    beverage_parameters=beverage_params,
                    connection_id=conn_id,
                ),
                response_matcher=lambda reply: parse_beverage_request_response(
                    reply,
                    expected_request_id=request_id,
                ),
                action_label=f"brew command (RecipeId={recipe_id})",
            )

    async def async_stop_brew(
        self,
        *,
        recipe: int | str = 1,
        profile_id: int = DEFAULT_BREW_PROFILE_ID,
    ) -> str:
        """Send an explicit StopBrew=true BeverageRequest."""
        async with self._command_lock:
            status_val = self.data.get("status", {}).get("Status")
            if isinstance(status_val, str) and status_val.casefold() == "standby":
                raise HomeAssistantError("Machine is in Standby; no active brew to stop.")

            recipe_id = resolve_recipe_id(self.model, recipe)
            if recipe_id is None:
                recipe_id = 1

            request_id = generate_request_id()
            return await self._async_dispatch_command(
                request_id=request_id,
                frame_builder=lambda conn_id: build_beverage_request_frame(
                    recipe_id=recipe_id,
                    request_id=request_id,
                    profile_id=profile_id,
                    custom=False,
                    save=False,
                    stop_step=0,
                    stop_brew=True,
                    beverage_parameters={},
                    connection_id=conn_id,
                ),
                response_matcher=lambda reply: parse_beverage_request_response(
                    reply,
                    expected_request_id=request_id,
                ),
                action_label=f"stop brew command (RecipeId={recipe_id})",
            )

    @callback
    def _schedule_reconnect_on_loop(self, delay_override: int | None = None) -> None:
        if self._stopped or self._reconnect_scheduled:
            return
        self._reconnect_scheduled = True
        if delay_override is not None:
            delay = delay_override
        else:
            delay = self._reconnect_delay
            self._reconnect_delay = min(self._reconnect_delay * 2, MQTT_RECONNECT_MAX_SECONDS)
        _LOGGER.debug(
            "Scheduling De'Longhi MQTT reconnect for %s in %ds",
            mask_serial(self.machine_name),
            delay,
        )
        self._reconnect_timer = self.hass.loop.call_later(delay, self._trigger_reconnect)

    @callback
    def _trigger_reconnect(self) -> None:
        self._reconnect_timer = None
        self._reconnect_scheduled = False
        if not self._stopped:
            self.hass.async_create_background_task(
                self._async_reconnect(),
                f"{DOMAIN} MQTT reconnect ({mask_serial(self.machine_name)})",
            )

    async def _async_reconnect(self) -> None:
        if self._stopped:
            return
        force_refresh = self._force_refresh_next
        try:
            await self.hass.async_add_executor_job(
                lambda: self._connect_blocking(force_token_refresh=force_refresh)
            )
        except DeLonghiAuthError:
            _LOGGER.warning("De'Longhi session rejected during MQTT reconnect; triggering reauth")
            self._notify_auth_failed()
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning(
                "De'Longhi MQTT reconnect failed (%s); will retry with backoff",
                type(err).__name__,
            )
            self._force_refresh_next = True
            self._schedule_reconnect_on_loop()


SERVICE_BLE_PAIR = "ble_pair"

SERVICE_BLE_PAIR_SCHEMA = vol.Schema(
    {
        vol.Required("ble_mac"): cv.string,
        vol.Required("pin"): cv.string,
        vol.Optional("ssid", default=""): cv.string,
        vol.Optional("password", default=""): cv.string,
    }
)

SERVICE_BREW_SCHEMA = vol.Schema(
    {
        vol.Required("recipe"): vol.Any(cv.positive_int, cv.string),
        vol.Optional("water"): vol.Coerce(int),
        vol.Optional("water_qty2"): vol.Coerce(int),
        vol.Optional("milk"): vol.Coerce(int),
        vol.Optional("aroma"): vol.Coerce(int),
        vol.Optional("length_index"): vol.Coerce(int),
        vol.Optional("profile_id", default=DEFAULT_BREW_PROFILE_ID): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=6)
        ),
        vol.Optional("custom", default=False): cv.boolean,
        vol.Optional("save", default=False): cv.boolean,
        vol.Optional("machine_name"): cv.string,
    }
)

SERVICE_STOP_BREW_SCHEMA = vol.Schema(
    {
        vol.Optional("recipe", default=1): vol.Any(vol.Coerce(int), cv.string),
        vol.Optional("profile_id", default=DEFAULT_BREW_PROFILE_ID): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=6)
        ),
        vol.Optional("machine_name"): cv.string,
    }
)


def _first_api(hass: HomeAssistant) -> DeLonghiAPI | None:
    for entry_data in hass.data.get(DOMAIN, {}).values():
        api = entry_data.get("api")
        if api is not None:
            return api
    return None


def _resolve_mqtt_client(hass: HomeAssistant, machine_name: str | None = None) -> DeLonghiMqttClient:
    """Resolve target DeLonghiMqttClient for brew/stop_brew service calls."""
    entries = list(hass.data.get(DOMAIN, {}).values())
    clients = [entry["mqtt"] for entry in entries if entry.get("mqtt") is not None]
    if not clients:
        raise HomeAssistantError("No De'Longhi Coffee Lounge machine configured.")

    if machine_name:
        target_norm = machine_name.strip().casefold()
        for client in clients:
            if client.machine_name.casefold() == target_norm:
                return client
            if client.serial_number and client.serial_number.casefold() == target_norm:
                return client
        raise HomeAssistantError(f"Unknown De'Longhi machine: {machine_name}")

    if len(clients) > 1:
        raise HomeAssistantError(
            "Multiple De'Longhi machines configured; specify machine_name in the service call."
        )
    return clients[0]


async def _handle_brew(hass: HomeAssistant, call: ServiceCall) -> None:
    mqtt_client = _resolve_mqtt_client(hass, call.data.get("machine_name"))
    await mqtt_client.async_brew_beverage(
        recipe=call.data["recipe"],
        water=call.data.get("water"),
        water_qty2=call.data.get("water_qty2"),
        milk=call.data.get("milk"),
        aroma=call.data.get("aroma"),
        length_index=call.data.get("length_index"),
        profile_id=call.data.get("profile_id", DEFAULT_BREW_PROFILE_ID),
        custom=call.data.get("custom", False),
        save=call.data.get("save", False),
    )


async def _handle_stop_brew(hass: HomeAssistant, call: ServiceCall) -> None:
    mqtt_client = _resolve_mqtt_client(hass, call.data.get("machine_name"))
    await mqtt_client.async_stop_brew(
        recipe=call.data.get("recipe", 1),
        profile_id=call.data.get("profile_id", DEFAULT_BREW_PROFILE_ID),
    )


async def _handle_ble_pair(hass: HomeAssistant, call: ServiceCall) -> None:
    ble_mac: str = call.data["ble_mac"]
    pin: str = call.data["pin"]
    ssid: str = call.data.get("ssid", "")
    password: str = call.data.get("password", "")

    api = _first_api(hass)
    if api is None:
        raise HomeAssistantError(
            "No De'Longhi Coffee Lounge account configured — set up the "
            "integration before pairing a machine."
        )

    provisioner = DeLonghiBleProvisioner(ble_mac, hass=hass)
    try:
        machine_id = await provisioner.async_pair_full(pin, ssid=ssid, password=password)
    except Exception as err:  # noqa: BLE001
        raise HomeAssistantError(f"BLE pairing failed: {err}") from err

    if not machine_id:
        raise HomeAssistantError(
            "BLE handshake succeeded but no machine ID could be read — cannot confirm pairing."
        )

    result = await async_aws_confirm_pairing(hass, api, machine_id, pin)
    if not result["ok"]:
        raise HomeAssistantError(
            f"BLE pairing succeeded but AWS pairing confirmation failed: HTTP {result['status']}"
        )

    _LOGGER.info(
        "BLE pairing complete for machine %s (AWS HTTP %d).",
        mask_serial(machine_id),
        result["status"],
    )


async def _async_prepare_api(hass: HomeAssistant, entry: ConfigEntry) -> DeLonghiAPI:
    """Create a DeLonghiAPI, migrating legacy password entries to session credentials."""
    email = entry.data[CONF_EMAIL]
    pool = entry.data.get(CONF_POOL, DEFAULT_GIGYA_POOL)
    session_token = entry.data.get(CONF_SESSION_TOKEN)
    session_secret = entry.data.get(CONF_SESSION_SECRET)
    jwt = entry.data.get(CONF_JWT)
    legacy_password = entry.data.get(CONF_PASSWORD)

    if session_token and session_secret:
        api = DeLonghiAPI(
            email,
            pool=pool,
            session_token=session_token,
            session_secret=session_secret,
            jwt=jwt,
        )
        # Drop any leftover plaintext password once session credentials exist.
        if CONF_PASSWORD in entry.data:
            cleaned = dict(entry.data)
            cleaned.pop(CONF_PASSWORD, None)
            hass.config_entries.async_update_entry(entry, data=cleaned)
        return api

    if legacy_password:
        _LOGGER.info("Migrating legacy De'Longhi entry to passwordless Gigya session credentials")
        api = await hass.async_add_executor_job(
            DeLonghiAPI.from_password,
            email,
            legacy_password,
            pool,
        )
        migrated = {
            **entry.data,
            CONF_POOL: api.pool,
            CONF_SESSION_TOKEN: api.session_token,
            CONF_SESSION_SECRET: api.session_secret,
            CONF_JWT: api.jwt,
        }
        migrated.pop(CONF_PASSWORD, None)
        hass.config_entries.async_update_entry(entry, data=migrated)
        return api

    raise DeLonghiAuthError(
        "Config entry has no Gigya session credentials — reauthentication required."
    )


def _select_device(owned: list[dict[str, Any]], entry: ConfigEntry) -> dict[str, Any]:
    target_name = entry.data.get(CONF_MACHINE_NAME)
    target_serial = entry.data.get(CONF_SERIAL_NUMBER)
    for dev in owned:
        if target_name and dev.get("machineName") == target_name:
            return dev
        if target_serial and str(dev.get("serialNumber", "")).casefold() == str(target_serial).casefold():
            return dev
    return owned[0]



_FRONTEND_URL_BASE = "/delonghi_coffee_frontend"
_CARD_URL = f"{_FRONTEND_URL_BASE}/delonghi-coffee-card.js"


async def _async_get_card_version(hass: HomeAssistant) -> str:
    """Read integration version from manifest.json for Lovelace cache busting."""
    from homeassistant.loader import async_get_integration

    integration = await async_get_integration(hass, DOMAIN)
    return str(integration.version)


async def _async_ensure_lovelace_resource(hass: HomeAssistant) -> None:
    """Register or update the built-in Lovelace card resource in storage mode."""
    try:
        lovelace = hass.data.get("lovelace")
        if lovelace is None:
            return
        resources = lovelace.get("resources") if isinstance(lovelace, dict) else getattr(lovelace, "resources", None)
        if resources is None:
            return
        if hasattr(resources, "loaded") and not resources.loaded:
            await resources.async_load()
        card_version = await _async_get_card_version(hass)
        target_url = f"{_CARD_URL}?v={card_version}"
        for item in resources.async_items():
            url = item.get("url", "")
            if url == _CARD_URL or url.startswith(f"{_CARD_URL}?"):
                if url != target_url:
                    await resources.async_update_item(
                        item["id"],
                        {"res_type": "module", "url": target_url},
                    )
                return
        await resources.async_create_item({"res_type": "module", "url": target_url})
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Skipping automatic Lovelace resource registration: %s", err)


async def _async_register_frontend(hass: HomeAssistant) -> None:
    """Expose frontend/ static assets and register the custom Lovelace card."""
    flag_key = f"{DOMAIN}_frontend_registered"
    if hass.data.get(flag_key):
        return
    frontend_dir = Path(__file__).parent / "frontend"
    if not frontend_dir.is_dir():
        return
    await hass.http.async_register_static_paths(
        [StaticPathConfig(_FRONTEND_URL_BASE, str(frontend_dir), cache_headers=False)]
    )
    hass.data[flag_key] = True

    if hass.state is CoreState.running:
        await _async_ensure_lovelace_resource(hass)
    else:
        async def _on_started(_event: Any) -> None:
            await _async_ensure_lovelace_resource(hass)

        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _on_started)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up De'Longhi Coffee (Coffee Lounge) from a config entry."""
    try:
        api = await _async_prepare_api(hass, entry)
        devices = await hass.async_add_executor_job(api.get_devices)
    except DeLonghiAuthError as err:
        raise ConfigEntryAuthFailed(f"Invalid or expired session: {err}") from err
    except DeLonghiApiError as err:
        raise ConfigEntryNotReady(f"Cannot connect: {err}") from err

    owned = extract_owned_devices(devices)
    if not owned:
        raise ConfigEntryNotReady("No De'Longhi machines found on this account")

    device_info = _select_device(owned, entry)
    machine_name = device_info["machineName"]

    # Persist machine metadata and any newly rotated JWT.
    updates: dict[str, Any] = {}
    if entry.data.get(CONF_POOL) != api.pool:
        updates[CONF_POOL] = api.pool
    if api.jwt and entry.data.get(CONF_JWT) != api.jwt:
        updates[CONF_JWT] = api.jwt
    if not entry.data.get(CONF_MACHINE_NAME):
        updates[CONF_MACHINE_NAME] = machine_name
    if not entry.data.get(CONF_SERIAL_NUMBER) and device_info.get("serialNumber"):
        updates[CONF_SERIAL_NUMBER] = device_info["serialNumber"]
    if not entry.data.get(CONF_MODEL) and device_info.get("machineModel"):
        updates[CONF_MODEL] = device_info["machineModel"]
    if updates:
        hass.config_entries.async_update_entry(entry, data={**entry.data, **updates})

    def _on_jwt_updated(new_jwt: str) -> None:
        def _persist() -> None:
            current = hass.config_entries.async_get_entry(entry.entry_id)
            if current is not None and current.data.get(CONF_JWT) != new_jwt:
                hass.config_entries.async_update_entry(
                    current,
                    data={**current.data, CONF_JWT: new_jwt},
                )

        hass.loop.call_soon_threadsafe(_persist)

    api.set_jwt_callback(_on_jwt_updated)

    enable_stats = bool(entry.options.get(CONF_ENABLE_STATISTICS, DEFAULT_ENABLE_STATISTICS))
    water_pulses = int(entry.options.get(CONF_WATER_PULSES_PER_LITER, 2500))
    reauth_started = False

    def _on_auth_failed() -> None:
        nonlocal reauth_started
        if not reauth_started:
            reauth_started = True
            entry.async_start_reauth(hass)

    mqtt_client = DeLonghiMqttClient(
        hass,
        api,
        machine_name,
        serial_number=device_info.get("serialNumber") or entry.data.get(CONF_SERIAL_NUMBER),
        model=device_info.get("machineModel") or entry.data.get(CONF_MODEL),
        enable_statistics=enable_stats,
        on_auth_failed=_on_auth_failed,
        lan_cert_sha256=entry.data.get(CONF_LAN_CERT_SHA256),
        config_entry=entry,
    )

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "api": api,
        "mqtt": mqtt_client,
        "device_info": device_info,
        "enable_statistics": enable_stats,
        "water_pulses_per_liter": water_pulses,
    }

    await _async_register_frontend(hass)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_create_background_task(
        hass,
        mqtt_client.async_start(),
        f"{DOMAIN} MQTT connect ({mask_serial(machine_name)})",
    )

    if enable_stats:
        async def _refresh_stats(_now: Any) -> None:
            await hass.async_add_executor_job(mqtt_client.request_statistics_refresh)

        entry.async_on_unload(
            async_track_time_interval(
                hass,
                _refresh_stats,
                timedelta(seconds=STATISTICS_REFRESH_SECONDS),
            )
        )

    initial_options = dict(entry.options)

    async def _async_options_updated(hass_obj: HomeAssistant, updated_entry: ConfigEntry) -> None:
        if dict(updated_entry.options) != initial_options:
            await hass_obj.config_entries.async_reload(updated_entry.entry_id)

    entry.async_on_unload(entry.add_update_listener(_async_options_updated))

    return True


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Set up the De'Longhi Coffee component and register services once."""
    if not hass.services.has_service(DOMAIN, SERVICE_BLE_PAIR):
        async def _service_ble_pair(call: ServiceCall) -> None:
            await _handle_ble_pair(hass, call)

        hass.services.async_register(
            DOMAIN,
            SERVICE_BLE_PAIR,
            _service_ble_pair,
            schema=SERVICE_BLE_PAIR_SCHEMA,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_BREW):
        async def _service_brew(call: ServiceCall) -> None:
            await _handle_brew(hass, call)

        hass.services.async_register(
            DOMAIN,
            SERVICE_BREW,
            _service_brew,
            schema=SERVICE_BREW_SCHEMA,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_STOP_BREW):
        async def _service_stop_brew(call: ServiceCall) -> None:
            await _handle_stop_brew(hass, call)

        hass.services.async_register(
            DOMAIN,
            SERVICE_STOP_BREW,
            _service_stop_brew,
            schema=SERVICE_STOP_BREW_SCHEMA,
        )

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        data = hass.data[DOMAIN].pop(entry.entry_id)
        await data["mqtt"].async_stop()
    return unload_ok
