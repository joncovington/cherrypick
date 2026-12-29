"""`run.py live-fill-alerts`: LIVE order notices -- placed, filled, ended unfilled -- from the
account's order events (2026-11-02; fills only, from per-module inboxes, from 2026-10-15)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from cherrypick.core.live import account_alerts as _account

from cherrypick.orchestrator import livefills

DAY = "2026-11-02"


class _Recorder:
    def __init__(self):
        self.sent = []

    def notify(self, level, key, title, message, embed=None):
        self.sent.append({"level": level, "key": key, "title": title, "message": message})


def _setup(tmp_path, monkeypatch, events):
    state = tmp_path / "state"
    (state / "live_known_orders").mkdir(parents=True)
    (state / "live_known_orders" / "meic.json").write_text(
        json.dumps({"order_ids": ["M1"]}), encoding="utf-8"
    )
    monkeypatch.setattr(livefills._home, "state_dir", lambda: state)
    inbox = str(tmp_path / "account_alerts.db")
    add(inbox, events)
    return inbox


def add(inbox, events):
    conn = _account.connect(inbox)
    for i, (oid, status, extra) in enumerate(events):
        event = {"order_id": oid, "status": status, "price": "-1.40", "underlying_symbol": "SPX", **extra}
        _account.record(conn, event, "stream", f"{DAY}T10:{i:02d}:00-05:00")
    conn.close()


def _run(inbox, rec, today=DAY):
    return livefills.run({}, notifier=rec, today=today, inbox=inbox)


def test_placed_filled_and_ended_each_notify_once(tmp_path, monkeypatch):
    """Shown to fail with fills alone: the placement and the removal were never announced."""
    inbox = _setup(
        tmp_path,
        monkeypatch,
        [("M1", "Received", {}), ("M1", "Live", {}), ("M2", "Live", {"external_identifier": "cp-1"})],
    )
    rec = _Recorder()
    out = _run(inbox, rec)
    assert [(s["order_id"], s["kind"], s["module"]) for s in out["sent"]] == [
        ("M1", "placed", "meic"),
        ("M2", "placed", "a live loop"),
    ]
    add(inbox, [("M1", "Filled", {}), ("M2", "Removed", {"external_identifier": "cp-1"})])
    out = _run(inbox, rec)
    assert [(s["order_id"], s["kind"]) for s in out["sent"]] == [("M1", "filled"), ("M2", "ended")]
    assert rec.sent[2]["level"] == "WARNING" and rec.sent[2]["title"] == "LIVE fill: meic"
    assert "on SPX FILLED at -1.40" in rec.sent[2]["message"]
    assert rec.sent[3]["title"] == "LIVE order removed: a live loop"
    assert _run(inbox, rec)["sent"] == []  # nothing new, nothing sent


def test_an_order_placed_and_filled_in_one_pass_is_announced_once(tmp_path, monkeypatch):
    inbox = _setup(tmp_path, monkeypatch, [("M1", "Received", {}), ("M1", "Filled", {})])
    rec = _Recorder()
    assert [s["kind"] for s in _run(inbox, rec)["sent"]] == ["filled"]


def test_an_order_with_no_ledger_and_no_suite_identifier_is_manual(tmp_path, monkeypatch):
    inbox = _setup(tmp_path, monkeypatch, [("X9", "Live", {"underlying_symbol": "AAPL"})])
    rec = _Recorder()
    _run(inbox, rec)
    assert rec.sent[0]["title"] == "LIVE order placed: manual"
    assert "a manual order" in rec.sent[0]["message"] and "on AAPL" in rec.sent[0]["message"]


def test_a_fill_or_a_death_asks_the_owning_loop_for_an_early_tick(tmp_path, monkeypatch):
    """Shown to fail without the request: the loop confirmed the fill up to a minute later."""
    asked = []
    monkeypatch.setattr(livefills._supervisor, "request_run", lambda job, by: asked.append((job, by)))
    cfg = {"modules": {"meic": {"enabled": True, "live": {"task_name": "cherrypick-meic-live-loop"}}}}
    inbox = _setup(tmp_path, monkeypatch, [("M1", "Live", {}), ("X9", "Filled", {})])  # X9: manual
    out = livefills.run(cfg, notifier=_Recorder(), today=DAY, inbox=inbox)
    assert asked == [] and out["woken"] == []  # a placement, and a manual fill, wake nothing
    add(inbox, [("M1", "Filled", {})])
    out = livefills.run(cfg, notifier=_Recorder(), today=DAY, inbox=inbox)
    assert asked == [("meic-live", "live-fill-alerts")] and out["woken"] == ["meic"]


def test_a_status_worth_no_notice_sends_nothing(tmp_path, monkeypatch):
    inbox = _setup(tmp_path, monkeypatch, [("M1", "Cancel Requested", {})])
    assert _run(inbox, _Recorder())["sent"] == []


def test_a_new_day_starts_clean(tmp_path, monkeypatch):
    inbox = _setup(tmp_path, monkeypatch, [("M1", "Filled", {})])
    rec = _Recorder()
    _run(inbox, rec)
    # yesterday's events are not re-announced on a new day, and the state resets
    assert _run(inbox, rec, today="2026-11-03")["sent"] == []
    assert json.loads(livefills.state_path().read_text(encoding="utf-8"))["day"] == "2026-11-03"


def test_the_old_state_shape_is_dropped_not_misread(tmp_path, monkeypatch):
    inbox = _setup(tmp_path, monkeypatch, [("M1", "Filled", {})])
    livefills.state_path().write_text(
        json.dumps({"day": DAY, "after": {"meic": "2026-11-02T10:00:00"}, "notified": ["M1"]}),
        encoding="utf-8",
    )
    assert [s["kind"] for s in _run(inbox, _Recorder())["sent"]] == ["filled"]


def test_a_ladder_order_is_named_ladder_whether_or_not_its_ledger_has_published_it(tmp_path, monkeypatch):
    """The ladder publishes its ledger's order ids at the top of each tick (`publish_known_orders`), so an
    order it placed later in that tick is not yet in `live_known_orders/ladder.json`: its `ldr.` client id
    names it meanwhile. Shown to fail without the prefix: it read 'a live loop'. A fill of one the ledger
    knows is named by the ledger. A ladder order wakes no loop (the ladder has no live task)."""
    from cherrypick.core import execution as _execution

    inbox = _setup(
        tmp_path,
        monkeypatch,
        [
            ("L1", "Live", {"external_identifier": "ldr.b.TQQQ.20261123.1.10x9300"}),
            ("L2", "Live", {"external_identifier": "ldr.s.session-TQQQ-20261123-1.10x9672"}),
        ],
    )  # fmt: skip
    monkeypatch.setattr(
        _execution, "_known_orders_dir", lambda: livefills._home.state_dir() / "live_known_orders"
    )
    _execution.publish_known_orders("ladder", ["L2"], now_iso="2026-11-02T10:00:00-05:00")
    rec = _Recorder()
    out = livefills.run({}, notifier=rec, today=DAY, inbox=inbox)
    assert [(s["order_id"], s["module"]) for s in out["sent"]] == [("L1", "ladder"), ("L2", "ladder")]
    assert [m["title"] for m in rec.sent] == ["LIVE order placed: ladder"] * 2
    assert out["woken"] == []
    add(inbox, [("L1", "Filled", {"external_identifier": "ldr.b.TQQQ.20261123.1.10x9300"})])
    rec2 = _Recorder()
    livefills.run({}, notifier=rec2, today=DAY, inbox=inbox)
    assert rec2.sent[0]["title"] == "LIVE fill: ladder"


def test_an_earnings_order_is_named_earnings_and_its_fill_wakes_its_loop(tmp_path, monkeypatch):
    """Named by the `ern.` client id until its ledger publishes it, then by the ledger. Shown to fail
    without the prefix: the first notice read 'a live loop' and woke nothing."""
    from cherrypick.core import execution as _execution

    ern = {"external_identifier": "ern.e.AAA.20270114.0"}
    inbox = _setup(tmp_path, monkeypatch, [("E1", "Filled", ern), ("E2", "Live", {})])
    monkeypatch.setattr(
        _execution, "_known_orders_dir", lambda: livefills._home.state_dir() / "live_known_orders"
    )
    _execution.publish_known_orders("earnings", ["E2"], now_iso="2026-11-02T10:00:00-05:00")
    cfg = {
        "capabilities": {"dolt": True},
        "modules": {"earnings": {"enabled": True, "live": {"task_name": "x"}}},
    }
    out = livefills.run(cfg, notifier=_Recorder(), today=DAY, inbox=inbox)
    assert [(s["order_id"], s["module"]) for s in out["sent"]] == [("E1", "earnings"), ("E2", "earnings")]
    assert out["woken"] == ["earnings"]


# --------------------------------------------------------------------------- one pass, cut short
class _Cut(_Recorder):
    """A push that dies on its `at`-th notice, as a process stopped part way does."""

    def __init__(self, at):
        super().__init__()
        self.at = at

    def notify(self, *a, **k):
        if len(self.sent) + 1 == self.at:
            raise RuntimeError("stopped here")
        super().notify(*a, **k)


def test_a_pass_cut_short_repeats_none_it_sent_and_skips_none(tmp_path, monkeypatch):
    """Shown to fail with the state saved only at the end: the first notice went out twice."""
    inbox = _setup(tmp_path, monkeypatch, [("A", "Live", {}), ("B", "Live", {}), ("C", "Live", {})])
    cut = _Cut(at=2)
    with pytest.raises(RuntimeError):
        _run(inbox, cut)
    after = _Recorder()
    _run(inbox, after)
    assert [m["key"] for m in cut.sent + after.sent] == [f"live.order.{o}.placed" for o in "ABC"]


def test_a_failed_push_does_not_lose_the_early_tick(tmp_path, monkeypatch):
    """The owning loop is asked before the push, so a push that dies cannot cost the ledger its tick."""
    asked = []
    monkeypatch.setattr(livefills._supervisor, "request_run", lambda job, by: asked.append(job))
    cfg = {"modules": {"meic": {"enabled": True, "live": {"task_name": "cherrypick-meic-live-loop"}}}}
    inbox = _setup(tmp_path, monkeypatch, [("M1", "Filled", {})])
    with pytest.raises(RuntimeError):
        livefills.run(cfg, notifier=_Cut(at=1), today=DAY, inbox=inbox)
    assert asked == ["meic-live"]


def test_a_pass_with_nothing_new_writes_nothing(tmp_path, monkeypatch):
    inbox = _setup(tmp_path, monkeypatch, [("M1", "Live", {})])
    _run(inbox, _Recorder())
    monkeypatch.setattr(livefills, "_save_state", lambda state: pytest.fail("wrote an unchanged state"))
    _run(inbox, _Recorder())


def test_each_push_shows_the_loop_is_alive(tmp_path, monkeypatch):
    """Pushes can take seconds each: a burst of them must not read as silence."""
    inbox = _setup(tmp_path, monkeypatch, [("A", "Live", {}), ("B", "Live", {})])
    beats = []
    livefills.run({}, notifier=_Recorder(), today=DAY, inbox=inbox, alive=lambda: beats.append(1))
    assert len(beats) == 2


def test_the_command_is_one_pass_unless_told_to_loop(monkeypatch):
    from cherrypick import cli

    ran = []
    monkeypatch.setattr(livefills, "run", lambda cfg: ran.append("pass") or {})
    monkeypatch.setattr(livefills, "keep_reading", lambda: ran.append("loop") or {})
    cli.cmd_live_fill_alerts({}, loop=False)
    cli.cmd_live_fill_alerts({}, loop=True)
    assert ran == ["pass", "loop"]


# --------------------------------------------------------------------------- the resident loop
class _Loop:
    """`keep_reading` on a hand-driven clock, Monday 2026-11-02 from `start` ET."""

    def __init__(self, monkeypatch, start="10:00", passes=None, **block):
        self.t, self.start, self.block = 0.0, start, block
        self.beats, self.slept, self.asked, self.calls = [], [], [], 0
        self.outcome = passes or (lambda n: None)
        self.changed = lambda: False
        self.day = "2026-11-02"
        self.cfg = lambda: {
            "modules": {
                "meic": {"enabled": True, "keyring_service": "x", "live": {"task_name": "cherrypick-meic"}}
            },
            "live_fill_alerts": self.block,
        }
        monkeypatch.setattr(livefills._home, "beat", lambda name: self.beats.append((name, self.t)))
        monkeypatch.setattr(
            livefills._supervisor, "request_restart", lambda job, by: self.asked.append((job, self.t))
        )

    def now(self):
        return datetime.fromisoformat(f"{self.day}T{self.start}:00") + timedelta(seconds=self.t)

    def one_pass(self, cfg, alive):
        self.calls += 1
        self.outcome(self.calls)

    def sleep(self, seconds):
        self.slept.append(seconds)
        assert len(self.slept) < 500, "the loop never stopped"
        self.t += seconds

    def go(self):
        return livefills.keep_reading(
            lambda: self.cfg(),
            one_pass=self.one_pass,
            now=self.now,
            clock=lambda: self.t,
            sleep=self.sleep,
            code_changed=lambda: self.changed(),
        )


def test_the_loop_reads_until_its_window_closes_and_beats_all_the_way(monkeypatch):
    loop = _Loop(monkeypatch, start="17:58")
    assert "window" in loop.go()["stopped"]
    assert set(loop.slept) == {15.0} and loop.calls == len(loop.slept)
    assert (
        loop.now().strftime("%H:%M") == "18:01"
    )  # the end minute counts as inside, as the supervisor has it
    assert {b[0] for b in loop.beats} == {"live-fill-alerts"} and len(loop.beats) == loop.calls + 1


def test_the_loop_does_nothing_on_a_day_with_no_session(monkeypatch):
    loop = _Loop(monkeypatch)
    loop.day = "2026-11-01"  # a Sunday
    assert loop.go()["ok"] and loop.calls == 0


def test_switching_it_off_stops_the_loop_and_a_new_interval_takes_effect(monkeypatch):
    edits = {2: {"interval_seconds": 3}, 4: {"enabled": False}}
    loop = _Loop(monkeypatch, passes=lambda n: loop.block.update(edits.get(n, {})))
    assert loop.go()["stopped"].startswith("disabled in config (live_fill_alerts.enabled)")
    assert loop.slept == [15.0, 15.0, 3.0, 3.0] and loop.calls == 4


def test_a_failed_pass_is_tried_again_and_only_a_run_of_them_ends_the_loop(monkeypatch, capsys):
    """A clean return inside the window would keep the supervisor from starting it again that day."""

    def passes(n):
        if n in (1, 2, 3, 4) or n >= 6:
            raise RuntimeError(f"pass {n}")

    loop = _Loop(monkeypatch, passes=passes)
    with pytest.raises(RuntimeError, match="pass 10"):  # 5 worked, so the count began again at 6
        loop.go()
    assert "pass 1" in capsys.readouterr().err


def test_a_config_that_cannot_be_read_keeps_the_last_good_one(monkeypatch):
    loop = _Loop(monkeypatch, start="17:59")
    good = loop.cfg()
    reads = iter([good, ValueError("half saved"), good])

    def cfg():
        got = next(reads, good)
        if isinstance(got, Exception):
            raise got
        return got

    loop.cfg = cfg
    assert loop.go()["ok"] and loop.calls >= 3


def test_new_code_on_disk_asks_for_a_restart_and_the_loop_carries_on(monkeypatch):
    """Asked, never exited: an exit would count as a failure, or as done for the day."""
    loop = _Loop(monkeypatch, start="17:57", interval_seconds=2)
    loop.changed = lambda: True
    loop.go()
    assert loop.asked[0] == ("live-fill-alerts", 30.0) and loop.slept[15] == 5.0
    assert loop.calls > 20
