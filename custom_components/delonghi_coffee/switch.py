"""Switch platform for De'Longhi Coffee Lounge (verified MachineUI power control)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import DeLonghiPushEntity

_OFF_STATUSES = frozenset({"standby", "off"})


class DeLonghiPowerSwitch(DeLonghiPushEntity, SwitchEntity):
    """Main machine power switch (TurnOnOff=2 ON / TurnOnOff=1 Standby via LAN2LAN or cloud MQTT)."""

    _attr_device_class = SwitchDeviceClass.SWITCH
    _attr_translation_key = "power"
    _attr_icon = "mdi:power"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_power"

    @property
    def available(self) -> bool:
        lan_ip = self._mqtt.data.get("status", {}).get("LanIpAddress")
        return bool(self._mqtt.connected or lan_ip)

    @property
    def is_on(self) -> bool | None:
        status = self._mqtt.data.get("status", {}).get("Status")
        if not isinstance(status, str) or not status:
            return None
        return status.casefold() not in _OFF_STATUSES

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._mqtt.async_set_power(turn_on=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._mqtt.async_set_power(turn_on=False)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    mqtt_client = data["mqtt"]
    device_info = data["device_info"]
    async_add_entities([DeLonghiPowerSwitch(mqtt_client, device_info)])
