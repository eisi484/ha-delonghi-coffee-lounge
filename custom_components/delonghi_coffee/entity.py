"""Shared base entity for all De'Longhi Coffee Lounge platforms."""

from __future__ import annotations

from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, MANUFACTURER, SIGNAL_UPDATE


class DeLonghiPushEntity(Entity):
    """Base entity listening to MQTT shadow push updates for one machine."""

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        self._mqtt = mqtt_client
        self._device_info = device_info
        self._machine_name: str = device_info["machineName"]

    async def async_added_to_hass(self) -> None:
        signal = SIGNAL_UPDATE.format(machine_name=self._machine_name)
        self.async_on_remove(
            async_dispatcher_connect(self.hass, signal, self._handle_update)
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def device_info(self) -> DeviceInfo:
        caps = self._mqtt.data.get("capabilities", {})
        model = self._device_info.get("machineModel") or caps.get("MachineModelUI")
        serial = caps.get("SN") or self._device_info.get("serialNumber")
        connections = {("mac", caps["MAC"])} if caps.get("MAC") else set()
        return DeviceInfo(
            identifiers={(DOMAIN, self._machine_name)},
            name="De'Longhi Coffee Lounge",
            manufacturer=MANUFACTURER,
            model=model,
            serial_number=serial,
            sw_version=caps.get("FWUIVersion"),
            hw_version=caps.get("FWMainboardVersion"),
            connections=connections,
        )
