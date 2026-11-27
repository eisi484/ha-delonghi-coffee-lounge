"""Switch entities for De'Longhi Coffee — UserConf boolean fields in MachineSettings.Editable."""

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


class DeLonghiSwitchBase(DeLonghiPushEntity, SwitchEntity):
    """Base for De'Longhi boolean switches (UserConf fields)."""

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
        self._attr_unique_id = f"{self._machine_name}_switch_{field.lower()}"
        self._attr_translation_key = translation_key
        self._attr_icon = icon

    def _user_conf(self) -> dict[str, Any]:
        return self._mqtt.data.get("settings", {}).get("Editable", {}).get("UserConf", {})

    @property
    def is_on(self) -> bool | None:
        val = self._user_conf().get(self._field)
        return bool(val) if val is not None else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.hass.async_add_executor_job(
            self._mqtt.publish_settings, {"UserConf": {self._field: True}}
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.hass.async_add_executor_job(
            self._mqtt.publish_settings, {"UserConf": {self._field: False}}
        )


_SWITCH_DEFS: list[tuple[str, str, str]] = [
    ("SoundEnable", "sound_enable", "mdi:volume-high"),
    ("EnergySavingMode", "energy_saving_mode", "mdi:leaf"),
    ("CupWarmer", "cup_warmer", "mdi:cup-water"),
    ("ShutoffOn", "auto_shutoff", "mdi:timer-off-outline"),
    ("DisableTurnON", "disable_power_on", "mdi:power-off"),
    ("FilterInstall", "filter_installed", "mdi:water-check"),
    ("Mode1224", "clock_24h", "mdi:clock-outline"),
    ("ExLed", "external_led", "mdi:led-on"),
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    mqtt_client = data["mqtt"]
    device_info = data["device_info"]

    entities: list[SwitchEntity] = [
        DeLonghiPowerSwitch(mqtt_client, device_info),
        *(
            DeLonghiSwitchBase(mqtt_client, device_info, field, tr_key, icon)
            for field, tr_key, icon in _SWITCH_DEFS
        ),
    ]
    async_add_entities(entities)
