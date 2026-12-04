"""The progress of a vendor fetch (`intradayfetch`, `chainfetch.fetch_paths` and `flowfetch.fetch_plan`
use it): one phase over the whole list of things to fetch, split by symbol, the ones already held counted as skipped, one count per unit once it is
handled, a note when the run stopped, and a file that ends `failed` when the run aborted or raised.

    with fetchprogress.track(JOB, "requests", "windows", symbols, held, report) as progress:
        ...                                   # per unit, once handled:
        progress.advance(symbol, "AAPL 2026-11-02")

`symbols` holds one symbol per unit (the whole list, held ones included) and `held` the symbols of the
units already done. `report` is the fetch's own report dict, read when the block ends: `stopped` leaves
a note, `aborted` ends the file `failed`. A fetch keeps its own submit, handle, write and report; what
it cannot do with this is forget the split, the resume count, the per-unit count or the finish.
`progress` is telemetry: what the fetch computes never depends on it."""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import contextmanager

from cherrypick.core import progress as core_progress

STOPPED = "stopped: resumes from here on the next run"


class FetchProgress:
    def __init__(self, rep: core_progress.Reporter, phase: str) -> None:
        self.rep, self.phase = rep, phase

    def advance(self, symbol: str, current: str) -> None:
        """Count one unit handled, whatever the vendor answered."""
        self.rep.advance(self.phase, current=current, key=symbol)

    def note(self, text: str) -> None:
        self.rep.note(text)


@contextmanager
def track(job: str, phase: str, unit: str, symbols: Iterable[str], held: Iterable[str], report: dict):
    """Open `job`'s file with `phase` over `symbols`, those of `held` already done (skipped), yield the
    counter, and on the way out note a `stopped` report and finish the file: `failed` on an `aborted`
    report or an exception, else `done`."""
    with core_progress.Reporter(job) as rep:
        rep.split(phase, symbols, unit=unit, done=held)
        yield FetchProgress(rep, phase)
        if report.get("aborted"):
            rep.finish("failed")  # a state the file already holds stands when the block exits
        elif report.get("stopped"):
            rep.note(STOPPED)
