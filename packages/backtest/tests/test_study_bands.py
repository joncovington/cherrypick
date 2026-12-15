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


def test_a_close_on_a_bands_top_is_in_that_band():
    tops = dict(bands.MEIC_BANDS)
    assert bands.band_of(tops["low"]) == "low" and bands.band_of(tops["low"] + 0.01) == "elevated"
    assert bands.band_of(1000.0) == bands.MEIC_BANDS[-1][0]


def test_a_session_is_tagged_by_the_close_before_it_never_its_own():
    series = {"2024-01-02": 12.0, "2024-01-03": 30.0}
    got = bands.prior_closes(series, {"2024-01-02", "2024-01-03", "2024-01-04"})
    assert got == {"2024-01-02": None, "2024-01-03": 12.0, "2024-01-04": 30.0}


def test_compare_reads_the_kits_tagging():
    from cherrypick.backtest.study import detail

    assert detail.band_of is bands.band_of and detail.prior_closes is bands.prior_closes
