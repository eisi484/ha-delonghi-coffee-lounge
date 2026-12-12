"""Button platform for De'Longhi Coffee Lounge (brew & stop brew actions)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import DeLonghiPushEntity
from .statistics import get_selectable_recipe_names


class _DeLonghiControlButton(DeLonghiPushEntity, ButtonEntity):
    """Base button entity sharing LAN/MQTT availability."""

    @property
    def available(self) -> bool:
        lan_ip = self._mqtt.data.get("status", {}).get("LanIpAddress")
        return bool(self._mqtt.connected or lan_ip)


class DeLonghiBrewButton(_DeLonghiControlButton):
    """Start brewing the recipe currently chosen in `select.recipe`."""

    _attr_translation_key = "brew"
    _attr_icon = "mdi:coffee"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_brew"

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        status = self._mqtt.data.get("status", {}).get("Status")
        return isinstance(status, str) and status.casefold() == "idle"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "selected_recipe": self._mqtt.selected_recipe,
            "profile_id": self._mqtt.selected_profile_id,
        }

    async def async_press(self) -> None:
        await self._mqtt.async_brew_beverage(
            recipe=self._mqtt.selected_recipe,
            profile_id=self._mqtt.selected_profile_id,
        )


class DeLonghiStopBrewButton(_DeLonghiControlButton):
    """Abort an active beverage dispensing operation (`StopBrew=true`)."""

    _attr_translation_key = "stop_brew"
    _attr_icon = "mdi:stop-circle-outline"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_stop_brew"

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        status_doc = self._mqtt.data.get("status", {})
        status = status_doc.get("Status")
        if isinstance(status, str) and status.casefold() == "busy":
            return True
        dispensing = status_doc.get("BeverageDispensing")
        return isinstance(dispensing, (int, float)) and dispensing > 0

    async def async_press(self) -> None:
        await self._mqtt.async_stop_brew(
            profile_id=self._mqtt.selected_profile_id,
        )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    mqtt_client = data["mqtt"]
    device_info = data["device_info"]

    entities: list[ButtonEntity] = [DeLonghiStopBrewButton(mqtt_client, device_info)]
    if get_selectable_recipe_names(mqtt_client.model, mqtt_client.data.get("drink_visibility")):
        entities.insert(0, DeLonghiBrewButton(mqtt_client, device_info))
    async_add_entities(entities)
