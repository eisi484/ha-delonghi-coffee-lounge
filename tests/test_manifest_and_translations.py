"""Tests for manifest, hacs.json, and translation key parity."""

from __future__ import annotations

import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMP = ROOT / "custom_components" / "delonghi_coffee"


def _flatten_keys(obj: dict, prefix: str = "") -> set[str]:
    keys: set[str] = set()
    for k, v in obj.items():
        path = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            keys.update(_flatten_keys(v, path))
        else:
            keys.add(path)
    return keys


class TestManifestAndTranslations(unittest.TestCase):
    def test_manifest_and_hacs_json(self) -> None:
        manifest = json.loads((COMP / "manifest.json").read_text(encoding="utf-8"))
        hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
        keys = list(manifest.keys())
        self.assertEqual(keys[:2], ["domain", "name"])
        self.assertEqual(keys[2:], sorted(keys[2:]))
        self.assertEqual(manifest["domain"], "delonghi_coffee")
        self.assertTrue(manifest["config_flow"])
        self.assertEqual(hacs["name"], "De'Longhi Coffee Lounge")
        card_js = COMP / "frontend" / "delonghi-coffee-card.js"
        self.assertTrue(card_js.is_file())
        card_src = card_js.read_text(encoding="utf-8")
        self.assertIn("delonghi-coffee-card", card_src)
        match = re.search(r'const\s+CARD_VERSION\s*=\s*"([^"]+)"', card_src)
        self.assertIsNotNone(match, "CARD_VERSION not found in delonghi-coffee-card.js")
        self.assertEqual(match.group(1), manifest["version"])

    def test_strings_matches_en_and_de_parity(self) -> None:
        strings = json.loads((COMP / "strings.json").read_text(encoding="utf-8"))
        en = json.loads((COMP / "translations" / "en.json").read_text(encoding="utf-8"))
        de = json.loads((COMP / "translations" / "de.json").read_text(encoding="utf-8"))
        self.assertEqual(strings, en)
        self.assertEqual(_flatten_keys(en), _flatten_keys(de))

    def test_entity_translation_keys_exist_in_strings(self) -> None:
        import ast
        from _loader import load_module

        const = load_module("const")
        stats = load_module("statistics")
        strings = json.loads((COMP / "strings.json").read_text(encoding="utf-8"))
        entity_strings = strings["entity"]

        # Check all dynamically constructed sensor keys from const & statistics.
        for key in (
            *const.BREWING_STATISTICS_KEYS.values(),
            *const.BREWING_CLUSTER_KEYS.values(),
            "brewing_hours",
            "recipe_brew_count",
            *stats.ELETTA_ULTRA_RECIPE_KEYS.values(),
        ):
            self.assertIn(key, entity_strings["sensor"], f"Missing sensor translation key: {key}")

        # Check static _attr_translation_key declarations across platforms.
        for platform in ("sensor", "binary_sensor", "switch", "select", "button"):
            tree = ast.parse((COMP / f"{platform}.py").read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Name) and target.id == "_attr_translation_key":
                            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                                self.assertIn(
                                    node.value.value,
                                    entity_strings[platform],
                                    f"Missing {platform} translation key: {node.value.value}",
                                )
