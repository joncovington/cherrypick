"""A condor with both sides stopped frees its buying power, its slot and its strikes for entries, however
far apart the two stops were; with one side stopped it still counts in full. Paper and live alike.

Rows are built through the ledger's own writers, the ones both loops call.
"""

from __future__ import annotations

import pytest
from test_live_scaffold import DAY, LC, LP, SC, SP, FakeBroker, _config, _entry_snapshot, _init_db

from cherrypick.meic import live_loop, paper

OID = "OLD-XSP-1"

# Each limit alone, set so the one seeded condor binds it and a fresh entry does not.
LIMITS = {
    "slot": ({"max_concurrent_ics": 1}, "max_concurrent_ics_reached"),
    "buying power": ({"max_open_bp_dollars": 500}, "max_open_bp_reached"),
    "strikes": ({"overlap_scope": "all"}, "strike_overlap"),
}


def _params(limit: str) -> dict:
    params = paper.live_params(_config())
    params.update(
        max_concurrent_ics=99,
        max_open_bp_dollars=None,
        overlap_scope="none",
        min_seconds_between_entries=0,
        stagger_entries=False,
    )
    params.update(LIMITS[limit][0])
    return params


def _seed(db_path: str, arm: str, *, stops=(), quantity: int = 1) -> None:
    """One condor on the candidate's own strikes, its `stops` sides stopped one after the other."""
    paper._save_trade(
        {
            "ic_order_id": OID, "trade_date": DAY, "entry_time": f"{DAY} 11:00:00", "expiration": DAY,
            "symbol": "XSP", "put_strike": 583, "call_strike": 598, "wing_width": 5,
            "put_symbol": SP, "call_symbol": SC, "long_put_symbol": LP, "long_call_symbol": LC,
            "put_credit": 0.5, "call_credit": 0.5, "net_credit": 1.0, "quantity": quantity,
            "status": "open", "arm": arm, "fees": 0,
        },
        db_path,
    )  # fmt: skip
    for side in stops:
        decision = {"action": f"stop_{side}", f"{side}_exit_price": 2.0}
        paper._apply_exit_decision(_row(db_path, arm), decision, "XSP", db_path)


def _row(db_path: str, arm: str) -> dict:
    (row,) = [t for t in paper._get_open_trades("XSP", arm, DAY, db_path) if t["ic_order_id"] == OID]
    return row


def _paper_entry(tmp_path, monkeypatch, limit: str, stops) -> dict:
    db_path = _init_db(tmp_path, "paper.db")
    _seed(db_path, "capped", stops=stops)
    params = _params(limit)
    monkeypatch.setattr(paper, "load_profiles", lambda: {"capped": {}})
    monkeypatch.setattr(paper, "_merged_params", lambda _base, _profile: dict(params))
    # The seeded row is what the tick finds, so its exits are not under test here.
    monkeypatch.setattr(paper, "evaluate_open_trade", lambda *_a, **_k: {"action": "hold"})
    out = paper.process_symbol(_entry_snapshot(), db_path, "paper")
    (action,) = [a for a in out["results"]["capped"] if "entry" in a]
    return action


def _live_entry(tmp_path, limit: str, stops, **row_fields) -> dict:
    db_path = _init_db(tmp_path)
    _seed(db_path, "live", stops=stops)
    if row_fields:
        paper._update_trade(OID, row_fields, db_path)
    return live_loop._manage_entry(
        "XSP", _entry_snapshot(), _params(limit), db_path, FakeBroker(), live=False, log=lambda *_: None
    )


@pytest.mark.parametrize("limit", LIMITS)
def test_paper_one_side_stopped_still_counts(tmp_path, monkeypatch, limit):
    assert _paper_entry(tmp_path, monkeypatch, limit, ("put",)) == {
        "entry": "skipped",
        "reason": LIMITS[limit][1],
    }


@pytest.mark.parametrize("limit", LIMITS)
def test_paper_both_sides_stopped_at_different_times_frees_the_condor(tmp_path, monkeypatch, limit):
    assert _paper_entry(tmp_path, monkeypatch, limit, ("put", "call"))["entry"] == "filled"


@pytest.mark.parametrize("limit", LIMITS)
def test_live_one_side_stopped_still_counts(tmp_path, limit):
    out = _live_entry(tmp_path, limit, ("call",))
    assert (out["entry"], out.get("reason")) == ("skipped", LIMITS[limit][1])


@pytest.mark.parametrize("limit", LIMITS)
def test_live_both_sides_stopped_at_different_times_frees_the_condor(tmp_path, limit):
    assert _live_entry(tmp_path, limit, ("call", "put"))["entry"] == "dry_run"


@pytest.mark.parametrize("limit", LIMITS)
def test_live_a_close_still_working_counts(tmp_path, limit):
    """The second side's close is placed and unfilled: no stop cost yet, so it is held."""
    out = _live_entry(tmp_path, limit, ("put",), call_stop_order_id="ORD9", call_stop_fill_status="pending")
    assert (out["entry"], out.get("reason")) == ("skipped", LIMITS[limit][1])


@pytest.mark.parametrize("limit", LIMITS)
def test_live_a_recorded_cost_still_marked_pending_counts(tmp_path, limit):
    """Both costs are written and the second side is not yet marked filled: still held."""
    out = _live_entry(tmp_path, limit, ("put", "call"), call_stop_fill_status="pending")
    assert (out["entry"], out.get("reason")) == ("skipped", LIMITS[limit][1])


@pytest.mark.parametrize(
    ("row", "held"),
    [
        ({}, True),
        ({"put_stop_cost": 2.0}, True),
        ({"put_stop_cost": 2.0, "call_stop_cost": 0.0}, False),
        ({"put_stop_cost": 2.0, "call_stop_cost": 2.0, "call_stop_fill_status": "filled"}, False),
        # Live writes a filled close's cost before it marks the side filled.
        ({"put_stop_cost": 2.0, "call_stop_cost": 2.0, "call_stop_fill_status": "pending"}, True),
    ],
)
def test_holds_a_leg(row, held):
    assert paper.holds_a_leg(row) is held
