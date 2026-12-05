"""A study is named by its title wherever it is named (#1765): the queue's rows, the standing list of
tasks that need someone, the runner's notices. A bare item number is the fallback for a study the
register does not hold."""

from __future__ import annotations

import json
from types import SimpleNamespace

from cherrypick.orchestrator import hypotheses as hy
from cherrypick.orchestrator import researchqueue as rq
from cherrypick.orchestrator import watchdog as wd

CARD = {
    "purpose": "Find out whether the rule pays.",
    "hypothesis": "h",
    "hope": "o",
    "if_pass": "p",
    "if_fail": "f",
}
ROWS = [
    {"id": 17, "study": "item17", "title": "A rule at the open", "status": "declared", "card": CARD},
    {"id": 18, "study": "item18", "title": "No card yet", "status": "declared"},
]


def _insert(db, step, status, study="item17", after=None):
    with rq.connect(db) as conn:
        cur = conn.execute(
            "INSERT INTO tasks (study, step, kind, args, after, status, created_at)"
            " VALUES (?, ?, 'script', '{}', ?, ?, '2026-10-25T10:00:00')",
            (study, step, after, status),
        )
        return cur.lastrowid


def test_names_are_read_without_writing_the_register(tmp_path, monkeypatch, register_rows):
    assert hy.names() == {}  # no register on this machine yet
    register_rows(ROWS)
    # A plan that declares a new row: `load` would import it and write; a reader of names must not.
    plan = tmp_path / "plan.md"
    plan.write_text("## H\n\n### 19. New\n\n```register-row\n{}\n```\n", encoding="utf-8")
    monkeypatch.setattr(hy, "plan_path", lambda: plan)
    before = hy.register_path().read_bytes()
    assert hy.names() == {
        "item17": {"title": "A rule at the open", "purpose": "Find out whether the rule pays."},
        "item18": {"title": "No card yet", "purpose": None},
    }
    assert hy.register_path().read_bytes() == before
    hy.register_path().write_text("{not json", encoding="utf-8")
    assert hy.names() == {}  # a register that cannot be read costs the names, never the caller


def test_a_task_is_shown_by_its_studys_title_with_its_name_beside_it():
    names = {
        "item17": {"title": "A rule at the open", "purpose": None},
        "item18": {"title": " ", "purpose": None},
    }
    assert hy.shown({"study": "item17", "step": "fetch"}, names) == "A rule at the open (item17/fetch)"
    assert hy.shown({"study": "item18", "step": "fetch"}, names) == "item18/fetch"
    assert hy.shown({"study": "gate-oracle", "step": "run"}, names) == "gate-oracle/run"


def test_the_standing_list_names_each_study(tmp_path, monkeypatch, register_rows):
    monkeypatch.setattr(rq, "build_argv", lambda *a, **k: ["x"])
    register_rows(ROWS)
    db = tmp_path / "q.db"
    a = _insert(db, "fetch", "failed")
    b = _insert(db, "study", "queued", after="item17/fetch")
    c = _insert(db, "run", "failed", study="gate-oracle")
    (f,) = wd._research_queue_findings(rq.attention(db))
    assert f"A rule at the open (item17/fetch) failed (task {a})" in f.message
    assert f"A rule at the open (item17/study) held (task {b}): item17/fetch is failed" in f.message
    assert f"gate-oracle/run failed (task {c})" in f.message


def test_queue_list_rows_carry_title_and_purpose(tmp_path, monkeypatch, register_rows, capsys):
    from cherrypick import cli

    monkeypatch.setattr(rq, "build_argv", lambda *a, **k: ["x"])
    db = tmp_path / "q.db"
    monkeypatch.setattr(rq, "db_path", lambda: db)
    register_rows(ROWS)
    _insert(db, "fetch", "done")
    _insert(db, "run", "done", study="gate-oracle")
    cli.cmd_queue_list({}, SimpleNamespace(study=None))
    tasks = {t["study"]: t for t in json.loads(capsys.readouterr().out)["tasks"]}
    assert (tasks["item17"]["title"], tasks["item17"]["purpose"]) == ("A rule at the open", CARD["purpose"])
    assert (tasks["gate-oracle"]["title"], tasks["gate-oracle"]["purpose"]) == (None, None)


def test_a_register_of_an_odd_shape_costs_the_names_never_the_caller(register_rows):
    register_rows(
        [{"id": 7, "study": "item7", "title": "Odd", "status": "declared", "card": "words"}, "not a row"]
    )
    assert hy.names() == {"item7": {"title": "Odd", "purpose": None}}
    hy.register_path().write_text('{"hypotheses": null}', encoding="utf-8")
    assert hy.names() == {}
    hy.register_path().write_text("[1, 2]", encoding="utf-8")
    assert hy.names() == {}


def test_a_purpose_opens_a_notice_as_one_sentence():
    assert hy.opening({"purpose": "Find out\n  whether it pays"}) == "Find out whether it pays. "
    assert hy.opening({"purpose": "Does it pay?"}) == "Does it pay? "
    assert hy.opening({"purpose": "  "}) == "" and hy.opening(None) == ""
