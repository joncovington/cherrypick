"""A guard for a long job that goes quiet: SQLite work done between two of its progress reports.

A fetch or study reports through `core.progress` (the rule in packages/backtest/CLAUDE.md), but a
report the source can see is not one the job makes in time: a step can sit in one `SELECT DISTINCT` over
a store of tens of GiB, counting nothing. Time cannot be tested, so the guard counts what time is spent
on. While it is open, every SQLite connection opened counts its virtual-machine instructions
(`set_progress_handler`), and each `Reporter` call (a phase opened, an item counted, a step named, a
flush) closes a gap. A step that scans a table whose rows grow with the data runs far more instructions
between two reports than one that seeks by key, whatever the machine.

    with StallGuard(limit=...) as guard:
        run_the_job_on_a_fixture_with_many_rows_and_few_items()
    guard.assert_quiet()

The fixture is the whole of the test: many rows, few items, so a scan costs many more instructions than
a seek. Limits: it sees SQLite only (a Python loop with no report is not counted), it counts the
instructions of every connection in the process, so a test under it stays single-threaded, and it is
a test: a job's quiet stretch in production is not detected.
"""

from __future__ import annotations

import sqlite3

from cherrypick.core import progress

#: How often SQLite calls the handler, in VM instructions: the guard's resolution.
STEP = 1000
#: The `Reporter` calls that say the job is alive and where.
REPORTS = ("phase", "advance", "at", "split", "flush", "note", "close_phase", "finish")


class StallGuard:
    def __init__(self, limit: int) -> None:
        """`limit` is the most SQLite instructions the job may run between two reports (rounded up
        to `STEP`)."""
        self.limit = limit
        self.connections = 0  # opened while the guard is open: none means it counted nothing
        self.ops = 0  # since the last report
        self.worst = (0, "start")  # (instructions, the report that began that quiet stretch)
        self._since = "start"
        self._undo: list = []

    # -- counting
    def _tick(self) -> int:
        self.ops += STEP
        return 0  # carry on

    def _report(self, what: str) -> None:
        if self.ops > self.worst[0]:
            self.worst = (self.ops, self._since)
        # A flush only writes what the last call named, so it ends a stretch without renaming it.
        self.ops, self._since = 0, self._since if what.startswith("flush") else what

    # -- patching
    def __enter__(self) -> StallGuard:
        real_connect = sqlite3.connect

        def connect(*args, **kwargs):
            conn = real_connect(*args, **kwargs)
            conn.set_progress_handler(self._tick, STEP)
            self.connections += 1
            return conn

        try:
            sqlite3.connect = connect
            self._undo.append(lambda: setattr(sqlite3, "connect", real_connect))
            for name in REPORTS:
                real = getattr(progress.Reporter, name)

                def wrapped(rep, *args, _real=real, _name=name, **kwargs):
                    named = ", ".join(repr(a) for a in args[:2] if isinstance(a, str))
                    self._report(f"{_name}({named})")
                    return _real(rep, *args, **kwargs)

                setattr(progress.Reporter, name, wrapped)
                self._undo.append(lambda n=name, r=real: setattr(progress.Reporter, n, r))
        except BaseException:
            self._restore()  # a half-patched process would count for every later test
            raise
        return self

    def __exit__(self, *exc) -> None:
        self._report("end")  # the stretch after the last report counts too
        self._restore()

    def _restore(self) -> None:
        for undo in reversed(self._undo):
            undo()
        self._undo.clear()

    # -- asking
    def assert_quiet(self) -> None:
        assert self.connections, "no SQLite connection was opened under the guard: it counted nothing"
        ops, after = self.worst
        assert ops <= self.limit, (
            f"{ops} SQLite instructions ran with no progress report after {after} (limit {self.limit}): "
            "count what that step reads (Reporter.phase/advance) or read it by key, not by scan"
        )
