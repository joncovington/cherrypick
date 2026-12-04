"""The progress every keyed vendor fetch shares: one phase over the whole request list, split by
symbol, the requests already held counted as skipped, one count per request once it is handled, a
note when the run stopped, and a file that ends `failed` when the run aborted or raised.

    with fetchprogress.track(JOB, "requests", "windows", requests, done) as progress:
        ...                            # per request, once handled:
        progress.advance(key)
        ...
        progress.end(stopped=report["stopped"], aborted=bool(report.get("aborted")))

A fetch keeps its own submit, handle, write and report; what it cannot do with this is forget the
split, the resume count, the per-request count or the finish. `progress` is telemetry: what the fetch
computes never depends on it."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import contextmanager
from typing import Any

from cherrypick.core import progress as core_progress

STOPPED = "stopped: resumes from here on the next run"


def _symbol(key: tuple) -> str:
    return key[0]


def _current(key: tuple) -> str:
    return f"{key[0]} {key[1]}"


class FetchProgress:
    def __init__(self, rep: core_progress.Reporter, phase: str, symbol_of, current_of) -> None:
        self.rep, self.phase, self.symbol_of, self.current_of = rep, phase, symbol_of, current_of
        self.failed = False

    def advance(self, key: Any) -> None:
        """Count one request handled, whatever the vendor answered."""
        self.rep.advance(self.phase, current=self.current_of(key), key=self.symbol_of(key))

    def end(self, *, stopped: bool = False, aborted: bool = False) -> None:
        """How the run ended: a stop leaves a note, an abort ends the file `failed`."""
        if stopped:
            self.rep.note(STOPPED)
        self.failed = aborted


@contextmanager
def track(
    job: str,
    phase: str,
    unit: str,
    requests: Iterable[Any],
    done: Iterable[Any] = (),
    *,
    symbol_of: Callable[[Any], str] = _symbol,
    current_of: Callable[[Any], str] = _current,
):
    """Open `job`'s file with `phase` over `requests` (`done` of them already held, counted as
    skipped), yield the counter, and finish the file: `failed` on an abort or an exception, else
    `done`. A request key is a tuple whose first item is the symbol, unless `symbol_of` says
    otherwise."""
    rep = core_progress.Reporter(job)
    rep.split(phase, (symbol_of(k) for k in requests), unit=unit, done=(symbol_of(k) for k in done))
    progress = FetchProgress(rep, phase, symbol_of, current_of)
    try:
        yield progress
    except BaseException:
        rep.finish("failed")
        raise
    rep.finish("failed" if progress.failed else "done")
