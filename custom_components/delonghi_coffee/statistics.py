"""Pure parser and model mapping for AWS IoT `BrewingStatisticsTotals` shadow."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .const import (
    BREWING_CLUSTER_KEYS,
    BREWING_STATISTICS_KEYS,
    BREWING_TIME_OF_DAY_KEYS,
)

_MAX_RECIPE_ID = (1 << 32) - 1

ELETTA_ULTRA_MODELS: frozenset[str] = frozenset(
    {"ECAM47070", "ECAM47075", "ECAM47075TXB", "ECAM47080", "ECAM47285MB"}
)

ELETTA_ULTRA_RECIPE_KEYS: dict[int, str] = {
    3: "recipe_filter_coffee_brew_count",
    7: "recipe_cappuccino_brew_count",
    8: "recipe_latte_macchiato_brew_count",
    29: "recipe_cafe_con_leche_brew_count",
    32: "recipe_mild_filter_brew_count",
    33: "recipe_caffe_crema_brew_count",
    35: "recipe_black_eye_brew_count",
    52: "recipe_iced_latte_macchiato_brew_count",
}


@dataclass(frozen=True, slots=True)
class BrewingStatistics:
    """Parsed read-only counters from `BrewingStatisticsTotals`."""

    counters: dict[str, int] = field(default_factory=dict)
    time_of_day: dict[str, int] = field(default_factory=dict)
    recipes: dict[int, int] = field(default_factory=dict)
    clusters: dict[str, int] = field(default_factory=dict)


def _nonnegative_ints(source: Any, mapping: dict[str, str]) -> dict[str, int]:
    if not isinstance(source, dict):
        return {}
    result: dict[str, int] = {}
    for src_key, dst_key in mapping.items():
        val = source.get(src_key)
        if type(val) is int and val >= 0:
            result[dst_key] = val
    return result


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
    clusters = _nonnegative_ints(
        _parse_rows(reported.get("Clusters"), "Name"),
        BREWING_CLUSTER_KEYS,
    )
    return BrewingStatistics(
        counters=counters,
        time_of_day=time_of_day,
        recipes=recipes,
        clusters=clusters,
    )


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
