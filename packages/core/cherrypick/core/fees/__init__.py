"""cherrypick.core.fees — tastytrade cost model (one home for the fee schedule).

Three related pieces, the first two of which the suite previously kept in two places:

1. **Cost-adjusted paper fills** (originally from EarningsAgent's `costs.py`): tastytrade's open-only
   commission ($1/contract open, $0 close, $10/leg cap) + clearing/regulatory pass-throughs + a slippage
   haircut off each leg's bid-ask width (recalibrated 2026-07-16 to 12.5% of spread, capped at 15% of
   leg mid so deep-OTM "junk" wings don't dominate -- see `_slippage`). Used to keep paper P&L honest.

2. **The IC open-fee schedule** (behind MEICAgent's hardcoded `fee_estimate_fallback_per_contract`
   constants): the same tastytrade schedule plus the per-symbol *broad-based index exchange fee* that
   makes SPX materially pricier per IC than XSP. `ic_open_fee` computes those constants from the
   schedule (SPX→6.89, XSP/DEFAULT→4.49, NDX→5.49, RUT→5.21) instead of hand-maintaining them.

3. **The share side** (added for calendars' move to SPY): what an AMERICAN-style option costs once it
   finishes ITM and delivers stock rather than cash. A cash-settled symbol never reaches this, which is
   why the suite had no equity pass-throughs at all until a module needed to hold delivered shares.

Source: tastytrade.com/pricing + the Commissions & Fees doc (rates change — re-check and update here).
Pure functions; no broker, no I/O.
"""

from __future__ import annotations

import math

# --------------------------------------------------------------------------- 1. cost-adjusted fills
DEFAULT_COSTS = {
    "commission_open_per_contract": 1.00,
    "commission_close_per_contract": 0.00,
    "commission_cap_per_leg": 10.00,
    "clearing_fee_per_contract": 0.10,
    "regulatory_fee_per_contract": 0.04,
    # Slippage: concede this fraction of each leg's bid-ask from mid, per fill. 0.125 of the full spread
    # = a quarter of the way from mid to the far touch, a realistic worked-combo-limit fill (recalibrated
    # 2026-07-16 from 0.25, a market-order assumption that made slippage ~98% of earnings paper cost).
    # Slippage-literature check 2026-07-17: this sits at the OPTIMISTIC edge of the practitioner
    # backtest band (25-50% of the way to the touch, i.e. frac 0.125-0.25) and below the ~half-of-posted
    # effective spread empirically measured on price-improved equity marketable orders -- defensible for
    # liquid names worked as combo limits (what the scanner's liquidity gates screen toward), optimistic
    # for the illiquid tail. Left at 0.125 deliberately; raise toward 0.15-0.1875 to be more conservative.
    "slippage_frac_of_spread": 0.125,
    # Guardrail: never charge a leg more slippage than this fraction of its mid. A bid>=0 quote always
    # has spread <= 2*mid, so at frac 0.125 this binds only when spread > 1.2*mid -- i.e. deep-OTM wings
    # quoted wide relative to their value, which would otherwise contribute outsized slippage. This cap
    # has empirical grounding: effective-spread studies find realized cost is CONCAVE in quoted width --
    # only ~10-22% of a spread *widening* passes through to the effective spread -- so a flat fraction of
    # a wide junk-wing spread would overstate the fill cost, which is exactly what the cap prevents.
    "slippage_cap_frac_of_mid": 0.15,
    # Per-symbol fractions, keyed by underlying (upper case). Empty: every symbol takes the flat
    # fraction above. An entry here moves every paper module's net on that symbol, so it is set
    # only at a declared boundary, from measured fills (see `slippage_frac` for the lookup order).
    "slippage_frac_of_spread_by_symbol": {},
}

BY_SYMBOL_KEY = "slippage_frac_of_spread_by_symbol"


def slippage_frac(symbol: str | None, overrides: dict | None = None) -> float:
    """The slippage fraction for `symbol`, most specific first:

    1. `overrides[BY_SYMBOL_KEY][symbol]` -- the caller's own per-symbol entry;
    2. `overrides["slippage_frac_of_spread"]` -- the caller's own flat fraction;
    3. `DEFAULT_COSTS[BY_SYMBOL_KEY][symbol]` -- the suite's per-symbol entry;
    4. `DEFAULT_COSTS["slippage_frac_of_spread"]` -- the suite's flat fraction.

    `overrides` is whatever dict holds the caller's knobs: a config's `tastytrade_costs`, or a
    module's own params. A caller's flat fraction outranks the suite's per-symbol entry on purpose:
    a study or module that pins a fraction (a stress run, a declared fill) keeps it whatever the
    suite later learns about one symbol. Without a symbol both per-symbol steps are skipped."""
    o = overrides or {}
    sym = (symbol or "").upper()
    own = {str(k).upper(): v for k, v in (o.get(BY_SYMBOL_KEY) or {}).items()}
    if sym and own.get(sym) is not None:
        return float(own[sym])
    if o.get("slippage_frac_of_spread") is not None:
        return float(o["slippage_frac_of_spread"])
    suite = {str(k).upper(): v for k, v in (DEFAULT_COSTS[BY_SYMBOL_KEY] or {}).items()}
    if sym and suite.get(sym) is not None:
        return float(suite[sym])
    return float(DEFAULT_COSTS["slippage_frac_of_spread"])


def _costs_config(config: dict) -> dict:
    return {**DEFAULT_COSTS, **config.get("tastytrade_costs", {})}


def _leg_quantities(order: dict, quantity: int) -> list[int]:
    """Total contracts traded per price level: the leg's own structure ratio (e.g. a broken-wing
    butterfly's x2 body) times the position quantity. A leg without a quantity field is ratio 1,
    so flat 1-1-1-1 structures are unchanged. Commissions, pass-throughs, and slippage are all
    per CONTRACT, not per price level -- a 1-2-1 fly at quantity 1 trades 4 contracts, not 3."""
    legs = order.get("order", {}).get("legs", [])
    return [int(leg.get("quantity", 1) or 1) * quantity for leg in legs]


def _commission(leg_quantities: list[int], per_contract: float, cap_per_leg: float) -> float:
    """Open-only model: min(leg's contracts * per_contract, cap) per leg, summed. Passing
    commission_close_per_contract (0.00 by default) yields $0 to close with no special-casing."""
    return sum(min(leg_qty * per_contract, cap_per_leg) for leg_qty in leg_quantities)


def _pass_through(leg_quantities: list[int], clearing: float, regulatory: float) -> float:
    return sum(leg_quantities) * (clearing + regulatory)


def _slippage(
    leg_quotes: list[dict],
    leg_quantities: list[int],
    frac_of_spread: float,
    cap_frac_of_mid: float | None = None,
) -> float:
    """Per-leg slippage = frac_of_spread of that leg's bid-ask width, optionally capped at
    cap_frac_of_mid of the leg's mid; x100 x that leg's total contracts, summed across legs.

    Summing per-leg spreads is deliberate and correct: a multi-leg combo's net bid-ask exactly equals
    the sum of its legs' spreads (the mids net out, the spreads add), so this is identical to
    fractioning the net combo spread -- there is nothing to de-duplicate. A ratioed leg is quoted at
    one price level but crosses its spread once per contract, so its haircut scales with its own
    contract count. The cap is a realism guardrail for deep-OTM wings whose spread is large relative
    to their value."""
    total = 0.0
    for q, leg_qty in zip(leg_quotes, leg_quantities, strict=True):
        bid = q.get("bid", 0.0)
        ask = q.get("ask", 0.0)
        slip = max(ask - bid, 0.0) * frac_of_spread
        if cap_frac_of_mid is not None:
            slip = min(slip, cap_frac_of_mid * max((bid + ask) / 2.0, 0.0))
        total += slip * leg_qty
    return total * 100


def _apply_costs(
    order: dict,
    leg_quotes: list[dict],
    quantity: int,
    config: dict,
    commission_key: str,
    symbol: str | None = None,
) -> dict:
    costs_cfg = _costs_config(config)
    frac = slippage_frac(symbol or order.get("symbol"), config.get("tastytrade_costs"))
    leg_qtys = _leg_quantities(order, quantity)
    commission = _commission(leg_qtys, costs_cfg[commission_key], costs_cfg["commission_cap_per_leg"])
    pass_through = _pass_through(
        leg_qtys, costs_cfg["clearing_fee_per_contract"], costs_cfg["regulatory_fee_per_contract"]
    )
    slippage = _slippage(leg_quotes, leg_qtys, frac, costs_cfg.get("slippage_cap_frac_of_mid"))
    total = commission + pass_through + slippage
    return {
        "commission": round(commission, 2),
        "pass_through_fees": round(pass_through, 2),
        "slippage": round(slippage, 2),
        "total_cost": round(total, 2),
    }


def apply_entry_costs(
    order: dict, leg_quotes: list[dict], quantity: int, config: dict, *, symbol: str | None = None
) -> dict:
    """Cost of opening `order` at `quantity` contracts, given `leg_quotes` (one {"bid","ask"} per leg,
    in order["order"]["legs"] order). Returns commission / pass_through_fees / slippage / total_cost.
    `symbol` (else the order's own top-level `symbol`) picks the slippage fraction (`slippage_frac`)."""
    return _apply_costs(order, leg_quotes, quantity, config, "commission_open_per_contract", symbol)


def apply_exit_costs(
    order: dict, leg_quotes: list[dict], quantity: int, config: dict, *, symbol: str | None = None
) -> dict:
    """Cost of closing `order`. Same shape; commission uses commission_close_per_contract (0.00 by
    tastytrade's open-only default, but computed rather than hardcoded so a charge-to-close schedule
    would work). `symbol` as in `apply_entry_costs`."""
    return _apply_costs(order, leg_quotes, quantity, config, "commission_close_per_contract", symbol)


# --------------------------------------------------------------------------- 2. IC open-fee schedule
COMMISSION_OPEN_PER_CONTRACT = 1.00  # tastytrade: $1/contract to open
CLEARING_FEE_PER_CONTRACT = 0.10
ORF_PER_CONTRACT = 0.02  # Options Regulatory Fee
TAF_PER_SELL_CONTRACT = 0.00329  # FINRA Trading Activity Fee — sell legs only

# Single-Listed Exchange Proprietary Index Options fee per contract (broad-based index options).
# XSP is $0.00 under 10 contracts/leg. Symbols not listed use 0.00 (plain equity/ETF options schedule).
INDEX_EXCHANGE_FEE_PER_CONTRACT = {"SPX": 0.60, "XSP": 0.00, "NDX": 0.25, "RUT": 0.18}


def _ic_fee(
    symbol: str, quantity: int, legs: int, sell_legs: int, *, commission_per_contract: float, ndigits: int
) -> float:
    """Shared IC fee stack: (commission + clearing + ORF + per-symbol index exchange fee) per leg
    per contract, plus FINRA TAF on the sell legs. `commission_per_contract` is the only difference
    between opening ($1) and closing/expiring ($0). `ndigits` sets the rounding precision."""
    exch = INDEX_EXCHANGE_FEE_PER_CONTRACT.get(symbol.upper(), 0.0)
    per_contract = commission_per_contract + CLEARING_FEE_PER_CONTRACT + ORF_PER_CONTRACT + exch
    fee = legs * quantity * per_contract + sell_legs * quantity * TAF_PER_SELL_CONTRACT
    return round(fee, ndigits)


def ic_open_fee(
    symbol: str, quantity: int = 1, legs: int = 4, sell_legs: int = 2, *, ndigits: int = 2
) -> float:
    """Open-only fee for one iron condor (4 legs; 2 sells) at `quantity` contracts, per tastytrade's
    schedule including the per-symbol index exchange fee. Reproduces MEICAgent's
    `fee_estimate_fallback_per_contract` constants (SPX 6.89, XSP 4.49, NDX 5.49, RUT 5.21, else 4.49).
    `ndigits` chooses display precision: 2 (dollars-and-cents) by default; a caller wanting exact
    sub-cent parity (e.g. MEIC's paper engine) passes 4."""
    return _ic_fee(
        symbol,
        quantity,
        legs,
        sell_legs,
        commission_per_contract=COMMISSION_OPEN_PER_CONTRACT,
        ndigits=ndigits,
    )


def ic_close_fee(
    symbol: str, quantity: int = 1, legs: int = 4, sell_legs: int = 2, *, ndigits: int = 2
) -> float:
    """Fee to actively close IC legs — the same schedule MINUS the open-only $1/contract commission
    (clearing + ORF + per-symbol index exchange fee per leg, plus FINRA TAF on the sell legs).
    `legs`/`sell_legs` let a one-side close (2 legs, 1 sell) fee correctly vs a full 4-leg close
    (4 legs, 2 sells). `ndigits` as in `ic_open_fee`."""
    return _ic_fee(symbol, quantity, legs, sell_legs, commission_per_contract=0.0, ndigits=ndigits)


# $5 per SETTLEMENT EVENT, charged the next business day (not at expiry itself) on every distinct
# option symbol that finishes ITM at cash settlement and is therefore exercised/assigned -- OTM
# legs expire worthless and cost nothing.
#
# Per EVENT, not per contract: the broker settles one symbol as one transaction and charges it
# once, however many contracts rest on it. Corrected 2026-07-31 against real tastytrade
# transactions (the support article was previously read as per-contract, which these disprove):
#
#   XSP 260730P00744000  Cash Settled Assignment  qty 2  clearing_fees -5.00
#   XSP 260730P00745000  Cash Settled Exercise    qty 1  clearing_fees -5.00
#
# The 2-contract leg was charged $5.00, not $10.00 -- so a butterfly's doubled centre is ONE
# event, and quantity does not multiply the charge. (Both observed samples are 1-2 contracts;
# if the broker ever tiers at larger size this would under-model, which is what the per-symbol
# comparison in flies' `fee_reconcile` exists to catch.) The charge lands in `clearing_fees`.
ASSIGNMENT_FEE_PER_SETTLEMENT = 5.00


def ic_expire_fee(itm_legs: int = 0) -> float:
    """Cash-settlement cost: $0 for OTM legs (nothing to exercise), `ASSIGNMENT_FEE_PER_SETTLEMENT`
    for each of `itm_legs` -- DISTINCT ITM option symbols, not contracts (see the comment above).
    Defaults to 0 (all legs OTM / not yet known) so existing zero-arg callers are unaffected."""
    return round(itm_legs * ASSIGNMENT_FEE_PER_SETTLEMENT, 2)


def settlement_itm_strikes(
    put_strike,
    call_strike,
    wing_width,
    underlying,
    *,
    put_open: bool,
    call_open: bool,
    put_wing: float | None = None,
    call_wing: float | None = None,
) -> int | None:
    """How many of an IC's option symbols settle IN THE MONEY at `underlying`, counting only the
    sides still held to settlement. None when the count cannot be known (a strike, the width or the
    price is missing) -- never a guessed 0.

    One per ITM strike, however many contracts rest on it (`ASSIGNMENT_FEE_PER_SETTLEMENT`). A put
    side's short (K) and long (K - wing) are ITM below each strike, a call side's short (K) and long
    (K + wing) above; at exactly the strike a leg settles for nothing. `put_wing`/`call_wing`
    override the scalar width for one side."""
    put_wing = wing_width if put_wing is None else put_wing
    call_wing = wing_width if call_wing is None else call_wing
    if underlying is None or wing_width is None:
        return None
    count = 0
    if put_open:
        if put_strike is None:
            return None
        count += int(underlying < put_strike) + int(underlying < put_strike - put_wing)
    if call_open:
        if call_strike is None:
            return None
        count += int(underlying > call_strike) + int(underlying > call_strike + call_wing)
    return count


def ic_row_fee(row: dict, legs: dict, *, ndigits: int = 4) -> float | None:
    """The whole fee an iron condor row pays, from what the row records: the open fee, a close fee
    per close event (both sides closed at the same time are one full-IC close, otherwise one side
    each) and the settlement fee per ITM strike for the sides held to expiry. The same charges MEIC's
    paper engine books, so a row with no recorded fee is filled with what it would have paid.

    `row` carries symbol, quantity, put_strike, call_strike, wing_width (put_wing/call_wing
    optional) and settle_underlying; `legs` maps "put"/"call" to {"status", "exit_time"}, status
    "expired" for a side held to settlement. None when the row cannot be priced: no symbol or
    quantity, a side with no ending, or a settlement that cannot be counted -- never a guessed 0."""
    symbol, qty = row.get("symbol"), row.get("quantity")
    put, call = legs.get("put"), legs.get("call")
    if not symbol or not qty or not put or not call or not put.get("status") or not call.get("status"):
        return None
    fee = ic_open_fee(symbol, qty, ndigits=ndigits)
    closed = [s for s in (put, call) if s["status"] != "expired"]
    if (
        len(closed) == 2
        and closed[0].get("exit_time")
        and closed[0].get("exit_time") == closed[1].get("exit_time")
    ):
        fee += ic_close_fee(symbol, qty, ndigits=ndigits)
    else:
        fee += len(closed) * ic_close_fee(symbol, qty, legs=2, sell_legs=1, ndigits=ndigits)
    held_put, held_call = put["status"] == "expired", call["status"] == "expired"
    if held_put or held_call:
        n = settlement_itm_strikes(
            row.get("put_strike"),
            row.get("call_strike"),
            row.get("wing_width"),
            row.get("settle_underlying"),
            put_open=held_put,
            call_open=held_call,
            put_wing=row.get("put_wing"),
            call_wing=row.get("call_wing"),
        )
        if n is None:
            return None
        fee += ic_expire_fee(n)
    return round(fee, ndigits)


# --------------------------------------------------------------------------- 3. the SHARE side
# What a stock or ETF fill costs at tastytrade (tastytrade.com/commissions-and-fees, updated
# 2026-10-28), and what an American-style option that finishes ITM costs once it delivers stock:
#
#   Commission           $0 to open and to close.
#   Clearing fee         $0.0008 per share, on BUYS AND SELLS (tastytrade's own pass-through).
#   SEC Section 31 fee   $20.60 per $1,000,000 of principal, sells only (the FY2026 rate, effective
#                        2026-04-04; the SEC re-rates it each year).
#   FINRA TAF (equity)   $0.000195 per share sold, capped at $9.79 a trade. The SHARE rate, an order
#                        of magnitude below the per-contract option TAF above. FINRA charged $0 on
#                        sales from 2026-10-01 to 2026-12-31; that holiday is not modelled, so a
#                        study replays to the same figure whenever it runs.
#
# Each charge is rounded UP on its own, as the broker's own transaction rows show it: the clearing
# fee and the TAF to a tenth of a cent, the SEC fee to the cent (checked 2026-11-19 against every
# stock fill in the account since June: commission, clearing and regulatory fields to the tenth of
# a cent). Constants, not config keys, so a re-check updates every consumer at once.
CLEARING_FEE_PER_SHARE = 0.0008
SEC_FEE_PER_DOLLAR_SOLD = 20.60 / 1_000_000
EQUITY_TAF_PER_SHARE_SOLD = 0.000195
EQUITY_TAF_CAP_PER_TRADE = 9.79


def _ceil_to(x: float, step: float) -> float:
    """`x` rounded up to a whole number of `step`s (a float's last-digit noise is not a step)."""
    n = round(x / step, 9)
    return math.ceil(n) * step


def stock_trade_fee(shares: int, price: float, *, side: str, ndigits: int = 2) -> float:
    """Pass-through cost of one stock fill: the clearing fee on any fill, and on a sell the SEC fee
    on principal plus the per-share FINRA TAF, capped, each rounded up as the broker charges it.

    `side` is the direction of THIS fill ("buy" or "sell"), not of the position it closes: a short
    share position is opened by a sell and closed by a buy, so the regulatory charge lands on the
    opening fill, and a long one is the other way round.
    """
    if side not in ("buy", "sell") or shares <= 0 or price <= 0:
        return 0.0
    fee = _ceil_to(shares * CLEARING_FEE_PER_SHARE, 0.001)
    if side == "sell":
        fee += _ceil_to(shares * price * SEC_FEE_PER_DOLLAR_SOLD, 0.01)
        fee += min(_ceil_to(shares * EQUITY_TAF_PER_SHARE_SOLD, 0.001), EQUITY_TAF_CAP_PER_TRADE)
    return round(fee, ndigits)


def assignment_round_trip_fee(
    shares: int, assign_price: float, dispose_price: float, *, direction: str, ndigits: int = 2
) -> float:
    """Every pass-through one assignment costs, from delivery to disposal.

    `ASSIGNMENT_FEE_PER_SETTLEMENT` for the exercise/assignment event itself -- the same charge and
    the same per-event (not per-contract) rule as cash settlement, which is why it is the constant
    above and not a second one -- plus `stock_trade_fee` on each of the two share fills the module
    pays for. A long delivery is received at assignment and sold at disposal: one fill, the sell. A
    short delivery sold at assignment and buys back at disposal: the sell at the assign price, and
    the buy-back, which is an ordinary stock buy and carries the clearing fee.
    """
    if direction == "long":
        share_side = stock_trade_fee(shares, dispose_price, side="sell", ndigits=4)
    else:
        share_side = stock_trade_fee(shares, assign_price, side="sell", ndigits=4) + stock_trade_fee(
            shares, dispose_price, side="buy", ndigits=4
        )
    return round(ASSIGNMENT_FEE_PER_SETTLEMENT + share_side, ndigits)


# --------------------------------------------------------------------------- 4. spread books
# calendars, curve and pmcc price their two-leg sides identically and used to carry three copies of
# these (identical once the table prefix was normalised out). bwb's differ on purpose -- four legs,
# two sells, an add-on -- and keep their own.


def slippage_dollars(
    leg_quotes: list[dict], quantity: int, config: dict, *, symbol: str | None = None
) -> float:
    """The suite's slippage model in dollars for `quantity` of each quoted leg, rounded to the cent:
    `_slippage` with every leg at `quantity` contracts, reading the knobs from the config's
    `tastytrade_costs` over `DEFAULT_COSTS`. A missing bid or ask counts as 0, and a
    `tastytrade_costs: null` as no override -- the spread books' historical behaviour. `symbol` picks
    the fraction (`slippage_frac`); without one the flat fraction applies."""
    costs = {**DEFAULT_COSTS, **(config.get("tastytrade_costs") or {})}
    quotes = [{"bid": q.get("bid", 0.0) or 0.0, "ask": q.get("ask", 0.0) or 0.0} for q in leg_quotes]
    return round(
        _slippage(
            quotes,
            [quantity] * len(quotes),
            slippage_frac(symbol, config.get("tastytrade_costs")),
            costs.get("slippage_cap_frac_of_mid"),
        ),
        2,
    )


def spread_entry_cost(symbol: str, leg_quotes: list[dict], quantity: int, config: dict) -> dict:
    """Cost of opening ONE two-leg side (1 sell) -- the index fee schedule (commission, clearing, ORF,
    the per-symbol index exchange fee, TAF on the sell) plus modelled slippage."""
    fee = ic_open_fee(symbol, quantity, legs=2, sell_legs=1, ndigits=4)
    slippage = slippage_dollars(leg_quotes, quantity, config, symbol=symbol)
    return {"fee": round(fee, 2), "slippage": slippage, "total": round(fee + slippage, 2)}


def spread_close_cost(
    symbol: str, leg_quotes: list[dict], quantity: int, config: dict, *, sell_legs: int
) -> dict:
    """Cost of actively closing `len(leg_quotes)` legs, `sell_legs` of them sold to close."""
    fee = ic_close_fee(symbol, quantity, legs=len(leg_quotes), sell_legs=sell_legs, ndigits=4)
    slippage = slippage_dollars(leg_quotes, quantity, config, symbol=symbol)
    return {"fee": round(fee, 2), "slippage": slippage, "total": round(fee + slippage, 2)}


def assignment_fee(assignment: dict, dispose_price: float) -> float:
    """Everything one physical assignment costs from delivery to disposal, for an assignment row
    carrying `shares`, `basis` and `direction`."""
    return assignment_round_trip_fee(
        assignment["shares"], assignment["basis"], dispose_price, direction=assignment["direction"]
    )


# --------------------------------------------------------------------------- 4. broker-reported fees
# What a live fee reconciliation reads off a tastytrade transaction row. A position's real fee is the
# sum of these fields' magnitudes across every matched transaction: tastytrade reports each as a signed
# (negative) charge or, on some rows, leaves it out. bwb and flies reconcile against the same fields.
BROKER_FEE_FIELDS = ("commission", "clearing_fees", "regulatory_fees", "proprietary_index_option_fees")


def broker_fee_total(txn: dict) -> float:
    """The fees one broker transaction row charged, as a positive figure (absent or blank fields are 0)."""
    return sum(abs(float(txn[field])) for field in BROKER_FEE_FIELDS if txn.get(field) not in (None, ""))


def broker_line_quantity(txn: dict) -> float:
    """The contracts one broker transaction row moved, unsigned (0 when the row carries none)."""
    return abs(float(txn["quantity"])) if txn.get("quantity") not in (None, "") else 0.0


def allocate_settlement(
    legs: dict[str, int], lines: dict[str, list[dict]], referenced_by: dict[str, int]
) -> tuple[float, float] | None:
    """(settlement cash, settlement fees) in dollars that belong to ONE position, or None when a leg
    cannot be priced from the broker's record.

    `legs` is the position's own `{symbol: signed contracts}` (long +, short -), `lines` the day's
    settlement rows grouped under the same symbol spelling, and `referenced_by` how many positions
    in the caller's ledger hold each symbol. Moved here from flies' `fee_reconcile` when MEIC's live
    ledger needed the identical split (2026-10-15); the history below is flies'.

    **A settlement line is per strike, not per position.** The broker settles its NET holding in
    each option once, so when two positions share a strike -- which adjacent flies five points
    apart always do, one fly's upper wing being the next one's lower -- a single line carries the
    cash for both. This used to credit every position with every line on any of its leg symbols,
    at full value: on 2026-09-22 the 7765P line ($72 for 2 contracts, one in each put fly) was
    counted in both flies, and so was its $5 fee, and the session was written up $67.00 above the
    cash the broker actually paid.

    So each line is reduced to a per-contract value -- cash over the line's own quantity -- and the
    position takes its own signed contracts' worth. That is exact whoever else holds the strike: a
    second position, or another strategy trading the same expiry. The sign comes from the POSITION
    (long receives, short pays), the magnitude from the broker. Fees split the same way.

    A line without a quantity cannot be split. It is still unambiguous when this is the only
    position referencing that symbol, and then the whole line is its own, as before; when it is
    shared, the position is left unmatched rather than guessed at.
    """
    cash_total = 0.0
    fee_total = 0.0
    for sym, q in legs.items():
        sym_lines = lines.get(sym)
        if not sym_lines:
            return None  # a leg with no settlement line at all: nothing to price it from
        cash_lines = [t for t in sym_lines if float(t.get("value") or 0) != 0]
        fees = sum(broker_fee_total(t) for t in sym_lines)
        if all(broker_line_quantity(t) > 0 for t in cash_lines) and (
            not fees or any(broker_line_quantity(t) > 0 for t in sym_lines)
        ):
            contracts = sum(broker_line_quantity(t) for t in cash_lines)
            per_contract = sum(abs(float(t["value"])) for t in cash_lines) / contracts if contracts else 0.0
            cash_total += q * per_contract
            fee_basis = (
                sum(broker_line_quantity(t) for t in sym_lines if broker_fee_total(t) > 0) or contracts
            )
            fee_total += abs(q) * (fees / fee_basis if fee_basis else 0.0)
        elif referenced_by.get(sym, 0) == 1:
            cash_total += sum(float(t["value"]) for t in sym_lines)
            fee_total += fees
        else:
            return None
    return cash_total, fee_total
