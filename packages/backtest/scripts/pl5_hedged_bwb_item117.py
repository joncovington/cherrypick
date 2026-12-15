"""Item 117: a video's hedged put broken-wing butterfly on SPX: does it earn its keep after costs, on
the capital it ties up?

The declaration is research/items/item117.md; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

- `plan`: write the intraday requests this study reads (`{results}/intraday_requests.json`): the full
  set's long part for SPX, every session from the set's first through the last finished one, so a
  window the set has fetched is complete at once.
- `sample`: write the first `SAMPLE_SESSIONS` sessions of the plan, every request of each, to
  `{results}/sample_requests.json`, fetched first for the smoke.
- `study`: one run over the whole history, judged by the declared RULE (the kit's yearly rule) and
  the gates beside it (`JUDGED`), written to `{results}/results.json`; `--smoke` runs on the sample.

It reads `SPX-long-5m.db` only through the windows its own requests file names (`Windows`): the kit's
`Inputs` reads the end-of-day store, and this is the same discipline on the intraday one.
"""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from cherrypick.core import bs, chaindelta, fees, progress
from cherrypick.core import calendar as cal
from cherrypick.core.jsonio import write_text_atomic
from cherrypick.core.stats import mean_sd

from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import reported as kit_reported
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run
from cherrypick.backtest.study.inputs import Undeclared

ITEM = 117

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 117},
    # The declared deltas net to about zero at entry (-0.30 + 2 x 0.18 - 2 x 0.03): the financed-delta
    # bar would subtract nothing, so it is not applicable; the hard years read the directional rival.
    "delta": False,
    "splits": "yearly",
    "years": {
        "declared": "2026-12-07",
        "min_trades": 20,
        "baseline": "bwb",
        "forward": {"sessions": 60, "min_trades": 10, "kill_z": -2.0, "drift_z": -1.0},
    },
    "holm": {"alpha": 0.05, "bars": ["capital"]},
    "coverage": {"max_skipped_share": 0.10},
}

#: Judged by this script beside the kit's block, on the history (`gate`): the capital bar's t with
#: `arm`'s trades first averaged per expiry, the capital bar at `cost_stress` times fees and slippage
#: (the base run's exits held), and each history year's full sessions with a priceable entry. A kit
#: pass that fails the first two is a fail; a year under `year_coverage` makes every arm the bars did
#: not fail no verdict (as the kit's own coverage key does).
JUDGED = {"arm": "pl5", "expiry_t_bar": 2.0, "cost_stress": 1.5, "year_coverage": 0.90}

#: The research-queue chain. The sample (whole sessions, `SAMPLE_SESSIONS`) is fetched first and the
#: study runs on it (`smoke`), so a crash or an arm that judges no trades shows in minutes (#1072).
#: The intraday fetch takes no `limit`, so the sample is a requests file of its own, written by a
#: step that declares it (the queue makes a placeholder only for an earlier step's declared output).
CHAIN = (
    {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/intraday_requests.json"},
    {"step": "sample", "kind": "script", "args": ["sample"], "output": "{results}/sample_requests.json"},
    {
        "step": "fetch-sample",
        "kind": "fetch-intraday-chains",
        "task_args": {"requests": "{results}/sample_requests.json", "workers": 2},
    },
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {
        "step": "fetch-chains",
        "kind": "fetch-intraday-chains",
        "task_args": {"requests": "{results}/intraday_requests.json", "workers": 2},
        "repeat": 2,
    },
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)

SYMBOL = "SPX"
#: The smoke's sample: the plan's first this many sessions, every expiry of each.
SAMPLE_SESSIONS = 60

# -- the declared trade
ENTRY_BAR = "11:30"
DTE_TARGET, DTE_LO, DTE_HI = 100, 80, 120
TARGETS = {"upper": -0.30, "short": -0.18, "lower": -0.03}
TAKE, STOP, HOLD_DAYS = 250.0, -1000.0, 60
SLOTS = 2
#: Each arm's quantity on the three strikes: +1/-2/+2, and the plain fly +1/-2/+1.
ARMS = {"pl5": {"upper": 1, "short": -2, "lower": 2}, "bwb": {"upper": 1, "short": -2, "lower": 1}}
#: The verdict fill: an eighth of each leg's spread, capped at its share of the mid (`core.fees`),
#: pinned so a later change to the suite's default does not move this study.
COSTS = {"tastytrade_costs": {"slippage_frac_of_spread": 0.125}}
#: Hours from the 11:30 ET entry to the AM settlement (09:30 ET on expiry day), as a day fraction.
SETTLE_SHIFT_DAYS = 2 / 24
RATE_STALE_DAYS = 10
#: The portfolio-margin reading reported beside the verdict: SPX moves over which the worst loss is
#: taken, each leg at its entry vol, time held fixed.
PM_MOVES = tuple(m / 100 for m in range(-8, 7))


def out_dir() -> Path:
    from cherrypick.backtest import paths

    d = paths.results_dir() / "research" / "item117"
    d.mkdir(parents=True, exist_ok=True)
    return d


# --------------------------------------------------------------------------- the plan


def requests(through: str) -> dict:
    """The intraday windows the study reads: the full set's long part for SPX from its first session
    through `through`, the same requests the set asks for, into the same store."""
    from cherrypick.backtest import fullset

    return fullset.long_requests(SYMBOL, fullset.START, through)


def sample(doc: dict, sessions: int = SAMPLE_SESSIONS) -> dict:
    """The requests of the plan's first `sessions` sessions, whole: a session cut between its expiries
    would offer the replay a monthly that is not the one the rule picks."""
    keep = sorted({r["session"] for r in doc["requests"]})[:sessions]
    last = keep[-1] if keep else ""
    return {**doc, "requests": [r for r in doc["requests"] if r["session"] <= last]}


def last_session() -> str:
    """The last finished session: the trading day before today, ET (as the full set plans it)."""
    from cherrypick.core import clock

    return cal.previous_trading_day(clock.now_et().date()).isoformat()


# --------------------------------------------------------------------------- the store, by its windows


def grid(start: str, end: str, minutes: int) -> list[str]:
    """The "HH:MM" bars from `start` through `end`, every `minutes`."""
    h, mm = map(int, start.split(":"))
    t, last = h * 60 + mm, int(end[:2]) * 60 + int(end[3:])
    out = []
    while t <= last:
        out.append(f"{t // 60:02d}:{t % 60:02d}")
        t += minutes
    return out


class Windows:
    """The intraday windows one study declared, read from its requests file (`intradayfetch`'s
    format). Every read names a session, expiry and bar inside one of them; anything else is
    refused, so the study never reads what another fetch put in the store."""

    def __init__(self, requests_file: Path | str):
        from cherrypick.backtest import intradayfetch

        self.file = Path(requests_file)
        self.store = intradayfetch.request_store(self.file)
        self.keys, _ranges = intradayfetch.read_request_file(self.file)
        roots = {k[0] for k in self.keys}
        steps = {k[5] for k in self.keys}
        if len(roots) != 1 or len(steps) != 1:
            raise SystemExit(f"{self.file.name} names more than one root or interval: {roots} {steps}")
        self.root, self.step = roots.pop(), int(steps.pop().rstrip("m"))
        self.by_session: dict[str, dict[str, tuple[str, str]]] = {}
        for _sym, day, exp, start, end, _interval in self.keys:
            self.by_session.setdefault(day, {})[exp] = (start, end)

    def sessions(self) -> list[str]:
        return sorted(self.by_session)

    def expiries(self, session: str) -> list[str]:
        return sorted(self.by_session.get(session, {}))

    def _window(self, session: str, expiry: str) -> tuple[str, str]:
        w = self.by_session.get(session, {}).get(expiry)
        if w is None:
            raise Undeclared(f"{self.root} {expiry} on {session} is not in {self.file.name}")
        return w

    def chain_at(self, conn: sqlite3.Connection, session: str, expiry: str, bar: str) -> list[dict]:
        """Every quote of one expiry at one bar (both rights), by key."""
        start, end = self._window(session, expiry)
        if not start <= bar <= end:
            raise Undeclared(f"{bar} is outside the {session} window of {expiry}")
        rows = conn.execute(
            "SELECT strike, right, bid, ask, underlying FROM intraday_chain_quotes "
            "WHERE symbol = ? AND session = ? AND expiration = ? AND bar = ?",
            (self.root, session, expiry, bar),
        ).fetchall()
        return [
            {"strike": float(k), "right": "C" if str(r).upper().startswith("C") else "P", "bid": b, "ask": a,
             "underlying": u}
            for k, r, b, a, u in rows
        ]  # fmt: skip

    def marks(
        self, conn: sqlite3.Connection, session: str, expiry: str, strikes: list[float], after: str = ""
    ) -> dict[str, dict]:
        """One session's put quotes on `strikes` at each bar after `after`, by bar: `{bar: {"bar",
        "legs": {strike: quote}, "underlying": float | None}}`. Read by key, each bar of the window's grid and
        each strike, never by a range that reads the rest of the chain."""
        start, end = self._window(session, expiry)
        bars = [b for b in grid(start, end, self.step) if b > after]
        out: dict[str, dict] = {}
        if not bars or not strikes:
            return out
        for bar, k, b, a, u in conn.execute(
            "SELECT bar, strike, bid, ask, underlying FROM intraday_chain_quotes "
            f"WHERE symbol = ? AND session = ? AND expiration = ? AND bar IN ({','.join('?' * len(bars))}) "
            f"AND strike IN ({','.join('?' * len(strikes))}) AND UPPER(right) IN ('PUT', 'P')",
            (self.root, session, expiry, *bars, *strikes),
        ):
            slot = out.setdefault(bar, {"bar": bar, "legs": {}, "underlying": None})
            slot["legs"][float(k)] = {"bid": b, "ask": a}
            if u is not None:
                slot["underlying"] = u
        return dict(sorted(out.items()))

    def fingerprint(self, conn: sqlite3.Connection) -> dict:
        """What the declared windows hold now, from the store's request records: each window's status
        and the rows and bars written for it. A window is written whole, in one transaction, under its
        own key (`intradayfetch.write_window`), and every writer of this store asks for the full set's
        windows, so its record counts what this study can read without a scan of the store. Counts
        only, and a hash of them."""
        import hashlib

        per = []
        for sym, day, exp, start, end, interval in self.keys:
            r = conn.execute(
                "SELECT status, rows, bars FROM intraday_chain_requests WHERE symbol = ? AND session = ? "
                'AND expiration = ? AND start = ? AND "end" = ? AND interval = ?',
                (sym, day, exp, start, end, interval),
            ).fetchone()
            per.append([sym, day, exp, start, end, interval, *(r if r else ("missing", 0, 0))])
        digest = hashlib.sha256(json.dumps(per, separators=(",", ":")).encode()).hexdigest()
        return {
            "method": "request records",
            "requests": self.file.name,
            "windows": len(per),
            "complete": sum(1 for p in per if p[6] == "complete"),
            "rows": sum(int(p[7]) for p in per),
            "sha256": digest,
            "stored": sorted({p[1] for p in per if p[6] == "complete"}),
        }


def chain_store(store: str) -> sqlite3.Connection:
    from cherrypick.backtest import intradayfetch, settings

    db = intradayfetch.db_path(settings.load(), store)
    return sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)


def bill_reader():
    """The 3-month bill before a session; stale past RATE_STALE_DAYS the run stops rather than guess."""
    from cherrypick.core import treasury

    seen: dict[str, float] = {}

    def rate(session: str) -> float:
        if session not in seen:
            got = treasury.yield_before(session, "3m")
            if got is None or (date.fromisoformat(session) - got[0]).days > RATE_STALE_DAYS:
                raise SystemExit(f"no 3-month bill within {RATE_STALE_DAYS} days before {session}")
            seen[session] = got[1] / 100.0
        return seen[session]

    return rate


# --------------------------------------------------------------------------- pricing


def two_sided(q: dict | None) -> bool:
    return bool(q) and q.get("bid") is not None and q.get("ask") is not None and 0 < q["bid"] <= q["ask"]


def mid(q: dict) -> float:
    return (q["bid"] + q["ask"]) / 2


def days_between(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def pick_expiry(session: str, expiries: list[str]) -> str | None:
    """The monthly whose calendar days out are nearest `DTE_TARGET`, inside the declared range; the
    further one on a tie."""
    ok = [e for e in expiries if DTE_LO <= days_between(session, e) <= DTE_HI]
    if not ok:
        return None
    return min(ok, key=lambda e: (abs(days_between(session, e) - DTE_TARGET), -days_between(session, e)))


@dataclass
class Entry:
    """One session's priced entry: the expiry, the three strikes, their quotes, deltas and vols at the
    entry bar, the parity forward and the underlying."""

    session: str
    expiry: str
    strikes: dict[str, float]
    quotes: dict[str, dict]
    deltas: dict[str, float]
    vols: dict[str, float]
    forward: float
    years: float
    underlying: float | None


def entry_for(session: str, expiry: str, rows: list[dict]) -> tuple[Entry | None, str]:
    """The declared strikes on one chain at the entry bar, or (None, why). Delta is `core.chaindelta`'s
    from the bar's mids against the parity forward, zero rate; the further-out strike on a tie."""
    years = (days_between(session, expiry) - SETTLE_SHIFT_DAYS) / 365.0
    if not rows:
        return None, "no chain at the entry bar"
    forward = chaindelta.forward_from_parity(rows)
    if forward is None:
        return None, "no parity forward"
    greeks = chaindelta.computed_greeks(rows, years=years)
    puts = [
        (r, d, iv) for r, (d, iv) in zip(rows, greeks, strict=True)
        if r["right"] == "P" and d is not None and two_sided(r)
    ]  # fmt: skip
    if not puts:
        return None, "no two-sided put"
    chosen = {
        name: min(puts, key=lambda p, t=target: (abs(p[1] - t), p[0]["strike"]))
        for name, target in TARGETS.items()
    }
    k = {name: c[0]["strike"] for name, c in chosen.items()}
    if not k["upper"] > k["short"] > k["lower"]:
        return None, "strikes not distinct"
    under = next((r["underlying"] for r in rows if r.get("underlying")), None)
    return Entry(
        session, expiry, k, {n: c[0] for n, c in chosen.items()}, {n: c[1] for n, c in chosen.items()},
        {n: c[2] for n, c in chosen.items()}, forward, years, under,
    ), ""  # fmt: skip


def leg_cost(quotes: dict[str, dict], qty: dict[str, int]) -> tuple[float, float]:
    """(slippage, spread) in dollars over the legs at their quantities: the verdict fill, and the whole
    bid-ask width (for the halfway-to-natural reading)."""
    slip = sum(fees.slippage_dollars([quotes[n]], abs(q), COSTS, symbol=SYMBOL) for n, q in qty.items())
    spread = sum(abs(q) * (quotes[n]["ask"] - quotes[n]["bid"]) * 100 for n, q in qty.items())
    return slip, spread


def value(quotes: dict[str, dict], qty: dict[str, int]) -> float:
    """The position at mids, signed (long positive), in dollars."""
    return sum(q * mid(quotes[n]) * 100 for n, q in qty.items())


def fees_for(qty: dict[str, int], opening: bool) -> float:
    """SPX fees for the whole position: per contract on every leg, TAF on the contracts sold."""
    contracts = sum(abs(q) for q in qty.values())
    sold = sum(abs(q) for q in qty.values() if (q < 0) == opening)
    fn = fees.ic_open_fee if opening else fees.ic_close_fee
    return fn(SYMBOL, 1, legs=contracts, sell_legs=sold, ndigits=4)


def max_loss(strikes: dict[str, float], debit: float) -> float:
    """The declared defined-risk buying power: (2 x short - upper - lower) x 100 plus the debit."""
    return (2 * strikes["short"] - strikes["upper"] - strikes["lower"]) * 100 + debit


def pm_loss(e: Entry, qty: dict[str, int]) -> float:
    """The worst loss over `PM_MOVES` of the forward, each leg at its entry vol, time unchanged: the
    portfolio-margin reading reported beside the verdict, never judged."""

    def at(f: float) -> float:
        return sum(q * bs.price(f, e.strikes[n], e.years, e.vols[n], "P", 0.0) * 100 for n, q in qty.items())

    # Against the model's own value at no move, so a stale or wide mid is not read as a loss.
    now = at(e.forward)
    return -min(0.0, *(at(e.forward * (1 + m)) - now for m in PM_MOVES))


def adverse(entry_quote: dict, strike: float, qty: int, spot: float) -> dict:
    """An exit leg with no two-sided quote: a short at intrinsic plus its entry spread, a long at
    intrinsic less it, never below zero; returned as a zero-width quote at that price."""
    width = entry_quote["ask"] - entry_quote["bid"]
    px = max(0.0, bs.intrinsic(spot, strike, "P") + (width if qty < 0 else -width))
    return {"bid": px, "ask": px}


# --------------------------------------------------------------------------- the replay


@dataclass
class Position:
    entry: Entry
    slot: int
    due: str  # the first session 60 or more calendar days after entry: closed at its entry bar
    debit: dict[str, float] = field(default_factory=dict)  # per arm: mid value plus entry slippage
    open_costs: dict[str, dict] = field(default_factory=dict)


def open_position(e: Entry, slot: int, due: str) -> Position:
    p = Position(e, slot, due)
    for arm, qty in ARMS.items():
        slip, spread = leg_cost(e.quotes, qty)
        p.debit[arm] = value(e.quotes, qty) + slip
        p.open_costs[arm] = {"slippage": slip, "spread": spread, "fees": fees_for(qty, opening=True)}
    return p


def trigger_pnl(p: Position, legs: dict[float, dict]) -> float | None:
    """`pl5`'s mark P&L at a bar (each leg at its mid, against the entry fill, fees aside), or None
    when a leg lacks a two-sided quote there (the bar is not checked)."""
    quotes = {}
    for n, k in p.entry.strikes.items():
        q = legs.get(k)
        if not two_sided(q):
            return None
        quotes[n] = q
    return value(quotes, ARMS["pl5"]) - p.debit["pl5"]


def close_trades(p: Position, bar_session: str, bar: dict, reason: str, rate: float) -> dict[str, dict]:
    """Both arms' trades closed at one bar (the plain fly mirrors `pl5`'s entry and exit), each with the
    kit's fields and what is reported beside the verdict."""
    spot = bar.get("underlying") or p.entry.underlying or p.entry.forward
    quotes, forced = {}, []
    for n, k in p.entry.strikes.items():
        q = bar["legs"].get(k)
        if two_sided(q):
            quotes[n] = q
        else:
            forced.append(n)
            quotes[n] = adverse(p.entry.quotes[n], k, ARMS["pl5"][n], spot)
    held = days_between(p.entry.session, bar_session)
    out = {}
    for arm, qty in ARMS.items():
        slip, spread = leg_cost(quotes, qty)
        close_fee = fees_for(qty, opening=False)
        oc = p.open_costs[arm]
        gross = value(quotes, qty) - slip - p.debit[arm]
        net = gross - oc["fees"] - close_fee
        cost = oc["fees"] + close_fee + oc["slippage"] + slip
        bp = max_loss(p.entry.strikes, p.debit[arm])
        out[arm] = {
            "date": p.entry.session, "exit": bar_session, "exit_bar": bar.get("bar"),
            "net": round(net, 2), "bp": round(bp, 2),
            "days": held, "rate": rate, "expiry": p.entry.expiry, "slot": p.slot, "reason": reason,
            "fees": round(oc["fees"] + close_fee, 2), "slippage": round(oc["slippage"] + slip, 2),
            "spread": round(oc["spread"] + spread, 2), "cost": round(cost, 2),
            "mark": round(value(quotes, qty) - p.debit[arm], 2), "forced_legs": forced,
            "spot_in": p.entry.underlying, "spot_out": spot,
            "deltas": {n: round(d, 4) for n, d in p.entry.deltas.items()},
            "dte": days_between(p.entry.session, p.entry.expiry),
            "pm_bp": round(pm_loss(p.entry, qty), 2),
        }  # fmt: skip
    return out


def time_bar(p: Position, bars: dict[str, dict]) -> str | None:
    """The bar a due position's time exit takes: the entry bar, or when it lacks a leg's two-sided
    quote the first later bar that day that has them all; with none, the first bar from the entry bar
    on (its unquoted legs priced against the trade). None when the day has no such bar."""
    later = [b for b in bars if b >= ENTRY_BAR]
    return next(
        (b for b in later if trigger_pnl(p, bars[b]["legs"]) is not None), later[0] if later else None
    )


def due_session(sessions: list[str], i: int) -> str:
    """The first session in the run 60 or more calendar days after `sessions[i]`, else the day it
    would fall on (past the run: the trade stays open)."""
    for s in sessions[i + 1 :]:
        if days_between(sessions[i], s) >= HOLD_DAYS:
            return s
    return "9999-12-31"


def trades(inputs: Windows, conn: sqlite3.Connection, rep: progress.Reporter, rate=None) -> dict:
    """Each arm's trades from one run over the whole history, plus what the gates and the coverage
    key read: `{"arms": {arm: [trade]}, "coverage": {arm: {eligible, skipped}}, "sessions": {session:
    priceable}, "skipped": {session: why}, "open": n, "half_days": [session]}`. Reads the store only
    through `inputs`.

    Two slots, at most one entry a session at the entry bar, a slot freed at or before that bar
    refilled there. Every open position is marked at every bar of every session; an exit at the entry
    bar frees its slot for that bar's entry."""
    rate = rate or bill_reader()
    sessions = inputs.sessions()
    rep.split("sessions", [SYMBOL] * len(sessions), unit="days")
    book: list[Position] = []
    arms: dict[str, list[dict]] = {a: [] for a in ARMS}
    eligible: list[str] = []
    skipped: list[str] = []
    priceable: dict[str, bool] = {}
    why_skipped: dict[str, str] = {}
    half_days: list[str] = []

    def record(p: Position, day: str, bar: dict, reason: str) -> None:
        for arm, t in close_trades(p, day, bar, reason, rate(p.entry.session)).items():
            arms[arm].append(t)

    def walk(p: Position, day: str, bars: dict[str, dict], lo: str, hi: str) -> bool:
        """Check `p` at each bar in (lo, hi]; close it at the first that crosses. True when closed."""
        for b, bar in bars.items():
            if not lo < b <= hi:
                continue
            pnl = trigger_pnl(p, bar["legs"])
            if pnl is None:
                continue
            if pnl >= TAKE or pnl <= STOP:
                record(p, day, bar, "take" if pnl >= TAKE else "stop")
                return True
        return False

    for i, day in enumerate(sessions):
        marks = {
            id(p): inputs.marks(conn, day, p.entry.expiry, sorted(set(p.entry.strikes.values())))
            for p in book
        }
        # Before and at the entry bar: the targets and stops, then the time exit at the entry bar. A
        # time exit taken at a later bar (the entry bar unquoted) still holds its slot at this entry.
        held_late: set[int] = set()
        for p in list(book):
            bars = marks[id(p)]
            if walk(p, day, bars, "", ENTRY_BAR):
                book.remove(p)
            elif day >= p.due and (at := time_bar(p, bars)):
                record(p, day, bars[at], "time")
                book.remove(p)
                if at > ENTRY_BAR:
                    held_late.add(p.slot)
        # The entry: priced on every full session (the year coverage), taken when a slot is free. A
        # half day is no entry day (the suite's rule); what is open is still marked and closed.
        if cal.is_early_close(date.fromisoformat(day)):
            half_days.append(day)
            e = None
        else:
            exp = pick_expiry(day, inputs.expiries(day))
            e, why = (
                (None, "no eligible monthly")
                if exp is None
                else entry_for(day, exp, inputs.chain_at(conn, day, exp, ENTRY_BAR))
            )
            priceable[day] = e is not None
        taken = {q.slot for q in book} | held_late
        if len(taken) < SLOTS and day in priceable:
            eligible.append(day)
            if e is None:
                skipped.append(day)
                why_skipped[day] = why
            else:
                slot = min(set(range(SLOTS)) - taken)
                p = open_position(e, slot, due_session(sessions, i))
                book.append(p)
                marks[id(p)] = inputs.marks(conn, day, exp, sorted(set(e.strikes.values())), after=ENTRY_BAR)
        # After the entry bar.
        for p in list(book):
            if walk(p, day, marks[id(p)], ENTRY_BAR, "99:99"):
                book.remove(p)
        rep.advance("sessions", key=SYMBOL, current=day)
    cover = {"eligible": eligible, "skipped": skipped}
    return {
        # In entry order (the kit cuts by entry date); both arms close together, so they stay paired.
        "arms": {a: sorted(rows, key=lambda r: (r["date"], r["slot"])) for a, rows in arms.items()},
        "coverage": {a: cover for a in ARMS},
        "sessions": priceable,
        "skipped": why_skipped,
        "open": len(book),
        "half_days": half_days,
    }


# --------------------------------------------------------------------------- the verdict


def _t(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    m, sd = mean_sd(values)
    return None if not sd else m / (sd / math.sqrt(len(values)))


def excess(r: dict) -> float:
    return r["net"] - ck.bill_on(r["bp"], r["rate"], r["days"])


def gate(block: dict, arms: dict[str, list[dict]], priceable: dict[str, bool]) -> tuple[dict, dict]:
    """`JUDGED` on the history: (the block with any word it changes, what it read). A history year
    under the coverage floor makes every arm the bars did not fail no verdict; a kit pass for
    `JUDGED["arm"]` that fails the expiry-averaged t or the cost stress is a fail."""
    declared = RULE["years"]["declared"]
    arm = JUDGED["arm"]
    hist = [r for r in arms[arm] if r["date"] < declared]
    by_exp: dict[str, list[float]] = {}
    for r in hist:
        by_exp.setdefault(r["expiry"], []).append(excess(r))
    t_exp = _t([sum(v) / len(v) for v in by_exp.values()])
    x = JUDGED["cost_stress"] - 1
    stressed = capital(hist, lambda r: r["net"] - x * (r["fees"] + r["slippage"]))
    years: dict[str, list[bool]] = {}
    for day, ok in priceable.items():
        if day < declared:
            years.setdefault(day[:4], []).append(ok)
    share = {y: round(sum(v) / len(v), 4) for y, v in sorted(years.items())}
    short = [y for y, s in share.items() if s < JUDGED["year_coverage"]]
    read = {
        "expiry_t": None if t_exp is None else round(t_exp, 3), "expiries": len(by_exp),
        "cost_stress": stressed, "year_coverage": share, "years_short": short,
    }  # fmt: skip
    out = {**block, "arms": {a: dict(b) for a, b in block["arms"].items()}}
    judged = out["arms"][arm]
    if judged["verdict"] == ck.PASS:
        failed = []
        if t_exp is None or t_exp < JUDGED["expiry_t_bar"]:
            failed.append("expiry_t")
        if stressed["verdict"] != ck.PASS:
            failed.append("cost_stress")
        if failed:
            judged["verdict"], judged["failed"] = ck.FAIL, [*(judged.get("failed") or []), *failed]
            judged["why_gate"] = f"failed the script's gate on {', '.join(failed)}"
    # Then the coverage: a short year leaves no verdict on any arm a bar has not already failed.
    if short:
        for b in out["arms"].values():
            if b["verdict"] != ck.FAIL:
                b["verdict"], b["why_gate"] = (
                    ck.NO_VERDICT,
                    f"years under the coverage floor: {', '.join(short)}",
                )
    out["verdict"] = {a: b["verdict"] for a, b in out["arms"].items()}
    return out, read


def capital(rows: list[dict], net) -> dict:
    """The kit's capital bar on `rows` with each trade's net read by `net`."""
    return ck.capital_check(
        [net(r) for r in rows], [r["bp"] for r in rows], [r["days"] for r in rows], [r["rate"] for r in rows],
        t_bar=RULE["t_bar"], min_n=RULE["min_n"],
    )  # fmt: skip


def report(rows: list[dict]) -> dict:
    """What is reported beside the verdict for one arm, over the rows its verdict read."""
    if not rows:
        return {"n": 0}
    wins = [r["net"] for r in rows if r["net"] > 0]
    losses = [r["net"] for r in rows if r["net"] <= 0]
    stops = [r["mark"] - STOP for r in rows if r["reason"] == "stop"]
    below = [r for r in rows if r["spot_in"] and r["spot_out"] < r["spot_in"]]
    above = [r for r in rows if r["spot_in"] and r["spot_out"] >= r["spot_in"]]
    ex = [excess(r) for r in rows]
    m, sd = mean_sd(ex) if len(ex) > 1 else (ex[0], 0.0)

    def total(f):
        return round(sum(f(r) for r in rows), 2)

    # The other fills, on the same trades and exits: reported, never judged.
    fills = {
        "mid": lambda r: r["net"] + r["slippage"],
        "halfway_to_natural": lambda r: r["net"] + r["slippage"] - r["spread"] / 4,
        "2x_costs": lambda r: r["net"] - r["fees"] - r["slippage"],
    }

    return {
        "n": len(rows),
        "win_rate": round(len(wins) / len(rows), 4),
        "mean_win": round(sum(wins) / len(wins), 2) if wins else None,
        "mean_loss": round(sum(losses) / len(losses), 2) if losses else None,
        "exits": {k: sum(1 for r in rows if r["reason"] == k) for k in ("take", "stop", "time")},
        "stop_overshoot": {"mean": round(sum(stops) / len(stops), 2), "worst": round(min(stops), 2)}
        if stops
        else None,
        "ended_below_entry": {"n": len(below), "net": round(sum(r["net"] for r in below), 2)},
        "ended_above_entry": {"n": len(above), "net": round(sum(r["net"] for r in above), 2)},
        "net": total(lambda r: r["net"]),
        "net_at_mid": total(fills["mid"]),
        "net_halfway_to_natural": total(fills["halfway_to_natural"]),
        "net_at_2x_costs": total(fills["2x_costs"]),
        "capital_at": {k: capital(rows, f) for k, f in fills.items()},
        "bill_on_defined_risk": total(lambda r: ck.bill_on(r["bp"], r["rate"], r["days"])),
        "bill_on_pm": total(lambda r: ck.bill_on(r["pm_bp"], r["rate"], r["days"])),
        "mean_bp": round(sum(r["bp"] for r in rows) / len(rows), 2),
        "mean_pm_bp": round(sum(r["pm_bp"] for r in rows) / len(rows), 2),
        "forced_exit_legs": sum(1 for r in rows if r["forced_legs"]),
        # The smallest mean excess a run this size would show at the bar, at 80% power.
        "mde_per_trade": round((RULE["t_bar"] + 0.84) * sd / math.sqrt(len(rows)), 2) if sd else None,
        "mean_excess": round(m, 2),
        "entries": [
            {"date": r["date"], "expiry": r["expiry"], "dte": r["dte"], "deltas": r["deltas"]} for r in rows
        ],
    }


def paired(block: dict, arms: dict[str, list[dict]]) -> dict | None:
    """`pl5` less `bwb`, trade by trade (they share entries and exits), over the parts both read."""
    cuts = kit_rule.cuts_of(block)
    parts = kit_reported.read_parts(block)
    both = parts["pl5"] & parts["bwb"]
    a = kit_reported.only_read(arms["pl5"], both, cuts)
    b = kit_reported.only_read(arms["bwb"], both, cuts)
    if not a:
        return None
    diff = [x["net"] - y["net"] for x, y in zip(a, b, strict=True)]
    return {"n": len(diff), "net": round(sum(diff), 2), "t": _t(diff)}


def result_doc(run: dict) -> dict:
    """The result: the kit's yearly block, gated by `JUDGED`, with each arm's one-line `why` (the
    shape the queue records a verdict from, `cherrypick.core.studyresult`), and what is reported
    beside it over the parts each verdict read."""
    arms = run["arms"]
    stored = sorted(run["sessions"])
    block = kit_rule.evaluate(RULE, arms, coverage=run["coverage"], sessions=stored)
    block, judged = gate(block, arms, run["sessions"])
    block = study_run.with_reasons(block)
    for b in block["arms"].values():
        if b.get("why_gate"):
            b["why"] = f"{b['why_gate']}; {b['why']}"
    cuts = kit_rule.cuts_of(block)
    doc = {"licence": "derived from licensed vendor data: never commit or publish", "item": ITEM, **block}
    doc["judged"] = judged
    doc["reported"] = study_run.reported_beside(block, arms, cuts, report)
    doc["paired"] = paired(block, arms)
    # Year by year over the same parts, with the market each year: reported, never judged (#1770).
    doc["long_run"] = study_run.long_run(block, arms, cuts)
    doc["entries"] = {
        "skipped": dict(sorted(Counter(run["skipped"].values()).items())),
        "open_at_end": run["open"],
        "half_days": len(run["half_days"]),
    }
    return doc


# --------------------------------------------------------------------------- commands


def write_requests(args, name: str, doc: dict) -> int:
    path = Path(args.out) if args.out else out_dir() / name
    write_text_atomic(path, json.dumps(doc))
    print(json.dumps({"written": str(path), "requests": len(doc["requests"])}))
    return 0


def cmd_plan(args) -> int:
    return write_requests(args, "intraday_requests.json", requests(last_session()))


def cmd_sample(args) -> int:
    doc = json.loads((out_dir() / "intraday_requests.json").read_text(encoding="utf-8"))
    return write_requests(args, "sample_requests.json", sample(doc))


def stored_only(run: dict, stored: set[str]) -> dict:
    """The run with both coverage readings (the year floor's and the kit's `coverage` key), the skip
    reasons and the half days over the stored sessions only: a window not yet fetched is neither
    priced nor skipped."""
    return {
        **run,
        "sessions": {d: ok for d, ok in run["sessions"].items() if d in stored},
        "skipped": {d: why for d, why in run["skipped"].items() if d in stored},
        "half_days": [d for d in run["half_days"] if d in stored],
        "coverage": {
            a: {k: [d for d in days if d in stored] for k, days in c.items()}
            for a, c in run["coverage"].items()
        },
    }


def cmd_study(args) -> int:
    results = out_dir()
    inputs = Windows(results / ("sample_requests.json" if args.smoke else "intraday_requests.json"))
    conn = chain_store(inputs.store)
    try:
        with study_run.reporter(ITEM, args.smoke) as rep:
            read = inputs.fingerprint(conn)
            stored = set(read.pop("stored"))
            run = trades(inputs, conn, rep)
    finally:
        conn.close()
    doc = result_doc(stored_only(run, stored))
    doc["inputs"] = read
    return study_run.write_result(doc, smoke=args.smoke, results=results, out=args.out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    for name, fn in (("plan", cmd_plan), ("sample", cmd_sample), ("study", cmd_study)):
        p = sub.add_parser(name)
        p.add_argument("--out", default=None)
        if name == "study":
            p.add_argument("--smoke", action="store_true", help="run on the sample fetched so far")
        p.set_defaults(fn=fn)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
