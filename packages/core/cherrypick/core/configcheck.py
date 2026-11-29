"""Would a paper loop stop on its config? The answer a module's `check` command gives the watchdog.

A loop reads its config at the start of a tick, so a file it cannot use shows only once a tick has
failed, as a traceback in the job's `last_error`. A module's `check` loads the file the way its loop
does and runs the loop's own config steps (its defaults, each arm's merged parameters, its session
times), and reports the first that raises, ahead of the open (`paper.config_check_argv`). It writes
nothing: no ledger, no stream request, no log line. A step that logs is run with the module's logger
silenced (`silenced`).

The answer is `{"ok": True, "path"}` or `{"ok": False, "error", "path"}`, with `reads`: every other
file the answer depends on, so the watchdog asks again when any of them changes.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any


def check(
    path: Path | str | None,
    load: Callable[[], Any],
    steps: Iterable[Callable[[dict], Any]] = (),
    *,
    reads: Iterable[Path | str] = (),
) -> dict:
    """Load the config with `load`, require a JSON object, then run each step on it. The first failure
    is the answer, worded `config: ...` for the file and `<ExceptionType>: ...` for a step."""
    answer: dict[str, Any] = {
        "path": str(path) if path is not None else None,
        "reads": [str(r) for r in reads],
    }
    try:
        config = load()
    except SystemExit as exc:  # core.home's "no config found"
        return {**answer, "ok": False, "error": f"config: {exc}"}
    except (OSError, ValueError) as exc:  # a JSON decode error is a ValueError
        return {**answer, "ok": False, "error": f"config: {exc}"}
    except Exception as exc:  # a load that also merges (earnings) dies on a wrong-shaped block
        return {**answer, "ok": False, "error": f"config: {type(exc).__name__}: {exc}"}
    if not isinstance(config, dict):
        return {**answer, "ok": False, "error": "config: the file must hold a JSON object"}
    for step in steps:
        try:
            step(config)
        except Exception as exc:  # anything the loop's tick would also die on
            return {**answer, "ok": False, "error": f"{type(exc).__name__}: {exc}"}
    return {**answer, "ok": True}


@contextlib.contextmanager
def silenced(module: Any, name: str = "_log") -> Iterator[None]:
    """Run with `module.<name>` (a loop's file logger) replaced by a no-op, so a step that would log a
    warning writes nothing. Restored on the way out."""
    original = getattr(module, name)
    setattr(module, name, lambda *args, **kwargs: None)
    try:
        yield
    finally:
        setattr(module, name, original)
