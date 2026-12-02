"""The daily market files: Cboe's index histories, Treasury's yield curve, and the release calendars.

Fetched by `scripts/fetch_market_files.py` (outside every package, the same fence as the narratives:
this package stays network-free) into `~/.cherrypick/data/market-files/`, and read here read-only.
The parsers live in this module and the fetcher imports them, so a file is validated on arrival by
the same code that will read it -- a file the pack could not parse is never written over a good one.

Every reader answers "as of the session before `session`": the pack is built pre-open, and a value
dated on the session itself would be a close that has not happened. A file that is missing, stale
or unparseable yields `None`, never a guess.
"""

from __future__ import annotations

import csv
import io
import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from cherrypick.core import events as _events
from cherrypick.core import home as _home
from cherrypick.core import treasury as _treasury

ET = ZoneInfo("America/New_York")

# Cboe index histories, one CSV each. SKEW and VVIX carry one value column; VIX, VIX3M and VXN carry
# OHLC. VIX3M is not read by the pack: it is here so the routine fetch keeps the copy
# `scripts/contango_replay.py` reads (2026-10-05), rather than that script fetching its own.
#: The vol indexes `core.volindex` reads for SPX/SPY (VIX), NDX/QQQ (VXN), IWM (RVX), GLD (GVZ), SLV
#: (VXSLV) and USO (OVX), beside the term-structure and skew indexes.
CBOE_INDEXES = ("SKEW", "VIX", "VIX1D", "VIX3M", "VVIX", "VXN", "RVX", "GVZ", "VXSLV", "OVX")
CBOE_URL = "https://cdn.cboe.com/api/global/us_indices/daily_prices/{symbol}_History.csv"

# Treasury's daily par yield curve, one static CSV per calendar year, the current year's carrying
# the newest session. Posted by about 18:00 ET. The archive holds 2024 on; earlier years are on disk.
TREASURY_URL = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rate-archives/par-yield-curve-rates-{year}.csv"
)
# The tenors the pack reports, by Treasury's own column names: `cherrypick.core.treasury`'s, since
# the fair-value build reads the same file for its risk-free rate (2026-10-28).
TENORS = _treasury.TENORS

# BEA's release schedule, keyless: GDP, Personal Income and Outlays (PCE), trade, and others.
BEA_URL = "https://apps.bea.gov/API/signup/release_dates.json"


def store_dir() -> Path:
    return _home.data_dir("market-files")


def cboe_path(symbol: str) -> Path:
    return store_dir() / "cboe" / f"{symbol}.csv"


# The Treasury file's path, parser and reader are `cherrypick.core.treasury`'s (2026-10-28); kept
# under their old names here for the fetcher and the pack.
treasury_path = _treasury.path


def risk_reversal_path() -> Path:
    return store_dir() / "cboe" / "spx_rr_25d_30d.json"


def bea_path() -> Path:
    return _events.bea_path(store_dir() / "calendar")


def fred_releases_path() -> Path:
    return _events.fred_path(store_dir() / "calendar")


# --------------------------------------------------------------------------- parsers (pure)


def _us_date(text: str) -> date | None:
    try:
        return datetime.strptime(text.strip(), "%m/%d/%Y").date()
    except ValueError:
        return None


def parse_cboe(text: str) -> list[tuple[date, float]]:
    """[(session, close)] oldest first. A one-value file (SKEW, VVIX) is that value; an OHLC file
    (VIX, VXN) is its CLOSE. Rows that don't parse, and zero closes, are dropped rather than kept as
    readings -- SKEW's stream backfill once returned a zero among five rows."""
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    if not rows or not rows[0] or rows[0][0].strip().upper() != "DATE":
        return []
    header = [h.strip().upper() for h in rows[0]]
    col = header.index("CLOSE") if "CLOSE" in header else 1
    out = []
    for row in rows[1:]:
        if len(row) <= col:
            continue
        day = _us_date(row[0])
        try:
            value = float(row[col])
        except ValueError:
            continue
        if day and value > 0:
            out.append((day, value))
    out.sort()
    return out


parse_treasury = _treasury.parse


# The BEA release-dates parser is `cherrypick.core.events.parse_bea` (2026-10-02): flies tags every
# entry with the day's releases from the same file, and one file deserves one parser.
parse_bea = _events.parse_bea


def history_problems(old: list, new: list) -> list[str]:
    """Why a freshly fetched history must not replace the one on disk; empty means it may. A
    download that parses to less than the file already holds, or ends earlier, is a truncated or
    wrong file, not a newer one."""
    if not new:
        return ["the new file parses to no rows"]
    problems = []
    if old and len(new) < len(old):
        problems.append(f"the new file has {len(new)} rows, fewer than the {len(old)} on disk")
    if old and new[-1][0] < old[-1][0]:
        problems.append(f"the new file ends {new[-1][0]}, before the {old[-1][0]} on disk")
    return problems


RR_TARGET_DTE = 30
RR_DELTA = 0.25
# Where a row's IVs and deltas came from. Rows up to 2026-11-18 say `cboe_delayed_spx_chain`: Cboe's
# delayed chain, which moved behind a host that refuses scripts on 2026-11-19. The two sources'
# IV models were never read on the same session, so a step across that date may be the source.
RR_SOURCE = "broker_dxlink_greeks"


def rr_expirations(session: date, expirations: list[date], target_dte: int = RR_TARGET_DTE) -> list[date]:
    """The expirations a constant-maturity reading at `target_dte` calendar days from `session`
    needs: the last one at or before it and the first at or after it (one, when an expiration falls
    on the day). Empty when either side is missing; the reading is then not taken, never
    extrapolated."""
    later = sorted(e for e in set(expirations) if e > session)
    below = [e for e in later if (e - session).days <= target_dte]
    above = [e for e in later if (e - session).days >= target_dte]
    if not below or not above:
        return []
    return list(dict.fromkeys((below[-1], above[0])))


def _wing_iv(options: list[dict], target: float) -> float | None:
    """IV at `target` delta, interpolated linearly in delta between the two out-of-the-money strikes
    that bracket it. Only two-sided quotes with a positive IV count; no bracket is None, never an
    extrapolation."""
    pts = sorted(
        (o["delta"], o["iv"])
        for o in options
        if all(isinstance(o.get(k), (int, float)) for k in ("iv", "delta", "bid", "ask"))
        and o["iv"] > 0
        and o["bid"] > 0
        and o["ask"] >= o["bid"]
        and abs(o["delta"]) < 0.5
    )
    for (d0, v0), (d1, v1) in zip(pts, pts[1:], strict=False):
        if d0 <= target <= d1 and d1 > d0:
            return v0 + (v1 - v0) * (target - d0) / (d1 - d0)
    return None


def risk_reversal(
    session: date, spot: float, options: list[dict], target_dte: int = RR_TARGET_DTE
) -> dict | None:
    """The constant-maturity 25-delta risk reversal of the SPX chain at `session`'s close: the
    25-delta call's IV minus the 25-delta put's, in vol points, at `target_dte` calendar days.
    Negative is the normal SPX state (puts cost more). It is a near-the-money skew measure, not
    Cboe's SKEW index (a tail measure), and is never shown under that name.

    `options` are PM-settled SPXW options, each `{"expiration": date, "right": "C" | "P", "iv",
    "delta", "bid", "ask"}` (a missing value is None). Each wing is interpolated in delta within an
    expiration; the two expirations bracketing the target (`rr_expirations`) are then interpolated
    in total variance (sigma^2 * t, linear in t), the standard way to put a smile on a constant
    maturity. None when no pair of expirations brackets the target or a wing has no bracket."""
    by_exp: dict[date, dict[str, list[dict]]] = {}
    for o in options:
        if o.get("right") in ("C", "P") and isinstance(o.get("expiration"), date):
            by_exp.setdefault(o["expiration"], {"C": [], "P": []})[o["right"]].append(o)
    wings = []
    for exp in sorted(by_exp):
        dte = (exp - session).days
        if dte <= 0:
            continue
        call = _wing_iv(by_exp[exp]["C"], RR_DELTA)
        put = _wing_iv(by_exp[exp]["P"], -RR_DELTA)
        if call is not None and put is not None:
            wings.append((dte, exp, call, put))
    below = [w for w in wings if w[0] <= target_dte]
    above = [w for w in wings if w[0] >= target_dte]
    if not below or not above:
        return None
    lo, hi = below[-1], above[0]

    def at_target(i: int) -> float:
        if hi[0] == lo[0]:
            return lo[i]
        w_lo, w_hi = lo[i] ** 2 * lo[0], hi[i] ** 2 * hi[0]
        w = w_lo + (w_hi - w_lo) * (target_dte - lo[0]) / (hi[0] - lo[0])
        return math.sqrt(max(w, 0.0) / target_dte)

    call_iv, put_iv = at_target(2), at_target(3)
    return {
        "session": session.isoformat(),
        "spot": spot,
        "target_dte": target_dte,
        "call_25d_iv_pct": round(call_iv * 100, 2),
        "put_25d_iv_pct": round(put_iv * 100, 2),
        "rr_vol_pts": round((call_iv - put_iv) * 100, 2),
        "expirations": [{"expiration": w[1].isoformat(), "dte": w[0]} for w in dict.fromkeys((lo, hi))],
        "source": RR_SOURCE,
    }


# --------------------------------------------------------------------------- readers


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def cboe_series(symbol: str, session: str) -> list[tuple[date, float]]:
    """Cboe's closes for `symbol` strictly before `session`, oldest first."""
    text = _read(cboe_path(symbol))
    day = date.fromisoformat(session)
    return [row for row in parse_cboe(text) if row[0] < day] if text else []


treasury_curve = _treasury.curves_before


def risk_reversal_before(session: str) -> dict | None:
    """The stored risk reversal for the last session before `session`, or None."""
    try:
        rows = json.loads(_read(risk_reversal_path()) or "{}")
    except ValueError:
        return None
    days = sorted(d for d in rows if d < session)
    return rows[days[-1]] if days else None


def earnings_week_path() -> Path:
    """Written by scripts/fetch_earnings_moves.py; read-only here."""
    return _home.data_dir("market-report") / "earnings" / "week.json"


def earnings_week(session: str, days: int = 7) -> dict:
    """Announcements from the session through `days` calendar days on, each with its implied move,
    from the file the evening fetch writes. `as_of` is when the straddles were priced -- the prior
    session's close for a morning pack -- and a file older than the session before is refused
    rather than shown as this week's."""
    raw = _read(earnings_week_path())
    if not raw:
        return {"rows": [], "as_of": None, "reason": "no_earnings_file"}
    try:
        doc = json.loads(raw)
    except ValueError:
        return {"rows": [], "as_of": None, "reason": "unreadable_earnings_file"}
    start = date.fromisoformat(session)
    generated = str(doc.get("generated_at") or "")[:10]
    if not generated or (start - date.fromisoformat(generated)).days > 4:
        return {"rows": [], "as_of": generated or None, "reason": "stale_earnings_file"}
    end = start + timedelta(days=days)
    rows = [r for r in doc.get("rows") or [] if start.isoformat() <= str(r.get("date")) <= end.isoformat()]
    rows.sort(key=lambda r: (r["date"], r.get("when") != "Before market open", r["symbol"]))
    return {"rows": rows, "as_of": doc.get("generated_at"), "reason": None}


def releases(session: str, days: int = 7) -> list[dict]:
    """Scheduled releases from the session's date through `days` calendar days after it, oldest
    first, each with its ET date and time. BEA always; FRED's (CPI, jobs, PPI and more) when a
    FRED key has let the fetcher store them."""
    start = date.fromisoformat(session)
    end = start + timedelta(days=days)
    rows = parse_bea(_read(bea_path()) or "")
    fred = _read(fred_releases_path())
    if fred:
        try:
            rows += [r for r in json.loads(fred).get("releases", []) if isinstance(r, dict)]
        except ValueError:
            pass
    out = []
    for r in rows:
        try:
            at = datetime.fromisoformat(str(r["at"]))
        except (KeyError, ValueError):
            continue
        et = at.astimezone(ET) if at.tzinfo else at
        if start <= et.date() <= end:
            out.append(
                {
                    "name": r.get("name"),
                    "date": et.date().isoformat(),
                    "time_et": et.strftime("%H:%M") if at.tzinfo else None,
                    "source": r.get("source"),
                    "today": et.date() == start,
                }
            )
    out.sort(key=lambda r: (r["date"], r["time_et"] or "", r["name"] or ""))
    return out


# --------------------------------------------------------------------------- arithmetic (pure)


def realized_vol(closes: list[float], sessions: int = 10) -> float | None:
    """Annualized close-to-close volatility over the last `sessions` returns, in percent: the
    standard deviation of log returns (sample, n-1) times the square root of 252. Needs
    `sessions + 1` closes; fewer is None."""
    if len(closes) < sessions + 1 or any(c <= 0 for c in closes[-(sessions + 1) :]):
        return None
    tail = closes[-(sessions + 1) :]
    rets = [math.log(b / a) for a, b in zip(tail, tail[1:], strict=False)]
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(var) * math.sqrt(252) * 100.0


def weekly_expected_move_pct(vix: float) -> float:
    """VIX is a 30-day implied vol in annual percent; one week is 1/52 of a year, so the one-sigma
    weekly move is VIX / sqrt(52), in percent."""
    return vix / math.sqrt(52)
