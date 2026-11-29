"""The advisor's variants on the research queue (#1548): the model's call and the replay after it, both
allow-listed `script` rows with the backtest's own run and split in their commands; the results read
back; Declare and the held-out test handed to the backtest package by name, batch and variant."""

from __future__ import annotations

from datetime import datetime

from cherrypick.core.clock import ET

from cherrypick.orchestrator import researchqueue
from cherrypick.orchestrator import variantqueue as vq

NOW = datetime(2026, 11, 29, 14, 0, tzinfo=ET)
PLAN = {"ok": True, "name": "mine", "run": "builder-mine-2611161730", "licensed": False,
        "sessions": ["2025-11-17", "2026-11-16"], "split": "2026-07-18"}  # fmt: skip
CFG = {"capabilities": {"claude": True}, "advisor": {"deep_model": "opus"}}


class _Queue:
    def __init__(self, rows=(), refuse_second=False):
        self.added, self._rows, self.cancelled, self.refuse_second = [], list(rows), [], refuse_second

    def add(self, study, kind, args, **kw):
        if self.refuse_second and self.added:
            raise researchqueue.Refused("variants/mine-2611291400 is already queued as task 9")
        self.added.append((study, kind, args, kw))
        return {"id": 600 + len(self.added)}

    def rows(self, study=None):
        assert study == vq.STUDY
        return self._rows

    def cancel(self, task_id):
        self.cancelled.append(task_id)
        return {"ok": True}


class _Backtest:
    def __init__(self, reply):
        self.calls, self.reply = [], reply

    def __call__(self, argv):
        self.calls.append(argv)
        return self.reply


def _queue(q, bt=None, cfg=CFG, name="mine"):
    return vq.queue(cfg, {"name": name}, backtest=bt or _Backtest(PLAN), add=q.add, rows=q.rows,
                    cancel=q.cancel, now=NOW)  # fmt: skip


def test_it_queues_the_models_call_then_the_replay_after_it(tmp_path, monkeypatch):
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path))
    monkeypatch.delenv("ADVISOR_DATA_DIR", raising=False)
    q, bt = _Queue(), _Backtest(PLAN)
    out = _queue(q, bt)
    assert out == {"ok": True, "name": "mine", "batch": "variants-mine-2611291400", "tasks": [601, 602],
                   "run": "builder-mine-2611161730", "split": "2026-07-18", "licensed": False}  # fmt: skip
    assert bt.calls == [["ideas", "plan", "--name", "mine"]], "the idea search's plan: one held-out part"
    (s1, k1, ask, kw1), (s2, k2, replay, kw2) = q.added
    assert (s1, k1, kw1) == ("variants", "script", {"step": "mine-2611291400-ask"})
    assert ask == {"path": "scripts/advisor_variants.py",
                   "args": ["--name", "mine", "--run", "builder-mine-2611161730", "--stamp", "2611291400",
                            "--model", "opus"]}  # fmt: skip
    assert (s2, k2, kw2) == (
        "variants",
        "script",
        {"step": "mine-2611291400", "after": "variants/mine-2611291400-ask"},
    )
    folder = tmp_path / "data" / "advisor" / "variants"
    assert replay == {
        "path": "packages/backtest/scripts/variant_replay.py",
        "args": [
            "run",
            "--name",
            "mine",
            "--run",
            "builder-mine-2611161730",
            "--split",
            "2026-07-18",
            "--brief",
            str(folder / "variants-mine-2611291400.brief.json"),
            "--batch",
            str(folder / "variants-mine-2611291400.json"),
            "--out",
            "variants-mine-2611291400",
        ],
    }


def test_the_brief_and_batch_paths_follow_the_advisors_own_override(tmp_path, monkeypatch):
    monkeypatch.setenv("ADVISOR_DATA_DIR", str(tmp_path / "elsewhere"))
    assert vq.advisor_file("mine", "2611291400", "batch") == tmp_path / "elsewhere" / "variants" / (
        "variants-mine-2611291400.json"
    )


def test_no_model_no_run_a_live_batch_or_a_bad_name_queues_nothing():
    q = _Queue()
    out = _queue(q, cfg={"capabilities": {}})
    assert out["code"] == "unavailable" and "claude" in out["error"] and not q.added
    out = _queue(q, _Backtest({"ok": False, "error": "no Builder run of mine has 120 sessions"}))
    assert out["code"] == "invalid" and not q.added
    assert _queue(q, _Backtest(None))["code"] == "unavailable" and not q.added
    for live in ("mine-2611291300-ask", "mine-2611291300"):
        busy = _Queue([{"id": 7, "step": live, "status": "queued"}])
        assert _queue(busy)["code"] == "conflict" and not busy.added
    other = _Queue([{"id": 7, "step": "mine-two-2611291300-ask", "status": "queued"}])
    assert _queue(other)["ok"], "another automation's batch is not this one's"
    for bad in ("Mine", "a--b", "", None):
        assert _queue(_Queue(), name=bad)["ok"] is False


def test_a_replay_the_queue_refuses_cancels_the_call_before_it():
    q = _Queue(refuse_second=True)
    out = _queue(q)
    assert out["code"] == "invalid" and "cancelled" in out["error"]
    assert q.cancelled == [601], "no paid call runs with no replay after it"


def test_batches_lists_this_automations_rows_and_results():
    rows = [{"id": 9, "step": "mine-2611291400-ask", "status": "done"}, {"id": 10, "step": "mine-2611291400"},
            {"id": 11, "step": "mine-two-2611291400"}]  # fmt: skip
    bt = _Backtest({"ok": True, "batches": [{"name": "variants-mine-2611291400"}]})
    out = vq.batches({}, {"name": "mine"}, backtest=bt, rows=_Queue(rows).rows)
    assert [(t["batch"], t["part"]) for t in out["tasks"]] == [
        ("variants-mine-2611291400", "ask"), ("variants-mine-2611291400", "replay"),
    ]  # fmt: skip
    assert out["batches"] == [{"name": "variants-mine-2611291400"}] and not out["results_unavailable"]
    assert bt.calls == [["read", "variant-batches", "--name", "mine"]]


def test_one_batch_and_its_two_writes_go_to_the_backtest_by_name_batch_and_variant():
    bt = _Backtest({"ok": True})
    assert vq.batch({}, {"name": "mine", "id": "variants-mine-2611291400"}, backtest=bt)["ok"]
    vq.declare({}, {"name": "mine", "id": "variants-mine-2611291400", "variant": "v2"}, backtest=bt)
    vq.holdout({}, {"name": "mine", "id": "variants-mine-2611291400", "variant": "v2"}, backtest=bt)
    assert bt.calls == [
        ["read", "variant-batch", "--name", "mine", "--id", "variants-mine-2611291400"],
        ["variants", "declare", "--name", "mine", "--id", "variants-mine-2611291400", "--variant", "v2"],
        ["variants", "holdout", "--name", "mine", "--id", "variants-mine-2611291400", "--variant", "v2"],
    ]
    for bad in (
        {"id": "grid-mine-2611291400", "variant": "v2"},
        {"id": "variants-mine-2611291400", "variant": "v2-"},
        {"id": "variants-mine-2611291400", "variant": "../x"},
    ):
        assert vq.declare({}, {"name": "mine", **bad}, backtest=bt)["ok"] is False
    assert len(bt.calls) == 3, "a bad id or variant never reaches the backtest"


def test_configcli_routes_the_five_ops(monkeypatch):
    from cherrypick.orchestrator import configcli

    # The suite config path is fixed at import; never read the machine's own.
    monkeypatch.setattr(configcli.cfgmod, "load_config", lambda: {})

    seen = []
    for fn in ("queue", "batches", "batch", "declare", "holdout"):
        monkeypatch.setattr(vq, fn, lambda cfg, req, _fn=fn: seen.append(_fn) or {"ok": True})
    for op in ("automation_variants", "automation_variant_batches", "automation_variant_batch",
               "automation_variant_declare", "automation_variant_holdout"):  # fmt: skip
        assert configcli.handle({"op": op, "name": "mine"})["ok"]
    assert seen == ["queue", "batches", "batch", "declare", "holdout"]
