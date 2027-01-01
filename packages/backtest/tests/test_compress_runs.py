"""Compressing finished runs in place: which runs and files are taken, and that nothing else changes."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys

import pytest

from cherrypick.backtest import __main__ as cli
from cherrypick.backtest import compressruns, paths


def _run(run_id: str, *, report: bool = True, days=("2026-12-01", "2026-12-02"), age_h: float = 48):
    folder = paths.results_dir() / "runs" / run_id
    folder.mkdir(parents=True)
    for day in days:
        conn = sqlite3.connect(folder / f"{day}.db")
        conn.execute("CREATE TABLE t (note TEXT)")
        conn.executemany("INSERT INTO t VALUES (?)", [("the same words again",)] * 20_000)
        conn.commit()
        conn.close()
        (folder / f"{day}.ok.json").write_text("{}", encoding="utf-8")
    then = compressruns.time.time() - age_h * 3600
    for f in folder.iterdir():
        os.utime(f, (then, then))
    if report:
        folder.with_name(f"{run_id}.json").write_text("{}", encoding="utf-8")
    return folder


def _pending(run_id: str) -> None:
    p = paths.results_dir() / "runs" / "pending" / "spec-1.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"run_id": run_id, "pid": 1}), encoding="utf-8")


class Disk:
    """A stand-in for the filesystem's compression: remembers what it was asked to compress."""

    def __init__(self, monkeypatch, damage=None):
        self.done: set[str] = set()
        self.damage = damage
        monkeypatch.setattr(compressruns, "supported", lambda: True)
        monkeypatch.setattr(compressruns, "compress_files", self.compress)
        monkeypatch.setattr(compressruns, "on_disk", self.on_disk)

    def compress(self, files):
        for f in files:
            if self.damage:
                self.damage(f)
            self.done.add(str(f))

    def on_disk(self, f):
        return f.stat().st_size // (8 if str(f) in self.done else 1)

    def names(self):
        return sorted(os.path.relpath(p, paths.results_dir() / "runs").replace("\\", "/") for p in self.done)


def test_the_default_is_a_dry_run(monkeypatch):
    disk = Disk(monkeypatch)
    _run("r1")
    report = compressruns.run()
    assert report["ok"] and report["dry_run"] and report["files"] == 2 and not disk.done


def test_apply_takes_a_finished_runs_ledgers_and_only_those(monkeypatch):
    disk = Disk(monkeypatch)
    _run("r1")
    report = compressruns.run(apply=True)
    assert disk.names() == ["r1/2026-12-01.db", "r1/2026-12-02.db"]
    assert report["ok"] and report["compressed"] == 2
    assert report["bytes_after"] * 7 < report["bytes_before"]


def test_a_second_pass_finds_nothing_to_do(monkeypatch):
    Disk(monkeypatch)
    _run("r1")
    compressruns.run(apply=True)
    again = compressruns.run(apply=True)
    assert again["files"] == 0 and again["already"] == 2


def test_a_run_without_its_report_is_left_alone(monkeypatch):
    disk = Disk(monkeypatch)
    _run("r1", report=False)
    report = compressruns.run(apply=True)
    assert not disk.done and report["skipped"] == [{"run": "r1", "why": "no report"}]


def test_unfinished_takes_it_once_it_has_been_idle_a_day(monkeypatch):
    disk = Disk(monkeypatch)
    _run("old", report=False, age_h=30)
    _run("new", report=False, age_h=2)
    report = compressruns.run(apply=True, unfinished=True)
    assert {n.split("/")[0] for n in disk.names()} == {"old"}
    assert report["skipped"] == [{"run": "new", "why": "written in the last 24 hours"}]


@pytest.mark.parametrize("report", [True, False])
def test_a_run_a_pending_file_names_is_never_taken(monkeypatch, report):
    disk = Disk(monkeypatch)
    _run("r1", report=report)
    _pending("r1")
    out = compressruns.run(apply=True, unfinished=True)
    assert not disk.done and out["skipped"] == [{"run": "r1", "why": "a pending file names it"}]


def test_an_unreadable_pending_file_stops_everything(monkeypatch):
    disk = Disk(monkeypatch)
    _run("r1")
    _pending("r1")
    (paths.results_dir() / "runs" / "pending" / "spec-1.json").write_text("{", encoding="utf-8")
    out = compressruns.run(apply=True)
    assert out["ok"] is False and "spec-1.json" in out["error"] and not disk.done


def test_a_ledger_with_unmerged_writes_is_left(monkeypatch):
    disk = Disk(monkeypatch)
    folder = _run("r1")
    (folder / "2026-12-01.db-wal").write_bytes(b"x")
    (folder / "2026-12-02.db-wal").write_bytes(b"")
    report = compressruns.run(apply=True)
    assert disk.names() == ["r1/2026-12-02.db"] and report["unmerged"] == 1


def test_named_runs_only(monkeypatch):
    disk = Disk(monkeypatch)
    _run("r1")
    _run("r2")
    compressruns.run(apply=True, only=["r2"])
    assert {n.split("/")[0] for n in disk.names()} == {"r2"}


def test_a_name_that_is_no_run_is_an_error(monkeypatch):
    Disk(monkeypatch)
    _run("r1")
    for bad in ("nope", "../r1", "pending"):
        out = compressruns.run(apply=True, only=[bad])
        assert out["ok"] is False and bad in out["error"]


def test_a_changed_byte_stops_the_pass(monkeypatch):
    def damage(f):
        st = f.stat()
        f.write_bytes(f.read_bytes()[:-1] + b"?")
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))

    disk = Disk(monkeypatch, damage=damage)
    _run("r1")
    _run("r2")
    out = compressruns.run(apply=True, verify=True)
    assert out["ok"] is False and out["changed"]
    assert {n.split("/")[0] for n in disk.names()} == {"r1"}, "the next run is not touched"


def test_a_moved_modified_time_is_caught_without_verify(monkeypatch):
    Disk(monkeypatch, damage=lambda f: os.utime(f, (1, 1)))
    _run("r1")
    out = compressruns.run(apply=True)
    assert out["ok"] is False and len(out["changed"]) == 2


def test_a_file_that_did_not_shrink_is_reported(monkeypatch):
    Disk(monkeypatch)
    monkeypatch.setattr(compressruns, "compress_files", lambda files: None)
    _run("r1")
    out = compressruns.run(apply=True)
    assert out["compressed"] == 0 and out["not_compressed"] == 2 and out["ok"] is False


def test_a_stalled_compact_ends_the_pass_and_says_so(monkeypatch):
    Disk(monkeypatch)
    _run("r1")
    _run("r2")
    calls = []

    def stall(files):
        calls.append(files)
        raise compressruns.subprocess.TimeoutExpired("compact", 1)

    monkeypatch.setattr(compressruns, "compress_files", stall)
    out = compressruns.run(apply=True)
    assert out["ok"] is False and "r1" in out["error"] and len(calls) == 1


def test_an_unsupported_system_says_so_and_touches_nothing(monkeypatch):
    disk = Disk(monkeypatch)
    monkeypatch.setattr(compressruns, "supported", lambda: False)
    _run("r1")
    out = compressruns.run(apply=True)
    assert out["ok"] is False and "not supported" in out["error"] and not disk.done


def test_the_command_is_a_dry_run_unless_told(monkeypatch, capsys):
    disk = Disk(monkeypatch)
    _run("r1")
    assert cli.main(["compress-runs"]) == 0
    assert json.loads(capsys.readouterr().out)["dry_run"] is True and not disk.done
    assert cli.main(["compress-runs", "--run", "r1", "--apply", "--verify"]) == 0
    assert json.loads(capsys.readouterr().out)["compressed"] == 2


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own file compression")
def test_windows_compresses_a_ledger_in_place_and_it_reads_the_same():
    folder = _run("r1")
    db = folder / "2026-12-01.db"
    before, stamp = hashlib.sha256(db.read_bytes()).hexdigest(), db.stat().st_mtime_ns
    if not compressruns.supported():
        pytest.skip("the temp folder's filesystem has no such compression")
    out = compressruns.run(apply=True, verify=True)
    assert out["ok"] and out["compressed"] == 2, out
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before and db.stat().st_mtime_ns == stamp
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    assert conn.execute("PRAGMA quick_check").fetchone() == ("ok",)
    conn.close()
