"""A study's trade-analysis report (`cherrypick study-trade-report`): the backtest's `read
study-trade-report`, asked by subprocess (nothing is imported from the backtest package), with two
rules kept here whatever it returned:

- **The results gate.** While it is closed (`licensed` given), a study whose result or result folder is
  licensed is refused as withheld and the backtest is never asked.
- **A seen holdout stays unseen.** For a register row marked `holdout_seen` the backtest is asked for the
  design part only (`--design-only`); a reply holding a scope past part 0, or with later parts and no
  `cut_before`, is refused.

Otherwise the reply passes through unchanged. Its avoid and improve lists are leads for a new declared
item: nothing else in the orchestrator reads them.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

WITHHELD = "withheld: this study's figures come from the vendor's licensed data"
CUT_NOT_KEPT = "the backtest did not keep this study to its design part: its holdout was seen"

Backtest = Callable[[list[str]], "dict[str, Any] | None"]


def report(
    study: str,
    rows: list[dict],
    backtest: Backtest,
    *,
    licensed: Callable[[dict], bool] | None = None,
    arm: str | None = None,
    window: str | None = None,
) -> dict:
    """The report for `study`. `rows` are the studies board's rows; `licensed(row)` is given while the
    results gate is closed and says whether the study's figures are licensed."""
    row = next((r for r in rows if r.get("study") == study), None)
    if row is None:
        return {"ok": False, "error": f"no register row for study {study}"}
    if licensed is not None and licensed(row):
        return {"ok": False, "withheld": True, "error": WITHHELD}
    argv = ["read", "study-trade-report", "--ids", study]
    if arm:
        argv += ["--arm", arm]
    if window:
        argv += ["--window", window]
    seen = bool(row.get("holdout_seen"))
    if seen:
        argv += ["--design-only", study]
    got = backtest(argv)
    if not got or not got.get("ok"):
        return {"ok": False, "error": (got or {}).get("error") or "the backtest gave no report"}
    if seen:
        parts = {s.get("part") for s in got.get("scopes") or []}
        picked = ((got.get("report") or {}).get("scope") or {}).get("part")
        if parts - {0} or picked not in (0, None):
            return {"ok": False, "error": CUT_NOT_KEPT}
    return got
