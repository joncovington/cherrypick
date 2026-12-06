"""The advisor's variants on the research queue (#1548): the model's call and the replay after it, both
allow-listed `script` rows with the backtest's own run and split in their commands; the results read
back; Declare and the held-out test handed to the backtest package by name, batch and variant."""

from __future__ import annotations

from datetime import datetime

import pytest
from cherrypick.core.clock import ET

from cherrypick.orchestrator import researchqueue
from cherrypick.orchestrator import variantqueue as vq

NOW = datetime(2026, 11, 29, 14, 0, tzinfo=ET)
PLAN = {"ok": True, "name": "mine", "run": "builder-mine-2611161730", "licensed": False,
        "sessions": ["2025-11-17", "2026-11-16"], "split": "2026-07-18"}  # fmt: skip
CFG = {"capabilities": {"claude": True}, "advisor": {"deep_model": "opus"}}


@pytest.fixture(autouse=True)
def _own_home(tmp_path, monkeypatch):
    """The same-minute check reads the advisor's folder: never this machine's."""
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path))
    monkeypatch.delenv("ADVISOR_DATA_DIR", raising=False)


class _Queue:
    def __init__(self, rows=(), refuse=False):
        self.chains, self._rows, self.refuse, self.cancelled = [], list(rows), refuse, []

    def cancel(self, task_id):
        self.cancelled.append(task_id)
        return {"ok": True}

    def rows(self, study=None):
        assert study == vq.STUDY
        return self._rows

    def queue_rows(self, chain, study):
        assert study == vq.STUDY
        if self.refuse:
            raise researchqueue.Refused("already queued or running: variants/mine-2611291400")
        self.chains.append(chain)
        return {"ok": True, "added": [{"id": 601 + i} for i in range(len(chain))]}


class _Backtest:
    def __init__(self, reply):
        self.calls, self.reply = [], reply

    def __call__(self, argv):
        self.calls.append(argv)
        return self.reply


def _queue(q, bt=None, cfg=CFG, name="mine"):
    return vq.queue(cfg, {"name": name}, backtest=bt or _Backtest(PLAN), rows=q.rows,
                    queue_rows=q.queue_rows, cancel=q.cancel, now=NOW)  # fmt: skip


def test_it_queues_the_models_call_then_the_replay_after_it(tmp_path, monkeypatch):
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path))
    monkeypatch.delenv("ADVISOR_DATA_DIR", raising=False)
    q, bt = _Queue(), _Backtest(PLAN)
    out = _queue(q, bt)
    assert out == {"ok": True, "name": "mine", "batch": "variants-mine-2611291400", "tasks": [601, 602],
                   "run": "builder-mine-2611161730", "split": "2026-07-18", "licensed": False}  # fmt: skip
    assert bt.calls == [["ideas", "plan", "--name", "mine"]], "the idea search's plan: one held-out part"
    ((ask, replay),) = q.chains
    assert {k: ask[k] for k in ("study", "step", "kind", "after")} == {
        "study": "variants", "step": "mine-2611291400-ask", "kind": "script", "after": None,
    }  # fmt: skip
    assert ask["args"] == {"path": "scripts/advisor_variants.py",
                           "args": ["--name", "mine", "--run", "builder-mine-2611161730", "--stamp",
                                    "2611291400", "--model", "opus"]}  # fmt: skip
    assert {k: replay[k] for k in ("study", "step", "kind", "after")} == {
        "study": "variants",
        "step": "mine-2611291400",
        "kind": "script",
        "after": "variants/mine-2611291400-ask",
    }
    folder = tmp_path / "data" / "advisor" / "variants"
    assert replay["args"] == {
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


def test_the_paths_are_the_advisors_own_names_override_included(tmp_path, monkeypatch):
    """`core.advisorfiles` is the one source of the names; the advisor's `paths` re-exports it."""
    monkeypatch.setenv("ADVISOR_DATA_DIR", str(tmp_path / "elsewhere"))
    from cherrypick.core import advisorfiles

    assert advisorfiles.variant_path("mine", "2611291400", "batch") == tmp_path / "elsewhere" / "variants" / (
        "variants-mine-2611291400.json"
    )
    q = _Queue()
    _queue(q)
    replay_args = q.chains[0][1]["args"]["args"]
    assert replay_args[replay_args.index("--batch") + 1] == str(
        tmp_path / "elsewhere" / "variants" / "variants-mine-2611291400.json"
    )


def test_no_model_no_run_a_live_batch_or_a_bad_name_queues_nothing():
    q = _Queue()
    out = _queue(q, cfg={"capabilities": {}})
    assert out["code"] == "unavailable" and "claude" in out["error"] and not q.chains
    out = _queue(q, _Backtest({"ok": False, "error": "no Builder run of mine has 120 sessions"}))
    assert out["code"] == "invalid" and not q.chains
    assert _queue(q, _Backtest(None))["code"] == "unavailable" and not q.chains
    for live in ("mine-2611291300-ask", "mine-2611291300"):
        busy, bt = _Queue([{"id": 7, "step": live, "status": "queued"}]), _Backtest(PLAN)
        assert _queue(busy, bt)["code"] == "conflict" and not busy.chains
        assert bt.calls == [], "a live batch is refused before the plan is asked"
    other = _Queue([{"id": 7, "step": "mine-two-2611291300-ask", "status": "queued"}])
    assert _queue(other)["ok"], "another automation's batch is not this one's"
    for bad in ("Mine", "a--b", "", None):
        assert _queue(_Queue(), name=bad)["ok"] is False


def test_the_call_and_its_replay_are_queued_whole_or_not_at_all():
    """`studychain.queue_rows` adds the chain in order and cancels what it added when a later row is
    refused, so no paid call runs with no replay after it (its own tests show the cancel)."""
    out = _queue(_Queue(refuse=True))
    assert out["code"] == "invalid" and "already queued" in out["error"]
    assert vq.queue.__kwdefaults__["queue_rows"] is vq.studychain.queue_rows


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
    vq.declare(
        {},
        {"name": "mine", "id": "variants-mine-2611291400", "variant": "v2", "mechanism": "A reason."},
        backtest=bt,
    )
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


def test_a_replay_held_behind_a_failed_call_is_cancelled_and_never_blocks_the_next_batch(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path))
    for dead in ("failed", "stopped", "cancelled"):
        held = [{"id": 7, "study": "variants", "step": "mine-2611291300-ask", "status": dead},
                {"id": 8, "study": "variants", "step": "mine-2611291300", "status": "queued",
                 "after": "variants/mine-2611291300-ask"}]  # fmt: skip
        q = _Queue(held)
        assert _queue(q)["ok"], dead
        assert q.cancelled == [8], "the held replay can never run, so it goes"
    waiting = [{"id": 7, "study": "variants", "step": "mine-2611291300-ask", "status": "running"},
               {"id": 8, "study": "variants", "step": "mine-2611291300", "status": "queued",
                "after": "variants/mine-2611291300-ask"}]  # fmt: skip
    q = _Queue(waiting)
    assert _queue(q)["code"] == "conflict" and q.cancelled == [], "a replay waiting on a live call stays"


def test_a_second_batch_in_the_same_minute_or_no_model_name_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path))
    monkeypatch.delenv("ADVISOR_DATA_DIR", raising=False)
    from cherrypick.core import advisorfiles

    brief = advisorfiles.variant_path("mine", "2611291400", "brief")
    brief.parent.mkdir(parents=True)
    brief.write_text("{}", encoding="utf-8")
    q = _Queue()
    out = _queue(q)
    assert out["code"] == "conflict" and "this minute" in out["error"] and not q.chains
    brief.unlink()
    for model in (None, "", "  ", 3):
        out = _queue(q, cfg={**CFG, "advisor": {"deep_model": model}})
        assert out["code"] == "invalid" and "deep_model" in out["error"] and not q.chains
