"""The plumbing every study script carried its own copy of (#2000), for new and rebuilt studies.

- `out_dir`, `rate_reader`, `chain_store`, `two_sided` and `LICENSE`: each copied from a recorded
  script and pinned to it by `tests/test_study_common.py`.
- `cli`: a script's `plan` and `study` steps. `plan` writes `path_requests.json` from the script's
  `requests()`. `study` opens the run's progress file, hands the script's `trades(inputs, conn, rep)`
  its own requested paths, writes their fingerprint into the result as `inputs`, the rows beside it
  (`trades.jsonl`, none on a smoke) and the result (`smoke.json` marked on a smoke, else
  `results.json`).
- `result_doc` and `rows_file` (a judged study), `observation_doc` and `observation_rows_file` (an
  observation, never judged): the defaults a script's own `result_doc` calls and `cli` writes the
  rows with. A script replaces either by passing its own.
- A minute-store study (`cli(minute=...)`, items 122-124's plumbing): no `plan` step and no fetch.
  The study reads the full sessions of a declared window (`sessions_in`: holidays and early closes
  left out) from one store opened read-only, refused while the vendor's licence allows no new work.
  A smoke reads the window's first sessions. `trades` gets a `MinuteInputs`, whose sessions it reads
  and to which it hands what it read of each (`saw`), so the result's `inputs` moves when the data
  does.
- `Fills`: what `trades` returns when it also replays each trade at mid. The verdict, what is
  reported beside it and the long run read the `model` fill only; the rows file carries `mid` beside
  it, cut to the same parts, so Compare › studies can show it as a reading. Plain arms write `model`
  alone.

No finished script imports this module. The stamp (`orchestrator/studyversion.py`) counts this
module's own direct imports as an importer's, so an edit here, or to any module imported below
(the kit's `rule`, `run`, `rows`, `inputs` and `observation`; core's `treasury` and `jsonio`; the
backtest's `settings`), marks each importer's recorded result stale.
`orchestrator/tests/test_study_common_importers.py` holds the finished scripts off it; a rebuild
that moves one here names it there. The kit modules are imported absolutely: the stamp reads no
relative import.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import NamedTuple

from cherrypick.core import calendar as cal
from cherrypick.core import treasury
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest import licensing, paths, settings
from cherrypick.backtest.study import observation as kit_obs
from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run
from cherrypick.backtest.study.inputs import Inputs

Arms = dict[str, list[dict]]


class Fills(NamedTuple):
    """Each arm's trades at the verdict's fill (`model`) and, replayed at mid, the same arms (`mid`)."""

    model: Arms
    mid: Arms


#: The licence note a result carries (the wording 41 recorded scripts use).
LICENSE = "derived from licensed vendor data: never commit or publish"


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


def chain_store() -> sqlite3.Connection:
    """The end-of-day chain store, opened read-only (item 127's)."""
    db = paths.vendor_dir(settings.load()) / "eod_chains.db"
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


def sessions_in(start: str, through: str) -> list[str]:
    """Every regular full session from `start` through `through`: holidays and early closes left out
    (item 122's)."""
    d, end, out = date.fromisoformat(start), date.fromisoformat(through), []
    while d <= end:
        if cal.is_trading_day(d) and not cal.is_early_close(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


#: What a minute-store study declares (`MINUTE`): the store's file, the window and the smoke's sessions.
MINUTE_KEYS = frozenset({"store", "from", "through", "smoke_sessions"})


class MinuteInputs:
    """The sessions a minute-store study reads, and a hash of what it read of them (items 122-124's
    fingerprint): `saw` each session's values, in order, as the run reads them."""

    def __init__(self, store: str, sessions: list[str]):
        self.store, self.sessions = store, list(sessions)
        self._digest = hashlib.sha256()

    def saw(self, text: str) -> None:
        self._digest.update(text.encode())

    def fingerprint(self, conn=None) -> dict:
        return {"stores": [self.store], "sessions": len(self.sessions), "sha256": self._digest.hexdigest()}


def minute_store(store: str) -> sqlite3.Connection:
    """A minute store under the vendor folder, opened read-only; refused while the vendor's licence
    allows no new work (items 122-124's)."""
    s = settings.load()
    if not licensing.status(s)["active"]:
        raise SystemExit(f"the vendor's licence does not allow new work: {store} is its store")
    return sqlite3.connect(f"file:{paths.vendor_dir(s) / store}?mode=ro", uri=True)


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


def _by_fill(arms: Arms, mid: Arms | None) -> dict[str, Arms]:
    """The fills the rows file carries: `model`, and `mid` when the study replayed it, on no arm the
    model fill lacks (its rows would be cut to parts no verdict read)."""
    if mid is None:
        return {"model": arms}
    if stray := sorted(set(mid) - set(arms)):
        raise ValueError(f"the mid fill names arms the model fill lacks: {', '.join(stray)}")
    return {"model": arms, "mid": mid}


def _days(by_fill: dict[str, Arms]) -> list[str]:
    return sorted(r["date"] for arms in by_fill.values() for rows in arms.values() for r in rows)


def rows_file(item: int, arms: Arms, doc: dict, mid: Arms | None = None) -> list[dict]:
    """A judged study's rows: each arm's trades over the run, cut to the parts its verdict read,
    under the fill `model` and, when given, `mid` (a reading, never judged)."""
    by_fill = _by_fill(arms, mid)
    days = _days(by_fill)
    span = {"from": days[0], "through": days[-1]} if days else {"from": "", "through": ""}
    return kit_rows.lines(
        study=f"item{item}", block=doc, inputs=doc["inputs"], by_fill=by_fill, verdict_fill="model",
        judged=span,
    )  # fmt: skip


def observation_doc(
    item: int, rule: dict, observation: dict, arms: Arms, report: Callable[[list[dict]], dict], inputs=None
) -> dict:
    """An observation's result (`cherrypick.core.observationresult`): `rule` and `observation` echoed,
    each arm's count and `report` over its rows, beside the licence note. No verdict."""
    beside = {"licence": LICENSE, "item": item, "reported": {a: report(rows) for a, rows in arms.items()}}
    return kit_obs.result_doc(rule=rule, observation=observation, arms=arms, inputs=inputs, beside=beside)


def observation_rows_file(item: int, arms: Arms, doc: dict, mid: Arms | None = None) -> list[dict]:
    """An observation's rows: each arm's trades under the fill `model` and, when given, `mid`, in one
    unjudged window over the run."""
    by_fill = _by_fill(arms, mid)
    days = _days(by_fill)
    windows = [{"key": "read", "from": days[0], "through": days[-1]}] if days else []
    return kit_obs.lines(study=f"item{item}", inputs=doc["inputs"], by_fill=by_fill, windows=windows)


# --------------------------------------------------------------------------- the steps
def _default_rows(item: int, observation: bool) -> Callable[[Arms | Fills, dict], list[dict]]:
    build = observation_rows_file if observation else rows_file

    def rows(got: Arms | Fills, doc: dict) -> list[dict]:
        if isinstance(got, Fills):
            return build(item, got.model, doc, got.mid)
        return build(item, got, doc)

    return rows


def cli(
    item: int,
    *,
    requests: Callable[[], list[dict]] | None = None,
    minute: dict | None = None,
    trades: Callable[[Inputs | MinuteInputs, sqlite3.Connection, object], Arms | Fills],
    result_doc: Callable[[Arms], dict],
    rows_file: Callable[[Arms | Fills, dict], list[dict]] | None = None,
    observation: bool = False,
    description: str | None = None,
    argv: list[str] | None = None,
) -> int:
    """Run a study script's `plan` or `study` step from its command line. `trades` returns each arm's
    trades, or `Fills` to write a mid fill beside them. `result_doc(arms)` is the script's, handed the
    model fill; `cli` puts the paths' fingerprint into it as `inputs`. `rows_file(got, doc)`, handed
    what `trades` returned, defaults to this module's `rows_file`, or `observation_rows_file` for an
    observation.

    A chain study passes `requests` (its `plan` step writes them; `trades` gets their `Inputs`). A
    minute-store study passes `minute`, its declared `MINUTE` (`MINUTE_KEYS`), and has no `plan`."""
    if (requests is None) == (minute is None):
        raise ValueError("a study passes requests (a chain study) or minute (a minute-store study)")
    if minute is not None and set(minute) != MINUTE_KEYS:
        raise ValueError(f"MINUTE holds exactly {', '.join(sorted(MINUTE_KEYS))}")
    if minute is not None and (unfilled := sorted(k for k, v in minute.items() if v is None)):
        raise ValueError(f"MINUTE is not filled: {', '.join(unfilled)}")
    ap = argparse.ArgumentParser(description=description)
    sub = ap.add_subparsers(dest="step", required=True)
    if minute is None:
        sub.add_parser("plan").add_argument("--out", default=None)
    st = sub.add_parser("study")
    st.add_argument("--out", default=None)
    st.add_argument("--smoke", action="store_true", help="run on the sample fetched so far")
    args = ap.parse_args(argv)

    if args.step == "plan":
        path = Path(args.out) if args.out else out_dir(item) / "path_requests.json"
        write_text_atomic(path, json.dumps({"requests": requests()}, indent=1))
        print(json.dumps({"written": str(path)}))
        return 0

    results = out_dir(item)
    if minute is None:
        inputs = Inputs(results / "path_requests.json")
        conn = chain_store()
    else:
        days = sessions_in(minute["from"], minute["through"])
        inputs = MinuteInputs(minute["store"], days[: minute["smoke_sessions"]] if args.smoke else days)
        conn = minute_store(minute["store"])
    try:
        with study_run.reporter(item, args.smoke) as rep:
            got = trades(inputs, conn, rep)
            read = inputs.fingerprint(conn)
    finally:
        conn.close()
    doc = result_doc(got.model if isinstance(got, Fills) else got)
    doc["inputs"] = read
    lines = (rows_file or _default_rows(item, observation))(got, doc)
    kit_rows.write(Path(args.out).parent if args.out else results, lines, smoke=args.smoke)
    write = kit_obs.write_result if observation else study_run.write_result
    return write(doc, smoke=args.smoke, results=results, out=args.out)
