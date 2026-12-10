"""The base of the shared study kit (#2000): what every new and rebuilt study takes from one place.

- `out_dir`, `rate_reader`, `two_sided` and `LICENSE`: each copied from a recorded script and pinned
  to it by `tests/test_study_common.py`.
- `result_doc` and `rows_file`: a judged study's result (the kit's verdict block with each arm's
  `why`, what is reported beside it and the long run, both cut to the parts each verdict read) and
  its rows. `JUDGED` is the kind `step` writes it as.
- `Fills`: what `trades` returns when it also replays each trade at mid, or keeps more for its own
  result. The verdict reads `model` only; the rows carry `mid` beside it, cut to the same parts, as a
  reading; `extra` goes to the script's `result_doc`.
- `step`: a script's `plan` or `study` step, on the source it names (`chainsource`, `minutesource`)
  and the kind it is written as (`JUDGED`, `observed.OBSERVED`). The study step opens the progress
  file, hands `trades(inputs, conn, rep)` the source's inputs and store, writes their fingerprint into
  the result as `inputs`, the rows beside it (none on a smoke) and the result (`smoke.json` marked on
  a smoke, else `results.json`). `inputs.smoke` tells `trades` a smoke from the whole run. The
  command line is `cli.parse`.

The kit is split by shape so a study is stamped only with what it runs on: this base, its source
(`chainsource` or `minutesource`), `observed` for an observation, and `cli`, which cannot move a
result. A new shape is a new module; this one imports none. No finished script imports any of them
(`orchestrator/tests/test_study_common_importers.py`); a rebuild that moves one names it there. The
stamp counts each kit module's own direct imports as an importer's (`studyversion.FOLLOWED`), so they
are imported absolutely: the stamp reads no relative import.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import NamedTuple, Protocol

from cherrypick.core import progress as core_progress
from cherrypick.core import treasury

from cherrypick.backtest import paths
from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

Arms = dict[str, list[dict]]

#: The licence note a result carries (the wording 41 recorded scripts use).
LICENSE = "derived from licensed vendor data: never commit or publish"


class Fills(NamedTuple):
    """What `trades` returns beside plain arms: each arm's trades at the verdict's fill (`model`),
    the same arms replayed at mid (`mid`, None for none) and whatever else the study's own result
    reads (`extra`: reported rows, placebo draws, counts; handed to `result_doc(arms, extra=...)`)."""

    model: Arms
    mid: Arms | None = None
    extra: object = None


class Kind(NamedTuple):
    """How a study is written: its rows (`rows(item, arms, doc, mid)`) and its result writer."""

    rows: Callable[..., list[dict]]
    write: Callable[..., int]


class Source(Protocol):
    """Where a study's data comes from: `plan(path)` (None when nothing is planned) and
    `open(results, smoke) -> (inputs, conn)`, `inputs` having `fingerprint(conn)`."""

    plan: Callable[[Path], int] | None

    def open(self, results: Path, smoke: bool) -> tuple: ...


def out_dir(item: int) -> Path:
    """The item's results folder, made if missing (item 122's)."""
    d = paths.results_dir() / "research" / f"item{item}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def rate_reader(stale_days: int) -> Callable[[str], float]:
    """The Treasury 3-month yield before a session, as a fraction, read once per session (item 92's).
    A yield more than `stale_days` before the session, or none, stops the run."""
    seen: dict[str, float] = {}

    def rate(session: str) -> float:
        if session not in seen:
            got = treasury.yield_before(session, "3m")
            if got is None or (date.fromisoformat(session) - got[0]).days > stale_days:
                raise SystemExit(f"no Treasury 3-month yield within {stale_days} days before {session}")
            seen[session] = got[1] / 100.0
        return seen[session]

    return rate


def two_sided(q: dict | None) -> bool:
    """Quoted on both sides, a zero bid allowed (item 122's: a far long put can bid nothing). The
    positive-bid form is `core.legbars.two_sided`."""
    return bool(
        q and q["bid"] is not None and q["ask"] is not None and q["ask"] >= q["bid"] >= 0 and q["ask"] > 0
    )


# --------------------------------------------------------------------------- the result and its rows
def result_doc(item: int, rule: dict, arms: Arms, report: Callable[[list[dict]], dict]) -> dict:
    """A judged study's result: the kit's verdict block judged by `rule` with each arm's one-line
    `why` (the shape the queue records a verdict from, `cherrypick.core.studyresult`), beside the
    licence note, `report` over each arm's rows in the parts its verdict read, and the long run over
    the same parts (reported, never judged)."""
    block = study_run.with_reasons(kit_rule.evaluate(rule, arms))
    doc = {"licence": LICENSE, "item": item, **block}
    doc["reported"] = study_run.reported_beside(block, arms, rule["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, rule["splits"])
    return doc


def by_fill(arms: Arms, mid: Arms | None) -> dict[str, Arms]:
    """The fills the rows file carries: `model`, and `mid` when the study replayed it, on no arm the
    model fill lacks (its rows would be cut to parts no verdict read)."""
    if mid is None:
        return {"model": arms}
    if stray := sorted(set(mid) - set(arms)):
        raise ValueError(f"the mid fill names arms the model fill lacks: {', '.join(stray)}")
    return {"model": arms, "mid": mid}


def days_of(fills: dict[str, Arms]) -> list[str]:
    return sorted(r["date"] for arms in fills.values() for rows in arms.values() for r in rows)


def rows_file(item: int, arms: Arms, doc: dict, mid: Arms | None = None) -> list[dict]:
    """A judged study's rows: each arm's trades over the run, cut to the parts its verdict read,
    under the fill `model` and, when given, `mid` (a reading, never judged)."""
    fills = by_fill(arms, mid)
    days = days_of(fills)
    span = {"from": days[0], "through": days[-1]} if days else {"from": "", "through": ""}
    return kit_rows.lines(
        study=f"item{item}", block=doc, inputs=doc["inputs"], by_fill=fills, verdict_fill="model",
        judged=span,
    )  # fmt: skip


JUDGED = Kind(rows=rows_file, write=study_run.write_result)


# --------------------------------------------------------------------------- the step
def step(
    args: argparse.Namespace,
    item: int,
    source: Source,
    *,
    trades: Callable[..., Arms | Fills],
    result_doc: Callable[[Arms], dict],
    kind: Kind = JUDGED,
    rows_file: Callable[[Arms | Fills, dict], list[dict]] | None = None,
) -> int:
    """Run the step `args` names (`cli.parse`). `trades` returns each arm's trades, or `Fills` to
    write a mid fill beside them or keep extras. `result_doc(arms)` is the script's, handed the model
    fill (and `extra=` when `trades` returned one); the step puts the inputs' fingerprint into it as
    `inputs`. `rows_file(got, doc)`, handed what `trades`
    returned, replaces `kind`'s rows."""
    if args.step == "plan":
        return source.plan(Path(args.out) if args.out else out_dir(item) / source.file)
    results = out_dir(item)
    inputs, conn = source.open(results, args.smoke)
    try:
        with core_progress.Reporter(f"item{item}-{'smoke' if args.smoke else 'study'}") as rep:
            got = trades(inputs, conn, rep)
            read = inputs.fingerprint(conn)
    finally:
        conn.close()
    fills = got if isinstance(got, Fills) else Fills(got)
    model, mid = fills.model, fills.mid
    doc = result_doc(model) if fills.extra is None else result_doc(model, extra=fills.extra)
    doc["inputs"] = read
    lines = rows_file(got, doc) if rows_file else kind.rows(item, model, doc, mid)
    kit_rows.write(Path(args.out).parent if args.out else results, lines, smoke=args.smoke)
    return kind.write(doc, smoke=args.smoke, results=results, out=args.out)
