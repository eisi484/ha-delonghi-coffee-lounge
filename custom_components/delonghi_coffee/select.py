"""Select platform for De'Longhi Coffee Lounge (recipe & user profile selection)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DEFAULT_BREW_PROFILE_ID, DOMAIN
from .entity import DeLonghiPushEntity
from .statistics import get_selectable_recipe_names, recipe_display_name, resolve_recipe_id

_DEFAULT_PROFILE_COUNT = 6


class DeLonghiRecipeSelect(DeLonghiPushEntity, SelectEntity, RestoreEntity):
    """Dropdown selector for the beverage to brew via `button.brew`."""

    _attr_translation_key = "recipe"
    _attr_icon = "mdi:coffee-maker-outline"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_recipe"

    @property
    def available(self) -> bool:
        return bool(self.options)

    @property
    def options(self) -> list[str]:
        lang = getattr(self.hass.config, "language", None) if self.hass else None
        return get_selectable_recipe_names(
            self._mqtt.model,
            self._mqtt.data.get("drink_visibility"),
            language=lang,
        )

    @property
    def current_option(self) -> str | None:
        opts = self.options
        if not opts:
            return None
        if self._mqtt.selected_recipe in opts:
            return self._mqtt.selected_recipe
        lang = getattr(self.hass.config, "language", None) if self.hass else None
        rid = resolve_recipe_id(self._mqtt.model, self._mqtt.selected_recipe)
        if rid is not None:
            localized = recipe_display_name(self._mqtt.model, rid, language=lang)
            if localized and localized in opts:
                self._mqtt.selected_recipe = localized
                return localized
        return "Espresso" if "Espresso" in opts else opts[0]

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state not in ("unknown", "unavailable", ""):
            lang = getattr(self.hass.config, "language", None) if self.hass else None
            rid = resolve_recipe_id(self._mqtt.model, last.state)
            localized = recipe_display_name(self._mqtt.model, rid, language=lang) if rid is not None else None
            self._mqtt.selected_recipe = localized or last.state

    async def async_select_option(self, option: str) -> None:
        if option not in self.options:
            raise ValueError(f"Unsupported recipe option: {option}")
        self._mqtt.selected_recipe = option
        self.async_write_ha_state()
        self._mqtt._dispatch_update()


class DeLonghiProfileSelect(DeLonghiPushEntity, SelectEntity, RestoreEntity):
    """Dropdown selector for the target machine user profile (1..N)."""

    _attr_translation_key = "profile"
    _attr_icon = "mdi:account-circle-outline"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_profile"

    @property
    def options(self) -> list[str]:
        raw_count = self._mqtt.data.get("capabilities", {}).get("UserProfiles")
        count = raw_count if isinstance(raw_count, int) and 1 <= raw_count <= 6 else _DEFAULT_PROFILE_COUNT
        return [str(i) for i in range(1, count + 1)]

    @property
    def current_option(self) -> str:
        opts = self.options
        current = str(self._mqtt.selected_profile_id)
        return current if current in opts else str(DEFAULT_BREW_PROFILE_ID)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state.isdigit():
            val = int(last.state)
            if 1 <= val <= 6:
                self._mqtt.selected_profile_id = val

    async def async_select_option(self, option: str) -> None:
        if option not in self.options:
            raise ValueError(f"Unsupported profile option: {option}")
        self._mqtt.selected_profile_id = int(option)
        self.async_write_ha_state()
        self._mqtt._dispatch_update()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    mqtt_client = data["mqtt"]
    device_info = data["device_info"]

    entities: list[SelectEntity] = [DeLonghiProfileSelect(mqtt_client, device_info)]
    if get_selectable_recipe_names(mqtt_client.model, mqtt_client.data.get("drink_visibility")):
        entities.insert(0, DeLonghiRecipeSelect(mqtt_client, device_info))
    async_add_entities(entities)
