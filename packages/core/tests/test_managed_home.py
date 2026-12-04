"""No core test writes to the real home. These tests ask for no fixture, so they hold only while the
conftest's `managed_home` is autouse."""

from __future__ import annotations

from cherrypick.core import home, progress


def test_a_test_runs_under_a_home_of_its_own(tmp_path):
    assert tmp_path in home.home().parents


def test_a_reporter_writes_its_file_under_it(tmp_path):
    with progress.Reporter("a-job"):
        pass
    assert list((home.home() / "state" / "progress").glob("a-job-*.json"))
    assert tmp_path in progress.progress_dir().parents
