"""#1597: a correction logged in a package a result rests on, after the result's stamp, marks it
stale on the studies board, as the reproduce step reads it expected."""

from __future__ import annotations

import pytest

from cherrypick.orchestrator import studyversion as sv

ENGINE = "packages/automations/src/cherrypick/automations"
CORE_LOG = "packages/core/cherrypick/core/corrections.py"


def _log(on: str) -> str:
    entry = {
        "on": on,
        "what": "no entries on a half day",
        "why": "the rule",
        "decided": "user",
        "before_read": False,
    }
    return f"REPLAY_CORRECTIONS = ({entry!r},)\n"


@pytest.fixture
def repo(tmp_path):
    core = tmp_path / "packages/core/cherrypick/core"
    core.mkdir(parents=True)
    (core / "bs.py").write_text("X = 1\n", encoding="utf-8")
    return tmp_path


def _stamp(repo, stamped_at="2026-11-21T01:18:39", depends=("packages/core/cherrypick/core/bs.py",), **extra):
    return {
        "version": 0,
        "script": "s.py",
        "commit": "abc",
        "stamped_at": stamped_at,
        "depends": sv.file_hashes(list(depends), repo),
        **extra,
    }


def test_a_package_log_sits_beside_its_modules_and_a_script_has_none():
    assert sv.package_logs(
        [
            f"{ENGINE}/driver.py",
            f"{ENGINE}/arms.py",
            "packages/core/cherrypick/core/calendar/__init__.py",
            "packages/backtest/scripts/filtered_condor_item98.py",
            "packages/orchestrator/src/cherrypick/cli.py",  # a module of no package
        ]
    ) == [f"{ENGINE}/corrections.py", CORE_LOG]


def test_an_entry_after_the_stamp_marks_it_stale_and_is_named(repo):
    (repo / CORE_LOG).write_text(_log("2026-11-27"), encoding="utf-8")
    st = sv.state(_stamp(repo), [], repo)
    assert st["stale"] is True and st["changed_files"] == []
    assert st["package_since"] == [
        {"log": CORE_LOG, "on": "2026-11-27", "what": "no entries on a half day", "before_read": False}
    ]


def test_an_entry_on_or_before_the_stamps_day_does_not(repo):
    (repo / CORE_LOG).write_text(_log("2026-11-21"), encoding="utf-8")
    st = sv.state(_stamp(repo), [], repo)
    assert st["stale"] is False and st["package_since"] == []


def test_a_reproduce_run_that_found_it_identical_since_clears_it(repo):
    (repo / CORE_LOG).write_text(_log("2026-11-27"), encoding="utf-8")
    seen = _stamp(repo, reproduced={"at": "2026-11-28T09:00:00", "commit": "def"})
    assert sv.state(seen, [], repo)["stale"] is False


def test_a_result_resting_on_no_module_of_that_package_is_not_stale(repo):
    (repo / CORE_LOG).write_text(_log("2026-11-27"), encoding="utf-8")
    st = sv.state(_stamp(repo, depends=("s.py",)), [], repo)
    assert st["stale"] is False and st["package_since"] == []


def test_a_stamp_with_no_day_or_no_root_reads_as_before(repo):
    (repo / CORE_LOG).write_text(_log("2026-11-27"), encoding="utf-8")
    assert sv.state(_stamp(repo, stamped_at=None), [], repo)["stale"] is False
    assert sv.state(_stamp(repo), [])["package_since"] == []


def test_a_malformed_package_log_is_named_not_read_as_stale(repo):
    (repo / CORE_LOG).write_text("REPLAY_CORRECTIONS = ({'on': 'x'},)\n", encoding="utf-8")
    st = sv.state(_stamp(repo), [], repo)
    assert st["stale"] is False and "corrections.py" in st["error"]


def test_stamp_day_is_the_later_of_stamped_and_reproduced():
    assert sv.stamp_day({"stamped_at": "2026-11-21T01:00:00"}) == "2026-11-21"
    assert (
        sv.stamp_day({"stamped_at": "2026-11-21T01:00", "reproduced": {"at": "2026-11-28T02:00"}})
        == "2026-11-28"
    )
    assert sv.stamp_day({"version": 0}) is None and sv.stamp_day(None) is None


def test_a_stamp_from_before_depends_reads_its_scripts_packages_now(repo):
    # An older stamp (item 72's, 2026-11-12) has no `depends`: its packages are read from its
    # script as it stands, so a correction logged since in one of them still explains its moves.
    (repo / CORE_LOG).write_text(_log("2026-11-27"), encoding="utf-8")
    (repo / "s.py").write_text("from cherrypick.core import bs\n", encoding="utf-8")
    old = {"version": 0, "script": "s.py", "commit": "abc", "stamped_at": "2026-11-21T01:18:39"}
    assert [e["log"] for e in sv.package_corrections(old, repo)] == [CORE_LOG]
    assert sv.state(old, [], repo)["stale"] is True


def test_a_stamp_from_before_depends_with_no_script_on_disk_explains_nothing(repo):
    (repo / CORE_LOG).write_text(_log("2026-11-27"), encoding="utf-8")
    old = {"version": 0, "script": "gone.py", "commit": "abc", "stamped_at": "2026-11-21T01:18:39"}
    assert sv.package_corrections(old, repo) == []
