"""Tests for recursive shadow delta merging in __init__.py."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any
import unittest


def _load_deep_merge():
    init_path = (
        Path(__file__).resolve().parents[1]
        / "custom_components"
        / "delonghi_coffee"
        / "__init__.py"
    )
    source = init_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(init_path))
    func_nodes = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "_deep_merge"
    ]
    assert len(func_nodes) == 1, "_deep_merge not found in __init__.py"
    mod = ast.Module(body=func_nodes, type_ignores=[])
    ns: dict[str, Any] = {"Any": Any}
    exec(compile(mod, filename=str(init_path), mode="exec"), ns)
    return ns["_deep_merge"]


_deep_merge = _load_deep_merge()


class TestDeepMerge(unittest.TestCase):
    """Verify _deep_merge semantics for AWS IoT shadow update/accepted deltas."""

    def test_nested_dicts_merge_without_mutating_inputs(self) -> None:
        base = {
            "Editable": {
                "UserConf": {"WaterHardness": 3, "Sounds": True},
                "AutoOff": 30,
            },
            "NotEditable": {"WaterTotQty": 1000},
        }
        update = {
            "Editable": {
                "UserConf": {"Sounds": False},
            }
        }

        merged = _deep_merge(base, update)

        self.assertEqual(
            merged,
            {
                "Editable": {
                    "UserConf": {"WaterHardness": 3, "Sounds": False},
                    "AutoOff": 30,
                },
                "NotEditable": {"WaterTotQty": 1000},
            },
        )
        # Base and nested dicts must not be mutated in place
        self.assertTrue(base["Editable"]["UserConf"]["Sounds"])
        self.assertIsNot(merged, base)
        self.assertIsNot(merged["Editable"], base["Editable"])
        self.assertIsNot(merged["Editable"]["UserConf"], base["Editable"]["UserConf"])

    def test_lists_are_replaced_not_merged(self) -> None:
        base = {"alarms": {"Active": ["TankLevel", "Waste"]}, "flags": [1, 2, 3]}
        update = {"alarms": {"Active": ["NoCoffee"]}, "flags": [9]}

        merged = _deep_merge(base, update)

        self.assertEqual(merged["alarms"]["Active"], ["NoCoffee"])
        self.assertEqual(merged["flags"], [9])
        self.assertEqual(base["alarms"]["Active"], ["TankLevel", "Waste"])

    def test_none_values_remove_keys(self) -> None:
        base = {
            "LanIpAddress": "192.168.1.50",
            "Editable": {"UserConf": {"Sounds": True, "Temp": 2}},
        }
        update = {
            "LanIpAddress": None,
            "NonExistent": None,
            "Editable": {"UserConf": {"Sounds": None}},
        }

        merged = _deep_merge(base, update)

        self.assertEqual(merged, {"Editable": {"UserConf": {"Temp": 2}}})
        # Base must not be mutated
        self.assertEqual(base["LanIpAddress"], "192.168.1.50")
        self.assertTrue(base["Editable"]["UserConf"]["Sounds"])


if __name__ == "__main__":
    unittest.main()
