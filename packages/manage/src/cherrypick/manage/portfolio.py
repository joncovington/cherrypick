"""The account as one book: beta-weighted delta, theta, the break-even move, and the bands around them.

A pure function of the trades the evaluation already built (each leg with its own solved IV) and the
snapshot's market metrics, so a past session re-evaluates to the same reading. The plan behind it is
portfolio-guidance-plan (archived).

Every figure is MODELLED -- Black-Scholes at each leg's own IV, dividends ignored -- and the broker's
display will differ a little (it models American exercise and dividends). What it is for:

- **Beta-weighted delta (BWD)**, in shares of the benchmark: sum of quantity x multiplier x delta x
  beta x spot / benchmark spot. The beta is the BROKER's, the one its own BWD uses, so the two can be
  set side by side. Also stated as **leverage**, a multiple of the account: BWD x benchmark spot /
  net liq, so 1.0 moves like an account held all in the benchmark, whatever its size.
- **Theta**, in dollars per calendar day (the broker's convention) and as a share of net liq. Stated
  twice: the whole book, and without the option legs `front_dte` days or less from expiry. The band,
  the concentration rule and the candidates read the second: a leg about to expire can carry nearly
  all of a day's theta and then none of it, which made the band swing from five times its ceiling to
  under its floor overnight (2026-10-20).
- **The break-even move.** Theta is paid for by gamma (theta = -1/2 gamma S^2 sigma^2), so a short-gamma
  book loses a day's theta on a benchmark move of sqrt(2 theta / |gamma|). Gamma is stated in benchmark
  terms -- each underlying's gamma times (beta x spot / benchmark spot)^2 -- and the move is set against
  the benchmark's implied one-day move, on the same calendar-day footing as theta.
- **A stress line**: each position repriced at its beta-scaled share of a benchmark shock, at its own
  IV with time held still.
- **A vol expansion**: the same repricing with every IV raised as well (term-weighted, as the risk
  matrix is), since a spike moves both at once and a short-premium book loses on each.
- **Dispersion**: every name moved against its own position at once by its own implied move, not by
  beta. The two lines above are perfect correlation, under which trades on different names hedge
  each other; this one reads the day they don't.
- **The stress limit, by trade** (a cash account): a deeper fall with IV up, split over the trades, and
  again without the trades that expire on each of the next two expiry dates. Here alone a leg with no
  underlying price is estimated, at the spot and IV the broker's own greeks for it imply, and marked:
  a limit that skipped it would read too low.
- **One name's normal day**: what each name's delta makes or loses on its own implied one-day move.

A leg the model cannot price (unpriced, no IV, past expiry) is left out and NAMED; an underlying with
no beta has no BWD and is named. Neither is ever counted as zero. A leg expiring today is taken at its
moneyness (delta 1 or 0) with its remaining extrinsic as that day's theta.

The bands are retail heuristics with no published out-of-sample evidence, and their grades say so.
Guidance fired here is REVIEW, naming what drives it: it never sizes, places or closes anything.
"""

from __future__ import annotations

import math
from statistics import NormalDist, median
from typing import Any

from cherrypick.manage import ideas as _ideas
from cherrypick.manage import pricing
from cherrypick.manage import rules as _rules
from cherrypick.manage import spotvol as _spotvol

REVIEW = "REVIEW"
MULTIPLIER = pricing.MULTIPLIER


def _f(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _round(value: float | None, places: int = 2) -> float | None:
    return None if value is None else round(value, places)


# --------------------------------------------------------------------------- per leg
def leg_greeks(leg: dict[str, Any], spot: float | None, rate: float) -> dict[str, Any] | None:
    """Position greeks for one leg (whole-position: quantity x multiplier), or None when the model
    cannot price it. `basis` says how: `model`, `expiring` (today, by moneyness) or `shares`."""
    qty = float(leg.get("quantity") or 0.0)
    right = leg.get("right")
    if right not in ("C", "P"):
        return {"delta": qty, "gamma": 0.0, "theta": 0.0, "vega": 0.0, "vega_30": 0.0, "basis": "shares"}
    strike, dte = _f(leg.get("strike")), leg.get("dte")
    if not spot or strike is None or dte is None or dte < 0:
        return None
    size = qty * MULTIPLIER
    if dte == 0:
        if leg.get("mid") is None or leg.get("extrinsic") is None:
            return None
        itm = spot > strike if right == "C" else spot < strike
        sign = 1.0 if right == "C" else -1.0
        return {
            "delta": size * sign * (1.0 if itm else 0.0),
            "gamma": 0.0,
            "theta": -size * max(float(leg["extrinsic"]), 0.0),
            "vega": 0.0,
            "vega_30": 0.0,
            "basis": "expiring",
        }
    iv = leg.get("iv")
    q = float(leg.get("div_yield") or 0.0)
    g = pricing.greeks(spot, strike, float(leg["years"]), iv, right, rate, q) if iv else None
    if g is None:
        return None
    return {
        "delta": size * g["delta"],
        "gamma": size * g["gamma"],
        "theta": size * g["theta"],
        "vega": size * g["vega"],
        # Front-month IV moves more than back-month, so vega is weighted to a 30-day equivalent.
        "vega_30": size * g["vega"] * math.sqrt(30.0 / dte),
        "basis": "model",
    }


def _leg_value(
    leg: dict[str, Any], spot: float, rate: float, vol_shift: float = 0.0, years_ahead: float = 0.0
) -> float | None:
    """Model value of one leg at `spot`, its IV moved by `vol_shift` (absolute, 0.05 = five points)
    and `years_ahead` of time passed. A leg that has expired by then is worth its intrinsic value."""
    qty = float(leg.get("quantity") or 0.0)
    right = leg.get("right")
    if right not in ("C", "P"):
        return qty * spot
    strike, dte = _f(leg.get("strike")), leg.get("dte")
    if strike is None or dte is None or dte < 0:
        return None
    left = float(leg.get("years") or 0.0) - years_ahead
    if dte == 0 or left <= 0:
        return qty * MULTIPLIER * pricing.intrinsic(spot, strike, right)
    if not leg.get("iv"):
        return None
    vol = max(float(leg["iv"]) + vol_shift, MIN_VOL)
    q = float(leg.get("div_yield") or 0.0)
    return qty * MULTIPLIER * pricing.model_price(spot, strike, left, vol, right, rate, q)


# An IV shifted down past this is held here: a vol of zero prices every option at intrinsic, which
# is a statement about the market nobody made.
MIN_VOL = 0.01


def book_pnl(
    rows: list[dict[str, Any]],
    bench_spot: float | None,
    rate: float,
    move: float,
    vol_shift: float = 0.0,
    years_ahead: float = 0.0,
    term_weighted: bool = False,
) -> tuple[float, list[str]]:
    """The book's modelled P&L against today's model value when the benchmark moves by `move` (each
    name by beta x move), IVs shift by `vol_shift` and `years_ahead` pass; and the names left out
    for want of a beta. A leg the model cannot price is left out on both sides, never valued at zero.

    `term_weighted` scales each leg's shift by sqrt(30 / DTE), as the 30-day weighted vega does:
    front-month IV moves more than a LEAPS's, so a flat shift overstates what long-dated legs gain
    in a vol spike."""
    total, left_out = 0.0, []
    for r in rows:
        if r["beta"] is None or not r["spot"] or not bench_spot:
            if r["legs"]:
                left_out.append(r["underlying"])
            continue
        moved = r["spot"] * (1.0 + r["beta"] * float(move))
        total += name_pnl(r, moved, rate, vol_shift, years_ahead, term_weighted)
    return total, left_out


def name_pnl(
    r: dict[str, Any],
    moved: float,
    rate: float,
    vol_shift: float = 0.0,
    years_ahead: float = 0.0,
    term_weighted: bool = False,
) -> float:
    """One underlying's modelled P&L against today's model value with its spot at `moved`, as
    `book_pnl` takes it. A leg the model cannot price is left out on both sides."""
    total = 0.0
    for leg in r["legs"]:
        shift = vol_shift
        if term_weighted and vol_shift and (leg.get("dte") or 0) > 0:
            shift = vol_shift * math.sqrt(30.0 / leg["dte"])
        now = _leg_value(leg, r["spot"], rate)
        then = _leg_value(leg, moved, rate, shift, years_ahead)
        if now is not None and then is not None:
            total += then - now
    return total


def implied_spot(
    legs: list[dict[str, Any]], broker_greeks: dict[str, dict] | None, rate: float
) -> float | None:
    """The underlying price the broker's own delta and IV on these option legs imply: Black-Scholes'
    delta solved for spot, the middle of the legs' answers. None when no leg carries both."""
    found = []
    for leg in legs:
        g = (broker_greeks or {}).get(str(leg.get("symbol") or "")) or {}
        delta, vol = _f(g.get("delta")), _f(g.get("iv"))
        strike, years = _f(leg.get("strike")), _f(leg.get("years"))
        if delta is None or not vol or not strike or not years or leg.get("right") not in ("C", "P"):
            continue
        q = float(leg.get("div_yield") or 0.0)
        nd1 = abs(delta) * math.exp(q * years)
        nd1 = nd1 if leg["right"] == "C" else 1.0 - nd1
        if not 0.0 < nd1 < 1.0:
            continue
        d1 = NormalDist().inv_cdf(nd1)
        found.append(strike * math.exp(d1 * vol * math.sqrt(years) - (rate - q + vol * vol / 2.0) * years))
    return median(found) if found else None


def _total(trades: list[dict[str, Any]]) -> float | None:
    """The trades' stress added up: None when there are trades and none has a figure, never a zero."""
    read = [t["pnl"] for t in trades if t["pnl"] is not None]
    return round(sum(read) + 0.0, 2) if read or not trades else None


def stress_test(
    trades: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    broker_greeks: dict[str, dict] | None,
    bench_spot: float | None,
    rate: float,
    move: float,
    iv_shift: float,
    net_liq: float | None,
) -> dict[str, Any]:
    """The stress limit's shock on each trade, worst first, adding up to the book's.

    A leg the reading modeled is repriced as `book_pnl` does. One it could not is estimated: at the
    underlying's price where there is one, else the price the broker's greeks imply (`implied_spot`),
    and at the broker's IV. `estimated` marks the trade; a leg with neither is named in `not_priced`,
    and a trade with nothing priced has no figure, never a zero.

    `after` is the same shock without the trades whose nearest short (else nearest leg) expires on or
    before each of the next two such dates, nothing opened in their place and no assignment taken. A
    trade goes whole: a diagonal's long left behind would read as a hedge nobody means to keep."""
    by_name = {r["underlying"]: r for r in rows}
    modeled_ids = {id(leg) for r in rows for leg in r["legs"]}
    out_trades, not_priced = [], []
    totals = {"modeled": 0.0, "estimated": 0.0}
    for trade in trades:
        r = by_name[trade["underlying"]]
        legs = trade.get("legs") or []
        guess = r["spot"] or implied_spot(legs, broker_greeks, rate)
        parts = {"modeled": 0.0, "estimated": 0.0}
        used, guessed, missing = 0, False, []
        for leg in legs:
            kind, spot = ("modeled", r["spot"]) if id(leg) in modeled_ids else ("estimated", guess)
            if kind == "estimated":
                g = (broker_greeks or {}).get(str(leg.get("symbol") or "")) or {}
                leg = {**leg, "iv": leg.get("iv") or _f(g.get("iv"))}
            readable = bool(spot and bench_spot) and r["beta"] is not None
            if not readable or _leg_value(leg, spot, rate) is None:
                missing.append(leg.get("label") or str(leg.get("symbol")))
                continue
            moved = spot * (1.0 + r["beta"] * move)
            parts[kind] += name_pnl({"spot": spot, "legs": [leg]}, moved, rate, iv_shift, 0.0, True)
            used += 1
            guessed = guessed or kind == "estimated"
        # Each part rounded before it is summed, so the rows shown add up to the total shown.
        m, e = round(parts["modeled"], 2), round(parts["estimated"], 2)
        # Half a spread read as a gain is a hedge nobody can count on (the long priced, the short not),
        # so it has no figure. Read as a loss it is counted: the trade loses at most that.
        priced = used > 0 and not (missing and m + e > 0)
        if not priced:
            m, e, guessed = 0.0, 0.0, False
        totals["modeled"] += m
        totals["estimated"] += e
        tid = trade.get("trade_id") or trade["underlying"]
        if missing:
            not_priced.append(tid)
        out_trades.append(
            {
                "trade_id": tid,
                "underlying": trade["underlying"],
                "shape": trade.get("shape"),
                "expiration": trade.get("nearest_short_expiry") or trade.get("nearest_expiry"),
                "pnl": round(m + e, 2) if priced else None,
                "estimated": guessed,
                "not_priced": missing,
            }
        )
    out_trades.sort(key=lambda t: (t["pnl"] is None, t["pnl"] or 0.0))
    after = []
    for exp in sorted({t["expiration"] for t in out_trades if t["expiration"]})[:2]:
        kept = [t for t in out_trades if not t["expiration"] or t["expiration"] > exp]
        left = _total(kept)
        after.append(
            {
                "expiration": exp,
                "pnl": left,
                "value": round(left / net_liq + 0.0, 4) if net_liq and left is not None else None,
                "trades": len(kept),
            }
        )
    m, e = round(totals["modeled"], 2), round(totals["estimated"], 2)
    return {
        "pnl": _total(out_trades),
        "modeled": m,
        "estimated": e,
        "trades": out_trades,
        "not_priced": not_priced,
        "after": after,
    }


def _name_iv(r: dict[str, Any]) -> tuple[float | None, str | None]:
    """A name's IV and where it came from: its index in the market metrics, else its legs' mean."""
    if r.get("iv_index"):
        return r["iv_index"], "iv_index"
    ivs = [float(x["iv"]) for x in r["legs"] if x.get("right") in ("C", "P") and x.get("iv")]
    return (sum(ivs) / len(ivs), "legs") if ivs else (None, None)


def normal_day(r: dict[str, Any], net_liq: float | None) -> dict[str, Any] | None:
    """What one name's delta is worth on a normal day for it: its delta in shares x price x its own
    implied one-day move (calendar days, theta's footing), and the side that costs money. Delta alone:
    gamma is left out, so it is a size, not a forecast. None with no price, no IV or no leg read;
    `partial` when some leg was not."""
    iv, source = _name_iv(r)
    if not r["spot"] or not iv or not r["legs"]:
        return None
    move = iv * math.sqrt(1.0 / 365.0)
    dollars = abs(r["delta"]) * r["spot"] * move
    return {
        "iv": round(iv, 4),
        "iv_source": source,
        "move_pct": round(move, 5),
        "side": "down" if r["delta"] > 0 else "up" if r["delta"] < 0 else None,
        "dollars": round(dollars, 2),
        "pct_net_liq": round(dollars / net_liq, 5) if net_liq else None,
        "partial": bool(r["unread"]),
    }


# --------------------------------------------------------------------------- the book
def _beta_doubt(beta: float | None, corr: float | None, cfg: dict[str, Any]) -> str | None:
    """Why the broker's beta looks wrong beside its own correlation, or None.

    Over one window a regression beta and a correlation share a sign, so opposite signs mean the two
    come from different windows; a near-zero beta beside a strong correlation is the same doubt."""
    if beta is None or corr is None:
        return None
    min_corr, near_zero = float(cfg["min_abs_corr"]), float(cfg["near_zero_beta"])
    if abs(corr) >= min_corr and abs(beta) >= near_zero and (beta > 0) != (corr > 0):
        return f"beta {beta:+.2f} but three-month correlation {corr:+.2f}: opposite signs"
    if abs(beta) < near_zero and abs(corr) >= max(min_corr, 0.5):
        return f"beta {beta:+.2f} beside a three-month correlation of {corr:+.2f}"
    return None


def broker_check(
    trades: list[dict[str, Any]],
    broker: dict[str, dict] | None,
    metrics: dict[str, Any],
    bench_spot: float | None,
    rate: float,
) -> dict[str, Any]:
    """Beta-weighted delta and theta summed twice over the same legs: on our model and on the
    broker's own greeks (snapshot v9), with the same beta, spot and benchmark, so the gap is the two
    models' and nothing else. A leg only one side prices is left out of both and named, never
    counted on one side as zero. Shares are delta 1 on both sides. Nothing reads this to decide
    anything: it is the record the portfolio plan asks for before the bands are trusted.

    Legs expiring today are summed apart (`expiring`) and kept out of the totals and the names: ours
    takes them at moneyness, the broker's prices a whole day left at whatever IV the quote implies,
    and on 2026-10-21 (before the open, the morning after a report) one such pair was $374 of a
    $434 theta gap. `legs_on_broker_iv` counts the legs priced on the broker's IV (a wide quote,
    `evaluate._legs`): on those the gap is the two models' spot and formula, not their IVs."""
    if broker is None:
        return {"available": False, "reason": "snapshot carries no broker greeks (before v9)"}
    per: dict[str, dict[str, Any]] = {}
    expiring = {"delta": [0.0, 0.0], "theta": [0.0, 0.0], "legs": [], "scaled": True}
    compared, left_out, on_broker_iv = 0, [], 0
    for trade in trades:
        und = trade["underlying"]
        spot = _f(trade.get("spot"))
        beta = _f(((metrics or {}).get(und) or {}).get("beta"))
        row = per.setdefault(
            und,
            {"underlying": und, "scale": None, "delta": [0.0, 0.0], "theta": [0.0, 0.0], "legs": 0},
        )
        if beta is not None and spot and bench_spot:
            row["scale"] = beta * spot / bench_spot
        for leg in trade.get("legs") or []:
            ours = leg_greeks(leg, spot, rate) if leg.get("priced") else None
            if ours is not None and ours["basis"] == "shares":
                row["delta"][0] += ours["delta"]
                row["delta"][1] += ours["delta"]
                continue
            b = (broker or {}).get(str(leg.get("symbol") or ""))
            b_delta, b_theta = (_f(b.get("delta")), _f(b.get("theta"))) if b else (None, None)
            if ours is None or b_delta is None or b_theta is None:
                left_out.append(leg.get("label") or str(leg.get("symbol")))
                continue
            size = float(leg.get("quantity") or 0.0) * MULTIPLIER
            if ours["basis"] == "expiring":
                # Beta-weighted here, so the line is in the same benchmark shares as the totals.
                if row["scale"] is None:
                    expiring["scaled"] = False
                scale = row["scale"] or 0.0
                expiring["delta"][0] += ours["delta"] * scale
                expiring["delta"][1] += size * b_delta * scale
                expiring["theta"][0] += ours["theta"]
                expiring["theta"][1] += size * b_theta
                expiring["legs"].append(leg.get("label") or str(leg.get("symbol")))
                continue
            row["delta"][0] += ours["delta"]
            row["delta"][1] += size * b_delta
            row["theta"][0] += ours["theta"]
            row["theta"][1] += size * b_theta
            row["legs"] += 1
            compared += 1
            on_broker_iv += leg.get("iv_source") == "broker"

    names = []
    totals = {"bwd": [0.0, 0.0], "theta": [0.0, 0.0]}
    for r in per.values():
        bwd = None if r["scale"] is None else [d * r["scale"] for d in r["delta"]]
        if bwd is not None:
            totals["bwd"][0] += bwd[0]
            totals["bwd"][1] += bwd[1]
        totals["theta"][0] += r["theta"][0]
        totals["theta"][1] += r["theta"][1]
        if r["legs"]:
            names.append(
                {
                    "underlying": r["underlying"],
                    "legs": r["legs"],
                    "bwd_ours": _round(bwd[0]) if bwd else None,
                    "bwd_broker": _round(bwd[1]) if bwd else None,
                    "bwd_gap": _round(bwd[0] - bwd[1]) if bwd else None,
                    "theta_ours": _round(r["theta"][0]),
                    "theta_broker": _round(r["theta"][1]),
                    "theta_gap": _round(r["theta"][0] - r["theta"][1]),
                }
            )
    names.sort(key=lambda n: -abs(n["bwd_gap"] if n["bwd_gap"] is not None else n["theta_gap"] or 0.0))
    have_bench = bench_spot is not None
    exp_bwd = expiring["delta"] if have_bench and expiring["scaled"] else None
    return {
        "available": True,
        "legs_compared": compared,
        "legs_left_out": left_out,
        "legs_on_broker_iv": on_broker_iv,
        "expiring": {
            "legs": expiring["legs"],
            "bwd_ours": _round(exp_bwd[0]) if exp_bwd else None,
            "bwd_broker": _round(exp_bwd[1]) if exp_bwd else None,
            "bwd_gap": _round(exp_bwd[0] - exp_bwd[1]) if exp_bwd else None,
            "theta_ours": _round(expiring["theta"][0]),
            "theta_broker": _round(expiring["theta"][1]),
            "theta_gap": _round(expiring["theta"][0] - expiring["theta"][1]),
        }
        if expiring["legs"]
        else None,
        "bwd_ours": _round(totals["bwd"][0]) if have_bench else None,
        "bwd_broker": _round(totals["bwd"][1]) if have_bench else None,
        "bwd_gap": _round(totals["bwd"][0] - totals["bwd"][1]) if have_bench else None,
        "theta_ours": _round(totals["theta"][0]),
        "theta_broker": _round(totals["theta"][1]),
        "theta_gap": _round(totals["theta"][0] - totals["theta"][1]),
        "underlyings": names,
    }


def reading(
    trades: list[dict[str, Any]],
    metrics: dict[str, Any],
    benchmark: str | None,
    balances: dict[str, Any],
    account_type: dict[str, Any] | None,
    rules: dict[str, Any],
    broker_greeks: dict[str, dict] | None = None,
    spot_vol: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = rules["portfolio"]
    rate = float(rules["pricing"]["rate"])
    front_dte = int(cfg["theta"].get("front_dte", 0))
    net_liq = _f(balances.get("net_liquidating_value"))
    bench = (metrics or {}).get(benchmark or "") or {}
    bench_spot = _f(bench.get("last"))

    unmodelled: list[str] = []
    no_beta: list[str] = []
    per: dict[str, dict[str, Any]] = {}
    leg_thetas: list[tuple[str | None, float]] = []
    trade_theta: dict[int, float] = {}
    leg_trade: dict[int, dict[str, Any]] = {}
    for trade in trades:
        und = trade["underlying"]
        spot = _f(trade.get("spot"))
        m = (metrics or {}).get(und) or {}
        beta, corr = _f(m.get("beta")), _f(m.get("corr_spy_3month"))
        row = per.setdefault(
            und,
            {
                "underlying": und,
                "spot": spot,
                "beta": beta,
                "corr_spy_3month": corr,
                "beta_doubt": _beta_doubt(beta, corr, cfg["beta_doubt"]),
                "iv_index": _f(m.get("iv_index")),
                "delta": 0.0,
                "gamma": 0.0,
                "theta": 0.0,
                "theta_front": 0.0,
                "vega": 0.0,
                "vega_30": 0.0,
                "bwd": None,
                "gamma_bench": None,
                "legs": [],
                "unread": 0,
            },
        )
        for leg in trade.get("legs") or []:
            g = leg_greeks(leg, spot, rate) if leg.get("priced") else None
            if g is None:
                unmodelled.append(leg.get("label") or str(leg.get("symbol")))
                row["unread"] += 1
                continue
            for key in ("delta", "gamma", "theta", "vega", "vega_30"):
                row[key] += g[key]
            if leg.get("right") in ("C", "P") and leg.get("dte") is not None and leg["dte"] <= front_dte:
                row["theta_front"] += g["theta"]
            row["legs"].append(leg)
            leg_thetas.append((leg.get("expiration"), g["theta"]))
            trade_theta[id(trade)] = trade_theta.get(id(trade), 0.0) + g["theta"]
            leg_trade[id(leg)] = trade

    for row in per.values():
        if row["beta"] is not None and row["spot"] and bench_spot:
            scale = row["beta"] * row["spot"] / bench_spot
            row["bwd"] = row["delta"] * scale
            row["gamma_bench"] = row["gamma"] * scale * scale
        elif row["legs"]:
            no_beta.append(row["underlying"])

    rows = list(per.values())
    for r in rows:
        r["theta_ex_front"] = r["theta"] - r["theta_front"]
    theta = sum(r["theta"] for r in rows)
    theta_ex_front = sum(r["theta_ex_front"] for r in rows)
    bwd = sum(r["bwd"] for r in rows if r["bwd"] is not None) if bench_spot else None
    gamma_bench = sum(r["gamma_bench"] for r in rows if r["gamma_bench"] is not None) if bench_spot else None

    iv = _f(bench.get("iv_index"))
    hv_pct = _f(bench.get("hv_30_day_pct"))
    day = math.sqrt(1.0 / 365.0)
    expected = bench_spot * iv * day if bench_spot and iv else None
    realised = bench_spot * hv_pct / 100.0 * day if bench_spot and hv_pct else None
    breakeven = _breakeven(theta, gamma_bench, bench_spot)
    vix = _f(((metrics or {}).get(VIX) or {}).get("last"))

    used = _f(balances.get("used_derivative_buying_power"))
    # Concentration's theta share is of the theta that is not about to expire, like the band.
    gross_theta = sum(abs(r["theta_ex_front"]) for r in rows)
    gross_bwd = sum(abs(r["bwd"]) for r in rows if r["bwd"] is not None)

    underlyings = []
    for r in sorted(rows, key=lambda r: -abs(r["bwd"] if r["bwd"] is not None else r["theta"])):
        underlyings.append(
            {
                "underlying": r["underlying"],
                "beta": r["beta"],
                "corr_spy_3month": r["corr_spy_3month"],
                "beta_doubt": r["beta_doubt"],
                "delta_shares": _round(r["delta"]),
                "bwd": _round(r["bwd"]),
                "theta": _round(r["theta"]),
                "theta_ex_front": _round(r["theta_ex_front"]),
                "vega_30": _round(r["vega_30"]),
                "normal_day": normal_day(r, net_liq),
                "bwd_share": _round(abs(r["bwd"]) / gross_bwd, 3)
                if r["bwd"] is not None and gross_bwd
                else None,
                "theta_share": _round(abs(r["theta_ex_front"]) / gross_theta, 3) if gross_theta else None,
            }
        )

    out: dict[str, Any] = {
        "benchmark": benchmark,
        "benchmark_spot": bench_spot,
        "complete": not unmodelled and not no_beta and bench_spot is not None,
        "unmodelled_legs": unmodelled,
        "no_beta": no_beta,
        "beta_source": "broker",
        "account_type": account_type or {"margin_or_cash": None, "type_name": None},
        "net_liq": net_liq,
        "bwd": _round(bwd),
        "bwd_dollars_per_1pct": _round(bwd * bench_spot * 0.01) if bwd is not None and bench_spot else None,
        "leverage": leverage(bwd, bench_spot, net_liq),
        "theta": _round(theta),
        "theta_pct_net_liq": _round(theta / net_liq, 5) if net_liq else None,
        "front_dte": front_dte,
        "theta_ex_front": _round(theta_ex_front),
        "theta_ex_front_pct_net_liq": _round(theta_ex_front / net_liq, 5) if net_liq else None,
        "gamma_bench": _round(gamma_bench, 4),
        "vega": _round(sum(r["vega"] for r in rows)),
        "vega_30": _round(sum(r["vega_30"] for r in rows)),
        "breakeven": breakeven,
        "expected_move": _round(expected),
        "expected_move_pct": _round(iv * day, 5) if iv else None,
        "realised_move": _round(realised),
        "buying_power_used": used,
        "buying_power_used_pct": _round(used / net_liq, 4) if used is not None and net_liq else None,
        "bp_basis": bp_basis(account_type),
        "secured": secured(trades),
        "stress": _stress(rows, bench_spot, rate, cfg["stress"]["shocks"], net_liq),
        "vol_expansion": _vol_expansion(rows, bench_spot, rate, cfg["vol_expansion"], net_liq),
        "dispersion": dispersion(rows, rate, cfg["dispersion"], net_liq),
        "beta_doubts": [
            {"underlying": u["underlying"], "reason": u["beta_doubt"], "bwd_share": u["bwd_share"]}
            for u in underlyings
            if u["beta_doubt"]
        ],
        "underlyings": underlyings,
        "vix": vix,
        "scenarios": scenarios(rows, bench_spot, rate, cfg["scenarios"], net_liq, vix, spot_vol),
        "ladder": ladder(trades, leg_thetas, trade_theta, theta),
        "broker_check": broker_check(trades, broker_greeks, metrics, bench_spot, rate),
    }
    out["bands"] = bands(out, cfg)
    out["bands"].update(cash_bands(out, cfg["buying_power"], trades, rows, broker_greeks, rate))
    out["guidance"] = guidance(out, rules)

    weighted = cfg["scenarios"].get("iv_shift_weighting") == "term"
    moves = [float(m) for m in cfg["scenarios"]["moves"]]
    h0 = (out["scenarios"]["horizons"] or [{}])[0]
    real = (h0.get("realistic") or {}).get("iv_shift") if h0.get("horizon_days") == 0 else None
    shifts = real if real is not None else [0.0] * len(moves)

    def price(scale: dict[int, float]) -> dict[str, Any]:
        """The book with the legs in `scale` (by id) resized by their factor, 0 closing them: its
        matrix row now -- the realistic one where there is one, IV held otherwise -- and its theta."""
        kept = []
        for r in rows:
            legs = []
            for leg in r["legs"]:
                f = scale.get(id(leg), 1.0)
                if f == 1.0:
                    legs.append(leg)
                elif f > 0:
                    legs.append({**leg, "quantity": float(leg.get("quantity") or 0.0) * f})
            kept.append({**r, "legs": legs})
        th = 0.0
        for r in kept:
            for leg in r["legs"]:
                g = leg_greeks(leg, r["spot"], rate)
                th += g["theta"] if g else 0.0
        return {"pnl": matrix_row(kept, bench_spot, rate, moves, shifts, 0.0, weighted), "theta": th}

    out["ideas"] = _ideas.suggest(
        out,
        trades,
        trade_theta,
        price,
        moves,
        "realistic" if real is not None else "iv_held",
        rules,
    )
    return out


VIX = "VIX"


def realistic_shifts(curve: list[dict[str, Any]] | None, vix: float | None) -> list[float | None] | None:
    """Per move, the 30-day IV shift (vol points as a fraction) VIX's historical answer to that move
    makes from today's VIX: VIX x (multiple - 1). None without a curve or a VIX."""
    if curve is None or not vix:
        return None
    return [
        None if c["vix_multiple"] is None else round(vix / 100.0 * (c["vix_multiple"] - 1.0), 5)
        for c in curve
    ]


def matrix_row(
    rows: list[dict[str, Any]],
    bench_spot: float | None,
    rate: float,
    moves: list[float],
    shifts: list[float | None],
    years_ahead: float,
    weighted: bool,
) -> list[float | None]:
    """One matrix row with its own IV shift per move; a move with no shift has no cell."""
    return [
        None
        if shift is None
        else round(book_pnl(rows, bench_spot, rate, move, shift, years_ahead, weighted)[0], 2)
        for move, shift in zip(moves, shifts, strict=True)
    ]


def scenarios(
    rows: list[dict[str, Any]],
    bench_spot: float | None,
    rate: float,
    cfg: dict[str, Any],
    net_liq: float | None,
    vix: float | None = None,
    spot_vol: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The book repriced across benchmark moves: a matrix against IV shifts (time held still), and a
    risk graph at two horizons -- now, and the nearest expiry, when every leg expiring by then is
    worth its intrinsic value and the rest have that much less time.

    The matrix is stated again at each of `horizons` days on (nothing done meanwhile: legs expiring
    by then are worth their intrinsic value, the rest have that much less time), since with time held
    still it shows only what the book risks and never the decay it is paid. Each horizon carries a
    realistic row (`spotvol.curve`): IV moved with the market as VIX has moved over windows of that
    length, so the corner the fixed rows ask the reader to find is stated.

    The IV shift is stated for a 30-day option and, with `term_weighted` (the default), scaled to
    each leg by sqrt(30 / DTE), so front months move more than long-dated legs. Real implied
    volatility also rises as the market falls (skew, spot-vol correlation), so the down-move/IV-up
    corner is the one to read; neither is a model of how vol moves, and the reading says which was
    used. On 2026-10-18 a flat shift showed the book GAINING $425 on +5 points, carried by its
    long-dated longs, while its front months -- what a vol spike hits -- were short."""
    moves = [float(m) for m in cfg["moves"]]
    shifts = [float(s) for s in cfg["iv_shifts"]]
    weighted = cfg.get("iv_shift_weighting") == "term"
    matrix = []
    left_out: list[str] = []
    for shift in shifts:
        cells = []
        for move in moves:
            pnl, lo = book_pnl(rows, bench_spot, rate, move, shift, 0.0, weighted)
            left_out = lo
            cells.append(round(pnl, 2))
        matrix.append({"iv_shift": shift, "pnl": cells})

    dtes = [
        leg["dte"]
        for r in rows
        for leg in r["legs"]
        if leg.get("right") in ("C", "P") and (leg.get("dte") or 0) > 0
    ]
    horizon = min(dtes) if dtes else None
    lo_g, hi_g, step = (float(v) for v in cfg["graph"])
    count = int(round((hi_g - lo_g) / step))
    grid = [round(lo_g + i * step, 4) for i in range(count + 1)]
    curves = [{"horizon_days": 0, "pnl": [round(book_pnl(rows, bench_spot, rate, m)[0], 2) for m in grid]}]
    if horizon:
        ahead = horizon / 365.0
        curves.append(
            {
                "horizon_days": horizon,
                "pnl": [round(book_pnl(rows, bench_spot, rate, m, 0.0, ahead)[0], 2) for m in grid],
            }
        )

    real_cfg = cfg["realistic"]
    real_on = bool(real_cfg["enabled"])
    error = None
    if real_on and not (spot_vol or {}).get("rows"):
        error = "no SPX/VIX history in the snapshot"
    elif real_on and not vix:
        error = "no VIX reading"
    horizons = []
    for h in [int(x) for x in cfg["horizons"]]:
        ahead = h / 365.0
        window = _spotvol.trading_days(h, int(real_cfg["min_window_days"]))
        hm = (
            matrix
            if h == 0
            else [
                {
                    "iv_shift": shift,
                    "pnl": matrix_row(rows, bench_spot, rate, moves, [shift] * len(moves), ahead, weighted),
                }
                for shift in shifts
            ]
        )
        realistic = None
        if real_on and error is None:
            curve = _spotvol.curve(spot_vol, moves, window, real_cfg)
            real = realistic_shifts(curve, vix)
            if real is not None and curve is not None:
                realistic = {
                    "iv_shift": real,
                    "vix_multiple": [c["vix_multiple"] for c in curve],
                    "windows": [c["windows"] for c in curve],
                    "pnl": matrix_row(rows, bench_spot, rate, moves, real, ahead, weighted),
                }
        horizons.append({"horizon_days": h, "window_days": window, "matrix": hm, "realistic": realistic})
    return {
        "moves": moves,
        "iv_shift_weighting": "term" if weighted else "flat",
        "matrix": matrix,
        "horizons": horizons,
        "realistic": {
            "enabled": real_on,
            "source": (spot_vol or {}).get("source"),
            "since": real_cfg["since"],
            "through": _spotvol.through(spot_vol),
            "vix": vix,
            "error": error if real_on else None,
        },
        "graph": {"moves": grid, "curves": curves},
        "net_liq": net_liq,
        "left_out": left_out,
    }


def ladder(
    trades: list[dict[str, Any]],
    leg_thetas: list[tuple[str | None, float]],
    trade_theta: dict[int, float],
    theta: float,
) -> dict[str, Any]:
    """What the book has expiring when: per expiry date, the trades whose nearest short (else nearest
    leg) expires then, what they can still lose (each trade's modelled downside from now), and the
    theta of the legs expiring then. Then the share of the book's theta and downside in trades with
    an earnings report before their nearest short expires."""
    by: dict[str, dict[str, Any]] = {}

    def slot(exp: str) -> dict[str, Any]:
        return by.setdefault(
            exp, {"expiration": exp, "trades": [], "downside": 0.0, "downside_unknown": 0, "theta": 0.0}
        )

    for exp, th in leg_thetas:
        if exp:
            slot(exp)["theta"] += th
    earn: dict[str, Any] = {"trades": [], "theta": 0.0, "downside": 0.0, "reports": []}
    by_report: dict[str, dict[str, Any]] = {}
    for t in trades:
        exp = t.get("nearest_short_expiry") or t.get("nearest_expiry")
        if not exp:
            continue
        s = slot(exp)
        s["trades"].append(t.get("trade_id") or t["underlying"])
        down = _f((t.get("profile") or {}).get("downside_from_now"))
        if down is None:
            s["downside_unknown"] += 1
        else:
            s["downside"] += down
        er = t.get("earnings") or {}
        if er.get("before_nearest_short_expiry"):
            earn["trades"].append(t.get("trade_id") or t["underlying"])
            earn["reports"].append(
                {
                    "trade_id": t.get("trade_id") or t["underlying"],
                    "underlying": t["underlying"],
                    "date": er.get("date"),
                    "time_of_day": er.get("time_of_day"),
                    "expiration": exp,
                    "downside": None if down is None else round(down, 2),
                }
            )
            if down is not None:
                earn["downside"] += down
            earn["theta"] += trade_theta.get(id(t), 0.0)
            day = by_report.setdefault(
                str(er.get("date") or "unknown"), {"trades": [], "downside": 0.0, "downside_unknown": 0}
            )
            day["trades"].append(t.get("trade_id") or t["underlying"])
            if down is None:
                day["downside_unknown"] += 1
            else:
                day["downside"] += down
    rows = []
    for exp in sorted(by):
        s = by[exp]
        rows.append(
            {
                "expiration": exp,
                "trades": s["trades"],
                "downside": round(s["downside"], 2),
                "downside_unknown": s["downside_unknown"],
                "theta": round(s["theta"], 2),
            }
        )
    return {
        "expiries": rows,
        "earnings": {
            "trades": earn["trades"],
            "theta": round(earn["theta"], 2),
            "theta_share": round(earn["theta"] / theta, 3) if theta > 0 else None,
            "downside": round(earn["downside"], 2),
            # Each trade with the report it spans, the soonest report first.
            "reports": sorted(
                earn["reports"], key=lambda x: (str(x["date"] or "9999"), x["downside"] or 0.0)
            ),
            # The same trades by report date: what each day's announcements can take at once.
            "by_date": [
                {
                    "date": d,
                    "trades": by_report[d]["trades"],
                    "downside": round(by_report[d]["downside"], 2),
                    "downside_unknown": by_report[d]["downside_unknown"],
                }
                for d in sorted(by_report)
            ],
        },
    }


def bands(r: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    """Each band with the reading's place in it, stated here so no surface re-derives a band or
    decides "inside" on its own. `inside` is None where there is no figure to place."""
    delta = delta_band(r, cfg["delta"])
    lo_pct, hi_pct = float(cfg["theta"]["min_pct_nlv"]), float(cfg["theta"]["max_pct_nlv"])
    pct, bwd = r["theta_ex_front_pct_net_liq"], r["bwd"]
    spot, net_liq = r["benchmark_spot"], r["net_liq"]
    return {
        "delta": {
            "low": _round(delta[0]) if delta else None,
            "high": _round(delta[1]) if delta else None,
            "basis": delta_band_basis(r, cfg["delta"]),
            "value": bwd,
            "inside": (delta[0] <= bwd <= delta[1]) if delta and bwd is not None else None,
            # The same band and reading as multiples of the account (`leverage`).
            "leverage": r.get("leverage"),
            "leverage_low": leverage(delta[0], spot, net_liq) if delta else None,
            "leverage_high": leverage(delta[1], spot, net_liq) if delta else None,
        },
        "theta": {
            "low": lo_pct,
            "high": hi_pct,
            "value": pct,
            "inside": (lo_pct <= pct <= hi_pct) if pct is not None else None,
            # `value` leaves out legs `front_dte` days or less from expiry; `raw_value` is the whole book.
            "raw_value": r["theta_pct_net_liq"],
            "front_dte": r["front_dte"],
        },
        "buying_power": _bp_band(r, cfg["buying_power"]),
        "vol_expansion": _vol_band(r, cfg["vol_expansion"]),
        "dispersion": _dispersion_band(r, cfg["dispersion"]),
        "name_day": _name_day_band(r, cfg["name_day"]),
    }


def bp_cap(vix: float | None, steps: list[list[Any]]) -> float | None:
    """The buying-power ceiling for this VIX: the first step whose VIX bound it is under (a null
    bound catches the rest). None without a VIX -- a cap guessed for a missing VIX would be a claim."""
    if vix is None:
        return None
    for bound, cap in steps:
        if bound is None or vix < float(bound):
            return float(cap)
    return None


def bp_basis(account_type: dict[str, Any] | None) -> str:
    """'cash' when the snapshot says the account is a cash account or an IRA, else 'margin'.

    Unlike the candidates' per-unit basis (`candidates.account_basis`), an account of unknown kind is
    NOT read as cash here: the cash caps allow more buying power in use than the VIX table, so an
    account that cannot be placed keeps the stricter one."""
    kind = str((account_type or {}).get("margin_or_cash") or "").lower()
    name = str((account_type or {}).get("type_name") or "").lower()
    return "cash" if kind == "cash" or "ira" in name else "margin"


def secured(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """What a cash account holds as stock: each trade's short puts that no long put in the same trade
    covers, at their strikes, and the shares held at today's spot. `puts_collateral` is what those
    puts hold of buying power (strike less the premium taken), so the rest of the buying power used
    is what everything else holds.

    A trade's long puts cover its lowest short puts first, so the ones left secured are its highest
    strikes, the larger hold. A leg missing its strike, cost or spot is NAMED in `left_out`, never
    counted as zero."""
    puts = collateral = shares = 0.0
    left_out: list[str] = []
    for trade in trades:
        spot = _f(trade.get("spot"))
        legs = trade.get("legs") or []
        for leg in legs:
            if leg.get("right") is None and float(leg.get("quantity") or 0.0) > 0:
                if spot is None:
                    left_out.append(leg.get("label") or str(leg.get("symbol")))
                else:
                    shares += float(leg["quantity"]) * spot
        cover = sum(
            float(x["quantity"])
            for x in legs
            if x.get("right") == "P" and float(x.get("quantity") or 0.0) > 0
        )
        shorts = sorted(
            (x for x in legs if x.get("right") == "P" and float(x.get("quantity") or 0.0) < 0),
            key=lambda x: _f(x.get("strike")) or 0.0,
        )
        for leg in shorts:  # lowest strike first
            held = -float(leg["quantity"])
            taken = min(cover, held)
            cover -= taken
            n = held - taken
            if n <= 0:
                continue
            strike, cost = _f(leg.get("strike")), _f(leg.get("cost"))
            if strike is None or cost is None:
                left_out.append(leg.get("label") or str(leg.get("symbol")))
                continue
            puts += strike * MULTIPLIER * n
            # `cost` is the leg's signed open cash, negative for the premium the short took in.
            collateral += strike * MULTIPLIER * n + cost * n / held
    return {
        "puts": round(puts, 2),
        "puts_collateral": round(collateral, 2),
        "shares": round(shares, 2),
        "left_out": left_out,
    }


def _cash_on(r: dict[str, Any], cfg: dict[str, Any]) -> bool:
    cash = cfg.get("cash") or {}
    return r.get("bp_basis") == "cash" and bool(cash) and cash.get("enabled") is not False


def _bp_band(r: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    used = r.get("buying_power_used_pct")
    if _cash_on(r, cfg):
        cap = float(cfg["cash"]["max_pct_nlv"])
        return {
            "low": 0.0,
            "high": cap,
            "value": used,
            "vix": r.get("vix"),
            "inside": (used <= cap) if used is not None else None,
            "basis": "cash",
        }
    cap = bp_cap(r.get("vix"), cfg["vix_steps"])
    return {
        "low": 0.0,
        "high": cap,
        "value": used,
        "vix": r.get("vix"),
        "inside": (used <= cap) if cap is not None and used is not None else None,
        "basis": "vix",
    }


def cash_bands(
    r: dict[str, Any],
    cfg: dict[str, Any],
    trades: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    broker_greeks: dict[str, dict] | None,
    rate: float,
) -> dict[str, Any]:
    """A cash account's stock exposure, spread risk and stress bands, each None on margin (or with the
    cash caps off), where buying power is judged by the VIX table alone."""
    if not _cash_on(r, cfg):
        return {"stock_exposure": None, "spread_risk": None, "stress": None}
    cash = cfg["cash"]
    net_liq, used, sec = r.get("net_liq"), r.get("buying_power_used"), r.get("secured") or {}
    stock = float(sec.get("puts") or 0.0) + float(sec.get("shares") or 0.0)
    stock_pct = _round(stock / net_liq, 4) if net_liq else None
    hi_stock = float(cash["stock_exposure_pct_nlv"])
    spread = max(used - float(sec.get("puts_collateral") or 0.0), 0.0) if used is not None else None
    spread_pct = _round(spread / net_liq, 4) if spread is not None and net_liq else None
    hi_spread = float(cash["spread_risk_pct_nlv"])
    st = cash["stress"]
    move, shift, cap = float(st["move"]), float(st["iv_shift"]), float(st["max_loss_pct_nlv"])
    bench_spot = r.get("benchmark_spot")
    stress_pct = None
    test: dict[str, Any] = {"pnl": None}
    if bench_spot:
        test = stress_test(trades, rows, broker_greeks, bench_spot, rate, move, shift, net_liq)
        stress_pct = _round(test["pnl"] / net_liq, 4) if net_liq and test["pnl"] is not None else None
        test["after"] = [
            {**a, "inside": a["value"] >= -cap if a["value"] is not None else None} for a in test["after"]
        ]
    return {
        "stock_exposure": {
            "low": 0.0,
            "high": hi_stock,
            "value": stock_pct,
            "puts": sec.get("puts"),
            "shares": sec.get("shares"),
            "left_out": sec.get("left_out") or [],
            "inside": (stock_pct <= hi_stock) if stock_pct is not None else None,
        },
        "spread_risk": {
            "low": 0.0,
            "high": hi_spread,
            "value": spread_pct,
            "dollars": None if spread is None else round(spread, 2),
            "inside": (spread_pct <= hi_spread) if spread_pct is not None else None,
        },
        "stress": {
            "low": -cap,
            "high": None,
            "value": stress_pct,
            "move": move,
            "iv_shift": shift,
            # Signed, with the split by trade behind it (`stress_test`).
            **test,
            "left_out": [x["underlying"] for x in rows if x["beta"] is None and x["legs"]],
            "inside": (stress_pct >= -cap) if stress_pct is not None else None,
        },
    }


def _name_day_band(r: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    """The largest name's normal day against its line, as a share of net liq. A name with no price or
    no IV is named in `left_out`."""
    high = float(cfg["max_pct_nlv"])
    read = [u for u in r["underlyings"] if (u["normal_day"] or {}).get("pct_net_liq") is not None]
    top = max(read, key=lambda u: u["normal_day"]["pct_net_liq"], default=None)
    value = top["normal_day"]["pct_net_liq"] if top else None
    return {
        "low": 0.0,
        "high": high,
        "value": value,
        "underlying": top["underlying"] if top else None,
        "inside": (value <= high) if value is not None else None,
        "over": sorted(u["underlying"] for u in read if u["normal_day"]["pct_net_liq"] > high),
        "left_out": sorted(u["underlying"] for u in r["underlyings"] if u["normal_day"] is None),
    }


def _dispersion_band(r: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    """The dispersion loss against its cap, both as signed shares of net liq: a gain is inside."""
    cap = -float(cfg["max_loss_pct_nlv"])
    value = (r.get("dispersion") or {}).get("pct_net_liq")
    return {"low": cap, "high": None, "value": value, "inside": (value >= cap) if value is not None else None}


def _vol_band(r: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    """The vol-expansion loss against its cap, both as signed shares of net liq: a gain is inside."""
    cap = -float(cfg["max_loss_pct_nlv"])
    value = (r.get("vol_expansion") or {}).get("pct_net_liq")
    return {"low": cap, "high": None, "value": value, "inside": (value >= cap) if value is not None else None}


def _breakeven(theta: float, gamma: float | None, bench_spot: float | None) -> dict[str, Any] | None:
    """The benchmark move that wipes out a day's theta (short gamma), or that a day's theta needs
    (long gamma). None when theta and gamma do not oppose each other."""
    if gamma is None or not bench_spot or gamma == 0 or theta == 0 or (theta > 0) == (gamma > 0):
        return None
    points = math.sqrt(2.0 * abs(theta) / abs(gamma))
    return {
        "kind": "short_gamma" if gamma < 0 else "long_gamma",
        "points": round(points, 2),
        "pct": round(points / bench_spot, 5),
    }


def _stress(
    rows: list[dict[str, Any]],
    bench_spot: float | None,
    rate: float,
    shocks: list[float],
    net_liq: float | None,
) -> list[dict[str, Any]]:
    out = []
    for shock in shocks:
        total, left_out = book_pnl(rows, bench_spot, rate, shock)
        out.append(
            {
                "shock": shock,
                "pnl": round(total, 2),
                "pct_net_liq": round(total / net_liq, 4) if net_liq else None,
                "left_out": left_out,
            }
        )
    return out


def _vol_expansion(
    rows: list[dict[str, Any]],
    bench_spot: float | None,
    rate: float,
    cfg: dict[str, Any],
    net_liq: float | None,
) -> dict[str, Any]:
    move, shift = float(cfg["move"]), float(cfg["iv_shift"])
    total, left_out = book_pnl(rows, bench_spot, rate, move, shift, 0.0, True)
    return {
        "move": move,
        "iv_shift": shift,
        "pnl": round(total, 2),
        "pct_net_liq": round(total / net_liq, 4) if net_liq else None,
        "left_out": left_out,
    }


def leverage(bwd: float | None, bench_spot: float | None, net_liq: float | None) -> float | None:
    """Beta-weighted delta as a multiple of the account: the benchmark shares it holds against the
    benchmark shares net liq would buy (bwd x benchmark spot / net liq). 1.0 moves like an account
    all in the benchmark; signed, so a short book reads negative. None without all three."""
    if bwd is None or not bench_spot or not net_liq:
        return None
    return round(bwd * bench_spot / net_liq, 3)


def dispersion(
    rows: list[dict[str, Any]],
    rate: float,
    cfg: dict[str, Any],
    net_liq: float | None,
) -> dict[str, Any]:
    """Every name moved against its own position at once, each by `sigmas` of its own implied move
    over `horizon_days` (calendar days, theta's footing), IV and time held still.

    The stress line and the vol expansion move every name by beta x one benchmark move, which is
    perfect correlation: a bullish trade on one name and a bearish one on another cancel there and
    can never lose together. Here each name takes whichever way (up or down) costs it more, so a
    book hedged across names reads what it loses when the names stop moving together. A name gaining
    both ways (long gamma) keeps its smaller gain. No beta is needed, so a name without one is read.

    The move is the name's own `iv_index` (the snapshot's market metrics), else the mean IV of its
    option legs (`iv_source: "legs"`); a name with neither, or no spot, is NAMED in `left_out`."""
    sigmas, days = float(cfg["sigmas"]), float(cfg["horizon_days"])
    names: list[dict[str, Any]] = []
    left_out: list[str] = []
    for r in rows:
        if not r["legs"]:
            continue
        iv, source = _name_iv(r)
        if not iv or not r["spot"]:
            left_out.append(r["underlying"])
            continue
        move = sigmas * iv * math.sqrt(days / 365.0)
        up = name_pnl(r, r["spot"] * (1.0 + move), rate)
        down = name_pnl(r, r["spot"] * (1.0 - move), rate)
        names.append(
            {
                "underlying": r["underlying"],
                "iv": round(iv, 4),
                "iv_source": source,
                "move_pct": round(move, 4),
                "side": "up" if up < down else "down",
                "pnl": round(min(up, down), 2),
            }
        )
    names.sort(key=lambda n: n["pnl"])
    total = sum(n["pnl"] for n in names)
    return {
        "sigmas": sigmas,
        "horizon_days": days,
        "pnl": round(total, 2),
        "pct_net_liq": round(total / net_liq, 4) if net_liq else None,
        "names": names,
        "left_out": left_out,
    }


# --------------------------------------------------------------------------- guidance
def _fire(rule: str, evidence: Any, reason: str, drivers: list[dict[str, Any]] | None = None) -> dict:
    return {
        "rule": rule,
        "action": REVIEW,
        "evidence": evidence,
        "reason": reason,
        "drivers": drivers or [],
    }


def _apart(value: float, bound: float, places: int, kind: str) -> tuple[str, str]:
    """`value` and the `bound` it breached, formatted (`kind` is "%" or "f", sign included where the
    caller's spec wants one) with as many places past `places` as it takes for the two to read
    differently. A theta of 0.304% above a 0.30% ceiling once read "0.30% ... above the 0.30%"."""
    sign = "+" if kind.startswith("+") else ""
    spec = kind.lstrip("+")
    for p in range(places, places + 5):
        a, b = format(value, f"{sign}.{p}{spec}"), format(bound, f"{sign}.{p}{spec}")
        if a != b:
            return a, b
    return a, b


def delta_band(reading_: dict[str, Any], cfg: dict[str, Any]) -> tuple[float, float] | None:
    """(low, high) BWD band in benchmark shares; `delta_band_basis` says which band it is."""
    band = _delta_band(reading_, cfg)
    return band[:2] if band else None


def delta_band_basis(reading_: dict[str, Any], cfg: dict[str, Any]) -> str | None:
    band = _delta_band(reading_, cfg)
    return band[2] if band else None


def _delta_band(reading_: dict[str, Any], cfg: dict[str, Any]) -> tuple[float, float, str] | None:
    """(low, high, basis). Scaled by theta while the book collects it, and never narrower than the
    net-liq band (the BWD whose 1% move costs `fallback_pct_nlv_per_1pct` of net liq), which is also
    the band when there is no theta to scale by: a band of zero width would fire on every share, and
    before the floor a book collecting $1.63 a day got a band eight times narrower than one
    collecting nothing. The theta is the theta band's (without the legs about to expire), so a leg
    expiring tomorrow cannot widen it: on 2026-10-20 one did, to -106 to +160 shares."""
    theta = reading_.get("theta_ex_front")
    if theta is None:  # a reading from before the split
        theta = reading_["theta"]
    net_liq, spot = reading_["net_liq"], reading_["benchmark_spot"]
    by_theta = (
        (-float(cfg["short_per_theta"]) * theta, float(cfg["long_per_theta"]) * theta, "theta")
        if theta is not None and theta > 0
        else None
    )
    by_net_liq = None
    if net_liq and spot:
        half = float(cfg["fallback_pct_nlv_per_1pct"]) * net_liq / (spot * 0.01)
        by_net_liq = (-half, half, "net_liq")
    if by_theta and by_net_liq:
        # The wider of the two, whole: halves from different bands would lean neither way they mean.
        return by_theta if by_theta[1] - by_theta[0] >= by_net_liq[1] - by_net_liq[0] else by_net_liq
    return by_theta or by_net_liq


def guidance(r: dict[str, Any], rules: dict[str, Any]) -> list[dict[str, Any]]:
    cfg = rules["portfolio"]
    if cfg.get("enabled") is False:
        return []
    fired = []

    def off(rule_id: str, underlying: str = "") -> bool:
        return _rules.disabled(rules, underlying, rule_id)

    partial = "" if r["complete"] else " (partial: some legs or betas are missing)"
    pct = r["theta_ex_front_pct_net_liq"]
    tc = cfg["theta"]
    if not off("portfolio.theta") and pct is not None:
        lo, hi = float(tc["min_pct_nlv"]), float(tc["max_pct_nlv"])
        # Which theta the band read, stated with the whole book's when the expiring legs moved it.
        stated = f"theta ${r['theta_ex_front']:,.2f}/day"
        if round(r["theta_ex_front"], 2) != round(r["theta"], 2):
            stated += (
                f" without the legs {r['front_dte']} days or less from expiry (${r['theta']:,.2f} with them)"
            )
        if pct > hi:
            # Drivers carry the theta the band read, under the `theta` figure every surface knows.
            drivers = [
                {"underlying": d["underlying"], "theta": d["theta_ex_front"]}
                for d in _drivers(r, "theta_ex_front", 1.0)
            ]
            shown, bound = _apart(pct, hi, 2, "%")
            fired.append(
                _fire(
                    "portfolio.theta",
                    tc["evidence"],
                    f"{stated} is {shown} of net liq, above the {bound} ceiling: "
                    f"the book is selling more gamma than the band allows{partial}",
                    drivers,
                )
            )
        elif pct < lo:
            shown, bound = _apart(pct, lo, 2, "%")
            fired.append(
                _fire(
                    "portfolio.theta",
                    tc["evidence"],
                    f"{stated} is {shown} of net liq, under the {bound} floor{partial}",
                )
            )

    dc = cfg["delta"]
    band = delta_band(r, dc)
    if not off("portfolio.delta") and r["bwd"] is not None and band:
        lo, hi = band
        if not lo <= r["bwd"] <= hi:
            side = 1.0 if r["bwd"] > hi else -1.0
            shown, _ = _apart(r["bwd"], hi if side > 0 else lo, 1, "+f")
            places = len(shown.partition(".")[2])
            lev = f", {r['leverage']:+.2f}x the account" if r.get("leverage") is not None else ""
            fired.append(
                _fire(
                    "portfolio.delta",
                    dc["evidence"],
                    f"beta-weighted delta {shown} {r['benchmark']} shares "
                    f"(${r['bwd_dollars_per_1pct']:+,.0f} per 1% move{lev}) is outside "
                    f"{lo:+.{places}f} to {hi:+.{places}f}"
                    f"{partial}",
                    _drivers(r, "bwd", side),
                )
            )

    bc = cfg["breakeven"]
    be, expected = r["breakeven"], r["expected_move_pct"]
    if not off("portfolio.breakeven") and be and be["kind"] == "short_gamma" and expected:
        need = float(bc["min_multiple_of_expected_move"]) * expected
        if be["pct"] < need:
            shown, bound = _apart(be["pct"], expected, 2, "%")
            fired.append(
                _fire(
                    "portfolio.breakeven",
                    bc["evidence"],
                    f"a {shown} {r['benchmark']} move wipes out a day's theta, under the "
                    f"{bound} move its implied volatility expects{partial}",
                )
            )

    all_bands = r.get("bands") or {}
    bp = all_bands.get("buying_power") or {}
    if not off("portfolio.buying_power") and bp.get("basis") == "cash":
        over = []
        if bp.get("inside") is False:
            shown, bound = _apart(bp["value"], bp["high"], 0, "%")
            over.append(
                f"buying power used is {shown} of net liq, over the {bound} a cash account keeps in use: "
                f"the rest is held free to sell after a volatility spike"
            )
        se = all_bands.get("stock_exposure") or {}
        if se.get("inside") is False:
            shown, bound = _apart(se["value"], se["high"], 0, "%")
            over.append(
                f"short puts at their strikes (${se['puts']:,.0f}) and shares (${se['shares']:,.0f}) are "
                f"{shown} of net liq in stock, over {bound}: on the way down the account moves like that "
                f"much stock"
            )
        sr = all_bands.get("spread_risk") or {}
        if sr.get("inside") is False:
            shown, bound = _apart(sr["value"], sr["high"], 0, "%")
            over.append(
                f"spreads and the other trades hold ${sr['dollars']:,.0f}, {shown} of net liq and the most "
                f"they can lose, over {bound}"
            )
        if over:
            fired.append(
                _fire("portfolio.buying_power", cfg["buying_power"]["cash"]["evidence"], "; ".join(over))
            )
    elif not off("portfolio.buying_power") and bp.get("inside") is False:
        shown, bound = _apart(bp["value"], bp["high"], 0, "%")
        fired.append(
            _fire(
                "portfolio.buying_power",
                cfg["buying_power"]["evidence"],
                f"buying power used is {shown} of net liq, over the {bound} the VIX at "
                f"{bp['vix']:.1f} allows: less room to adjust, and more to lose if the market gaps",
            )
        )

    sb = all_bands.get("stress") or {}
    if not off("portfolio.stress") and sb.get("inside") is False:
        shown, bound = _apart(-sb["value"], -sb["low"], 0, "%")
        some = [f"{', '.join(sb['not_priced'])} not priced"] if sb["not_priced"] else []
        if sb["estimated"] < 0:
            some.append(f"${-sb['estimated']:,.0f} of it estimated")
        elif sb["estimated"]:
            some.append(f"after an estimated gain of ${sb['estimated']:,.0f}")
        short = f" ({'; '.join(some)})" if some else ""
        fired.append(
            _fire(
                "portfolio.stress",
                cfg["buying_power"]["cash"]["stress"]["evidence"],
                f"{r['benchmark']} {sb['move']:+.0%} with IV up {sb['iv_shift'] * 100:.0f} points would lose "
                f"${-sb['pnl']:,.0f}, {shown} of net liq, over the {bound} cap{short}",
                _drivers(r, "bwd", 1.0),
            )
        )

    vb = (r.get("bands") or {}).get("vol_expansion") or {}
    if not off("portfolio.vol_expansion") and vb.get("inside") is False:
        x = r["vol_expansion"]
        shown, bound = _apart(-vb["value"], -vb["low"], 0, "%")
        short = " (partial: some names have no beta)" if x["left_out"] else partial
        fired.append(
            _fire(
                "portfolio.vol_expansion",
                cfg["vol_expansion"]["evidence"],
                f"{r['benchmark']} {x['move']:+.0%} with IV up {x['iv_shift'] * 100:.0f} points would lose "
                f"${-x['pnl']:,.0f}, {shown} of net liq, over the {bound} cap: the book is short the vol "
                f"a spike brings{short}",
                _drivers(r, "vega_30", -1.0),
            )
        )

    db = (r.get("bands") or {}).get("dispersion") or {}
    if not off("portfolio.dispersion") and db.get("inside") is False:
        x = r["dispersion"]
        shown, bound = _apart(-db["value"], -db["low"], 0, "%")
        short = f" (partial: {', '.join(x['left_out'])} not read)" if x["left_out"] else partial
        sig = f"{x['sigmas']:g}"
        days = "one day" if x["horizon_days"] == 1 else f"{x['horizon_days']:g} days"
        losers = [n for n in x["names"] if n["pnl"] < 0]
        # Only a book whose losers lose on opposite sides is hedged across names; one leaning one way
        # is just each name's own move, larger than beta x SPY's on a high-vol name.
        why = (
            "trades on different names stop hedging each other when the names stop moving together"
            if len({n["side"] for n in losers}) > 1
            else "every losing name leans one way, each moved by its own volatility rather than by beta"
        )
        fired.append(
            _fire(
                "portfolio.dispersion",
                cfg["dispersion"]["evidence"],
                f"every name moved {sig} sigma of its own implied move over {days} against its position at "
                f"once would lose ${-x['pnl']:,.0f}, {shown} of net liq, over the {bound} cap: {why}{short}",
                [{"underlying": n["underlying"], "pnl": n["pnl"]} for n in losers],
            )
        )

    nd = cfg["name_day"]
    if not off("portfolio.name_day"):
        line = float(nd["max_pct_nlv"])
        over_line = [
            u
            for u in r["underlyings"]
            if not off("portfolio.name_day", u["underlying"])
            and ((u["normal_day"] or {}).get("pct_net_liq") or 0.0) > line
        ]
        over_line.sort(key=lambda u: -u["normal_day"]["dollars"])
        if over_line:
            named = []
            for u in over_line:
                n = u["normal_day"]
                shown, bound = _apart(n["pct_net_liq"], line, 1, "%")
                part = ", read in part" if n["partial"] else ""
                named.append(f"{u['underlying']} ${n['dollars']:,.0f} ({shown} against {bound}{part})")
            fired.append(
                _fire(
                    "portfolio.name_day",
                    nd["evidence"],
                    f"on a normal day for the name, its delta alone moves the account more than the line "
                    f"for one name: {', '.join(named)} of net liq",
                    [{"underlying": u["underlying"], "pnl": -u["normal_day"]["dollars"]} for u in over_line],
                )
            )

    cc = cfg["concentration"]
    if not off("portfolio.concentration"):
        cap = float(cc["max_share"])
        heavy = [
            u
            for u in r["underlyings"]
            if not off("portfolio.concentration", u["underlying"])
            and max(u["theta_share"] or 0.0, u["bwd_share"] or 0.0) > cap
        ]
        if heavy:
            names = ", ".join(
                f"{u['underlying']} ({max(u['theta_share'] or 0.0, u['bwd_share'] or 0.0):.0%})"
                for u in heavy
            )
            fired.append(
                _fire(
                    "portfolio.concentration",
                    cc["evidence"],
                    f"over {cap:.0%} of the book's theta (without the legs about to expire, as the band "
                    f"reads it) or beta-weighted delta in one name: {names}",
                    [
                        {
                            "underlying": u["underlying"],
                            "theta_share": u["theta_share"],
                            "bwd_share": u["bwd_share"],
                        }
                        for u in heavy
                    ],
                )
            )

    net_liq = r.get("net_liq")
    lad = r.get("ladder") or {}
    ec = cfg.get("earnings_exposure") or {}
    earn = lad.get("earnings") or {}
    if ec and not off("portfolio.earnings_exposure") and net_liq and earn.get("trades"):
        cap = float(ec["max_pct_nlv"])
        share = abs(float(earn.get("downside") or 0.0)) / net_liq
        if share > cap:
            days = ", ".join(
                f"{d['date']} ${abs(d['downside']):,.0f} ({', '.join(d['trades'])})"
                for d in earn.get("by_date") or []
            )
            fired.append(
                _fire(
                    "portfolio.earnings_exposure",
                    ec["evidence"],
                    f"{len(earn['trades'])} trades span an earnings report before their short expires "
                    f"and can still lose ${abs(earn['downside']):,.0f}, {share:.0%} of net liq, "
                    f"over {cap:.0%}: {days}",
                )
            )
    xc = cfg.get("expiry_concentration") or {}
    if xc and not off("portfolio.expiry_concentration") and net_liq:
        cap = float(xc["max_pct_nlv"])
        for e in lad.get("expiries") or []:
            share = abs(float(e.get("downside") or 0.0)) / net_liq
            if share > cap:
                fired.append(
                    _fire(
                        "portfolio.expiry_concentration",
                        xc["evidence"],
                        f"{len(e['trades'])} trades expiring {e['expiration']} can still lose "
                        f"${abs(e['downside']):,.0f}, {share:.0%} of net liq, over {cap:.0%}: "
                        f"{', '.join(e['trades'])}",
                    )
                )
    return fired


def expiry_over(r: dict[str, Any], rules: dict[str, Any], expiration: str | None) -> bool:
    """Whether the book's trades expiring on `expiration` already hold more downside than
    `portfolio.expiry_concentration` allows: a new candidate there waits (candidates.size)."""
    xc = (rules.get("portfolio") or {}).get("expiry_concentration") or {}
    net_liq = r.get("net_liq")
    if not xc or xc.get("enabled") is False or not net_liq or not expiration:
        return False
    for e in (r.get("ladder") or {}).get("expiries") or []:
        if e.get("expiration") == expiration:
            return abs(float(e.get("downside") or 0.0)) / net_liq > float(xc["max_pct_nlv"])
    return False


def _drivers(r: dict[str, Any], key: str, side: float, limit: int = 5) -> list[dict[str, Any]]:
    """The underlyings pushing `key` toward `side`, largest first."""
    pushing = [u for u in r["underlyings"] if u[key] is not None and u[key] * side > 0]
    pushing.sort(key=lambda u: -abs(u[key]))
    return [{"underlying": u["underlying"], key: u[key]} for u in pushing[:limit]]
