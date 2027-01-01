"""Compress finished runs' ledgers where they lie (`compress-runs`).

A run keeps one SQLite ledger per session under `results/runs/<run id>/`, and once its report is
written they are only read. Windows can compress a file in place (`compact /exe:lzx`) so that every
program still opens it as the same file: same bytes, same size, same modified time, less disk. Only
the disk use changes, so no reader knows.

**Which runs.** One whose report (`runs/<run id>.json`) is written and that no pending file names.
`unfinished` also takes a folder with no report, once nothing in it has been written for a day: a run
on uncommitted code writes no pending file, so its folder's age is the only sign that it is over. A
pending file that cannot be read stops the pass, since it could name any run.

**Which files.** The session ledgers, except one already compressed and one with unmerged writes
beside it (a `-wal` that is not empty).

**The checks.** Size and modified time are compared for every file, and with `verify` the contents'
hash too. A file that changed ends the pass before the next batch. A file that opens for writing later
is expanded again by Windows without a word; the next pass takes it again.

Windows with NTFS only. Elsewhere the filesystem does this itself (btrfs and zfs compress with zstd),
and this says so and touches nothing.

Nothing a study runs on may import this module: it would mark finished results stale.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cherrypick.core import progress as core_progress

from . import paths

JOB = "backtest-compress-runs"
IDLE_HOURS = 24
#: Files handed to one `compact` call: well inside Windows' 32,767-character command line.
BATCH = 100
_NO_WINDOW = 0x08000000
#: Seconds one `compact` call may take; a batch takes a few.
TIMEOUT = 600


def _runs_dir() -> Path:
    return paths.results_dir() / "runs"


def supported() -> bool:
    """Whether the results sit on a filesystem `compact` can work on."""
    if os.name != "nt":
        return False
    import ctypes

    root = os.path.splitdrive(os.path.realpath(paths.results_dir()))[0] + "\\"
    name = ctypes.create_unicode_buffer(64)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(root, None, 0, None, None, None, name, len(name))
    return bool(ok) and name.value.upper() == "NTFS"


def on_disk(path: Path) -> int:
    """The bytes the file's contents take on disk: less than its size once compressed."""
    import ctypes
    import ctypes.wintypes as wt

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetCompressedFileSizeW.argtypes = [wt.LPCWSTR, ctypes.POINTER(wt.DWORD)]
    k32.GetCompressedFileSizeW.restype = wt.DWORD
    high = wt.DWORD(0)
    ctypes.set_last_error(0)
    low = k32.GetCompressedFileSizeW(str(path), ctypes.byref(high))
    if low == 0xFFFFFFFF and ctypes.get_last_error():
        raise ctypes.WinError(ctypes.get_last_error())
    return (high.value << 32) + low


def compress_files(files: list[Path]) -> None:
    """Compress files of one folder, one process at a time. `compact`'s exit code and its text (in
    Windows' language) are not read: the caller measures each file instead. It runs at normal priority
    on purpose: below normal, it stalled for as long as it was watched on files that take 0.1 s
    (measured 2027-01-01). Raises `subprocess.TimeoutExpired` past `TIMEOUT`."""
    exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "compact.exe"
    subprocess.run(
        [str(exe), "/c", "/exe:lzx", "/i", "/q", *(f.name for f in files)],
        cwd=files[0].parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=_NO_WINDOW, timeout=TIMEOUT, check=False,
    )  # fmt: skip


def _sha256(path: Path) -> str:
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _state(path: Path, verify: bool) -> tuple:
    st = path.stat()
    return (st.st_size, st.st_mtime_ns, _sha256(path) if verify else None)


def _pending() -> set[str]:
    """The runs a pending file names. Raises on one that cannot be read."""
    named = set()
    for f in sorted((_runs_dir() / "pending").glob("*.json")):
        try:
            named.add(str(json.loads(f.read_text(encoding="utf-8"))["run_id"]))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"pending file {f.name} cannot be read ({exc}); nothing was compressed") from exc
    return named


def _ledgers(folder: Path) -> tuple[list[tuple[Path, int]], int]:
    """A run's session ledgers as (file, size), and how many were left for unmerged writes. A ledger's
    size comes with the folder's listing: asking for each of 90,000 files again took minutes."""
    with os.scandir(folder) as it:
        found = {e.name: e for e in it if e.name.endswith((".db", ".db-wal"))}
    # A `-wal` is asked directly: the listing can lag behind a file being written.
    sizes = {n: os.stat(e.path).st_size if n.endswith("-wal") else e.stat().st_size for n, e in found.items()}
    dbs = sorted(n for n in sizes if n.endswith(".db"))
    clean = [n for n in dbs if not sizes.get(f"{n}-wal")]
    return [(folder / n, sizes[n]) for n in clean], len(dbs) - len(clean)


def _why_not(folder: Path, pending: set[str], unfinished: bool) -> str | None:
    if folder.name in pending:
        return "a pending file names it"
    if folder.with_name(f"{folder.name}.json").is_file():
        return None
    if not unfinished:
        return "no report"
    newest = max((f.stat().st_mtime for f in folder.rglob("*")), default=0.0)
    return f"written in the last {IDLE_HOURS} hours" if time.time() - newest < IDLE_HOURS * 3600 else None


def run(
    *, apply: bool = False, unfinished: bool = False, verify: bool = False, only: list[str] | None = None
) -> dict:
    """Compress every eligible ledger (or count them, without `apply`), and report what was done."""
    if not supported():
        return {
            "ok": False,
            "error": "not supported here: this needs Windows and NTFS. On Linux, turn on the filesystem's "
            "own compression for this folder (btrfs or zfs, zstd)",
        }
    root = _runs_dir()
    folders = {d.name: d for d in sorted(root.glob("*")) if d.is_dir() and d.name != "pending"}
    if unknown := [r for r in only or [] if r not in folders]:
        return {"ok": False, "error": f"no such run: {', '.join(unknown)}"}
    try:
        pending = _pending()
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    report: dict = {
        "ok": True, "dry_run": not apply, "runs": 0, "files": 0, "already": 0, "unmerged": 0,
        "skipped": [], "bytes_before": 0,
    }  # fmt: skip
    work: list[tuple[Path, list[Path]]] = []
    for name, folder in folders.items():
        if only and name not in only:
            continue
        if why := _why_not(folder, pending, unfinished):
            report["skipped"].append({"run": name, "why": why})
            continue
        ledgers, unmerged = _ledgers(folder)
        report["unmerged"] += unmerged
        with ThreadPoolExecutor(max_workers=8) as pool:  # a question per file, waiting on the disk
            used = list(pool.map(on_disk, (f for f, _ in ledgers)))
        todo = [f for (f, size), u in zip(ledgers, used, strict=True) if u >= size]
        report["already"] += len(ledgers) - len(todo)
        report["bytes_before"] += sum(size for (_, size), u in zip(ledgers, used, strict=True) if u >= size)
        if todo:
            work.append((folder, todo))
    report["runs"], report["files"] = len(work), sum(len(t) for _, t in work)
    if not apply:
        return report

    report |= {"bytes_after": 0, "compressed": 0, "not_compressed": 0, "changed": []}
    began = time.monotonic()
    with core_progress.Reporter(JOB) as rep:
        rep.phase("files", total=report["files"], unit="files")
        for batch in (todo[i : i + BATCH] for _, todo in work for i in range(0, len(todo), BATCH)):
            before = {f: _state(f, verify) for f in batch}
            try:
                compress_files(batch)
            except subprocess.TimeoutExpired:
                report["error"] = f"compact took over {TIMEOUT} s on {batch[0].parent.name}; stopped there"
            for f in batch:
                if _state(f, verify) != before[f]:
                    report["changed"].append(f.relative_to(root).as_posix())
                used = on_disk(f)
                report["bytes_after"] += used
                report["compressed" if used < before[f][0] else "not_compressed"] += 1
            rep.advance("files", len(batch), current=batch[0].parent.name)
            if report["changed"] or "error" in report:
                break
        report["seconds"] = round(time.monotonic() - began, 1)
        report["ok"] = not (report["changed"] or report["not_compressed"] or "error" in report)
        if not report["ok"]:
            rep.finish("failed")
    return report
