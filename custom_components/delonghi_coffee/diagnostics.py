"""Diagnostics support for the De'Longhi Coffee (Coffee Lounge) integration."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN

REDACT_KEYS: set[str] = {
    "email",
    "password",
    "session_token",
    "sessionToken",
    "session_secret",
    "sessionSecret",
    "id_token",
    "jwt",
    "AuthToken",
    "apiKey",
    "uid",
    "uidSignature",
    "signatureTimestamp",
    "BlePassCode",
    "machineName",
    "machine_name",
    "serialNumber",
    "serial_number",
    "SN",
    "SKU",
    "sku",
    "MAC",
    "mac_address",
    "LanIpAddress",
}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    """Return a redacted diagnostics dump for a De'Longhi config entry."""
    entry_runtime_data = hass.data.get(DOMAIN, {}).get(entry.entry_id, {})

    mqtt_client = entry_runtime_data.get("mqtt")
    device_info = entry_runtime_data.get("device_info", {})

    mqtt_state: dict[str, Any] = {"configured": mqtt_client is not None}
    if mqtt_client is not None:
        shadow_snapshot = {
            k: asdict(v) if is_dataclass(v) and not isinstance(v, type) else v
            for k, v in mqtt_client.data.items()
        }
        lan_client = getattr(mqtt_client, "_lan_client", None)
        lan_diag = (
            lan_client.get_diagnostics()
            if lan_client is not None and hasattr(lan_client, "get_diagnostics")
            else None
        )
        status_history = list(getattr(mqtt_client, "_status_history", []))
        mqtt_state.update(
            {
                "connected": bool(getattr(mqtt_client, "connected", False)),
                "statistics_supported": getattr(mqtt_client, "statistics_supported", None),
                "shadow_data_present": {
                    "status": "status" in mqtt_client.data,
                    "capabilities": "capabilities" in mqtt_client.data,
                    "settings": "settings" in mqtt_client.data,
                    "statistics": "statistics" in mqtt_client.data,
                },
                "shadow_data": async_redact_data(shadow_snapshot, REDACT_KEYS),
                "status_history": async_redact_data(status_history, REDACT_KEYS),
                "lan_client": async_redact_data(lan_diag, REDACT_KEYS) if lan_diag is not None else None,
            }
        )

    return {
        "entry": {
            "version": entry.version,
            "data": async_redact_data(dict(entry.data), REDACT_KEYS),
            "options": async_redact_data(dict(entry.options), REDACT_KEYS),
        },
        "device_info": async_redact_data(dict(device_info), REDACT_KEYS),
        "mqtt": mqtt_state,
    }


async def async_get_device_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry,
    device: Any,
) -> dict[str, Any]:
    """Device-scoped diagnostics — same payload as entry-scoped."""
    return await async_get_config_entry_diagnostics(hass, entry)
