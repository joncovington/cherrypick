"""`backfill`: a follower replayed through a session's recorded ticks, as if it had ticked them."""

import json
import pathlib

import pytest
from cherrypick.core import looplock
from test_half_day import HALF
from test_paper_loop import DAY, NEXT, _follow, _lots, _tick

from cherrypick.ladder import cli, db, paper_loop

ARM = "live-shadow"

#: Each tick: (hh:mm, SOXL bid, SOXL ask). Level 1 is 18.60 and level 2 17.29 under a 20.00 close.
#: 10:01 crosses level 1 from above (fill at the limit); 10:02 gaps under level 2 is crossed too;
#: 10:03 lifts the bid over level 2's target (17.99) and sells that lot.
TICKS = [("10:00", 19.00, 19.02), ("10:01", 18.50, 18.52), ("10:02", 17.20, 17.22), ("10:03", 18.10, 18.12)]


def _plain(config):
    """The follower's config with the follower switched off: what ticked before it was on."""
    cfg = _follow(config)
    return {**cfg, "arms": {**cfg["arms"], ARM: {"follows_live": True, "enabled": False}}}


def _session(cache, ledger, cfg_for, *, day=DAY, ticks=TICKS):
    for i, (hhmm, bid, ask) in enumerate(ticks):
        for s in ("TQQQ", "SOXL"):
            cache.summary(s, day, prev_day_close=20.0)
        cache.quote("SOXL", bid, ask).quote("TQQQ", 30.0, 30.02)
        _tick(cfg_for(i), ledger, cache, day=day, hhmm=hhmm)


def _late_joiner(config, ledger, cache, *, day=DAY):
    """Ticks the session without the follower, then switches it on for the last tick: today's case."""
    last = len(TICKS) - 1
    _session(cache, ledger, lambda i: _follow(config) if i == last else _plain(config), day=day)


def _path(tmp_path) -> str:
    return str(tmp_path / "paper_trades.db")


def _replay(config, tmp_path, **kw):
    kw.setdefault("arm", ARM)
    kw.setdefault("day", DAY)
    return paper_loop.replay_session(config, _path(tmp_path), **kw)


def _counts(ledger) -> dict:
    return {
        t: ledger.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # noqa: S608 - fixed names
        for t in (
            "ladder_positions",
            "ladder_decisions",
            "ladder_snapshots",
            "ladder_loop_iterations",
            "measurement_breaks",
        )
    }


def _backups(tmp_path) -> list:
    return sorted(pathlib.Path(tmp_path).glob("paper_trades.db.bak-backfill-*"))


LOT_COLS = (
    "position_id, arm, symbol, quantity, buy_level, buy_price, buy_session, buy_time, status, target_price, "
    "sell_price, sell_session, sell_time, entry_value, exit_value, net_pnl"
)


def _arm_lots(conn, arm=ARM):
    return [
        tuple(r)
        for r in conn.execute(
            f"SELECT {LOT_COLS} FROM ladder_positions WHERE arm = ? ORDER BY position_id", (arm,)
        )
    ]  # noqa: S608


def _arm_decisions(conn, arm=ARM):
    return sorted(
        tuple(r)
        for r in conn.execute(
            "SELECT trade_date, symbol, mode, reason, accepted, occurrences, detail FROM ladder_decisions "
            "WHERE arm = ? AND mode != 'backfill'",
            (arm,),
        )
    )


def test_a_backfilled_follower_matches_one_that_ticked_the_whole_session(config, ledger, cache, tmp_path):
    whole = db.connect(str(tmp_path / "whole" / "paper_trades.db"))
    _session(cache, whole, lambda i: _follow(config))
    _late_joiner(config, ledger, cache)
    assert _arm_lots(ledger) != _arm_lots(whole)  # joined late, it missed the session's dips
    out = _replay(_follow(config), tmp_path, replace=True)
    assert out["ok"] is True, out
    assert _arm_lots(ledger) == _arm_lots(whole)
    assert _arm_decisions(ledger) == _arm_decisions(whole)
    assert (out["bought"], out["sold"]) == (2, 1)
    assert any(r[8] == "closed" for r in _arm_lots(ledger))


def test_backfill_stamps_lots_and_decisions_with_the_recorded_tick(config, ledger, cache, tmp_path):
    _late_joiner(config, ledger, cache)
    _replay(_follow(config), tmp_path, replace=True)
    ticks = {r[0] for r in ledger.execute("SELECT ts FROM ladder_snapshots WHERE kind = 'tick'")}
    lots = db.open_lots(ledger, ARM) + db.positions(ledger, status="closed")
    assert lots and all(lot["buy_time"] in ticks for lot in lots if lot["arm"] == ARM)
    rows = ledger.execute(
        "SELECT first_ts, last_ts FROM ladder_decisions WHERE arm = ? AND mode = 'entry'", (ARM,)
    ).fetchall()
    assert rows and all(r[0] in ticks and r[1] in ticks for r in rows)


def test_backfill_replays_tick_by_tick_across_funds_for_the_caps(config, ledger, cache, tmp_path):
    """With one slot across two live funds, the fund that dipped first takes it, as the minute loop would."""
    cfg = _follow(config, symbols=["TQQQ", "SOXL"], max_open_lots_total=1, max_open_lots=1)
    off = {**cfg, "arms": {**cfg["arms"], ARM: {"follows_live": True, "enabled": False}}}
    steps = [("10:00", (40.0, 40.02), (19.0, 19.02)), ("10:01", (40.0, 40.02), (18.5, 18.52)),
             ("10:02", (18.5, 18.52), (18.5, 18.52))]  # fmt: skip
    for i, (hhmm, tq, sx) in enumerate(steps):
        cache.summary("TQQQ", DAY, prev_day_close=20.0).summary("SOXL", DAY, prev_day_close=20.0)
        cache.quote("TQQQ", *tq).quote("SOXL", *sx)
        _tick(cfg if i == len(steps) - 1 else off, ledger, cache, hhmm=hhmm)
    _replay(cfg, tmp_path, replace=True)
    assert [lot["symbol"] for lot in _lots(ledger, ARM)] == ["SOXL"]


def test_backfill_writes_no_snapshot_or_iteration_and_touches_no_other_arm(config, ledger, cache, tmp_path):
    _late_joiner(config, ledger, cache)
    before = _counts(ledger)
    others = {
        a: (_arm_lots(ledger, a), _arm_decisions(ledger, a)) for a in ("chain", "once", "decay", "session")
    }
    _replay(_follow(config), tmp_path, replace=True)
    after = _counts(ledger)
    for t in ("ladder_snapshots", "ladder_loop_iterations", "measurement_breaks"):
        assert after[t] == before[t], t
    assert others == {a: (_arm_lots(ledger, a), _arm_decisions(ledger, a)) for a in others}
    assert not list((pathlib.Path(tmp_path) / "home").rglob("live_trades.db"))


def test_backfill_keeps_the_half_day_and_no_quote_refusals(config, ledger, cache, tmp_path):
    last = len(TICKS) - 1
    _session(cache, ledger, lambda i: _follow(config) if i == last else _plain(config), day=HALF)
    ledger.execute("UPDATE ladder_snapshots SET status = 'no_fresh_quote', bid = NULL, ask = NULL "
                   "WHERE symbol = 'SOXL' AND ts LIKE '%T10:00%'")  # fmt: skip
    ledger.commit()
    out = _replay(_follow(config), tmp_path, day=HALF, replace=True)
    assert out["ok"] is True, out
    assert _lots(ledger, ARM) == []
    reasons = {r[0] for r in ledger.execute("SELECT reason FROM ladder_decisions WHERE arm = ?", (ARM,))}
    assert {"half_day_no_entries", "no_fresh_quote"} <= reasons


REFUSALS = {
    "unknown_arm": lambda c, cfg, tp: _replay(cfg, tp, arm="nope"),
    "not_a_follower": lambda c, cfg, tp: _replay(cfg, tp, arm="session"),
    "unresolved_arm": lambda c, cfg, tp: _replay({**cfg, "live": {**cfg["live"], "symbols": ["XYZ"]}}, tp),
    "not_a_trading_day": lambda c, cfg, tp: _replay(cfg, tp, day="2026-11-14"),
    "no_recorded_ticks": lambda c, cfg, tp: _replay(cfg, tp, day="2026-11-12"),
    "has_rows": lambda c, cfg, tp: _replay(cfg, tp),
}


@pytest.mark.parametrize("reason", sorted(REFUSALS))
def test_backfill_refuses(reason, config, ledger, cache, tmp_path):
    _late_joiner(config, ledger, cache)
    before = _counts(ledger)
    out = REFUSALS[reason](ledger, _follow(config), tmp_path)
    assert (out["ok"], out["refused"]) == (False, reason), out
    assert out["why"]
    assert _counts(ledger) == before and _backups(tmp_path) == []


def test_backfill_refuses_a_session_before_the_latest(config, ledger, cache, tmp_path):
    _late_joiner(config, ledger, cache)
    _session(cache, ledger, lambda i: _follow(config), day=NEXT, ticks=TICKS[:1])
    out = _replay(_follow(config), tmp_path, replace=True)
    assert out["refused"] == "not_the_latest_session"


def test_backfill_refuses_an_arm_that_had_not_joined(config, ledger, cache, tmp_path):
    _session(cache, ledger, lambda i: _plain(config))
    out = _replay(_follow(config), tmp_path, replace=True)
    assert out["refused"] == "not_joined" and db.measurement_breaks(ledger) == []


def test_backfill_refuses_to_rewrite_the_sale_of_an_earlier_lot(config, ledger, cache, tmp_path):
    _session(cache, ledger, lambda i: _follow(config), ticks=TICKS[:2])  # a lot bought on DAY, held
    _session(cache, ledger, lambda i: _follow(config), day=NEXT, ticks=[("10:00", 19.40, 19.42)])
    assert db.positions(ledger, status="closed")[0]["sell_session"] == NEXT
    out = _replay(_follow(config), tmp_path, day=NEXT, replace=True)
    assert out["refused"] == "sold_from_an_earlier_session"


def test_backfill_refuses_while_the_loop_holds_its_lock(config, ledger, cache, tmp_path):
    _late_joiner(config, ledger, cache)
    lock = str(tmp_path / "paper_loop.lock")
    assert looplock.acquire(lock, 180, alive=lambda pid: True)
    try:
        out = _replay(_follow(config), tmp_path, replace=True)
    finally:
        looplock.release(lock)
    assert out["refused"] == "loop_running" and _backups(tmp_path) == []


def test_backfill_replace_backs_up_then_replaces_only_that_arms_session(config, ledger, cache, tmp_path):
    _late_joiner(config, ledger, cache)
    late = _arm_lots(ledger)
    out = _replay(_follow(config), tmp_path, replace=True)
    (backup,) = _backups(tmp_path)
    assert out["backup"] == str(backup)
    saved = db.connect_ro(str(backup))
    assert _arm_lots(saved) == late
    saved.close()
    assert out["deleted"] == {"lots": 1, "decisions": 1}
    again = _replay(_follow(config), tmp_path, replace=True)
    assert again["ok"] is True and _arm_lots(ledger) and again["lots"] == out["lots"]


def test_backfill_dry_run_writes_nothing(config, ledger, cache, tmp_path):
    _late_joiner(config, ledger, cache)
    before, lots = _counts(ledger), _arm_lots(ledger)
    out = _replay(_follow(config), tmp_path, replace=True, dry_run=True)
    assert out["ok"] is True and out["dry_run"] is True and out["backup"] is None
    assert len(out["lots"]) == 2 and out["sold"] == 1
    assert _counts(ledger) == before and _arm_lots(ledger) == lots and _backups(tmp_path) == []


def test_backfill_journals_one_backfill_decision(config, ledger, cache, tmp_path):
    _late_joiner(config, ledger, cache)
    _replay(_follow(config), tmp_path, replace=True)
    _replay(_follow(config), tmp_path, replace=True)
    (row,) = ledger.execute(
        "SELECT trade_date, symbol, reason, accepted, detail FROM ladder_decisions "
        "WHERE arm = ? AND mode = 'backfill'",
        (ARM,),
    ).fetchall()
    assert (row[0], row[1], row[2], row[3]) == (DAY, "-", "replayed", 1)
    assert {"backup", "ticks", "deleted", "bought", "sold"} <= set(json.loads(row[4]))


def test_the_cli_backfills_and_exits_1_on_a_refusal(config, ledger, cache, tmp_path, monkeypatch, capsys):
    _late_joiner(config, ledger, cache)
    monkeypatch.setattr(cli, "load_config", lambda path=None: _follow(config))
    base = ["--db", _path(tmp_path), "backfill", "--arm", ARM, "--date", DAY]
    assert cli.main(base) == 1
    assert json.loads(capsys.readouterr().out)["refused"] == "has_rows"
    assert cli.main([*base, "--replace"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
