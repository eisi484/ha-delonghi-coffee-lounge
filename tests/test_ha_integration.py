"""Home Assistant runtime tests for De'Longhi Coffee Lounge."""

from __future__ import annotations

import json
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

try:
    import pytest
    from homeassistant import config_entries
    from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
    from homeassistant.core import HomeAssistant
    from homeassistant.data_entry_flow import FlowResultType
    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.setup import async_setup_component
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    HAS_HA_TEST_DEPS = True
except ImportError:
    HAS_HA_TEST_DEPS = False


if HAS_HA_TEST_DEPS:
    from custom_components.delonghi_coffee import (
        DeLonghiMqttClient,
        SERVICE_BLE_PAIR,
        SERVICE_BREW,
        SERVICE_STOP_BREW,
    )
    from custom_components.delonghi_coffee.api import DeLonghiAuthError
    from custom_components.delonghi_coffee.button import (
        DeLonghiBrewButton,
        DeLonghiStopBrewButton,
    )
    from custom_components.delonghi_coffee.diagnostics import (
        async_get_config_entry_diagnostics,
    )
    from custom_components.delonghi_coffee.const import (
        CONF_JWT,
        CONF_MACHINE_NAME,
        CONF_MODEL,
        CONF_POOL,
        CONF_SERIAL_NUMBER,
        CONF_SESSION_SECRET,
        CONF_SESSION_TOKEN,
        DOMAIN,
    )

    @pytest.fixture(autouse=True)
    def auto_enable_custom_integrations(enable_custom_integrations):
        """Enable loading custom_components during pytest-homeassistant runs."""
        yield

    def _make_mock_api(
        *,
        email: str = "user@example.com",
        pool: str = "EU",
        session_token: str = "tok_123",
        session_secret: str = "sec_123",
        jwt: str = "jwt_123",
    ) -> MagicMock:
        api = MagicMock()
        api.email = email
        api.pool = pool
        api.session_token = session_token
        api.session_secret = session_secret
        api.jwt = jwt
        api.get_devices.return_value = {
            "ownedByMe": [
                {
                    "machineName": "ECAM47080_001",
                    "serialNumber": "SN47080",
                    "machineModel": "Eletta Ultra",
                }
            ]
        }
        return api

    async def test_config_flow_user_success(hass: HomeAssistant) -> None:
        """Test user config flow creates an entry on valid credentials."""
        mock_api = _make_mock_api()
        with (
            patch(
                "custom_components.delonghi_coffee.config_flow.DeLonghiAPI.from_password",
                return_value=mock_api,
            ),
            patch(
                "custom_components.delonghi_coffee.async_setup_entry",
                return_value=True,
            ),
        ):
            result = await hass.config_entries.flow.async_init(
                DOMAIN, context={"source": config_entries.SOURCE_USER}
            )
            assert result["type"] is FlowResultType.FORM
            assert result["step_id"] == "user"

            result = await hass.config_entries.flow.async_configure(
                result["flow_id"],
                user_input={
                    CONF_EMAIL: "user@example.com",
                    CONF_PASSWORD: "secret-password",
                },
            )

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["title"] == "De'Longhi Eletta Ultra"
        assert result["data"][CONF_EMAIL] == "user@example.com"
        assert result["data"][CONF_POOL] == "EU"
        assert result["data"][CONF_SESSION_TOKEN] == "tok_123"
        assert result["data"][CONF_SESSION_SECRET] == "sec_123"
        assert result["data"][CONF_JWT] == "jwt_123"
        assert result["data"][CONF_MACHINE_NAME] == "ECAM47080_001"
        assert result["data"][CONF_SERIAL_NUMBER] == "SN47080"
        assert result["data"][CONF_MODEL] == "Eletta Ultra"
        assert CONF_PASSWORD not in result["data"]

    async def test_config_flow_invalid_credentials(hass: HomeAssistant) -> None:
        """Test user config flow shows auth_failed on invalid credentials."""
        with patch(
            "custom_components.delonghi_coffee.config_flow.DeLonghiAPI.from_password",
            side_effect=DeLonghiAuthError("invalid credentials"),
        ):
            result = await hass.config_entries.flow.async_init(
                DOMAIN, context={"source": config_entries.SOURCE_USER}
            )
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"],
                user_input={
                    CONF_EMAIL: "user@example.com",
                    CONF_PASSWORD: "wrong-password",
                },
            )

        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "user"
        assert result["errors"] == {"base": "auth_failed"}

    async def test_config_flow_reauth_updates_entry(hass: HomeAssistant) -> None:
        """Test reauth flow updates tokens on existing config entry and reloads."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            unique_id="user@example.com:sn47080",
            title="De'Longhi Eletta Ultra",
            data={
                CONF_EMAIL: "user@example.com",
                CONF_POOL: "EU",
                CONF_SESSION_TOKEN: "old_tok",
                CONF_SESSION_SECRET: "old_sec",
                CONF_JWT: "old_jwt",
                CONF_MACHINE_NAME: "ECAM47080_001",
                CONF_SERIAL_NUMBER: "SN47080",
                CONF_MODEL: "Eletta Ultra",
            },
        )
        entry.add_to_hass(hass)

        new_api = _make_mock_api(
            session_token="new_tok",
            session_secret="new_sec",
            jwt="new_jwt",
        )
        with (
            patch(
                "custom_components.delonghi_coffee.config_flow.DeLonghiAPI.from_password",
                return_value=new_api,
            ),
            patch.object(
                hass.config_entries, "async_reload", new=AsyncMock(return_value=True)
            ) as mock_reload,
        ):
            result = await entry.start_reauth_flow(hass)
            assert result["type"] is FlowResultType.FORM
            assert result["step_id"] == "reauth_confirm"

            result = await hass.config_entries.flow.async_configure(
                result["flow_id"],
                user_input={CONF_PASSWORD: "new-password"},
            )

        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == "reauth_successful"
        assert entry.data[CONF_SESSION_TOKEN] == "new_tok"
        assert entry.data[CONF_SESSION_SECRET] == "new_sec"
        assert entry.data[CONF_JWT] == "new_jwt"
        mock_reload.assert_awaited_once_with(entry.entry_id)

    async def test_setup_unload_and_services_lifecycle(hass: HomeAssistant) -> None:
        """Test async_setup registers services once and setup/unload entry works cleanly."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            unique_id="user@example.com:sn47080",
            title="De'Longhi Eletta Ultra",
            data={
                CONF_EMAIL: "user@example.com",
                CONF_POOL: "EU",
                CONF_SESSION_TOKEN: "tok_123",
                CONF_SESSION_SECRET: "sec_123",
                CONF_JWT: "jwt_123",
                CONF_MACHINE_NAME: "ECAM47080_001",
                CONF_SERIAL_NUMBER: "SN47080",
                CONF_MODEL: "Eletta Ultra",
            },
        )
        entry.add_to_hass(hass)

        mock_api = _make_mock_api()
        mock_api.get_fresh_token.return_value = "jwt_123"

        with (
            patch(
                "custom_components.delonghi_coffee._async_prepare_api",
                new=AsyncMock(return_value=mock_api),
            ),
            patch(
                "custom_components.delonghi_coffee.DeLonghiMqttClient.async_start",
                new=AsyncMock(return_value=None),
            ) as mock_mqtt_start,
            patch(
                "custom_components.delonghi_coffee.DeLonghiMqttClient.async_stop",
                new=AsyncMock(return_value=None),
            ) as mock_mqtt_stop,
            patch(
                "custom_components.delonghi_coffee.DeLonghiMqttClient.request_statistics_refresh",
                return_value=None,
            ),
        ):
            assert await async_setup_component(hass, DOMAIN, {})
            await hass.async_block_till_done()

            # Services are registered by async_setup
            assert hass.services.has_service(DOMAIN, SERVICE_BLE_PAIR)
            assert hass.services.has_service(DOMAIN, SERVICE_BREW)
            assert hass.services.has_service(DOMAIN, SERVICE_STOP_BREW)

            assert entry.state is config_entries.ConfigEntryState.LOADED
            mock_mqtt_start.assert_awaited_once()

            # Unload entry cleanly
            assert await hass.config_entries.async_unload(entry.entry_id)
            await hass.async_block_till_done()
            assert entry.state is config_entries.ConfigEntryState.NOT_LOADED
            mock_mqtt_stop.assert_awaited_once()

            # Services remain registered after entry unload
            assert hass.services.has_service(DOMAIN, SERVICE_BLE_PAIR)
            assert hass.services.has_service(DOMAIN, SERVICE_BREW)
            assert hass.services.has_service(DOMAIN, SERVICE_STOP_BREW)

            # Calling a service when no entry is loaded raises HomeAssistantError
            with pytest.raises(HomeAssistantError):
                await hass.services.async_call(
                    DOMAIN,
                    SERVICE_BREW,
                    {"recipe": "Espresso"},
                    blocking=True,
                )

    async def test_mqtt_auto_reconnect_failures_and_long_disconnect_trigger_refresh_and_reauth(
        hass: HomeAssistant, caplog
    ) -> None:
        """Test 3 auto-reconnect failures or >5min disconnect rebuild client and trigger reauth."""
        mock_api = _make_mock_api()
        mock_api.get_fresh_token.return_value = "jwt_123"
        auth_failed = MagicMock()

        client = DeLonghiMqttClient(
            hass,
            mock_api,
            "ECAM47080_001",
            enable_statistics=False,
            on_auth_failed=auth_failed,
        )
        client.drink_visibility_supported = False

        captured: dict[str, object] = {}

        class FakeMqtt5Client:
            def __init__(self, options) -> None:
                captured["options"] = options

            def start(self) -> None:
                captured["options"].on_lifecycle_event_connection_success_fn(None)

            def stop(self) -> None:
                return None

            def subscribe(self, _pkt):
                fut = MagicMock()
                fut.result.return_value = None
                return fut

            def publish(self, _pkt) -> None:
                return None

        fake_mqtt5 = SimpleNamespace(
            Client=FakeMqtt5Client,
            ClientOptions=lambda **kwargs: SimpleNamespace(**kwargs),
            ConnectPacket=lambda **kwargs: SimpleNamespace(**kwargs),
            ClientSessionBehaviorType=SimpleNamespace(REJOIN_POST_SUCCESS="REJOIN_POST_SUCCESS"),
            SubscribePacket=lambda **kwargs: SimpleNamespace(**kwargs),
            Subscription=lambda **kwargs: SimpleNamespace(**kwargs),
            PublishPacket=lambda **kwargs: SimpleNamespace(**kwargs),
            QoS=SimpleNamespace(AT_LEAST_ONCE=1),
        )
        fake_io = SimpleNamespace(
            EventLoopGroup=lambda _n: MagicMock(),
            DefaultHostResolver=lambda _elg: MagicMock(),
            ClientBootstrap=lambda _elg, _hr: MagicMock(),
            ClientTlsContext=lambda _opts: MagicMock(),
            TlsContextOptions=lambda: MagicMock(),
        )

        fake_awscrt = SimpleNamespace(io=fake_io, mqtt5=fake_mqtt5)

        with (
            patch.dict(
                sys.modules,
                {
                    "awscrt": fake_awscrt,
                    "awscrt.io": fake_io,
                    "awscrt.mqtt5": fake_mqtt5,
                },
            ),
            patch.object(client, "_schedule_reconnect_on_loop") as mock_sched,
        ):
            await hass.async_add_executor_job(client._connect_blocking)
            opts = captured["options"]

            # 1) Two non-CONNACK failures (e.g. WS 401) should not rebuild yet
            err_data = SimpleNamespace(exception=RuntimeError("WS upgrade 401"))
            opts.on_lifecycle_event_connection_failure_fn(err_data)
            opts.on_lifecycle_event_connection_failure_fn(err_data)
            await hass.async_block_till_done()
            assert mock_sched.call_count == 0
            assert client._force_refresh_next is False

            # 2) Third failure triggers _force_refresh_next + client rebuild
            opts.on_lifecycle_event_connection_failure_fn(err_data)
            await hass.async_block_till_done()
            assert client._force_refresh_next is True
            mock_sched.assert_called_once_with(1)

            # 3) Reset state on on_success and verify >5 min disconnect logs WARNING once
            mock_sched.reset_mock()
            opts.on_lifecycle_event_connection_success_fn(None)
            assert client._long_disconnect_warned is False
            assert client._auto_reconnect_failures == 0

            opts.on_lifecycle_event_disconnection_fn(SimpleNamespace(exception=None, disconnect_packet=None))
            client._disconnected_at -= 301.0
            opts.on_lifecycle_event_connection_failure_fn(err_data)
            await hass.async_block_till_done()

            assert client._long_disconnect_warned is True
            assert client._force_refresh_next is True
            mock_sched.assert_called_once_with(1)
            assert "disconnected for >5 minutes" in caplog.text

            # 4) Reconnect with DeLonghiAuthError triggers reauth callback
            mock_api.get_fresh_token.side_effect = DeLonghiAuthError("session expired")
            await client._async_reconnect()
            await hass.async_block_till_done()
            auth_failed.assert_called_once()

    async def test_button_availability_by_status(hass: HomeAssistant) -> None:
        """Test brew and stop_brew button availability across machine statuses."""
        mock_api = _make_mock_api()
        client = DeLonghiMqttClient(hass, mock_api, "ECAM47080_001", enable_statistics=False)
        device_info = {"machineName": "ECAM47080_001", "serialNumber": "SN47080", "machineModel": "Eletta Ultra"}
        brew_btn = DeLonghiBrewButton(client, device_info)
        stop_btn = DeLonghiStopBrewButton(client, device_info)

        # Disconnected -> both unavailable
        client.connected = False
        client.data["status"] = {"Status": "Idle"}
        assert brew_btn.available is False
        assert stop_btn.available is False

        # Connected + Idle -> brew available, stop unavailable
        client.connected = True
        client.data["status"] = {"Status": "idle"}
        assert brew_btn.available is True
        assert stop_btn.available is False

        # Initialization / Standby -> both unavailable
        for status in ("Initialization", "Standby", "Unknown"):
            client.data["status"] = {"Status": status}
            assert brew_btn.available is False
            assert stop_btn.available is False

        # Busy -> brew unavailable, stop available
        client.data["status"] = {"Status": "Busy", "BeverageDispensing": 0}
        assert brew_btn.available is False
        assert stop_btn.available is True

        # BeverageDispensing > 0 also enables stop
        client.data["status"] = {"Status": "Idle", "BeverageDispensing": 25}
        assert stop_btn.available is True

    async def test_diagnostics_status_history_and_redaction(hass: HomeAssistant) -> None:
        """Test status history ring buffer in diagnostics does not leak IP or serial."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            unique_id="user@example.com:sn_secret_47080",
            title="De'Longhi Eletta Ultra",
            data={
                CONF_EMAIL: "user@example.com",
                CONF_POOL: "EU",
                CONF_SESSION_TOKEN: "tok_123",
                CONF_SESSION_SECRET: "sec_123",
                CONF_JWT: "jwt_123",
                CONF_MACHINE_NAME: "ECAM47080_SECRET_001",
                CONF_SERIAL_NUMBER: "SN_SECRET_47080",
                CONF_MODEL: "Eletta Ultra",
            },
        )
        entry.add_to_hass(hass)

        mock_api = _make_mock_api()
        client = DeLonghiMqttClient(
            hass,
            mock_api,
            "ECAM47080_SECRET_001",
            serial_number="SN_SECRET_47080",
            enable_statistics=False,
        )
        client._update_machine_status(
            {"Status": "Initialization", "LanIpAddress": "192.168.178.91"},
            source="mqtt:get/accepted",
            is_delta_update=False,
            shadow_version=1,
            shadow_timestamp=1000.0,
        )
        client._update_machine_status(
            {"Status": "Idle"},
            source="mqtt:update/accepted",
            is_delta_update=True,
            shadow_version=2,
            shadow_timestamp=1010.0,
        )
        hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
            "mqtt": client,
            "device_info": {
                "machineName": "ECAM47080_SECRET_001",
                "serialNumber": "SN_SECRET_47080",
                "machineModel": "Eletta Ultra",
            },
        }

        diag = await async_get_config_entry_diagnostics(hass, entry)
        history = diag["mqtt"]["status_history"]
        assert len(history) == 2
        assert history[-1]["old"] == "Initialization"
        assert history[-1]["new"] == "Idle"
        assert history[-1]["source"] == "mqtt:update/accepted"
        assert "lan_client" in diag["mqtt"]

        dumped = json.dumps(diag)
        assert "192.168.178.91" not in dumped
        assert "SN_SECRET_47080" not in dumped
        assert "ECAM47080_SECRET_001" not in dumped

    async def test_stale_mqtt_shadow_version_is_ignored(hass: HomeAssistant) -> None:
        """Test older MQTT shadow versions do not overwrite newer MachineStatus state."""
        mock_api = _make_mock_api()
        client = DeLonghiMqttClient(hass, mock_api, "ECAM47080_001", enable_statistics=False)

        def _pkt(topic: str, payload: dict) -> SimpleNamespace:
            return SimpleNamespace(
                publish_packet=SimpleNamespace(
                    topic=topic,
                    payload=json.dumps(payload).encode("utf-8"),
                )
            )

        topic_get = "$aws/things/ECAM47080_001/shadow/name/MachineStatus/get/accepted"
        topic_upd = "$aws/things/ECAM47080_001/shadow/name/MachineStatus/update/accepted"

        client._handle_publish(_pkt(topic_upd, {"version": 10, "timestamp": 200, "state": {"reported": {"Status": "Idle"}}}))
        client._handle_publish(_pkt(topic_get, {"version": 9, "timestamp": 190, "state": {"reported": {"Status": "Initialization"}}}))
        assert client.data["status"]["Status"] == "Idle"

    async def test_brew_precondition_error_translation_keys(hass: HomeAssistant) -> None:
        """Test async_brew_beverage raises translated HomeAssistantError per status."""
        mock_api = _make_mock_api()
        client = DeLonghiMqttClient(hass, mock_api, "ECAM47080_001", model="ECAM47080", enable_statistics=False)

        client.data["status"] = {"Status": "Initialization"}
        with pytest.raises(HomeAssistantError) as err_init:
            await client.async_brew_beverage(recipe="Espresso")
        assert err_init.value.translation_key == "brew_heating_up"

        client.data["status"] = {"Status": "Standby"}
        with pytest.raises(HomeAssistantError) as err_standby:
            await client.async_brew_beverage(recipe="Espresso")
        assert err_standby.value.translation_key == "brew_standby"
