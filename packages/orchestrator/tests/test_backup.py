"""The nightly backup: what it holds, that a live ledger copies consistently, that only the latest is
kept, that a bad night never replaces a good one, and that restore can never touch the live home."""

from __future__ import annotations

import json
import os
import sqlite3
import time
import zipfile
from pathlib import Path

import pytest

from cherrypick.orchestrator import backup, doctor


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    monkeypatch.setenv("CHERRYPICK_HOME", str(h))
    (h / "config").mkdir(parents=True)
    (h / "config" / "meic.json").write_text('{"x": 1}', encoding="utf-8")
    (h / "config" / "meic.json.bak-20260901").write_text("old", encoding="utf-8")
    (h / "state").mkdir()
    (h / "state" / "halt-live.flag").write_text("", encoding="utf-8")
    # data/earnings is a Dolt server root AND the module's home: its ledger sits beside .dolt/.
    earn = h / "data" / "earnings"
    (earn / ".dolt" / "noms").mkdir(parents=True)
    (earn / ".dolt" / "noms" / "chunk").write_bytes(b"x" * 1000)
    (earn / "stocks" / ".dolt").mkdir(parents=True)
    _ledger(earn / "paper_trades.db", rows=3)
    (h / "data" / "marketdata").mkdir(parents=True)
    _ledger(h / "data" / "marketdata" / "stream_cache.db", rows=1)
    (h / "data" / "market-report" / "browser-profile").mkdir(parents=True)
    (h / "data" / "market-report" / "browser-profile" / "Cookies").write_text("secret", encoding="utf-8")
    (h / "logs").mkdir()
    (h / "logs" / "x.log").write_text("log", encoding="utf-8")
    return h


def _ledger(path: Path, rows: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE t (i INTEGER)")
    con.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(rows)])
    con.commit()
    con.close()


CFG: dict = {}


def test_it_holds_the_ledgers_beside_a_dolt_store_and_nothing_regenerable_or_secret(home):
    files, skipped = backup.collect(home)
    rel = {f.relative_to(home).as_posix() for f in files}
    assert "data/earnings/paper_trades.db" in rel, "the earnings ledger sits beside .dolt/ and must be kept"
    assert {"config/meic.json", "state/halt-live.flag"} <= rel
    assert not any(r.startswith(("data/earnings/.dolt", "data/earnings/stocks/.dolt")) for r in rel)
    assert "data/marketdata/stream_cache.db" not in rel
    assert not any("browser-profile" in r or r.startswith("logs/") or ".bak" in r for r in rel)
    assert skipped["dolt_store"] == 2


def test_licensed_vendor_data_is_never_backed_up_but_results_beside_it_are(home):
    """The backtest store's vendor data must be purgeable within the licence window; a backup copy
    would outlive the purge. Its derived results are ours and are kept."""
    vendor = home / "data" / "backtest" / "vendor" / "thetadata"
    vendor.mkdir(parents=True)
    (vendor / backup.LICENSED_MARKER).write_text("licensed", encoding="utf-8")
    _ledger(vendor / "SPX-2026-10.db", rows=1)
    _ledger(home / "data" / "backtest" / "results" / "backtest.db", rows=1)
    files, skipped = backup.collect(home)
    rel = {f.relative_to(home).as_posix() for f in files}
    assert not any(r.startswith("data/backtest/vendor/thetadata") for r in rel)
    assert "data/backtest/results/backtest.db" in rel
    assert skipped["licensed_vendor"] == 1
    # The same directory without its marker is ordinary data: the skip is the marker, nothing else.
    (vendor / backup.LICENSED_MARKER).unlink()
    files, _ = backup.collect(home)
    assert "data/backtest/vendor/thetadata/SPX-2026-10.db" in {f.relative_to(home).as_posix() for f in files}


def test_a_browser_profile_is_never_backed_up_whatever_its_folder_is_called(home):
    """A Chromium profile holds a login, and an open browser locks its cache files, which failed the
    2026-11-07 night. It is found by the `Local State` file Chromium writes at the top of every
    profile, not by its folder's name: `screener-review/profiles/<name>` slipped past the name. A
    profile whose browser never closed cleanly has no `Local State`, only `Default/Local Storage`."""
    profiles = home / "screener-review" / "profiles"
    closed = profiles / "site-a"
    (closed / "Default" / "Cache" / "Cache_Data").mkdir(parents=True)
    (closed / "Local State").write_text("{}", encoding="utf-8")
    (closed / "Default" / "Cookies").write_text("secret", encoding="utf-8")
    (closed / "Default" / "Cache" / "Cache_Data" / "data_0").write_bytes(b"x")
    crashed = profiles / "site-b"
    (crashed / "Default" / "Local Storage").mkdir(parents=True)
    (crashed / "Default" / "DIPS").write_bytes(b"x")
    (home / "screener-review" / "accounts.md").write_text("notes", encoding="utf-8")
    files, skipped = backup.collect(home)
    rel = {f.relative_to(home).as_posix() for f in files}
    assert not any(r.startswith("screener-review/profiles/") for r in rel)
    assert "screener-review/accounts.md" in rel, "notes beside the profiles are ours and are kept"
    assert skipped["browser_profile"] == 2


def test_the_marker_is_the_one_packages_backtest_writes():
    """The two packages never import each other, so the marker's name is spelt in both. Each side
    carries this check, so a change to either one runs it in CI (only changed packages' jobs run)."""
    import re

    src = Path(__file__).resolve().parents[2] / "backtest" / "src"
    paths_py = src / "cherrypick" / "backtest" / "paths.py"
    found = re.search(r'^LICENSED_MARKER = "([^"]+)"', paths_py.read_text(encoding="utf-8"), re.M)
    assert found, "packages/backtest/paths.py no longer declares LICENSED_MARKER"
    assert found.group(1) == backup.LICENSED_MARKER


def test_a_night_copies_a_live_wal_ledger_consistently_and_verifies(home):
    # A write still in the WAL (not checkpointed) must be in the copy: the backup API reads it.
    con = sqlite3.connect(home / "data" / "earnings" / "paper_trades.db")
    con.execute("INSERT INTO t VALUES (99)")
    con.commit()
    res = backup.run(CFG)
    con.close()
    assert res["ok"] and res["sqlite"] == 1
    with zipfile.ZipFile(backup.latest_path(CFG)) as zf:
        data = zf.read("data/earnings/paper_trades.db")
    p = home.parent / "copy.db"
    p.write_bytes(data)
    assert sqlite3.connect(p).execute("SELECT COUNT(*) FROM t").fetchone()[0] == 4
    assert backup.verify(CFG)["ok"]


def test_only_the_latest_is_kept_and_rewritten(home):
    backup.run(CFG)
    _ledger(home / "data" / "flies" / "paper_trades.db", rows=5)
    backup.run(CFG)
    dest = backup.settings(CFG)["dest"]
    assert sorted(p.name for p in dest.iterdir()) == ["cherrypick-backup.zip"]
    with zipfile.ZipFile(backup.latest_path(CFG)) as zf:
        assert "data/flies/paper_trades.db" in zf.namelist()


def test_a_bad_night_never_replaces_the_good_backup(home):
    assert backup.run(CFG)["ok"]
    good = backup.latest_path(CFG).read_bytes()
    (home / "data" / "earnings" / "paper_trades.db").write_bytes(b"SQLite format 3\x00" + b"\x00" * 200)
    res = backup.run(CFG)
    assert not res["ok"] and res["kept_previous"]
    assert backup.latest_path(CFG).read_bytes() == good
    assert (backup.settings(CFG)["dest"] / backup.FAILED).exists()


def test_restore_never_writes_into_the_live_home_or_over_files(home, tmp_path):
    backup.run(CFG)
    assert not backup.restore(CFG, str(home / "restored"))["ok"]
    busy = tmp_path / "busy"
    busy.mkdir()
    (busy / "f").write_text("x", encoding="utf-8")
    assert not backup.restore(CFG, str(busy))["ok"]
    out = backup.restore(CFG, str(tmp_path / "restore-here"))
    assert out["ok"] and (tmp_path / "restore-here" / "data" / "earnings" / "paper_trades.db").exists()


def test_doctor_warns_when_the_backup_is_missing_or_stale(home):
    assert doctor._backup_check(CFG).status == doctor.WARN
    backup.run(CFG)
    assert doctor._backup_check(CFG).status == doctor.OK
    old = time.time() - 40 * 3600
    os.utime(backup.latest_path(CFG), (old, old))
    assert doctor._backup_check(CFG).status == doctor.WARN


def test_a_pid_file_is_never_backed_up(home):
    # Runtime state: restored it would name a dead process; it comes and goes as daemons stop.
    (home / "data" / "marketdata" / "streamer.pid").write_text("123", encoding="utf-8")
    files, _ = backup.collect(home)
    assert "data/marketdata/streamer.pid" not in {f.relative_to(home).as_posix() for f in files}


def test_a_file_that_vanishes_mid_run_is_recorded_not_a_failed_night(home, monkeypatch):
    # 2026-10-08: a daemon's file deleted between the walk and the copy failed the whole night.
    gone = home / "state" / "transient.json"
    gone.write_text("{}", encoding="utf-8")
    real_collect = backup.collect

    def collect_then_delete(root):
        files, skipped = real_collect(root)
        gone.unlink()
        return files, skipped

    monkeypatch.setattr(backup, "collect", collect_then_delete)
    res = backup.run(CFG)
    assert res["ok"], res
    with zipfile.ZipFile(backup.latest_path(CFG)) as zf:
        manifest = json.loads(zf.read(backup.MANIFEST))
    assert manifest["vanished"] == ["state/transient.json"]


# --------------------------------------------------------------------------- carrying files over
# 2026-10-12: the 3.1 GB technicals history, unchanged since 10-09, was snapshotted, quick_checked
# and recompressed every night -- most of a 7.5-minute run.


def _members(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as zf:
        return {n: zf.read(n) for n in zf.namelist() if n != backup.MANIFEST}


def test_an_unchanged_night_carries_every_file_over_and_still_verifies(home):
    first = backup.run(CFG)
    assert first["ok"] and first["reused"] == 0
    before = _members(backup.latest_path(CFG))
    second = backup.run(CFG)
    assert second["ok"] and second["reused"] == second["files"] == first["files"]
    assert _members(backup.latest_path(CFG)) == before
    assert backup.verify(CFG)["ok"]
    with zipfile.ZipFile(backup.latest_path(CFG)) as zf:
        manifest = json.loads(zf.read(backup.MANIFEST))
    assert {e.get("reused_from") for e in manifest["files"]} == {first["night"]}


def test_a_changed_file_is_rebuilt_and_the_rest_carried_over(home):
    backup.run(CFG)
    cfg_file = home / "config" / "meic.json"
    cfg_file.write_text('{"x": 22}', encoding="utf-8")
    res = backup.run(CFG)
    assert res["ok"] and res["reused"] == res["files"] - 1
    assert _members(backup.latest_path(CFG))["config/meic.json"] == b'{"x": 22}'


def test_a_write_still_in_the_wal_is_never_carried_over_stale(home):
    # A committed write that is still in the WAL leaves the main file's size and mtime untouched;
    # carrying the old copy over would lose it.
    backup.run(CFG)
    con = sqlite3.connect(home / "data" / "earnings" / "paper_trades.db")
    con.execute("PRAGMA wal_autocheckpoint=0")
    con.execute("INSERT INTO t VALUES (99)")
    con.commit()
    try:
        res = backup.run(CFG)
    finally:
        con.close()
    assert res["ok"] and res["reused"] == res["files"] - 1
    p = home.parent / "copy.db"
    p.write_bytes(_members(backup.latest_path(CFG))["data/earnings/paper_trades.db"])
    assert sqlite3.connect(p).execute("SELECT COUNT(*) FROM t").fetchone()[0] == 4


def test_a_backup_from_before_the_source_record_is_never_carried_over(home):
    backup.run(CFG)
    latest = backup.latest_path(CFG)
    with zipfile.ZipFile(latest) as zf:
        members = {n: zf.read(n) for n in zf.namelist()}
    manifest = json.loads(members[backup.MANIFEST])
    for e in manifest["files"]:
        for key in ("src_size", "src_mtime_ns", "src_sha256"):
            e.pop(key)
    members[backup.MANIFEST] = json.dumps(manifest).encode()
    with zipfile.ZipFile(latest, "w") as zf:
        for n, data in members.items():
            zf.writestr(n, data)
    assert backup.run(CFG)["reused"] == 0


def test_carrying_over_a_zip64_member_keeps_the_archive_readable(home, monkeypatch):
    # The history store is over the 2 GiB line, so its member needs zip64 headers; lower the line
    # so a small file exercises the same path.
    monkeypatch.setattr(zipfile, "ZIP64_LIMIT", 64)
    (home / "data" / "technicals").mkdir(parents=True)
    (home / "data" / "technicals" / "big.json").write_text("x" * 5000, encoding="utf-8")
    backup.run(CFG)
    res = backup.run(CFG)
    assert res["ok"] and res["reused"] == res["files"]
    assert backup.verify(CFG)["ok"]
    assert _members(backup.latest_path(CFG))["data/technicals/big.json"] == b"x" * 5000


# --------------------------------------------------------------------------- giving way to the suite
# 2026-12-31: a 14 GB history was held whole in memory and copied at normal priority, and the streamer
# went silent for two minutes while it was.


def _big_ledger(path: Path, mb: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE t (b BLOB)")
    con.executemany("INSERT INTO t VALUES (?)", ((os.urandom(1024 * 1024),) for _ in range(mb)))
    con.commit()
    con.close()


def test_a_database_is_never_held_whole_in_memory(home, monkeypatch):
    import tracemalloc

    monkeypatch.setattr(backup, "_CHUNK", 1024 * 1024)
    _big_ledger(home / "data" / "gex" / "gex_history.db", mb=24)
    tracemalloc.start()
    try:
        res = backup.run(CFG)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert res["ok"], res
    assert peak < 12 * 1024 * 1024, f"peak {peak / 1e6:.0f} MB for a 24 MB database"
    assert backup.verify(CFG)["ok"]


def test_a_streamed_member_past_the_zip64_line_is_written_carried_over_and_restored(
    home, tmp_path, monkeypatch
):
    monkeypatch.setattr(zipfile, "ZIP64_LIMIT", 64)
    assert backup.run(CFG)["ok"] and backup.verify(CFG)["ok"]
    res = backup.run(CFG)
    assert res["reused"] == res["files"] and backup.verify(CFG)["ok"]
    assert backup.restore(CFG, str(tmp_path / "out"))["ok"]
    con = sqlite3.connect(tmp_path / "out" / "data" / "earnings" / "paper_trades.db")
    assert con.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 3
    con.close()


def test_no_scratch_copy_is_left_while_the_next_database_is_copied(home, monkeypatch):
    """The scratch folder needs room for one database at a time, not for all of them."""
    _ledger(home / "data" / "flies" / "paper_trades.db", rows=2)
    seen, real = [], backup._sqlite_snapshot

    def snapshot(src, scratch):
        seen.append(len(list(scratch.iterdir())))
        return real(src, scratch)

    monkeypatch.setattr(backup, "_sqlite_snapshot", snapshot)
    assert backup.run(CFG)["ok"]
    assert seen == [0, 0]


def test_lower_priority_lowers_this_process():
    """In a process of its own: the change lasts for the process's life."""
    import subprocess
    import sys

    code = (
        "import os, sys, ctypes; from cherrypick.orchestrator import backup\n"
        "print(backup.lower_priority())\n"
        "if os.name != 'nt': print(os.nice(0)); sys.exit()\n"
        "k = ctypes.WinDLL('kernel32'); k.GetCurrentProcess.restype = ctypes.c_void_p\n"
        "k.GetPriorityClass.argtypes = [ctypes.c_void_p]\n"
        "print(k.GetPriorityClass(k.GetCurrentProcess()))"
    )
    before = 0 if os.name == "nt" else os.nice(0)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    want = 0x4000 if os.name == "nt" else min(19, before + 10)  # 0x4000: BELOW_NORMAL_PRIORITY_CLASS
    assert out.split() == ["True", str(want)]


def test_the_backup_command_lowers_its_priority_before_it_starts(home, monkeypatch, capsys):
    from types import SimpleNamespace

    from cherrypick import cli

    seen = []
    monkeypatch.setattr(backup, "lower_priority", lambda: seen.append("lower") or True)
    monkeypatch.setattr(backup, "run", lambda cfg, dry_run=False: seen.append("run") or {"ok": True})
    cli.cmd_backup(CFG, SimpleNamespace(list=False, verify=False, restore_to=None, dry_run=False))
    assert seen == ["lower", "run"]
