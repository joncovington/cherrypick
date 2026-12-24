"""Decide what to do with an open position, and whether we are allowed to do it yet.

Two separate questions, deliberately kept apart. `evaluate` answers "what should happen to this
position", purely from a priced snapshot and the clock. `execution_gate` answers "may we act on this
mark at all" — before the execution window, on quotes too wide to trust, on a mark that could not be
priced. A verdict blocked by a gate is still recorded, because the record that the system saw the
exit before it was allowed to take it is what makes a 09:41 exit on a 09:33 target explicable.

Nothing here does I/O, so every rule is testable against a fixed clock and a dict of quotes.

**Per-strategy thresholds are NOT reimplemented here.** Each strategy's own `evaluate_position`
already owns its profit target, stop, leg-delta stop, and (for the calendars) its front-expiration
time stop; this module hands it the config it expects and layers on the rules it has no way to know
about — the ones that need the position's whole history rather than one tick:

  * the PEAD gate: a loser closes the first morning, a winner may carry (see `_HOLD_NOTE`),
  * the session cap: three sessions and out, whatever the verdict,
  * the pin guard: no short strike left near spot in the last hour of its expiration day,
  * the expiry close: nothing held through any leg's expiration (see `_expiry_close_due`),
  * the assignment guard: no short left in the money with nothing to sell (see `_assignment_risk`).

The research behind each is in docs/10-exits.md, per strategy, with the ones that are house rules
rather than published findings marked as such.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from datetime import time as _time

# One ET for the suite — see cherrypick.core.clock. Re-exported: callers and tests read
# `management.ET` rather than deriving their own.
from cherrypick.core import calendar as _calendar
from cherrypick.core.clock import ET  # noqa: F401

from cherrypick.earnings import exit_arm, provider, scanner, session_clock
from cherrypick.earnings.strategies import (
    atm_calendar,
    broken_wing_butterfly,
    directional_credit_spread,
    double_calendar,
    expected_move_butterfly,
    iron_condor,
    iron_fly,
)

_HOLD_NOTE = """Holding a winner past the first morning is worth roughly +1.4pp on average as the
residual IV crush drains over three to five sessions; holding a LOSER fights post-earnings drift,
which continues rather than mean-reverting. So the carry is gated on profitability, not on the
verdict alone."""

# Every strategy's evaluate_position, as (module, takes_first_check_flag, takes_open_legs, takes_now).
# The first three shapes are real and predate this module (only the strategies that can act on a
# first-of-day gap take the flag, and only double_calendar has independently-closeable legs);
# normalising them here keeps that history in one place instead of at every call site.
#
# `takes_now` marks the evaluators carrying a time-based rule — the credit strategies' backstop and
# the calendars' front-expiration stop. They are handed the tick's own clock; broken_wing_butterfly
# has no such rule and is not.
_EVALUATORS = {
    "iron_fly": (iron_fly, False, False, True),
    "iron_condor": (iron_condor, False, False, True),
    "directional_credit_spread": (directional_credit_spread, False, False, True),
    "broken_wing_butterfly": (broken_wing_butterfly, True, False, False),
    "atm_calendar": (atm_calendar, True, False, True),
    "double_calendar": (double_calendar, True, True, True),
    "expected_move_butterfly": (expected_move_butterfly, True, False, False),
}

# Strategies entered the afternoon before an announcement and meant to be out once the crush is
# realised. The calendars are excluded: they are held across expirations by construction and run
# their own front-expiration time stop. expected_move_butterfly is excluded too: it is a bet on
# where the stock settles by its front expiry, so a first-morning loser close (the PEAD gate) would
# take the reaction-day exit the history study found worst; it holds to the expiry close or its
# take-profit.
OVERNIGHT = ("iron_fly", "iron_condor", "directional_credit_spread", "broken_wing_butterfly")

POLICY_DEFAULTS = {
    # Sessions a profitable position may be carried before it is closed regardless. Three, because
    # the residual crush is spent by then and what is left is direction, which this system has no
    # edge on.
    "hold_winners_max_days": 3,
    "close_losers_first_morning": True,
    # Marks before this are recorded and never acted on. Opening-auction spreads can exceed the edge
    # being managed, and a target computed off that mid is arithmetic rather than a price.
    "exec_window_start": "09:40",
    "max_leg_spread_pct": 0.35,
    # The floor under the percentage: a leg is refused only when wide in percent AND in money.
    # A short that has done its job quotes 0.00/0.01 -- a one-cent buyback and, as a ratio, a 200%
    # spread -- and that is the WIN case, not an illiquidity case. See `_spread_blocks`.
    "max_leg_spread_abs": 0.05,
    # A SEPARATE, looser floor for a leg quoting an exact 0.00 bid -- nobody making a market on the
    # buy side of a soon-worthless option, not a wide two-sided market. When bid is 0.00, ask-bid
    # equals the ask itself, so max_leg_spread_abs was really asking "is the ask under a nickel?" --
    # calibrated against a one-cent buyback, not the 0.08-0.10 asks a zero-bid leg commonly still
    # carries into same-day expiration. Measured 2026-09-04: two DOCU strategies and both ZS iron
    # condor books sat gated on exactly this shape (0.00/0.10 and 0.00/0.08) every tick for minutes
    # on a comfortably-cleared profit target, which would otherwise have ridden to next-day
    # settlement instead of taking the exit the position had already earned.
    "max_leg_spread_abs_zero_bid": 0.20,
    # How long a fired close may wait on the spread gate within a session before it is taken anyway,
    # at the position's own fill basis, as the expiry close is (2026-10-30 break). Without a bound
    # the gate held decided exits for days: from 2026-10-27, CNC's iron condor and iron fly profit
    # targets, STX's and TER's, and TER's and GLXY's stop-losses were refused on every tick (~1,200
    # a day) on wings quoting 200% wide, leaving the 15:30 expiry close as the only exit.
    "spread_gate_patience_minutes": 30,
    # Every position with a leg expiring today is closed from this time (ET), whatever its P&L
    # or any other rule. These are physically settled single names: an ITM leg that expires is an
    # exercise or an assignment -- shares, overnight gap risk, and fees -- so the house rule is to
    # trade out, never to settle. Matches MEIC's physical-settlement force close.
    #
    # 15:20, 40 minutes before the close (15:30 before 2026-11-06). It leaves 15 minutes of margin
    # before the 15:35 entry scan, which takes the single-writer lock.
    "expiry_close_time": "15:20",
    # Early-exercise guard: close when a short leg is in the money with so little time value that its
    # holder gains by exercising (see `_assignment_risk`). The floor is per share.
    "assignment_guard": True,
    "assignment_extrinsic_floor": 0.05,
    "assignment_deep_itm_pct": 0.03,
    # Pin risk: a short strike sitting on spot into the close of its expiration day.
    "pin_guard_dollars": 1.00,
    "pin_guard_window_minutes": 60,
    # The same-session backstop the strategies carry (`exit_after_announcement_minutes`) predates
    # multi-day holds and would fire on every position the first morning -- 18 hours have passed by
    # then. The session cap above is the time rule now, so this is set past any hold it could
    # preempt. Lowering it re-enables a same-session forced close.
    "exit_after_announcement_minutes": 60 * 24 * 10,
}


@dataclass(frozen=True)
class Decision:
    """A verdict about one position. `executed` is decided by the caller after `execution_gate`."""

    action: str  # "hold" | "close_all" | "close_side"
    reason: str
    detail: dict = field(default_factory=dict)

    @property
    def closes(self) -> bool:
        return self.action in ("close_all", "close_side")


def policy_for(strategy: str, config: dict) -> dict:
    """Effective management policy: defaults, overridden by `management` then
    `management.<strategy>` in config. Per-strategy last so one strategy can be tuned without
    restating the common keys."""
    management = config.get("management") or {}
    common = {k: v for k, v in management.items() if not isinstance(v, dict)}
    per_strategy = management.get(strategy) or {}
    return {**POLICY_DEFAULTS, **common, **per_strategy}


def strategy_config(strategy: str, config: dict, policy: dict) -> dict:
    """The config a strategy's own `evaluate_position` should see.

    Its thresholds live under `strategies.<name>` and it reads them itself; what it cannot know is
    that the same-session backstop has been superseded by the session cap, so that one value is
    injected from the policy. Everything else is passed through untouched.
    """
    return {**config, "exit_after_announcement_minutes": policy["exit_after_announcement_minutes"]}


def strike_from_occ(symbol: str) -> float | None:
    """Strike out of a standard OCC symbol — the last 8 digits, in thousandths of a dollar."""
    try:
        return int(symbol[-8:]) / 1000.0
    except (TypeError, ValueError):
        return None


def short_strikes(legs: list[dict]) -> list[float]:
    """Strikes this position is SHORT. Only these can be assigned, so only these carry pin risk."""
    out = []
    for leg in legs:
        if leg.get("action") == "Sell to Open":
            strike = strike_from_occ(leg.get("symbol") or "")
            if strike is not None:
                out.append(strike)
    return out


def unrealized_pnl(trade: dict, exit_debit: float) -> float:
    """What the position is worth right now, on the same formula the realised close uses.

    Deliberately the same arithmetic as `cmd_run_closes` rather than a better one: a mark that
    disagreed with the P&L eventually recorded would make every excursion column a different
    measurement from the result it is supposed to explain.
    """
    # `entry_credit` is stored already multiplied by quantity, and `exit_debit` prices legs_json,
    # whose legs carry their real contract counts (strat_test_harness's sizing convention), so the
    # two are position totals per share and the formula is `cmd_run_closes`'s own: x 100, never x
    # quantity again. A 2026-09-25 change multiplied by quantity a second time, overstating every
    # multi-contract mark and managed close by that factor; until 2026-10-19 every recorded trade
    # was one contract, so no stored number was affected.
    return (trade["entry_credit"] - exit_debit) * 100


def _pin_risk(trade: dict, legs: list[dict], spot: float | None, policy: dict, now: datetime) -> bool:
    """A short strike within a dollar of spot, in the last hour of its expiration day.

    Assignment is decided by the settlement print, not by where the option sat all afternoon, so
    this is a guard against an outcome that is still undetermined — which is exactly why it fires on
    proximity rather than on being in the money.
    """
    if spot is None:
        return False
    try:
        expiry = date.fromisoformat(str(trade.get("expiration")))
    except (TypeError, ValueError):
        return False
    if now.date() != expiry:
        return False
    minutes_left = session_clock.for_date(now.date()).close - (now.hour * 60 + now.minute)
    if minutes_left > policy["pin_guard_window_minutes"] or minutes_left < 0:
        return False
    return any(abs(strike - spot) <= policy["pin_guard_dollars"] for strike in short_strikes(legs))


def _expiry_close_due(legs: list[dict], policy: dict, now: datetime) -> list[str]:
    """The legs expiring TODAY, once the expiry-close time has come -- empty otherwise.

    The rule this enforces is that nothing physically settled is held through expiration: the
    position is traded out, every one, whatever its P&L. It exists because the alternative
    happened. 71 positions entered 2026-08-25..27 rode to their 2026-08-28 expiry with their exits
    already decided -- profit targets, stops, pin guards and session caps, all refused by the
    spread gate or the execution window, until the quotes were gone and nothing could close them.
    Read off each leg's own symbol, not the row's `expiration`: a calendar's legs do not share one.
    """
    try:
        hour, minute = (int(x) for x in str(policy["expiry_close_time"]).split(":"))
    except (KeyError, TypeError, ValueError):
        hour, minute = 15, 20
    # An early-close day shifts the configured time by however much earlier it closes, so the same
    # offset from the close holds: 12:20 on a 13:00 close, 15:20 on a normal one.
    due = hour * 60 + minute - session_clock.for_date(now.date()).shift
    if now.hour * 60 + now.minute < due:
        return []
    today = now.date()
    return [leg["symbol"] for leg in legs if provider.expiry_from_occ(leg.get("symbol") or "") == today]


# Index roots settle in cash, so there is nothing to be assigned. Equity and ETF options are the rest.
CASH_SETTLED_ROOTS = frozenset(
    {"SPX", "SPXW", "SPXPM", "XSP", "NDX", "NDXP", "XND", "RUT", "RUTW", "DJX", "OEX", "XEO", "VIX", "VIXW"}
)


def _leg_mid(quote: dict | None) -> float | None:
    if not quote:
        return None
    mid = quote.get("mid")
    if mid is None and quote.get("bid") is not None and quote.get("ask") is not None:
        mid = (quote["bid"] + quote["ask"]) / 2
    return mid


def _assignment_risk(legs, quotes, spot, policy, now, dividend_lookup) -> tuple[dict, bool] | None:
    """A short leg in the money that its holder has a reason to exercise early: `(detail, urgent)`.

    The rule is the one `manage.attention` applies to a real book. A short in the money is exercised
    early when exercising beats selling it, which is when its time value (mid less intrinsic) is
    gone: (a) a CALL whose time value is below the next cash dividend going ex after today and on or
    before the leg's own expiry -- the holder takes the shares to collect the dividend; (b) a short
    that is DEEP in the money (intrinsic at least `assignment_deep_itm_pct` of the strike, 3%) with
    time value under `assignment_extrinsic_floor` (0.05 a share), nothing left to sell, and not on
    its own expiration day (the expiry close owns that day). A slightly-in-the-money short a day or
    two out routinely has under a nickel after the IV crush and is not a real exercise risk.
    Cash-settled index roots cannot be assigned and are skipped.

    `dividend_lookup(symbol, today)` is injected so this module stays free of I/O; none given, or an
    answer of unknown, leaves rule (b) alone and records that the dividend was unknown. `urgent` is
    set when the ex-date is the next trading day: the exercise decision is made tonight, so the close
    may not wait on the spread gate.
    """
    if spot is None or not policy.get("assignment_guard", POLICY_DEFAULTS["assignment_guard"]):
        return None
    floor = float(policy.get("assignment_extrinsic_floor", POLICY_DEFAULTS["assignment_extrinsic_floor"]))
    deep_pct = float(policy.get("assignment_deep_itm_pct", POLICY_DEFAULTS["assignment_deep_itm_pct"]))
    today = now.date()
    dividends: dict[str, dict] = {}
    for leg in legs:
        symbol = leg.get("symbol") or ""
        if leg.get("action") != "Sell to Open" or len(symbol) < 16:
            continue
        root, right, strike = symbol[:-15].strip().upper(), symbol[-9].upper(), strike_from_occ(symbol)
        expiry = provider.expiry_from_occ(symbol)
        mid = _leg_mid(quotes.get(symbol))
        if root in CASH_SETTLED_ROOTS or right not in ("C", "P") or strike is None or expiry is None:
            continue
        if expiry < today or mid is None:
            continue
        intrinsic = max(0.0, spot - strike) if right == "C" else max(0.0, strike - spot)
        if intrinsic <= 0:
            continue
        time_value = mid - intrinsic
        detail = {
            "leg": symbol,
            "strike": strike,
            "right": right,
            "spot": spot,
            "mid": mid,
            "intrinsic": round(intrinsic, 4),
            "time_value": round(time_value, 4),
        }
        dividend = None
        if right == "C" and dividend_lookup is not None:
            if root not in dividends:
                dividends[root] = dividend_lookup(root, today)
            dividend = dividends[root]
            detail["dividend_known"] = bool(dividend.get("known"))
            if not dividend.get("known"):
                detail["dividend_note"] = dividend.get("note")
        if right == "C" and dividend and dividend.get("known"):
            ex_date = date.fromisoformat(dividend["ex_date"])
            detail.update(
                {
                    "dividend": dividend["amount"],
                    "ex_date": dividend["ex_date"],
                    "dividend_source": dividend.get("source"),
                }
            )
            if today < ex_date <= expiry and time_value < dividend["amount"]:
                urgent = ex_date == _calendar.next_trading_day(today)
                return {**detail, "rule": "dividend", "urgent": urgent}, urgent
        itm_pct = intrinsic / strike
        detail["itm_pct"] = round(itm_pct, 4)
        if itm_pct >= deep_pct and time_value < floor and expiry > today:
            return {
                **detail,
                "rule": "extrinsic_floor",
                "floor": floor,
                "deep_itm_pct": deep_pct,
                "urgent": False,
            }, False
    return None


def _strategy_verdict(trade: dict, quotes: dict, config: dict, *, open_legs, is_first_check_of_day, now):
    """Run the strategy's own evaluate_position, whatever shape its signature takes.

    `now` is threaded to every evaluator that has a time-based rule, so the clock those rules read is
    the tick being evaluated rather than whenever the process happens to be running. They each still
    default to the machine clock for callers outside this manager.
    """
    module, takes_flag, takes_legs, takes_now = _EVALUATORS[trade["strategy"]]
    kwargs = {}
    if takes_flag:
        kwargs["is_first_check_of_day"] = is_first_check_of_day
    if takes_now:
        kwargs["now"] = now
    if takes_legs:
        return module.evaluate_position(dict(trade), open_legs or [], quotes, config, **kwargs)
    return module.evaluate_position(dict(trade), quotes, config, **kwargs)


def evaluate(
    trade: dict,
    snapshot: dict,
    config: dict,
    *,
    now: datetime,
    sessions_held: int | None,
    is_first_check_of_day: bool = False,
    open_legs: list[dict] | None = None,
    dividend_lookup=None,
    marks: list[dict] | None = None,
) -> Decision:
    """What should happen to this position, given a priced snapshot and the clock.

    Order of precedence, and why: the expiry close first, because holding a physically settled
    position through expiration is not an outcome any other rule may trade against; then the pin
    guard, because it is about an outcome nothing else prices; then the entry-session hold; then the
    assignment-risk guard, ahead of the strategy because a short that is likely to be exercised early
    is a risk the strategy's thresholds do not price, and a strategy's `close_side` would leave it
    open; then the strategy's own verdict, which owns every threshold; then the two rules that
    need more than one tick to see -- the session cap and the PEAD gate -- which only ever turn a
    hold into a close, never the reverse. Last of all, for an exit arm alone, its one exit
    (`exit_arm`): the trailing exit, read from the position's own recorded `marks` (usable, oldest
    first, this tick's included), or the hold, from `sessions_held` on an executable tick. It only
    turns a hold into a close, so any rule above wins the tick.
    """
    strategy = trade.get("strategy")
    if strategy not in _EVALUATORS:
        return Decision("hold", "unknown_strategy", {"strategy": strategy})

    policy = policy_for(strategy, config)
    legs = json.loads(trade.get("legs_json") or "[]")
    quotes = snapshot["quotes"]

    expiring = _expiry_close_due(legs, policy, now)
    if expiring:
        return Decision("close_all", "expiry_close", {"expiring": expiring})

    if _pin_risk(trade, legs, snapshot.get("spot"), policy, now):
        return Decision("close_all", "pin_risk", {"spot": snapshot.get("spot")})

    # Nothing has happened yet. Every position is opened to be held over a report that falls after
    # its entry session closes, but a tick between the 15:35 entry scan and 15:40 used to evaluate it
    # anyway, and the rules read the bare spread as a verdict: the calendars' front-DTE stop (the
    # weekly is under five days out at entry) and the PEAD gate (a fresh position marks at or below
    # zero) closed 23 positions minutes after they opened, 2026-09-16..10-15. Only the two rules
    # above, which are about expiry rather than the trade, outrank this.
    if sessions_held == 0:
        return Decision("hold", "entry_session", {})

    risk = _assignment_risk(legs, quotes, snapshot.get("spot"), policy, now, dividend_lookup)
    if risk is not None:
        return Decision("close_all", "assignment_risk", risk[0])

    verdict = _strategy_verdict(
        trade,
        quotes,
        strategy_config(strategy, config, policy),
        open_legs=open_legs,
        is_first_check_of_day=is_first_check_of_day,
        now=now,
    )
    action = verdict.get("action", "hold")
    if action != "hold":
        return Decision(action, verdict.get("reason") or action, {"from": "strategy"})

    exit_debit = scanner.compute_generic_exit_debit(legs, quotes, scanner.exit_basis(trade))
    if exit_debit is None:
        return Decision("hold", "unpriceable", {})
    pnl = unrealized_pnl(trade, exit_debit)

    # The session cap binds whatever the verdict: three sessions in, the crush is spent and what is
    # left is direction. Applied to the overnight structures only -- the calendars are held across
    # expirations by design and stop themselves on front DTE.
    if strategy in OVERNIGHT and sessions_held is not None:
        if sessions_held >= policy["hold_winners_max_days"]:
            return Decision("close_all", "max_hold", {"sessions_held": sessions_held, "pnl": pnl})

    # The PEAD gate. A winner may carry; a loser closes on the first reliable marks, because the gap
    # that put it there tends to continue rather than revert. First MORNING only (`sessions_held == 1`,
    # the first session after the afternoon entry, whether the report was after that close or before
    # the next open): the evidence covers that morning, so a carried winner that turns loser later
    # runs to its stop, target or the session cap.
    if (
        strategy in OVERNIGHT
        and sessions_held == 1
        and is_first_check_of_day
        and policy["close_losers_first_morning"]
        and pnl <= 0
    ):
        return Decision("close_all", "pead_loser", {"pnl": pnl})

    exit_name = exit_arm.exit_of(trade.get("arm"))
    if exit_name in exit_arm.TRAIL_FLOORS and marks:
        trail = _trail(trade, marks, config, policy, now, exit_arm.TRAIL_FLOORS[exit_name])
        if trail is not None:
            return Decision("close_all", exit_arm.REASONS[exit_name], trail)
    if (
        exit_name in exit_arm.HOLD_SESSIONS
        and sessions_held is not None
        and now.time() >= exec_window_start(policy)
        and exit_arm.hold_closes(sessions_held, exit_arm.HOLD_SESSIONS[exit_name])
    ):
        return Decision(
            "close_all", exit_arm.REASONS[exit_name], {"sessions_held": sessions_held, "pnl": pnl}
        )

    return Decision("hold", "working", {"pnl": pnl, "exit_debit": exit_debit})


def _trail(
    trade: dict, marks: list[dict], config: dict, policy: dict, now: datetime, floor: float
) -> dict | None:
    """The exit arm's trailing exit on this tick: its detail when it closes, else None. Only on an
    executable tick, over the executable marks, the arming derived from them every time."""
    window = exec_window_start(policy)
    if now.time() < window:
        return None
    entry_session = datetime.fromtimestamp(float(trade["opened_at"]), ET).date().isoformat()
    credit = abs(float(trade.get("entry_credit") or 0.0))
    if credit == 0.0:
        return None
    executable = [
        m
        for m in marks
        if m.get("usable", 1)
        and m.get("exit_debit") is not None
        and exit_arm.executable(m.get("session_date"), m["marked_at"], entry_session, window)
    ]
    if not executable:
        return None
    shares = [exit_arm.share_of_credit(credit, float(m["exit_debit"])) for m in executable]
    target = exit_arm.target_pct(trade.get("strategy") or "", config)
    state = exit_arm.trail_state(shares, target, floor)
    if not state["closes"]:
        return None
    armed = executable[state["armed_at"]]
    return {
        "share": round(state["share"], 4),
        "arming": state["arming"],
        "armed_at": datetime.fromtimestamp(float(armed["marked_at"]), ET).isoformat(),
    }


def exec_window_start(policy: dict) -> _time:
    """The wall-clock time (ET) from which a verdict may be acted on. Half days open at 09:30 like
    any other, so the configured time needs no shift."""
    try:
        hour, minute = (int(x) for x in str(policy["exec_window_start"]).split(":"))
        return _time(hour, minute)
    except (KeyError, TypeError, ValueError):
        return _time(9, 40)


# Events that are not a decision: a hold recorded for want of a price, or before anything had
# happened. They do not use up the first check.
_NOT_A_CHECK = ("unpriceable", "unknown_strategy", "entry_session")


def first_check_pending(events: list[dict], policy: dict, now: datetime) -> bool:
    """Whether this position is still owed its "first check of the day" -- the check the PEAD gate
    and the strategies' gap labels are about.

    The first check is the first evaluation at which an exit could actually be executed: one taken at
    or after the exec window start, whose verdict no gate refused. It is NOT "no mark yet": the loop
    marks every position from the 09:30 open, and the window opens at 09:40, so that definition was
    spent by a tick that could not act and the gate never fired (0 executed `pead_loser` closes
    against 137 refused, 2026-10-17 on). It is also not "the first executable tick": a verdict held
    by the spread gate, the per-tick cap or an unusable mark has not been acted on, so the next tick
    is owed the same check and the gate patience then decides it -- the decision is not lost.

    Pure over the session's management events (`occurred_at`, `gate`, `reason`), so a restarted
    loop reaches the same answer from the ledger."""
    start = datetime.combine(now.date(), exec_window_start(policy), tzinfo=now.tzinfo).timestamp()
    for event in events:
        if (event.get("occurred_at") or 0) < start or event.get("gate"):
            continue
        if event.get("reason") in _NOT_A_CHECK:
            continue
        return False
    return True


def spread_patience_spent(events: list[dict], policy: dict, now: datetime) -> int | None:
    """Minutes the spread gate has held this position's close in one session's `events`, once that
    reaches the policy's `spread_gate_patience_minutes`; None before that, or when it never held."""
    limit = policy.get("spread_gate_patience_minutes")
    held = [e["occurred_at"] for e in events if e.get("gate") == "spread_too_wide" and e.get("occurred_at")]
    if limit is None or not held:
        return None
    waited = int((now.timestamp() - min(held)) // 60)
    return waited if waited >= int(limit) else None


# Closes that must not wait for a better market. The expiry close's whole point is to be flat
# before the bell; a spread too wide to take a profit at is still a spread to pay, and refusing it
# is exactly how the 2026-08-28 positions ended up settling instead.
MUST_EXIT = ("expiry_close",)


def execution_gate(
    snapshot: dict,
    config: dict,
    strategy: str,
    *,
    now: datetime,
    reason: str | None = None,
    urgent: bool = False,
) -> str | None:
    """Why this mark may not be acted on, or None if it may.

    A `reason` in MUST_EXIT is not held back by the spread gate: the wider market is paid and
    recorded as slippage, because the alternative is an exercise or an assignment. So is an
    `urgent` close -- an assignment-risk close whose dividend goes ex the next trading day, which is
    decided tonight. Any other assignment-risk close waits on the gate like a discretionary one, and
    is taken anyway after `spread_gate_patience_minutes`.

    Separate from `evaluate` so a blocked verdict is still a verdict: it gets recorded with the gate
    that held it, and the next tick reconsiders. Folding this into the decision would make an exit
    the system saw at 09:33 and took at 09:41 indistinguishable from one it did not notice until
    09:41.
    """
    policy = policy_for(strategy, config)
    if not snapshot.get("ok"):
        return "unusable_mark"

    if now.timetz().replace(tzinfo=None) < exec_window_start(policy):
        return "before_exec_window"

    if reason not in MUST_EXIT and not urgent and _spread_blocks(snapshot, policy):
        return "spread_too_wide"
    return None


def _spread_blocks(snapshot: dict, policy: dict) -> bool:
    """Whether any leg is too wide to act on -- wide in PERCENT and in MONEY, both, per leg.

    A percentage alone is the wrong instrument on the way out, where the common case is a short
    that has gone nearly worthless: `bid 0.00 / ask 0.01` is a one-cent buyback and, as a ratio,
    exactly a 200% spread. Measured before this change: 32 distinct positions hit their profit
    target, were refused by the percentage test (5,695 of the gated ticks at exactly 2.000), and
    every one of them rode to expiry instead of taking the exit the 2026-08-12 managed lifecycle
    exists to test. calendars had the same defect on its Friday close (fixed 2026-08-31); curve's
    entry gate documented the identical arithmetic from the other side.

    Judged PER LEG off the snapshot's own quotes: the widest-by-percent and widest-by-money can be
    different legs, and two separate maxima would refuse a structure neither leg justifies. A
    snapshot without quotes falls back to the aggregate percentage, so nothing widens silently.
    """
    max_pct = policy["max_leg_spread_pct"]
    quotes = snapshot.get("quotes")
    if not quotes:
        widest = snapshot.get("max_spread_pct")
        return widest is not None and widest > max_pct
    max_abs = policy.get("max_leg_spread_abs", POLICY_DEFAULTS["max_leg_spread_abs"])
    max_abs_zero_bid = policy.get("max_leg_spread_abs_zero_bid", max_abs)
    for q in quotes.values():
        bid, ask, mid = q.get("bid"), q.get("ask"), q.get("mid")
        if bid is None or ask is None or not mid or mid <= 0:
            continue
        pct = (ask - bid) / mid
        if pct <= max_pct:
            continue
        floor = max_abs_zero_bid if bid == 0.0 else max_abs
        if (ask - bid) > floor:
            return True
    return False
