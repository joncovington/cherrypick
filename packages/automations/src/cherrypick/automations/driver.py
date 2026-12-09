"""The automation driver: arms replayed over stored history through the engine paper runs.

Every stored minute of a session, in paper's order: open positions are asked `engine.manage` and closed
at that minute's quotes when an exit is due, then the arms whose entry window holds the minute are
decided together through `paper.decide_all` (arm-name order, a later arm seeing an earlier one's
entry), each on a snapshot built by `snapshot.build` from the stored day exactly as `feed.snapshot_for`
builds one from the stream cache: the same reads (`feed.reads`), the same expiries (`feed.expiries_for`),
the same trail, earlier sessions, daily bars, vol index closes and events. A position still open at its
expiry's close settles at that session's close (`engine.settle_position`). So the engine cannot tell a
backtest from paper, and a backtest of an exit, a signal or a gate is the rule paper trades.

What is not here: choosing the store (the source registry), the licence, and where results go (the
backtest package's script); the fill model is the engine's, so a result's money is paper's arithmetic.
Two kinds of history: `StoreHistory` (the recorder's schema, sampled through the session, same-day
expiries) and `DailyChainHistory` (end-of-day chains, one tick a session at 15:59, positions held across
sessions and settled at their expiry's close). On the end-of-day one an arm whose entry window does not
hold that tick counts `needs_intraday` for the session: the source cannot price another time.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from cherrypick.core import calendar as cal
from cherrypick.core import volindex

from . import arms as arms_mod
from . import engine, feed, paper, sizing
from .history import StoreHistory
from .model import OpenPosition, Snapshot
from .snapshot import build


def _close_minute(day: date) -> int:
    h, m = cal.session_close_hhmm(day).split(":")
    return int(h) * 60 + int(m)


@dataclass
class Book:
    """What the driver holds across sessions: entries by arm, open positions, finished trades."""

    entries: dict[str, list[str]] = field(default_factory=dict)
    open: list[engine.Position] = field(default_factory=list)
    trades: list[dict] = field(default_factory=list)
    why: dict[str, Counter] = field(default_factory=dict)
    _results: dict[str, list[float]] = field(default_factory=dict, init=False, repr=False)
    _counted: int = field(default=0, init=False, repr=False)

    def open_positions(self) -> list[OpenPosition]:
        return [engine.held(p.entry, p.symbol) for p in self.open]

    def results(self) -> dict[str, list[float]]:
        """Each arm's closed trades' net P&L at the verdict fill, in the order they closed. Read every
        tick, so only the trades closed since the last read are added."""
        for t in self.trades[self._counted :]:
            self._results.setdefault(t["arm"], []).append(t["net"]["verdict"])
        self._counted = len(self.trades)
        return self._results


def recent_entries(days: list[str], session: str) -> list[str]:
    """An arm's entry days as a decision reads them: today's (the per-day limit, `no_position_today`)
    and the latest before today (`every_days`). The book keeps them in session order, so that is the
    list's tail; handing the engine the whole history every minute made a long run quadratic."""
    i = len(days)
    while i and days[i - 1] >= session:
        i -= 1
    return days[max(i - 1, 0) :]


def results_for(arms: list[dict], book: Book) -> dict[str, list[float]]:
    """Closed results for the arms that read them: a size with a `progression` (`sizing.progressed`) or a
    compounding allocation (`sizing.compounding`, the arm's own). No other rule
    reads them, so no other arm's are built."""
    names: set[str] = set()
    for a in arms:
        size = a.get("size") or {}
        if size.get("progression"):
            names.add(a["name"])
        names.update(sizing.reads(a["name"], size))
    if not names:
        return {}
    return {k: v for k, v in book.results().items() if k in names}


def snapshot_at(
    arms: list[dict],
    history: StoreHistory,
    session: str,
    minute: int,
    book: Book,
    *,
    events=None,
    vix_daily: dict[str, float] | None = None,
    expiries: list[str] | None = None,
    volumes: dict | None = None,
) -> Snapshot | None:
    """The snapshot `arms` read at `minute`, from the stored day; None when the store has no spot there
    (paper would refuse the tick as `no_spot`) or no close before the session (`no_prev_close`)."""
    day = date.fromisoformat(session)
    spot = history.spot_at(session, minute)
    prev = history.prev_close(session)
    if spot is None or prev is None:
        return None
    needs = [feed.reads(a) for a in arms]
    listed = history.listed(session, minute)
    wanted = set(expiries or [])
    for a in arms:
        wanted |= set(feed.expiries_for(a, day, listed))
    quotes = {e: rows for e in sorted(wanted) if (rows := history.rows(session, e, minute))}
    trail = history.trail(session, minute)
    day_open = history.day_open(session, minute)
    wants_vix = any(n["vix"] for n in needs)
    vix_prior = volindex.before(vix_daily or {}, session, 1)
    prior_close = vix_prior[-1] if vix_prior and wants_vix else None
    vix = history.vix_at(session, minute) if wants_vix else None
    # A store with no VIX reading in the whole session (which stores hold VIX: backtest CLAUDE.md):
    # the previous session's close, the last level known before the session, flagged as such. A
    # minute missing inside a session the store does read stays without one, as live would.
    from_prior = vix is None and prior_close is not None and not history.vix_held(session)
    return build(
        session=session,
        minute=minute,
        symbol=history.symbol,
        spot=spot,
        prev_close=prev,
        day_open=day_open if day_open is not None else spot,
        quotes=quotes,
        trail=trail,
        closes=history.closes_before(session),
        vix=prior_close if from_prior else vix,
        vix_prev_close=prior_close,
        vix_from_prior_close=from_prior,
        events=events,
        entries={k: recent_entries(v, session) for k, v in book.entries.items()},
        open_positions=book.open_positions(),
        results=results_for(arms, book),
        close_minute=_close_minute(day),
        with_gex=any(n["gex"] for n in needs),
        daily=history.daily_before(session) if any(n["daily"] for n in needs) else None,
        prior=history.prior_trails(session, arms_mod.PRIOR_SESSIONS)
        if any(n["prior"] for n in needs)
        else None,
        vol_closes=feed.vol_history(history.symbol, day, max(n["vol_closes"] for n in needs) if needs else 0),
        volumes={s: (volumes or {}).get(s, {}) for a in arms for s in arms_mod.volume_symbols(a)},
        # Only an end-of-day source stands at the close, where the session's whole range is already known.
        day_range=history.day_range(session) if getattr(history, "close_only", False) else None,
    )


def held_expiries(entry) -> list[str]:
    """The expiries an open position's legs sit on: its own, and each far leg's (`Leg.expiry`), so a
    held calendar is read off the far chain it was entered on, not today's far rule."""
    return sorted({entry.expiry, *(g.expiry for g in entry.legs if getattr(g, "expiry", None))})


def _manage(history, session, minute, book, arms, *, events, vix_daily, costs, volumes=None) -> None:
    for pos in list(book.open):
        if pos.entry.expiry < session:
            continue
        if pos.entry.session == session and minute <= pos.entry.minute:
            continue
        arm = arms[pos.arm]
        snap = snapshot_at(
            [arm],
            history,
            session,
            minute,
            book,
            events=events,
            vix_daily=vix_daily,
            expiries=held_expiries(pos.entry),
            volumes=volumes,
        )
        if snap is None:
            continue
        sig = engine.manage(pos, snap)
        if sig is None:
            continue
        roll = pos.exit_rules.get("roll")
        if roll and sig[0] in roll["on"]:
            # The roll's new expiry, read as paper reads it: the held rule among what is listed now.
            listed = history.listed(session, minute)
            extra = feed.roll_expiries(pos.entry, pos.exit_rules, date.fromisoformat(session), listed)
            if extra and extra[0] not in snap.chains:
                snap = snapshot_at(
                    [arm],
                    history,
                    session,
                    minute,
                    book,
                    events=events,
                    vix_daily=vix_daily,
                    expiries=held_expiries(pos.entry) + extra,
                    volumes=volumes,
                )
                if snap is None:
                    continue
        step = engine.exit_step(pos, sig, snap, costs=costs)
        if step[0] == "wait":
            continue
        if step[0] == "roll":
            book.open.remove(pos)
            book.trades.append(step[1])
            book.entries.setdefault(pos.arm, []).append(session)
            book.open.append(
                engine.Position(step[2], {"name": pos.arm, "symbol": pos.symbol, "exit": pos.exit_rules})
            )
            continue
        trade = engine.close_position(pos, step[1], snap, costs=costs)
        if trade is not None:  # a close whose legs do not price waits for a minute that does, as paper's
            book.open.remove(pos)
            book.trades.append(trade)


def _settle(history, session, book) -> None:
    """Settle what expires today, and anything whose expiry passed on a session the history skipped
    (an end-of-day source sparse in its early years), at that expiry's own close."""
    for pos in list(book.open):
        if pos.entry.expiry <= session:
            price = history.settle(pos.entry.expiry)
            if price is not None:
                book.open.remove(pos)
                trade = engine.settle_position(pos, price, pos.entry.expiry)
                # Only a store history can settle on a stand-in; the chain histories give no price instead.
                if getattr(history, "settled_on_last_spot", lambda _: False)(pos.entry.expiry):
                    trade["no_official_close"] = True
                book.trades.append(trade)


def run(
    arms: dict[str, dict],
    history: StoreHistory,
    sessions: list[str],
    *,
    events=None,
    vix_daily: dict[str, float] | None = None,
    costs: dict | None = None,
    book: Book | None = None,
    volumes: dict | None = None,
) -> Book:
    """Replay `arms` (enabled, on the history's symbol) over `sessions`. Returns the book: the trades,
    what is still open, and per arm the count of each session's last reason (or `entered`)."""
    book = book or Book()
    if vix_daily is None:
        vix_daily = volindex.closes("VIX")
    # Keyed by the arm's own name, which the engine records on every entry and position.
    mine = {
        a["name"]: a
        for a in arms.values()
        if a.get("enabled", True) and a["symbol"].upper() == history.symbol
    }
    for session in sessions:
        day = date.fromisoformat(session)
        todays = {n: a for n, a in mine.items() if day.weekday() in a["weekdays"]}
        pending = set(todays)
        last: dict[str, str] = {}
        if not history.minutes(session):
            # The source holds nothing that session (Dolt before 2025 is about three days a week).
            for n in todays:
                last[n] = "no_data"
        elif getattr(history, "close_only", False):
            # An end-of-day source prices one instant a session: an arm whose window does not hold it
            # cannot be backtested here, and is counted so rather than entered at another time.
            for n in sorted(pending):
                lo, hi = feed.entry_window(todays[n])
                if not any(lo <= m <= hi for m in history.minutes(session)):
                    pending.discard(n)
                    last[n] = "needs_intraday"
        for minute in history.minutes(session):
            _manage(
                history,
                session,
                minute,
                book,
                mine,
                events=events,
                vix_daily=vix_daily,
                costs=costs,
                volumes=volumes,
            )
            due = {
                n: todays[n]
                for n in sorted(pending)
                if feed.entry_window(todays[n])[0] <= minute <= feed.entry_window(todays[n])[1]
            }
            if not due:
                continue
            snap = snapshot_at(
                list(due.values()),
                history,
                session,
                minute,
                book,
                events=events,
                vix_daily=vix_daily,
                volumes=volumes,
            )
            if snap is None:
                for n in due:
                    last[n] = "no_snapshot"
                continue
            for d in paper.decide_all(due, snap, costs=costs):
                if d.enter and d.entry is not None:
                    pending.discard(d.arm)
                    book.entries.setdefault(d.arm, []).append(session)
                    book.open.append(engine.Position(d.entry, due[d.arm]))
                    last[d.arm] = "entered"
                else:
                    last[d.arm] = d.reason
        _settle(history, session, book)
        for n in todays:
            book.why.setdefault(n, Counter())[last.get(n, "no_tick_in_window")] += 1
    return book
