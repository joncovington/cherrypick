"""The library screen of one scout batch (#1729): each candidate's window from the module's check, its
plan from the backtest driver, and one design-only replay queued; a candidate our data does not cover,
or the check or the plan refuses, is skipped with why and queues nothing."""

from __future__ import annotations

import json

from cherrypick.core import advisorfiles

from cherrypick.orchestrator import libraryqueue as lq
from cherrypick.orchestrator import researchqueue

STAMP = "2612041800"
TRADE = {"symbol": "SPX", "legs": []}


def _batch(*names, kind=lq.KIND_BATCH):
    path = advisorfiles.scout_path(STAMP, "batch")
    path.parent.mkdir(parents=True, exist_ok=True)
    cands = [{"id": f"c{i + 1}", "name": n, "automation": {**TRADE, "note": n}} for i, n in enumerate(names)]
    path.write_text(json.dumps({"kind": kind, "candidates": cands, "sha256": "x"}), encoding="utf-8")
    return path


def _check(possible=True, problems=(), needs=None):
    needs = needs if needs is not None else [{"field": "chain", "covered": possible, "source": "own"}]
    sug = {"window": ["2024-01-02", "2026-12-03"], "possible": possible, "needs": needs}
    return {"ok": True, "problems": list(problems), "view": {"suggestion": sug}}


class _Fakes:
    def __init__(self, checks, plans=None):
        self.checks, self.plans = checks, plans or {}
        self.asked, self.planned, self.added = [], [], []

    def draft(self, cfg, name, automation):
        self.asked.append((name, automation["note"]))
        return self.checks.get(name)

    def plan(self, args):
        self.planned.append(args)
        cid = args[args.index("--candidate") + 1]
        return self.plans.get(cid, {"ok": True, "plan": f"/p/library-{STAMP}-{cid}.plan.json",
                                    "name": f"library-{STAMP}-{cid}", "points": 14})  # fmt: skip

    def add(self, study, kind, args, **kw):
        self.added.append((study, kind, args, kw))
        return {"id": 700 + len(self.added)}

    def queue(self, batch=STAMP):
        return lq.queue({}, {"batch": batch}, draft=self.draft, plan=self.plan, add=self.add)


def test_each_covered_candidate_is_planned_on_its_window_and_its_replay_queued():
    path = _batch("pin-seller", "no-data", "refused")
    f = _Fakes(
        {
            "scout-pin-seller": _check(),
            "scout-no-data": _check(possible=False, needs=[{"field": "intraday", "covered": False}]),
            "scout-refused": _check(problems=["scout-refused.legs: no strike"]),
        }
    )
    out = f.queue()
    assert out["ok"] and [q["candidate"] for q in out["queued"]] == ["c1"]
    assert f.asked == [
        ("scout-pin-seller", "pin-seller"),
        ("scout-no-data", "no-data"),
        ("scout-refused", "refused"),
    ]
    window = ["--from", "2024-01-02", "--to", "2026-12-03"]
    assert f.planned == [["--batch", str(path), "--candidate", "c1", *window, "--source", "own"]]
    run = {"path": lq.DRIVER, "args": ["run", "--plan", f"/p/library-{STAMP}-c1.plan.json"]}
    assert f.added == [(lq.STUDY, "script", run, {"step": f"{STAMP}-c1"})]
    assert [(s["candidate"], s["reason"]) for s in out["skipped"]] == [
        ("c2", "our data does not cover a backtest of it (intraday)"),
        ("c3", "the module's check refuses it: scout-refused.legs: no strike"),
    ]
    assert out["queued"][0]["task"] == 701 and out["queued"][0]["points"] == 14


def test_a_candidate_planned_already_is_skipped_and_queues_nothing():
    _batch("pin-seller")
    f = _Fakes({"scout-pin-seller": _check()}, plans={"c1": {"ok": False, "error": "planned already"}})
    out = f.queue()
    assert out["queued"] == [] and out["skipped"][0]["reason"] == "planned already" and not f.added


def test_a_module_that_cannot_be_asked_skips_the_candidate():
    _batch("pin-seller")
    f = _Fakes({})
    out = f.queue()
    assert "could not be asked" in out["skipped"][0]["reason"] and not f.planned and not f.added


def test_a_missing_misnamed_or_foreign_batch_is_refused():
    f = _Fakes({})
    assert f.queue("26120418")["code"] == "bad_request"
    assert f.queue()["code"] == "not_found"
    _batch("pin-seller", kind="advisor-variants-batch")
    assert f.queue()["code"] == "invalid" and not f.asked


def test_the_driver_is_a_tracked_script_the_queue_will_run():
    assert (researchqueue.repo_root() / lq.DRIVER).is_file()
    assert lq.DRIVER.startswith(tuple(researchqueue.SCRIPT_DIRS))
