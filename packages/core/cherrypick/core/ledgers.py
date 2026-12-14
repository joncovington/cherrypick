"""Per-schema readers for every module's paper/live ledger — the one place the net, cost,
capital and session rules live.

Each trading module keeps its own SQLite ledger with its own shape, so anything that wants to
compare them has to normalise first. That normalisation is load-bearing and easy to get subtly
wrong, and it had already been written twice: once in the orchestrator's report and again, by
hand, in the console's TypeScript port (`services/report.ts`, whose own docstring flags the net
rules as "copied exactly"). The two had already drifted -- the orchestrator reads flies from
`fly_positions` where the console reads `fly_books` -- so a third copy was not an option. This
module is the single Python home; anything else derives from it or from the artifact it feeds.

Every closed reader yields the same record shape, keyed by `paper.trade_schema`:

    {arm, symbol, strategy, gross_pnl, cost, net_pnl, slippage, capital, max_profit, session,
     experiment_id}

plus, for the multi-day schemas (earnings, dc_week, pmcc, curve_vx, bwb_132, contango_etf, weeklyput_put,
automations_trade, ladder_lot), `entry_session` -- the session the position was entered,
where `session` is the one it closed
(added 2026-10-12 for `core.compare`, which pairs those arms on the entry they share).

`outcome` (added 2026-10-26, meic_ic and fly_book only) is how the trade ended, in the module's own
words: MEIC's `exit_reason` as recorded, and for flies `fly_outcome` below (completed / stranded /
expired_otm). None where the ledger predates the columns behind it.

`arm` is the suite's word for one configured variant run as its own portfolio (root `CLAUDE.md`).
This module is where the four source spellings become one: `risk_profile` (meic), `arm` (flies),
`book` (calendars/pmcc/curve/bwb) and `profile` (earnings) all land here as `arm`. The columns
themselves still read what they always did, and move later; this is the seam, which is exactly
what it is for. Note that an artifact key is NOT this record — `concentration`'s `out` parameter
exists because the review fact set is still written `by_profile`.

`experiment_id` (added 2026-09-16) is the advisor experiment the row was entered under, stamped by
the module from its session advice decision -- set only on an advised book's rows, None on a
control's and on every row written before the column existed. It is what lets one `advised:<base>`
tag be split back into the experiments that ran on it in turn; the tag names a book, and every
experiment on that base reuses it.

`max_profit` (added 2026-09, for `core.metrics.capture_rate`) is the structure's own defined
ceiling at expiry -- only ever a number for a plain credit structure whose ceiling IS the credit
received (meic_ic, curve_vx): `None` for a debit structure (dc_week, pmcc) whose profit depends
on where the underlying settles, and `None` for a structure whose ceiling needs strike geometry
this per-trade row does not carry (fly_book, bwb_132) or that mixes credit/debit shapes
(earnings) -- see each reader's own comment for why. Deliberately not derived by guessing at a
formula from `capital` alone.

  - "meic_ic"  : MEIC's `ic_trades`; closed = exit_time set; net = pnl - fees; tag = `risk_profile`.
                 Capital at risk is derived: (wing_width - net_credit) x multiplier x quantity.
                 On the live ledger the tag is the account ('live'); `live_arm` carries the arm.
  - "earnings" : earnings' `trades`; closed = closed_at set; net = pnl - entry_cost - exit_cost;
                 tag = `profile`; capital = capital_at_risk stored at entry.
  - "fly_book" : flies' `fly_positions`; closed = status 'settled' and not voided (`void_reason`
                 NULL); net = gross_pnl - fees;
                 tag = arm. P&L only -- the module's book-level floor and the price band it holds
                 over live in `fly_books` and are not summarisable as a per-trade number.
  - "dc_week"  : calendars' `dc_positions`; closed = status 'closed'; net = gross_pnl - fees
                 (fees is the TOTAL modeled cost, entry+exit+settlement, by that module's own
                 convention -- one subtraction, no double counting); tag = book (control / path /
                 advised:control -- comparing the books is the module's point, same reasoning as
                 flies' arm tag); strategy = the structure tag (dc_4_7 vs dc_3_6), because holiday
                 variants are distinct trades that must never pool; capital = entry_debit x 100 x
                 quantity, a long calendar's defined max loss.
  - "pmcc"     : pmcc's `pmcc_positions` (`pmcc_99` until 2026-10-04, still resolved -- see
                 SCHEMA_ALIASES); closed = status 'closed'; net = gross_pnl - fees (fees
                 is the TOTAL modeled cost, entry+exit+rolls+settlement, that module's own
                 convention); tag = book (control / advised:control); capital =
                 net_debit x 100 x quantity, the structure's defined max loss.

  - "contango_etf": contango's `contango_positions`, one row per HOLDING STINT (the shares an arm
                 bought on one switch and sold on the next); closed = status 'closed'; net =
                 net_pnl as stored (gross - fees - slippage: fills are at mid and slippage is its
                 own column there, so `cost` here is fees + slippage); tag = arm; capital = the
                 stint's purchase (shares x entry mid), all of it at risk in a fund.
  - "weeklyput_put": weeklyput's `weeklyput_positions`, one short index put (on a spread arm, with
                 the put bought below it) held to the expiry's posted close; closed = status
                 'closed'; net = net_pnl as stored (gross - fees - settlement - slippage, each its
                 own column; fills at mid); tag = arm; capital = a spread's stored buying power
                 (width x 100 x quantity less the credit), else strike x 100 x quantity, the naked
                 put's cash-secured maximum loss; the session is the
                 expiry (the print may post, and the row close, on the next morning); `outcome`
                 is `exit_reason` (expired / settled / assigned).
  - "automations_trade": the automations' `automations_positions`, one defined-risk structure (any arm)
                 closed by a touch, a profit target, a time exit, or held to the expiry's posted close;
                 closed = status 'closed'; net = net_pnl as stored (gross - fees - settlement - slippage, each
                 its own column; fills at mid, net at the suite's slippage model); tag = arm;
                 capital = the structure's maximum loss at the mid (a debit structure's debit);
                 `max_profit` is the structure's ceiling when it has one; the session is the day the
                 trade ended (the expiry for a held position, whose print may post the next morning);
                 `outcome` is `exit_reason` (touch / profit_target / time / settlement).
  - "ladder_lot": ladder's `ladder_positions`, one share lot (any arm) bought on a dip and sold at its
                 own target; closed = status 'closed'; net = net_pnl as stored (gross - fees -
                 settlement - slippage, each its own column; fills at the resting limit, so
                 slippage and settlement are zero and fees are the sale's pass-throughs); tag = arm;
                 capital = the lot's purchase (shares x buy price), all of it at risk in a fund and
                 no defined maximum loss, so no R multiple; the session is the sale's; `entry_session`
                 the buy's; `outcome` is `exit_reason` (target_gain / target_breakeven /
                 target_floor).

The cost split (added 2026-10-12, for the suite's money layout in the root `CLAUDE.md`): beside
`cost` -- each module's TOTAL cost, unchanged, so `net_pnl = gross_pnl - cost` still holds -- every
closed record carries the parts:

    fees            trading fees only (commission, exchange): `cost` less settlement, less slippage
                    where slippage is a charged cost
    settlement      exercise / assignment / delivery charges, or None where the row never recorded
                    the split (then the charge, if any, is still inside `fees` -- never a zero)
    slippage_basis  "in_gross" (the modelled fill already concedes it: meic, flies -- slippage is a
                    measure, never subtracted again) or "cost" (fills at mid, slippage charged as
                    its own cost: earnings, calendars, pmcc, curve, bwb, contango)
    entry_credit    the credit received at entry, whole-position dollars, for a single-credit
                    structure (meic, curve, bwb); None elsewhere
    entry_premium   the premium at entry, received or paid, as a positive whole-position dollar
                    figure: what a cost drag (costs / premium) divides by. Earnings fills it (its
                    structures mix credits and debits, so it has no `entry_credit`); a schema that
                    does not fill it has no such key, and a row that never recorded it reads None

so `gross_pnl - fees - (settlement or 0) - (slippage if basis is "cost" else 0) == net_pnl` on
every row. The rules are the console's (`readers/*TradeCash`), which drew the layout first.

The trade fields (for `core.analysis`, packages/core/docs/module-map.md):

    entry_time, exit_time   ISO timestamps as the module stamped them
    entry_spot, exit_spot   the underlying at entry, and at exit (the settlement print for a
                            settled position)

A schema whose reader does not yet supply them simply has no such keys; a reader that supplies
them reports None for a row that never recorded the value. A consumer reads them with `.get` and
says which records lacked them, never treats an absent spot as no move. Every schema now supplies
them (2026-10-17): fly_book all four; meic_ic and earnings the two times (neither records an
underlying price); dc_week, pmcc, curve_vx and bwb_132 all four, exit spot only for a position that
settled at expiry; contango_etf all four, its "spot" being the held fund's own mid;
ladder_lot all four, the fund's bid at the buy and at the sale.

`None` never means zero anywhere in here. A row written before an instrumentation column existed
reports `slippage: None` and `capital: None`, because "not recorded" and "was zero" are different
facts and averaging them together is how a cost model quietly flatters itself. The same holds for
the money itself where a ledger can close a row without it (meic's `pnl`/`fees`, earnings' `pnl`
and costs, contango's stored figures): `gross_pnl`, `cost` and `net_pnl` are None there, and
`core.metrics` and the orchestrator report leave such a record out of every sum and count it as
unscored. The other schemas write their money in the same statement that closes the row.

OPEN_READERS is a deliberately separate registry answering "what is still on the book", not "what
settled". Only a multi-day strategy carries overnight; the 0DTE modules are empty by construction
rather than by a query that could surface an unsettled 0DTE position as though it were a hold.
Its records carry `capital` under the same name the closed records use (they said `capital_at_risk`
until 2026-09-24 -- one quantity, two names across the two registries). The artifacts built from
them -- the report's `open` block, review's `carried_overnight` -- still write `capital_at_risk`,
which is an accurate name for a persisted key and not the record's. An open record whose capital
is unknown carries None, like a closed one (until 2026-09-24 the open readers wrote 0.0, which a
total then counted as a real, riskless position); the totals built from them sum what is known
and say how much is not (`capital_unknown`).

OPEN_AS_OF_READERS answers the same question for the close of a past session: `reader(conn, session)`
reads each ledger's own entry and exit dates, so it gives the same answer on any later day, where
OPEN_READERS gives only today's book. A position is held at the close of S if it was entered on or
before S, never cancelled, and not closed on or before S: an exit on S means held at S's open and
gone by its close, and an entry after S was not yet a position. The exit date is the module's own
(`closed_session`, `exit_session`, `settle_session`, `sell_session`, or earnings' `closed_at` read as
a local session). A closed row that never recorded its exit date cannot be placed in time and is left
out. Its records are OPEN_READERS' records; the 0DTE schemas answer empty.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timedelta

from cherrypick.core import db as core_db
from cherrypick.core import fees as core_fees
from cherrypick.core.clock import ET as _ET

# Read-only connection, shared suite-wide. core.db.connect_ro percent-escapes the path, so
# '?'/'#'/'%' in a directory name cannot silently change the URI's meaning.
connect_ro = core_db.connect_ro


#: Statuses that are NOT on the book, for the open readers' `status NOT IN` filter. `cancelled` is
#: an order never established (bwb's live loop writes it when an entry does not fill); until
#: 2026-10-12 the open readers said `status != 'closed'` and counted one as carried capital.
#: calendars, pmcc and curve write neither today (open / short_settled / closed), so for them the
#: filter is the same rule stated once.
_NOT_ON_BOOK = "('closed', 'cancelled')"


def _held_where(as_of: str | None, now: str, entry_col: str, exit_col: str) -> tuple[str, list]:
    """The WHERE clause (and its parameters) for a ledger table's held positions. With no `as_of`, `now`
    -- the schema's own "still on the book" test. With a session, the as-of rule (see the module docstring):
    entered on or before that session, not cancelled, and either not closed at all or closed on a later
    session. A row closed on the session itself was held at its open and not at its close, so it is not
    here; one entered after it was not yet a position. A closed row that never recorded its exit session
    cannot be placed in time and is left out."""
    if as_of is None:
        return now, []
    # A schema whose own test is `status = 'open'` writes only open and closed; any other status there
    # is not a position this reader understands, so it is not guessed to be held.
    known = (
        "status IN ('open', 'closed')" if now == "status = 'open'" else "COALESCE(status, '') != 'cancelled'"
    )
    return (
        f"{known} AND {entry_col} <= ? "
        f"AND (({exit_col} IS NULL AND COALESCE(status, '') != 'closed') OR {exit_col} > ?)",
        [as_of, as_of],
    )


def _plus(a: float | None, b: float | None) -> float | None:
    """a + b, or None when either is unrecorded -- a sum with a hole in it is not a total."""
    return None if a is None or b is None else a + b


def _less(a: float | None, b: float | None) -> float | None:
    """a - b, or None when either is unrecorded."""
    return None if a is None or b is None else a - b


def _round2(v: float | None) -> float | None:
    return None if v is None else round(v, 2)


def meic_fee_fill(conn, ic_order_id) -> float | None:
    """The fee a MEIC row with no recorded fee would have paid (`core.fees.ic_row_fee`), from its
    `ic_trades` row and its per-side endings in `ic_spread_legs`. None when the row cannot be
    priced: no legs record, a side with no ending, or a missing strike, width, settlement price,
    symbol or quantity. The broker's figure replaces it once reconciled (`fees` is written)."""
    if ic_order_id is None:
        return None
    try:
        cols = _table_cols(conn, "ic_trades")
        extra = "".join(_opt(cols, c) for c in ("put_wing", "call_wing", "settle_underlying"))
        row = conn.execute(
            f"SELECT symbol, quantity, put_strike, call_strike, wing_width{extra} FROM ic_trades"
            " WHERE ic_order_id = ?",
            (ic_order_id,),
        ).fetchone()
        legs = conn.execute(
            "SELECT side, status, exit_time FROM ic_spread_legs WHERE ic_order_id = ?", (ic_order_id,)
        ).fetchall()
    except sqlite3.Error:
        return None
    if row is None:
        return None
    rec = {k: row[k] for k in row.keys()}
    ends = {lg["side"]: {"status": lg["status"], "exit_time": lg["exit_time"]} for lg in legs}
    if any(e["status"] == "open" for e in ends.values()):
        return None
    fee = core_fees.ic_row_fee(rec, ends, ndigits=4)
    return None if fee is None else round(fee, 2)


def meic_is_live(r) -> bool:
    """A MEIC row the live account traded: `execution_mode` 'live', or the account tag `live`."""
    mode = _get(r, "execution_mode")
    return mode == "live" if mode else _get(r, "arm") == "live"


def _meic_fee(r):
    """A raw MEIC row's fee: the recorded `fees`, else the fill a reader attached as `fee_fill`."""
    return r["fees"] if r["fees"] is not None else _get(r, "fee_fill")


#: Earnings exit reasons where the position ended at expiry rather than by a closing order.
EARNINGS_EXPIRY_EXITS = frozenset({"expired", "front_expiry"})


def earnings_costs(r) -> tuple[float | None, float | None]:
    """An earnings row's (entry_cost, exit_cost), each the recorded figure or, when missing, the
    fee schedule's charge for that side (`core.fees.apply_entry_costs`/`apply_exit_costs` over the
    row's `legs_json` and `quantity`, no slippage: a fill has no quotes to cross). Paper fees are
    modeled anyway, so a filled side carries no marker. A side stays None when the row cannot be
    priced (no legs or no quantity), and so does the exit of a position that ended at expiry
    (`EARNINGS_EXPIRY_EXITS`): it paid settlement per ITM leg, not the close schedule."""
    entry, exit_ = r["entry_cost"], r["exit_cost"]
    if entry is not None and exit_ is not None:
        return entry, exit_
    try:
        legs = json.loads(_get(r, "legs_json") or "[]")
    except (TypeError, ValueError):
        legs = []
    qty = _get(r, "quantity")
    if not legs or not qty:
        return entry, exit_
    order = {"order": {"legs": legs}}
    flat = [{"bid": 0.0, "ask": 0.0}] * len(legs)
    if entry is None:
        entry = core_fees.apply_entry_costs(order, flat, qty, {}, symbol=r["symbol"])["total_cost"]
    if exit_ is None and _get(r, "exit_reason") not in EARNINGS_EXPIRY_EXITS:
        exit_ = core_fees.apply_exit_costs(order, flat, qty, {}, symbol=r["symbol"])["total_cost"]
    return entry, exit_


def row_kinds(schema: str, r) -> list[str]:
    """The modeled kinds one raw ledger row carries beside its `ROW_NET` figure: `fee_estimated` on a
    live MEIC row whose net stands on the filled fee, else none."""
    if schema == "meic_ic" and r["fees"] is None and _get(r, "fee_fill") is not None and meic_is_live(r):
        return ["fee_estimated"]
    return []


MEIC_UNTAGGED = "unassigned"
EARNINGS_UNTAGGED = "default"
FLIES_UNTAGGED = "unassigned"

SLIPPAGE_IN_GROSS = "in_gross"
SLIPPAGE_COST = "cost"
#: Where each schema's slippage sits: inside gross (the modelled fill concedes it) or charged as a
#: cost. A figure subtracted in one module and not in another is never one unqualified number.
SLIPPAGE_BASIS = {
    "meic_ic": SLIPPAGE_IN_GROSS,
    "fly_book": SLIPPAGE_IN_GROSS,
    "earnings": SLIPPAGE_COST,
    "dc_week": SLIPPAGE_COST,
    "pmcc": SLIPPAGE_COST,
    "curve_vx": SLIPPAGE_COST,
    "bwb_132": SLIPPAGE_COST,
    "contango_etf": SLIPPAGE_COST,
    "weeklyput_put": SLIPPAGE_COST,
    "automations_trade": SLIPPAGE_COST,
    "ladder_lot": SLIPPAGE_COST,
}


def _cost_split(schema: str, total: float | None, settlement, slippage) -> dict:
    """The record's `fees` / `settlement` / `slippage_basis`, from the module's total cost. Each
    part comes out of the total once: settlement where it was recorded, slippage where it is a
    charged cost and was recorded. What was never split stays inside `fees`. A total that was
    never recorded (`cost` None, the n/r rows above) leaves `fees` None too, never a zero."""
    basis = SLIPPAGE_BASIS[schema]
    charged = slippage if (basis == SLIPPAGE_COST and slippage is not None) else 0.0
    # Unrounded, like `cost`: a total over hundreds of rows must add back to the summed net, and
    # rounding each row's part to the cent drifted MEIC's day by ~$1 over 494 trades.
    return {
        "fees": None if total is None else total - (settlement or 0.0) - charged,
        "settlement": settlement,
        "slippage_basis": basis,
    }


def _opt(cols: set, name: str) -> str:
    """`, name` when the column exists, else '' -- for a column added after a ledger's first rows."""
    return f", {name}" if name in cols else ""


def _get(r, name: str):
    """A row's column, or None when the reader did not select it (an older ledger)."""
    return r[name] if name in r.keys() else None


#: The columns behind the trade fields (`entry_time`, `exit_time`, `entry_spot`, `exit_spot`; see
#: the module docstring) for the multi-day schemas, which share one shape. `settlement_spot` is
#: written only when a position settles at expiry, so an early close reads exit_spot None --
#: unknown, never the entry spot or a guess. contango holds the fund itself, so its "spot" is the
#: fund's own mid. flies, MEIC and earnings set theirs in their own readers.
_SETTLED_SPOT_COLUMNS = {
    "position_id": "position_id",
    "entry_time": "entry_time",
    "exit_time": "closed_at",
    "entry_spot": "entry_spot",
    "exit_spot": "settlement_spot",
}
_TRADE_COLUMNS = {
    "dc_week": _SETTLED_SPOT_COLUMNS,
    "pmcc": _SETTLED_SPOT_COLUMNS,
    "curve_vx": _SETTLED_SPOT_COLUMNS,
    "bwb_132": _SETTLED_SPOT_COLUMNS,
    "contango_etf": {
        "position_id": "position_id",
        "entry_time": "entry_time",
        "exit_time": "exit_time",
        "entry_spot": "entry_mid",
        "exit_spot": "exit_mid",
    },
    # The underlying at entry, and the expiry's posted close (the settlement print).
    "weeklyput_put": {
        "position_id": "position_id",
        "entry_time": "entry_time",
        "exit_time": "settle_time",
        "entry_spot": "entry_spot",
        "exit_spot": "settle_price",
    },
    # The underlying at entry and at the close; a held position's close is the posted print.
    "automations_trade": {
        "position_id": "position_id",
        "entry_time": "entry_time",
        "exit_time": "exit_time",
        "entry_spot": "entry_spot",
        "exit_spot": "exit_spot",
    },
    # The fund's own bid at the buy and at the sale (a share lot's "spot" is the fund itself).
    "ladder_lot": {
        "position_id": "position_id",
        "entry_time": "buy_time",
        "exit_time": "sell_time",
        "entry_spot": "buy_bid",
        "exit_spot": "sell_bid",
    },
}


def _trade_select(conn, table: str, schema: str) -> str:
    """The SELECT fragment for `schema`'s trade-field columns that `table` has (an older ledger
    may lack some), aliased so they never collide with a column the reader already selects."""
    cols = _table_cols(conn, table)
    return "".join(f", {col} AS _tf_{field}" for field, col in _TRADE_COLUMNS[schema].items() if col in cols)


def _trade_fields(r, schema: str) -> dict:
    """The record's trade fields from a row selected with `_trade_select`; None where absent."""
    return {field: _get(r, f"_tf_{field}") for field in _TRADE_COLUMNS[schema]}


# --------------------------------------------------------------------------- per-schema readers
def session_from_epoch(closed_at) -> str:
    """Trading-session date (ISO) from an epoch-seconds close time; '' if unparseable."""
    try:
        return date.fromtimestamp(float(closed_at)).isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        return ""


def _net(gross, *costs) -> float | None:
    """gross less every cost given; None when the gross itself was never recorded. A missing cost
    column subtracts nothing (the closed readers' long-standing convention)."""
    if gross is None:
        return None
    return gross - sum((c or 0.0) for c in costs)


#: The net rule per schema, over one raw ledger row (anything indexable by column name). The
#: closed readers below compute `net_pnl` with the same `_net` over the same columns, and a surface
#: that shows a single row's P&L -- the trade notifier's exit cards -- calls these rather than
#: re-deriving: MEIC's `pnl` and
#: earnings' `pnl` are GROSS, and printing either under "P&L" overstated every exit by its fees.
#: None means the row has no gross yet (or, for contango, no stored net): render it as unrecorded.
#: MEIC and earnings follow their closed readers' stricter rule (2026-10-12): a missing cost
#: column there is n/r too, never a costless trade.
ROW_NET = {
    "meic_ic": lambda r: _less(r["pnl"], _meic_fee(r)),
    "earnings": lambda r: _less(r["pnl"], _plus(*earnings_costs(r))),
    "fly_book": lambda r: _net(r["gross_pnl"], r["fees"]),
    "dc_week": lambda r: _net(r["gross_pnl"], r["fees"]),
    "pmcc": lambda r: _net(r["gross_pnl"], r["fees"]),
    "curve_vx": lambda r: _net(r["gross_pnl"], r["fees"]),
    "bwb_132": lambda r: _net(r["gross_pnl"], r["fees"]),
    # contango stores the whole layout on the row (gross - fees - slippage = net); read, not derived.
    "contango_etf": lambda r: r["net_pnl"],
    "weeklyput_put": lambda r: r["net_pnl"],
    "automations_trade": lambda r: r["net_pnl"],
    "ladder_lot": lambda r: r["net_pnl"],
}


_table_cols = core_db.column_set


def _experiment_select(conn, table: str) -> tuple[str, bool]:
    """(", experiment_id" or "", present): the optional attribution column, sniffed so a ledger
    that predates it reads with experiment_id=None rather than failing."""
    present = "experiment_id" in _table_cols(conn, table)
    return (", experiment_id" if present else ""), present


def _entry_select(conn, table: str, column: str = "entry_session") -> tuple[str, bool]:
    """(", <column>" or "", present) for the session a multi-day position was ENTERED. Closed
    records carry it as `entry_session` (added 2026-10-12) beside `session`, the close: arms of one
    module enter together and exit by different rules, so a paired comparison of a multi-day
    structure keys on the entry (`core.compare`). None where the ledger predates the column."""
    present = column in _table_cols(conn, table)
    return (f", {column}" if present else ""), present


def _session_where(column_expr: str, start: str | None, end: str | None) -> tuple[str, list]:
    """SQL fragment + params bounding a session-date expression to [start, end] (inclusive,
    either side optional). Pushed into the readers so an all-time table scan isn't the only
    way to ask about one day or one range."""
    clauses, params = "", []
    if start:
        clauses += f" AND {column_expr} >= ?"
        params.append(start)
    if end:
        clauses += f" AND {column_expr} <= ?"
        params.append(end)
    return clauses, params


def _meic_closed(conn, start: str | None = None, end: str | None = None) -> list[dict]:
    # slippage_dollars (cumulative modeled slippage on the trade's fills) rides along when
    # the column exists; older DBs degrade to slippage=None rather than failing the reader.
    # Slippage is linear in the modeled fraction, so net at a stressed 2x fraction is
    # exactly net - slippage — the cost-sensitivity column every reading carries.
    cols = _table_cols(conn, "ic_trades")
    has_slip = "slippage_dollars" in cols
    slip_col = ", slippage_dollars" if has_slip else ""
    has_capital = {"wing_width", "net_credit", "quantity"} <= cols
    cap_cols = ", wing_width, net_credit, quantity" if has_capital else ""
    mult_col = ", dollar_multiplier" if "dollar_multiplier" in cols else ""
    # A condor's session is the day it traded (`trade_date`), not its exit's date: a settlement
    # written after midnight (live trade 14, 2026-11-02, settled at 00:39) is still that day's.
    exit_day = "substr(exit_time, 1, 10)"
    session_col = f"COALESCE(trade_date, {exit_day})" if "trade_date" in cols else exit_day
    where, params = _session_where(session_col, start, end)
    exp_col, has_exp = _experiment_select(conn, "ic_trades")
    arm = core_db.arm_column(conn, "ic_trades")  # `risk_profile` until meic's column moves
    rows = conn.execute(
        f"SELECT symbol, {arm} AS arm, pnl, fees, exit_time, {session_col} AS session_date"
        f"{slip_col}{cap_cols}{mult_col}{exp_col}"
        f"{_opt(cols, 'settlement_fees')}{_opt(cols, 'entry_time')}{_opt(cols, 'ic_order_id')}"
        f"{_opt(cols, 'exit_reason')}{_opt(cols, 'live_arm')}{_opt(cols, 'execution_mode')}"
        f" FROM ic_trades WHERE exit_time IS NOT NULL{where}",
        params,
    ).fetchall()

    def _capital(r):
        # An IC's capital at risk = (wing width - credit received) x multiplier x quantity.
        # This is what makes return-on-capital comparable: a 2-wide and a 10-wide IC stop
        # weighing equally. None (not zero) when the row can't support the computation.
        if not has_capital or r["wing_width"] is None:
            return None
        mult = r["dollar_multiplier"] if mult_col and r["dollar_multiplier"] else 100.0
        cap = (float(r["wing_width"]) - float(r["net_credit"] or 0.0)) * mult * (r["quantity"] or 1)
        return round(cap, 2) if cap > 0 else None

    def _max_profit(r):
        # An IC's max profit AT EXPIRY is the credit received x multiplier x quantity -- the
        # trade's own defined ceiling, same columns _capital already reads with the same
        # confidence (both already selected for the capital computation above).
        if not has_capital or r["net_credit"] is None:
            return None
        mult = r["dollar_multiplier"] if mult_col and r["dollar_multiplier"] else 100.0
        mp = float(r["net_credit"]) * mult * (r["quantity"] or 1)
        return round(mp, 2) if mp > 0 else None

    def _fee(r):
        # A row with a gross and no recorded fee is filled with what it would have paid (#1858);
        # paper fees are all modeled anyway, so only a live row says so (`fee_estimated`).
        if r["fees"] is not None or r["pnl"] is None:
            return r["fees"], False
        fill = meic_fee_fill(conn, _get(r, "ic_order_id"))
        return fill, fill is not None and meic_is_live(r)

    fees = [_fee(r) for r in rows]
    return [
        {
            "arm": r["arm"] or MEIC_UNTAGGED,
            # A live row's `arm` is the account ('live'), which the live kill check reads; the arm that
            # took the trade (`live.arm`, written at entry) rides beside it (`by_arm_that_took_it`).
            # None on paper and older rows.
            "live_arm": _get(r, "live_arm"),
            "experiment_id": (r["experiment_id"] if has_exp else None),
            "symbol": r["symbol"],
            "strategy": None,
            # gross = spread P&L (already at the modeled fill prices); cost = exchange fees.
            # A closed row can carry neither: the live book's 2026-06-29 stop has an exit_time and
            # NULL pnl and fees. That is n/r (None), never a flat, costless trade.
            "gross_pnl": r["pnl"],
            "cost": fee,
            "net_pnl": _less(r["pnl"], fee),
            "fee_estimated": estimated,
            "slippage": (r["slippage_dollars"] if has_slip else None),
            **_cost_split(
                "meic_ic",
                fee,
                _get(r, "settlement_fees"),
                r["slippage_dollars"] if has_slip else None,
            ),
            "entry_credit": _max_profit(r),
            "capital": _capital(r),
            "max_profit": _max_profit(r),
            # Session date for calibration (distinct-days count): the day the condor traded.
            "session": r["session_date"] or "",
            # The trade fields (module docstring). MEIC enters many condors a session, so their
            # times are what tell overlapping positions from sequential ones. No spot here yet.
            "entry_time": _get(r, "entry_time"),
            "exit_time": r["exit_time"],
            # The condor's order id, which its filled entry attempt carries too (core.trace).
            "position_id": _get(r, "ic_order_id"),
            "outcome": _get(r, "exit_reason"),
        }
        for r, (fee, estimated) in zip(rows, fees, strict=True)
    ]


def _earnings_closed(conn, start: str | None = None, end: str | None = None) -> list[dict]:
    cols = _table_cols(conn, "trades")
    has_slip = "entry_slippage" in cols and "exit_slippage" in cols
    slip_cols = ", entry_slippage, exit_slippage" if has_slip else ""
    has_capital = "capital_at_risk" in cols
    cap_col = ", capital_at_risk" if has_capital else ""
    # No SQL pushdown here on purpose: closed_at is epoch seconds and the session date is
    # the LOCAL calendar day (session_from_epoch); SQLite's date(...,'unixepoch') is UTC,
    # so a SQL bound would shift evening closes across the session boundary. The table is
    # small (one row per position), so the bound is applied below, in Python, on the local
    # session. Until 2026-10-17 it was not applied here at all -- this said run() would, and
    # only the orchestrator's run() did -- so every other caller (the metrics, analysis and
    # compare bridges) read earnings' whole history whatever start/end it passed.
    exp_col, has_exp = _experiment_select(conn, "trades")
    open_col, has_open = _entry_select(conn, "trades", "opened_at")
    arm = core_db.arm_column(conn, "trades")  # `profile` until earnings' column moves
    rows = conn.execute(
        f"SELECT symbol, {arm} AS arm, strategy, pnl, entry_cost, exit_cost, closed_at"
        f"{slip_cols}{cap_col}{exp_col}{open_col}{_opt(cols, 'settlement_fees')}{_opt(cols, 'order_id')}"
        f"{_opt(cols, 'entry_credit')}{_opt(cols, 'legs_json')}{_opt(cols, 'quantity')}"
        f"{_opt(cols, 'exit_reason')}"
        " FROM trades WHERE closed_at IS NOT NULL"
    ).fetchall()

    def _slip(r):
        if not has_slip or (r["entry_slippage"] is None and r["exit_slippage"] is None):
            return None  # pre-instrumentation row — unknown, not zero
        return (r["entry_slippage"] or 0.0) + (r["exit_slippage"] or 0.0)

    return [
        {
            "arm": r["arm"] or EARNINGS_UNTAGGED,
            "experiment_id": (r["experiment_id"] if has_exp else None),
            "symbol": r["symbol"],
            "strategy": r["strategy"],
            # gross = mid-priced spread P&L; cost = commission + pass-through + slippage.
            # `save-close` writes pnl and exit_cost from whatever the caller passed, so a closed
            # row can lack either: n/r (None), never zero.
            "gross_pnl": r["pnl"],
            # A missing cost side is filled from the fee schedule (`earnings_costs`, #1858).
            "cost": _plus(*earnings_costs(r)),
            "net_pnl": _less(r["pnl"], _plus(*earnings_costs(r))),
            "slippage": _slip(r),
            # entry_cost + exit_cost carry the slippage charge and (exit_cost) any settlement fee.
            **_cost_split(
                "earnings",
                _plus(*earnings_costs(r)),
                _get(r, "settlement_fees"),
                _slip(r),
            ),
            "entry_credit": None,  # credit and debit structures mixed; no one credit to name
            # Stored signed (negative a credit received, positive a debit paid), per share and already
            # times quantity: the premium either way is its size x 100.
            "entry_premium": _premium(_get(r, "entry_credit")),
            # sizing.compute_position_size's defined max loss, stored at entry.
            "capital": (r["capital_at_risk"] if has_capital else None),
            # Earnings mixes credit and debit-shaped defined-risk strategies (module CLAUDE.md) --
            # no single ceiling formula holds across `strategy`, so this stays unmeasured rather
            # than guessed. Deferred, not abandoned (issue #996).
            "max_profit": None,
            "session": session_from_epoch(r["closed_at"]),
            "entry_session": (session_from_epoch(r["opened_at"]) or None) if has_open else None,
            # The trade fields: earnings stamps epoch seconds, read here as local ISO time (the
            # same local day `session` is). It records no underlying price, so both spots are None.
            "entry_time": _iso_from_epoch(r["opened_at"]) if has_open else None,
            "exit_time": _iso_from_epoch(r["closed_at"]),
            "entry_spot": None,
            "exit_spot": None,
            "position_id": _get(r, "order_id"),
        }
        for r in rows
        if _in_bounds(session_from_epoch(r["closed_at"]), start, end)
    ]


def _premium(entry_credit) -> float | None:
    """Earnings' stored `entry_credit` as the premium at entry in whole-position dollars, or None."""
    return None if entry_credit is None else round(abs(float(entry_credit)) * 100, 2)


def _iso_from_epoch(value) -> str | None:
    """Epoch seconds as an ET ISO timestamp with its offset, or None if absent or unreadable. ET,
    not the machine's zone, because every other module stamps ET and the hour buckets read it so."""
    try:
        return datetime.fromtimestamp(float(value), _ET).isoformat(timespec="seconds")
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _in_bounds(session: str, start: str | None, end: str | None) -> bool:
    """`session` within [start, end], either side optional -- the Python twin of `_session_where`,
    for a reader whose session date cannot be computed in SQL. An unparseable session ('') is kept
    only when neither bound is set: a bound it cannot be compared against excludes it."""
    if start and not (session and session >= start):
        return False
    return not (end and not (session and session <= end))


def _flies_not_void(conn) -> str:
    """The SQL that keeps flies' voided rows out. flies voids a row by stamping `void_reason` and
    leaving it `settled` with its P&L, so status alone counts them (47 paper rows, -994.41 as of
    2026-10-12: the 08-04..06 bwb rolls and the 10-08 outage). The module's own read surfaces and
    the console exclude them; a ledger older than the column has nothing voided, so it reads whole."""
    return " AND void_reason IS NULL" if "void_reason" in _table_cols(conn, "fly_positions") else ""


def _flies_closed(conn, start: str | None = None, end: str | None = None) -> list[dict]:
    """cherrypick-flies' `fly_positions`; closed = settled. The attribution tag is the ARM, because
    comparing the arms is the entire point of the module — a per-symbol view would hide the one
    contrast the experiment exists to draw. Read straight off the row rather than against a known list,
    so an arm added on the module side (wide_wing joined gex / time_window / control on 2026-07-27)
    appears here without a change on this side."""
    # center_reason arrived after the first release, so an older ledger simply has no centring
    # provenance -- degrade to None rather than failing the whole read, the same way this file
    # already treats slippage_dollars and the capital columns.
    cols = _table_cols(conn, "fly_positions")
    has_reason = "center_reason" in cols
    reason_col = ", center_reason" if has_reason else ""
    where, params = _session_where("trade_date", start, end)
    exp_col, has_exp = _experiment_select(conn, "fly_positions")
    extra = _opt(cols, "settlement_fees") + _opt(cols, "slippage_dollars")
    extra += "".join(_opt(cols, c) for c in _FLIES_TRADE_COLUMNS) + _opt(cols, "book_id")
    has_outcome = set(_FLIES_OUTCOME_COLUMNS) <= cols
    extra += "".join(f", {c}" for c in _FLIES_OUTCOME_COLUMNS) if has_outcome else ""
    rows = conn.execute(
        f"SELECT symbol, arm, entry_mode, gross_pnl, fees, trade_date{reason_col}{exp_col}{extra} "
        f"FROM fly_positions WHERE status = 'settled'{_flies_not_void(conn)}{where}",
        params,
    ).fetchall()
    # Each book's session peak risk, which flies records at settlement (fly_books.peak_risk). Flies
    # carries no per-trade capital (a legged book's risk depends on completion), so this is the
    # capital core.analysis reads for it. None where the book never recorded one.
    peaks: dict = {}
    if "book_id" in cols and "peak_risk" in _table_cols(conn, "fly_books"):
        peaks = {
            b["book_id"]: b["peak_risk"] for b in conn.execute("SELECT book_id, peak_risk FROM fly_books")
        }
    return [
        {
            "arm": r["arm"] or FLIES_UNTAGGED,
            "experiment_id": (r["experiment_id"] if has_exp else None),
            "symbol": r["symbol"],
            # legged vs outright: the two entry mechanisms perform differently enough that
            # aggregating them would average away the finding.
            "strategy": r["entry_mode"],
            # How the centre was actually chosen. A GEX-centred arm degrades to ATM when the
            # streamer has no OI cached, at which point it IS the control arm under a different
            # name -- the module records this precisely so those samples can be excluded, and
            # nothing was excluding them. On 2026-08-12 `gex-intrinsic` centred `atm` on all four
            # entries and reported results identical to `control` to the cent, which a reader
            # would otherwise take as two arms agreeing rather than one arm run twice.
            "center_reason": (r["center_reason"] if has_reason else None),
            "gross_pnl": (r["gross_pnl"] or 0.0),
            "cost": (r["fees"] or 0.0),
            "net_pnl": _net(r["gross_pnl"] or 0.0, r["fees"]),
            # The fills already price the haircut into gross_pnl, so `slippage_dollars` is a
            # measure, never subtracted again (basis in_gross, like meic's). None on a row from
            # before the column -- unknown, not zero -- and likewise capital: a legged book's risk
            # depends on completion state.
            "slippage": _get(r, "slippage_dollars"),
            **_cost_split(
                "fly_book", r["fees"] or 0.0, _get(r, "settlement_fees"), _get(r, "slippage_dollars")
            ),
            "entry_credit": None,  # legged/debit/bwb entry modes: no single credit to name
            "capital": None,
            # A fly's max profit at expiry is a payoff-curve computation over the book's actual
            # centres and wing structure, not a fixed formula this per-trade row can support --
            # same reasoning as capital above (a legged book's shape depends on completion state).
            "max_profit": None,
            "session": r["trade_date"] or "",
            # The trade fields (see the module docstring). A fly is entered and cash-settled in one
            # session, so its exit spot is the settlement print, never a mark.
            "entry_time": _get(r, "entry_time"),
            "exit_time": _get(r, "exit_time"),
            "entry_spot": _get(r, "underlying_at_entry"),
            "exit_spot": _get(r, "settlement_price"),
            "position_id": _get(r, "position_id"),
            # The position's book and that book's recorded session peak risk (above).
            "book_id": _get(r, "book_id"),
            "book_peak_risk": peaks.get(_get(r, "book_id")),
            "outcome": fly_outcome(r["kind"], r["completed_at"], r["expiry_payoff"]) if has_outcome else None,
        }
        for r in rows
    ]


#: fly_positions columns behind the trade fields, each selected only where the ledger has it.
_FLIES_TRADE_COLUMNS = ("position_id", "entry_time", "exit_time", "underlying_at_entry", "settlement_price")

#: The columns `fly_outcome` reads, selected together or not at all.
_FLIES_OUTCOME_COLUMNS = ("kind", "completed_at", "expiry_payoff")

# How a flies position ended. A strand that ran to a loss is what flies' losses are made of; one that
# completed into a fly, or expired out of the money with its whole credit, is not. flies.analytics
# scores its closes with this same rule, so the backtest's exit breakdown and flies' own reads agree.
FLY_COMPLETED = "completed"
FLY_STRANDED = "stranded"
FLY_EXPIRED_OTM = "expired_otm"


def fly_outcome(kind, completed_at, expiry_payoff) -> str:
    if kind == "fly" or completed_at is not None:
        return FLY_COMPLETED
    return FLY_STRANDED if expiry_payoff is not None and float(expiry_payoff) < 0 else FLY_EXPIRED_OTM


CALENDARS_UNTAGGED = "unassigned"


def _calendars_closed(conn, start: str | None = None, end: str | None = None) -> list[dict]:
    """calendars' `dc_positions`; closed = status 'closed'. The attribution tag is the BOOK
    (control / path / advised:control) — the exit experiment's contrast, same reasoning as flies'
    arm tag — and `strategy` carries the structure tag, because a Tuesday-entry dc_3_6 is a
    different trade from a dc_4_7 and pooling them would blend structures."""
    where, params = _session_where("closed_session", start, end)
    exp_col, has_exp = _experiment_select(conn, "dc_positions")
    ent_col, has_ent = _entry_select(conn, "dc_positions")
    settle_col = _opt(_table_cols(conn, "dc_positions"), "settlement_fees")
    rows = conn.execute(
        f"SELECT symbol, arm, structure, gross_pnl, fees, entry_slippage, exit_slippage, "
        f"entry_debit, quantity, closed_session{exp_col}{ent_col}{settle_col}"
        f"{_trade_select(conn, 'dc_positions', 'dc_week')} FROM dc_positions "
        f"WHERE status = 'closed'{where}",
        params,
    ).fetchall()

    def _slip(r):
        if r["entry_slippage"] is None and r["exit_slippage"] is None:
            return None  # pre-instrumentation row — unknown, not zero
        return round((r["entry_slippage"] or 0.0) + (r["exit_slippage"] or 0.0), 2)

    def _capital(r):
        # A long calendar's defined max loss is the debit paid.
        if r["entry_debit"] is None:
            return None
        return round(float(r["entry_debit"]) * 100 * (r["quantity"] or 1), 2)

    return [
        {
            "arm": r["arm"] or CALENDARS_UNTAGGED,
            "experiment_id": (r["experiment_id"] if has_exp else None),
            "symbol": r["symbol"],
            "strategy": r["structure"],
            "gross_pnl": (r["gross_pnl"] or 0.0),
            # `fees` is that module's TOTAL modeled cost (entry+exit+settlement, slippage included),
            # so net is one subtraction and slippage is NOT additionally deducted here.
            "cost": (r["fees"] or 0.0),
            "net_pnl": _net(r["gross_pnl"] or 0.0, r["fees"]),
            "slippage": _slip(r),
            **_cost_split("dc_week", r["fees"] or 0.0, _get(r, "settlement_fees"), _slip(r)),
            "entry_credit": None,  # a debit structure
            "capital": _capital(r),
            # A long calendar is a DEBIT structure: its max profit depends on where the underlying
            # sits relative to the short leg's strike at ITS expiry, not a fixed value known at
            # entry -- unlike a credit spread's ceiling (the credit received), there is no defined
            # number to put here without re-deriving the payoff curve.
            "max_profit": None,
            "session": r["closed_session"] or "",
            "entry_session": r["entry_session"] if has_ent else None,
            **_trade_fields(r, "dc_week"),
        }
        for r in rows
    ]


PMCC_UNTAGGED = "unassigned"


def _pmcc_closed(conn, start: str | None = None, end: str | None = None) -> list[dict]:
    """pmcc's `pmcc_positions`; closed = status 'closed'. The attribution tag is the BOOK
    (control / advised:control) — the module's contrast, same reasoning as flies'
    arm tag; `strategy` is the schema constant, since every position is the same two-leg structure.
    `fees` is that module's TOTAL modeled cost (entry+exit+rolls+settlement, slippage included), so
    net is one subtraction. Capital = the net debit paid ×100×qty — the defined max loss of the
    spread-like structure. A breached position held as a covered call realizes within that bound;
    the delivered-shares weekend leg is the one exposure not bounded by it (the module CLAUDE.md's
    caveat, same as calendars' path book)."""
    where, params = _session_where("closed_session", start, end)
    exp_col, has_exp = _experiment_select(conn, "pmcc_positions")
    # `era` is an ADDED column (2026-08-23); a row from before it reads NULL and never equals a
    # stamped era, which is the module's own rule (`analytics.headline`). See ERA_SCHEMAS.
    cols = _table_cols(conn, "pmcc_positions")
    has_era = "era" in cols
    era_col = ", era" if has_era else ""
    # pmcc's own expectation (review's) reads the entry yield and the holding period off the record.
    extra = "".join(_opt(cols, c) for c in ("settlement_fees", "entry_session", "entry_weekly_yield_pct"))
    rows = conn.execute(
        f"SELECT symbol, arm, gross_pnl, fees, entry_slippage, exit_slippage, "
        f"net_debit, quantity, closed_session{exp_col}{era_col}{extra}"
        f"{_trade_select(conn, 'pmcc_positions', 'pmcc')} "
        f"FROM pmcc_positions WHERE status = 'closed'{where}",
        params,
    ).fetchall()

    def _slip(r):
        if r["entry_slippage"] is None and r["exit_slippage"] is None:
            return None  # pre-instrumentation row — unknown, not zero
        return round((r["entry_slippage"] or 0.0) + (r["exit_slippage"] or 0.0), 2)

    def _capital(r):
        if r["net_debit"] is None:
            return None
        return round(float(r["net_debit"]) * 100 * (r["quantity"] or 1), 2)

    return [
        {
            "arm": r["arm"] or PMCC_UNTAGGED,
            "experiment_id": (r["experiment_id"] if has_exp else None),
            "symbol": r["symbol"],
            "strategy": "pmcc",
            "gross_pnl": (r["gross_pnl"] or 0.0),
            "cost": (r["fees"] or 0.0),
            "net_pnl": _net(r["gross_pnl"] or 0.0, r["fees"]),
            "slippage": _slip(r),
            **_cost_split("pmcc", r["fees"] or 0.0, _get(r, "settlement_fees"), _slip(r)),
            "entry_credit": None,  # a debit structure
            "capital": _capital(r),
            "entry_session": _get(r, "entry_session"),
            "entry_weekly_yield_pct": _get(r, "entry_weekly_yield_pct"),
            # PMCC is a debit structure (deep-ITM long call as a stock substitute + a short call):
            # its max profit depends on where spot sits relative to the short strike at ITS
            # expiry, same reasoning as calendars' debit structure above -- no fixed ceiling known
            # at entry.
            "max_profit": None,
            "session": r["closed_session"] or "",
            "era": r["era"] if has_era else None,
            **_trade_fields(r, "pmcc"),
        }
        for r in rows
    ]


def pmcc_closed_short_legs(conn, session: str, min_long_dte: int | None = None) -> list[dict]:
    """pmcc's short-call legs closed on `session` -- the weekly realisation a held-long position
    has, since the position itself closes ~10 months after entry. `min_long_dte` keeps legs whose
    position's long was bought at or beyond that DTE (the ledger's own entry_long_dte, never an arm
    name). Each: strike, entry_mid, entry_spot, close_value, close_spot, as recorded."""
    long_dte = " AND p.entry_long_dte >= ?" if min_long_dte is not None else ""
    params: tuple = (session,) + ((min_long_dte,) if min_long_dte is not None else ())
    rows = conn.execute(
        "SELECT l.strike, l.entry_mid, l.entry_spot, l.close_value, l.close_spot FROM pmcc_legs l "
        "JOIN pmcc_positions p ON p.position_id = l.position_id "
        "WHERE l.leg_role LIKE 'short_call%' AND l.status = 'closed' "
        f"AND substr(l.closed_at, 1, 10) = ?{long_dte}",
        params,
    ).fetchall()
    return [dict(r) for r in rows]


CURVE_UNTAGGED = "unassigned"


def _curve_closed(conn, start: str | None = None, end: str | None = None) -> list[dict]:
    """curve's `curve_positions`; closed = status 'closed'. The attribution tag is the BOOK
    (control / noflip / hook / advised:control) — the module's contrast, same reasoning as pmcc's
    book tag; `strategy` is the schema constant, since every position is the same call-credit-
    spread structure. `fees` is that module's TOTAL modeled cost (entry+exit+settlement, slippage
    included), so net is one subtraction. Capital = the spread's max loss (width - credit) x100xqty
    — the defined max loss of the structure. A leg assigned/exercised at expiry and held as shares
    over a weekend is the one exposure not bounded by it, same caveat as pmcc's delivered shares."""
    where, params = _session_where("closed_session", start, end)
    exp_col, has_exp = _experiment_select(conn, "curve_positions")
    ent_col, has_ent = _entry_select(conn, "curve_positions")
    settle_col = _opt(_table_cols(conn, "curve_positions"), "settlement_fees")
    rows = conn.execute(
        f"SELECT symbol, arm, gross_pnl, fees, entry_slippage, exit_slippage, "
        f"entry_max_loss, entry_credit, quantity, closed_session{exp_col}{ent_col}{settle_col}"
        f"{_trade_select(conn, 'curve_positions', 'curve_vx')} "
        f"FROM curve_positions "
        f"WHERE status = 'closed'{where}",
        params,
    ).fetchall()

    def _slip(r):
        if r["entry_slippage"] is None and r["exit_slippage"] is None:
            return None  # pre-instrumentation row — unknown, not zero
        return round((r["entry_slippage"] or 0.0) + (r["exit_slippage"] or 0.0), 2)

    def _capital(r):
        if r["entry_max_loss"] is None:
            return None
        return round(float(r["entry_max_loss"]) * 100 * (r["quantity"] or 1), 2)

    def _max_profit(r):
        # A call-credit spread's max profit AT EXPIRY is the mid-priced credit received x
        # 100 x quantity -- `entry_credit` is `worksheet_metrics`'s `short_mid - long_mid`
        # (engine.py), the same per-contract, pre-multiplier gross credit `entry_max_loss`
        # is itself derived from (`width - credit`), so this uses no new relationship, only
        # the column `_capital` above already trusts.
        if r["entry_credit"] is None:
            return None
        mp = float(r["entry_credit"]) * 100 * (r["quantity"] or 1)
        return round(mp, 2) if mp > 0 else None

    return [
        {
            "arm": r["arm"] or CURVE_UNTAGGED,
            "experiment_id": (r["experiment_id"] if has_exp else None),
            "symbol": r["symbol"],
            "strategy": "curve_vx",
            "gross_pnl": (r["gross_pnl"] or 0.0),
            "cost": (r["fees"] or 0.0),
            "net_pnl": _net(r["gross_pnl"] or 0.0, r["fees"]),
            "slippage": _slip(r),
            **_cost_split("curve_vx", r["fees"] or 0.0, _get(r, "settlement_fees"), _slip(r)),
            "entry_credit": (
                round(float(r["entry_credit"]) * 100 * (r["quantity"] or 1), 2)
                if r["entry_credit"] is not None
                else None
            ),
            "capital": _capital(r),
            "max_profit": _max_profit(r),
            "session": r["closed_session"] or "",
            "entry_session": r["entry_session"] if has_ent else None,
            **_trade_fields(r, "curve_vx"),
        }
        for r in rows
    ]


def _curve_open(conn, as_of: str | None = None) -> list[dict]:
    """curve's `curve_positions` still on the book — a position lives ~30-45 DTE and carries
    overnight throughout. Capital at risk is the spread's max loss (defined risk); a
    `short_settled` position's delivered/received shares are the one leg that bound does not
    cover, per the module's own caveat."""
    where, params = _held_where(as_of, f"status NOT IN {_NOT_ON_BOOK}", "entry_session", "closed_session")
    rows = conn.execute(
        f"SELECT symbol, arm, entry_max_loss, quantity, entry_session FROM curve_positions WHERE {where}",
        params,
    ).fetchall()
    return [
        {
            "arm": r["arm"] or CURVE_UNTAGGED,
            "symbol": r["symbol"],
            "strategy": "curve_vx",
            "capital": (
                round(float(r["entry_max_loss"]) * 100 * (r["quantity"] or 1), 2)
                if r["entry_max_loss"] is not None
                else None
            ),
            "session": r["entry_session"] or "",
        }
        for r in rows
    ]


def _contango_closed(conn, start: str | None = None, end: str | None = None) -> list[dict]:
    """contango's closed holding stints. The module stores the whole money layout on the row
    (entry + exit + distributions = gross; gross - fees - slippage = net), so this reads it rather
    than re-deriving it. `max_profit` is None: a fund holding has no ceiling."""
    where, params = _session_where("exit_session", start, end)
    ent_col, has_ent = _entry_select(conn, "contango_positions")
    rows = conn.execute(
        f"SELECT arm, symbol, shares, entry_mid, gross_pnl, fees, slippage, net_pnl, exit_session{ent_col}"
        f"{_trade_select(conn, 'contango_positions', 'contango_etf')} "
        f"FROM contango_positions WHERE status = 'closed'{where}",
        params,
    ).fetchall()
    return [
        {
            "arm": r["arm"],
            "experiment_id": None,
            "symbol": r["symbol"],
            "strategy": "contango_etf",
            # Read as stored, and a NULL stays None (n/r): `or 0.0` reported an unrecorded stint as
            # a flat one, which a total then counted as a real, costless trade.
            "gross_pnl": r["gross_pnl"],
            "cost": _round2(_plus(r["fees"], r["slippage"])),
            "net_pnl": r["net_pnl"],
            "slippage": r["slippage"],
            # Shares: no exercise, assignment or delivery charge exists, and none is recorded --
            # settlement reads None (n/r), as the console's contango page shows it.
            **_cost_split("contango_etf", _round2(_plus(r["fees"], r["slippage"])), None, r["slippage"]),
            "entry_credit": None,
            "capital": round(r["shares"] * r["entry_mid"], 2) if r["entry_mid"] is not None else None,
            "max_profit": None,
            "session": r["exit_session"] or "",
            "entry_session": r["entry_session"] if has_ent else None,
            **_trade_fields(r, "contango_etf"),
        }
        for r in rows
    ]


def _contango_open(conn, as_of: str | None = None) -> list[dict]:
    """contango's open stint per arm: an arm always holds one fund, risk or cash, overnight."""
    where, params = _held_where(as_of, "status = 'open'", "entry_session", "exit_session")
    rows = conn.execute(
        "SELECT arm, symbol, shares, entry_mid, entry_session FROM contango_positions WHERE " + where,
        params,
    ).fetchall()
    return [
        {
            "arm": r["arm"],
            "symbol": r["symbol"],
            "strategy": "contango_etf",
            "capital": round(r["shares"] * r["entry_mid"], 2) if r["entry_mid"] is not None else None,
            "session": r["entry_session"] or "",
        }
        for r in rows
    ]


def _weeklyput_closed(conn, start: str | None = None, end: str | None = None) -> list[dict]:
    """weeklyput's closed short puts. The module stores the whole money layout on the row (credit +
    settlement value = gross; gross - fees - settlement - slippage = net), so this reads it rather
    than re-deriving it. The session is the expiry, which is when the trade ended economically; the
    close may be written the next morning, when the posted print arrives. `max_profit` is the
    credit, the put's ceiling at expiry."""
    where, params = _session_where("settle_session", start, end)
    ent_col, has_ent = _entry_select(conn, "weeklyput_positions")
    # net_bp (net over the entry forward notional) is item 57's own measure, read by its forward
    # check (orchestrator/forwardcheck.py); an older file without the column reads None.
    cols = _table_cols(conn, "weeklyput_positions")
    has_bp = "net_bp" in cols
    bp_col = ", net_bp" if has_bp else ""
    cap_col = _weeklyput_capital_col(cols)
    rows = conn.execute(
        "SELECT arm, symbol, strike, quantity, entry_value, gross_pnl, fees, settlement, slippage, "
        f"net_pnl, exit_reason, settle_session{bp_col}{cap_col}{ent_col}"
        f"{_trade_select(conn, 'weeklyput_positions', 'weeklyput_put')} "
        f"FROM weeklyput_positions WHERE status = 'closed'{where}",
        params,
    ).fetchall()
    out = []
    for r in rows:
        # Fees and the cash-settlement or assignment charge are separate columns there, and
        # slippage a third: the total is all three, and a hole in any one leaves it unrecorded.
        cost = _round2(_plus(_plus(r["fees"], r["settlement"]), r["slippage"]))
        out.append(
            {
                "arm": r["arm"],
                "experiment_id": None,
                "symbol": r["symbol"],
                "strategy": "weeklyput_put",
                "gross_pnl": r["gross_pnl"],
                "cost": cost,
                "net_pnl": r["net_pnl"],
                "slippage": r["slippage"],
                **_cost_split("weeklyput_put", cost, r["settlement"], r["slippage"]),
                "entry_credit": r["entry_value"],
                "net_bp": r["net_bp"] if has_bp else None,
                "capital": _weeklyput_capital(r),
                "max_profit": r["entry_value"],
                "session": r["settle_session"] or "",
                "entry_session": r["entry_session"] if has_ent else None,
                "outcome": r["exit_reason"],
                **_trade_fields(r, "weeklyput_put"),
            }
        )
    return out


def _weeklyput_capital_col(cols) -> str:
    """The stored buying power, selected as `stored_capital`, where the ledger has the column: a
    spread arm (item 112) writes it; an older file, or the naked put, leaves it out or null."""
    return ", capital AS stored_capital" if "capital" in cols else ", NULL AS stored_capital"


def _weeklyput_capital(r) -> float | None:
    """What the position holds: a spread's stored buying power (the width x 100 x quantity less the
    credit, its defined maximum loss), else the naked put's cash securing it, strike x 100 x quantity."""
    if r["stored_capital"] is not None:
        return round(float(r["stored_capital"]), 2)
    if r["strike"] is None:
        return None
    return round(float(r["strike"]) * 100 * int(r["quantity"] or 1), 2)


def _weeklyput_open(conn, as_of: str | None = None) -> list[dict]:
    """weeklyput's open short puts: sold seven days before the expiry, so each is held overnight."""
    where, params = _held_where(as_of, "status = 'open'", "entry_session", "settle_session")
    cap_col = _weeklyput_capital_col(_table_cols(conn, "weeklyput_positions"))
    rows = conn.execute(
        f"SELECT arm, symbol, strike, quantity, entry_session{cap_col} FROM weeklyput_positions WHERE "
        + where,
        params,
    ).fetchall()
    return [
        {
            "arm": r["arm"],
            "symbol": r["symbol"],
            "strategy": "weeklyput_put",
            "capital": _weeklyput_capital(r),
            "session": r["entry_session"] or "",
        }
        for r in rows
    ]


def _automations_closed(conn, start: str | None = None, end: str | None = None) -> list[dict]:
    """The automations' closed structures, any arm. The module stores the whole money layout on the row
    (entry value + exit value = gross; gross - fees - settlement - slippage = net), so this reads it
    rather than re-deriving it. `fees` there is the trading fees of the open and the close together;
    `settlement` the cash-settlement charge, `slippage` the suite's model at the mid fill. The session is
    the day the trade ended (the expiry for a held position). `max_profit` is the structure's ceiling
    in whole-position dollars when it has one; `capital` its maximum loss at the mid."""
    where, params = _session_where("exit_session", start, end)
    ent_col, has_ent = _entry_select(conn, "automations_positions")
    # A floor settlement (`core.floortotals`): null on a measured close and on every row recorded
    # before the column, so a ledger without it reads every close as measured.
    floor_col, has_floor = _entry_select(conn, "automations_positions", "floor_settled")
    # The other modeled closes the paper ledger keeps (`floortotals.KINDS`): a near leg on a stand-in
    # quote, a far leg beyond the band. Null otherwise and on rows recorded before the columns.
    est_col, has_est = _entry_select(conn, "automations_positions", "estimated")
    bnd_col, has_bnd = _entry_select(conn, "automations_positions", "bounded")
    rows = conn.execute(
        "SELECT arm, symbol, quantity, entry_value, max_profit, capital, gross_pnl, fees, settlement, "
        f"slippage, net_pnl, exit_reason, exit_session{ent_col}{floor_col}{est_col}{bnd_col}"
        f"{_trade_select(conn, 'automations_positions', 'automations_trade')} "
        f"FROM automations_positions WHERE status = 'closed'{where}",
        params,
    ).fetchall()
    out = []
    for r in rows:
        cost = _round2(_plus(_plus(r["fees"], r["settlement"]), r["slippage"]))
        ceiling = (
            None if r["max_profit"] is None else round(r["max_profit"] * 100 * int(r["quantity"] or 1), 2)
        )
        out.append(
            {
                "arm": r["arm"],
                "experiment_id": None,
                "symbol": r["symbol"],
                "strategy": "automations_trade",
                "gross_pnl": r["gross_pnl"],
                "cost": cost,
                "net_pnl": r["net_pnl"],
                "slippage": r["slippage"],
                **_cost_split("automations_trade", cost, r["settlement"], r["slippage"]),
                "entry_credit": r["entry_value"],
                "capital": r["capital"],
                "max_profit": ceiling,
                "session": r["exit_session"] or "",
                "entry_session": r["entry_session"] if has_ent else None,
                "outcome": r["exit_reason"],
                "floor_settled": bool(has_floor and r["floor_settled"]),
                "estimated": bool(has_est and r["estimated"]),
                "bounded": bool(has_bnd and r["bounded"]),
                **_trade_fields(r, "automations_trade"),
            }
        )
    return out


def _automations_open(conn, as_of: str | None = None) -> list[dict]:
    """The automations' open structures: a short-dated structure may be held overnight (the day-before-expiry
    fly, the 20-day spread), and the rest close the day they open."""
    where, params = _held_where(as_of, "status = 'open'", "entry_session", "exit_session")
    rows = conn.execute(
        "SELECT arm, symbol, capital, entry_session FROM automations_positions WHERE " + where,
        params,
    ).fetchall()
    return [
        {
            "arm": r["arm"],
            "symbol": r["symbol"],
            "strategy": "automations_trade",
            "capital": r["capital"],
            "session": r["entry_session"] or "",
        }
        for r in rows
    ]


def _ladder_capital(r) -> float | None:
    """The lot's purchase in whole-position dollars (`entry_value` is the signed cash flow, so negative)."""
    return None if r["entry_value"] is None else round(abs(float(r["entry_value"])), 2)


def _ladder_closed(conn, start: str | None = None, end: str | None = None) -> list[dict]:
    """ladder's sold lots, any arm. The module stores the whole money layout on the row (purchase +
    sale = gross; gross - fees - settlement - slippage = net), so this reads it rather than
    re-deriving it. Fills are resting limits, so slippage and settlement are zero and `fees` is the
    sale's SEC fee and FINRA TAF. `capital` is the lot's purchase; the session is the sale's."""
    where, params = _session_where("sell_session", start, end)
    ent_col, has_ent = _entry_select(conn, "ladder_positions", "buy_session")
    rows = conn.execute(
        "SELECT arm, symbol, entry_value, gross_pnl, fees, settlement, slippage, net_pnl, "
        f"exit_reason, sell_session{ent_col}"
        f"{_trade_select(conn, 'ladder_positions', 'ladder_lot')} "
        f"FROM ladder_positions WHERE status = 'closed'{where}",
        params,
    ).fetchall()
    out = []
    for r in rows:
        cost = _round2(_plus(_plus(r["fees"], r["settlement"]), r["slippage"]))
        out.append(
            {
                "arm": r["arm"],
                "experiment_id": None,
                "symbol": r["symbol"],
                "strategy": "ladder_lot",
                "gross_pnl": r["gross_pnl"],
                "cost": cost,
                "net_pnl": r["net_pnl"],
                "slippage": r["slippage"],
                **_cost_split("ladder_lot", cost, r["settlement"], r["slippage"]),
                "entry_credit": None,
                "capital": _ladder_capital(r),
                "max_profit": None,
                "session": r["sell_session"] or "",
                "entry_session": r["buy_session"] if has_ent else None,
                "outcome": r["exit_reason"],
                **_trade_fields(r, "ladder_lot"),
            }
        )
    return out


def _ladder_open(conn, as_of: str | None = None) -> list[dict]:
    """ladder's unsold lots: no stop and no time limit, so a lot is held overnight, often for weeks."""
    where, params = _held_where(as_of, "status = 'open'", "buy_session", "sell_session")
    rows = conn.execute(
        "SELECT arm, symbol, entry_value, buy_session FROM ladder_positions WHERE " + where,
        params,
    ).fetchall()
    return [
        {
            "arm": r["arm"],
            "symbol": r["symbol"],
            "strategy": "ladder_lot",
            "capital": _ladder_capital(r),
            "session": r["buy_session"] or "",
        }
        for r in rows
    ]


BWB_UNTAGGED = "unassigned"


def _bwb_closed(conn, start: str | None = None, end: str | None = None) -> list[dict]:
    """bwb's `bwb_positions`; closed = status 'closed'. The attribution tag is the BOOK
    (control / delta / bounce / flip / advised:control) — the module's contrast, same reasoning as
    curve's book tag; `strategy` is the schema constant, since every position starts as the same
    put-BWB structure (a fired add-on turns it into a 1-3-2, but the schema doesn't fork). `fees`
    is that module's TOTAL modeled cost (entry + add-on entry, each with its slippage, +
    settlement), so net is one subtraction. Capital = the structure's worst-case max loss x100xqty,
    from the recorded widths and credit (`engine.bwb_max_losses`: max(0, wide - narrow - credit)) --
    the recorded `entry_max_loss` is overstated by the narrow width on every row before 2026-09-18,
    which the console's reader already corrected for (2026-10-24). `entry_max_loss` only where the
    widths were never recorded. A fired add-on's extra risk is in neither."""
    where, params = _session_where("closed_session", start, end)
    exp_col, has_exp = _experiment_select(conn, "bwb_positions")
    cols = _table_cols(conn, "bwb_positions")
    has_slip = "entry_slippage" in cols
    slip_cols = (
        ", entry_slippage" + (", addon_slippage" if "addon_slippage" in cols else "") if has_slip else ""
    )
    src_col = ", fees_source" if "fees_source" in cols else ""
    ent_col, has_ent = _entry_select(conn, "bwb_positions")
    extra = (
        _opt(cols, "settlement_fees")
        + _opt(cols, "entry_credit")
        + _opt(cols, "entry_narrow_width")
        + _opt(cols, "entry_wide_width")
    )
    rows = conn.execute(
        f"SELECT symbol, arm, gross_pnl, fees, entry_max_loss, quantity, closed_session{exp_col}"
        f"{ent_col}{slip_cols}{src_col}{extra}{_trade_select(conn, 'bwb_positions', 'bwb_132')} "
        f"FROM bwb_positions WHERE status = 'closed'{where}",
        params,
    ).fetchall()

    def _capital(r):
        narrow, wide = _get(r, "entry_narrow_width"), _get(r, "entry_wide_width")
        credit = _get(r, "entry_credit")
        if narrow is not None and wide is not None and credit is not None:
            per_share = max(0.0, float(wide) - float(narrow) - float(credit))
        elif r["entry_max_loss"] is not None:
            per_share = float(r["entry_max_loss"])
        else:
            return None
        return round(per_share * 100 * (r["quantity"] or 1), 2)

    def _slip(r):
        # Paper fills are at mid and the modeled slippage is charged inside `fees` -- entry plus a
        # fired add-on's (the console's bwbTradeCash reads the same two columns). A live row
        # (`fees_source` set) MEASURES slippage against the mid it asked from and never charges it,
        # so it has no charged slippage to report. None, not zero, for a row that predates the column.
        # This was None for every row until 2026-10-12, so calibration's net_pnl_2x_slippage read
        # bwb as having no slippage sensitivity at all.
        if not has_slip or r["entry_slippage"] is None:
            return None
        if src_col and r["fees_source"] is not None:
            return None
        addon = r["addon_slippage"] if "addon_slippage" in r.keys() else None
        return round((r["entry_slippage"] or 0.0) + (addon or 0.0), 2)

    return [
        {
            "arm": r["arm"] or BWB_UNTAGGED,
            "experiment_id": (r["experiment_id"] if has_exp else None),
            "symbol": r["symbol"],
            "strategy": "bwb_132",
            "gross_pnl": (r["gross_pnl"] or 0.0),
            "cost": (r["fees"] or 0.0),
            "net_pnl": _net(r["gross_pnl"] or 0.0, r["fees"]),
            "slippage": _slip(r),
            **_cost_split("bwb_132", r["fees"] or 0.0, _get(r, "settlement_fees"), _slip(r)),
            # The base fly's credit; a fired add-on's credit is its own figure and not included.
            "entry_credit": (
                round(float(r["entry_credit"]) * 100 * (r["quantity"] or 1), 2)
                if _get(r, "entry_credit") is not None
                else None
            ),
            "capital": _capital(r),
            # A broken-wing fly's max profit depends on the strike geometry (which wing is
            # narrower, where the short strikes sit), not on entry_credit alone the way a plain
            # 2-leg credit spread's ceiling is (curve_vx, above) -- and a fired reversal add-on
            # turns the structure into a 1-3-2 mid-life, changing that geometry again. Unmeasured
            # rather than guessed; revisit alongside the module's own strike-level records.
            "max_profit": None,
            "session": r["closed_session"] or "",
            "entry_session": r["entry_session"] if has_ent else None,
            **_trade_fields(r, "bwb_132"),
        }
        for r in rows
    ]


def _bwb_open(conn, as_of: str | None = None) -> list[dict]:
    """bwb's `bwb_positions` still on the book — the daily ladder holds ~5-7 concurrent positions
    per book at steady state, all carrying overnight through their ~7 DTE life. Capital at risk is
    the structure's defined max loss."""
    where, params = _held_where(as_of, f"status NOT IN {_NOT_ON_BOOK}", "entry_session", "closed_session")
    rows = conn.execute(
        f"SELECT symbol, arm, entry_max_loss, quantity, entry_session FROM bwb_positions WHERE {where}",
        params,
    ).fetchall()
    return [
        {
            "arm": r["arm"] or BWB_UNTAGGED,
            "symbol": r["symbol"],
            "strategy": "bwb_132",
            "capital": (
                round(float(r["entry_max_loss"]) * 100 * (r["quantity"] or 1), 2)
                if r["entry_max_loss"] is not None
                else None
            ),
            "session": r["entry_session"] or "",
        }
        for r in rows
    ]


# Schemas whose closed records carry the module's own stamped `era`, so a reader can scope to the
# module's evidence window by the stamp rather than by a date guess that could disagree with it.
# pmcc stamps every row at entry (`book.enter_position`) and moves eras on a roster change, not a
# date a `start` bound could stand in for. A schema joins here only once its records carry `era`.
ERA_SCHEMAS = frozenset({"pmcc"})


# --------------------------------------------------------------------------- results in R (B3)
# trading-book-review-plan (archived)` B3: every closed record carries `r_multiple`, net over the
# trade's defined max loss at entry (`capital`), so modules compare on one scale. Derived here, on
# read, from what every ledger already records -- so every row already written has it too, with no
# backfill. A schema whose `capital` is not a defined max loss has no R: contango holds a fund (its
# capital is the purchase, not a structure's worst case) and flies' per-trade rows carry no capital.
R_SCHEMAS = frozenset(
    {"meic_ic", "earnings", "dc_week", "pmcc", "curve_vx", "bwb_132", "weeklyput_put", "automations_trade"}
)


def r_multiple(record: dict, schema: str) -> float | None:
    """net / capital for a defined-risk schema with a positive capital and a net; else None."""
    if canonical_schema(schema) not in R_SCHEMAS:
        return None
    net, cap = record.get("net_pnl"), record.get("capital")
    if net is None or not cap or cap <= 0:
        return None
    return round(float(net) / float(cap), 4)


def _with_r(schema: str, reader):
    def read(conn, start: str | None = None, end: str | None = None) -> list[dict]:
        rows = reader(conn, start, end)
        for r in rows:
            r["r_multiple"] = r_multiple(r, schema)
        return rows

    read.__doc__ = reader.__doc__
    read.__name__ = reader.__name__
    return read


READERS = {
    schema: _with_r(schema, reader)
    for schema, reader in {
        "meic_ic": _meic_closed,
        "earnings": _earnings_closed,
        "fly_book": _flies_closed,
        "dc_week": _calendars_closed,
        "pmcc": _pmcc_closed,
        "curve_vx": _curve_closed,
        "bwb_132": _bwb_closed,
        "contango_etf": _contango_closed,
        "weeklyput_put": _weeklyput_closed,
        "automations_trade": _automations_closed,
        "ladder_lot": _ladder_closed,
    }.items()
}


#: Each schema's loop log (`ledgerstore.LedgerStore.record_iteration`), one row a pass of its loop.
#: MEIC and flies keep none.
LOOP_TABLES = {
    "earnings": "loop_iterations",
    "dc_week": "dc_loop_iterations",
    "pmcc": "pmcc_loop_iterations",
    "curve_vx": "curve_loop_iterations",
    "bwb_132": "bwb_loop_iterations",
    "contango_etf": "contango_loop_iterations",
    "weeklyput_put": "weeklyput_loop_iterations",
    "automations_trade": "automations_loop_iterations",
    "ladder_lot": "ladder_loop_iterations",
}


#: Schemas whose arms replay their rules on the same quotes, so one fill is often held by several arms:
#: a figure pooled across arms counts such a lot once per arm holding it.
ARMS_SHARE_LOTS = frozenset({"ladder_lot"})


def arms_share_lots(schema: str) -> bool:
    """Whether `schema`'s arms can hold the same lot (`ARMS_SHARE_LOTS`): read per arm, never pooled."""
    return schema in ARMS_SHARE_LOTS


def holds_overnight(schema: str) -> bool:
    """Whether `schema` can hold a position past the close (its open reader is not `_no_overnight`)."""
    return OPEN_READERS.get(schema) is not _no_overnight


def sessions_run(db_path: str, schema: str) -> dict[str, list[float]] | None:
    """The sessions the schema's loop ran, from its loop log, each with its passes in epoch seconds,
    ascending (what `analysis.session_calendar` reads a cut-short session from). None where the schema
    keeps no loop log or it can't be read."""
    table = LOOP_TABLES.get(schema)
    if table is None:
        return None
    ticks: dict[str, list[float]] = {}
    try:
        conn = core_db.connect_ro(db_path, row_factory=None)
        try:
            rows = conn.execute(
                f"SELECT session_date, ran_at FROM {table} WHERE session_date IS NOT NULL"
                " ORDER BY session_date, ran_at"
            )
            for session, ran_at in rows:
                ticks.setdefault(session, []).append(ran_at)
        finally:
            conn.close()
    except sqlite3.Error:
        return None
    return ticks


# --------------------------------------------------------------------------- per-schema open readers
# The closed readers above answer "what settled" (realized P&L). These answer "what is still on the
# book, carried past the close" (capital at risk, no P&L yet). Only a multi-day strategy carries
# overnight; the two 0DTE modules open and settle inside one session, so their overnight view is
# structurally empty — see _no_overnight. Kept as a SEPARATE registry from _READERS on purpose: it
# feeds only the report/digest, not calibrate/reconcile/notifier, so it is not one of the "four
# registries extended together" the module CLAUDE.md warns about.
def _no_overnight(conn) -> list[dict]:
    """MEIC and flies are 0DTE: every position opens and cash-settles within the same session, so
    nothing is deliberately carried overnight. A position still open at digest time is a settlement
    lag for the watchdog to flag, not overnight risk for this roll-up — so the carried-overnight
    view is empty here by construction rather than by a query that could accidentally surface an
    unsettled 0DTE position as though it were an earnings hold."""
    return []


def _earnings_open(conn, as_of: str | None = None) -> list[dict]:
    """EarningsAgent's `trades` still open (closed_at NULL): defined-risk earnings structures entered
    one afternoon and carried over the earnings event to the next morning. `capital_at_risk` is the
    known max loss set at entry — the honest overnight-exposure number, since these have no realized
    P&L until they settle. `session` is the OPEN session (opened_at), so the digest for a day shows
    what that day put on, matching the earnings module's own 'Opened this session' EOD section."""
    arm = core_db.arm_column(conn, "trades")
    # As of a session the dates are epochs, converted to a local session in Python (no SQL date
    # bound, for the reason `_earnings_closed` gives): opened on or before it, and not closed on or
    # before it. A row with no open time cannot be placed in time and is left out.
    rows = conn.execute(
        f"SELECT symbol, {arm} AS arm, strategy, capital_at_risk, opened_at, closed_at FROM trades"
        + ("" if as_of is not None else " WHERE closed_at IS NULL")
    ).fetchall()
    out = []
    for r in rows:
        opened = session_from_epoch(r["opened_at"])
        if as_of is not None:
            closed = session_from_epoch(r["closed_at"]) if r["closed_at"] is not None else None
            if not opened or opened > as_of or (closed is not None and (not closed or closed <= as_of)):
                continue
        out.append(
            {
                "arm": r["arm"] or EARNINGS_UNTAGGED,
                "symbol": r["symbol"],
                "strategy": r["strategy"],
                "capital": r["capital_at_risk"],
                "session": opened,
            }
        )
    return out


def _calendars_open(conn, as_of: str | None = None) -> list[dict]:
    """calendars' `dc_positions` still on the book — a weekly structure carries overnight Monday
    through Friday AND over the weekend (the path book's longs), so this module needs the real
    overnight view the 0DTE modules are structurally spared. Capital at risk is the entry debit
    (defined max loss); a `short_settled` position's true remaining risk is smaller, but the debit
    stays the honest conservative bound without re-deriving marks here."""
    where, params = _held_where(as_of, f"status NOT IN {_NOT_ON_BOOK}", "entry_session", "closed_session")
    rows = conn.execute(
        "SELECT symbol, arm, structure, entry_debit, quantity, entry_session FROM dc_positions "
        f"WHERE {where}",
        params,
    ).fetchall()
    return [
        {
            "arm": r["arm"] or CALENDARS_UNTAGGED,
            "symbol": r["symbol"],
            "strategy": r["structure"],
            "capital": (
                round(float(r["entry_debit"]) * 100 * (r["quantity"] or 1), 2)
                if r["entry_debit"] is not None
                else None
            ),
            "session": r["entry_session"] or "",
        }
        for r in rows
    ]


def _pmcc_open(conn, as_of: str | None = None) -> list[dict]:
    """pmcc's `pmcc_positions` still on the book — a held-long position lives about ten months (a
    retired weekly control one lived ~1–2 weeks) and carries overnight throughout, plus the
    assigned-shares weekend between a Friday settlement and the Monday disposal. Capital at risk is
    the net debit (defined max loss); a `short_settled` position's delivered shares are the one leg
    that bound does not cover, per the module's own caveat — the debit stays the honest conservative
    bound without re-deriving marks here."""
    where, params = _held_where(as_of, f"status NOT IN {_NOT_ON_BOOK}", "entry_session", "closed_session")
    rows = conn.execute(
        f"SELECT symbol, arm, net_debit, quantity, entry_session FROM pmcc_positions WHERE {where}",
        params,
    ).fetchall()
    return [
        {
            "arm": r["arm"] or PMCC_UNTAGGED,
            "symbol": r["symbol"],
            "strategy": "pmcc",
            "capital": (
                round(float(r["net_debit"]) * 100 * (r["quantity"] or 1), 2)
                if r["net_debit"] is not None
                else None
            ),
            "session": r["entry_session"] or "",
        }
        for r in rows
    ]


OPEN_READERS = {
    "meic_ic": _no_overnight,
    "earnings": _earnings_open,
    "fly_book": _no_overnight,
    "dc_week": _calendars_open,
    "pmcc": _pmcc_open,
    "curve_vx": _curve_open,
    "bwb_132": _bwb_open,
    "contango_etf": _contango_open,
    "weeklyput_put": _weeklyput_open,
    "automations_trade": _automations_open,
    "ladder_lot": _ladder_open,
}


def _no_overnight_as_of(conn, session: str) -> list[dict]:
    """The 0DTE schemas carried nothing past any session's close (see `_no_overnight`)."""
    return []


#: "Which positions were held at the close of session S", per schema: `reader(conn, session)`, read
#: from the ledger's own entry and exit dates, so a past session answers the same on any later day.
#: The records are `OPEN_READERS`' (same keys, `session` the entry session). The rule, once: a
#: position is held at the close of S if it was entered on or before S, was never cancelled, and was
#: not closed on or before S (an exit on S itself means held at S's open and gone by its close; an
#: entry after S was not yet a position). Exit means the module's own exit date: `closed_session`
#: (calendars, pmcc, curve, bwb), `exit_session` (contango, automations), `settle_session` (weeklyput:
#: the expiry, though the close may be written the next morning), `sell_session` (ladder) and
#: `closed_at` (earnings, an epoch read as a local session like its closed reader). A row marked
#: closed that never recorded its exit date cannot be placed in time and is left out.
OPEN_AS_OF_READERS = {
    "meic_ic": _no_overnight_as_of,
    "earnings": lambda conn, session: _earnings_open(conn, as_of=session),
    "fly_book": _no_overnight_as_of,
    "dc_week": lambda conn, session: _calendars_open(conn, as_of=session),
    "pmcc": lambda conn, session: _pmcc_open(conn, as_of=session),
    "curve_vx": lambda conn, session: _curve_open(conn, as_of=session),
    "bwb_132": lambda conn, session: _bwb_open(conn, as_of=session),
    "contango_etf": lambda conn, session: _contango_open(conn, as_of=session),
    "weeklyput_put": lambda conn, session: _weeklyput_open(conn, as_of=session),
    "automations_trade": lambda conn, session: _automations_open(conn, as_of=session),
    "ladder_lot": lambda conn, session: _ladder_open(conn, as_of=session),
}


def _meic_held(conn) -> list[dict]:
    """MEIC ICs held right now: no exit time and not cancelled. A cancelled entry was never a
    position -- it has no exit time because it never filled, or because a session was struck whole
    (the 2026-10-08 outage cancelled 184 unmanaged entries)."""
    cols = _table_cols(conn, "ic_trades")
    arm = core_db.arm_column(conn, "ic_trades")
    held = " AND COALESCE(status, '') != 'cancelled'" if "status" in cols else ""
    session = "substr(entry_time, 1, 10)" if "entry_time" in cols else "''"
    rows = conn.execute(
        f"SELECT symbol, {arm} AS arm, {session} AS session FROM ic_trades WHERE exit_time IS NULL{held}"
    ).fetchall()
    return [
        {"arm": r["arm"] or MEIC_UNTAGGED, "symbol": r["symbol"], "strategy": None, "capital": None,
         "session": r["session"] or ""}
        for r in rows
    ]  # fmt: skip


def _flies_held(conn) -> list[dict]:
    """flies positions held right now (status 'open', not voided), before the session's settlement."""
    rows = conn.execute(
        f"SELECT symbol, arm, trade_date FROM fly_positions WHERE status = 'open'{_flies_not_void(conn)}"
    ).fetchall()
    return [
        {"arm": r["arm"] or FLIES_UNTAGGED, "symbol": r["symbol"], "strategy": None, "capital": None,
         "session": r["trade_date"] or ""}
        for r in rows
    ]  # fmt: skip


#: "What is held right now", intraday included -- OPEN_READERS with the two 0DTE schemas answered
#: instead of emptied. OPEN_READERS is the overnight view a report rolls up, where an unsettled 0DTE
#: position is a settlement lag and not a hold; the orchestrator's reconcile shows the paper ledgers'
#: own position count beside the broker's, where a position open at 11:00 is exactly what it means.
#: Until 2026-10-12 reconcile kept eight hand-written readers of its own, which had drifted from
#: these on what "open" excludes.
HELD_READERS = {**OPEN_READERS, "meic_ic": _meic_held, "fly_book": _flies_held}


def _earnings_held_spans(conn) -> list[tuple[str, str, str | None]]:
    """earnings' positions as `(arm, entry session, exit session or None)`, by `_earnings_open`'s
    as-of rule: a row with no open time, or closed with an exit that reads as no session, cannot be
    placed in time and is left out."""
    arm = core_db.arm_column(conn, "trades")
    out = []
    for r in conn.execute(f"SELECT {arm} AS arm, opened_at, closed_at FROM trades"):
        opened = session_from_epoch(r["opened_at"])
        closed = session_from_epoch(r["closed_at"]) if r["closed_at"] is not None else None
        if opened and closed != "":
            out.append((r["arm"] or EARNINGS_UNTAGGED, opened, closed))
    return out


#: Each position's span, per schema, for `held_by_session`: one read of the ledger, where asking
#: `OPEN_AS_OF_READERS` session by session reads it once a weekday. earnings' arm calendar is the one
#: that marks held sessions (#1744).
HELD_SPAN_READERS = {"earnings": _earnings_held_spans}


def held_by_session(db_path: str, schema: str, last: str) -> dict[str, dict[str, int]]:
    """How many positions each arm held at the close of each weekday up to `last`, `{arm: {session: n}}`,
    sessions with none left out: the marker a calendar puts on a day that closed nothing but was
    carrying risk. The as-of rule of `OPEN_AS_OF_READERS`: held at the close of S if entered on or
    before S and not closed on or before it; a position still open is held through `last`. Empty for a
    schema with no span reader or an unreadable ledger. Display only."""
    reader = HELD_SPAN_READERS.get(canonical_schema(schema))
    if reader is None:
        return {}
    try:
        conn = connect_ro(db_path)
        try:
            spans = Counter(reader(conn))
        finally:
            conn.close()
    except sqlite3.Error:
        return {}
    out: dict[str, dict[str, int]] = {}
    stop = date.fromisoformat(last)
    for (arm, opened, closed), n in spans.items():
        day = date.fromisoformat(opened)
        end = min(stop, date.fromisoformat(closed) - timedelta(days=1)) if closed else stop
        per = out.setdefault(arm, {})
        while day <= end:
            if day.weekday() < 5:
                iso = day.isoformat()
                per[iso] = per.get(iso, 0) + n
            day += timedelta(days=1)
        if not per:
            del out[arm]
    return out


# Retired spellings of a schema id, resolved for good. A config is a file a person keeps across upgrades with
# no migration (docs/conventions/working-rules.md), so `"trade_schema": "pmcc_99"` -- every install before
# 2026-10-04, when the module's name lost its "-99" -- must keep reading. Registries are keyed by the
# canonical id only; every lookup by a configured or requested id goes through `canonical_schema`.
SCHEMA_ALIASES = {"pmcc_99": "pmcc"}


def canonical_schema(schema: str | None) -> str | None:
    """The canonical id for `schema` -- itself, unless it is a retired spelling."""
    return SCHEMA_ALIASES.get(schema, schema) if schema is not None else None


class WindowRefused(Exception):
    """A windowed read that cannot be answered: an unknown schema, an era the schema cannot scope, or
    a ledger that cannot be read. Its text is the refusal a CLI hands back."""


@contextmanager
def open_window(db, schema: str, start: str | None = None, end: str | None = None, era: str | None = None):
    """One ledger's closed records over a window, with the connection they came from kept open for
    the caller's own reads beside them: `with open_window(...) as (conn, records)`. The one read the
    metrics, analysis and excursions CLIs share, so a position's excursion, its net and its analysis
    are the same trade. `era` keeps only records stamped with it (a schema in `ERA_SCHEMAS`; any other
    is refused rather than silently unfiltered); `ALL`, or none, applies no era filter. Each record
    reads under the arm that took it (`by_arm_that_took_it`), so a live MEIC close is never under the
    account here: the live kill check, which counts the account's book, reads `READERS` directly. A
    failed read, the caller's included, is `WindowRefused`, never a traceback."""
    reader = READERS.get(canonical_schema(schema))
    if reader is None:
        raise WindowRefused(f"unknown schema {schema!r}")
    scoped = bool(era) and era != "ALL"
    if scoped and canonical_schema(schema) not in ERA_SCHEMAS:
        raise WindowRefused(f"schema {schema!r} records carry no era; --era cannot scope it")
    try:
        conn = connect_ro(db)
    except sqlite3.OperationalError as exc:
        raise WindowRefused(f"cannot read {str(db)!r}: {exc}") from exc
    try:
        records = reader(conn, start, end)
        if scoped:
            records = [r for r in records if r.get("era") == era]
        yield conn, by_arm_that_took_it(records)
    except sqlite3.OperationalError as exc:
        raise WindowRefused(f"cannot read {str(db)!r}: {exc}") from exc
    finally:
        conn.close()


def by_arm_that_took_it(records: list[dict]) -> list[dict]:
    """`records` with each one's `arm` set to the arm that took it, for a read that compares arms.

    A live MEIC close's `arm` is the account ('live'); the arm it ran under is its `live_arm`. The readers
    keep the account, because the live kill check counts a live book by it, so a read surface reads
    through `open_window` (or `read_window`), which calls this: the metrics, analysis, excursions,
    attribution and portfolio CLIs do. A record with no `live_arm` keeps its `arm`. The console's own live
    reads name the arm in SQL (`registryArm` in the console server's `readers/db.ts`), which also falls
    back to the trade's filled entry attempt; no live close on file has an attempt where it lacks
    `live_arm`, as `live_arm_backfill` copies them."""
    for r in records:
        r["arm"] = r.get("live_arm") or r["arm"]
    return records


def read_window(
    db, schema: str, start: str | None = None, end: str | None = None, era: str | None = None
) -> tuple[list[dict] | None, str | None]:
    """`(records, None)` from `open_window`, or `(None, why)`, for a caller that needs only them."""
    try:
        with open_window(db, schema, start, end, era) as (_conn, records):
            return records, None
    except WindowRefused as refused:
        return None, str(refused)


# --------------------------------------------------------------------------- concentration
# A module net is an average over arms, and averaging is exactly what hides the finding when the
# arms are the experiment. Requested by the advisor on 2026-08-19 after flies published +6,748.01
# for a session in which ONE seven-fill book returned +7,828.42 and the other twelve together came
# to -1,080.41: the sign of the day rested on an arm with an eleven-trade lifetime, whose book that
# session carried a modelled worst 3.5x the credit it collected and settled positive because price
# happened to stay put. Two sessions earlier in the same journal make the point in the other
# direction, -8,071.69 and -4,023.05, both dominated by width-ladder books on 4-7 fills.
#
# "No bounded parameter can fix a presentation defect" was the proposal's closing line, and it is
# right: this is not a rule about which trades to take, it is a rule about which totals may be read
# on their own.


def concentration(
    records: list[dict], *, field: str = "arm", out: str | None = None, net_key: str = "net_pnl"
) -> dict:
    """How much of a net rests on its single largest contributor.

    `field` is the record field to group by; `out` is what that field is CALLED in the result,
    defaulting to `field`. They are separate for one reason: this function's output goes straight
    into the review fact set, of which 22 are on disk keyed `by_profile`, and renaming a key in a
    persisted artifact is a versioned change rather than a rename. So review reads `arm` and writes
    `profile` until that artifact's own version bump. Nothing else passes `out`.

    Takes the normalised records every reader in this module yields, so it answers the same way for
    every schema — the point of the request was "for every module net", and a per-module
    implementation would be seven chances to disagree about what a share is.

    Two share denominators, because one of them lies in exactly the case worth flagging:

    * ``share_of_net`` is the signed arm/total. It is what a reader expects, and it goes past 100%
      whenever the other arms net against the leader — width-10's 116% of that flies session is the
      honest number and it is *why* the total cannot be read alone. ``None`` when the total is ~0,
      where the ratio is meaningless rather than large.
    * ``share_of_movement`` is |arm| / sum|arm|, which is bounded, stable near a zero total, and
      answers "how much of what happened was this one arm".

    ``sign_flips_without_largest`` is the field the request was really about. A total that changes
    sign when its biggest contributor is removed is not a measurement of the module; it is a
    measurement of that arm, and every reader of it should be told so.

    This function labels nothing PROVISIONAL. Whether the largest contributor clears its module's
    sample and day bars is that module's own rule, and importing qualification into the ledger layer
    would put two gates in play. The facts it needs — the leader's trade and session counts — are
    returned so the caller can apply its own.
    """
    out = out or field
    total = 0.0
    per: dict[str, dict] = {}
    for record in records:
        name = record.get(field) or "unassigned"
        net = record.get(net_key) or 0.0
        slot = per.setdefault(name, {out: name, "net": 0.0, "trades": 0, "sessions": set()})
        slot["net"] += net
        slot["trades"] += 1
        if record.get("session"):
            slot["sessions"].add(record["session"])
        total += net

    movement = sum(abs(slot["net"]) for slot in per.values())
    rows = []
    for slot in per.values():
        rows.append(
            {
                out: slot[out],
                "net": round(slot["net"], 2),
                "trades": slot["trades"],
                "sessions": len(slot["sessions"]),
                "share_of_net": round(slot["net"] / total, 4) if abs(total) > 1e-9 else None,
                "share_of_movement": round(abs(slot["net"]) / movement, 4) if movement > 0 else None,
            }
        )
    # Ranked by absolute contribution: the largest mover, not the largest winner. An arm that lost
    # more than everything else made is the same presentation problem wearing the other sign.
    rows.sort(key=lambda r: abs(r["net"]), reverse=True)

    if not rows:
        return {
            "net": 0.0,
            "by_" + out: [],
            "largest": None,
            "net_excluding_largest": 0.0,
            "sign_flips_without_largest": False,
            "contributors": 0,
        }

    largest = rows[0]
    without = round(total - largest["net"], 2)
    flips = abs(total) > 1e-9 and abs(without) > 1e-9 and (total > 0) != (without > 0)
    return {
        "net": round(total, 2),
        "by_" + out: rows,
        "largest": largest,
        "net_excluding_largest": without,
        # The headline caveat: the module's sign is this arm's sign.
        "sign_flips_without_largest": flips,
        "contributors": len(rows),
    }
