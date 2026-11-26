"""Binary sensors for De'Longhi Coffee (Coffee Lounge / Daedalus, MQTT push)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import DeLonghiPushEntity


class DeLonghiBinarySensorBase(DeLonghiPushEntity, BinarySensorEntity):
    """Base class for De'Longhi binary sensors."""


class DeLonghiConnectivitySensor(DeLonghiBinarySensorBase):
    """True while MQTT is connected and status shadow data has been received."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:coffee-maker"
    _attr_translation_key = "online"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_online"

    @property
    def is_on(self) -> bool:
        return bool(getattr(self._mqtt, "connected", False) and self._mqtt.data.get("status"))


class _DeLonghiStatusFlagSensor(DeLonghiBinarySensorBase):
    def __init__(
        self,
        mqtt_client: Any,
        device_info: dict[str, Any],
        *,
        section: str,
        field: str,
        unique_prefix: str,
        translation_key: str,
        icon: str,
        entity_category: EntityCategory | None = None,
    ) -> None:
        super().__init__(mqtt_client, device_info)
        self._section = section
        self._field = field
        self._attr_unique_id = f"{self._machine_name}_{unique_prefix}_{field.lower()}"
        self._attr_translation_key = translation_key
        self._attr_icon = icon
        if entity_category is not None:
            self._attr_entity_category = entity_category

    @property
    def is_on(self) -> bool | None:
        section_data = self._mqtt.data.get("status", {}).get(self._section, {})
        val = section_data.get(self._field)
        return bool(val) if val is not None else None


class DeLonghiAlarmSensor(_DeLonghiStatusFlagSensor):
    """Binary sensor for a single alarm flag under MachineStatus.alarms."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(
        self,
        mqtt_client: Any,
        device_info: dict[str, Any],
        field: str,
        translation_key: str,
        icon: str,
    ) -> None:
        super().__init__(
            mqtt_client,
            device_info,
            section="alarms",
            field=field,
            unique_prefix="alarm",
            translation_key=translation_key,
            icon=icon,
        )


ALARM_SENSORS: dict[str, tuple[str, str]] = {
    "Descale": ("alarm_descale", "mdi:water-alert"),
    "TankLevel": ("alarm_tank_level", "mdi:water-off"),
    "NoCoffee": ("alarm_no_coffee", "mdi:coffee-off"),
    "Waste": ("alarm_waste", "mdi:trash-can-outline"),
    "Filter": ("alarm_filter", "mdi:water-check"),
    "GroundFine": ("alarm_ground_fine", "mdi:grain"),
    "BrokenGrinder": ("alarm_broken_grinder", "mdi:alert-circle"),
    "BrewUnitClean": ("alarm_brew_unit_clean", "mdi:broom"),
    "Clean": ("alarm_clean", "mdi:spray-bottle"),
    "Drain": ("alarm_drain", "mdi:pipe-leak"),
    "Infuser": ("alarm_infuser", "mdi:coffee-maker-outline"),
    "MotorPos": ("alarm_motor_pos", "mdi:cog-off"),
    "HeaterNTC": ("alarm_heater_ntc", "mdi:thermometer-alert"),
    "Bubble": ("alarm_bubble", "mdi:chart-bubble"),
    "Imbocco": ("alarm_imbocco", "mdi:alert"),
    "Fan": ("alarm_fan", "mdi:fan-alert"),
    "Fridge": ("alarm_fridge", "mdi:fridge-alert"),
    "General": ("alarm_general", "mdi:alert-circle-outline"),
    "UIMemory": ("alarm_ui_memory", "mdi:memory"),
    "WifiDown": ("alarm_wifi_down", "mdi:wifi-off"),
    "TankPresence": ("alarm_tank_presence", "mdi:tray-alert"),
}


PERIPHERAL_SENSORS: dict[str, tuple[str, str, EntityCategory | None]] = {
    "WaterSpout": ("water_spout", "mdi:water-pump", None),
    "Jug": ("jug", "mdi:cup", None),
    "HotJug": ("hot_jug", "mdi:cup-outline", None),
    "TankPresence": ("tank_presence", "mdi:tray-full", None),
    "WaterTankLow": ("water_tank_low", "mdi:water-alert", None),
    "DripPresence": ("drip_presence", "mdi:tray", None),
    "Switch": ("switch", "mdi:toggle-switch", EntityCategory.DIAGNOSTIC),
    "Grinder1ZSW": ("grinder", "mdi:coffee-outline", EntityCategory.DIAGNOSTIC),
    "MotDwSw": ("brew_unit_down", "mdi:arrow-down-bold-box-outline", EntityCategory.DIAGNOSTIC),
    "MotUpSw": ("brew_unit_up", "mdi:arrow-up-bold-box-outline", EntityCategory.DIAGNOSTIC),
}


ACCESSORY_SENSORS: dict[str, tuple[str, str]] = {
    "Water": ("water_accessory", "mdi:cup-water"),
    "IDFHot": ("hot_frother", "mdi:coffee"),
    "CleanHot": ("hot_cleaning", "mdi:spray-bottle"),
    "IDFCold": ("cold_frother", "mdi:coffee-outline"),
    "CleanCold": ("cold_cleaning", "mdi:spray-bottle"),
    "SteamWand": ("steam_wand", "mdi:kettle-steam"),
}


class DeLonghiSettingsBinarySensor(DeLonghiBinarySensorBase):
    """Binary sensor for a user-configurable boolean in MachineSettings.Editable.UserConf."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        mqtt_client: Any,
        device_info: dict[str, Any],
        field: str,
        translation_key: str,
        icon: str,
    ) -> None:
        super().__init__(mqtt_client, device_info)
        self._field = field
        self._attr_unique_id = f"{self._machine_name}_setting_{field.lower()}"
        self._attr_translation_key = translation_key
        self._attr_icon = icon

    @property
    def is_on(self) -> bool | None:
        val = (
            self._mqtt.data.get("settings", {})
            .get("Editable", {})
            .get("UserConf", {})
            .get(self._field)
        )
        return bool(val) if val is not None else None


SETTINGS_BINARY_SENSORS: dict[str, tuple[str, str]] = {
    "SoundEnable": ("setting_sound", "mdi:volume-high"),
    "EnergySavingMode": ("setting_energy_saving", "mdi:leaf"),
    "CupWarmer": ("setting_cup_warmer", "mdi:cup-water"),
    "ShutoffOn": ("setting_auto_off", "mdi:power-sleep"),
    "DisableTurnON": ("setting_remote_lock", "mdi:lock"),
    "FilterInstall": ("setting_filter", "mdi:water-check"),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    mqtt_client = data["mqtt"]
    device_info = data["device_info"]

    entities: list[BinarySensorEntity] = [
        DeLonghiConnectivitySensor(mqtt_client, device_info),
    ]

    for field, (translation_key, icon) in ALARM_SENSORS.items():
        entities.append(
            DeLonghiAlarmSensor(mqtt_client, device_info, field, translation_key, icon)
        )

    for field, (translation_key, icon, category) in PERIPHERAL_SENSORS.items():
        entities.append(
            _DeLonghiStatusFlagSensor(
                mqtt_client,
                device_info,
                section="peripherals",
                field=field,
                unique_prefix="peripheral",
                translation_key=translation_key,
                icon=icon,
                entity_category=category,
            )
        )

    for field, (translation_key, icon) in ACCESSORY_SENSORS.items():
        entities.append(
            _DeLonghiStatusFlagSensor(
                mqtt_client,
                device_info,
                section="accessories",
                field=field,
                unique_prefix="accessory",
                translation_key=translation_key,
                icon=icon,
                entity_category=EntityCategory.DIAGNOSTIC,
            )
        )

    for field, (translation_key, icon) in SETTINGS_BINARY_SENSORS.items():
        entities.append(
            DeLonghiSettingsBinarySensor(mqtt_client, device_info, field, translation_key, icon)
        )

    async_add_entities(entities)
