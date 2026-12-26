"""The library screen of one scout batch (#1729): one allow-listed `script` row per candidate, running the
backtest's `library_screen.py screen`; a candidate the queue refuses (one already live) is skipped."""

from __future__ import annotations

import ast
import copy
import json
import threading
import time
from pathlib import Path

import pytest
from cherrypick.core import advisorfiles

from cherrypick.orchestrator import libraryqueue as lq
from cherrypick.orchestrator import researchqueue

STAMP = "2612041800"
ADVISOR_SCOUT = (
    Path(__file__).resolve().parents[2] / "advisor" / "src" / "cherrypick" / "advisor" / "scout.py"
)


def _batch(*names, kind=lq.KIND_BATCH):
    path = advisorfiles.scout_path(STAMP, "batch")
    path.parent.mkdir(parents=True, exist_ok=True)
    cands = [{"id": f"c{i + 1}", "name": n, "automation": {}} for i, n in enumerate(names)]
    path.write_text(json.dumps({"kind": kind, "candidates": cands, "sha256": "x"}), encoding="utf-8")
    return path


class _Queue:
    def __init__(self, refuse=()):
        self.added, self.refuse = [], set(refuse)

    def add(self, study, kind, args, **kw):
        if kw["step"] in self.refuse:
            raise researchqueue.Refused(f"{study}/{kw['step']} is already queued")
        self.added.append((study, kind, args, kw))
        return {"id": 700 + len(self.added)}


def test_each_candidate_is_one_screen_row_named_for_its_batch_and_id():
    path = _batch("pin-seller", "orb-fade")
    q = _Queue()
    out = lq.queue({}, {"batch": STAMP}, add=q.add)
    assert out["ok"] and [r["task"] for r in out["queued"]] == [701, 702] and out["skipped"] == []
    assert q.added[0] == (
        lq.STUDY,
        "script",
        {"path": lq.DRIVER, "args": ["screen", "--batch", str(path), "--candidate", "c1"]},
        {"step": f"{STAMP}-c1"},
    )


def test_a_candidate_already_live_is_skipped_and_the_rest_queued():
    _batch("pin-seller", "orb-fade")
    q = _Queue(refuse={f"{STAMP}-c1"})
    out = lq.queue({}, {"batch": STAMP}, add=q.add)
    assert [r["candidate"] for r in out["queued"]] == ["c2"]
    reason = f"library/{STAMP}-c1 is already queued"
    assert out["skipped"] == [{"candidate": "c1", "name": "pin-seller", "reason": reason}]


def test_a_missing_misnamed_or_foreign_batch_is_refused_and_queues_nothing():
    q = _Queue()
    assert lq.queue({}, {"batch": "26120418"}, add=q.add)["code"] == "bad_request"
    assert lq.queue({}, {"batch": STAMP}, add=q.add)["code"] == "not_found"
    _batch("pin-seller", kind="advisor-variants-batch")
    assert lq.queue({}, {"batch": STAMP}, add=q.add)["code"] == "invalid" and not q.added


def test_one_adapted_copy_is_queued_when_named_and_never_otherwise():
    """Shown to fail on main: the op had no 'candidate' and queued the whole batch."""
    path = _batch("pin-seller", "orb-fade")
    q = _Queue()
    out = lq.queue({}, {"batch": STAMP, "candidate": "c1a1"}, add=q.add)
    assert out["ok"] and [r["candidate"] for r in out["queued"]] == ["c1a1"]
    assert q.added == [(
        lq.STUDY, "script",
        {"path": lq.DRIVER, "args": ["screen", "--batch", str(path), "--candidate", "c1a1"]},
        {"step": f"{STAMP}-c1a1"},
    )]  # fmt: skip
    for bad in ("c1", "../x", "c1a0", "c1a1a1", 3):
        q = _Queue()
        assert lq.queue({}, {"batch": STAMP, "candidate": bad}, add=q.add)["code"] == "bad_request", bad
        assert q.added == []
    q = _Queue()
    assert [r["candidate"] for r in lq.queue({}, {"batch": STAMP}, add=q.add)["queued"]] == ["c1", "c2"]


def test_the_driver_is_a_tracked_script_the_queue_will_run():
    assert (researchqueue.repo_root() / lq.DRIVER).is_file()
    assert lq.DRIVER.startswith(tuple(researchqueue.SCRIPT_DIRS))


def test_the_batch_kind_is_the_advisors_own():
    tree = ast.parse(ADVISOR_SCOUT.read_text(encoding="utf-8"))
    value = next(
        n.value.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "KIND_BATCH" for t in n.targets)
    )
    assert lq.KIND_BATCH == value


def test_a_batch_whose_candidates_are_not_objects_is_refused_and_queues_nothing():
    path = advisorfiles.scout_path(STAMP, "batch")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"kind": lq.KIND_BATCH, "candidates": ["c1"]}), encoding="utf-8")
    q = _Queue()
    assert lq.queue({}, {"batch": STAMP}, add=q.add)["code"] == "invalid" and not q.added


# --------------------------------------------------------------------------- results and Declare (#1733)
class _Backtest:
    def __init__(self, answer):
        self.calls, self.answer = [], answer

    def __call__(self, argv):
        self.calls.append(argv)
        return self.answer


def test_results_are_the_backtest_packages_own_read():
    bt = _Backtest({"ok": True, "results": [], "library_trials": 0, "ranking": []})
    assert lq.results({}, {}, backtest=bt) == bt.answer and bt.calls == [["library", "results"]]
    assert lq.results({}, {}, backtest=_Backtest(None))["code"] == "unavailable"


def test_declare_passes_one_result_and_point_checked_by_shape(drafted):
    """Shown to fail: a name or a point passed on unchecked reaches the backtest's command line."""
    name = f"library-{STAMP}-c1"
    row = drafted("library", name, "width=x1.5", mechanism="The scout's reason.")
    bt = _Backtest({"ok": True, "id": name, "point": "width=x1.5", "row": row})
    assert lq.declare({}, {"id": name, "point": "width=x1.5"}, backtest=bt)["ok"]
    assert bt.calls == [["library", "declare", "--id", name, "--point", "width=x1.5"]]
    copied = f"library-{STAMP}-c1a1"
    bt.answer = {
        "ok": True,
        "id": copied,
        "point": "base",
        "row": drafted("library", copied, "base", mechanism="Why."),
    }
    assert lq.declare({}, {"id": copied, "point": "base"}, backtest=bt)["ok"], "an adapted copy's result"
    for bad in ({"id": "library-x", "point": "base"}, {"id": name, "point": "--id"}, {"id": name}, {},
                {"id": f"library-{STAMP}-c1a", "point": "base"}):  # fmt: skip
        out = lq.declare({}, bad, backtest=bt)
        assert out["code"] == "bad_request", bad
    assert len(bt.calls) == 2, "a refused request asks the backtest nothing"
    out = lq.declare({}, {"id": name, "point": "base"}, backtest=_Backtest(None))
    assert out["code"] == "unavailable"


def test_a_refused_declare_carries_the_backtests_reason():
    why = "a signal entry is declared only once it beats a random entry time (it reads no)"
    bt = _Backtest({"ok": False, "error": why})
    out = lq.declare({}, {"id": f"library-{STAMP}-c1", "point": "base"}, backtest=bt)
    assert out == {"ok": False, "error": why, "code": "invalid"}


# ---------------------------------------------------------------- candidates our data does not cover
SCREEN = Path(__file__).resolve().parents[2] / "backtest" / "scripts" / "library_screen.py"
REFUSAL = f"exit 1: {lq.NOT_COVERED_WORDS} (chain, greeks)"


def test_the_coverage_refusals_words_are_the_scripts_own():
    tree = ast.parse(SCREEN.read_text(encoding="utf-8"))
    value = next(
        n.value.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "NOT_COVERED_WORDS" for t in n.targets)
    )
    assert lq.NOT_COVERED_WORDS == value


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(researchqueue, "build_argv", lambda *a, **k: ["x"])
    return tmp_path / "q.db"


def _insert(db, step, status, note=None, **cols):
    """A library row as a finished run leaves it, stored as rows were before this change."""
    args = json.dumps({"path": lq.DRIVER, "args": ["screen", "--batch", "b", "--candidate", step[-2:]]})
    cols = {"kind": "script", "args": args, "created_at": "2026-12-08T10:00:00", "note": note,
            "exit_code": 1 if status == "failed" else None, **cols}  # fmt: skip
    names, marks = ", ".join(cols), ", ".join("?" * len(cols))
    with researchqueue.connect(db) as conn:
        return conn.execute(
            f"INSERT INTO tasks (study, step, status, {names}) VALUES (?, ?, ?, {marks})",
            (lq.STUDY, step, status, *cols.values()),
        ).lastrowid


def _coverage(states):
    """A stand-in for the screen script's `coverage`: each named candidate's state from `states`."""
    asked = []

    def run(args):
        asked.append(args)
        cids = [args[i + 1] for i, a in enumerate(args) if a == "--candidate"]
        return {"ok": True, "candidates": {c: copy.deepcopy(states[c]) for c in cids}}

    return run, asked


NOT_COVERED = {"state": "not_covered", "symbol": "AAPL", "window": ["2025-12-08", "2026-12-07"],
               "needs": [{"field": "chain", "fixes": [{"kind": "add_to_full_set", "symbol": "AAPL",
                                                       "spends_vendor": True}]}]}  # fmt: skip
COVERED = {"state": "covered", "window": ["2025-12-08", "2026-12-07"], "source": "own"}


def _review(db, run, plan=None):
    def table():
        return researchqueue.rows(db, study=lq.STUDY, limit=-1)

    return lq.uncovered({}, {}, table=table, run=run, plan=plan)


def _requeue(db, run, retry=None):
    def review(cfg, req, plan=None):
        return _review(db, run, plan)

    return lq.requeue({}, {}, review=review, retry=retry or (lambda t: researchqueue.retry(t, db)))


def test_the_review_lists_only_open_coverage_refusals_of_a_candidates_own_step(db):
    """Shown to fail before `uncovered` existed; each left-out row is one way a wrong list would read."""
    a = _insert(db, f"{STAMP}-c1", "failed", REFUSAL)
    _insert(db, f"{STAMP}-c2-placebo", "failed", REFUSAL)  # a placebo step
    _insert(db, f"{STAMP}-c3", "failed", "exit 2: the store went away")  # another failure
    _insert(db, f"{STAMP}-c4", "failed", REFUSAL)
    _insert(db, f"{STAMP}-c4", "done")  # resolved
    _insert(db, f"{STAMP}-c5", "failed", REFUSAL)
    _insert(db, f"{STAMP}-c5", "queued")  # retrying
    d = _insert(
        db, f"{STAMP}-c6", "failed", REFUSAL, dismissed_at="2026-12-08T11:00:00", dismissed_why="later"
    )
    run, asked = _coverage({"c1": NOT_COVERED, "c6": COVERED})
    out = _review(db, run)
    assert [(c["candidate"], c["task"], c["state"]) for c in out["candidates"]] == [
        ("c1", a, "not_covered"), ("c6", d, "covered")]  # fmt: skip
    assert len(asked) == 1, "one ask per batch"
    assert out["candidates"][0]["needs"][0]["fixes"][0]["kind"] == "add_to_full_set"


def test_the_review_and_the_requeue_never_take_a_copy_for_its_parent(db):
    """Passes on main, as `CANDIDATE_STEP` is unchanged; shown to fail by widening it by hand once to
    admit `a<n>`."""
    _insert(db, f"{STAMP}-c1a1", "failed", REFUSAL)
    a = _insert(db, f"{STAMP}-c2", "failed", REFUSAL)
    _insert(db, f"{STAMP}-c2a1", "done")
    run, asked = _coverage({"c2": NOT_COVERED, "c1": COVERED, "c1a1": COVERED})
    out = _review(db, run)
    assert [(c["candidate"], c["task"]) for c in out["candidates"]] == [("c2", a)], "the parent stays listed"
    retried = []
    _requeue(db, run, retry=lambda t: retried.append(t) or {"ok": True, "id": 1})
    assert retried == []


def test_the_review_reads_past_the_queues_first_200_rows(db):
    old = _insert(db, f"{STAMP}-c1", "failed", REFUSAL)
    for _ in range(205):
        _insert(db, f"{STAMP}-c2", "done")
    run, _ = _coverage({"c1": NOT_COVERED})
    assert [c["task"] for c in _review(db, run)["candidates"]] == [old]


def test_a_full_set_fix_carries_its_estimate_once_per_symbol_and_queues_nothing(db, monkeypatch):
    """Shown to fail by calling `researchqueue.add` from the review."""
    _insert(db, f"{STAMP}-c1", "failed", REFUSAL)
    _insert(db, f"{STAMP}-c2", "failed", REFUSAL)

    def refuse(*a, **k):
        raise AssertionError("the review queues, fetches and writes nothing")

    monkeypatch.setattr(researchqueue, "add", refuse)
    monkeypatch.setattr(lq.fullsetadd, "add", refuse)
    plans = []

    def plan(cfg, req):
        plans.append(req["symbol"])
        requests = {"sessions": 250, "near": 500}
        return {"ok": True, "from": "2025-12-08", "requests": requests, "cap_sessions": 300,
                "within_cap": True, "symbol": req["symbol"]}  # fmt: skip

    run, _ = _coverage({"c1": NOT_COVERED, "c2": NOT_COVERED})
    out = _review(db, run, plan)
    assert plans == ["AAPL"]
    fix = out["candidates"][1]["needs"][0]["fixes"][0]
    assert fix["estimate"] == {"from": "2025-12-08", "requests": {"sessions": 250, "near": 500},
                               "cap_sessions": 300, "within_cap": True}  # fmt: skip
    out = _review(db, run, lambda cfg, req: {"ok": False, "error": "unavailable"})
    assert "estimate" not in out["candidates"][0]["needs"][0]["fixes"][0], "listed without one"


def test_estimates_are_asked_side_by_side_and_each_fix_gets_its_own_symbols(db):
    """Shown to fail when the estimates were asked in turn: each waits here until another is asked."""
    symbols = {"c1": "AAPL", "c2": "MSFT"}
    states = {c: copy.deepcopy(NOT_COVERED) for c in symbols}
    for c, sym in symbols.items():
        _insert(db, f"{STAMP}-{c}", "failed", REFUSAL)
        states[c]["needs"][0]["fixes"][0]["symbol"] = sym
    both = threading.Barrier(2, timeout=5)

    def plan(cfg, req):
        both.wait()
        return {"ok": True, "from": req["symbol"], "requests": {}, "cap_sessions": 300, "within_cap": True}

    out = _review(db, _coverage(states)[0], plan)
    got = {c["candidate"]: c["needs"][0]["fixes"][0]["estimate"]["from"] for c in out["candidates"]}
    assert got == symbols


def test_a_candidate_covered_now_is_queued_again_once_and_the_rest_left(db):
    """Shown to fail before `requeue` existed, and by queuing under another step."""
    a = _insert(db, f"{STAMP}-c1", "failed", REFUSAL)
    _insert(db, f"{STAMP}-c2", "failed", REFUSAL)
    run, _ = _coverage({"c1": COVERED, "c2": NOT_COVERED})
    out = _requeue(db, run)
    assert [q["retry_of"] for q in out["queued"]] == [a]
    assert out["left"] == [{"candidate": f"{STAMP}-c2", "state": "not_covered"}]
    new = next(r for r in researchqueue.rows(db) if r["id"] == out["queued"][0]["task"])
    old = next(r for r in researchqueue.rows(db) if r["id"] == a)
    assert (new["study"], new["step"], new["args"], new["priority"], new["status"]) == (
        old["study"], old["step"], old["args"], 0, "queued")  # fmt: skip
    assert _requeue(db, run)["queued"] == [], "a requeue still queued is never queued twice"
    with researchqueue.connect(db) as conn:
        conn.execute("UPDATE tasks SET status = 'done' WHERE id = ?", (new["id"],))
    assert researchqueue.failure_state(old, researchqueue.rows(db))["state"] == "resolved"
    assert _requeue(db, run)["queued"] == []


@pytest.mark.parametrize(
    "note",
    [
        "exit 2: the store went away",
        "exit 1: the module's check refuses candidate c1: no such entry",
        "exit 1: its chains are covered by different stores (a, b)",
        "exit 1: a held-out session reached the replay",
    ],
)
def test_only_a_coverage_refusal_is_ever_requeued(db, note):
    """A guard: mutant `library-requeue-any-failure` drops the note check, and this fails."""
    _insert(db, f"{STAMP}-c1", "failed", note)
    run, _ = _coverage({"c1": COVERED})
    retried = []
    out = _requeue(db, run, retry=lambda t: retried.append(t) or {"ok": True, "id": 1})
    assert retried == [] and out["queued"] == [], "a failure other than the coverage refusal is never retried"


@pytest.mark.parametrize("state", ["planned", "screened", "refused", None])
def test_a_candidate_in_any_other_state_is_left(db, state):
    _insert(db, f"{STAMP}-c1", "failed", REFUSAL)
    run, _ = _coverage({"c1": {"state": state}})
    retried = []
    out = _requeue(db, run, retry=lambda t: retried.append(t) or {"ok": True, "id": 1})
    assert retried == [] and out["left"] == [{"candidate": f"{STAMP}-c1", "state": state}]


def test_when_the_script_cannot_be_asked_nothing_is_queued_and_it_says_why(db):
    _insert(db, f"{STAMP}-c1", "failed", REFUSAL)
    retried = []
    out = _requeue(db, lambda args: None, retry=lambda t: retried.append(t) or {"ok": True, "id": 1})
    assert (
        retried == [] and out["queued"] == [] and out["errors"] == [{"batch": STAMP, "error": lq.UNAVAILABLE}]
    )


def test_batches_are_asked_side_by_side_a_few_at_a_time_and_listed_in_order(db):
    """Shown to fail when the batches were asked in turn, and with no limit on how many at once. The
    first batch answers after the second, and the one that cannot be asked is an error of its own."""
    stamps = [f"26120418{i:02d}" for i in range(2 * lq.COVERAGE_AT_ONCE)]
    for s in stamps:
        _insert(db, f"{s}-c1", "failed", REFUSAL)
    lock, now, most = threading.Lock(), [0], [0]

    def run(args):
        stamp = next(s for s in stamps if s in args[args.index("--batch") + 1])
        with lock:
            now[0] += 1
            most[0] = max(most[0], now[0])
        time.sleep(0.3 if stamp == stamps[0] else 0.1)
        with lock:
            now[0] -= 1
        return None if stamp == stamps[1] else {"ok": True, "candidates": {"c1": copy.deepcopy(NOT_COVERED)}}

    out = _review(db, run)
    assert most[0] == lq.COVERAGE_AT_ONCE
    assert [c["batch"] for c in out["candidates"]] == stamps
    assert [c["state"] for c in out["candidates"] if c["batch"] != stamps[1]] == ["not_covered"] * (
        len(stamps) - 1
    )
    assert out["candidates"][1]["state"] is None
    assert out["errors"] == [{"batch": stamps[1], "error": lq.UNAVAILABLE}]


def test_the_library_requeue_job_runs_the_verb_hourly_on_with_the_queue():
    """Shown to fail before the job existed."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from cherrypick.orchestrator import config as cfgmod
    from cherrypick.orchestrator import jobspec

    assert cfgmod.research_queue_settings({})["library_requeue"] == {"enabled": True, "interval_minutes": 60}
    now = datetime(2026, 12, 8, 4, 0, tzinfo=ZoneInfo("America/New_York"))
    for cfg, enabled in (
        ({}, True),
        ({"research_queue": {"library_requeue": {"enabled": False}}}, False),
        ({"research_queue": {"enabled": False}}, False),
    ):
        jobs, _ = jobspec.derive_jobs(cfg, pythonw="pythonw", launcher="run.py", now=now, pipelines=False)
        job = next(j for j in jobs if j.id == "library-requeue")
        assert job.enabled is enabled and job.argv[-1] == "library-requeue" and job.interval_seconds == 3600


# ---------------------------------------------------------------- a second screen, on the long window
def _rescreens(states):
    """A stand-in for the screen script's `rescreens`: each named candidate's state from `states`."""
    asked = []

    def run(args):
        asked.append(args)
        cids = [args[i + 1] for i, a in enumerate(args) if a == "--candidate"]
        return {"ok": True, "candidates": {c: dict(states[c]) for c in cids}}

    return run, asked


def _results(*names):
    return _Backtest({"ok": True, "results": [{"name": f"library-{n}"} for n in names]})


def test_rescreen_queues_only_results_nobody_could_read():
    path = advisorfiles.scout_path(STAMP, "batch")
    states = {
        "c1": {"state": "eligible", "window": ["2020-01-02", "2026-12-14"], "source": "deep"},
        "c2": {"state": "refused", "why": "a point of it had enough trades to be read"},
        "c4a1": {"state": "planned"},
    }
    # c3 has its re-screen already: it is never asked about. A re-screen is never screened a third time.
    names = [f"{STAMP}-{c}" for c in ("c1", "c2", "c3", "c3w", "c4a1")]
    run, asked = _rescreens(states)
    q = _Queue()
    dry = lq.rescreen({}, {}, backtest=_results(*names), run=run, add=q.add)
    assert dry["ok"] and dry["apply"] is False and q.added == [] and dry["queued"] == []
    assert [w["step"] for w in dry["would_queue"]] == [f"{STAMP}-c1w", f"{STAMP}-c4a1w"]
    assert asked == [
        ["rescreens", "--batch", str(path), "--candidate", "c1", "--candidate", "c2", "--candidate", "c4a1"]
    ]
    out = lq.rescreen({}, {"apply": True}, backtest=_results(*names), run=run, add=q.add)
    assert [r["step"] for r in out["queued"]] == [f"{STAMP}-c1w", f"{STAMP}-c4a1w"] and out[
        "would_queue"
    ] == []
    assert q.added[0] == (
        lq.STUDY,
        "script",
        {"path": lq.DRIVER, "args": ["screen", "--batch", str(path), "--candidate", "c1", "--rescreen"]},
        {"step": f"{STAMP}-c1w"},
    )
    assert out["left"] == [{"candidate": f"{STAMP}-c2", "state": "refused", "why": states["c2"]["why"]}]
    # A second run: the rows are live, so the queue refuses them and nothing new is queued.
    live = _Queue(refuse={f"{STAMP}-c1w", f"{STAMP}-c4a1w"})
    again = lq.rescreen({}, {"apply": True}, backtest=_results(*names), run=run, add=live.add)
    assert again["queued"] == [] and live.added == []
    assert {x["candidate"]: x["state"] for x in again["left"]}[f"{STAMP}-c1"] == "not_queued"
    # And once the re-screens are written, nothing is asked at all.
    done = [*names, f"{STAMP}-c1w", f"{STAMP}-c2w", f"{STAMP}-c4a1w"]
    run, asked = _rescreens(states)
    assert lq.rescreen({}, {"apply": True}, backtest=_results(*done), run=run, add=q.add)["queued"] == []
    assert asked == []


def test_rescreen_queues_nothing_when_it_cannot_ask():
    q = _Queue()
    assert lq.rescreen({}, {"apply": True}, backtest=_Backtest(None), add=q.add)["code"] == "unavailable"
    out = lq.rescreen({}, {"apply": True}, backtest=_results(f"{STAMP}-c1"), run=lambda a: None, add=q.add)
    assert (
        out["queued"] == [] and out["errors"] == [{"batch": STAMP, "error": lq.UNAVAILABLE}] and q.added == []
    )


def test_a_rescreens_name_and_step_are_read_as_its_own():
    """A re-screen's result is declared and its placebo run by its name; the review and the requeue,
    which read scout candidates' own steps, never take its step for one."""
    for name in ("c4w", "c4a1w"):
        assert lq.RESULT.fullmatch(f"library-{STAMP}-{name}")
        assert not lq.CANDIDATE_STEP.fullmatch(f"{STAMP}-{name}")
        assert not lq.FIRST_RESULT.fullmatch(f"library-{STAMP}-{name}")
    assert not lq.RESULT.fullmatch(f"library-{STAMP}-c4ww")
    tree = ast.parse(
        (SCREEN.parents[1] / "src" / "cherrypick" / "backtest" / "library.py").read_text("utf-8")
    )
    mark = next(
        n.value.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "RESCREEN" for t in n.targets)
    )
    assert lq.RESCREEN == mark
