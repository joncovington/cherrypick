"""#1070: a study script's CHAIN, read without importing it, queued whole and in order."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pytest

from cherrypick.orchestrator import researchqueue as rq
from cherrypick.orchestrator import studychain as sc

ITEM76_LIKE = '''"""A study."""
CHAIN = (
    {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/path_requests.json"},
    {"step": "fetch-chains", "kind": "fetch-chain-paths",
     "task_args": {"requests": "{results}/path_requests.json"}},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)
raise SystemExit("never imported")
'''


@pytest.fixture(autouse=True)
def no_backtest_read(monkeypatch):
    monkeypatch.setattr(rq, "backtest_stores", lambda: None)
    monkeypatch.setattr(rq, "_vendor_licence", lambda: None)  # unknown, never ended: no subprocess


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / "packages" / "backtest" / "scripts").mkdir(parents=True)
    (root / "scripts").mkdir()
    return root


def _script(repo: Path, body: str, name: str = "share_ladder_item90.py") -> str:
    rel = f"packages/backtest/scripts/{name}"
    (repo / rel).write_text(body, encoding="utf-8")
    return rel


def _tracked(root, p):
    return True


def _queue(repo, tmp_path, rel, **kw):
    res = tmp_path / "res" / "item90"
    return sc.queue_chain(rel, path=tmp_path / "q.db", root=repo, tracked=_tracked, results=res, **kw)


def test_a_chain_is_read_from_the_file_never_imported(repo):
    rel = _script(repo, ITEM76_LIKE)
    chain = sc.read_chain(repo / rel)
    assert [s["step"] for s in chain] == ["plan", "fetch-chains", "study"]


def test_queue_chain_adds_every_step_in_order_each_after_the_last(repo, tmp_path):
    rel = _script(repo, ITEM76_LIKE)
    out = _queue(repo, tmp_path, rel)
    assert out["study"] == "item90" and [a["name"] for a in out["added"]] == [
        "item90/plan", "item90/fetch-chains", "item90/study"]  # fmt: skip
    rows = {r["step"]: r for r in rq.rows(tmp_path / "q.db")}
    assert rows["plan"]["after"] is None
    assert rows["fetch-chains"]["after"] == "item90/plan" and rows["study"]["after"] == "item90/fetch-chains"
    res = (tmp_path / "res" / "item90").as_posix()
    assert json.loads(rows["fetch-chains"]["args"]) == {"requests": f"{res}/path_requests.json"}
    assert json.loads(rows["study"]["args"]) == {"path": rel, "args": ["study"]}
    assert rows["study"]["output"] == f"{res}/results.json"


def test_the_fetch_gets_a_placeholder_only_for_a_file_an_earlier_step_writes(repo, tmp_path):
    rel = _script(repo, ITEM76_LIKE)
    out = _queue(repo, tmp_path, rel)
    holder = tmp_path / "res" / "item90" / "path_requests.json"
    assert out["placeholders"] == [str(holder)] and json.loads(holder.read_text()) == {"requests": []}
    # A fetch whose requests file no step writes is refused by the allow-list, and nothing is queued.
    lone = _script(repo, '''CHAIN = (
    {"step": "fetch", "kind": "fetch-chain-paths", "task_args": {"requests": "{results}/missing.json"}},
)''', "lone_item91.py")  # fmt: skip
    with pytest.raises(rq.Refused):
        sc.queue_chain(lone, path=tmp_path / "q2.db", root=repo, tracked=_tracked, results=tmp_path / "r91")
    assert rq.rows(tmp_path / "q2.db") == []


def test_a_sample_fetch_and_the_full_fetch_share_one_placeholder(repo, tmp_path):
    rel = _script(repo, '''CHAIN = (
    {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/r.json"},
    {"step": "fetch-sample", "kind": "fetch-chain-paths",
     "task_args": {"requests": "{results}/r.json", "limit": 20}},
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "fetch-chains", "kind": "fetch-chain-paths", "task_args": {"requests": "{results}/r.json"}},
)''', "smoke_item95.py")  # fmt: skip
    out = sc.queue_chain(rel, path=tmp_path / "q.db", root=repo, tracked=_tracked, results=tmp_path / "r95")
    assert len(out["placeholders"]) == 1 and len(out["added"]) == 4


def test_a_repeated_fetch_unrolls_into_passes_each_after_the_last(repo, tmp_path):
    # Item 52 refused three times on requests a random vendor error left unanswered: a later pass
    # retries them, and a pass with nothing left to do is done (#1096).
    rel = _script(repo, '''CHAIN = (
    {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/r.json"},
    {"step": "fetch", "kind": "fetch-chain-paths",
     "task_args": {"requests": "{results}/r.json"}, "repeat": 3},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/out.json"},
)''', "rpt_item96.py")  # fmt: skip
    out = sc.queue_chain(rel, path=tmp_path / "q.db", root=repo, tracked=_tracked, results=tmp_path / "r96")
    names = [a["name"] for a in out["added"]]
    assert names == ["item96/plan", "item96/fetch", "item96/fetch-2", "item96/fetch-3", "item96/study"]
    rows = {r["step"]: r for r in rq.rows(tmp_path / "q.db")}
    assert rows["fetch-3"]["after"] == "item96/fetch-2" and rows["study"]["after"] == "item96/fetch-3"
    assert len(out["placeholders"]) == 1


@pytest.mark.parametrize(
    "step, why",
    [
        ('{"step": "s", "kind": "script", "repeat": 2}', "only a fetch repeats"),
        ('{"step": "f", "kind": "fetch-oi", "task_args": {}, "repeat": 0}', "whole number"),
        ('{"step": "f", "kind": "fetch-oi", "task_args": {}, "repeat": 11}', "whole number"),
    ],
)
def test_a_bad_repeat_is_refused(repo, step, why):
    rel = _script(repo, f"CHAIN = ({step},)", "bad_item97.py")
    with pytest.raises(sc.BadChain, match=why):
        sc.read_chain(repo / rel)


def test_a_repeat_whose_pass_names_clash_with_another_step_is_refused(repo):
    chain = ('CHAIN = ({"step": "f", "kind": "fetch-oi", "task_args": {}, "repeat": 2},'
             ' {"step": "f-2", "kind": "fetch-oi", "task_args": {}})')  # fmt: skip
    rel = _script(repo, chain, "clash_item98.py")
    with pytest.raises(sc.BadChain, match="appears twice"):
        sc.read_chain(repo / rel)


def test_a_chain_with_a_live_step_queues_nothing(repo, tmp_path):
    rel = _script(repo, ITEM76_LIKE)
    _queue(repo, tmp_path, rel)
    with pytest.raises(rq.Refused, match="already queued"):
        _queue(repo, tmp_path, rel)
    assert len(rq.rows(tmp_path / "q.db")) == 3


def test_a_bad_step_late_in_the_chain_leaves_nothing_queued(repo, tmp_path):
    rel = _script(repo, '''CHAIN = (
    {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/p.json"},
    {"step": "oops", "kind": "fetch-everything", "task_args": {}},
)''', "bad_item92.py")  # fmt: skip
    with pytest.raises(rq.Refused):
        sc.queue_chain(rel, path=tmp_path / "q.db", root=repo, tracked=_tracked, results=tmp_path / "r92")
    assert rq.rows(tmp_path / "q.db") == []


def test_a_step_refused_only_when_added_cancels_the_rows_before_it(repo, tmp_path):
    # The last step's output is named like a vendor store but sits elsewhere: only `add` sees that.
    rel = _script(repo, '''CHAIN = (
    {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/p.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/SPX-60s.db"},
)''', "late_item94.py")  # fmt: skip
    stores = lambda: {"ok": True, "dir": str(tmp_path / "vendor"), "files": ["SPX-60s.db"]}  # noqa: E731
    with pytest.raises(rq.Refused):
        sc.queue_chain(rel, path=tmp_path / "q.db", root=repo, tracked=_tracked, stores=stores,
                       results=tmp_path / "r94")  # fmt: skip
    assert {r["status"] for r in rq.rows(tmp_path / "q.db")} <= {"cancelled"}


def test_the_first_step_waits_on_a_named_prerequisite(repo, tmp_path):
    rq.add("item89", "script", {"path": _script(repo, "print(1)", "x_item89.py")}, step="study",
           path=tmp_path / "q.db", root=repo, tracked=_tracked)  # fmt: skip
    rel = _script(repo, ITEM76_LIKE)
    _queue(repo, tmp_path, rel, after="item89/study")
    plan = next(r for r in rq.rows(tmp_path / "q.db") if r["study"] == "item90" and r["step"] == "plan")
    assert plan["after"] == "item89/study"


def test_a_dry_run_queues_nothing_and_writes_no_placeholder(repo, tmp_path):
    rel = _script(repo, ITEM76_LIKE)
    out = _queue(repo, tmp_path, rel, dry_run=True)
    assert out["dry_run"] and len(out["rows"]) == 3 and out["placeholders"]
    assert rq.rows(tmp_path / "q.db") == [] and not Path(out["placeholders"][0]).exists()


@pytest.mark.parametrize(
    "chain, why",
    [
        ("CHAIN = ()", "non-empty"),
        ('CHAIN = ({"step": "a"},)', "needs step and kind"),
        ('CHAIN = ({"step": "a", "kind": "script"}, {"step": "a", "kind": "script"})', "twice"),
        ('CHAIN = ({"step": "a", "kind": "script", "task_args": {}},)', "its task is the script"),
        ('CHAIN = ({"step": "a", "kind": "fetch-oi", "args": []},)', "takes task_args"),
        ("CHAIN = tuple(range(3))", "must be a literal"),
    ],
)
def test_a_malformed_chain_is_refused_with_why(repo, chain, why):
    rel = _script(repo, chain, "m_item93.py")
    with pytest.raises(sc.BadChain, match=why):
        sc.read_chain(repo / rel)


def test_the_study_is_the_scripts_item_unless_named(repo):
    assert sc.study_of(Path("share_ladder_item76.py")) == "item76"
    assert sc.study_of(Path("reproduce_studies.py"), "reproduce") == "reproduce"
    with pytest.raises(sc.BadChain):
        sc.study_of(Path("reproduce_studies.py"))


def test_last_session_fills_the_trading_day_before_today(monkeypatch):
    chain = [{"step": "zero", "kind": "fetch-sessions", "task_args": {"to": "{last_session}"}}]
    rows = sc.plan_rows(chain, "fullset", "s.py", Path("r"), last_session="2026-11-13")
    assert rows[0]["args"]["to"] == "2026-11-13"
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from cherrypick.core import clock

    monday = datetime(2026, 11, 16, 9, 0, tzinfo=ZoneInfo("America/New_York"))
    monkeypatch.setattr(clock, "now_et", lambda: monday)
    assert sc.plan_rows(chain, "fullset", "s.py", Path("r"))[0]["args"]["to"] == "2026-11-13"


def test_a_step_name_the_queue_would_refuse_is_refused_when_the_chain_is_read():
    with pytest.raises(sc.BadChain, match="lowercase slug"):
        sc.check(({"step": "zero-SPX", "kind": "fetch-sessions"},))


def test_every_committed_chain_reads():
    """Each script's CHAIN in the queue's script folders passes the check, so a bad name fails here and
    not when someone queues it."""
    root = Path(__file__).resolve().parents[3]
    scripts = [p for d in rq.SCRIPT_DIRS for p in sorted((root / d).glob("*.py"))]
    assert scripts
    for p in scripts:
        if "CHAIN" in p.read_text(encoding="utf-8"):
            sc.read_chain(p)


def test_the_last_session_is_the_trading_day_before_the_date_given_or_today(monkeypatch):
    assert sc.previous_session(date(2026, 12, 7)) == "2026-12-04", "a Monday looks back to Friday"
    assert sc.previous_session(date(2026, 12, 8)) == "2026-12-07"
    monkeypatch.setattr(sc._clock, "now_et", lambda: datetime(2026, 12, 8, 9, 0))
    assert sc.previous_session() == "2026-12-07"


def test_a_once_step_is_a_boolean_marker_a_chain_still_queues():
    step = {"step": "probe", "kind": "fetch-chains", "task_args": {"requests": "{results}/r.json"}}
    assert sc.check([{**step, "once": True}])[0]["once"] is True
    with pytest.raises(sc.BadChain, match="once"):
        sc.check([{**step, "once": "yes"}])
    rows = sc.plan_rows([{**step, "once": True}], "item1", "scripts/x_item1.py", Path("r"))
    assert [r["step"] for r in rows] == ["probe"], "queue-chain keeps it"
    assert "once" not in rows[0], "a row carries no marker: only the refresh reads it"


def test_the_full_sets_setup_steps_are_the_ones_marked_once():
    root = Path(__file__).resolve().parents[3]
    chain = sc.read_chain(root / "packages/backtest/scripts/fetch_full_set.py")
    assert {s["step"] for s in chain if s.get("once")} == {"probe"}


@pytest.mark.parametrize(
    "body, days",
    [("x = 1\n", None), ("REREAD_DAYS = 7\n", 7), ("REREAD_DAYS = 1\n", 1), ("REREAD_DAYS = 90\n", 90)],
)
def test_reread_days_is_read_without_importing(tmp_path, body, days):
    script = tmp_path / "s.py"
    script.write_text('raise SystemExit("never imported")\n' + body, encoding="utf-8")
    assert sc.read_reread(script) == days


@pytest.mark.parametrize("value", ["0", "91", "7.0", "True", '"7"', "int('7')"])
def test_a_reread_days_out_of_range_or_not_a_whole_number_is_refused(tmp_path, value):
    script = tmp_path / "s.py"
    script.write_text(f"REREAD_DAYS = {value}\n", encoding="utf-8")
    with pytest.raises(sc.BadChain, match="REREAD_DAYS"):
        sc.read_reread(script)


SAMPLE_OK = {"module": "weeklyput", "schema": "weeklyput_put", "arm": "unhedged", "since": "2026-11-20",
             "needed": 40, "unit": "cycles"}  # fmt: skip


def test_a_sample_is_read_without_importing(tmp_path):
    script = tmp_path / "s.py"
    script.write_text(f'raise SystemExit("never imported")\nSAMPLE = {SAMPLE_OK!r}\n', encoding="utf-8")
    assert sc.read_sample(script) == SAMPLE_OK
    script.write_text("x = 1\n", encoding="utf-8")
    assert sc.read_sample(script) is None


@pytest.mark.parametrize(
    "change",
    [
        {"needed": 0},
        {"needed": True},
        {"needed": "40"},
        {"unit": "trades"},
        {"since": "20 Nov"},
        {"arm": ""},
        {"extra": 1},
    ],
)
def test_a_sample_that_is_not_well_formed_is_refused(tmp_path, change):
    script = tmp_path / "s.py"
    script.write_text(f"SAMPLE = { ({**SAMPLE_OK, **change})!r}\n", encoding="utf-8")
    with pytest.raises(sc.BadChain, match="SAMPLE"):
        sc.read_sample(script)
