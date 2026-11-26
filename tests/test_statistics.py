"""Tests for BrewingStatisticsTotals parsing and Eletta Ultra recipe mapping."""

from __future__ import annotations

import unittest

from _loader import load_module

load_module("const")
stats_mod = load_module("statistics")


class TestStatistics(unittest.TestCase):
    def test_parse_brewing_statistics(self) -> None:
        reported = {
            "Brew": 142,
            "Stopped": 5,
            "InError": 1,
            "TimeOfDay": {"Time6_8": 40, "Time9_11": 55, "Unknown": 9},
            "Recipes": [
                {"ID": 3, "Brew": 12},
                {"ID": 7, "Brew": 30},
                {"ID": 999, "Brew": 4},
                {"ID": 5, "Brew": 1},
                {"ID": 5, "Brew": 2},  # conflict -> excluded
            ],
            "Clusters": [
                {"Name": "HOT", "Brew": 130},
                {"Name": "COLD", "Brew": 12},
            ],
        }

        parsed = stats_mod.parse_brewing_statistics(reported)
        self.assertEqual(parsed.counters, {"brew_count": 142, "stopped_brew_count": 5, "brewing_error_count": 1})
        self.assertEqual(parsed.time_of_day, {"Time6_8": 40, "Time9_11": 55})
        self.assertEqual(parsed.recipes, {3: 12, 7: 30, 999: 4})
        self.assertEqual(parsed.clusters, {"hot_brew_count": 130, "cold_brew_count": 12})

    def test_eletta_ultra_recipe_mapping(self) -> None:
        self.assertEqual(
            stats_mod.recipe_translation_key("ECAM47080", 3),
            "recipe_filter_coffee_brew_count",
        )
        self.assertEqual(
            stats_mod.recipe_translation_key("ECAM472.85.MB", 7),
            "recipe_cappuccino_brew_count",
        )
        self.assertIsNone(stats_mod.recipe_translation_key("ECAM47080", 999))
        self.assertIsNone(stats_mod.recipe_translation_key("ECAM63070", 3))
