"""What a study is waiting on, in one line (#1765): the queue, forward data, a code change, a person,
or nothing. And the results that await a decision: a consequence named and nothing recorded."""

from __future__ import annotations

from datetime import date

import pytest

from cherrypick.orchestrator import studycard as sc

# Well away from any day the suite runs on, so a `today` that is not passed down shows.
TODAY = date(2027, 3, 5)


def _row(status="declared", **more) -> dict:
    return {"id": 7, "study": "item7", "title": "A rule", "status": status, "scripts": ["s.py"], **more}


def _task(tid, step, status, **more) -> dict:
    return {"id": tid, "study": "item7", "step": step, "status": status, "dismissed_at": None, **more}


def _fwd(n, state="collecting", **more) -> dict:
    return {"arm": "a", "n": n, "min_obs": 30, "state": state, "since": "2027-02-03", **more}


def _on(row, tasks=(), **kw):
    out = sc.waiting_on(row, list(tasks), today=TODAY, **kw)
    assert set(out) == {"on", "line"} and out["on"] in sc.ON and out["line"].endswith(".")
    return out["on"], out["line"]


def test_a_row_that_will_never_run_waits_on_nothing():
    assert _on(_row("retired"))[0] == "nothing"
    assert _on(_row("observation"))[0] == "nothing"


def test_an_open_failure_comes_before_anything_else_and_names_its_task():
    tasks = [_task(3, "fetch", "failed"), _task(4, "study", "queued")]
    on, line = _on(_row(), tasks)
    assert on == "you" and "fetch" in line and "task 3" in line
    # Run again and finished, or set aside: the failure asks for no one, and the queue is what is left.
    assert _on(_row(), [*tasks, _task(5, "fetch", "done")])[0] == "queue"
    assert (
        _on(_row(), [_task(3, "fetch", "failed", dismissed_at="2026-12-01"), _task(4, "study", "queued")])[0]
        == "queue"
    )


def test_a_live_row_waits_on_the_queue_and_says_which_step():
    tasks = [_task(1, "fetch", "done"), _task(2, "design", "running"), _task(3, "study", "queued")]
    on, line = _on(_row(), tasks)
    assert on == "queue" and line == "Running: design; 1 more queued."
    on, line = _on(_row(), [_task(2, "design", "queued"), _task(3, "study", "queued")])
    assert on == "queue" and line == "Queued: design; 1 more queued."
    assert _on(_row(), [_task(3, "study", "queued")])[1] == "Queued: study."


def test_a_declared_study_says_what_is_missing():
    assert _on(_row(), written=True) == ("you", "Its result is written: record the verdict.")
    assert _on(_row(), has_script=False) == ("code", "Its script is not in this checkout yet.")
    assert _on(_row()) == ("you", "Declared and not queued: queue its chain.")
    # A cancelled row never ran: the study is as unqueued as before.
    assert _on(_row(), [_task(1, "fetch", "cancelled")])[1] == "Declared and not queued: queue its chain."
    on, line = _on(_row(), [_task(1, "study", "done")])
    assert on == "you" and "no result" in line


def test_a_forward_only_study_waits_for_paper_and_is_not_missing_a_script():
    row = _row(scripts=[], forward={"min_obs": 30})
    # No script and nothing queued is how such a study is meant to look.
    on, line = _on(row, has_script=False, forward=[_fwd(12)])
    assert on == "forward" and line == "Paper sessions: 12 of 30, about 2027-04-19."
    # Too few to tell the pace: the count alone.
    assert _on(row, forward=[_fwd(2)])[1] == "Paper sessions: 2 of 30."
    assert _on(row, forward=[]) == ("forward", "Paper sessions: none read yet.")
    # Several arms: the study waits for the one furthest behind.
    assert "3 of 30" in _on(row, forward=[_fwd(20), _fwd(3)])[1]
    on, line = _on(row, forward=[_fwd(31, "confirm")])
    assert on == "you" and "confirm" in line and "record the verdict" in line
    on, line = _on(row, forward=[_fwd(31, why="the backtest reference cannot be read here")])
    assert on == "you" and "cannot be read" in line


def test_the_pace_is_read_from_five_sessions_on_and_rounds_up():
    row = _row(scripts=[], forward={"min_obs": 30})
    # 23 more at 30 days for 7 is 98.6 days: the 99th day, never the 98th.
    assert _on(row, forward=[_fwd(7)])[1] == "Paper sessions: 7 of 30, about 2027-06-12."
    assert ", about " in _on(row, forward=[_fwd(5)])[1] and ", about " not in _on(row, forward=[_fwd(4)])[1]
    # Counted from today: no days to read a pace from.
    assert _on(row, forward=[_fwd(12, since=str(TODAY))])[1] == "Paper sessions: 12 of 30."
    # Furthest behind is by share of its own count, not by the count.
    assert "12 of 40" in _on(row, forward=[_fwd(10, min_obs=20), _fwd(12, min_obs=40)])[1]
    # The count reached and still collecting: the check itself cannot be read.
    assert _on(row, forward=[_fwd(30, why="no reference")]) == (
        "you",
        "Its forward check cannot be read: no reference.",
    )


def test_the_order_of_what_a_declared_study_waits_on():
    forward_only = _row(scripts=[], forward={"min_obs": 30})
    assert (
        _on(forward_only, written=True, forward=[_fwd(3)])[1] == "Its result is written: record the verdict."
    )
    assert _on(_row(), [_task(1, "study", "queued")], written=True)[0] == "queue"
    # A step that failed twice is one job: the newest failure is the row to retry.
    twice = [_task(3, "fetch", "failed"), _task(6, "fetch", "failed")]
    assert "task 6" in _on(_row(), twice)[1]
    # What is running leads, whichever row is older.
    assert _on(_row(), [_task(2, "study", "queued"), _task(5, "fetch", "running")])[1] == (
        "Running: fetch; 1 more queued."
    )


def test_forward_checks_that_were_not_read_or_are_unsound_say_so():
    row = _row(scripts=[], forward={"min_obs": 30})
    # None is "not read here", which is not the same as read and empty.
    assert _on(row, forward=None) == ("forward", "Paper sessions: not read here.")
    assert _on(_row("passed"), forward=None) == ("you", "It passed: decide what to do and record it.")
    bad = {"study": "item7", "state": "invalid", "problems": ["min_obs is a whole number"]}
    for r in (row, _row("passed")):
        assert _on(r, forward=[bad, _fwd(3)]) == (
            "you",
            "Its forward block is unsound: min_obs is a whole number.",
        )


def test_a_verdict_waits_on_its_forward_check_then_on_a_decision():
    row = _row("passed", outcome="it paid")
    assert _on(row, forward=[_fwd(12)]) == (
        "forward",
        "Confirming on paper: 12 of 30 sessions, about 2027-04-19.",
    )
    on, line = _on(row, forward=[_fwd(40, "kill")])
    assert on == "you" and "kill" in line
    assert "drift" in _on(row, forward=[_fwd(40, "drift")])[1]
    # Only a pass has a paper arm to hold against its backtest.
    closed = _row("failed", card={"if_fail": "Nothing changes."})
    assert _on(closed, forward=[_fwd(40, "drift")]) == ("nothing", "Closed: no consequence is named.")
    assert "kill" in _on(row, forward=[_fwd(40, "drift"), _fwd(40, "kill"), _fwd(40, "confirm")])[1]
    assert _on(row, forward=[_fwd(40, "confirm")]) == ("you", "It passed: decide what to do and record it.")
    assert _on(row) == ("you", "It passed: decide what to do and record it.")


def test_a_recorded_action_closes_the_line():
    link = "https://example.test/pr/1"
    assert _on(_row("passed", acted={"state": "done", "link": link})) == ("nothing", f"Done: {link}.")
    assert _on(_row("passed", acted={"state": "declined", "note": "too thin"})) == (
        "nothing",
        "Declined: too thin.",
    )
    assert _on(_row("passed", acted={"state": "done", "link": link, "note": "n"}))[1] == f"Done: {link}."
    on, line = _on(_row("passed", acted={"state": "proposed", "link": link}))
    assert on == "you" and line == f"Proposed, not yet done: {link}."
    # A kill on paper after the action still closes on the action: the scorecard carries the kill.
    assert (
        _on(_row("passed", acted={"state": "done", "link": link}), forward=[_fwd(40, "kill")])[0] == "nothing"
    )


@pytest.mark.parametrize(
    "status, card, awaits",
    [
        ("failed", None, False),
        ("failed", {"if_fail": "The arm is switched off."}, True),
        ("failed", {"if_fail": "Nothing changes."}, False),
        ("failed", {"if_fail": " nothing: the idea is dropped"}, False),
        ("no_verdict", {"if_fail": "The arm is switched off.", "if_pass": "It is offered."}, False),
        ("passed", None, True),
        ("passed", {"if_pass": "Nothing changes."}, True),
    ],
)
def test_a_result_awaits_a_decision_when_it_names_a_consequence(status, card, awaits):
    row = _row(status, **({"card": card} if card else {}))
    assert (_on(row)[0] == "you") is awaits
    assert bool(sc.awaiting_decision({"hypotheses": [row]})) is awaits


def test_the_awaiting_list_puts_passes_first_and_drops_what_was_acted_on():
    card = {"if_pass": "The arm is offered for paper.", "if_fail": "The arm is switched off."}
    rows = [
        {**_row("failed", card=card), "id": 9, "study": "item9"},
        {**_row("passed", card=card), "id": 3, "study": "item3"},
        {**_row("passed"), "id": 5, "study": "item5"},
        {**_row("passed", acted={"state": "done", "link": "x"}), "id": 6, "study": "item6"},
        {**_row("passed", acted={"state": "proposed", "link": "x"}), "id": 8, "study": "item8"},
        {**_row("declared"), "id": 10, "study": "item10"},
    ]
    out = sc.awaiting_decision({"hypotheses": rows})
    assert [(r["id"], r["status"]) for r in out] == [(5, "passed"), (3, "passed"), (9, "failed")]
    assert out[0] == {"id": 5, "study": "item5", "title": "A rule", "status": "passed", "consequence": None}
    assert (
        out[1]["consequence"] == "The arm is offered for paper." and out[2]["consequence"] == card["if_fail"]
    )


# --------------------------------------------------------------------------- on the board
def test_the_board_carries_each_rows_card_action_and_waiting_line():
    from cherrypick.orchestrator import hypotheses as hy

    card = {
        "purpose": "p",
        "hypothesis": "h",
        "hope": "o",
        "if_pass": "It is offered.",
        "if_fail": "Nothing.",
    }
    reg = {
        "hypotheses": [
            {**_row("passed", card=card), "id": 3, "study": "item3"},
            {**_row("declared", scripts=[], forward={"min_obs": 30}), "id": 4, "study": "item4"},
            {**_row("declared"), "id": 5, "study": "item5"},
            {**_row("declared"), "id": 6, "study": "item6"},
            {
                **_row("failed", card=card, acted={"state": "declined", "note": "n"}),
                "id": 8,
                "study": "item8",
            },
        ]
    }
    queue = [{**_task(11, "study", "running"), "study": "item5", "kind": "script"}]
    forward = [{**_fwd(12), "study": "item4"}, {**_fwd(40, "confirm"), "study": "item3"}]
    out = hy.board(
        reg,
        queue,
        lambda path: (None, None),
        forward=forward,
        has_script=lambda row: row["id"] != 6,
        today=TODAY,
    )
    by = {r["id"]: r for r in out["rows"]}
    assert by[3]["card"] == card and by[3]["acted"] is None and by[8]["acted"]["state"] == "declined"
    assert {i: by[i]["waiting_on"]["on"] for i in by} == {
        3: "you",
        4: "forward",
        5: "queue",
        6: "code",
        8: "nothing",
    }
    assert by[4]["waiting_on"]["line"] == "Paper sessions: 12 of 30, about 2027-04-19."
    assert [r["id"] for r in out["awaiting_decision"]] == [3]


def test_the_board_reads_a_written_result_as_a_verdict_to_record():
    from cherrypick.orchestrator import hypotheses as hy

    reg = {"hypotheses": [{**_row("declared", results=["{home}/r.json"])}]}
    out = hy.board(reg, [], lambda path: ({"verdict": "pass"}, "2026-12-01T10:00:00"), today=TODAY)
    assert out["rows"][0]["waiting_on"] == {"on": "you", "line": "Its result is written: record the verdict."}
    # A file with no verdict word in it (a step's working file) is not a result to record.
    out = hy.board(reg, [], lambda path: ({"rows": 3}, "2026-12-01T10:00:00"), today=TODAY)
    assert out["rows"][0]["waiting_on"]["line"] == "Declared and not queued: queue its chain."


def test_a_forward_check_says_since_when_it_counts():
    from cherrypick.orchestrator import forwardcheck

    spec = {"module": "m", "schema": "s", "arm": "a", "measure": "session_sum", "field": "net"}
    spec |= {"since": "2026-11-05", "min_obs": 30, "reference": None, "kill_z": -2.0, "drift_z": -1.0}
    out = forwardcheck.check({"id": 4, "study": "item4", "forward": spec}, [], lambda p: None)
    assert out["since"] == "2026-11-05" and out["n"] == 0


def test_a_board_given_no_forward_checks_says_they_were_not_read():
    from cherrypick.orchestrator import hypotheses as hy

    reg = {"hypotheses": [_row(scripts=[], forward={"min_obs": 30})]}
    out = hy.board(reg, [], lambda path: (None, None), today=TODAY)
    assert out["rows"][0]["waiting_on"]["line"] == "Paper sessions: not read here."
    out = hy.board(reg, [], lambda path: (None, None), forward=[], today=TODAY)
    assert out["rows"][0]["waiting_on"]["line"] == "Paper sessions: none read yet."


def test_a_script_with_no_chain_is_not_asked_to_be_queued():
    # Item 69's tracker: a script run by hand at its declared sample, with no CHAIN to queue.
    assert _on(_row(), has_chain=False) == (
        "forward",
        "Its script queues no chain: run it by hand once its declared sample is in.",
    )
    # Once it has run, what follows is read as for any study.
    assert _on(_row(), [_task(1, "track", "running")], has_chain=False)[0] == "queue"


def test_a_study_read_again_waits_for_its_next_read_not_for_a_person():
    on, line = _on(_row(), [_task(1, "study", "done")], reread=7)
    assert (on, line) == ("forward", "Read again every 7 days until its sample is in.")
    # Never read: its first read is still someone's (or the auto-queue's).
    assert _on(_row(), reread=7) == ("you", "Declared and not queued: queue its chain.")
    # A failure still comes first.
    assert _on(_row(), [_task(1, "study", "failed")], reread=7)[0] == "you"


def test_the_board_reads_a_no_verdict_from_a_study_read_again_as_not_yet():
    from cherrypick.orchestrator import hypotheses as hy

    reg = {"hypotheses": [{**_row("declared", results=["{home}/r.json"])}]}
    read = lambda path: ({"verdict": {"a": "no verdict"}}, "2026-12-01T10:00:00")  # noqa: E731
    done = [_task(1, "study", "done")]
    out = hy.board(reg, done, read, today=TODAY, chain_of=lambda row: (True, 7))
    assert out["rows"][0]["waiting_on"] == {
        "on": "forward",
        "line": "Read again every 7 days until its sample is in.",
    }
    # Read once only, the same file is a verdict to record; and a real word is one either way.
    assert hy.board(reg, done, read, today=TODAY)["rows"][0]["waiting_on"]["on"] == "you"
    passed = lambda path: ({"verdict": {"a": "pass"}}, "2026-12-01T10:00:00")  # noqa: E731
    out = hy.board(reg, done, passed, today=TODAY, chain_of=lambda row: (True, 7))
    assert out["rows"][0]["waiting_on"]["line"] == "Its result is written: record the verdict."


def test_a_script_with_no_chain_counts_its_declared_sample():
    sample = {"n": 2, "needed": 40, "unit": "cycles"}
    assert _on(_row(), has_chain=False, sample=sample) == (
        "forward",
        "Paper cycles: 2 of 40; then its script is run by hand.",
    )
    # Its sample is in: a person runs the script and records what it says.
    on, line = _on(_row(), has_chain=False, sample={**sample, "n": 40})
    assert (on, line) == ("you", "Paper cycles: 40 of 40: run its script and record the verdict.")


def test_the_sample_is_counted_in_sessions_from_since_for_its_arm_only():
    from cherrypick.orchestrator import forwardcheck as fc

    spec = {"arm": "unhedged", "since": "2026-11-20", "needed": 40, "unit": "cycles"}
    trades = [
        {"arm": "unhedged", "session": "2026-11-13"},  # before since
        {"arm": "unhedged", "session": "2026-11-27"},
        {"arm": "unhedged", "session": "2026-11-27"},  # the same cycle, another name
        {"arm": "spread-long3", "session": "2026-12-04"},  # another arm
        {"arm": "unhedged", "session": "2026-12-04"},
    ]
    assert fc.sample_count(trades, spec) == {"n": 2, "needed": 40, "unit": "cycles"}


def test_the_board_passes_a_rows_sample_to_its_line():
    from cherrypick.orchestrator import hypotheses as hy

    reg = {"hypotheses": [_row("declared")]}
    out = hy.board(
        reg,
        [],
        lambda path: (None, None),
        today=TODAY,
        chain_of=lambda row: (False, None),
        sample_of=lambda row: {"n": 2, "needed": 40, "unit": "cycles"},
    )
    assert out["rows"][0]["waiting_on"]["line"] == "Paper cycles: 2 of 40; then its script is run by hand."
