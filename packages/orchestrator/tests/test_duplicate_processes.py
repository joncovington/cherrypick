"""The duplicate-process check: every other guard, checked against the OS process list (2026-10-01)."""

from __future__ import annotations

from cherrypick.orchestrator import watchdog as wd

SIGS = {
    "flies-paper": wd._norm_cmd("-m cherrypick.flies.paper_loop --interval 15"),
    "flies-live": wd._norm_cmd("-m cherrypick.flies.live_loop --once --live"),
    "status-digest": wd._norm_cmd("C:\\repo\\run.py notify-status"),
    "console": wd._norm_cmd("C:\\repo\\packages\\console\\run.py dashboard --serve"),
}


def _p(pid, cmd, ppid=1):
    return {"pid": pid, "ppid": ppid, "cmd": cmd}


def test_two_copies_of_a_job_are_found():
    procs = [
        _p(10, '"C:\\Py\\pythonw.exe" -m cherrypick.flies.paper_loop --interval 15'),
        _p(11, "python -m cherrypick.flies.paper_loop --interval 15"),  # a manual launch beside it
    ]
    assert wd._duplicate_groups(procs, SIGS) == {"flies-paper": [10, 11]}


def test_one_copy_is_not_a_duplicate():
    assert wd._duplicate_groups([_p(10, "pythonw -m cherrypick.flies.paper_loop --interval 15")], SIGS) == {}


def test_a_launcher_and_its_child_are_one_instance():
    procs = [
        _p(20, '"pythonw.exe" C:\\repo\\packages\\console\\run.py dashboard --serve'),
        _p(21, '"pythonw.exe" C:\\repo\\packages\\console\\run.py dashboard --serve', ppid=20),
    ]
    assert wd._duplicate_groups(procs, SIGS) == {}


def test_a_longer_command_is_a_different_job():
    """`notify-status --close` is the close card, not a second hourly digest."""
    procs = [
        _p(30, "pythonw C:\\repo\\run.py notify-status"),
        _p(31, "pythonw C:\\repo\\run.py notify-status --close"),
    ]
    assert wd._duplicate_groups(procs, SIGS) == {}


class Spec:
    """The three fields the check reads from a derived job."""

    def __init__(self, id, argv, enabled=True):
        self.id, self.argv, self.enabled = id, argv, enabled


def test_a_duplicate_live_loop_is_critical(monkeypatch):
    monkeypatch.setattr(
        wd,
        "_list_processes",
        lambda: [
            _p(40, "pythonw -m cherrypick.flies.live_loop --once --live"),
            _p(41, "python -m cherrypick.flies.live_loop --once --live"),
        ],
    )
    monkeypatch.setattr(
        wd.jobspec,
        "derive_jobs",
        lambda *a, **k: (
            [Spec("flies-live", ["pythonw", "-m", "cherrypick.flies.live_loop", "--once", "--live"])],
            {},
        ),
    )
    [finding] = wd._check_duplicate_processes({})
    assert finding.status == wd.CRITICAL and "40, 41" in finding.message


LANE = "C:\\repo\\run.py queue-run --lane local"
SLOTS = {"research-queue-local": wd._norm_cmd(LANE), "research-queue-local-2": wd._norm_cmd(LANE)}


def test_two_slots_on_one_command_line_are_not_duplicates():
    # The local lane runs `local_slots` jobs on the same argv, one process each.
    procs = [_p(50, f"pythonw {LANE}"), _p(51, f"pythonw {LANE}")]
    assert wd._duplicate_groups(procs, SLOTS) == {}


def test_more_processes_than_slots_is_a_duplicate():
    procs = [_p(50, f"pythonw {LANE}"), _p(51, f"pythonw {LANE}"), _p(52, f"python {LANE}")]
    assert wd._duplicate_groups(procs, SLOTS) == {"research-queue-local": [50, 51, 52]}


LANE_ARGV = ["pythonw", "C:\\repo\\run.py", "queue-run", "--lane", "local"]


def _lane_check(monkeypatch, procs, enabled=True):
    monkeypatch.setattr(wd, "_list_processes", lambda: procs)
    slots = [
        Spec("research-queue-local", LANE_ARGV, enabled),
        Spec("research-queue-local-2", LANE_ARGV, enabled),
    ]
    monkeypatch.setattr(wd.jobspec, "derive_jobs", lambda *a, **k: (slots, {}))
    return wd._check_duplicate_processes({})


def test_a_shared_command_line_is_one_finding_naming_its_slots(monkeypatch):
    three = [_p(50, f"pythonw {LANE}"), _p(51, f"pythonw {LANE}"), _p(52, f"python {LANE}")]
    [finding] = _lane_check(monkeypatch, three)
    assert finding.key == "duplicates.research-queue-local" and finding.status == wd.WARN
    assert "3 times for 2 slot(s)" in finding.title and "research-queue-local-2" in finding.message
    assert "restart" not in finding.message  # a restart would leave one where two are meant to run


def test_slots_switched_off_expect_one_process_not_two(monkeypatch):
    # With the queue off nothing should run; two strays are not excused as "the two slots".
    two = [_p(50, f"pythonw {LANE}"), _p(51, f"python {LANE}")]
    [finding] = _lane_check(monkeypatch, two, enabled=False)
    assert finding.key == "duplicates.research-queue-local"
    [ok] = _lane_check(monkeypatch, two, enabled=True)
    assert ok.key == "duplicates" and ok.status == wd.OK


def test_cannot_say_is_no_finding(monkeypatch):
    monkeypatch.setattr(wd, "_list_processes", lambda: None)
    assert wd._check_duplicate_processes({}) == []
