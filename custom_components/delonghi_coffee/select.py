"""Select entities for De'Longhi Coffee — writable MachineSettings.Editable fields."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import DeLonghiPushEntity


class DeLonghiSelectBase(DeLonghiPushEntity, SelectEntity):
    """Base class for De'Longhi select entities (writable via Shadow desired)."""

    def _editable(self) -> dict[str, Any]:
        return self._mqtt.data.get("settings", {}).get("Editable", {})

    def _caps(self) -> dict[str, Any]:
        return self._mqtt.data.get("capabilities", {})

    async def _async_set(self, patch: dict[str, Any]) -> None:
        await self.hass.async_add_executor_job(self._mqtt.publish_settings, patch)


class DeLonghiCoffeeTempSelect(DeLonghiSelectBase):
    """Coffee temperature: 0=Low, 1=Medium, 2=High."""

    _attr_translation_key = "coffee_temperature"
    _attr_icon = "mdi:thermometer"
    _LABELS = {0: "Low", 1: "Medium", 2: "High"}

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_coffee_temperature"

    @property
    def options(self) -> list[str]:
        cap_vals = self._caps().get("CoffeeTemperatures", [0, 1, 2])
        return [self._LABELS.get(v, str(v)) for v in cap_vals]

    @property
    def current_option(self) -> str | None:
        val = self._editable().get("CoffeeTemp")
        return self._LABELS.get(val, str(val)) if val is not None else None

    async def async_select_option(self, option: str) -> None:
        rev = {v: k for k, v in self._LABELS.items()}
        if option in rev:
            await self._async_set({"CoffeeTemp": rev[option]})


class DeLonghiAutoOffSelect(DeLonghiSelectBase):
    """Auto turn-off time in minutes."""

    _attr_translation_key = "auto_off_time"
    _attr_icon = "mdi:timer-off-outline"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_auto_off_time"

    @staticmethod
    def _format_minutes(minutes: int) -> str:
        if minutes >= 60 and minutes % 60 == 0:
            hours = minutes // 60
            return f"{hours} hour" if hours == 1 else f"{hours} hours"
        return f"{minutes} min"

    @property
    def options(self) -> list[str]:
        vals = self._caps().get("AutoTurnOffTimeInMinutes", [15, 30, 60, 180])
        return [self._format_minutes(v) for v in vals]

    @property
    def current_option(self) -> str | None:
        val = self._editable().get("AutoTurnOffTimeInMin")
        return self._format_minutes(val) if val is not None else None

    async def async_select_option(self, option: str) -> None:
        try:
            if "hour" in option:
                minutes = int(option.split()[0]) * 60
            else:
                minutes = int(option.replace(" min", "").strip())
        except (ValueError, IndexError):
            return
        await self._async_set({"AutoTurnOffTimeInMin": minutes})


class DeLonghiWaterHardnessSelect(DeLonghiSelectBase):
    """Water hardness level: 0=Soft, 1=Medium, 2=Hard, 3=Very Hard."""

    _attr_translation_key = "water_hardness"
    _attr_icon = "mdi:water-check"
    _LABELS = {0: "Soft", 1: "Medium", 2: "Hard", 3: "Very Hard"}

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_water_hardness"

    @property
    def options(self) -> list[str]:
        vals = self._caps().get("WaterHardness", [0, 1, 2, 3])
        return [self._LABELS.get(v, str(v)) for v in vals]

    @property
    def current_option(self) -> str | None:
        val = self._editable().get("WaterHardness")
        return self._LABELS.get(val, str(val)) if val is not None else None

    async def async_select_option(self, option: str) -> None:
        rev = {v: k for k, v in self._LABELS.items()}
        if option in rev:
            await self._async_set({"WaterHardness": rev[option]})


class DeLonghiGranulometrySelect(DeLonghiSelectBase):
    """Grind setting: dial 0.5 to 7.0 in 0.5 steps (internal value 1-14)."""

    _attr_translation_key = "grind_setting"
    _attr_icon = "mdi:coffee-outline"
    _OPTIONS = [f"{i / 2.0:.1f}" for i in range(1, 15)]

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_granulometry"

    @property
    def options(self) -> list[str]:
        return self._OPTIONS

    @property
    def current_option(self) -> str | None:
        settings = self._mqtt.data.get("settings", {})
        val = settings.get("Editable", {}).get("Granulometry")
        if val is None:
            val = settings.get("NotEditable", {}).get("Granulometry")
        return f"{val / 2.0:.1f}" if val is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        grinder = self._caps().get("Grinder")
        return {"grinder_type": grinder} if grinder is not None else {}

    async def async_select_option(self, option: str) -> None:
        try:
            internal_val = int(round(float(option) * 2.0))
        except ValueError:
            return
        await self._async_set({"Granulometry": internal_val})


class DeLonghiProfileSelect(DeLonghiSelectBase):
    """Active user profile (1-N)."""

    _attr_translation_key = "active_profile"
    _attr_icon = "mdi:account-circle-outline"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_active_profile"

    @property
    def options(self) -> list[str]:
        num = self._caps().get("MachineUserProfiles", 4)
        return [str(i) for i in range(1, num + 1)]

    @property
    def current_option(self) -> str | None:
        val = self._editable().get("SetProfile")
        return str(val) if val is not None else None

    async def async_select_option(self, option: str) -> None:
        try:
            val = int(option)
        except ValueError:
            return
        await self._async_set({"SetProfile": val})


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    mqtt_client = data["mqtt"]
    device_info = data["device_info"]

    async_add_entities(
        [
            DeLonghiCoffeeTempSelect(mqtt_client, device_info),
            DeLonghiAutoOffSelect(mqtt_client, device_info),
            DeLonghiWaterHardnessSelect(mqtt_client, device_info),
            DeLonghiGranulometrySelect(mqtt_client, device_info),
            DeLonghiProfileSelect(mqtt_client, device_info),
        ]
    )
