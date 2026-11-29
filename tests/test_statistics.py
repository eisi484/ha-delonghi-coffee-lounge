"""Tests for BrewingStatisticsTotals and DrinkVisibility parsing and Eletta Ultra drink mapping."""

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
            "ExtraShot": 2,
            "TimeOfDay": {"Time6_8": 40, "Time9_11": 55, "Unknown": 9},
            "Recipes": [
                {"ID": 1, "Brew": 76},
                {"ID": 3, "Brew": 12},
                {"ID": 7, "Brew": 30},
                {"ID": 999, "Brew": 4},
                {"ID": 5, "Brew": 1},
                {"ID": 5, "Brew": 2},  # conflict -> excluded
            ],
            "Clusters": [
                {"Name": "HOT", "Brew": 130},
                {"Name": "COLD", "Brew": 12},
                {"Name": "COFFEE", "Brew": 140},
            ],
            "Aroma": {"Default": 100, "Soul": 20, "Invalid": "x"},
            "Length": {"Small": 50, "NoLength": 80},
            "CoffeeMoments": {"Work_Morning": 60, "Holiday_Morning": 30},
        }

        parsed = stats_mod.parse_brewing_statistics(reported)
        self.assertEqual(parsed.counters, {"brew_count": 142, "stopped_brew_count": 5, "brewing_error_count": 1})
        self.assertEqual(parsed.time_of_day, {"Time6_8": 40, "Time9_11": 55})
        self.assertEqual(parsed.recipes, {1: 76, 3: 12, 7: 30, 999: 4})
        self.assertEqual(parsed.clusters, {"hot_brew_count": 130, "cold_brew_count": 12})
        self.assertEqual(parsed.all_clusters, {"HOT": 130, "COLD": 12, "COFFEE": 140})
        self.assertEqual(parsed.extra_shot, 2)
        self.assertEqual(parsed.aroma, {"Default": 100, "Soul": 20})
        self.assertEqual(parsed.length, {"Small": 50, "NoLength": 80})
        self.assertEqual(parsed.coffee_moments, {"Work_Morning": 60, "Holiday_Morning": 30})

    def test_parse_drink_visibility(self) -> None:
        vis = stats_mod.parse_drink_visibility(
            {
                "id_33": 1,
                "id_1": 1,
                "id_87": 0,
                "id_230": False,
                "id_231": True,
                "ignored_key": 1,
                "id_bad": 1,
                "id_99": 2,
            }
        )
        self.assertEqual(vis.flags, {1: True, 33: True, 87: False, 230: False, 231: True})
        self.assertEqual(vis.visible_ids, [1, 33, 231])
        self.assertEqual(vis.hidden_ids, [87, 230])
        self.assertEqual(vis.visible_count, 3)
        self.assertEqual(vis.total_count, 5)

    def test_eletta_ultra_recipe_mapping_and_names(self) -> None:
        self.assertEqual(len(stats_mod.ELETTA_ULTRA_RECIPE_KEYS), 64)
        self.assertEqual(len(stats_mod.ELETTA_ULTRA_DRINK_NAMES), 70)
        self.assertEqual(
            stats_mod.recipe_translation_key("ECAM47080", 1),
            "recipe_espresso_brew_count",
        )
        self.assertEqual(
            stats_mod.recipe_translation_key("ECAM47080", 3),
            "recipe_filter_coffee_brew_count",
        )
        self.assertEqual(
            stats_mod.recipe_translation_key("ECAM472.85.MB", 7),
            "recipe_cappuccino_brew_count",
        )
        self.assertEqual(stats_mod.recipe_display_name("ECAM47080", 120), "Cold Brew Coffee")
        self.assertEqual(stats_mod.recipe_display_name("ECAM47080", 230), "Custom 1")
        self.assertIsNone(stats_mod.recipe_translation_key("ECAM47080", 999))
        self.assertIsNone(stats_mod.recipe_translation_key("ECAM63070", 3))

    def test_recipe_lookup_parameters_and_preconditions(self) -> None:
        self.assertEqual(stats_mod.resolve_recipe_id("ECAM47080", 1), 1)
        self.assertEqual(stats_mod.resolve_recipe_id("ECAM47080", "Espresso"), 1)
        self.assertEqual(stats_mod.resolve_recipe_id("ECAM47080", "caffe latte"), 9)
        self.assertEqual(stats_mod.resolve_recipe_id("ECAM47080", "2x_espresso"), 4)
        self.assertIsNone(stats_mod.resolve_recipe_id("ECAM47080", "nonexistent_drink"))
        self.assertIsNone(stats_mod.resolve_recipe_id("ECAM63070", "Espresso"))

        esp_spec = stats_mod.get_recipe_spec("ECAM47080", 1)
        self.assertIsNotNone(esp_spec)
        self.assertEqual(stats_mod.build_beverage_parameters(esp_spec), {"Water": 40, "Aroma": 4})
        self.assertEqual(
            stats_mod.build_beverage_parameters(esp_spec, overrides={"Water": 55, "Aroma": 0}),
            {"Water": 55, "Aroma": 0},
        )
        with self.assertRaises(ValueError):
            stats_mod.build_beverage_parameters(esp_spec, overrides={"Water": 10})
        with self.assertRaises(ValueError):
            stats_mod.build_beverage_parameters(esp_spec, overrides={"MilkQty": 100})

        idle_status = {
            "Status": "Idle",
            "alarms": {"TankLevel": False, "Waste": False, "Descale": True},
            "peripherals": {"WaterTankLow": False},
            "accessories": {"None": True, "IDFHot": False, "IDFCold": False, "Water": False},
        }
        stats_mod.validate_brew_preconditions(idle_status, spec=esp_spec)

        with self.assertRaises(ValueError):
            stats_mod.validate_brew_preconditions({**idle_status, "Status": "Standby"}, spec=esp_spec)
        with self.assertRaises(ValueError):
            stats_mod.validate_brew_preconditions(
                {**idle_status, "alarms": {"TankLevel": True}},
                spec=esp_spec,
            )

        cap_spec = stats_mod.get_recipe_spec("ECAM47080", 7)
        with self.assertRaises(ValueError):
            stats_mod.validate_brew_preconditions(idle_status, spec=cap_spec)
        stats_mod.validate_brew_preconditions(
            {**idle_status, "accessories": {"IDFHot": True}},
            spec=cap_spec,
        )

        iced_cap_spec = stats_mod.get_recipe_spec("ECAM47080", 51)
        with self.assertRaises(ValueError):
            stats_mod.validate_brew_preconditions(idle_status, spec=iced_cap_spec)
        stats_mod.validate_brew_preconditions(
            {**idle_status, "accessories": {"IDFCold": True}},
            spec=iced_cap_spec,
        )

        hot_water_spec = stats_mod.get_recipe_spec("ECAM47080", 16)
        with self.assertRaises(ValueError):
            stats_mod.validate_brew_preconditions(idle_status, spec=hot_water_spec)
        stats_mod.validate_brew_preconditions(
            {**idle_status, "accessories": {"Water": True}},
            spec=hot_water_spec,
        )

    def test_get_selectable_recipe_names_filters_by_visibility(self) -> None:
        all_names = stats_mod.get_selectable_recipe_names("ECAM47080")
        self.assertEqual(len(all_names), 64)
        self.assertEqual(all_names[0], "Espresso")

        vis = stats_mod.DrinkVisibility(flags={1: True, 7: True, 8: False, 230: True})
        filtered = stats_mod.get_selectable_recipe_names("ECAM47080", vis)
        self.assertEqual(filtered, ["Espresso", "Cappuccino"])
        self.assertEqual(stats_mod.get_selectable_recipe_names("ECAM63070"), [])

    def test_german_recipe_names_and_lookup(self) -> None:
        self.assertEqual(stats_mod.recipe_display_name("ECAM47080", 3), "Long")
        self.assertEqual(stats_mod.recipe_display_name("ECAM47080", 3, language="de"), "Filterkaffee")
        self.assertEqual(stats_mod.recipe_display_name("ECAM47080", 81, language="de-DE"), "Cappuccino To Go")
        self.assertEqual(stats_mod.resolve_recipe_id("ECAM47080", "Filterkaffee"), 3)
        self.assertEqual(stats_mod.resolve_recipe_id("ECAM47080", "Long"), 3)
        self.assertEqual(stats_mod.resolve_recipe_id("ECAM47080", "Cappuccino To Go"), 81)
        vis = stats_mod.DrinkVisibility(flags={3: True, 12: True, 16: True})
        self.assertEqual(
            stats_mod.get_selectable_recipe_names("ECAM47080", vis, language="de"),
            ["Filterkaffee", "Heiße Milch", "Heißwasser"],
        )
