"""Item 129: the ladder's paper rules at real stock quotes, against holding the fund.

The declaration is research/edge-hypotheses-plan.md section 129; this script runs it. It reads the
stock minute store (`stock_minutes.db`, `cherrypick.backtest.stockfetch`): each fund's bid and ask
each minute and each session's end-of-day close, from 2021-01-04, as served (not split-adjusted).
Results are derived from licensed data and stay under the backtest results directory, never the repo.

**The rules are paper's, imported.** Every level, fill, target, size and money figure comes from
`cherrypick.ladder.rules`, the module the paper loop runs. This script drives them in
`paper_loop.run_once`'s order, one stored quote a minute standing for one tick: at each minute, fund
by fund in the machine's order, each arm sells first, then buys while the next level is through and a
slot is free (`once` one lot a session). A lot bought at a minute cannot sell at it. A half day takes
no new lot all day; what is held still sells. `close-reset` prices from the latest regular close:
the previous session's until the first quote at or after the session's close (16:00, 13:00 on a half
day), then the session's own stored close, its count of levels running from close to close.

**Splits** go through `cherrypick.backtest.study.splits` (`split_factors` over the committed
calendar): each session's factor turns its raw prices onto one basis, so a reference close, a held
lot's target (rounded up to the cent) and `chain`'s anchor carry across an ex-date, and a lot's money
is in its own buy terms.

**Rows.** One per arm per session, both funds pooled: `net` the change in the arm's book that
session (sold lots at `rules.money`'s net, open lots marked at the session's last usable in-hours
bid), `bp` the whole budget (funds x lots a fund x lot dollars), `days` the calendar days since the
previous session, `rate` the 3-month bill, `financed` the `hold` arm's net that session. `hold` is the
same budget in each fund's shares at constant dollars, marked at the same bids, at no cost.

- `study --smoke`: the sample (2021-01-04 to 2021-03-31), judged by nothing (`smoke.json`); refused
  unless some ladder arm bought a lot.
- `study`: the declared run (`results.json`): every stored session, the history judged by RULE.
"""

from __future__ import annotations

import bisect
import csv
import hashlib
import json
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from cherrypick.core import calendar as cal
from cherrypick.core import home, progress, treasury
from cherrypick.ladder import rules

from cherrypick.backtest.study import cli, common
from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run
from cherrypick.backtest.study import splits as study_splits

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data (the declaration's), on one row per arm per session.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 129},
    "delta": True,
    "splits": "yearly",
    "years": {
        "declared": "2026-12-09",
        "min_trades": 100,
        "baseline": "hold",
        "forward": {"sessions": 120, "min_trades": 120, "kill_z": -2.0, "drift_z": -1.0},
    },
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
    "coverage": {"max_skipped_share": 0.10},
}

#: Paper's settings (the ladder's `paper_loop.DEFAULTS`) and the replay's declared constants.
SPEC = {
    "lot_dollars": 1000.0,
    "min_shares": 3,
    "cap": 3,
    "cap_total": 6,
    "drop": rules.DROP,
    "gain": rules.GAIN,
    "hours": ("08:15", "20:00"),
    "regular": ("09:30", "16:00"),
    "min_regular_share": 0.90,
    "rate_stale_days": 10,
}

#: The funds, in the order the machine's tick reads them.
FUNDS = ("TQQQ", "SOXL")

#: arm: (entry rule, target rule), paper's six rule arms; `hold` is the baseline.
ARMS = {
    "once": ("once", "fixed"),
    "chain": ("chain", "fixed"),
    "session": ("session", "fixed"),
    "decay": ("once", "decay"),
    "session-decay": ("session", "decay"),
    "close-reset": ("close_reset", "fixed"),
}
HOLD = "hold"

#: The first stored session and the smoke's last.
FIRST = "2021-01-04"
SMOKE_THROUGH = "2021-03-31"

#: The research-queue chain: the sample of both funds first and the study on it (`smoke`), then
#: every session through the last finished one and the study.
CHAIN = (
    {
        "step": "fetch-sample",
        "kind": "fetch-stock-minutes",
        "task_args": {"symbols": ["TQQQ", "SOXL"], "from": "2021-01-04", "to": "2021-03-31", "workers": 2},
    },
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {
        "step": "fetch-minutes",
        "kind": "fetch-stock-minutes",
        "task_args": {"symbols": ["TQQQ", "SOXL"], "from": "2021-01-04", "to": "{last_session}",
                      "workers": 2},
    },
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)  # fmt: skip

NY = ZoneInfo("America/New_York")


# --------------------------------------------------------------------------- one fund-session
@dataclass
class Day:
    """One fund's session as the replay reads it: its in-hours usable quotes in time order (stamp,
    bid, ask), the previous session's close and the session's own (raw, as served), and its split
    factor (adjusted = raw x f)."""

    fund: str
    session: str
    ticks: list
    prev_close: float
    close: float | None
    f: float = 1.0
    prev_f: float = 1.0

    @property
    def ref(self) -> float:
        """The previous close in this session's prices: restated across an ex-date."""
        return self.prev_close * self.prev_f / self.f


def usable(bid, ask) -> bool:
    """A quote the replay reads: both sides there, positive and not crossed."""
    return bid is not None and ask is not None and bid > 0 and ask > 0 and bid <= ask


def in_hours(hhmm: str, hours: tuple[str, str]) -> bool:
    return hours[0] <= hhmm < hours[1]


def close_hhmm(session: str) -> str:
    return cal.session_close_hhmm(date.fromisoformat(session))


# --------------------------------------------------------------------------- an arm's book
@dataclass
class Lot:
    fund: str
    day: str
    stamp: str
    level: float
    price: float
    shares: int
    f: float
    window: str
    sold_day: str | None = None
    sold_stamp: str | None = None
    sell: float | None = None  # in the lot's own buy terms
    net: float | None = None
    fees: float | None = None


@dataclass
class Book:
    entry: str
    target: str
    hours: tuple[str, str]
    lots: list = field(default_factory=list)
    open: dict = field(default_factory=dict)  # fund -> [Lot]
    anchor: dict = field(default_factory=dict)  # fund -> chain's last buy, adjusted
    counts: dict = field(default_factory=dict)  # (fund, key) -> lots bought in the session or window
    unrealized: float = 0.0

    def held(self, fund: str) -> list:
        return self.open.setdefault(fund, [])

    def total_open(self) -> int:
        return sum(len(v) for v in self.open.values())


def lot_target(lot: Lot, target_rule: str, day: Day) -> float:
    """The lot's sell limit on `day`: paper's for its age, restated to the day's prices across a split
    (rounded up to the cent, so a restated order never sells on worse terms)."""
    age = rules.age_days(date.fromisoformat(lot.day), date.fromisoformat(day.session))
    t = rules.target(target_rule, cost=lot.price, shares=lot.shares, age=age, gain=SPEC["gain"])
    return t if day.f == lot.f else rules.ceil_cent(t * lot.f / day.f)


def _sells(book: Book, day: Day, stamp: str, bid: float, prev_bid: float | None) -> float:
    realized = 0.0
    held = book.held(day.fund)
    for lot in list(held):
        t = lot_target(lot, book.target, day)
        if bid >= t:
            fill = rules.sell_fill(t, bid, prev_bid)
            sell = fill if day.f == lot.f else fill * day.f / lot.f
            m = rules.money(lot.shares, lot.price, sell)
            lot.sold_day, lot.sold_stamp, lot.sell = day.session, stamp, sell
            lot.net, lot.fees = m["net_pnl"], m["fees"]
            realized += m["net_pnl"]
            held.remove(lot)
    if not held:
        book.anchor.pop(day.fund, None)
    return realized


def _window(book: Book, day: Day, hhmm: str) -> tuple[float, str]:
    """The reference and the key its levels are counted under: the session for `once`, `chain` and
    `session`; for `close_reset` the latest regular close, the previous session's until the session's
    own close posts."""
    if book.entry == "close_reset":
        if hhmm >= close_hhmm(day.session) and day.close is not None:
            return day.close, day.session
        return day.ref, cal.previous_trading_day(date.fromisoformat(day.session)).isoformat()
    return day.ref, day.session


def _buys(book: Book, day: Day, stamp: str, hhmm: str, ask: float, prev_ask: float | None) -> None:
    ref, key = _window(book, day, hhmm)
    held = book.held(day.fund)
    while True:
        n = book.counts.get((day.fund, key), 0)
        if book.entry == "once" and n:
            return
        anchor = book.anchor.get(day.fund)
        last_buy = None if anchor is None or book.entry != "chain" else round(anchor / day.f, 6)
        level = rules.buy_level(
            book.entry, ref_close=ref, last_buy=last_buy, drop=SPEC["drop"], bought_today=n
        )
        if level is None or ask > level:
            return
        if len(held) >= SPEC["cap"] or book.total_open() >= SPEC["cap_total"]:
            return
        shares = rules.lot_shares(SPEC["lot_dollars"], level)
        if shares < SPEC["min_shares"]:
            return
        fill = rules.buy_fill(level, ask, prev_ask)
        lot = Lot(day.fund, day.session, stamp, level, fill, shares, day.f, key)
        book.lots.append(lot)
        held.append(lot)
        book.counts[(day.fund, key)] = n + 1
        if book.entry == "chain":
            book.anchor[day.fund] = fill * day.f


def replay(sessions, funds=FUNDS, arms=None, hours=None) -> dict:
    """Paper's tick order over `sessions`, an iterable of (session, {fund: Day or None}) in order (None
    a fund-session skipped: its lots wait and nothing fills). Returns per arm its lots and its
    per-session rows' parts ({session: (realized, unrealized at the close)}), the hold arm's per-session
    net, and each fund's last mark per session."""
    arms = ARMS if arms is None else arms
    hours = SPEC["hours"] if hours is None else hours
    books = {a: Book(e, t, hours) for a, (e, t) in arms.items()}
    marks: dict[str, float] = {}  # fund -> last in-hours bid, adjusted
    out = {a: {} for a in arms}
    hold: dict[str, float] = {}
    budget = len(funds) * SPEC["cap"] * SPEC["lot_dollars"]
    for session, days in sessions:
        half = cal.is_early_close(date.fromisoformat(session))
        events = []
        for i, fund in enumerate(funds):
            day = days.get(fund)
            if day is None:
                continue
            for stamp, bid, ask in day.ticks:
                hhmm = stamp[11:16]
                if in_hours(hhmm, hours) and usable(bid, ask):
                    events.append((stamp, i, day, bid, ask))
        events.sort(key=lambda e: (e[0], e[1]))
        realized = dict.fromkeys(arms, 0.0)
        prev: dict[str, tuple[float, float]] = {}
        last_bid: dict[str, tuple[float, float]] = {}
        for stamp, _, day, bid, ask in events:
            hhmm = stamp[11:16]
            pb, pa = prev.get(day.fund, (None, None))
            for a, book in books.items():
                realized[a] += _sells(book, day, stamp, bid, pb)
                if not half:
                    _buys(book, day, stamp, hhmm, ask, pa)
            prev[day.fund] = (bid, ask)
            last_bid[day.fund] = (bid, day.f)
        net_hold = 0.0
        for fund, (bid, f) in last_bid.items():
            adj = bid * f
            if fund in marks:
                net_hold += budget / len(funds) * (adj / marks[fund] - 1.0)
            marks[fund] = adj
        hold[session] = round(net_hold, 2)
        for a, book in books.items():
            unreal = sum(
                lot.shares * (marks[lot.fund] / lot.f - lot.price)
                for lots in book.open.values()
                for lot in lots
                if lot.fund in marks
            )
            out[a][session] = (round(realized[a], 2), unreal)
    return {"books": books, "parts": out, "hold": hold}


def session_rows(result: dict, sessions: list[str], rate) -> dict[str, list[dict]]:
    """Each arm's rows, one a session, and `hold`'s: the book's change that session (what it sold,
    plus the change in its open lots' marks), on the whole budget, its financed side the hold arm's
    net. A session the replay did not see is a row at zero."""
    budget = len(FUNDS) * SPEC["cap"] * SPEC["lot_dollars"]
    out: dict[str, list[dict]] = {a: [] for a in [*result["parts"], HOLD]}
    last = dict.fromkeys(result["parts"], 0.0)
    before = None
    for s in sessions:
        prior = before or cal.previous_trading_day(date.fromisoformat(s)).isoformat()
        common = {
            "date": s,
            "bp": budget,
            "days": (date.fromisoformat(s) - date.fromisoformat(prior)).days,
            "rate": rate(s),
            "financed": result["hold"].get(s, 0.0),
        }
        out[HOLD].append({**common, "net": common["financed"]})
        for a, parts in result["parts"].items():
            realized, unreal = parts.get(s, (0.0, last[a]))
            out[a].append({**common, "net": round(realized + unreal - last[a], 2)})
            last[a] = unreal
        before = s
    return out


# --------------------------------------------------------------------------- the store
def factors(fund: str, sessions: list[str], calendar=None) -> dict[str, float]:
    """Each session's split factor from the committed calendar (`study.splits`)."""
    return dict(
        zip(
            sessions,
            study_splits.split_factors(sessions, study_splits.splits_for(fund, calendar)),
            strict=True,
        )
    )


def stamp_of(ts: float) -> str:
    return datetime.fromtimestamp(ts, NY).strftime("%Y-%m-%dT%H:%M:%S")


def day_rows(conn, fund: str, session: str) -> tuple[str | None, float | None, list]:
    """A fund-session's status, close and quotes: one seek by (symbol, session)."""
    row = conn.execute(
        "SELECT status, close FROM stock_days WHERE symbol = ? AND session = ?", (fund, session)
    ).fetchone()
    if row is None or row[0] != "complete":
        return (row[0] if row else None), None, []
    quotes = conn.execute(
        "SELECT ts, bid, ask FROM stock_quotes WHERE symbol = ? AND session = ? ORDER BY ts", (fund, session)
    ).fetchall()
    return row[0], row[1], [(stamp_of(ts), b, a) for ts, b, a in quotes]


def regular_share(ticks: list, session: str) -> float:
    """The share of the session's regular-hours minutes holding a usable quote."""
    lo, hi = SPEC["regular"][0], close_hhmm(session)
    want = (int(hi[:2]) * 60 + int(hi[3:])) - (int(lo[:2]) * 60 + int(lo[3:]))
    got = {t[0][11:16] for t in ticks if lo <= t[0][11:16] < hi and usable(t[1], t[2])}
    return len(got) / want if want else 0.0


def stored_sessions(conn, funds, first: str, through: str) -> list[str]:
    """The calendar's sessions from the first one with a reference through the last any fund holds
    (each fund's last complete day read backwards by key)."""
    lasts = [
        r[0]
        for fund in funds
        for r in conn.execute(
            "SELECT session FROM stock_days WHERE symbol = ? AND status = 'complete' "
            "ORDER BY session DESC LIMIT 1",
            (fund,),
        )
    ]
    if not lasts:
        return []
    last = min(max(lasts), through)
    out, d = [], cal.next_trading_day(date.fromisoformat(first))
    while d.isoformat() <= last:
        out.append(d.isoformat())
        d = cal.next_trading_day(d)
    return out


def read_days(
    conn, funds, sessions: list[str], rep: progress.Reporter, calendar=None, counts: dict | None = None
):
    """(session, {fund: Day or None}) in order, read one fund-session at a time, and each fund-session
    skipped recorded in `counts` (`skipped` by reason, `eligible`, `read`)."""
    counts = {} if counts is None else counts
    prior = cal.previous_trading_day(date.fromisoformat(sessions[0])).isoformat() if sessions else None
    span = [prior, *sessions] if prior else []
    f = {fund: factors(fund, span, calendar) for fund in funds}
    closes: dict[str, float | None] = {}
    for fund in funds:
        _, closes[fund], _ = day_rows(conn, fund, prior) if prior else (None, None, [])
    rep.split("sessions", [fund for _ in sessions for fund in funds], unit="days")
    previous = prior
    for s in sessions:
        out = {}
        for fund in funds:
            status, close, ticks = day_rows(conn, fund, s)
            counts.setdefault("eligible", []).append(s)
            reason = None
            if status != "complete":
                reason = "day not complete"
            elif closes[fund] is None:
                reason = "no reference close"
            elif regular_share(ticks, s) < SPEC["min_regular_share"]:
                reason = "too few regular-hours quotes"
            if reason:
                counts.setdefault("skipped", []).append(s)
                counts.setdefault("reasons", {}).setdefault(reason, 0)
                counts["reasons"][reason] += 1
                out[fund] = None
            else:
                out[fund] = Day(fund, s, ticks, closes[fund], close, f[fund][s], f[fund][previous])
            closes[fund] = close if status == "complete" else None
            rep.advance("sessions", key=fund, current=s)
        previous = s
        yield s, out


# --------------------------------------------------------------------------- bills
def bill_reader(fred_path: Path | None = None):
    """The 3-month bill on a session: `core.treasury` before it, else FRED's DGS3MO (item 95's); stale
    past `rate_stale_days`, the run stops rather than guess."""
    fred_path = fred_path or home.data_dir("public") / "fred" / "DGS3MO.csv"
    fred: list[tuple[str, float]] = []
    if fred_path.exists():
        with fred_path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                try:
                    fred.append((row["observation_date"], float(row["DGS3MO"])))
                except (KeyError, ValueError):
                    continue
    days = [d for d, _ in fred]
    seen: dict[str, float] = {}

    def rate(session: str) -> float:
        if session in seen:
            return seen[session]
        got = treasury.yield_before(session, "3m")
        if got is not None and (date.fromisoformat(session) - got[0]).days <= SPEC["rate_stale_days"]:
            seen[session] = got[1] / 100.0
            return seen[session]
        k = bisect.bisect_left(days, session) - 1
        if (
            k < 0
            or (date.fromisoformat(session) - date.fromisoformat(days[k])).days > SPEC["rate_stale_days"]
        ):
            raise SystemExit(f"no 3-month bill within {SPEC['rate_stale_days']} days before {session}")
        seen[session] = fred[k][1] / 100.0
        return seen[session]

    return rate


# --------------------------------------------------------------------------- reported, never judged
def lot_report(books: dict, before: str, fee_scales=(1.5, 2.0)) -> dict:
    """Per arm and fund over lots bought before `before` (the history): lots, closed, open at the
    end, the longest hold, the share sold the session it was bought, lots by the hour bought, and the
    closed lots' net with fees scaled (the fills unchanged)."""
    out = {}
    for a, book in books.items():
        per = {}
        for fund in FUNDS:
            lots = [x for x in book.lots if x.fund == fund and x.day < before]
            closed = [x for x in lots if x.sold_day is not None and x.sold_day < before]
            hours = {"pre_market": 0, "regular": 0, "after_hours": 0}
            for x in lots:
                hhmm = x.stamp[11:16]
                key = (
                    "pre_market"
                    if hhmm < "09:30"
                    else ("regular" if hhmm < close_hhmm(x.day) else "after_hours")
                )
                hours[key] += 1
            gross = [x.net + x.fees for x in closed]
            per[fund] = {
                "lots": len(lots),
                "closed": len(closed),
                "open_at_end": len(lots) - len(closed),
                "longest_hold_days": max(
                    (
                        rules.age_days(date.fromisoformat(x.day), date.fromisoformat(x.sold_day))
                        for x in closed
                    ),
                    default=0,
                ),
                "same_session_share": (sum(x.sold_day == x.day for x in closed) / len(closed))
                if closed
                else None,
                "by_hour": hours,
                "closed_net": round(sum(x.net for x in closed), 2),
                "closed_net_fees_scaled": {
                    str(k): round(sum(g - k * x.fees for g, x in zip(gross, closed, strict=True)), 2)
                    for k in fee_scales
                },
            }
        out[a] = per
    return out


def scorecards(arms: dict[str, list[dict]], books: dict, before: str) -> dict:
    """Each arm's scorecard over the history's sessions (`backtest.scorecard`): its session nets and
    the lots it bought each session. For reading; the rule decides the verdict."""
    from cherrypick.backtest import scorecard

    out = {}
    for a, rows in arms.items():
        bought: dict[str, int] = {}
        for lot in books[a].lots if a in books else []:
            bought[lot.day] = bought.get(lot.day, 0) + 1
        series = [{"session": r["date"], "net": r["net"], "trades": bought.get(r["date"], 0)}
                  for r in rows if r["date"] < before]  # fmt: skip
        out[a] = scorecard.scorecard(series)
    return out


def mde(arms: dict[str, list[dict]], before: str) -> dict:
    """The minimum detectable effect per arm at the planned sample (`core.robustness.planned_mde`),
    from the history rows' own spread: on the capital bar's measure (net less the bill) and the delta
    bar's (net less holding). Reported beside the verdict, never judged."""
    from cherrypick.core import robustness

    from cherrypick.backtest.study import checks

    out = {}
    for a, rows in arms.items():
        hist = [r for r in rows if r["date"] < before]
        if len(hist) < 2:
            out[a] = None
            continue
        capital = [r["net"] - checks.bill_on(r["bp"], r["rate"], r["days"]) for r in hist]
        delta = [r["net"] - r["financed"] for r in hist]
        out[a] = {
            "capital": robustness.planned_mde(capital, len(hist), paired=False),
            "delta": robustness.planned_mde(delta, len(hist)),
        }
    return out


def report(rows: list[dict]) -> dict:
    """Beside the verdict for one arm, over the rows its verdict read: sessions and net."""
    return {"sessions": len(rows), "net": round(sum(r["net"] for r in rows), 2)}


# --------------------------------------------------------------------------- the run
def fingerprint(conn, funds, sessions: list[str]) -> dict:
    """The store days read: symbol, session, minutes and when fetched (no price), hashed."""
    if not sessions:
        return {"days": 0, "sha256": None}
    marks = ",".join("?" * len(funds))
    rows = conn.execute(
        f"SELECT symbol, session, status, rows, fetched_at FROM stock_days WHERE symbol IN ({marks}) "
        "AND session >= ? AND session <= ? ORDER BY symbol, session",
        (*funds, cal.previous_trading_day(date.fromisoformat(sessions[0])).isoformat(), sessions[-1]),
    ).fetchall()
    blob = json.dumps([list(r) for r in rows]).encode()
    return {"days": len(rows), "sha256": hashlib.sha256(blob).hexdigest()}


def trades(conn, rep, *, through: str, rate, calendar=None) -> dict:
    """One run over every stored session through `through`: each arm's session rows, the coverage
    counts, the stored sessions, and the books (for what is reported)."""
    sessions = stored_sessions(conn, FUNDS, FIRST, through)
    counts: dict = {}
    result = replay(read_days(conn, FUNDS, sessions, rep, calendar, counts))
    arms = session_rows(result, sessions, rate)
    eligible, skipped = counts.get("eligible", []), counts.get("skipped", [])
    coverage = {a: {"eligible": list(eligible), "skipped": list(skipped)} for a in arms}
    return {
        "arms": arms,
        "coverage": coverage,
        "skip_reasons": counts.get("reasons", {}),
        "sessions": sessions,
        "books": result["books"],
    }


def regular_replay(conn, rep, sessions: list[str], rate, calendar=None) -> dict:
    """Reported, never judged: the same arms at regular hours only, their session rows' net."""
    result = replay(read_days(conn, FUNDS, sessions, rep, calendar), hours=SPEC["regular"])
    rows = session_rows(result, sessions, rate)
    before = RULE["years"]["declared"]
    return {
        a: round(sum(r["net"] for r in rs if r["date"] < before), 2) for a, rs in rows.items() if a != HOLD
    }


def result_doc(
    arms: dict[str, list[dict]], coverage: dict | None = None, sessions: list[str] | None = None
) -> dict:
    """The kit's verdict block judged by RULE with each arm's `why`, and what is reported beside it."""
    if coverage is None:
        coverage = {a: {"eligible": [r["date"] for r in rs], "skipped": []} for a, rs in arms.items()}
    if sessions is None:
        sessions = sorted({r["date"] for rs in arms.values() for r in rs})
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage, sessions=sessions))
    doc = {"licence": "derived from licensed vendor data: never commit or publish", "item": 129, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    return doc


def rows_file(arms: dict[str, list[dict]], doc: dict) -> list[dict]:
    """The rows file beside the result (`study.rows`): each arm's history rows, the part its verdict
    read; the forward part is the forward read's."""
    before = RULE["years"]["declared"]
    days = sorted(r["date"] for rows in arms.values() for r in rows if r["date"] < before)
    span = {"from": days[0], "through": days[-1]} if days else {"from": "", "through": ""}
    return kit_rows.lines(
        study="item129", block=doc, inputs=doc["inputs"], by_fill={"model": arms}, verdict_fill="model",
        judged=span,
    )  # fmt: skip


def store_conn():
    from cherrypick.backtest import paths, settings

    db = paths.vendor_dir(settings.load()) / "stock_minutes.db"
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


class Inputs:
    """The sessions the run reads (`stored_sessions`: half days kept, the smoke through
    SMOKE_THROUGH, the whole run through the last stored session) and the store days' fingerprint."""

    def __init__(self, sessions: list[str], smoke: bool):
        self.sessions, self.smoke = sessions, smoke

    def fingerprint(self, conn) -> dict:
        return fingerprint(conn, FUNDS, self.sessions)


class Source:
    """Item 129's source for `common.step`: the stock minute store, read-only. Nothing is planned."""

    plan = None

    def open(self, results: Path, smoke: bool) -> tuple[Inputs, sqlite3.Connection]:
        conn = store_conn()
        through = SMOKE_THROUGH if smoke else "9999-12-31"
        return Inputs(stored_sessions(conn, FUNDS, FIRST, through), smoke), conn


def kit_trades(rate):
    """`trades` as the kit calls it: the run, the regular-hours reading (not on a smoke), as `Fills`."""

    def run_it(inputs: Inputs, conn, rep) -> common.Fills:
        run = trades(conn, rep, through=SMOKE_THROUGH if inputs.smoke else "9999-12-31", rate=rate)
        if inputs.smoke and not any(book.lots for book in run["books"].values()):
            raise SystemExit("item 129 smoke: no ladder arm bought a lot on the sample")
        regular = None if inputs.smoke else regular_replay(conn, rep, run["sessions"], rate)
        return common.Fills(run["arms"], extra={"run": run, "regular": regular})

    return run_it


def full_doc(arms: dict[str, list[dict]], *, extra: dict) -> dict:
    """The result: RULE's verdict over the run's coverage, and what is reported beside it."""
    run = extra["run"]
    doc = result_doc(arms, run["coverage"], run["sessions"])
    doc["skip_reasons"] = run["skip_reasons"]
    doc["lots"] = lot_report(run["books"], RULE["years"]["declared"])
    for a, card in scorecards(arms, run["books"], RULE["years"]["declared"]).items():
        doc["arms"][a]["scorecard"] = card
    doc["planned_mde"] = mde(arms, RULE["years"]["declared"])
    if extra["regular"] is not None:
        doc["regular_hours_net"] = extra["regular"]
    doc["spec"] = {
        **SPEC,
        "hours": list(SPEC["hours"]),
        "regular": list(SPEC["regular"]),
        "funds": list(FUNDS),
    }
    return doc


def kit_rows_file(out: str | None):
    """The rows the kit writes. A forward read (`--out` to a file other than results.json) leaves the
    history's rows file as the study wrote it: its lines are handed back unchanged."""
    forward = out is not None and Path(out).name != "results.json"

    def lines(got: common.Fills, doc: dict) -> list[dict]:
        existing = Path(out).parent / kit_rows.FILE if forward else None
        if existing is not None and existing.exists():
            return [json.loads(x) for x in existing.read_text(encoding="utf-8").splitlines() if x]
        return rows_file(got.model, doc)

    return lines


def main(argv: list[str] | None = None) -> int:
    """`study` (`--smoke`, `--out`), run by the kit (`common.step`) on the stock minute store."""
    args = cli.parse(argv, plan=False, description=__doc__.split("\n\n")[0])
    return common.step(
        args, 129, Source(), trades=kit_trades(bill_reader()), result_doc=full_doc,
        rows_file=kit_rows_file(args.out),
    )  # fmt: skip


if __name__ == "__main__":
    sys.exit(main())
