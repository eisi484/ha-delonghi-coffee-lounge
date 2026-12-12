"""Local /ws/lan2lan client and command protocol helpers for De'Longhi machines.

Verified live against ECAM47080 (DLAWSAgent 1.0.9 / FWWiFi 1.1.25):
    - TLS WebSocket on port 443 at `/ws/lan2lan` (self-signed cert).
    - Requires `{"Message": "auth", "SerialNo": ..., "AuthToken": <JWT>}`
      (older firmwares expect uppercase `"AUTH"`).
    - Sending WS-level PING frames closes the socket on DLAWSAgent 1.0.9, so
      aiohttp heartbeats are disabled.
    - `MachineUI` requires `"AppId": "MCL"`, `"TurnOnOff"` (`1` = standby/off,
      `2` = power on), integer `"ConnectionId"`, and non-empty string `"RequestId"`.
      Replies arrive as `{"Message": "MachineUIResponse", "Response": "OK", ...}`.
    - `BeverageRequest` brews or aborts drinks via `"RecipeId"`, `"BeverageId"`,
      `"ProfileId"`, `"Custom"`, `"Save"`, `"StopStep"`, `"StopBrew"`, and
      `"beverageParameters"`. Replies arrive as `BeverageRequestResponse`,
      accompanied by unsolicited `StatusService` frames whose `"Response"`
      field is a JSON-encoded `MachineStatus` snapshot string.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import hashlib
import inspect
import ipaddress
import time
import json
import secrets
import socket
import ssl
import string
from typing import Any

from .const import (
    COMMAND_APP_ID,
    DEFAULT_BREW_PROFILE_ID,
    MSG_BEVERAGE_REQUEST,
    MSG_BEVERAGE_REQUEST_RESPONSE,
    MSG_MACHINE_UI,
    MSG_MACHINE_UI_RESPONSE,
    MSG_STATUS_SERVICE,
    TURN_OFF,
    TURN_ON,
)
from .redact import get_logger, sanitize_text

_LOGGER = get_logger(__name__)

LAN_WS_PORT = 443
LAN_WS_PATH = "/ws/lan2lan"
LAN_AUTH_MESSAGES: tuple[str, ...] = ("auth", "AUTH")

_VALID_TURN_MODES = frozenset({TURN_OFF, TURN_ON})
_ALNUM = string.ascii_letters + string.digits
_SSL_CTX: ssl.SSLContext | None = None


class LanError(Exception):
    """Base error for local LAN2LAN operations."""


class LanProtocolError(LanError):
    """Raised when a host address or frame violates the LAN2LAN protocol."""


class LanConnectionError(LanError):
    """Raised when establishing or authenticating LAN WS fails before command send."""


class LanAuthRejectedError(LanConnectionError):
    """Raised when the machine rejects the AUTH/auth handshake."""


class LanCertMismatchError(LanConnectionError):
    """Raised before sending auth when the peer TLS certificate fingerprint mismatches."""

    def __init__(self, message: str, *, expected: str | None = None, actual: str | None = None) -> None:
        super().__init__(message)
        self.expected = expected
        self.actual = actual


class LanCommandRejectedError(LanError):
    """Raised when the machine explicitly rejects a MachineUI command."""


class LanUncertainOutcomeError(LanError):
    """Raised when a command was sent over LAN2LAN, but confirmation failed."""


def validate_lan_host(host: str) -> str:
    """Validate and normalize a private/link-local IP literal for LAN2LAN."""
    if not isinstance(host, str):
        raise LanProtocolError("LAN host must be a string")
    if any(ord(ch) < 0x20 for ch in host):
        raise LanProtocolError("LAN host contains control characters")
    cleaned = host.strip()
    if not cleaned:
        raise LanProtocolError("LAN host is empty or invalid")
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1]
    try:
        addr = ipaddress.ip_address(cleaned)
    except ValueError as err:
        raise LanProtocolError(f"LAN host must be an IP literal: {cleaned!r}") from err

    if addr.is_multicast or addr.is_unspecified or addr.is_loopback:
        raise LanProtocolError(f"Refusing non-device LAN IP: {addr}")
    if not (addr.is_private or addr.is_link_local):
        raise LanProtocolError(f"Refusing non-local IP for LAN2LAN: {addr}")
    return str(addr)


def build_lan_ws_url(host: str, port: int = LAN_WS_PORT) -> str:
    """Build `wss://<host>:<port>/ws/lan2lan`, bracketing IPv6 literals."""
    normalized = validate_lan_host(host)
    addr = ipaddress.ip_address(normalized)
    host_part = f"[{normalized}]" if addr.version == 6 else normalized
    return f"wss://{host_part}:{port}{LAN_WS_PATH}"


def generate_request_id(length: int = 8) -> str:
    """Return a short alphanumeric RequestId compatible with MCL / STM32."""
    return "".join(secrets.choice(_ALNUM) for _ in range(length))


def build_auth_frame(*, serial_number: str, jwt: str, message: str = "auth") -> str:
    """Serialize the `/ws/lan2lan` authentication frame."""
    if message not in LAN_AUTH_MESSAGES:
        raise LanProtocolError(f"Unsupported LAN auth message: {message!r}")
    if not serial_number or not jwt:
        raise LanProtocolError("Serial number and JWT are required for LAN auth")
    return json.dumps(
        {"Message": message, "SerialNo": serial_number, "AuthToken": jwt},
        separators=(",", ":"),
    )


def _serialize_command_frame(
    body: dict[str, Any],
    *,
    request_id: str,
    connection_id: int | None = None,
) -> str:
    """Validate RequestId/ConnectionId and serialize one command payload."""
    if not isinstance(request_id, str) or not request_id:
        raise LanProtocolError("RequestId must be a non-empty string")
    if connection_id is not None:
        if not isinstance(connection_id, int) or isinstance(connection_id, bool):
            raise LanProtocolError(f"Invalid ConnectionId: {connection_id!r}")
        body["ConnectionId"] = connection_id
    return json.dumps(body, separators=(",", ":"))


def build_machine_ui_frame(
    *,
    turn_on_off: int,
    request_id: str,
    connection_id: int | None = None,
) -> str:
    """Serialize a `MachineUI` power command for LAN2LAN or AWS IoT MQTT."""
    if turn_on_off not in _VALID_TURN_MODES or isinstance(turn_on_off, bool):
        raise LanProtocolError(f"Invalid TurnOnOff mode: {turn_on_off!r}")
    return _serialize_command_frame(
        {
            "AppId": COMMAND_APP_ID,
            "Message": MSG_MACHINE_UI,
            "TurnOnOff": turn_on_off,
            "RequestId": request_id,
        },
        request_id=request_id,
        connection_id=connection_id,
    )


def build_beverage_request_frame(
    *,
    recipe_id: int,
    request_id: str,
    profile_id: int = DEFAULT_BREW_PROFILE_ID,
    beverage_id: int | None = None,
    custom: bool = False,
    save: bool = False,
    stop_step: int = 0,
    stop_brew: bool = False,
    beverage_parameters: dict[str, int] | None = None,
    connection_id: int | None = None,
) -> str:
    """Serialize a `BeverageRequest` brew or stop command for LAN2LAN or MQTT."""
    if not isinstance(recipe_id, int) or isinstance(recipe_id, bool) or recipe_id < 0:
        raise LanProtocolError(f"Invalid RecipeId: {recipe_id!r}")
    if not isinstance(profile_id, int) or isinstance(profile_id, bool) or profile_id < 0:
        raise LanProtocolError(f"Invalid ProfileId: {profile_id!r}")
    bev_id = recipe_id if beverage_id is None else beverage_id
    if not isinstance(bev_id, int) or isinstance(bev_id, bool) or bev_id < 0:
        raise LanProtocolError(f"Invalid BeverageId: {bev_id!r}")
    if not isinstance(stop_step, int) or isinstance(stop_step, bool) or stop_step < 0:
        raise LanProtocolError(f"Invalid StopStep: {stop_step!r}")
    for flag_name, flag_val in (("Custom", custom), ("Save", save), ("StopBrew", stop_brew)):
        if not isinstance(flag_val, bool):
            raise LanProtocolError(f"Invalid {flag_name} flag: {flag_val!r}")

    clean_params: dict[str, int] = {}
    if beverage_parameters is not None:
        if not isinstance(beverage_parameters, dict):
            raise LanProtocolError("beverageParameters must be a mapping")
        for key, val in beverage_parameters.items():
            if not isinstance(key, str) or not key:
                raise LanProtocolError(f"Invalid beverageParameters key: {key!r}")
            if not isinstance(val, int) or isinstance(val, bool) or val < 0:
                raise LanProtocolError(f"Invalid beverageParameters[{key!r}] value: {val!r}")
            clean_params[key] = val

    return _serialize_command_frame(
        {
            "AppId": COMMAND_APP_ID,
            "Message": MSG_BEVERAGE_REQUEST,
            "RequestId": request_id,
            "RecipeId": recipe_id,
            "BeverageId": bev_id,
            "ProfileId": profile_id,
            "Custom": custom,
            "Save": save,
            "StopStep": stop_step,
            "StopBrew": stop_brew,
            "beverageParameters": clean_params,
        },
        request_id=request_id,
        connection_id=connection_id,
    )


def parse_lan_message(raw: str | bytes) -> dict[str, Any]:
    """Decode one JSON object frame from `/ws/lan2lan`."""
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        data = json.loads(raw)
    except (UnicodeDecodeError, TypeError, ValueError, RecursionError) as err:
        raise LanProtocolError(f"Invalid JSON frame from LAN endpoint: {err}") from err
    if not isinstance(data, dict):
        raise LanProtocolError(f"Expected JSON object frame, got {type(data).__name__}")
    return data


def parse_auth_response(payload: dict[str, Any]) -> int:
    """Validate an `auth`/`AUTH` reply and return its integer ConnectionId."""
    response = payload.get("Response")
    if response != "OK":
        reason = payload.get("Reason") or payload.get("Error") or response
        raise LanAuthRejectedError(f"LAN auth rejected: {str(reason)[:120]}")
    conn_id = payload.get("ConnectionId")
    if not isinstance(conn_id, int) or isinstance(conn_id, bool):
        raise LanProtocolError("LAN auth OK response missing numeric ConnectionId")
    return conn_id


def _check_response_status(payload: dict[str, Any], *, action_label: str) -> None:
    """Raise LanCommandRejectedError when Response != 'OK'."""
    if payload.get("Response") != "OK":
        reason = payload.get("ErrorDescription") or payload.get("Reason") or payload.get("Response")
        clean_reason = sanitize_text(str(reason))[:120]
        raise LanCommandRejectedError(f"Machine rejected {action_label}: {clean_reason}")


def parse_machine_ui_response(
    payload: dict[str, Any],
    *,
    expected_request_id: str,
    expected_turn_on_off: int | None = None,
) -> bool:
    """Inspect one frame for matching MachineUIResponse.

    Returns:
        True when the matching `MachineUIResponse` reports `Response == "OK"`.
        False when the frame is unrelated (different Message or RequestId).

    Raises:
        LanCommandRejectedError: When the matching reply indicates failure.
    """
    if payload.get("Message") != MSG_MACHINE_UI_RESPONSE:
        return False
    if str(payload.get("RequestId", "")) != expected_request_id:
        return False
    if expected_turn_on_off is not None and payload.get("TurnOnOff") not in (None, expected_turn_on_off):
        return False
    _check_response_status(payload, action_label="power command")
    return True


def parse_beverage_request_response(
    payload: dict[str, Any],
    *,
    expected_request_id: str,
) -> bool:
    """Inspect one frame for matching BeverageRequestResponse."""
    if payload.get("Message") != MSG_BEVERAGE_REQUEST_RESPONSE:
        return False
    if str(payload.get("RequestId", "")) != expected_request_id:
        return False
    _check_response_status(payload, action_label="beverage command")
    return True


def parse_status_service(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Decode unsolicited `StatusService` frames carrying a JSON status snapshot string."""
    if payload.get("Message") != MSG_STATUS_SERVICE:
        return None
    raw = payload.get("Response")
    if isinstance(raw, dict):
        return dict(raw)
    if not isinstance(raw, str):
        return None
    try:
        decoded = json.loads(raw)
    except (TypeError, ValueError, RecursionError):
        return None
    return decoded if isinstance(decoded, dict) else None


def _build_trust_all_ssl_context() -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


async def _get_ssl_context() -> ssl.SSLContext:
    global _SSL_CTX
    if _SSL_CTX is None:
        _SSL_CTX = await asyncio.to_thread(_build_trust_all_ssl_context)
    return _SSL_CTX


def _auth_order(preferred_auth: str | None) -> tuple[str, ...]:
    if preferred_auth in LAN_AUTH_MESSAGES:
        other = [m for m in LAN_AUTH_MESSAGES if m != preferred_auth]
        return (preferred_auth, *other)
    return LAN_AUTH_MESSAGES


async def _dispatch_status_callback(
    on_status: Callable[[dict[str, Any]], Any] | None,
    status_update: dict[str, Any],
) -> None:
    """Invoke optional sync/async StatusService callback safely."""
    if on_status is None:
        return
    try:
        result = on_status(status_update)
        if inspect.isawaitable(result):
            await result
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Ignoring StatusService callback failure: %s", err)


def _configure_lan_keepalive(ws: Any) -> None:
    """Enable TCP keepalive on the upgraded WebSocket transport socket."""
    get_extra = getattr(ws, "get_extra_info", None)
    if not callable(get_extra):
        return
    sock = get_extra("socket")
    if sock is None or not hasattr(sock, "setsockopt"):
        return
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        idle = getattr(socket, "TCP_KEEPIDLE", getattr(socket, "TCP_KEEPALIVE", None))
        if idle is not None:
            sock.setsockopt(socket.IPPROTO_TCP, idle, 20)
        intvl = getattr(socket, "TCP_KEEPINTVL", None)
        if intvl is not None:
            sock.setsockopt(socket.IPPROTO_TCP, intvl, 10)
        cnt = getattr(socket, "TCP_KEEPCNT", None)
        if cnt is not None:
            sock.setsockopt(socket.IPPROTO_TCP, cnt, 3)
    except OSError as err:
        _LOGGER.debug("Could not enable TCP keepalive on LAN socket: %s", err)


def _extract_peer_cert_sha256(ws: Any) -> str | None:
    """Return lowercase SHA-256 hex digest of the peer TLS leaf certificate, if available."""
    get_extra = getattr(ws, "get_extra_info", None)
    if not callable(get_extra):
        return None
    ssl_obj = get_extra("ssl_object")
    if ssl_obj is None or not hasattr(ssl_obj, "getpeercert"):
        return None
    try:
        der = ssl_obj.getpeercert(binary_form=True)
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(der, (bytes, bytearray)) or not der:
        return None
    return hashlib.sha256(bytes(der)).hexdigest()


async def _open_and_authenticate_ws(
    session: Any,
    *,
    host: str,
    serial_number: str,
    jwt: str,
    preferred_auth: str | None = None,
    expected_cert_sha256: str | None = None,
    on_cert_mismatch: Callable[[str | None], Any] | None = None,
    timeout: float = 8.0,
) -> tuple[Any, int, str, str | None]:
    """Open `wss://<host>:443/ws/lan2lan` (`heartbeat=None`), verify TOFU cert, and auth."""
    import aiohttp

    url = build_lan_ws_url(host)
    ssl_ctx = await _get_ssl_context()
    last_auth_err: LanAuthRejectedError | None = None
    expected_clean = expected_cert_sha256.strip().casefold() if expected_cert_sha256 else None

    for auth_msg in _auth_order(preferred_auth):
        ws = None
        close_ws = True
        try:
            ws = await asyncio.wait_for(
                session.ws_connect(
                    url,
                    ssl=ssl_ctx,
                    heartbeat=None,
                    timeout=aiohttp.ClientWSTimeout(ws_close=5.0),
                ),
                timeout=timeout,
            )
            _configure_lan_keepalive(ws)
            observed_sha256 = _extract_peer_cert_sha256(ws)
            if expected_clean is not None and observed_sha256 != expected_clean:
                if on_cert_mismatch is not None:
                    await _dispatch_status_callback(on_cert_mismatch, observed_sha256)
                raise LanCertMismatchError(
                    "LAN TLS certificate fingerprint mismatch; refusing to send session token.",
                    expected=expected_clean,
                    actual=observed_sha256,
                )

            await ws.send_str(build_auth_frame(serial_number=serial_number, jwt=jwt, message=auth_msg))
            auth_raw = await asyncio.wait_for(ws.receive(), timeout=timeout)
            if auth_raw.type not in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                raise LanConnectionError(f"Unexpected LAN auth WS frame type: {auth_raw.type!r}")
            auth_payload = parse_lan_message(auth_raw.data)
            conn_id = parse_auth_response(auth_payload)
            close_ws = False
            return ws, conn_id, auth_msg, observed_sha256
        except LanAuthRejectedError as err:
            last_auth_err = err
            continue
        except (LanProtocolError, LanConnectionError):
            raise
        except (aiohttp.ClientError, TimeoutError, OSError) as err:
            raise LanConnectionError(sanitize_text(f"LAN WebSocket connection failed: {err}")) from None
        finally:
            if close_ws and ws is not None:
                try:
                    await ws.close()
                except Exception:  # noqa: BLE001
                    pass

    assert last_auth_err is not None
    raise last_auth_err


async def async_send_lan_command(
    session: Any,
    *,
    host: str,
    serial_number: str,
    jwt: str,
    frame_builder: Callable[[int], str],
    response_matcher: Callable[[dict[str, Any]], bool],
    on_status: Callable[[dict[str, Any]], Any] | None = None,
    action_label: str = "command",
    preferred_auth: str | None = None,
    expected_cert_sha256: str | None = None,
    on_cert_fingerprint: Callable[[str], Any] | None = None,
    on_cert_mismatch: Callable[[str | None], Any] | None = None,
    timeout: float = 8.0,
) -> str:
    """Authenticate over `/ws/lan2lan`, send one command frame, and await reply.

    Forwards unsolicited `StatusService` frames to `on_status`, never sends WS PING
    frames (`heartbeat=None`), and never retries after the command frame is sent.
    Returns the `auth`/`AUTH` spelling that succeeded.
    """
    import aiohttp

    ws, conn_id, auth_msg, observed_sha256 = await _open_and_authenticate_ws(
        session,
        host=host,
        serial_number=serial_number,
        jwt=jwt,
        preferred_auth=preferred_auth,
        expected_cert_sha256=expected_cert_sha256,
        on_cert_mismatch=on_cert_mismatch,
        timeout=timeout,
    )
    if not expected_cert_sha256 and observed_sha256 and on_cert_fingerprint is not None:
        await _dispatch_status_callback(on_cert_fingerprint, observed_sha256)
    try:
        cmd_frame = frame_builder(conn_id)
        await ws.send_str(cmd_frame)

        # Command is now on the wire: any subsequent transport failure
        # must be treated as an uncertain physical outcome (never retry).
        try:
            loop = asyncio.get_running_loop()
            deadline = loop.time() + timeout
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    raise LanUncertainOutcomeError(
                        f"LAN {action_label} sent, but response timed out; check appliance before retrying."
                    )
                msg = await asyncio.wait_for(ws.receive(), timeout=remaining)
                if msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSING):
                    raise LanUncertainOutcomeError(
                        f"LAN connection closed after sending {action_label}; check appliance before retrying."
                    )
                if msg.type not in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                    continue
                try:
                    reply = parse_lan_message(msg.data)
                except LanProtocolError as err:
                    _LOGGER.debug("Ignoring malformed LAN frame while awaiting reply: %s", err)
                    continue
                status_update = parse_status_service(reply)
                if status_update is not None:
                    await _dispatch_status_callback(on_status, status_update)
                    continue
                if response_matcher(reply):
                    return auth_msg
        except (aiohttp.ClientError, TimeoutError, OSError) as err:
            raise LanUncertainOutcomeError(
                sanitize_text(f"LAN reply failed after sending {action_label}: {err}")
            ) from None
    finally:
        try:
            await ws.close()
        except Exception:  # noqa: BLE001
            pass


class Lan2LanClient:
    """Persistent `/ws/lan2lan` listener for live `StatusService` pushes and fast commands."""

    _RECONNECT_INITIAL = 5.0
    _RECONNECT_MAX = 60.0

    def __init__(
        self,
        session_getter: Callable[[], Any],
        *,
        serial_number: str | None,
        token_getter: Callable[[bool], Awaitable[str]],
        on_status: Callable[[dict[str, Any]], Any],
        preferred_auth: str | None = None,
        expected_cert_sha256: str | None = None,
        on_cert_fingerprint: Callable[[str], Any] | None = None,
        on_cert_mismatch: Callable[[str | None], Any] | None = None,
    ) -> None:
        self._session_getter = session_getter
        self._serial_number = serial_number
        self._token_getter = token_getter
        self._on_status = on_status
        self.preferred_auth = preferred_auth
        self._expected_cert_sha256 = expected_cert_sha256
        self._on_cert_fingerprint = on_cert_fingerprint
        self._on_cert_mismatch = on_cert_mismatch

        self._host: str | None = None
        self._stopped = False
        self._ws: Any = None
        self._conn_id: int | None = None
        self._task: asyncio.Task[None] | None = None
        self._connecting = False
        self._connected_event = asyncio.Event()
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._unsolicited_status_count = 0
        self._last_connect_mono: float | None = None
        self._last_disconnect_mono: float | None = None

    def get_diagnostics(self) -> dict[str, Any]:
        """Return redacted runtime diagnostics for the persistent LAN2LAN client."""
        return {
            "connected": self.is_connected,
            "unsolicited_status_count": self._unsolicited_status_count,
            "last_connect_mono": self._last_connect_mono,
            "last_disconnect_mono": self._last_disconnect_mono,
        }

    @property
    def is_connected(self) -> bool:
        return (
            self._ws is not None
            and not getattr(self._ws, "closed", False)
            and self._conn_id is not None
        )

    def _fail_pending(self, reason: str) -> None:
        for req_id, fut in list(self._pending.items()):
            self._pending.pop(req_id, None)
            if not fut.done():
                fut.set_exception(LanUncertainOutcomeError(reason))

    def update_cert_sha256(self, cert_sha256: str | None) -> None:
        """Update or clear the expected pinned peer TLS certificate SHA-256."""
        self._expected_cert_sha256 = cert_sha256

    def update_host(self, host: str | None) -> None:
        """Start or retarget the persistent LAN2LAN listener when LanIpAddress changes."""
        if self._stopped or not self._serial_number:
            return
        if not isinstance(host, str) or not host.strip():
            return
        try:
            clean_host = validate_lan_host(host)
        except LanProtocolError:
            return

        if clean_host == self._host and self._task is not None and not self._task.done():
            return

        self._host = clean_host
        self._connecting = True
        self._connected_event.clear()
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._task = asyncio.create_task(self._run_loop())

    async def async_wait_connected(self, timeout: float = 3.0) -> bool:
        """Wait briefly for an in-flight persistent connection attempt to finish auth."""
        if self.is_connected:
            return True
        if self._stopped or self._task is None or self._task.done() or not self._connecting:
            return False
        try:
            await asyncio.wait_for(self._connected_event.wait(), timeout=timeout)
        except TimeoutError:
            return False
        return self.is_connected

    async def async_stop(self) -> None:
        """Stop the persistent listener and close any active WebSocket."""
        self._stopped = True
        self._connecting = False
        task, self._task = self._task, None
        ws, self._ws, self._conn_id = self._ws, None, None
        self._connected_event.clear()
        self._fail_pending("LAN connection stopped after sending command; check appliance before retrying.")
        if ws is not None:
            try:
                await ws.close()
            except Exception:  # noqa: BLE001
                pass
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def async_send_command(
        self,
        *,
        request_id: str,
        frame_builder: Callable[[int], str],
        response_matcher: Callable[[dict[str, Any]], bool],
        action_label: str = "command",
        timeout: float = 8.0,
    ) -> bool:
        """Send a command on the open persistent WS if connected; returns False if unavailable."""
        if not self.is_connected:
            return False

        ws = self._ws
        conn_id = self._conn_id
        assert ws is not None and conn_id is not None

        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[request_id] = fut
        try:
            cmd_frame = frame_builder(conn_id)
            try:
                await ws.send_str(cmd_frame)
            except Exception as err:  # noqa: BLE001
                raise LanUncertainOutcomeError(
                    sanitize_text(f"LAN send failed for {action_label}: {err}")
                ) from None

            try:
                reply = await asyncio.wait_for(fut, timeout=timeout)
            except TimeoutError:
                raise LanUncertainOutcomeError(
                    f"LAN {action_label} sent, but response timed out; check appliance before retrying."
                ) from None
            try:
                matched = response_matcher(reply)
            except LanUncertainOutcomeError:
                raise
            except LanProtocolError as err:
                raise LanUncertainOutcomeError(
                    sanitize_text(f"LAN {action_label} reply failed validation: {err}")
                ) from None
            if not matched:
                raise LanUncertainOutcomeError(
                    f"LAN {action_label} received mismatched reply; check appliance before retrying."
                )
            return True
        finally:
            self._pending.pop(request_id, None)

    async def _run_loop(self) -> None:
        import aiohttp

        backoff = self._RECONNECT_INITIAL
        while not self._stopped and self._host and self._serial_number:
            ws = None
            try:
                session = self._session_getter()
                self._connecting = True
                try:
                    jwt = await self._token_getter(False)
                    try:
                        ws, conn_id, auth_msg, observed_sha256 = await _open_and_authenticate_ws(
                            session,
                            host=self._host,
                            serial_number=self._serial_number,
                            jwt=jwt,
                            preferred_auth=self.preferred_auth,
                            expected_cert_sha256=self._expected_cert_sha256,
                            on_cert_mismatch=self._on_cert_mismatch,
                        )
                    except LanAuthRejectedError:
                        fresh_jwt = await self._token_getter(True)
                        ws, conn_id, auth_msg, observed_sha256 = await _open_and_authenticate_ws(
                            session,
                            host=self._host,
                            serial_number=self._serial_number,
                            jwt=fresh_jwt,
                            preferred_auth=self.preferred_auth,
                            expected_cert_sha256=self._expected_cert_sha256,
                            on_cert_mismatch=self._on_cert_mismatch,
                        )
                finally:
                    self._connecting = False

                if not self._expected_cert_sha256 and observed_sha256:
                    self._expected_cert_sha256 = observed_sha256
                    if self._on_cert_fingerprint is not None:
                        await _dispatch_status_callback(self._on_cert_fingerprint, observed_sha256)

                self.preferred_auth = auth_msg
                self._ws = ws
                self._conn_id = conn_id
                self._connected_event.set()
                backoff = self._RECONNECT_INITIAL
                self._last_connect_mono = round(time.monotonic(), 3)
                _LOGGER.debug(
                    "Persistent LAN2LAN connected (ConnectionId=%d, mono=%.3f)",
                    conn_id,
                    self._last_connect_mono,
                )

                while not self._stopped:
                    msg = await ws.receive()
                    if msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSING):
                        break
                    if msg.type not in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                        continue
                    try:
                        reply = parse_lan_message(msg.data)
                    except LanProtocolError as err:
                        _LOGGER.debug("Ignoring malformed persistent LAN frame: %s", err)
                        continue

                    status_update = parse_status_service(reply)
                    if status_update is not None:
                        if not self._pending:
                            self._unsolicited_status_count += 1
                            _LOGGER.debug(
                                "Persistent LAN2LAN unsolicited StatusService #%d (mono=%.3f)",
                                self._unsolicited_status_count,
                                time.monotonic(),
                            )
                        await _dispatch_status_callback(self._on_status, status_update)
                        continue

                    req_id = reply.get("RequestId")
                    if isinstance(req_id, str):
                        fut = self._pending.get(req_id)
                        if fut is not None and not fut.done():
                            fut.set_result(reply)
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug(
                    "Persistent LAN2LAN disconnected (%s); retrying in %.0fs",
                    sanitize_text(err),
                    backoff,
                )
            finally:
                self._ws = None
                self._conn_id = None
                self._connected_event.clear()
                self._fail_pending(
                    "LAN connection closed after sending command; check appliance before retrying."
                )
                if ws is not None:
                    self._last_disconnect_mono = round(time.monotonic(), 3)
                    _LOGGER.debug(
                        "Persistent LAN2LAN disconnected (mono=%.3f, unsolicited_frames=%d)",
                        self._last_disconnect_mono,
                        self._unsolicited_status_count,
                    )
                    try:
                        await ws.close()
                    except Exception:  # noqa: BLE001
                        pass

            if not self._stopped:
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, self._RECONNECT_MAX)


async def async_send_lan_machine_ui(
    session: Any,
    *,
    host: str,
    serial_number: str,
    jwt: str,
    turn_on_off: int,
    request_id: str,
    on_status: Callable[[dict[str, Any]], Any] | None = None,
    preferred_auth: str | None = None,
    expected_cert_sha256: str | None = None,
    on_cert_fingerprint: Callable[[str], Any] | None = None,
    on_cert_mismatch: Callable[[str | None], Any] | None = None,
    timeout: float = 8.0,
) -> str:
    """Authenticate over `/ws/lan2lan`, send one MachineUI frame, await OK reply."""
    return await async_send_lan_command(
        session,
        host=host,
        serial_number=serial_number,
        jwt=jwt,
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
        on_status=on_status,
        action_label="power command",
        preferred_auth=preferred_auth,
        expected_cert_sha256=expected_cert_sha256,
        on_cert_fingerprint=on_cert_fingerprint,
        on_cert_mismatch=on_cert_mismatch,
        timeout=timeout,
    )


async def async_send_lan_beverage_request(
    session: Any,
    *,
    host: str,
    serial_number: str,
    jwt: str,
    recipe_id: int,
    request_id: str,
    profile_id: int = DEFAULT_BREW_PROFILE_ID,
    beverage_id: int | None = None,
    custom: bool = False,
    save: bool = False,
    stop_step: int = 0,
    stop_brew: bool = False,
    beverage_parameters: dict[str, int] | None = None,
    on_status: Callable[[dict[str, Any]], Any] | None = None,
    preferred_auth: str | None = None,
    expected_cert_sha256: str | None = None,
    on_cert_fingerprint: Callable[[str], Any] | None = None,
    on_cert_mismatch: Callable[[str | None], Any] | None = None,
    timeout: float = 8.0,
) -> str:
    """Authenticate over `/ws/lan2lan`, send one BeverageRequest, await OK reply."""
    return await async_send_lan_command(
        session,
        host=host,
        serial_number=serial_number,
        jwt=jwt,
        frame_builder=lambda conn_id: build_beverage_request_frame(
            recipe_id=recipe_id,
            request_id=request_id,
            profile_id=profile_id,
            beverage_id=beverage_id,
            custom=custom,
            save=save,
            stop_step=stop_step,
            stop_brew=stop_brew,
            beverage_parameters=beverage_parameters,
            connection_id=conn_id,
        ),
        response_matcher=lambda reply: parse_beverage_request_response(
            reply,
            expected_request_id=request_id,
        ),
        on_status=on_status,
        action_label="beverage command",
        preferred_auth=preferred_auth,
        expected_cert_sha256=expected_cert_sha256,
        on_cert_fingerprint=on_cert_fingerprint,
        on_cert_mismatch=on_cert_mismatch,
        timeout=timeout,
    )
