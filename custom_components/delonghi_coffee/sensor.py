"""Sensor platform for De'Longhi Coffee (Coffee Lounge / Daedalus, MQTT push)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfVolume
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    BREWING_CLUSTER_KEYS,
    BREWING_STATISTICS_KEYS,
    DEFAULT_WATER_PULSES_PER_LITER,
    DOMAIN,
    SIGNAL_UPDATE,
)
from .entity import DeLonghiPushEntity
from .statistics import (
    BrewingStatistics,
    DrinkVisibility,
    recipe_display_name,
    recipe_translation_key,
)

_MAX_RECIPE_SENSORS = 256


class DeLonghiSensorBase(DeLonghiPushEntity, SensorEntity):
    """Base class for De'Longhi sensor entities."""


# ---------------------------------------------------------------------------
# Status sensors (source: MachineStatus shadow)
# ---------------------------------------------------------------------------


class DeLonghiStatusSensor(DeLonghiSensorBase):
    """Current machine status string: Standby / Initialization / Busy / ..."""

    _attr_icon = "mdi:coffee-maker"
    _attr_translation_key = "status"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_status"

    @property
    def native_value(self) -> str | None:
        return self._mqtt.data.get("status", {}).get("Status")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        status = self._mqtt.data.get("status", {})
        return {
            "step_description": status.get("StepDescr"),
            "current_mode": status.get("CurrMode"),
            "function_progress": status.get("CurrFuncProgress"),
            "beverage_dispensing_pct": status.get("BeverageDispensing"),
            "exit_beverage_with_error": status.get("ExitBeverageWithError"),
        }


class DeLonghiBeverageProgressSensor(DeLonghiSensorBase):
    """Beverage dispensing progress (0-100 %)."""

    _attr_icon = "mdi:coffee"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "beverage_progress"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_beverage_progress"

    @property
    def native_value(self) -> int | None:
        return self._mqtt.data.get("status", {}).get("BeverageDispensing")


class DeLonghiLanIpSensor(DeLonghiSensorBase):
    """Machine's current LAN IP, as reported by the machine itself."""

    _attr_icon = "mdi:ip-network"
    _attr_translation_key = "lan_ip"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_lan_ip"

    @property
    def native_value(self) -> str | None:
        return self._mqtt.data.get("status", {}).get("LanIpAddress")


# ---------------------------------------------------------------------------
# Capabilities sensors (source: MachineCapabilities shadow)
# ---------------------------------------------------------------------------


class DeLonghiModelSensor(DeLonghiSensorBase):
    """Model / firmware info from the Capabilities shadow."""

    _attr_icon = "mdi:information-outline"
    _attr_translation_key = "model"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_model"

    @property
    def native_value(self) -> str | None:
        caps = self._mqtt.data.get("capabilities", {})
        return self._device_info.get("machineModel") or caps.get("MachineModelUI")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        caps = self._mqtt.data.get("capabilities", {})
        return {
            "machine_model_ui": caps.get("MachineModelUI"),
            "machine_model_main": caps.get("MachineModelMain"),
            "fw_ui_version": caps.get("FWUIVersion"),
            "fw_mainboard_version": caps.get("FWMainboardVersion"),
            "fw_wifi_version": caps.get("FWWiFiVersion"),
            "aws_agent_version": caps.get("DLAWSAgentVersion"),
            "grinder_type": caps.get("Grinder"),
            "bean_adapt_type": caps.get("BeanAdaptType"),
            "customized_drinks": caps.get("CustomizedDrinks"),
            "user_profiles": caps.get("MachineUserProfiles"),
            "drink_clusters": caps.get("DrinkClusters"),
        }


# ---------------------------------------------------------------------------
# Maintenance / settings sensors (source: MachineSettings shadow)
# ---------------------------------------------------------------------------


class _DeLonghiNotEditableSensor(DeLonghiSensorBase):
    _source_key: str

    def _not_editable(self) -> dict[str, Any]:
        return self._mqtt.data.get("settings", {}).get("NotEditable", {})

    @property
    def native_value(self) -> Any:
        return self._not_editable().get(self._source_key)


class DeLonghiDescalePercentSensor(_DeLonghiNotEditableSensor):
    """Descale fill level (0-100 %)."""

    _source_key = "DecalPerc"
    _attr_icon = "mdi:water-alert"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "descale_pct"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_descale_pct"


class DeLonghiGroundCntPercentSensor(_DeLonghiNotEditableSensor):
    """Grounds container fill level (0-100 %)."""

    _source_key = "GroundCntPerc"
    _attr_icon = "mdi:coffee-outline"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "grounds_pct"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_grounds_pct"


class DeLonghiFilterPercentSensor(_DeLonghiNotEditableSensor):
    """Water filter usage level (0-100 %)."""

    _source_key = "FilterUsagePerc"
    _attr_icon = "mdi:water-check"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "filter_pct"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_filter_pct"


class DeLonghiCoffeeGroundsCountSensor(_DeLonghiNotEditableSensor):
    """Total grounds container cycle count (CoffeeGroundsCnt)."""

    _source_key = "CoffeeGroundsCnt"
    _attr_icon = "mdi:coffee-maker-outline"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_translation_key = "grounds_count"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_grounds_count"


class DeLonghiGranulometrySensor(_DeLonghiNotEditableSensor):
    """Current grind fineness setting (0.5 = finest, 7.0 = coarsest)."""

    _source_key = "Granulometry"
    _attr_icon = "mdi:grain"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "granulometry"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_granulometry"

    @property
    def native_value(self) -> float | None:
        val = super().native_value
        if val is None:
            return None
        return round(val / 2.0, 1)


class DeLonghiCoffeeTempSensor(DeLonghiSensorBase):
    """Coffee temperature setting (0 = low, 1 = medium, 2 = high)."""

    _attr_icon = "mdi:thermometer"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "coffee_temp"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_coffee_temp"

    @property
    def native_value(self) -> int | None:
        return self._mqtt.data.get("settings", {}).get("Editable", {}).get("CoffeeTemp")


class DeLonghiHeaterPulsesSensor(_DeLonghiNotEditableSensor):
    """Internal heater pulses since last descale."""

    _source_key = "WaterCalcQty"
    _attr_icon = "mdi:pulse"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "water_total"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_water_total"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        ne = self._not_editable()
        return {
            "milk_clean_count": ne.get("MilkCleanCnt"),
            "filter_total_count": ne.get("FilterTotCnt"),
        }


class DeLonghiFlowmeterPulsesSensor(_DeLonghiNotEditableSensor):
    """Raw water pump flowmeter pulses over machine lifetime."""

    _source_key = "WaterTotQty"
    _attr_icon = "mdi:counter"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_translation_key = "water_lifetime"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_water_lifetime"


class DeLonghiWaterVolumeLitersSensor(DeLonghiSensorBase):
    """Calculated total water volume in Litres over machine lifetime."""

    _attr_icon = "mdi:water"
    _attr_device_class = SensorDeviceClass.WATER
    _attr_native_unit_of_measurement = UnitOfVolume.LITERS
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_translation_key = "water_volume_liters"

    def __init__(
        self,
        mqtt_client: Any,
        device_info: dict[str, Any],
        pulses_per_liter: int = DEFAULT_WATER_PULSES_PER_LITER,
    ) -> None:
        super().__init__(mqtt_client, device_info)
        self._pulses_per_liter = max(1, pulses_per_liter)
        self._attr_unique_id = f"{self._machine_name}_water_volume_liters"

    @property
    def native_value(self) -> float | None:
        pulses = self._mqtt.data.get("settings", {}).get("NotEditable", {}).get("WaterTotQty")
        if pulses is None:
            return None
        return round(pulses / float(self._pulses_per_liter), 1)


class DeLonghiDescaleCountSensor(_DeLonghiNotEditableSensor):
    """Total number of completed descale cycles."""

    _source_key = "CalcTotCnt"
    _attr_icon = "mdi:counter"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_translation_key = "descale_count"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_descale_count"


class DeLonghiFilterChangeCountSensor(_DeLonghiNotEditableSensor):
    """Total number of water filter changes."""

    _source_key = "FilterTotCnt"
    _attr_icon = "mdi:counter"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_translation_key = "filter_change_count"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_filter_change_count"


class DeLonghiActiveProfileSensor(DeLonghiSensorBase):
    """Currently active user profile (1-4)."""

    _attr_icon = "mdi:account-circle-outline"
    _attr_translation_key = "active_profile_sensor"

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_active_profile_sensor"

    @property
    def native_value(self) -> int | None:
        return self._mqtt.data.get("settings", {}).get("Editable", {}).get("SetProfile")


# ---------------------------------------------------------------------------
# Brewing statistics sensors (source: BrewingStatisticsTotals shadow)
# ---------------------------------------------------------------------------


class _DeLonghiStatsSensor(DeLonghiSensorBase):
    def _stats(self) -> BrewingStatistics | None:
        stats = self._mqtt.data.get("statistics")
        return stats if isinstance(stats, BrewingStatistics) else None


class DeLonghiBrewingStatisticSensor(_DeLonghiStatsSensor):
    """Lifetime brewing counter (Brew / Stopped / InError)."""

    _attr_icon = "mdi:coffee"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any], *, key: str) -> None:
        super().__init__(mqtt_client, device_info)
        self._key = key
        self._attr_translation_key = key
        self._attr_unique_id = f"{self._machine_name}_{key}"

    @property
    def native_value(self) -> int | None:
        stats = self._stats()
        return stats.counters.get(self._key) if stats else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if self._key != "brew_count":
            return {}
        stats = self._stats()
        if not stats:
            return {}
        attrs: dict[str, Any] = {}
        if stats.extra_shot is not None:
            attrs["extra_shot"] = stats.extra_shot
        if stats.all_clusters:
            attrs["clusters"] = dict(stats.all_clusters)
        if stats.aroma:
            attrs["aroma"] = dict(stats.aroma)
        if stats.length:
            attrs["length"] = dict(stats.length)
        if stats.coffee_moments:
            attrs["coffee_moments"] = dict(stats.coffee_moments)
        if stats.recipes:
            model = self._mqtt.model
            lang = getattr(self.hass.config, "language", None) if self.hass else None
            counts: dict[str, int] = {}
            for rid, count in sorted(stats.recipes.items(), key=lambda kv: (-kv[1], kv[0])):
                name = recipe_display_name(model, rid, language=lang)
                if name:
                    counts[name] = count
            if counts:
                attrs["recipe_counts"] = counts
        return attrs


class DeLonghiClusterBrewCountSensor(_DeLonghiStatsSensor):
    """Hot or cold lifetime brew counter."""

    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any], *, key: str) -> None:
        super().__init__(mqtt_client, device_info)
        self._key = key
        self._attr_translation_key = key
        self._attr_icon = "mdi:coffee" if key == "hot_brew_count" else "mdi:snowflake"
        self._attr_unique_id = f"{self._machine_name}_{key}"

    @property
    def native_value(self) -> int | None:
        stats = self._stats()
        return stats.clusters.get(self._key) if stats else None


class DeLonghiBrewingHoursSensor(_DeLonghiStatsSensor):
    """Time-of-day brew count buckets exposed as diagnostic attributes."""

    _attr_icon = "mdi:clock-outline"
    _attr_translation_key = "brewing_hours"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_brewing_hours"

    @property
    def native_value(self) -> int | None:
        buckets = self.extra_state_attributes
        return len(buckets) if buckets else None

    @property
    def extra_state_attributes(self) -> dict[str, int]:
        stats = self._stats()
        return dict(stats.time_of_day) if stats else {}


class DeLonghiRecipeBrewCountSensor(_DeLonghiStatsSensor):
    """Lifetime brew counter for one recipe ID."""

    _attr_icon = "mdi:coffee-outline"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_entity_registry_enabled_default = False

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any], *, recipe_id: int) -> None:
        super().__init__(mqtt_client, device_info)
        self._recipe_id = recipe_id
        self._object_id = f"recipe_{recipe_id}_brew_count"
        self._attr_unique_id = f"{self._machine_name}_{self._object_id}"

        model = device_info.get("machineModel") or self._mqtt.data.get("capabilities", {}).get("MachineModelUI")
        self._model = model
        self._drink_name = recipe_display_name(model, recipe_id)
        mapped = recipe_translation_key(model, recipe_id)
        self._attr_translation_key = mapped or "recipe_brew_count"
        if mapped is None:
            self._attr_translation_placeholders = {"recipe_id": str(recipe_id)}

    @property
    def suggested_object_id(self) -> str:
        return self._object_id

    @property
    def native_value(self) -> int | None:
        stats = self._stats()
        return stats.recipes.get(self._recipe_id) if stats else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs: dict[str, Any] = {"recipe_id": self._recipe_id}
        if self._drink_name:
            attrs["drink_name"] = self._drink_name
        vis = self._mqtt.data.get("drink_visibility")
        if isinstance(vis, DrinkVisibility) and self._recipe_id in vis.flags:
            attrs["visible"] = vis.flags[self._recipe_id]
        return attrs


class DeLonghiVisibleDrinksSensor(DeLonghiSensorBase):
    """Count and recipe catalog breakdown from the DrinkVisibility shadow."""

    _attr_icon = "mdi:format-list-bulleted"
    _attr_translation_key = "visible_drinks"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, mqtt_client: Any, device_info: dict[str, Any]) -> None:
        super().__init__(mqtt_client, device_info)
        self._attr_unique_id = f"{self._machine_name}_visible_drinks"
        self._model = device_info.get("machineModel")

    def _visibility(self) -> DrinkVisibility | None:
        vis = self._mqtt.data.get("drink_visibility")
        return vis if isinstance(vis, DrinkVisibility) else None

    @property
    def native_value(self) -> int | None:
        vis = self._visibility()
        return vis.visible_count if vis else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        vis = self._visibility()
        if not vis:
            return {}
        model = self._model or self._mqtt.data.get("capabilities", {}).get("MachineModelUI")
        lang = getattr(self.hass.config, "language", None) if self.hass else None
        return {
            "total_slots": vis.total_count,
            "visible_recipe_ids": vis.visible_ids,
            "hidden_recipe_ids": vis.hidden_ids,
            "visible_drinks": {
                str(rid): recipe_display_name(model, rid, language=lang) or f"Recipe {rid}"
                for rid in vis.visible_ids
            },
            "hidden_drinks": {
                str(rid): recipe_display_name(model, rid, language=lang) or f"Recipe {rid}"
                for rid in vis.hidden_ids
            },
        }


# ---------------------------------------------------------------------------
# Platform setup
# ---------------------------------------------------------------------------


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    mqtt_client = data["mqtt"]
    device_info = data["device_info"]
    pulses_per_liter = data.get("water_pulses_per_liter", DEFAULT_WATER_PULSES_PER_LITER)
    enable_statistics = bool(data.get("enable_statistics", True))

    async_add_entities(
        [
            DeLonghiStatusSensor(mqtt_client, device_info),
            DeLonghiBeverageProgressSensor(mqtt_client, device_info),
            DeLonghiLanIpSensor(mqtt_client, device_info),
            DeLonghiModelSensor(mqtt_client, device_info),
            DeLonghiDescalePercentSensor(mqtt_client, device_info),
            DeLonghiGroundCntPercentSensor(mqtt_client, device_info),
            DeLonghiFilterPercentSensor(mqtt_client, device_info),
            DeLonghiCoffeeGroundsCountSensor(mqtt_client, device_info),
            DeLonghiFlowmeterPulsesSensor(mqtt_client, device_info),
            DeLonghiWaterVolumeLitersSensor(mqtt_client, device_info, pulses_per_liter=pulses_per_liter),
            DeLonghiHeaterPulsesSensor(mqtt_client, device_info),
            DeLonghiDescaleCountSensor(mqtt_client, device_info),
            DeLonghiFilterChangeCountSensor(mqtt_client, device_info),
            DeLonghiGranulometrySensor(mqtt_client, device_info),
            DeLonghiCoffeeTempSensor(mqtt_client, device_info),
            DeLonghiActiveProfileSensor(mqtt_client, device_info),
        ]
    )

    added_counters: set[str] = set()
    added_clusters: set[str] = set()
    added_recipes: set[int] = set()
    added_hours = False
    added_visible_drinks = False

    @callback
    def _discover_dynamic_sensors() -> None:
        nonlocal added_hours, added_visible_drinks
        new: list[SensorEntity] = []

        vis = mqtt_client.data.get("drink_visibility")
        if isinstance(vis, DrinkVisibility) and vis.flags and not added_visible_drinks:
            added_visible_drinks = True
            new.append(DeLonghiVisibleDrinksSensor(mqtt_client, device_info))

        if enable_statistics:
            stats = mqtt_client.data.get("statistics")
            if isinstance(stats, BrewingStatistics):
                for key in BREWING_STATISTICS_KEYS.values():
                    if key in stats.counters and key not in added_counters:
                        added_counters.add(key)
                        new.append(DeLonghiBrewingStatisticSensor(mqtt_client, device_info, key=key))

                for key in BREWING_CLUSTER_KEYS.values():
                    if key in stats.clusters and key not in added_clusters:
                        added_clusters.add(key)
                        new.append(DeLonghiClusterBrewCountSensor(mqtt_client, device_info, key=key))

                if stats.time_of_day and not added_hours:
                    added_hours = True
                    new.append(DeLonghiBrewingHoursSensor(mqtt_client, device_info))

                for recipe_id in sorted(stats.recipes):
                    if recipe_id in added_recipes or len(added_recipes) >= _MAX_RECIPE_SENSORS:
                        continue
                    added_recipes.add(recipe_id)
                    new.append(DeLonghiRecipeBrewCountSensor(mqtt_client, device_info, recipe_id=recipe_id))

        if new:
            async_add_entities(new)

    _discover_dynamic_sensors()
    entry.async_on_unload(
        async_dispatcher_connect(
            hass,
            SIGNAL_UPDATE.format(machine_name=device_info["machineName"]),
            _discover_dynamic_sensors,
        )
    )
