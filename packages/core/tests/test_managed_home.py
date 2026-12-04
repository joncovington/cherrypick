"""No core test writes to the real home: a script run through `main` opens a progress file, and
before the autouse `managed_home` fixture 117 of them piled up under the operator's own state."""

from __future__ import annotations

from cherrypick.core import home, progress


def test_a_test_runs_under_a_home_of_its_own(managed_home, tmp_path):
    assert home.home() == managed_home
    assert tmp_path in progress.progress_dir().parents


def test_a_reporter_writes_its_file_there(managed_home):
    with progress.Reporter("a-job"):
        pass
    assert list((managed_home / "state" / "progress").glob("a-job-*.json"))
