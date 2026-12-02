"""The weeklyput spread arm (item 112) is item 78's `long3` trade, to the cent, on the same quotes.

Item 78's `spread_trade` judged the trade; the paper arm must be that trade. Both are handed one
invented Black-76 chain (no store is read) and the expiry chain item 78 settles on: the two legs,
the credit, every cost, the net and the buying power must agree. The module settles at the posted
close where item 78 used the expiry close's parity forward, so the module is settled here at that
same forward.

CI runs this with weeklyput's job. A change to item 78's script runs every job (anything under
`packages/backtest/scripts/` does), but a change to the backtest study kit alone (`Chain`) runs only
the backtest job; this pin then waits for the next run of weeklyput's, a gap said here rather than
closed by tying the two jobs together."""

from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import pytest
from cherrypick.backtest.study.chains import Chain
from cherrypick.core import bs

from cherrypick.weeklyput import engine

#: The study loads the backtest package's kit, so this package's CI job installs that package too.
_spec = importlib.util.spec_from_file_location(
    "index_put_spread_item78",
    Path(__file__).resolve().parents[2] / "backtest" / "scripts" / "index_put_spread_item78.py",
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

ENTRY, EXPIRY = "2024-06-07", "2024-06-14"
YEARS = (date.fromisoformat(EXPIRY) - date.fromisoformat(ENTRY)).days / 365.0


def rows(fwd: float, years: float | None, vol: float = 0.20, half: float = 0.01) -> list[tuple]:
    """(strike, right, bid, ask), strikes 1 apart from 70 to 130, a cent either side of Black at
    r = 0; at expiry (`years` None) each leg at its intrinsic."""
    out = []
    for k in range(70, 131):
        for r in ("C", "P"):
            p = bs.price(fwd, k, years, vol, r, 0.0) if years else bs.intrinsic(fwd, k, r)
            out.append((float(k), r, max(p - half, 0.0), max(p, 0.0) + half))
    return out


@pytest.mark.parametrize(
    "symbol,fee_symbol,style", [("SPY", "SPY", engine.PHYSICAL), ("SPXW", "SPX", engine.CASH)]
)
@pytest.mark.parametrize("f_exp", [104.0, 95.5, 90.0])  # above both strikes, between them, below both
def test_the_paper_spread_is_item78s_long3_trade(symbol, fee_symbol, style, f_exp):
    entry_rows, exp_rows = rows(100.0, YEARS), rows(f_exp, None)
    theirs = m.spread_trade(
        symbol, Chain(entry_rows, ENTRY, EXPIRY), Chain(exp_rows, EXPIRY, EXPIRY), m.ARMS["long3"]
    )
    assert "skip" not in theirs

    plan = engine.plan_entry(chain=entry_rows, years=YEARS, fee_symbol=fee_symbol, long_delta=m.ARMS["long3"])
    assert plan["ok"]
    ours = engine.settle(plan, theirs["f1"], style)

    assert [plan["strike"], plan["long_strike"]] == theirs["strikes"]
    assert plan["entry_value"] == pytest.approx(theirs["credit"], abs=0.01)
    assert -ours["exit_value"] == pytest.approx(theirs["payoff"], abs=0.01)
    assert ours["fees"] + ours["slippage"] + ours["settlement"] == pytest.approx(theirs["costs"], abs=0.01)
    assert ours["net_pnl"] == pytest.approx(theirs["net"], abs=0.01)
    assert plan["capital"] == pytest.approx(theirs["bp"], abs=0.01)
