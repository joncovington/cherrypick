"""Item 151: item 58's 15:55 SPX condor, read once from 2020 and settled at the official close.

The declaration is research/items/item151.md; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

One arm, `condor`: on each session, from the 15:55 ET quote of the SPXW expiring that day, short the
highest put at or below spot - 1 and the lowest call at or above spot + 1, each long 10 points
further out, one contract, sold at the working price (halfway from mid to the natural fill) and
held to that day's settlement. No stop, nothing closed.

Every session settles at the official SPX close: the public daily file where it holds the day, else
the store's close when its source is the index's end-of-day print. The store's older closes are the
vendor's last underlying print, which is not the settlement price, and are never used: a session
with no official close is skipped and counted.

- `study`: one run over every stored session from `SPEC["from"]`, judged by the declared RULE (the
  study kit's three bars, one read), written to `{results}/results.json` as the kit's verdict block.
- `study --smoke`: the first `SPEC["smoke_sessions"]` sessions, never a verdict.
"""

from __future__ import annotations

import sqlite3
import statistics
import sys
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from cherrypick.core import fees, volindex
from cherrypick.core import progress as core_progress

from cherrypick.backtest import paths, settings
from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import cli, common
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

ITEM = 151
ARM = "condor"
ET = ZoneInfo("America/New_York")

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run. A session with a 15:55 quote that
#: could not be traded (a leg not two-sided, a delta not stored, no official close) is skipped and
#: counted: more than `coverage.max_skipped_share` of those sessions is no verdict.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 151, "max_ratio": 2.0},
    "delta": True,
    "splits": [],
    "coverage": {"max_skipped_share": 0.05},
}

#: The structure and the window, as declared. `read_before` is the span item 58 read for this arm.
SPEC = {
    "symbol": "SPX",
    "store": "SPX-60s-full.db",
    "from": "2020-01-03",
    "entry": "15:55",
    "wing": 10,
    "offset": 1.0,
    "official": "thetadata:index_eod",
    "smoke_sessions": 30,
    "rate_stale_days": 10,
    "stress": 1.5,
    "worst": 5,
    "read_before": ("2022-05-16", "2026-11-06"),
}

#: Store sides: 0 is the put, 1 the call.
SIDE = {0: "P", 1: "C"}

#: The research-queue chain. Nothing is fetched: the store already holds the window.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


# --------------------------------------------------------------------------- the source
class StoreInputs:
    """What the kit's step holds: the official closes by session and the bill's rate (a test sets
    both; a run reads the public SPX file and the Treasury file)."""

    def __init__(
        self,
        smoke: bool,
        store: Path | None = None,
        closes: dict[str, float] | None = None,
        rate: Callable[[str], float] | None = None,
    ):
        self.smoke = smoke
        self.store = store
        self.closes = closes
        self.rate = rate
        self.sessions = 0

    def fingerprint(self, conn=None) -> dict:
        return {"store": SPEC["store"], "sessions": self.sessions, "from": SPEC["from"]}


class StoreSource:
    """The kit's source for a study that reads the same-day store itself: nothing planned."""

    plan = None

    def open(self, results: Path, smoke: bool) -> tuple[StoreInputs, sqlite3.Connection]:
        store = paths.vendor_dir(settings.load(None)) / SPEC["store"]
        conn = sqlite3.connect(f"file:{store.as_posix()}?mode=ro", uri=True)
        return StoreInputs(smoke, store), conn


def official_closes(conn: sqlite3.Connection, public: dict[str, float]) -> dict[str, float]:
    """Each stored session's official SPX close: the public file's, else the store's own when its
    source is the index's end-of-day print. A session with neither has no entry here."""
    out = {}
    for day, close, source in conn.execute(
        "SELECT trade_date, close, source FROM daily_closes WHERE symbol = ? AND trade_date >= ? "
        "ORDER BY trade_date",
        (SPEC["symbol"], SPEC["from"]),
    ):
        if day in public:
            out[day] = float(public[day])
        elif source == SPEC["official"]:
            out[day] = float(close)
    return out


def stored_sessions(conn: sqlite3.Connection) -> list[str]:
    return [
        d
        for (d,) in conn.execute(
            "SELECT trade_date FROM daily_closes WHERE symbol = ? AND trade_date >= ? ORDER BY trade_date",
            (SPEC["symbol"], SPEC["from"]),
        )
    ]


def load_entry(conn: sqlite3.Connection, day: str) -> tuple[float, dict] | None:
    """(spot, {(strike, right): quote}) from the same-day sample at the entry minute, or None when the
    session has none (an early close)."""
    at = datetime.fromisoformat(f"{day}T{SPEC['entry']}:00").replace(tzinfo=ET).timestamp()
    sample = conn.execute(
        "SELECT id, ts FROM gex_quote_samples WHERE symbol = ? AND trade_date = ? AND ts >= ? AND ts < ? "
        "AND expiration = ? ORDER BY ts LIMIT 1",
        (SPEC["symbol"], day, at, at + 60, day),
    ).fetchone()
    if sample is None:
        return None
    spot = conn.execute(
        "SELECT spot FROM gex_spot_history WHERE symbol = ? AND trade_date = ? AND ts = ?",
        (SPEC["symbol"], day, sample[1]),
    ).fetchone()
    if spot is None:
        return None
    chain = {
        (k, SIDE[side]): {"bid": bid, "ask": ask, "delta": delta}
        for side, k, bid, ask, delta in conn.execute(
            "SELECT side, strike, bid, ask, delta FROM gex_quotes WHERE sample_id = ?", (sample[0],)
        )
    }
    return float(spot[0]), chain


# --------------------------------------------------------------------------- the structure
def condor_legs(chain: dict, spot: float) -> list | None:
    """Short the highest put at or below spot - offset and the lowest call at or above spot + offset,
    wings `wing` further out. None when either short is not listed."""
    puts = [k for k, r in chain if r == "P" and k <= spot - SPEC["offset"]]
    calls = [k for k, r in chain if r == "C" and k >= spot + SPEC["offset"]]
    if not puts or not calls:
        return None
    p, c, wing = max(puts), min(calls), SPEC["wing"]
    return [((c, "C"), -1), ((p, "P"), -1), ((c + wing, "C"), 1), ((p - wing, "P"), 1)]


def two_sided(q: dict | None) -> bool:
    return (
        bool(q)
        and q["bid"] is not None
        and q["ask"] is not None
        and q["ask"] >= q["bid"] >= 0
        and q["ask"] > 0
    )


def credit(chain: dict, legs: list, fill: str) -> float | None:
    """Per share, what the structure brings when sold: at the mid, or at the working price, halfway
    between the mid and the natural fill (the shorts' bids less the longs' asks). None when any leg
    is not two-sided."""
    qs = [(chain.get(k), n) for k, n in legs]
    if not all(two_sided(q) for q, _ in qs):
        return None
    mid = -sum(n * (q["bid"] + q["ask"]) / 2 for q, n in qs)
    natural = -sum(n * (q["bid"] if n < 0 else q["ask"]) for q, n in qs)
    return round(max(0.0, {"mid": mid, "model": (mid + natural) / 2}[fill]), 4)


def position_delta(chain: dict, legs: list) -> float | None:
    """The sold structure's delta in shares at entry; None when a leg's delta is not stored."""
    total = 0.0
    for k, n in legs:
        d = chain[k].get("delta")
        if d is None:
            return None
        total += n * d * 100.0
    return total


def settle(legs: list, s: float) -> tuple[float, int]:
    """What the sold structure owes per share at settlement price `s`, and how many legs finish in
    the money (each a settlement fee)."""
    owed, itm = 0.0, 0
    for (k, r), n in legs:
        v = max(0.0, s - k) if r == "C" else max(0.0, k - s)
        owed -= n * v
        itm += v > 0
    return round(owed, 4), itm


def session_row(day: str, entry: tuple[float, dict], close: float, rate: float, fill: str) -> dict | str:
    """One session as the kit reads it, or the reason it was skipped."""
    spot, chain = entry
    legs = condor_legs(chain, spot)
    if legs is None:
        return "no short strike"
    got = credit(chain, legs, fill)
    if got is None:
        return "a leg not two-sided"
    delta = position_delta(chain, legs)
    if delta is None:
        return "a leg's delta not stored"
    owed, itm = settle(legs, close)
    gross = round((got - owed) * 100, 2)
    cost = round(fees.ic_open_fee("SPX", 1, legs=4, sell_legs=2, ndigits=4) + fees.ic_expire_fee(itm), 2)
    bp = round((SPEC["wing"] - got) * 100, 2)
    return {
        "date": day,
        "net": round(gross - cost, 2),
        "cost": cost,
        "bp": bp,
        "days": 1,
        "rate": rate,
        "financed": ck.financed_delta(delta, spot, close, bp, rate, 1),
        "credit": round(got * 100, 2),
        "how": "settled",
        "itm": itm,
        "close_vs_spot": round(close - spot, 2),
    }


def trades(inputs: StoreInputs, conn, rep: core_progress.Reporter) -> common.Fills:
    """The condor's sessions at the working price (`model`) and at the mid, with the coverage counts
    and each skip's reason."""
    days = stored_sessions(conn)
    if inputs.smoke:
        days = days[: SPEC["smoke_sessions"]]
    inputs.sessions = len(days)
    public = inputs.closes if inputs.closes is not None else volindex.closes("SPX")
    closes = official_closes(conn, public)
    rate = inputs.rate or common.rate_reader(SPEC["rate_stale_days"])
    model, mid, eligible, skipped = [], [], [], []
    why: Counter = Counter()
    rep.split("sessions", [SPEC["symbol"] for _ in days], unit="days")
    for day in days:
        entry = load_entry(conn, day)
        if entry is None:
            why["no 15:55 quote"] += 1
        else:
            eligible.append(day)
            close = closes.get(day)
            got = "no official close" if close is None else session_row(day, entry, close, rate(day), "model")
            if isinstance(got, str):
                why[got] += 1
                skipped.append(day)
            else:
                model.append(got)
                mid.append(session_row(day, entry, close, got["rate"], "mid"))
        rep.advance("sessions", key=SPEC["symbol"], current=day)
    extra = {"coverage": {ARM: {"eligible": eligible, "skipped": skipped}}, "skips": dict(why)}
    return common.Fills(model={ARM: model}, mid={ARM: mid}, extra=extra)


# --------------------------------------------------------------------------- reported beside
def line(rows: list[dict]) -> dict:
    """One group's line: sessions, net, mean, the share that won."""
    if not rows:
        return {"n": 0}
    nets = [r["net"] for r in rows]
    return {
        "n": len(nets),
        "net": round(sum(nets), 2),
        "mean": round(statistics.fmean(nets), 2),
        "win_rate": round(sum(x > 0 for x in nets) / len(nets), 4),
    }


def unread(day: str) -> bool:
    """Whether item 58 did not read this session."""
    lo, hi = SPEC["read_before"]
    return day < lo or day > hi


def report(rows: list[dict]) -> dict:
    """Reported beside the verdict, never judged: the costs, the mean at 1.5 times costs, the worst
    sessions, the close's direction from the entry spot, legs in the money, and the part item 58
    read apart from the part it did not."""
    if not rows:
        return {"n": 0}
    extra_cost = SPEC["stress"] - 1.0
    return {
        **line(rows),
        "mean_credit": round(statistics.fmean(r["credit"] for r in rows), 2),
        "costs": round(sum(r["cost"] for r in rows), 2),
        "mean_at_stressed_costs": round(statistics.fmean(r["net"] - extra_cost * r["cost"] for r in rows), 2),
        "worst": [
            {"date": r["date"], "net": r["net"]}
            for r in sorted(rows, key=lambda r: r["net"])[: SPEC["worst"]]
        ],
        "close_above_spot": line([r for r in rows if r["close_vs_spot"] > 0]),
        "close_at_or_below_spot": line([r for r in rows if r["close_vs_spot"] <= 0]),
        "legs_in_the_money": dict(sorted(Counter(str(r["itm"]) for r in rows).items())),
        "read_by_item_58": line([r for r in rows if not unread(r["date"])]),
        "not_read_before": line([r for r in rows if unread(r["date"])]),
    }


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    """The kit's verdict block judged by RULE with the arm's one-line `why`, the shape the queue
    records a verdict from (`cherrypick.core.studyresult`), and what the declaration reports beside."""
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": common.LICENSE, "item": ITEM, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    doc["beside"] = {"read_before": list(SPEC["read_before"]), "skips": extra.get("skips") or {}}
    return doc


def main(argv: list[str] | None = None) -> int:
    """`study` (`--smoke`, `--out`), run by the kit (`common.step`): the progress file, the rows beside
    the result (`trades.jsonl`) and the result, a smoke marked."""
    args = cli.parse(argv, plan=False, description=__doc__.split("\n\n")[0])
    return common.step(args, ITEM, StoreSource(), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
