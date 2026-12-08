"""The kit's VIX bands are core's, and the ones items 123 and 124 declared."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from cherrypick.core import volindex

from cherrypick.backtest.study import bands

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _script(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_kits_bands_are_cores_object():
    assert bands.MEIC_BANDS is volindex.MEIC_BANDS


def test_items_123_and_124_declared_the_same_bands():
    for name in ("pm_put_spread_stop_item123", "pm_put_spread_vix_item124"):
        assert _script(name).VIX_BANDS == bands.MEIC_BANDS, name
