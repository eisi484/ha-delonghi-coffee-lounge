"""Load pure-Python component submodules without requiring the full HA runtime."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import types

COMPONENT_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "delonghi_coffee"
PKG_NAME = "delonghi_coffee_pkg"


def ensure_package() -> str:
    if PKG_NAME not in sys.modules:
        pkg = types.ModuleType(PKG_NAME)
        pkg.__path__ = [str(COMPONENT_DIR)]
        sys.modules[PKG_NAME] = pkg
    return PKG_NAME


def load_module(name: str):
    pkg = ensure_package()
    full_name = f"{pkg}.{name}"
    if full_name in sys.modules:
        return sys.modules[full_name]
    spec = importlib.util.spec_from_file_location(full_name, COMPONENT_DIR / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[full_name] = module
    spec.loader.exec_module(module)
    return module
