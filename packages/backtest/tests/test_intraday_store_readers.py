"""The studies on the full set's intraday stores read them through core's reader, never by their own
SQL, so a store's layout can change without touching a study. `ON_THE_READER` is every script moved."""

from __future__ import annotations

from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
ON_THE_READER = (
    "flyagonal_item118.py",
    "pl5_hedged_bwb_item117.py",
    "spx_weekly_super_bull_item146.py",
    "weekend_settle_item152.py",
)


@pytest.mark.parametrize("name", ON_THE_READER)
def test_the_script_names_no_intraday_table(name):
    source = (SCRIPTS / name).read_text(encoding="utf-8")
    assert "IntradayChains.open(" in source
    assert "intraday_chain_" not in source
