"""Config flow and Options flow for De'Longhi Coffee (Coffee Lounge / Daedalus)."""

from __future__ import annotations

from collections import Counter
import secrets
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult

from .api import DeLonghiAPI, DeLonghiApiError, DeLonghiAuthError, extract_owned_devices
from .const import (
    CONF_ENABLE_STATISTICS,
    CONF_JWT,
    CONF_LAN_CERT_SHA256,
    CONF_MACHINE_NAME,
    CONF_MODEL,
    CONF_POOL,
    CONF_RESET_LAN_CERT,
    CONF_SERIAL_NUMBER,
    CONF_SESSION_SECRET,
    CONF_SESSION_TOKEN,
    CONF_WATER_PULSES_PER_LITER,
    DEFAULT_ENABLE_STATISTICS,
    DEFAULT_WATER_PULSES_PER_LITER,
    DOMAIN,
)
from .redact import get_logger

_LOGGER = get_logger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): str,
        vol.Required(CONF_PASSWORD): str,
    }
)

STEP_REAUTH_DATA_SCHEMA = vol.Schema({vol.Required(CONF_PASSWORD): str})


class DeLonghiOptionsFlow(config_entries.OptionsFlow):
    """Options for statistics polling and water volume calibration."""

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        if user_input is not None:
            if user_input.get(CONF_RESET_LAN_CERT):
                if CONF_LAN_CERT_SHA256 in self._entry.data:
                    new_data = {
                        k: v
                        for k, v in self._entry.data.items()
                        if k != CONF_LAN_CERT_SHA256
                    }
                    self.hass.config_entries.async_update_entry(self._entry, data=new_data)
                from homeassistant.helpers import issue_registry as ir

                ir.async_delete_issue(
                    self.hass,
                    DOMAIN,
                    f"lan_cert_mismatch_{self._entry.entry_id}",
                )
                entry_data = self.hass.data.get(DOMAIN, {}).get(self._entry.entry_id)
                if isinstance(entry_data, dict) and entry_data.get("mqtt") is not None:
                    entry_data["mqtt"].update_lan_cert_sha256(None)

            return self.async_create_entry(
                title="",
                data={
                    CONF_ENABLE_STATISTICS: bool(user_input[CONF_ENABLE_STATISTICS]),
                    CONF_WATER_PULSES_PER_LITER: int(user_input[CONF_WATER_PULSES_PER_LITER]),
                },
            )

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_ENABLE_STATISTICS,
                    default=bool(self._entry.options.get(CONF_ENABLE_STATISTICS, DEFAULT_ENABLE_STATISTICS)),
                ): bool,
                vol.Optional(
                    CONF_WATER_PULSES_PER_LITER,
                    default=int(
                        self._entry.options.get(CONF_WATER_PULSES_PER_LITER, DEFAULT_WATER_PULSES_PER_LITER)
                    ),
                ): vol.All(vol.Coerce(int), vol.Range(min=500, max=10000)),
                vol.Optional(CONF_RESET_LAN_CERT, default=False): bool,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)


class DeLonghiConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for De'Longhi Coffee (Coffee Lounge)."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> DeLonghiOptionsFlow:
        return DeLonghiOptionsFlow(config_entry)

    def __init__(self) -> None:
        super().__init__()
        self._api_factory = DeLonghiAPI
        self._reauth_entry: ConfigEntry | None = None
        self._pending_auth: dict[str, Any] = {}
        self._devices: dict[str, dict[str, Any]] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            password = user_input[CONF_PASSWORD]
            try:
                api = await self.hass.async_add_executor_job(
                    self._api_factory.from_password, email, password
                )
                devices = await self.hass.async_add_executor_job(api.get_devices)
            except DeLonghiAuthError:
                errors["base"] = "auth_failed"
            except DeLonghiApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error during De'Longhi config flow")
                errors["base"] = "unknown"
            else:
                owned = extract_owned_devices(devices)
                if not owned:
                    errors["base"] = "no_devices"
                else:
                    self._pending_auth = {
                        CONF_EMAIL: email,
                        CONF_POOL: api.pool,
                        CONF_SESSION_TOKEN: api.session_token,
                        CONF_SESSION_SECRET: api.session_secret,
                        CONF_JWT: api.jwt,
                    }
                    if len(owned) == 1:
                        return await self._create_entry_for_device(owned[0])
                    self._devices = {secrets.token_urlsafe(8): dev for dev in owned}
                    return await self.async_step_device()

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )

    async def async_step_device(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Select a machine when the account owns more than one."""
        if user_input is not None:
            selected = self._devices.get(user_input.get("device", ""))
            if selected is not None:
                return await self._create_entry_for_device(selected)

        titles = {
            key: str(dev.get("machineModel") or "De'Longhi Coffee Lounge")
            for key, dev in self._devices.items()
        }
        counts = Counter(titles.values())
        choices = {
            key: (
                f"{title} (…{str(self._devices[key].get('serialNumber', ''))[-4:]})"
                if counts[title] > 1 and self._devices[key].get("serialNumber")
                else title
            )
            for key, title in titles.items()
        }
        return self.async_show_form(
            step_id="device",
            data_schema=vol.Schema({vol.Required("device"): vol.In(choices)}),
        )

    async def _create_entry_for_device(self, device: dict[str, Any]) -> FlowResult:
        email = self._pending_auth[CONF_EMAIL]
        machine_name = device["machineName"]
        serial = str(device.get("serialNumber") or machine_name)
        model = device.get("machineModel")

        await self.async_set_unique_id(f"{email.casefold()}:{serial.casefold()}")
        self._abort_if_unique_id_configured()

        # Backward compatibility: single-machine entries previously used bare email as unique_id.
        for existing in self.hass.config_entries.async_entries(DOMAIN):
            if existing.data.get(CONF_EMAIL, "").casefold() == email.casefold() and existing.data.get(
                CONF_MACHINE_NAME, machine_name
            ) == machine_name:
                return self.async_abort(reason="already_configured")

        title = f"De'Longhi {model}" if model else "De'Longhi Coffee Lounge"
        data = {
            **self._pending_auth,
            CONF_MACHINE_NAME: machine_name,
            CONF_SERIAL_NUMBER: serial,
        }
        if model:
            data[CONF_MODEL] = model
        return self.async_create_entry(title=title, data=data)

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> FlowResult:
        self._reauth_entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        entry = self._reauth_entry

        if user_input is not None and entry is not None:
            email = entry.data[CONF_EMAIL]
            password = user_input[CONF_PASSWORD]
            preferred_pool = entry.data.get(CONF_POOL, "EU")
            try:
                api = await self.hass.async_add_executor_job(
                    self._api_factory.from_password, email, password, preferred_pool
                )
            except DeLonghiAuthError:
                errors["base"] = "auth_failed"
            except DeLonghiApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error during De'Longhi reauth")
                errors["base"] = "unknown"
            else:
                new_data = {
                    **entry.data,
                    CONF_POOL: api.pool,
                    CONF_SESSION_TOKEN: api.session_token,
                    CONF_SESSION_SECRET: api.session_secret,
                    CONF_JWT: api.jwt,
                }
                new_data.pop(CONF_PASSWORD, None)
                self.hass.config_entries.async_update_entry(entry, data=new_data)
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_REAUTH_DATA_SCHEMA,
            description_placeholders={"email": entry.data[CONF_EMAIL] if entry else ""},
            errors=errors,
        )
