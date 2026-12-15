"""Item 90's script (signal_entries_item90.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import random
from pathlib import Path

import item90_store
import pytest
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "signal_entries_item90", Path(__file__).resolve().parents[1] / "scripts" / "signal_entries_item90.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)
    assert m.RULE["splits"] == [m.CONTROL_RULE["split"]]


def test_the_chain_smokes_then_studies():
    assert [s["step"] for s in m.CHAIN] == ["smoke", "study"]


def test_both_arms_are_valid_automations():
    from cherrypick.automations import arms

    for a in m.ARMS.values():
        assert arms.validate(a) == []


def test_a_placebo_keeps_the_structure_and_replaces_only_the_entry():
    arm = m.ARMS["adx-condor"]
    p = m.placebo_arm(arm, 3, 754)
    assert p["name"] == "adx-condor~p03" and m.base_arm(p["name"]) == "adx-condor"
    assert p["entry"] == {"kind": "time", "at": "12:34", "window": 1}
    for k in ("legs", "gates", "size", "limits", "exit", "expiry", "weekdays"):
        assert p[k] == arm[k]
    assert arm["entry"]["kind"] == "trigger"  # the arm itself is untouched


def test_placebo_minutes_come_from_the_sessions_own_part():
    sessions = ["2025-06-27", "2025-06-30", "2025-07-01", "2025-07-02"]
    got = m.draw_minutes(
        sessions, {"design": [600, 610], "holdout": [700]}, "2025-07-01", 4, random.Random(1)
    )
    assert all(x in (600, 610) for s in sessions[:2] for x in got[s])
    assert all(x == 700 for s in sessions[2:] for x in got[s])
    assert all(len(v) == 4 for v in got.values())
    # A part where the arm never entered draws nothing, never another part's minutes.
    assert m.draw_minutes(sessions, {"design": [600]}, "2025-07-01", 2, random.Random(1))["2025-07-02"] == []


def _trade(legs, credit, qty=1):
    return {"legs": legs, "entry_mid": credit, "quantity": qty}


def test_max_loss_is_the_widest_wing_less_the_credit():
    spread = [
        {"right": "P", "side": -1, "strike": 5000.0},
        {"right": "P", "side": 1, "strike": 4990.0},
    ]
    assert m.max_loss_dollars(_trade(spread, 3.2)) == 680.0
    condor = spread[:1] + [
        {"right": "P", "side": 1, "strike": 4995.0},
        {"right": "C", "side": -1, "strike": 5010.0},
        {"right": "C", "side": 1, "strike": 5015.0},
    ]
    assert m.max_loss_dollars(_trade(condor, 2.5, qty=2)) == 500.0


def test_position_delta_signs_each_leg_and_refuses_a_missing_one():
    legs = [{"right": "P", "side": -1, "strike": 5000.0}, {"right": "P", "side": 1, "strike": 4990.0}]
    deltas = {(5000.0, "P"): -0.35, (4990.0, "P"): -0.2}
    assert m.position_delta(_trade(legs, 3.0), deltas) == pytest.approx(15.0)
    assert m.position_delta(_trade(legs, 3.0), {(5000.0, "P"): -0.35}) is None


def _rows(dates, net):
    return [{"date": d, "net": net(i)} for i, d in enumerate(dates)]


def _days(start, n):
    from datetime import date, timedelta

    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def test_the_control_passes_an_arm_clearly_above_its_placebo_in_every_part():
    design = _days("2023-01-01", 200) + _days("2024-02-01", 200)
    holdout = _days("2025-08-01", 100)
    arm = _rows(design + holdout, lambda i: 50.0 + (i % 7))
    placebo = _rows(design + holdout, lambda i: -5.0 + (i % 5))
    got = m.judge_control(arm, placebo, m.CONTROL_RULE)
    assert got["verdict"] == m.PASS and got["holdout"]["verdict"] == m.PASS


def test_the_control_fails_an_arm_that_only_beats_its_placebo_in_one_half():
    first = _days("2023-01-01", 200)
    second = _days("2024-02-01", 200)
    arm = _rows(first, lambda i: 80.0 + (i % 3)) + _rows(second, lambda i: -10.0 + (i % 3))
    placebo = _rows(first + second, lambda i: 0.0 + (i % 3))
    got = m.judge_control(arm, placebo, m.CONTROL_RULE)
    assert got["verdict"] == m.FAIL and got["holdout"] == {"verdict": m.NOT_READ}


def test_the_control_gives_no_verdict_under_its_design_floor():
    arm = _rows(_days("2023-01-01", 40), lambda i: 50.0 + i % 3)
    placebo = _rows(_days("2023-01-01", 400), lambda i: i % 3)
    assert m.judge_control(arm, placebo, m.CONTROL_RULE)["verdict"] == m.NO_VERDICT


def test_placebo_rows_count_once_a_session():
    rows = [
        {"date": "2024-01-02", "net": 10.0},
        {"date": "2024-01-02", "net": 30.0},
        {"date": "2024-01-03", "net": -4.0},
    ]
    assert m.per_session_means(rows) == [
        {"date": "2024-01-02", "net": 20.0},
        {"date": "2024-01-03", "net": -4.0},
    ]


def test_holm_steps_down_over_the_two_arms():
    assert m.holm({"a": 0.01, "b": 0.04}, 0.05) == {"a": True, "b": True}
    assert m.holm({"a": 0.03, "b": 0.04}, 0.05) == {"a": False, "b": False}
    assert m.holm({"a": 0.01, "b": 0.2}, 0.05) == {"a": True, "b": False}


def test_an_arm_passes_only_on_both_literals_and_holm():
    assert m.combine(m.PASS, m.PASS, True) == m.PASS
    assert m.combine(m.PASS, m.PASS, False) == m.FAIL
    assert m.combine(m.PASS, m.FAIL, True) == m.FAIL
    assert m.combine(m.NO_VERDICT, m.PASS, True) == m.NO_VERDICT
    assert m.combine(m.NO_VERDICT, m.FAIL, True) == m.FAIL


# --------------------------------------------------------------------------- the run, on an invented store

COSTS = json.loads(
    (Path(__file__).resolve().parents[2] / "automations" / "config.example.json").read_text(encoding="utf-8")
)
RATE = 0.05


def _rate(_session):
    return RATE


class Calls:
    """A Reporter that records what it is told, and can stop the run at the `stop_at`th count of a phase."""

    def __init__(self, stop_at: tuple[str, int] | None = None):
        self.calls: list[tuple] = []
        self.stop_at = stop_at
        self._counts: dict[str, int] = {}

    def split(self, name, keys, *, unit="", done=()):
        self.calls.append(("split", name, list(keys), list(done)))

    def advance(self, name, n=1, *, current=None, skipped=False, key=None):
        self.calls.append(("advance", name, key))
        self._counts[name] = self._counts.get(name, 0) + n
        if self.stop_at == (name, self._counts[name]):
            raise KeyboardInterrupt  # the power goes

    def at(self, name, current):
        self.calls.append(("at", name, str(current)))

    def __getattr__(self, name):  # phase, close_phase, flush, note, finish
        return lambda *a, **kw: self.calls.append((name, *a))

    def opened(self) -> list[str]:
        return [c[1] for c in self.calls if c[0] == "split"]


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return item90_store.build(tmp_path_factory.mktemp("item90") / "SPX-60s.db")


def _history(store):
    from cherrypick.automations import history

    return history.StoreHistory(store, "SPX")


def _study(store, rep=None, draws=2, code="pin"):
    doc, resumes, _rows = m.study(
        _history(store), item90_store.DAYS, draws, cfg=COSTS, vix=item90_store.VIX, rate=_rate,
        rep=rep or Calls(), store=store, code=code, market=MARKET,
    )  # fmt: skip
    return doc, resumes


def _as_it_was(h, sessions, draws, cfg, vix, rate):
    """`cmd_study`'s body before it reported each stretch and resumed, verbatim but for its progress loop:
    the document as the recorded run wrote it."""
    from cherrypick.automations import driver

    ARMS, CONTROL_RULE, RULE, WINDOW = m.ARMS, m.CONTROL_RULE, m.RULE, m.WINDOW
    book = driver.run(ARMS, h, sessions, costs=cfg, vix_daily=vix)
    trades = {n: [t for t in book.trades if t["arm"] == n] for n in ARMS}
    rng = random.Random(CONTROL_RULE["seed"])
    split = CONTROL_RULE["split"]
    plan = {}
    for n in ARMS:
        pool = {}
        for t in trades[n]:
            pool.setdefault(m.part_of(t["session"], split), []).append(t["entry_minute"])
        plan[n] = m.draw_minutes(sessions, {k: sorted(v) for k, v in pool.items()}, split, draws, rng)
    pbook = driver.Book()
    for session in sessions:
        todays = {}
        for n, arm in ARMS.items():
            for i, minute in enumerate(plan[n][session]):
                p = m.placebo_arm(arm, i + 1, minute)
                todays[p["name"]] = p
        if todays:
            driver.run(todays, h, [session], costs=cfg, vix_daily=vix, book=pbook)
    rows, missing_delta = {}, {}
    for n in ARMS:
        rows[n], missing_delta[n] = [], 0
        for t in trades[n]:
            r = m.kit_row(t, h, rate, with_delta=True)
            if r is None:
                missing_delta[n] += 1
            else:
                rows[n].append(r)
    placebo = {n: [] for n in ARMS}
    for t in pbook.trades:
        placebo[m.base_arm(t["arm"])].append(m.kit_row(t, h, rate, with_delta=False))
    bars = kit_rule.evaluate(RULE, rows)
    control = {n: m.judge_control(rows[n], m.per_session_means(placebo[n]), CONTROL_RULE) for n in ARMS}
    survives = m.holm({n: control[n]["design"]["p"] for n in ARMS}, CONTROL_RULE["holm_alpha"])
    verdict = {n: m.combine(bars["verdict"][n], control[n]["verdict"], survives[n]) for n in ARMS}
    return {
        "licence": "derived from licensed vendor data: never commit or publish",
        "item": 90,
        "rule": RULE,
        "control_rule": CONTROL_RULE,
        "arms_spec": ARMS,
        "window": {
            **WINDOW,
            "sessions": [sessions[0], sessions[-1]] if sessions else None,
            "splits": RULE["splits"],
        },
        "arms": bars["arms"],
        "bars": bars,
        "control": control,
        "holm": survives,
        "verdict": verdict,
        "reported": {
            n: {
                **m.reported(rows[n]),
                "placebo": m.describe(placebo[n]),
                "missing_delta": missing_delta[n],
                "reasons": dict(book.why.get(n, {})),
                "entry_minutes": {
                    "design": m.describe([{"net": r["minute"]} for r in rows[n] if r["date"] < split]),
                    "holdout": m.describe([{"net": r["minute"]} for r in rows[n] if r["date"] >= split]),
                },
            }
            for n in ARMS
        },
        "inputs": _fingerprint_as_it_was(h, sessions),
    }


def _fingerprint_as_it_was(h, sessions):
    import hashlib

    digest = hashlib.sha256()
    for s in sessions:
        digest.update(f"{s}:{len(h.minutes(s))};".encode())
    return {"store": m.WINDOW["store"], "sessions": len(sessions), "minutes_sha256": digest.hexdigest()}


def _text(doc) -> str:
    return json.dumps(doc, indent=1, default=str)


def test_the_document_is_what_it_was(store):
    was = _as_it_was(_history(store), item90_store.DAYS, 2, COSTS, item90_store.VIX, _rate)
    # The store exercises every branch the document has: both arms trade, a trade's delta is missing,
    # and both arms' placebo draws trade.
    assert all(was["reported"][n]["reasons"].get("entered") for n in m.ARMS)
    assert sum(was["reported"][n]["missing_delta"] for n in m.ARMS) >= 1
    assert all(was["reported"][n]["placebo"]["n"] for n in m.ARMS)
    doc, resumes = _study(store)
    for rs in resumes:
        rs.finish()
    # The store's sessions are all design, so every part the old document showed was read: the new
    # shape keeps every key and value, and adds only each arm's `why` and the `long_run` block.
    assert all(doc["arms"][n].pop("why") for n in m.ARMS)
    assert doc.pop("long_run")["arms"].keys() == set(m.ARMS)
    assert _text(doc) == _text(was), "every key the document had is what it was, byte for byte"


def test_every_stretch_reports_by_symbol_or_by_arm(store):
    rep = Calls()
    _, resumes = _study(store, rep)
    for rs in resumes:
        rs.finish()
    assert rep.opened() == ["arms", "placebo", "rows", "placebo-rows"]
    split = {c[1]: c[2] for c in rep.calls if c[0] == "split"}
    days = len(item90_store.DAYS)
    for phase in ("arms", "placebo", "rows"):
        assert split[phase] == ["SPX"] * days, f"{phase} counts each session under its symbol"
        assert [c for c in rep.calls if c[:2] == ("advance", phase)] == [("advance", phase, "SPX")] * days
    assert set(split["placebo-rows"]) == set(m.ARMS), "the placebo's rows count under their arm"
    stages = [c[2] for c in rep.calls if c[:2] == ("at", "steps")]
    judging = [f"the judging: {step}" for step in ("the bars", "the control and Holm", "what is reported")]
    assert stages == ["the arms", *judging]
    assert ("phase", "steps") in [c[:2] for c in rep.calls], "one outer phase counts the stages"
    assert [c for c in rep.calls if c[:2] == ("advance", "steps")] == [("advance", "steps", None)] * len(
        m.STAGES
    )
    assert not any(c[0] == "finish" for c in rep.calls), "the file ends with the write, in cmd_study"


def _cmd_world(store, tmp_path, monkeypatch):
    """`cmd_study`'s reads, pointed at the invented store and invented inputs."""
    from cherrypick.automations import config as ens_config
    from cherrypick.core import volindex

    from cherrypick.backtest import licensing, paths, settings
    from cherrypick.backtest.study import longrun

    monkeypatch.setattr(settings, "load", lambda _p: {})
    monkeypatch.setattr(licensing, "status", lambda _s: {"active": True})
    monkeypatch.setattr(paths, "vendor_dir", lambda _s: store.parent)
    monkeypatch.setattr(ens_config, "load_config", lambda: COSTS)
    monkeypatch.setattr(volindex, "closes", lambda _name: item90_store.VIX)
    monkeypatch.setattr(longrun, "market_closes", lambda *a: {})
    monkeypatch.setattr(m, "_rate_reader", lambda: _rate)


def test_the_progress_file_ends_only_after_the_result_is_written(store, tmp_path, monkeypatch):
    from cherrypick.core import progress

    from cherrypick.backtest.study import run as study_run

    _cmd_world(store, tmp_path, monkeypatch)
    reporters = []

    def reporter(item, smoke):
        reporters.append(progress.Reporter(f"item{item}-test", path=tmp_path / "progress.json"))
        return reporters[-1]

    monkeypatch.setattr(study_run, "reporter", reporter)
    states = []
    real_write = m.write_text_atomic
    monkeypatch.setattr(
        m,
        "write_text_atomic",
        lambda p, text: states.append(reporters[0].doc["state"]) or real_write(p, text),
    )
    out = tmp_path / "smoke.json"
    assert m.main(["study", "--smoke", "--out", str(out)]) == 0
    assert states == ["running"], "still running while the result is written"
    assert (
        reporters[0].doc["state"] == "done" and json.loads(out.read_text(encoding="utf-8"))["smoke"] is True
    )


def test_the_study_does_not_go_quiet(tmp_path):
    from cherrypick.core import progress

    # A short day of few strikes, and far more rows of another symbol. One session's replay costs the
    # same whatever the decoys, and a little over two sessions' reads; a scan of the store costs many
    # sessions' worth. The limit sits just over one session's replay: a loop over the sessions, or a
    # scan, with no report between fails.
    db = item90_store.build(tmp_path / "SPX-60s.db", minutes=range(570, 700), width=15.0, decoys=20000)
    with StallGuard(limit=200 * STEP) as guard:
        with progress.Reporter("item90-stall", path=tmp_path / "progress.json") as rep:
            _, resumes = _study(db, rep)
    for rs in resumes:
        rs.finish()
    guard.assert_quiet()


def _pending(monkeypatch):
    from cherrypick.backtest import replayresume

    monkeypatch.setattr(
        replayresume, "EVERY_S", 0.0
    )  # every session saved: the cut is exactly where it stops
    return replayresume.pending_dir()


def _replayed(monkeypatch) -> list[str]:
    from cherrypick.automations import driver

    seen, real = [], driver.run

    def counted(arms, h, sessions, **kw):
        seen.extend(sessions)
        return real(arms, h, sessions, **kw)

    monkeypatch.setattr(driver, "run", counted)
    return seen


@pytest.mark.parametrize("stop_at", [("arms", 2), ("placebo", 3), ("rows", 2)])
def test_a_run_stopped_anywhere_carries_on_to_the_same_document(store, monkeypatch, stop_at):
    pending = _pending(monkeypatch)
    whole, resumes = _study(store)
    for rs in resumes:
        rs.finish()
    with pytest.raises(KeyboardInterrupt):
        _study(store, Calls(stop_at=stop_at))
    assert list(pending.iterdir()), "the stopped run left its state"
    replayed = _replayed(monkeypatch)
    rep = Calls()
    doc, resumes = _study(store, rep)
    held = {c[1]: c[3] for c in rep.calls if c[0] == "split"}
    if stop_at[0] == "arms":
        assert held["arms"] == ["SPX"] * stop_at[1], "the sessions it held count as skipped"
        assert held["placebo"] == []
    else:
        assert held["arms"] == ["SPX"] * len(item90_store.DAYS)
    if stop_at[0] == "rows":
        assert replayed == [], "both passes were done: nothing is replayed again"
    assert _text(doc) == _text(whole)
    for rs in resumes:
        rs.finish()
    assert list(pending.iterdir()) == [], "nothing is left once the result is written"


def test_the_placebo_carries_on_only_with_the_same_draws(store, monkeypatch):
    pending = _pending(monkeypatch)
    with pytest.raises(KeyboardInterrupt):
        _study(store, Calls(stop_at=("placebo", 3)))
    rep = Calls()
    _, resumes = _study(store, rep, draws=3)
    held = {c[1]: c[3] for c in rep.calls if c[0] == "split"}
    assert held["arms"] == ["SPX"] * len(item90_store.DAYS), "the arms' pass is the same and carries on"
    assert held["placebo"] == [], "other draws are another placebo: it starts afresh"
    for rs in resumes:
        rs.finish()
    for p in pending.iterdir():  # the first run's placebo state, never carried on
        p.unlink()


def test_uncommitted_code_runs_whole_and_saves_nothing(store, monkeypatch):
    pending = _pending(monkeypatch)
    with pytest.raises(KeyboardInterrupt):
        _study(store, Calls(stop_at=("placebo", 3)), code="tree+dirty")
    assert not pending.exists() or list(pending.iterdir()) == []


# --------------------------------------------------------------------------- the result's shape

MARKET = ({}, {})  # no SPY or VIX closes: the long run's market words stay empty, nothing local is read


def _kit_rows(dates, net):
    return [
        {
            "date": d, "net": net(i), "net_mid": net(i) + 1.0, "bp": 500.0, "days": 1, "rate": RATE,
            "minute": 600 + i % 30, "exit": "settlement", "fees": 2.0, "slippage": 1.0, "financed": 0.0,
        }
        for i, d in enumerate(dates)
    ]  # fmt: skip


DESIGN = _days("2023-01-02", 220)
HOLDOUT = _days("2025-07-07", 90)


def _doc(rows, placebo=None):
    placebo = placebo or {n: [] for n in m.ARMS}
    sessions = sorted({r["date"] for rs in rows.values() for r in rs})
    return m.document(
        rows=rows, placebo=placebo, missing_delta={n: 0 for n in m.ARMS}, reasons={n: {} for n in m.ARMS},
        sessions=sessions, minutes={s: 390 for s in sessions}, market=MARKET,
    )  # fmt: skip


def _failing_design():
    """Both arms lose in design, so the bars leave the holdout unread; the holdout rows win."""
    lose = _kit_rows(DESIGN, lambda i: -40.0 + i % 7) + _kit_rows(HOLDOUT, lambda i: 90.0 + i % 5)
    return {n: list(lose) for n in m.ARMS}


def _passing_design():
    win = _kit_rows(DESIGN + HOLDOUT, lambda i: 60.0 + (i % 9) - 4)
    return {n: list(win) for n in m.ARMS}


def test_each_arm_says_why_it_got_its_combined_word():
    kit = "the design part failed on t"
    assert m.explain(kit, m.FAIL, {"verdict": m.PASS}, True) == kit, "the bars decided: the kit's line"
    said = m.explain("passed", m.PASS, {"verdict": m.FAIL, "design": {"diff": -3.0}}, True)
    assert "placebo" in said and said != "passed", "the control decided"
    said = m.explain("passed", m.PASS, {"verdict": m.PASS}, False)
    assert "Holm" in said, "both passed and Holm failed it"
    said = m.explain("passed", m.PASS, {"verdict": m.NO_VERDICT, "why": "40 design trades, under 150"}, True)
    assert "40 design trades" in said
    assert "Holm" in m.explain("passed", m.PASS, {"verdict": m.PASS}, True)


def test_every_arm_in_the_document_carries_its_why():
    doc = _doc(_failing_design())
    for n in m.ARMS:
        assert doc["arms"][n]["why"], "a one-line why beside the bars' word"
        assert doc["arms"][n]["verdict"] == doc["bars"]["arms"][n]["verdict"], (
            "the bars' word stays the bars'"
        )


def test_nothing_reported_shows_a_holdout_the_verdict_did_not_read():
    rows = _failing_design()
    placebo = {n: _kit_rows(DESIGN + HOLDOUT, lambda i: 0.0) for n in m.ARMS}
    doc = _doc(rows, placebo)
    for n in m.ARMS:
        rep = doc["reported"][n]
        assert set(rep["years"]) == {d[:4] for d in DESIGN}, "no holdout year"
        assert rep["entry_minutes"]["holdout"] == {"n": 0}
        assert rep["placebo"]["n"] == len(DESIGN), "the placebo is cut the same way"
        whole = len(DESIGN)
        assert sum(y["n"] for y in rep["years"].values()) == whole
        assert doc["long_run"]["arms"][n]["left_out"], "the long run names the part it left out"


def test_a_holdout_the_verdict_read_is_reported_with_the_rest():
    doc = _doc(_passing_design())
    for n in m.ARMS:
        assert [p["verdict"] for p in doc["bars"]["arms"][n]["parts"]][0] == m.PASS
        assert "2025" in doc["reported"][n]["years"]
        assert doc["reported"][n]["entry_minutes"]["holdout"]["n"] == len(HOLDOUT)
        assert doc["long_run"]["arms"][n]["left_out"] == []


def test_the_rows_file_holds_the_judged_rows_only_and_no_placebo():
    doc = _doc(_failing_design())
    lines = m.trade_lines(doc, _failing_design())
    head, rest = lines[0], lines[1:]
    assert head["inputs"] == doc["inputs"] and head["verdict_fill"] == "verdict"
    assert [w["judged"] for w in head["windows"]] == [True, True], "no reported-only window"
    assert rest and all(r["date"] < m.CONTROL_RULE["split"] for r in rest), "no unread holdout row"
    assert {r["arm"] for r in rest} == set(m.ARMS), "the arms only, never a placebo draw"


def test_a_smoke_writes_no_rows_file_and_a_study_does(store, tmp_path, monkeypatch):
    _cmd_world(store, tmp_path, monkeypatch)
    out = tmp_path / "smoke" / "smoke.json"
    assert m.main(["study", "--smoke", "--out", str(out)]) == 0
    assert not (out.parent / "trades.jsonl").exists()
    out = tmp_path / "study" / "results.json"
    assert m.main(["study", "--out", str(out)]) == 0
    lines = (out.parent / "trades.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["inputs"] == json.loads(out.read_text(encoding="utf-8"))["inputs"]


def test_the_correction_log_names_the_new_shape():
    (entry,) = m.REPLAY_CORRECTIONS
    assert entry["before_read"] is False
    for word in ("why", "long_run", "trades.jsonl", "holdout"):
        assert word in entry["what"]


def test_the_studies_board_reads_the_correction_log():
    studyversion = pytest.importorskip("cherrypick.orchestrator.studyversion")  # not in backtest's own CI
    assert studyversion.corrections(Path(m.__file__)) == list(m.REPLAY_CORRECTIONS)
