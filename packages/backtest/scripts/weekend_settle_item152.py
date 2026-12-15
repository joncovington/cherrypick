"""Item 152: item 110's weekend put spread held to settlement, read once over every weekend from 2020.

The declaration is research/items/item152.md; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

One arm, `settle`: on each session D whose closure to the next trading day E spans a Saturday (a
Friday, or the Thursday before a Friday holiday; never an early close), from D's 15:50 ET quote of
the SPXW expiring E, sell the two-sided put below spot whose delta is nearest -0.40 and buy the put
25 points under it, one spread, held to E's official close and cash-settled. No stop, nothing
closed early.

The quotes come from the full set's near store, which holds no underlying price: the spot at entry
is the expiry's put-call parity forward from the same bar. E settles at the official SPX close: the
public daily file where it holds the day, else the same-day store's close when its source is the
index's end-of-day print.

- `study`: one run over every weekend entry from `SPEC["from"]`, judged by the declared RULE (the
  study kit's three bars, one read), written to `{results}/results.json` as the kit's verdict block.
- `study --smoke`: the first `SPEC["smoke_entries"]` entries, never a verdict.
"""

from __future__ import annotations

import sqlite3
import statistics
import sys
from collections import Counter
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import calendar as cal
from cherrypick.core import chaindelta, fees, volindex
from cherrypick.core import progress as core_progress

from cherrypick.backtest import paths, settings
from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import cli, common
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

ITEM = 152
ARM = "settle"

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run. A weekend entry that could not be
#: priced is skipped and counted: more than `coverage.max_skipped_share` of the entries is no verdict.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 152, "max_ratio": 2.0},
    "delta": True,
    "splits": [],
    "coverage": {"max_skipped_share": 0.10},
}

#: The structure and the window, as declared. `read_before` is the span item 110 read for this arm.
SPEC = {
    "symbol": "SPXW",
    "near": "SPX-near-1m.db",
    "closes": "SPX-60s-full.db",
    "from": "2020-01-03",
    "entry": "15:50",
    "short_delta": 0.40,
    "width": 25,
    "official": "thetadata:index_eod",
    "smoke_entries": 10,
    "rate_stale_days": 10,
    "stress": 1.5,
    "worst": 5,
    "read_before": ("2022-05-16", "2026-10-23"),
}

#: The costs config handed to core's slippage: stated here, so the home config cannot move a verdict.
COSTS: dict = {}

#: The research-queue chain. Nothing is fetched: the stores already hold the window.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


# --------------------------------------------------------------------------- the entries
def spans_saturday(day: str, expiration: str) -> bool:
    a, b = date.fromisoformat(day), date.fromisoformat(expiration)
    return any((a + timedelta(i)).weekday() == 5 for i in range(1, (b - a).days))


def weekend_expiry(day: str) -> str | None:
    """The next trading day when the closure to it spans a Saturday and `day` is a full session;
    None for every other session."""
    d = date.fromisoformat(day)
    if cal.is_early_close(d):
        return None
    e = cal.next_trading_day(d).isoformat()
    return e if spans_saturday(day, e) else None


def entries(sessions: list[str]) -> list[tuple[str, str]]:
    """Every (entry session, expiry) the rule takes, by the calendar alone."""
    return [(d, e) for d in sessions if (e := weekend_expiry(d)) is not None]


# --------------------------------------------------------------------------- the source
class StoreInputs:
    """What the kit's step holds: where the closes are read, and the official closes and the bill's
    rate when a test sets them (a run reads the public SPX file, the same-day store and the Treasury
    file)."""

    def __init__(
        self,
        smoke: bool,
        closes_db: Path | None = None,
        closes: dict[str, float] | None = None,
        rate: Callable[[str], float] | None = None,
    ):
        self.smoke = smoke
        self.closes_db = closes_db
        self.closes = closes
        self.rate = rate
        self.entries = 0

    def fingerprint(self, conn=None) -> dict:
        return {"stores": [SPEC["near"], SPEC["closes"]], "entries": self.entries, "from": SPEC["from"]}


class StoreSource:
    """The kit's source for a study that reads the near store itself: nothing planned."""

    plan = None

    def open(self, results: Path, smoke: bool) -> tuple[StoreInputs, sqlite3.Connection]:
        vendor = paths.vendor_dir(settings.load(None))
        conn = sqlite3.connect(f"file:{(vendor / SPEC['near']).as_posix()}?mode=ro", uri=True)
        return StoreInputs(smoke, vendor / SPEC["closes"]), conn


def official_closes(closes_db: Path, public: dict[str, float]) -> dict[str, float]:
    """Each session's official SPX close: the public file's, and past its end the same-day store's
    own where its source is the index's end-of-day print."""
    out = {d: float(c) for d, c in public.items() if d >= SPEC["from"]}
    conn = sqlite3.connect(f"file:{closes_db.as_posix()}?mode=ro", uri=True)
    try:
        for day, close in conn.execute(
            "SELECT trade_date, close FROM daily_closes "
            "WHERE symbol = 'SPX' AND source = ? AND trade_date >= ?",
            (SPEC["official"], SPEC["from"]),
        ):
            out.setdefault(day, float(close))
    finally:
        conn.close()
    return out


def stored_sessions(conn: sqlite3.Connection) -> list[str]:
    """The sessions the near store was asked for, from its request log (never a scan of the quotes)."""
    return [
        d
        for (d,) in conn.execute(
            "SELECT DISTINCT session FROM intraday_chain_requests WHERE symbol = ? AND session >= ? "
            "ORDER BY session",
            (SPEC["symbol"], SPEC["from"]),
        )
    ]


def load_chain(conn: sqlite3.Connection, day: str, expiration: str) -> dict:
    """{(strike, right): quote} from the entry bar of `expiration` on `day`, read by key."""
    return {
        (float(k), "P" if str(r).upper().startswith("P") else "C"): {"bid": b, "ask": a, "delta": dl}
        for k, r, b, a, dl in conn.execute(
            "SELECT strike, right, bid, ask, delta FROM intraday_chain_quotes "
            "WHERE symbol = ? AND session = ? AND expiration = ? AND bar = ?",
            (SPEC["symbol"], day, expiration, SPEC["entry"]),
        )
    }


# --------------------------------------------------------------------------- pricing (item 110's)
def two_sided(q: dict | None) -> bool:
    """Quoted on both sides, a zero bid allowed: a far long put can bid nothing and still be bought."""
    return (
        bool(q)
        and q["bid"] is not None
        and q["ask"] is not None
        and q["ask"] >= q["bid"] >= 0
        and q["ask"] > 0
    )


def spot_of(chain: dict) -> float | None:
    """The bar's spot: the expiry's put-call parity forward (the near store holds no underlying)."""
    return chaindelta.forward_from_parity(
        {"strike": k, "right": r, "bid": q["bid"], "ask": q["ask"]}
        for (k, r), q in chain.items()
        if two_sided(q)
    )


def pick_short(chain: dict, spot: float, target: float) -> float | None:
    """The two-sided put below spot whose delta is nearest -`target`."""
    best = None
    for (k, r), q in chain.items():
        if r != "P" or k >= spot or q.get("delta") is None or not two_sided(q):
            continue
        gap = abs(q["delta"] + target)
        if best is None or gap < best[0] or (gap == best[0] and k > best[1]):
            best = (gap, k)
    return None if best is None else best[1]


def spread_legs(short: float, width: float) -> list[tuple[tuple[float, str], int]]:
    """Short the put at `short`, long the put `width` points under it, signed as held."""
    return [((short, "P"), -1), ((short - width, "P"), 1)]


def quotes_for(chain: dict, legs: list) -> list[dict] | None:
    """Each leg's quote, or None unless every leg is two-sided and carries a delta (the control needs it)."""
    qs = [chain.get(k) for k, _ in legs]
    return qs if all(two_sided(q) and q.get("delta") is not None for q in qs) else None


def credit_at(qs: list[dict], legs: list, fill: str) -> tuple[float, float]:
    """(price per share, slippage $) to sell the spread: `model` is the mid less core's slippage,
    `mid` the mid alone."""
    mid = -sum(n * (q["bid"] + q["ask"]) / 2 for q, (_, n) in zip(qs, legs, strict=True))
    slip = fees.slippage_dollars(qs, 1, COSTS, symbol="SPX") if fill == "model" else 0.0
    return mid, slip


def owed_at(legs: list, s: float) -> tuple[float, int]:
    """What the short spread's holder owes per share at settlement, and the in-the-money legs."""
    owed, itm = 0.0, 0
    for (k, _), n in legs:
        v = max(0.0, k - s)
        owed -= n * v
        itm += v > 0
    return owed, itm


def position_delta(qs: list[dict], legs: list) -> float:
    """The spread's delta in index shares at entry, from each leg's quoted (signed) delta."""
    return sum(n * q["delta"] * 100.0 for q, (_, n) in zip(qs, legs, strict=True))


def entry_row(day: str, expiration: str, chain: dict, settle: float, rate: float, fill: str) -> dict | str:
    """One weekend entry as the kit reads it, in whole-position dollars, or the reason it was skipped."""
    if not chain:
        return "no entry quote"
    spot = spot_of(chain)
    if spot is None:
        return "no spot at entry"
    short = pick_short(chain, spot, SPEC["short_delta"])
    if short is None:
        return "no short put"
    legs = spread_legs(short, SPEC["width"])
    qs = quotes_for(chain, legs)
    if qs is None:
        return "long put not two-sided or without a delta"
    credit, slip = credit_at(qs, legs, fill)
    if credit <= 0 or credit >= SPEC["width"]:
        return "credit outside the width"
    owed, itm = owed_at(legs, settle)
    cost = fees.ic_open_fee("SPX", 1, legs=2, sell_legs=1, ndigits=4) + slip + fees.ic_expire_fee(itm)
    bp = round((SPEC["width"] - credit) * 100.0, 2)
    days = (date.fromisoformat(expiration) - date.fromisoformat(day)).days
    return {
        "date": day,
        "net": round((credit - owed) * 100.0 - cost, 2),
        "cost": round(cost, 2),
        "bp": bp,
        "days": days,
        "rate": rate,
        "financed": ck.financed_delta(position_delta(qs, legs), spot, settle, bp, rate, days),
        "credit": round(credit * 100.0, 2),
        "how": f"settled {itm} itm",
        "itm": itm,
        "short": short,
    }


def trades(inputs: StoreInputs, conn, rep: core_progress.Reporter) -> common.Fills:
    """The spread's weekend entries at the verdict fill (`model`) and at the mid, with the coverage
    counts and each skip's reason. An entry whose expiry falls after the last official close held has
    not settled and is not an entry."""
    public = inputs.closes if inputs.closes is not None else volindex.closes("SPX")
    closes = official_closes(inputs.closes_db, public) if inputs.closes is None else dict(public)
    last = max(closes, default="")
    todo = [(d, e) for d, e in entries(stored_sessions(conn)) if e <= last]
    if inputs.smoke:
        todo = todo[: SPEC["smoke_entries"]]
    inputs.entries = len(todo)
    rate = inputs.rate or common.rate_reader(SPEC["rate_stale_days"])
    model, mid, skipped = [], [], []
    why: Counter = Counter()
    rep.split("entries", ["SPX" for _ in todo], unit="weekends")
    for day, expiration in todo:
        settle = closes.get(expiration)
        if settle is None:
            got: dict | str = "no official close at expiry"
        else:
            chain = load_chain(conn, day, expiration)
            got = entry_row(day, expiration, chain, settle, rate(day), "model")
        if isinstance(got, str):
            why[got] += 1
            skipped.append(day)
        else:
            model.append(got)
            mid.append(entry_row(day, expiration, chain, settle, got["rate"], "mid"))
        rep.advance("entries", key="SPX", current=day)
    extra = {"coverage": {ARM: {"eligible": [d for d, _ in todo], "skipped": skipped}}, "skips": dict(why)}
    return common.Fills(model={ARM: model}, mid={ARM: mid}, extra=extra)


# --------------------------------------------------------------------------- reported beside
def line(rows: list[dict]) -> dict:
    """One group's line: entries, net, mean, the share that won, and the mean financed delta beside."""
    if not rows:
        return {"n": 0}
    nets = [r["net"] for r in rows]
    return {
        "n": len(nets),
        "net": round(sum(nets), 2),
        "mean": round(statistics.fmean(nets), 2),
        "win_rate": round(sum(x > 0 for x in nets) / len(nets), 4),
        "mean_financed_delta": round(statistics.fmean(r["financed"] for r in rows), 2),
    }


def unread(day: str) -> bool:
    """Whether item 110 did not read this entry."""
    lo, hi = SPEC["read_before"]
    return day < lo or day > hi


def report(rows: list[dict]) -> dict:
    """Reported beside the verdict, never judged: costs, the mean at 1.5 times costs, the worst
    entries with their financed delta, the closure's length, legs in the money, and the part item 110
    read apart from the part it did not."""
    if not rows:
        return {"n": 0}
    extra_cost = SPEC["stress"] - 1.0
    worst = sorted(rows, key=lambda r: r["net"])[: SPEC["worst"]]
    return {
        **line(rows),
        "mean_credit": round(statistics.fmean(r["credit"] for r in rows), 2),
        "costs": round(sum(r["cost"] for r in rows), 2),
        "mean_at_stressed_costs": round(statistics.fmean(r["net"] - extra_cost * r["cost"] for r in rows), 2),
        "worst": [{"date": r["date"], "net": r["net"], "financed": r["financed"]} for r in worst],
        "three_day_closures": line([r for r in rows if r["days"] == 3]),
        "longer_closures": line([r for r in rows if r["days"] > 3]),
        "legs_in_the_money": dict(sorted(Counter(str(r["itm"]) for r in rows).items())),
        "read_by_item_110": line([r for r in rows if not unread(r["date"])]),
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
