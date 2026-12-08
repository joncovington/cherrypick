"""A declared study queues itself (#1766): from item `AUTO_FROM` on, a declared row with its whole card,
whose script is committed on main in this checkout and declares a CHAIN, and that has never been
queued, has its chain queued by the `research-auto-queue` job. Anything that keeps one from being
queued is said, never skipped in silence."""

from __future__ import annotations

import json

import pytest

from cherrypick.orchestrator import hypotheses as hy
from cherrypick.orchestrator import researchqueue as rq
from cherrypick.orchestrator import studyautoqueue as aq
from cherrypick.orchestrator import studychain

CARD = {"purpose": "p", "hypothesis": "h", "hope": "o", "if_pass": "a", "if_fail": "Nothing."}
N = hy.CARD_FROM
CHAIN = '''"""A study."""
CHAIN = (
    {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/path_requests.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)
'''


@pytest.fixture(autouse=True)
def no_backtest_read(monkeypatch):
    monkeypatch.setattr(rq, "backtest_stores", lambda: None)
    monkeypatch.setattr(rq, "_vendor_licence", lambda: None)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / "packages" / "backtest" / "scripts").mkdir(parents=True)
    (root / "scripts").mkdir()
    return root


def _now() -> str:
    """A pass's time: now, since an older record says nothing (`STALE`)."""
    return aq.datetime.now(rq.ET).isoformat(timespec="seconds")


def _row(n=N, **more):
    rel = f"packages/backtest/scripts/a_study_item{n}.py"
    return {"id": n, "study": f"item{n}", "title": f"Study {n}", "status": "declared", "card": CARD,
            "scripts": [rel], **more}  # fmt: skip


def _write(repo, row, body=CHAIN):
    (repo / row["scripts"][0]).write_text(body, encoding="utf-8")


def _run(repo, tmp_path, reg, on_main=lambda root, rel: None, sent=None, branch=lambda root: None):
    return aq.run(
        reg,
        path=tmp_path / "q.db",
        root=repo,
        check=on_main,
        branch=branch,
        tracked=lambda root, p: True,
        results=lambda study: tmp_path / "res" / study,
        notify=lambda level, title, msg: (sent if sent is not None else []).append((level, title, msg)),
    )


def test_a_declared_study_from_the_threshold_on_is_queued_whole_and_said(repo, tmp_path):
    row = _row()
    _write(repo, row)
    sent = []
    out = _run(repo, tmp_path, {"hypotheses": [row]}, sent=sent)
    assert out["queued"] == [{"study": f"item{N}", "steps": ["plan", "study"]}] and out["held"] == []
    assert [(r["step"], r["after"]) for r in reversed(rq.rows(tmp_path / "q.db"))] == [
        ("plan", None),
        ("study", f"item{N}/plan"),
    ]
    assert sent == [("INFO", f"Research study queued: Study {N} (item{N})", "p. 2 steps: plan, study.")]
    # Queued once: the next pass finds rows for it and leaves it be.
    again = _run(repo, tmp_path, {"hypotheses": [row]})
    assert again == {"queued": [], "held": []}


def test_what_is_never_considered(repo, tmp_path):
    rows = [
        _row(N - 1),  # declared before the threshold: the board lists it, nobody queues it
        _row(N + 1, status="passed"),
        _row(N + 2, scripts=[], forward={"min_obs": 30}),  # judged on paper: nothing to run
    ]
    for r in rows:
        if r["scripts"]:
            _write(repo, r)
    assert _run(repo, tmp_path, {"hypotheses": rows}) == {"queued": [], "held": []}
    assert rq.rows(tmp_path / "q.db") == []


def test_a_chain_someone_cancelled_stays_cancelled(repo, tmp_path):
    row = _row()
    _write(repo, row)
    rq.add(f"item{N}", "script", {"path": row["scripts"][0], "args": []}, step="old", path=tmp_path / "q.db",
           root=repo, tracked=lambda root, p: True)  # fmt: skip
    with rq.connect(tmp_path / "q.db") as conn:
        conn.execute("UPDATE tasks SET status = 'cancelled'")
    assert _run(repo, tmp_path, {"hypotheses": [row]}) == {"queued": [], "held": []}
    assert [r["status"] for r in rq.rows(tmp_path / "q.db")] == ["cancelled"]


# --------------------------------------------------------------------------- re-reads
REREAD = CHAIN + "REREAD_DAYS = 7\n"


def _done(tmp_path, repo, row, days_ago, status="done", step="study", verdict="no verdict"):
    """One finished row of the study, `days_ago` days back (ET, as the queue stamps it). A study step
    writes its result, with `verdict` for its one arm."""
    out = tmp_path / "out" / f"{step}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"verdict": {"a": verdict}}), encoding="utf-8")
    rq.add(row["study"], "script", {"path": row["scripts"][0], "args": []}, step=step, path=tmp_path / "q.db",
           root=repo, tracked=lambda root, p: True, output=str(out))  # fmt: skip
    at = (
        (aq.datetime.now(rq.ET) - aq.timedelta(days=days_ago))
        .replace(tzinfo=None)
        .isoformat(timespec="seconds")
    )
    with rq.connect(tmp_path / "q.db") as conn:
        conn.execute("UPDATE tasks SET status = ?, finished_at = ? WHERE id = (SELECT MAX(id) FROM tasks)",
                     (status, at))  # fmt: skip


def test_a_study_that_declares_a_reread_is_queued_again_once_its_last_read_is_that_old(repo, tmp_path):
    # Below the threshold on purpose: the script's REREAD_DAYS is the agreement to read it again.
    row = _row(N - 10)
    _write(repo, row, REREAD)
    _done(tmp_path, repo, row, 3)
    assert _run(repo, tmp_path, {"hypotheses": [row]}) == {"queued": [], "held": []}
    _done(tmp_path, repo, row, 8, step="plan")  # the newest finish decides, not the oldest
    assert _run(repo, tmp_path, {"hypotheses": [row]}) == {"queued": [], "held": []}
    with rq.connect(tmp_path / "q.db") as conn:
        conn.execute("UPDATE tasks SET finished_at = '2000-01-01T00:00:00'")
    sent = []
    out = _run(repo, tmp_path, {"hypotheses": [row]}, sent=sent)
    assert out == {"queued": [{"study": row["study"], "steps": ["plan", "study"], "again": True}], "held": []}
    assert sent and sent[0][1] == f"Research study read again: Study {N - 10} ({row['study']})"
    # Its rows are live now: the next pass leaves it be.
    assert _run(repo, tmp_path, {"hypotheses": [row]}) == {"queued": [], "held": []}


@pytest.mark.parametrize(
    "status, body, reg_status",
    [
        ("cancelled", REREAD, "declared"),  # someone stopped it: it stays stopped
        ("failed", REREAD, "declared"),  # an open failure is a person's
        ("done", CHAIN, "declared"),  # no REREAD_DAYS: read once
        ("done", REREAD, "passed"),  # a verdict is recorded: nothing more to read
    ],
)
def test_what_is_never_read_again(repo, tmp_path, status, body, reg_status):
    row = _row(N - 10, status=reg_status)
    _write(repo, row, body)
    _done(tmp_path, repo, row, 30, status=status)
    assert _run(repo, tmp_path, {"hypotheses": [row]}) == {"queued": [], "held": []}
    assert len(rq.rows(tmp_path / "q.db")) == 1


@pytest.mark.parametrize("verdict", ["pass", "fail"])
def test_a_reread_stops_once_its_last_read_reached_a_verdict(repo, tmp_path, verdict):
    # The rule judges every row it has: a read after a pass or a fail could move it. A person records it.
    row = _row(N - 10)
    _write(repo, row, REREAD)
    _done(tmp_path, repo, row, 30, verdict=verdict)
    assert _run(repo, tmp_path, {"hypotheses": [row]}) == {"queued": [], "held": []}
    _done(tmp_path, repo, row, 30, step="study-2", verdict="no verdict")  # the newest study step decides
    assert _run(repo, tmp_path, {"hypotheses": [row]})["queued"][0]["again"] is True


def test_a_study_never_read_is_not_started_by_its_reread(repo, tmp_path):
    row = _row(N - 10)
    _write(repo, row, REREAD)
    assert _run(repo, tmp_path, {"hypotheses": [row]}) == {"queued": [], "held": []}


def test_a_reread_waits_for_main(repo, tmp_path):
    row = _row(N - 10)
    _write(repo, row, REREAD)
    _done(tmp_path, repo, row, 30)
    out = _run(repo, tmp_path, {"hypotheses": [row]}, branch=lambda root: "off main")
    assert out == {"queued": [], "held": [], "paused": "off main"}
    out = _run(repo, tmp_path, {"hypotheses": [row]}, on_main=lambda root, rel: "changed")
    assert out["queued"] == [] and out["held"] == [{"study": row["study"], "why": "changed", "again": True}]


@pytest.mark.parametrize(
    "change, body, on_main, why",
    [
        ({"card": None}, CHAIN, None, "its card is not whole"),
        ({"card": {**CARD, "hope": ""}}, CHAIN, None, "its card is not whole"),
        ({}, None, None, "is not in this checkout"),
        ({}, '"""No chain."""\n', None, "declares no CHAIN"),
        ({}, 'CHAIN = ({"step": "s", "kind": "nope"},)\n', None, "refused"),
    ],
)
def test_what_keeps_a_study_from_queuing_itself_is_said(repo, tmp_path, change, body, on_main, why):
    row = _row(**change)
    if body is not None:
        _write(repo, row, body)
    out = _run(repo, tmp_path, {"hypotheses": [row]}, on_main=lambda root, rel: on_main)
    assert out["queued"] == [] and len(out["held"]) == 1
    assert out["held"][0]["study"] == f"item{N}" and why in out["held"][0]["why"]
    # A chain the script does not declare is the script's to fix, not a refusal by the queue.
    assert ("refused" in out["held"][0]["why"]) is (why == "refused")
    assert rq.rows(tmp_path / "q.db") == []


def test_one_study_held_does_not_hold_the_next(repo, tmp_path):
    bad, good = _row(N), _row(N + 1)
    _write(repo, bad, '"""No chain."""\n')
    _write(repo, good)
    out = _run(repo, tmp_path, {"hypotheses": [bad, good]})
    assert [q["study"] for q in out["queued"]] == [f"item{N + 1}"] and [h["study"] for h in out["held"]] == [
        f"item{N}"
    ]


def test_a_pass_records_what_it_held_for_the_watchdog(repo, tmp_path, monkeypatch):
    monkeypatch.setattr(aq, "state_path", lambda: tmp_path / "auto.json")
    row = _row()
    out = _run(repo, tmp_path, {"hypotheses": [row]})  # its script is missing
    at = _now()
    aq.save(out, at=at)
    assert json.loads((tmp_path / "auto.json").read_text(encoding="utf-8")) == {
        "at": at,
        "held": out["held"],
    }
    assert aq.held() == out["held"]
    (tmp_path / "auto.json").write_text("{oops", encoding="utf-8")
    assert aq.held() == []
    good = {"study": "item9", "why": "w"}
    rows = [good, {"study": "item8"}, {"why": "w"}, "x"]
    (tmp_path / "auto.json").write_text(json.dumps({"at": _now(), "held": rows}), encoding="utf-8")
    assert aq.held() == [good]


def test_on_main_wants_the_main_branch_and_the_file_as_committed(tmp_path):
    import subprocess

    root = tmp_path / "g"
    root.mkdir()

    def git(*a):
        subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.test")
    git("config", "user.name", "t")
    (root / "s.py").write_text("x = 1\n", encoding="utf-8")
    assert "not committed" in aq.on_main(root, "s.py")
    git("add", "s.py")
    git("commit", "-qm", "s")
    assert aq.on_main(root, "s.py") is None
    (root / "s.py").write_text("x = 2\n", encoding="utf-8")
    assert "changed in this checkout" in aq.on_main(root, "s.py")
    assert aq.on_branch(root) is None
    git("checkout", "-q", "-b", "side")
    assert aq.on_branch(root) == "the checkout is on branch side, not main"
    git("checkout", "-q", "--detach")
    assert aq.on_branch(root) == "the checkout is not on a branch"


# --------------------------------------------------------------------------- wiring
def test_the_job_runs_every_five_minutes_with_the_queue_and_can_be_switched_off():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from cherrypick.orchestrator import config as cfgmod
    from cherrypick.orchestrator import jobspec

    assert cfgmod.research_queue_settings({})["auto_queue"] == {"enabled": True, "interval_minutes": 5}
    now = datetime(2026, 12, 2, 4, 0, tzinfo=ZoneInfo("America/New_York"))
    for cfg, enabled in (
        ({}, True),
        ({"research_queue": {"auto_queue": {"enabled": False}}}, False),
        ({"research_queue": {"enabled": False}}, False),
    ):
        jobs, _ = jobspec.derive_jobs(cfg, pythonw="pythonw", launcher="run.py", now=now, pipelines=False)
        job = next(j for j in jobs if j.id == "research-auto-queue")
        assert job.enabled is enabled and job.argv[-1] == "queue-auto" and job.interval_seconds == 300


def test_the_verb_queues_saves_what_it_held_and_tells(repo, tmp_path, monkeypatch, register_rows, capsys):
    from types import SimpleNamespace

    from cherrypick import cli

    row = _row()
    register_rows([row])  # its script is not in the checkout the verb reads
    monkeypatch.setattr(aq, "on_branch", lambda root: None)
    monkeypatch.setattr(aq, "state_path", lambda: tmp_path / "auto.json")
    monkeypatch.setattr(rq, "repo_root", lambda: repo)
    monkeypatch.setattr(rq, "db_path", lambda: tmp_path / "q.db")
    sent = []
    monkeypatch.setattr(rq, "notifier", lambda cfg: lambda *a: sent.append(a))
    cli.cmd_queue_auto({}, SimpleNamespace())
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["queued"] == [] and out["held"][0]["study"] == f"item{N}"
    assert aq.held() == out["held"] and sent == []
    # Its script arrives on main: the next pass queues it and says so.
    _write(repo, row)
    monkeypatch.setattr(aq, "on_main", lambda root, rel: None)
    monkeypatch.setattr(rq, "git_tracked", lambda root, p: True)
    monkeypatch.setattr(studychain, "results_for", lambda study: tmp_path / "res" / study)
    cli.cmd_queue_auto({}, SimpleNamespace())
    out = json.loads(capsys.readouterr().out)
    assert out["queued"][0]["study"] == f"item{N}" and aq.held() == []
    assert [t for _, t, _ in sent] == [f"Research study queued: Study {N} (item{N})"]


def test_the_standing_list_names_a_study_that_could_not_queue_itself(tmp_path, monkeypatch):
    from cherrypick.orchestrator import watchdog as wd

    monkeypatch.setattr(aq, "state_path", lambda: tmp_path / "auto.json")
    aq.save({"held": [{"study": f"item{N}", "why": "its card is not whole"}]}, at=_now())
    (f,) = wd._research_queue_findings({"failed": [], "held": []})
    assert f.status == wd.WARN and f.members == (f"unqueued:item{N}",)
    assert f"item{N} not queued by itself: its card is not whole" in f.message
    aq.save({"held": []}, at=_now())
    assert wd._research_queue_findings({"failed": [], "held": []})[0].status == wd.OK


def test_the_waiting_on_line_says_why_it_was_not_queued():
    from datetime import date

    from cherrypick.orchestrator import studycard

    row = {"id": N, "study": f"item{N}", "status": "declared", "scripts": ["s.py"]}
    out = studycard.waiting_on(row, [], unqueued="its card is not whole", today=date(2027, 3, 5))
    assert out == {"on": "you", "line": "Not queued by itself: its card is not whole."}
    # Once it has rows, the queue is what it waits on.
    task = {"id": 1, "study": f"item{N}", "step": "plan", "status": "queued", "dismissed_at": None}
    assert studycard.waiting_on(row, [task], unqueued="x", today=date(2027, 3, 5))["on"] == "queue"


def test_the_board_says_why_a_study_was_not_queued(tmp_path, monkeypatch):
    row = {"id": N, "study": f"item{N}", "title": "t", "status": "declared", "scripts": ["s.py"]}
    out = hy.board({"hypotheses": [row]}, [], lambda path: (None, None), unqueued={f"item{N}": "why"})
    assert out["rows"][0]["waiting_on"]["line"] == "Not queued by itself: why."


def test_a_checkout_off_main_pauses_the_pass_once_not_per_study(repo, tmp_path, monkeypatch):
    rows = [_row(N), _row(N + 1)]
    for r in rows:
        _write(repo, r)
    out = _run(
        repo, tmp_path, {"hypotheses": rows}, branch=lambda root: "the checkout is on branch x, not main"
    )
    assert out == {"queued": [], "held": [], "paused": "the checkout is on branch x, not main"}
    assert rq.rows(tmp_path / "q.db") == []
    # Nothing due: nothing to pause.
    assert "paused" not in _run(repo, tmp_path, {"hypotheses": []}, branch=lambda root: "off main")
    from cherrypick.orchestrator import watchdog as wd

    monkeypatch.setattr(aq, "state_path", lambda: tmp_path / "auto.json")
    aq.save(out, at=_now())
    (f,) = wd._research_queue_findings({"failed": [], "held": []})
    assert f.members == ("unqueued:paused",)
    assert "declared studies are not queued by themselves: the checkout is on branch x, not main" in f.message


def test_one_study_that_breaks_the_pass_costs_only_itself(repo, tmp_path, monkeypatch):
    bad, good = _row(N), _row(N + 1)
    _write(repo, bad)
    _write(repo, good)
    real = studychain.queue_chain

    def flaky(script, **kw):
        if kw["study"] == f"item{N}":
            raise KeyError("step")
        return real(script, **kw)

    monkeypatch.setattr(studychain, "queue_chain", flaky)
    sent = []

    def notify(*a):
        sent.append(a)
        raise OSError("the webhook is down")

    out = aq.run({"hypotheses": [bad, good]}, path=tmp_path / "q.db", root=repo,
                 check=lambda root, rel: None, branch=lambda root: None, tracked=lambda root, p: True,
                 results=lambda study: tmp_path / "res" / study, notify=notify)  # fmt: skip
    assert out["held"] == [{"study": f"item{N}", "why": "its chain could not be queued: KeyError: 'step'"}]
    assert [q["study"] for q in out["queued"]] == [f"item{N + 1}"] and len(sent) == 1


def test_a_held_study_queued_since_or_an_old_record_asks_for_no_one(tmp_path, monkeypatch):
    monkeypatch.setattr(aq, "state_path", lambda: tmp_path / "auto.json")
    db = tmp_path / "q.db"
    monkeypatch.setattr(rq, "db_path", lambda: db)
    monkeypatch.setattr(rq, "build_argv", lambda *a, **k: ["x"])
    now = aq.datetime.now(rq.ET)
    aq.save({"held": [{"study": "item9", "why": "w"}, {"study": "item8", "why": "w"}]}, at=now.isoformat())
    rq.add("item9", "script", {}, step="study", path=db)
    assert aq.held() == [{"study": "item8", "why": "w"}]
    aq.save({"held": [{"study": "item8", "why": "w"}], "paused": "p"}, at=(now - aq.STALE).isoformat())
    assert aq.held() == [] and aq.paused() is None


def test_the_cutoff_is_its_own_number():
    assert aq.AUTO_FROM == 117


def test_a_study_from_the_threshold_on_is_read_again_after_its_first_read(repo, tmp_path):
    # The queue left its `no verdict` unrecorded (`researchqueue.record_verdict`), so it is still declared.
    row = _row(N)
    _write(repo, row, REREAD)
    _done(tmp_path, repo, row, 30)
    out = _run(repo, tmp_path, {"hypotheses": [row]})
    assert out == {"queued": [{"study": f"item{N}", "steps": ["plan", "study"], "again": True}], "held": []}
