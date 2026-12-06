"""The library screen of one scout batch (#1729): one allow-listed `script` row per candidate, running the
backtest's `library_screen.py screen`; a candidate the queue refuses (one already live) is skipped."""

from __future__ import annotations

import ast
import json
from pathlib import Path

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
    for bad in ({"id": "library-x", "point": "base"}, {"id": name, "point": "--id"}, {"id": name}, {}):
        out = lq.declare({}, bad, backtest=bt)
        assert out["code"] == "bad_request", bad
    assert len(bt.calls) == 1, "a refused request asks the backtest nothing"
    out = lq.declare({}, {"id": name, "point": "base"}, backtest=_Backtest(None))
    assert out["code"] == "unavailable"


def test_a_refused_declare_carries_the_backtests_reason():
    why = "a signal entry is declared only once it beats a random entry time (it reads no)"
    bt = _Backtest({"ok": False, "error": why})
    out = lq.declare({}, {"id": f"library-{STAMP}-c1", "point": "base"}, backtest=bt)
    assert out == {"ok": False, "error": why, "code": "invalid"}
