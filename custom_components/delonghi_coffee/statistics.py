"""Pure parsers and Eletta Ultra drink mapping for AWS IoT statistics and DrinkVisibility."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any
import unicodedata

from .const import (
    BREWING_CLUSTER_KEYS,
    BREWING_STATISTICS_KEYS,
    BREWING_TIME_OF_DAY_KEYS,
)

_MAX_RECIPE_ID = (1 << 32) - 1
_DRINK_VISIBILITY_RE = re.compile(r"^id_(\d+)$")

ELETTA_ULTRA_MODELS: frozenset[str] = frozenset(
    {"ECAM47070", "ECAM47075", "ECAM47075TXB", "ECAM47080", "ECAM47285MB"}
)

# Canonical drink names verified from De'Longhi ContentStack catalog for ECAM47080 (SKU 0132250242).
ELETTA_ULTRA_DRINK_NAMES: dict[int, str] = {
    1: "Espresso",
    3: "Long",
    4: "2x Espresso",
    5: "Doppio+",
    6: "Americano",
    7: "Cappuccino",
    8: "Latte Macchiato",
    9: "Caffè Latte",
    10: "Flat White",
    11: "Espresso Macchiato",
    12: "Hot Milk",
    13: "Cappuccino Doppio",
    15: "Cappuccino Mix",
    16: "Hot Water",
    20: "Espresso Lungo",
    22: "Tea",
    23: "Coffee Pot",
    24: "Cortado",
    27: "Brew Over Ice",
    28: "Verlängerter",
    29: "Café con Leche",
    30: "Café au Lait",
    31: "Galão",
    32: "Drip Style",
    33: "Caffè Crema",
    34: "Red Eye",
    35: "Black Eye",
    36: "Espresso Intenso",
    37: "Ristretto Napoletano",
    38: "Babyccino",
    39: "Milchkaffee",
    40: "Koffie Verkeerd",
    50: "Iced Americano",
    51: "Iced Cappuccino",
    52: "Iced Latte Macchiato",
    53: "Iced Cappuccino Mix",
    54: "Iced Flat White",
    55: "Iced Cold Milk",
    56: "Iced Caffè Latte",
    57: "Over Ice Espresso",
    80: "Mug Americano",
    81: "Mug Cappuccino",
    82: "Mug Latte Macchiato",
    83: "Mug Caffè Latte",
    84: "Mug Cappuccino Mix",
    85: "Mug Flat White",
    86: "Mug Hot Milk",
    87: "Mug Coffee",
    100: "Mug Iced Brew Over Ice",
    101: "Mug Iced Americano",
    102: "Mug Iced Cappuccino",
    103: "Mug Iced Latte Macchiato",
    104: "Mug Iced Caffè Latte",
    105: "Mug Iced Cappuccino Mix",
    106: "Mug Iced Flat White",
    107: "Mug Iced Cold Milk",
    120: "Cold Brew Coffee",
    121: "Cold Brew Coffee Essence",
    122: "Cold Brew Coffee Pot",
    123: "Cold Brew Latte",
    124: "Cold Brew Cappuccino",
    140: "Cold Brew Mug",
    141: "Cold Brew Latte Mug",
    142: "Cold Brew Cappuccino Mug",
    230: "Custom 1",
    231: "Custom 2",
    232: "Custom 3",
    233: "Custom 4",
    234: "Custom 5",
    235: "Custom 6",
}

ELETTA_ULTRA_DRINK_NAMES_DE: dict[int, str] = {
    3: "Filterkaffee",
    12: "Heiße Milch",
    16: "Heißwasser",
    22: "Tee",
    23: "Kaffeekanne",
    27: "Over Ice",
    32: "Filterkaffee (Drip)",
    55: "Kalte Milch",
    57: "Espresso auf Eis",
    80: "Americano To Go",
    81: "Cappuccino To Go",
    82: "Latte Macchiato To Go",
    83: "Caffè Latte To Go",
    84: "Cappuccino Mix To Go",
    85: "Flat White To Go",
    86: "Heiße Milch To Go",
    87: "Kaffee To Go",
    100: "Over Ice To Go",
    101: "Iced Americano To Go",
    102: "Iced Cappuccino To Go",
    103: "Iced Latte Macchiato To Go",
    104: "Iced Caffè Latte To Go",
    105: "Iced Cappuccino Mix To Go",
    106: "Iced Flat White To Go",
    107: "Kalte Milch To Go",
    120: "Cold Brew Kaffee",
    121: "Cold Brew Essenz",
    122: "Cold Brew Kanne",
    140: "Cold Brew To Go",
    141: "Cold Brew Latte To Go",
    142: "Cold Brew Cappuccino To Go",
}

# Translation keys for BrewingStatisticsTotals.Recipes entries on Eletta Ultra.
# Existing 8 keys are preserved verbatim for backwards compatibility.
ELETTA_ULTRA_RECIPE_KEYS: dict[int, str] = {
    1: "recipe_espresso_brew_count",
    3: "recipe_filter_coffee_brew_count",
    4: "recipe_2x_espresso_brew_count",
    5: "recipe_doppio_plus_brew_count",
    6: "recipe_americano_brew_count",
    7: "recipe_cappuccino_brew_count",
    8: "recipe_latte_macchiato_brew_count",
    9: "recipe_caffe_latte_brew_count",
    10: "recipe_flat_white_brew_count",
    11: "recipe_espresso_macchiato_brew_count",
    12: "recipe_hot_milk_brew_count",
    13: "recipe_cappuccino_doppio_brew_count",
    15: "recipe_cappuccino_mix_brew_count",
    16: "recipe_hot_water_brew_count",
    20: "recipe_espresso_lungo_brew_count",
    22: "recipe_tea_brew_count",
    23: "recipe_coffee_pot_brew_count",
    24: "recipe_cortado_brew_count",
    27: "recipe_brew_over_ice_brew_count",
    28: "recipe_verlaengerter_brew_count",
    29: "recipe_cafe_con_leche_brew_count",
    30: "recipe_cafe_au_lait_brew_count",
    31: "recipe_galao_brew_count",
    32: "recipe_mild_filter_brew_count",
    33: "recipe_caffe_crema_brew_count",
    34: "recipe_red_eye_brew_count",
    35: "recipe_black_eye_brew_count",
    36: "recipe_espresso_intenso_brew_count",
    37: "recipe_ristretto_napoletano_brew_count",
    38: "recipe_babyccino_brew_count",
    39: "recipe_milchkaffee_brew_count",
    40: "recipe_koffie_verkeerd_brew_count",
    50: "recipe_iced_americano_brew_count",
    51: "recipe_iced_cappuccino_brew_count",
    52: "recipe_iced_latte_macchiato_brew_count",
    53: "recipe_iced_cappuccino_mix_brew_count",
    54: "recipe_iced_flat_white_brew_count",
    55: "recipe_iced_cold_milk_brew_count",
    56: "recipe_iced_caffe_latte_brew_count",
    57: "recipe_over_ice_espresso_brew_count",
    80: "recipe_mug_americano_brew_count",
    81: "recipe_mug_cappuccino_brew_count",
    82: "recipe_mug_latte_macchiato_brew_count",
    83: "recipe_mug_caffe_latte_brew_count",
    84: "recipe_mug_cappuccino_mix_brew_count",
    85: "recipe_mug_flat_white_brew_count",
    86: "recipe_mug_hot_milk_brew_count",
    87: "recipe_mug_coffee_brew_count",
    100: "recipe_mug_iced_brew_over_ice_brew_count",
    101: "recipe_mug_iced_americano_brew_count",
    102: "recipe_mug_iced_cappuccino_brew_count",
    103: "recipe_mug_iced_latte_macchiato_brew_count",
    104: "recipe_mug_iced_caffe_latte_brew_count",
    105: "recipe_mug_iced_cappuccino_mix_brew_count",
    106: "recipe_mug_iced_flat_white_brew_count",
    107: "recipe_mug_iced_cold_milk_brew_count",
    120: "recipe_cold_brew_coffee_brew_count",
    121: "recipe_cold_brew_coffee_essence_brew_count",
    122: "recipe_cold_brew_coffee_pot_brew_count",
    123: "recipe_cold_brew_latte_brew_count",
    124: "recipe_cold_brew_cappuccino_brew_count",
    140: "recipe_cold_brew_mug_brew_count",
    141: "recipe_cold_brew_latte_mug_brew_count",
    142: "recipe_cold_brew_cappuccino_mug_brew_count",
}


@dataclass(frozen=True, slots=True)
class BrewingStatistics:
    """Parsed read-only counters from `BrewingStatisticsTotals`."""

    counters: dict[str, int] = field(default_factory=dict)
    time_of_day: dict[str, int] = field(default_factory=dict)
    recipes: dict[int, int] = field(default_factory=dict)
    clusters: dict[str, int] = field(default_factory=dict)
    extra_shot: int | None = None
    aroma: dict[str, int] = field(default_factory=dict)
    length: dict[str, int] = field(default_factory=dict)
    coffee_moments: dict[str, int] = field(default_factory=dict)
    all_clusters: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class DrinkVisibility:
    """Parsed read-only drink slot visibility flags from `DrinkVisibility`."""

    flags: dict[int, bool] = field(default_factory=dict)

    @property
    def visible_ids(self) -> list[int]:
        return [rid for rid, vis in self.flags.items() if vis]

    @property
    def hidden_ids(self) -> list[int]:
        return [rid for rid, vis in self.flags.items() if not vis]

    @property
    def visible_count(self) -> int:
        return sum(1 for vis in self.flags.values() if vis)

    @property
    def total_count(self) -> int:
        return len(self.flags)


def _nonnegative_ints(source: Any, mapping: dict[str, str]) -> dict[str, int]:
    if not isinstance(source, dict):
        return {}
    result: dict[str, int] = {}
    for src_key, dst_key in mapping.items():
        val = source.get(src_key)
        if type(val) is int and val >= 0:
            result[dst_key] = val
    return result


def _all_nonnegative_ints(source: Any) -> dict[str, int]:
    if not isinstance(source, dict):
        return {}
    return {
        str(k): v
        for k, v in source.items()
        if isinstance(k, str) and type(v) is int and v >= 0
    }


def _parse_rows(rows: Any, key_field: str) -> dict[int | str, int]:
    """Extract {key: brew_count} from shadow list rows, dropping duplicates with conflicts."""
    if not isinstance(rows, list):
        return {}
    counts: dict[int | str, int] = {}
    conflicts: set[int | str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        key = row.get(key_field)
        count = row.get("Brew")
        if type(key) not in (int, str) or type(count) is not int or count < 0:
            continue
        if key in counts and counts[key] != count:
            conflicts.add(key)
        counts[key] = count
    return {k: v for k, v in counts.items() if k not in conflicts}


def parse_brewing_statistics(reported: Any) -> BrewingStatistics:
    """Parse `state.reported` of `BrewingStatisticsTotals`."""
    if not isinstance(reported, dict):
        return BrewingStatistics()

    counters = _nonnegative_ints(reported, BREWING_STATISTICS_KEYS)
    time_of_day = _nonnegative_ints(
        reported.get("TimeOfDay"),
        {k: k for k in BREWING_TIME_OF_DAY_KEYS},
    )
    recipes = {
        recipe_id: count
        for recipe_id, count in _parse_rows(reported.get("Recipes"), "ID").items()
        if type(recipe_id) is int and 0 <= recipe_id <= _MAX_RECIPE_ID
    }
    raw_clusters = {
        str(k): v
        for k, v in _parse_rows(reported.get("Clusters"), "Name").items()
        if isinstance(k, str)
    }
    clusters = _nonnegative_ints(raw_clusters, BREWING_CLUSTER_KEYS)
    extra_shot_raw = reported.get("ExtraShot")
    extra_shot = extra_shot_raw if type(extra_shot_raw) is int and extra_shot_raw >= 0 else None

    return BrewingStatistics(
        counters=counters,
        time_of_day=time_of_day,
        recipes=recipes,
        clusters=clusters,
        extra_shot=extra_shot,
        aroma=_all_nonnegative_ints(reported.get("Aroma")),
        length=_all_nonnegative_ints(reported.get("Length")),
        coffee_moments=_all_nonnegative_ints(reported.get("CoffeeMoments")),
        all_clusters=raw_clusters,
    )


def parse_drink_visibility(reported: Any) -> DrinkVisibility:
    """Parse `state.reported` of `DrinkVisibility` (`{\"id_1\": 1, ...}`)."""
    if not isinstance(reported, dict):
        return DrinkVisibility()
    parsed: dict[int, bool] = {}
    for key, val in reported.items():
        if not isinstance(key, str):
            continue
        match = _DRINK_VISIBILITY_RE.fullmatch(key)
        if not match:
            continue
        recipe_id = int(match.group(1))
        if not (0 <= recipe_id <= _MAX_RECIPE_ID):
            continue
        if isinstance(val, bool):
            parsed[recipe_id] = val
        elif type(val) is int and val in (0, 1):
            parsed[recipe_id] = bool(val)
    return DrinkVisibility(flags=dict(sorted(parsed.items())))


def normalize_model_code(value: object) -> str:
    """Normalize a De'Longhi model string (e.g. ECAM472.85.MB -> ECAM47285MB)."""
    if not isinstance(value, str):
        return ""
    return "".join(ch for ch in value.upper() if ch.isalnum())


def recipe_translation_key(model: object, recipe_id: int) -> str | None:
    """Return a known translation key for (model, recipe_id), if mapped."""
    if normalize_model_code(model) in ELETTA_ULTRA_MODELS:
        return ELETTA_ULTRA_RECIPE_KEYS.get(recipe_id)
    return None


def _is_german(language: str | None) -> bool:
    return isinstance(language, str) and language.casefold().startswith("de")


def recipe_display_name(
    model: object,
    recipe_id: int,
    *,
    language: str | None = None,
) -> str | None:
    """Return canonical drink name for (model, recipe_id), localized when requested."""
    if normalize_model_code(model) in ELETTA_ULTRA_MODELS:
        if _is_german(language) and recipe_id in ELETTA_ULTRA_DRINK_NAMES_DE:
            return ELETTA_ULTRA_DRINK_NAMES_DE[recipe_id]
        return ELETTA_ULTRA_DRINK_NAMES.get(recipe_id)
    return None


@dataclass(frozen=True)
class RecipeSpec:
    """Default beverage parameters, safe ranges, and required accessory for one recipe."""

    defaults: dict[str, int]
    ranges: dict[str, tuple[int, int]]
    accessory: str | None = None


def _spec(
    defaults: dict[str, int],
    ranges: dict[str, tuple[int, int]],
    accessory: str | None = None,
) -> RecipeSpec:
    return RecipeSpec(defaults=defaults, ranges=ranges, accessory=accessory)


# Default parameters, ContentStack min/max ranges, and required accessory for
# built-in ECAM47080 recipes (SKU 0132250242).
ELETTA_ULTRA_RECIPE_SPECS: dict[int, RecipeSpec] = {
    1: _spec({"Water": 40, "Aroma": 4}, {"Water": (20, 80), "Aroma": (0, 6), "LengthIndex": (0, 4)}),
    3: _spec({"Water": 160, "Aroma": 3}, {"Water": (115, 250), "Aroma": (0, 5), "LengthIndex": (0, 4)}),
    4: _spec({"Water": 80, "Aroma": 4}, {"Water": (40, 160), "Aroma": (0, 5), "LengthIndex": (0, 4)}),
    5: _spec({"Water": 120, "Aroma": 1}, {"Water": (80, 180), "Aroma": (1, 1), "LengthIndex": (0, 4)}),
    6: _spec({"Water": 40, "WaterQty2": 110, "Aroma": 3}, {"Water": (20, 180), "WaterQty2": (50, 300), "Aroma": (0, 5), "LengthIndex": (0, 4)}),
    7: _spec({"Water": 65, "MilkQty": 210, "Aroma": 3}, {"Water": (20, 180), "MilkQty": (63, 1115), "Aroma": (0, 5), "LengthIndex": (0, 4)}, "hot_milk"),
    8: _spec({"Water": 60, "MilkQty": 329, "Aroma": 3}, {"Water": (20, 180), "MilkQty": (50, 790), "Aroma": (0, 5), "LengthIndex": (0, 4)}, "hot_milk"),
    9: _spec({"Water": 60, "MilkQty": 436, "Aroma": 3}, {"Water": (20, 180), "MilkQty": (57, 1034), "Aroma": (0, 5), "LengthIndex": (0, 4)}, "hot_milk"),
    10: _spec({"Water": 60, "MilkQty": 272, "Aroma": 3}, {"Water": (20, 180), "MilkQty": (61, 1115), "Aroma": (0, 5), "LengthIndex": (0, 4)}, "hot_milk"),
    11: _spec({"Water": 30, "MilkQty": 64, "Aroma": 3}, {"Water": (20, 180), "MilkQty": (50, 1184), "Aroma": (0, 5), "LengthIndex": (0, 4)}, "hot_milk"),
    12: _spec({"MilkQty": 447}, {"MilkQty": (63, 1118), "LengthIndex": (0, 4)}, "hot_milk"),
    13: _spec({"Water": 100, "MilkQty": 184, "Aroma": 1}, {"Water": (80, 180), "MilkQty": (60, 1105), "Aroma": (1, 1), "LengthIndex": (0, 4)}, "hot_milk"),
    15: _spec({"Water": 65, "MilkQty": 210, "Aroma": 3}, {"Water": (20, 180), "MilkQty": (63, 1115), "Aroma": (0, 5), "LengthIndex": (0, 4)}, "hot_milk"),
    16: _spec({"WaterQty2": 250}, {"WaterQty2": (20, 420), "LengthIndex": (0, 4)}, "water_spout"),
    20: _spec({"Water": 120, "Aroma": 3}, {"Water": (80, 180), "Aroma": (0, 5), "LengthIndex": (0, 4)}),
    22: _spec({"WaterQty2": 150}, {"WaterQty2": (20, 420), "LengthIndex": (0, 4)}, "water_spout"),
    23: _spec({"Water": 125, "Aroma": 3}, {"Water": (125, 125), "Aroma": (1, 5)}),
    24: _spec({"Water": 40, "MilkQty": 61, "Aroma": 3}, {"Water": (20, 180), "MilkQty": (61, 1115), "Aroma": (0, 5), "LengthIndex": (0, 4)}, "hot_milk"),
    27: _spec({"Water": 100, "Aroma": 1}, {"Water": (80, 120), "Aroma": (0, 1), "LengthIndex": (0, 2)}),
    28: _spec({"Water": 40, "WaterQty2": 40, "Aroma": 3}, {"Water": (20, 180), "WaterQty2": (30, 300), "Aroma": (0, 5), "LengthIndex": (0, 4)}),
    29: _spec({"Water": 80, "MilkQty": 106, "Aroma": 4}, {"Water": (20, 180), "MilkQty": (50, 957), "Aroma": (0, 6), "LengthIndex": (0, 4)}, "hot_milk"),
    30: _spec({"Water": 60, "MilkQty": 276, "Aroma": 3}, {"Water": (20, 180), "MilkQty": (57, 1034), "Aroma": (0, 5), "LengthIndex": (0, 4)}, "hot_milk"),
    31: _spec({"Water": 50, "MilkQty": 227, "Aroma": 3}, {"Water": (20, 180), "MilkQty": (61, 1104), "Aroma": (0, 5), "LengthIndex": (0, 4)}, "hot_milk"),
    32: _spec({"Water": 125, "Aroma": 2}, {"Water": (125, 125), "Aroma": (0, 3)}),
    33: _spec({"Water": 150, "Aroma": 3}, {"Water": (100, 270), "Aroma": (0, 5), "LengthIndex": (0, 4)}),
    34: _spec({"Water": 120, "Aroma": 1}, {"Water": (100, 270), "Aroma": (1, 1), "LengthIndex": (0, 3)}),
    35: _spec({"Water": 120, "Aroma": 1}, {"Water": (100, 270), "Aroma": (1, 1), "LengthIndex": (0, 3)}),
    36: _spec({"Water": 30, "Aroma": 1}, {"Water": (20, 65), "Aroma": (1, 1), "LengthIndex": (0, 4)}),
    37: _spec({"Water": 25, "Aroma": 1}, {"Water": (20, 30), "Aroma": (1, 1), "LengthIndex": (0, 2)}),
    38: _spec({"MilkQty": 315}, {"MilkQty": (63, 1118), "LengthIndex": (0, 4)}, "hot_milk"),
    39: _spec({"Water": 130, "MilkQty": 255, "Aroma": 3}, {"Water": (20, 180), "MilkQty": (50, 957), "Aroma": (0, 5), "LengthIndex": (0, 4)}, "hot_milk"),
    40: _spec({"Water": 120, "MilkQty": 204, "Aroma": 2}, {"Water": (95, 250), "MilkQty": (61, 1115), "Aroma": (0, 5), "LengthIndex": (0, 4)}, "hot_milk"),
    50: _spec({"Water": 40, "WaterQty2": 90, "Aroma": 1}, {"Water": (32, 48), "WaterQty2": (72, 108), "Aroma": (0, 1), "LengthIndex": (0, 2)}),
    51: _spec({"Water": 65, "MilkQty": 101, "Aroma": 1}, {"Water": (52, 78), "MilkQty": (80, 121), "Aroma": (0, 1), "LengthIndex": (0, 2)}, "cold_milk"),
    52: _spec({"Water": 65, "MilkQty": 150, "Aroma": 1}, {"Water": (52, 78), "MilkQty": (120, 180), "Aroma": (0, 1), "LengthIndex": (0, 2)}, "cold_milk"),
    53: _spec({"Water": 65, "MilkQty": 101, "Aroma": 1}, {"Water": (52, 78), "MilkQty": (80, 121), "Aroma": (0, 1), "LengthIndex": (0, 2)}, "cold_milk"),
    54: _spec({"Water": 60, "MilkQty": 103, "Aroma": 1}, {"Water": (48, 72), "MilkQty": (82, 123), "Aroma": (0, 1), "LengthIndex": (0, 2)}, "cold_milk"),
    55: _spec({"MilkQty": 155}, {"MilkQty": (124, 186), "LengthIndex": (0, 2)}, "cold_milk"),
    56: _spec({"Water": 65, "MilkQty": 174, "Aroma": 1}, {"Water": (52, 78), "MilkQty": (139, 208), "Aroma": (0, 1), "LengthIndex": (0, 2)}, "cold_milk"),
    57: _spec({"Water": 60, "Aroma": 1}, {"Water": (48, 72), "Aroma": (0, 1), "LengthIndex": (0, 1)}),
    80: _spec({"Water": 63, "WaterQty2": 174, "Aroma": 1}, {"Water": (63, 63), "WaterQty2": (174, 174), "Aroma": (0, 1), "LengthIndex": (0, 0)}),
    81: _spec({"Water": 60, "MilkQty": 200, "Aroma": 1}, {"Water": (60, 60), "MilkQty": (200, 200), "Aroma": (0, 1), "LengthIndex": (0, 0)}, "hot_milk"),
    82: _spec({"Water": 45, "MilkQty": 238, "Aroma": 1}, {"Water": (45, 45), "MilkQty": (238, 238), "Aroma": (0, 1), "LengthIndex": (0, 0)}, "hot_milk"),
    83: _spec({"Water": 45, "MilkQty": 319, "Aroma": 1}, {"Water": (45, 45), "MilkQty": (319, 319), "Aroma": (0, 1), "LengthIndex": (0, 0)}, "hot_milk"),
    84: _spec({"Water": 60, "MilkQty": 200, "Aroma": 1}, {"Water": (60, 60), "MilkQty": (200, 200), "Aroma": (0, 1), "LengthIndex": (0, 0)}, "hot_milk"),
    85: _spec({"Water": 60, "MilkQty": 272, "Aroma": 1}, {"Water": (60, 60), "MilkQty": (272, 272), "Aroma": (0, 1), "LengthIndex": (0, 0)}, "hot_milk"),
    86: _spec({"MilkQty": 315}, {"MilkQty": (315, 315), "LengthIndex": (0, 0)}, "hot_milk"),
    87: _spec({"Water": 215, "Aroma": 1}, {"Water": (215, 215), "Aroma": (0, 1), "LengthIndex": (0, 0)}),
    100: _spec({"Water": 122, "Aroma": 1}, {"Water": (122, 122), "Aroma": (0, 1), "LengthIndex": (0, 0)}),
    101: _spec({"Water": 40, "WaterQty2": 90, "Aroma": 1}, {"Water": (40, 40), "WaterQty2": (90, 90), "Aroma": (0, 1), "LengthIndex": (0, 0)}),
    102: _spec({"Water": 45, "MilkQty": 73, "Aroma": 1}, {"Water": (45, 45), "MilkQty": (73, 73), "Aroma": (0, 1), "LengthIndex": (0, 0)}, "cold_milk"),
    103: _spec({"Water": 30, "MilkQty": 80, "Aroma": 1}, {"Water": (30, 30), "MilkQty": (80, 80), "Aroma": (0, 1), "LengthIndex": (0, 0)}, "cold_milk"),
    104: _spec({"Water": 30, "MilkQty": 93, "Aroma": 1}, {"Water": (30, 30), "MilkQty": (93, 93), "Aroma": (0, 1), "LengthIndex": (0, 0)}, "cold_milk"),
    105: _spec({"Water": 45, "MilkQty": 73, "Aroma": 1}, {"Water": (45, 45), "MilkQty": (73, 73), "Aroma": (0, 1), "LengthIndex": (0, 0)}, "cold_milk"),
    106: _spec({"Water": 40, "MilkQty": 74, "Aroma": 1}, {"Water": (40, 40), "MilkQty": (74, 74), "Aroma": (0, 1), "LengthIndex": (0, 0)}, "cold_milk"),
    107: _spec({"MilkQty": 95}, {"MilkQty": (95, 95), "LengthIndex": (0, 0)}, "cold_milk"),
    120: _spec({"Water": 120, "Aroma": 1}, {"Water": (96, 144), "Aroma": (0, 1), "LengthIndex": (0, 2)}),
    121: _spec({"Water": 60, "Aroma": 1}, {"Water": (48, 72), "Aroma": (0, 1), "LengthIndex": (1, 1)}),
    122: _spec({"Water": 120, "Aroma": 1}, {"Water": (120, 120), "Aroma": (0, 1)}),
    123: _spec({"Water": 60, "MilkQty": 161, "Aroma": 1}, {"Water": (48, 72), "MilkQty": (128, 193), "Aroma": (0, 1), "LengthIndex": (0, 2)}, "cold_milk"),
    124: _spec({"Water": 60, "MilkQty": 96, "Aroma": 1}, {"Water": (48, 72), "MilkQty": (76, 115), "Aroma": (0, 1), "LengthIndex": (0, 2)}, "cold_milk"),
    140: _spec({"Water": 180, "Aroma": 1}, {"Water": (120, 240), "Aroma": (0, 1), "LengthIndex": (0, 0)}),
    141: _spec({"Water": 40, "MilkQty": 106, "Aroma": 1}, {"Water": (30, 60), "MilkQty": (81, 161), "Aroma": (0, 1), "LengthIndex": (0, 0)}, "cold_milk"),
    142: _spec({"Water": 60, "MilkQty": 96, "Aroma": 1}, {"Water": (40, 70), "MilkQty": (63, 112), "Aroma": (0, 1), "LengthIndex": (0, 0)}, "cold_milk"),
}

_BLOCKING_ALARMS: frozenset[str] = frozenset(
    {
        "TankLevel",
        "TankPresence",
        "Waste",
        "NoCoffee",
        "BrokenGrinder",
        "BrewUnitClean",
        "Clean",
        "Drain",
        "Infuser",
        "MotorPos",
        "HeaterNTC",
        "Bubble",
        "Imbocco",
        "Fan",
        "Fridge",
        "General",
        "UIMemory",
    }
)


def _fold_recipe_label(value: str) -> str:
    """Normalize recipe name/slug for accent- and delimiter-insensitive lookup."""
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", ascii_only.casefold())


_RECIPE_LOOKUP: dict[str, int] = {}
for _rid, _name in ELETTA_ULTRA_DRINK_NAMES.items():
    _RECIPE_LOOKUP[_fold_recipe_label(_name)] = _rid
for _rid, _name in ELETTA_ULTRA_DRINK_NAMES_DE.items():
    _RECIPE_LOOKUP.setdefault(_fold_recipe_label(_name), _rid)
for _rid, _tkey in ELETTA_ULTRA_RECIPE_KEYS.items():
    _slug = _tkey.removeprefix("recipe_").removesuffix("_brew_count")
    _RECIPE_LOOKUP.setdefault(_fold_recipe_label(_slug), _rid)
    _RECIPE_LOOKUP.setdefault(_fold_recipe_label(_tkey), _rid)


def resolve_recipe_id(model: object, recipe: int | str) -> int | None:
    """Resolve a recipe ID or Eletta Ultra drink name/slug to a numeric recipe ID."""
    if isinstance(recipe, int) and not isinstance(recipe, bool):
        return recipe if 0 <= recipe <= _MAX_RECIPE_ID else None
    if not isinstance(recipe, str):
        return None
    stripped = recipe.strip()
    if not stripped:
        return None
    if stripped.isdigit():
        rid = int(stripped)
        return rid if 0 <= rid <= _MAX_RECIPE_ID else None
    if normalize_model_code(model) in ELETTA_ULTRA_MODELS:
        return _RECIPE_LOOKUP.get(_fold_recipe_label(stripped))
    return None


def get_recipe_spec(model: object, recipe_id: int) -> RecipeSpec | None:
    """Return built-in RecipeSpec for (model, recipe_id), if known."""
    if normalize_model_code(model) in ELETTA_ULTRA_MODELS:
        return ELETTA_ULTRA_RECIPE_SPECS.get(recipe_id)
    return None


def get_selectable_recipe_names(
    model: object,
    drink_visibility: DrinkVisibility | None = None,
    *,
    language: str | None = None,
) -> list[str]:
    """Return ordered brewable recipe display names, filtered by DrinkVisibility if available."""
    if normalize_model_code(model) not in ELETTA_ULTRA_MODELS:
        return []
    use_de = _is_german(language)
    def _name(rid: int) -> str:
        if use_de and rid in ELETTA_ULTRA_DRINK_NAMES_DE:
            return ELETTA_ULTRA_DRINK_NAMES_DE[rid]
        return ELETTA_ULTRA_DRINK_NAMES[rid]

    if drink_visibility is not None and drink_visibility.visible_ids:
        filtered = [
            _name(rid)
            for rid in drink_visibility.visible_ids
            if rid in ELETTA_ULTRA_RECIPE_SPECS and rid in ELETTA_ULTRA_DRINK_NAMES
        ]
        if filtered:
            return filtered
    return [
        _name(rid)
        for rid in sorted(ELETTA_ULTRA_RECIPE_SPECS)
        if rid in ELETTA_ULTRA_DRINK_NAMES
    ]


def build_beverage_parameters(
    spec: RecipeSpec | None,
    *,
    overrides: dict[str, int] | None = None,
) -> dict[str, int]:
    """Merge recipe default parameters with caller overrides and validate known bounds."""
    params: dict[str, int] = dict(spec.defaults) if spec is not None else {}
    if overrides:
        for key, val in overrides.items():
            if not isinstance(val, int) or isinstance(val, bool):
                raise ValueError(f"Beverage parameter {key} must be an integer, got {val!r}")
            if spec is not None and spec.ranges:
                if key not in spec.ranges:
                    allowed = ", ".join(sorted(spec.ranges))
                    raise ValueError(
                        f"Parameter {key!r} is not supported for this recipe (allowed: {allowed})."
                    )
                min_v, max_v = spec.ranges[key]
                if not (min_v <= val <= max_v):
                    raise ValueError(
                        f"Parameter {key} must be between {min_v} and {max_v} for this recipe (got {val})."
                    )
            params[key] = val
    return params


def validate_brew_preconditions(
    status_doc: dict[str, Any] | None,
    *,
    spec: RecipeSpec | None = None,
) -> None:
    """Ensure machine state, alarms, and required accessories allow safe brewing."""
    if not isinstance(status_doc, dict) or not status_doc:
        raise ValueError("Machine status is not yet available; wait for shadow telemetry before brewing.")

    machine_status = status_doc.get("Status")
    if not isinstance(machine_status, str) or machine_status.casefold() != "idle":
        raise ValueError(
            f"Machine must be Idle before brewing (current status: {machine_status or 'unknown'})."
        )

    alarms = status_doc.get("alarms")
    active_blocking: list[str] = []
    if isinstance(alarms, dict):
        for alarm in sorted(_BLOCKING_ALARMS):
            if alarms.get(alarm) is True:
                active_blocking.append(alarm)

    peripherals = status_doc.get("peripherals")
    if (
        isinstance(peripherals, dict)
        and peripherals.get("WaterTankLow") is True
        and "TankLevel" not in active_blocking
    ):
        active_blocking.append("WaterTankLow")

    if active_blocking:
        raise ValueError(
            "Cannot brew while blocking machine alarms are active: " + ", ".join(active_blocking)
        )

    if spec is None or spec.accessory is None:
        return

    accessories = status_doc.get("accessories")
    if not isinstance(accessories, dict) or not accessories:
        return

    if spec.accessory == "water_spout":
        water_ok = accessories.get("Water") is True or (
            "Water" not in accessories
            and isinstance(peripherals, dict)
            and peripherals.get("WaterSpout") is True
        )
        if not water_ok:
            raise ValueError("Hot water spout accessory must be attached for this recipe.")
    elif spec.accessory == "hot_milk":
        if accessories.get("IDFHot") is not True:
            raise ValueError("Hot milk carafe (LatteCrema Hot) must be attached for this recipe.")
    elif spec.accessory == "cold_milk":
        if accessories.get("IDFCold") is not True:
            raise ValueError("Cold milk carafe (LatteCrema Cool) must be attached for this recipe.")
