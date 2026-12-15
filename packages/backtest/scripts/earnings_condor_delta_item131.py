"""Item 131: the earnings iron condor with its short strikes at the expected move or at a fixed delta, no
stop and no PEAD gate, from 2020.

The declaration is research/edge-hypotheses-plan.md section 131; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

- `plan`: write the chain-path requests this study needs (`{results}/path_requests.json`): one path per
  report, the front weekly from the entry session through its expiry. The reports come from Dolt's
  `earnings_calendar`, read as item 31 reads it (its functions imported, not copied).
- `study`: one run over the whole history, judged by the declared RULE (the study kit's three bars,
  Holm across the four arms), then the declared halves (`HALVES`), written to
  `{results}/results.json` as the kit's verdict block.

Per report, every arm is built from the same entry-session chain, so the arms are paired by event:

- *Spot and the expected move:* the chain's parity forward, and 0.85 times the at-the-money straddle's
  mid (the module's definition, item 31's).
- *Admitted* when the front expiry is at most `MAX_FRONT_DAYS` calendar days from entry and the expected
  move is at least `MIN_EM_PCT` of spot. An event that fails is skipped for every arm, counted.
- *Shorts:* `em` takes the listed strikes nearest spot plus and minus the expected move; each delta arm
  the OTM call and put whose delta is nearest its target (`Chain.nearest`, each strike's delta from its
  own implied volatility, so the skew is in it).
- *Wings:* the strangle's mid credit times the IV/RV band's multiple (`WING`), the longs at the listed
  strikes nearest each short plus and minus that width and strictly beyond it. The ratio is Dolt's
  `volatility_history` before the entry session (item 31's `MarketData.iv_rv`).
- *Fills:* mid less the suite's slippage (`fees.slippage_dollars`) at entry and exit, core's fees,
  and the settlement fee on legs that finish in the money.
- *Exit:* each later session's close marked at mid; the first at or under `TAKE_PROFIT` of the credit
  closes there. Otherwise it settles at intrinsic against the expiry session's parity forward.
"""

from __future__ import annotations

import importlib.util
import sqlite3
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import bs, fees, progress, robustness
from cherrypick.core import calendar as cal

from cherrypick.backtest.study import chainsource, cli, common
from cherrypick.backtest.study import checks as ck

_spec = importlib.util.spec_from_file_location(
    "earnings_item31", Path(__file__).resolve().parent / "earnings_item31.py"
)
item31 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(item31)

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = (
    {"on": "2026-12-11", "what": "the calendar is read through this study's last report: item 31's query "
     "capped it at item 31's own end, 2026-07-14, and dropped every later report", "why": "a one-name "
     "smoke (NVDA) planned no report after May 2026 though Dolt lists two", "decided": "user",
     "before_read": False},
)  # fmt: skip

#: The pass rule as data, fixed by the declaration before any run. No design part: the earnings
#: calendar starts in 2020, so the run is read once, whole.
RULE = {
    "t_bar": 2.0,
    "min_n": 150,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 131},
    "delta": True,
    "splits": [],
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
}

#: Also required for a pass, beside RULE: each arm's mean net over buying power above zero in both
#: time-halves (cut at `date`) and both name-halves (`robustness.name_half`).
HALVES = {"date": "2023-07-01"}

#: The research-queue chain, queued with `run.py queue-chain --script <this file>`.
CHAIN = (
    {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/path_requests.json"},
    {
        "step": "fetch-sample",
        "kind": "fetch-chain-paths",
        "task_args": {"requests": "{results}/path_requests.json", "limit": 20},
    },
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {
        "step": "fetch-chains",
        "kind": "fetch-chain-paths",
        "task_args": {"requests": "{results}/path_requests.json"},
    },
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)

#: The reports read: item 31's first calendar row, through the last report whose front weekly has
#: expired by the declaration (2026-12-11).
FIRST_REPORT = date(2020, 1, 22)
LAST_REPORT = date(2026, 12, 4)

#: Item 31's 141 names (its event list), and the 46 more the earnings paper ledger's condor arm traded
#: from 2026-07-15 to 2026-12-09.
ITEM31_NAMES = (
    "AAPL", "ABBV", "ABNB", "ACN", "ADBE", "ADI", "ALAB", "AMAT", "AMD", "AMZN", "ANET", "APO", "APP", "ARM",
    "ASML", "AVGO", "AXON", "AXP", "BA", "BABA", "BAC", "BE", "BLK", "BMY", "BRK.B", "BSX", "BX", "C", "CAT",
    "CCJ", "CCL", "CEG", "CLS", "CMG", "COF", "COHR", "COIN", "COP", "COST", "CRCL", "CRDO", "CRM", "CRWD",
    "CRWV", "CSCO", "CVNA", "CVX", "DAL", "DDOG", "DE", "DELL", "DIS", "ECHO", "FCX", "FSLR", "GE", "GEV",
    "GLW", "GM", "GOOG", "GOOGL", "HD", "HOOD", "HPE", "IBM", "INTC", "INTU", "IREN", "ISRG", "JNJ", "JPM",
    "KO", "LITE", "LRCX", "LULU", "MCD", "MDB", "META", "MMM", "MO", "MRK", "MRNA", "MRVL", "MS", "MSFT",
    "MSTR", "MU", "NBIS", "NEE", "NEM", "NET", "NFLX", "NKE", "NOW", "NVDA", "ORCL", "OXY", "PDD", "PEP",
    "PFE", "PG", "PLTR", "PM", "PYPL", "QCOM", "RCL", "RDDT", "RKLB", "RTX", "SBUX", "SCHW", "SHOP", "SMCI",
    "SNDK", "SNOW", "SNPS", "SOFI", "TEVA", "TGT", "TLN", "TMUS", "TSLA", "TSM", "TTWO", "UAL", "UBER", "UNH",
    "UPS", "V", "VLO", "VRT", "VST", "VZ", "WBD", "WDAY", "WDC", "WFC", "WMT", "WULF", "XOM", "ZS",
)  # fmt: skip
PAPER_NAMES = (
    "AAL", "ADSK", "AEO", "AFRM", "AI", "AMKR", "APLD", "BBY", "CHWY", "CLF", "CMCSA", "CNC", "DG", "DHI",
    "DOCU", "DOW", "FTNT", "GAP", "GLXY", "GME", "HAL", "HON", "IBKR", "KR", "KSS", "LEN", "LI", "LUV",
    "LVS", "M", "MDT", "NVO", "OKTA", "PANW", "PATH", "PL", "RBRK", "S", "SAP", "STX", "STZ", "TER", "TJX",
    "TXN", "XYZ", "ZM",
)  # fmt: skip

#: The arms: the expected-move control and three short-strike deltas.
ARMS = {"em": None, "d20": 0.20, "d15": 0.15, "d10": 0.10}
#: The deployed condor's values, copied so a later config edit cannot move the test.
MAX_FRONT_DAYS = 9
MIN_EM_PCT = 0.04
EM_FACTOR = 0.85
TAKE_PROFIT = 0.50
WING = {"low_max": 1.25, "mid_max": 1.75, "low": 2.5, "mid": 3.0, "high": 3.5, "none": 3.0}
MAX_RISK = 5_000.0  # 5% of the module's 100,000 paper capital, one contract a leg
DOLT = ("127.0.0.1", 3306)
SIGNS = (-1, -1, 1, 1)  # short call, short put, long call, long put


# --------------------------------------------------------------------------- pure pieces
def names() -> list[str]:
    return sorted(set(ITEM31_NAMES) | set(PAPER_NAMES))


def wing_multiple(ratio: float | None) -> float:
    """The module's `_wing_width_multiple`: the IV/RV band's multiple, the fallback without a ratio."""
    if ratio is None:
        return WING["none"]
    if ratio < WING["low_max"]:
        return WING["low"]
    if ratio < WING["mid_max"]:
        return WING["mid"]
    return WING["high"]


def band(ratio: float | None) -> str:
    if ratio is None:
        return "none"
    return "low" if ratio < WING["low_max"] else "mid" if ratio < WING["mid_max"] else "high"


def _mid(q: dict) -> float:
    return (q["bid"] + q["ask"]) / 2.0


def nearest_listed(chain, right: str, target: float, beyond: float | None = None) -> dict | None:
    """The two-sided quote on `right` at the strike nearest `target`, strictly beyond `beyond` (above it
    for a call, below it for a put); the nearer the money on a tie."""
    best = None
    for k in sorted(chain.by[right], key=lambda x: abs(x - (beyond if beyond is not None else target))):
        q = chain.by[right][k]
        if beyond is not None and (k <= beyond if right == "C" else k >= beyond):
            continue
        if not common.two_sided(q):
            continue
        gap = abs(k - target)
        if best is None or gap < best[0] - 1e-9:
            best = (gap, q)
    return None if best is None else best[1]


def expected_move(chain) -> float | None:
    """0.85 times the at-the-money straddle's mid, at the strike nearest the forward with both sides
    two-sided."""
    if not chain.forward:
        return None
    ks = [
        k
        for k in chain.by["C"]
        if k in chain.by["P"] and common.two_sided(chain.by["C"][k]) and common.two_sided(chain.by["P"][k])
    ]
    if not ks:
        return None
    k = min(ks, key=lambda x: abs(x - chain.forward))
    return EM_FACTOR * (_mid(chain.by["C"][k]) + _mid(chain.by["P"][k]))


def shorts(chain, arm: str, em: float) -> tuple[dict, dict] | str:
    """The short call and put of an arm, or why there are none."""
    if ARMS[arm] is None:
        c = nearest_listed(chain, "C", chain.forward + em, beyond=chain.forward)
        p = nearest_listed(chain, "P", chain.forward - em, beyond=chain.forward)
    else:
        c, p = chain.nearest("C", ARMS[arm]), chain.nearest("P", ARMS[arm])
        c = c if common.two_sided(c) else None
        p = p if common.two_sided(p) else None
    if c is None or p is None:
        return "no short strike"
    if not c["bid"] or not p["bid"]:
        return "short leg bids nothing"
    return c, p


def build(chain, arm: str, em: float, ratio: float | None) -> list[dict] | str:
    """The condor's legs (short call, short put, long call, long put), or why there are none."""
    got = shorts(chain, arm, em)
    if isinstance(got, str):
        return got
    sc, sp = got
    width = wing_multiple(ratio) * (_mid(sc) + _mid(sp))
    lc = nearest_listed(chain, "C", sc["strike"] + width, beyond=sc["strike"])
    lp = nearest_listed(chain, "P", sp["strike"] - width, beyond=sp["strike"])
    if lc is None or lp is None:
        return "no wing strike"
    return [sc, sp, lc, lp]


def position_value(chain, legs: list[dict]) -> float | None:
    """What buying the condor back costs at mid, whole-position dollars; None without a two-sided quote
    on every leg (no mark that session)."""
    if chain is None:
        return None
    total = 0.0
    for sign, leg in zip(SIGNS, legs, strict=True):
        q = chain.by[leg["right"]].get(leg["strike"])
        if not common.two_sided(q):
            return None
        total -= sign * _mid(q)
    return 100.0 * total


def settle_forward(chain) -> float | None:
    """The expiry close's parity forward (item 127's rule): K + C - P at the strike whose two mids are
    closest."""
    if chain is None:
        return None
    pairs = []
    for k, c in chain.by["C"].items():
        p = chain.by["P"].get(k)
        if common.two_sided(c) and common.two_sided(p):
            pairs.append((abs(_mid(c) - _mid(p)), k + _mid(c) - _mid(p)))
    return min(pairs)[1] if pairs else None


#: The exits read on every trade. `verdict` is the declared exit and the only one judged; the others
#: are reported beside it on the same entries. `paper` is the module's paper rule as end-of-day closes
#: can show it: the take profit, the stop at 1.5x the credit paid back, a loser closed at the first
#: session's close after entry (the PEAD gate reads that morning), and the three-session cap.
EXITS = {
    "verdict": {"take_profit": TAKE_PROFIT, "stop": None, "pead": False, "max_sessions": None},
    "hold": {"take_profit": None, "stop": None, "pead": False, "max_sessions": None},
    "paper": {"take_profit": TAKE_PROFIT, "stop": 1.5, "pead": True, "max_sessions": 3},
}


def close_out(
    symbol: str, path: list[tuple[str, object]], expiry: str, legs: list[dict], credit: float, rule: dict
) -> dict | None:
    """Where `rule` takes the condor out: the session, why, what buying it back cost, the forward, and
    the closing fees, slippage and settlement; None when it would settle and no expiry forward is
    stored."""  # fmt: skip
    for n, (session, chain) in enumerate(path[1:], start=1):
        if session >= expiry:
            break
        mark = position_value(chain, legs)
        if mark is None:
            continue
        why = None
        if rule["take_profit"] is not None and mark <= rule["take_profit"] * credit:
            why = "take_profit"
        elif rule["stop"] is not None and mark >= rule["stop"] * credit:
            why = "stop"
        elif rule["pead"] and n == 1 and mark >= credit:
            why = "pead_loser"
        elif rule["max_sessions"] is not None and n >= rule["max_sessions"]:
            why = "max_hold"
        if why:
            quotes = [chain.by[q["right"]][q["strike"]] for q in legs]
            return {
                "session": session, "kind": why, "cost": mark, "f1": chain.forward, "settlement": 0.0,
                "slippage": fees.slippage_dollars(quotes, 1, {}, symbol=symbol),
                "fees": fees.ic_close_fee(symbol, 1, legs=4, sell_legs=2, ndigits=4),
            }  # fmt: skip
    last, last_chain = path[-1]
    f1 = settle_forward(last_chain) if last == expiry else None
    if f1 is None:
        return None
    owed = -sum(s * bs.intrinsic(f1, q["strike"], q["right"]) for s, q in zip(SIGNS, legs, strict=True))
    settlement = sum(
        fees.assignment_round_trip_fee(100, q["strike"], f1, direction="long", ndigits=4)
        for q in legs
        if bs.intrinsic(f1, q["strike"], q["right"]) > 0
    )
    return {"session": expiry, "kind": "settled", "cost": 100.0 * owed, "f1": f1, "settlement": settlement,
            "slippage": 0.0, "fees": 0.0}  # fmt: skip


def trade(symbol: str, arm: str, path: list[tuple[str, object]], expiry: str, em: float, ratio) -> dict:
    """One condor from the entry session to its exit, or {"skip": why}. `path` is [(session, Chain)]
    from the entry session through the expiry, in order. The trade is the declared exit's; `readings`
    holds each other exit's net on the same entry."""
    entry, c0 = path[0]
    legs = build(c0, arm, em, ratio)
    if isinstance(legs, str):
        return {"skip": legs}
    credit = -100.0 * sum(s * _mid(q) for s, q in zip(SIGNS, legs, strict=True))
    if credit <= 0:
        return {"skip": "no credit"}
    wide = max(legs[2]["strike"] - legs[0]["strike"], legs[1]["strike"] - legs[3]["strike"])
    bp = 100.0 * wide - credit
    if bp <= 0:
        return {"skip": "no risk"}
    if bp > MAX_RISK:
        return {"skip": "over the risk budget"}
    ds = [c0.delta(q) for q in legs]
    if any(d is None for d in ds):
        return {"skip": "no entry delta"}
    slip_open = fees.slippage_dollars(legs, 1, {}, symbol=symbol)
    fee_open = fees.ic_open_fee(symbol, 1, legs=4, sell_legs=2, ndigits=4)
    outs = {name: close_out(symbol, path, expiry, legs, credit, rule) for name, rule in EXITS.items()}
    out = outs["verdict"]
    if out is None:
        return {"skip": "no exit mark and no expiry forward"}

    def net_of(o: dict) -> float:
        return credit - o["cost"] - (fee_open + o["fees"] + o["settlement"]) - (slip_open + o["slippage"])

    gross = credit - out["cost"]
    return {
        "symbol": symbol,
        "arm": arm,
        "entry": entry,
        "exit": out["session"],
        "exit_kind": out["kind"],
        "credit": credit,
        "gross": gross,
        "fees": fee_open + out["fees"] + out["settlement"],
        "slippage": slip_open + out["slippage"],
        "net": net_of(out),
        "bp": bp,
        "days": max((date.fromisoformat(out["session"]) - date.fromisoformat(entry)).days, 1),
        "delta": sum(100.0 * s * d for s, d in zip(SIGNS, ds, strict=True)),
        "short_call_delta": ds[0],
        "short_put_delta": ds[1],
        "strikes": [q["strike"] for q in legs],
        "readings": {
            name: ({"net": net_of(o), "how": o["kind"]} if o is not None else None)
            for name, o in outs.items()
            if name != "verdict"
        },
        "f0": c0.forward,
        "f1": out["f1"],
    }


def admitted(chain, entry: str, expiry: str) -> float | str:
    """The event's expected move in dollars, or why it is not admitted (for every arm alike)."""
    if chain is None or not chain.forward:
        return "no entry chain"
    if (date.fromisoformat(expiry) - date.fromisoformat(entry)).days > MAX_FRONT_DAYS:
        return "front expiry too far"
    em = expected_move(chain)
    if em is None:
        return "no expected move"
    if em / chain.forward < MIN_EM_PCT:
        return "expected move under the floor"
    return em


# --------------------------------------------------------------------------- the events and the run
def calendar_rows(host: str, port: int) -> list[tuple]:
    """Dolt's calendar rows for these names over this study's dates. Item 31's query reads its own
    module's window, which ends 2026-07-14, so it is pointed at this one for the call."""
    saved = item31.FIRST_REPORT, item31.LAST_REPORT
    item31.FIRST_REPORT, item31.LAST_REPORT = FIRST_REPORT, LAST_REPORT
    try:
        rows = item31.dolt_rows(names(), host, port)
    finally:
        item31.FIRST_REPORT, item31.LAST_REPORT = saved
    return [r for r in rows if FIRST_REPORT <= r[1] <= LAST_REPORT]


def events(host: str = DOLT[0], port: int = DOLT[1]) -> list[dict]:
    """Item 31's events for these names over this study's dates: stated timing only, an early-close
    entry session left out (half days are not traded), each with its front weekly."""
    evs, _ = item31.build_events(calendar_rows(host, port))
    out = []
    for e in evs:
        entry = date.fromisoformat(e["entry_session"])
        if e["early_close_entry"] or not cal.is_trading_day(entry):
            continue
        front = item31.front_expiry(date.fromisoformat(e["report_date"]), e["timing"], entry)
        if front is None:
            continue
        out.append({**e, "expiration": front.isoformat()})
    return out


def requests() -> list[dict]:
    """The chain paths the study reads: per event, its front weekly from the entry session through its
    expiry."""
    return [
        {
            "symbol": e["symbol"],
            "expiration": e["expiration"],
            "start": e["entry_session"],
            "through": e["expiration"],
        }
        for e in events()
    ]


#: How often the market-data read says it is still waiting, in seconds.
MARKET_BEAT = 30.0


def load_iv_rv(names_: list[str], host: str, port: int):
    """Dolt's `options.volatility_history` for every name, in one `IN` query over a bounded date range,
    held as item 31's `MarketData` with no bars. The study reads only `iv_rv`, so item 31's read of
    `stocks.ohlcv` (close and volume, for its own admission screen) is not made."""
    from collections import defaultdict

    import mysql.connector

    spelled = {sp: n for n in names_ for sp in item31._spellings(n)}
    marks = ",".join(["%s"] * len(spelled))
    start = (FIRST_REPORT - timedelta(days=150)).isoformat()
    sql = ("SELECT act_symbol, date, hv_current, iv_current FROM volatility_history "
           f"WHERE date >= %s AND act_symbol IN ({marks})")  # fmt: skip
    ivrv: dict[str, list] = defaultdict(list)
    conn = mysql.connector.connect(
        host=host, port=port, user="root", database="options", connection_timeout=10
    )
    try:
        cur = conn.cursor()
        cur.execute(sql, (start, *spelled))
        for sym, day, hv, iv in cur.fetchall():
            ivrv[spelled[sym]].append((day, hv, iv))
    finally:
        conn.close()
    for rows in ivrv.values():
        rows.sort(key=lambda r: r[0])
    return item31.MarketData({}, dict(ivrv))


def market_data(names_: list[str], rep: progress.Reporter | None = None):
    """The volatility history for every name (`load_iv_rv`), one query. It runs in a worker thread
    while this one names the wait every `MARKET_BEAT` seconds, so a slow read is never silent."""
    import threading
    import time

    got: dict = {}

    def read() -> None:
        try:
            got["data"] = load_iv_rv(names_, *DOLT)
        except BaseException as exc:  # re-raised below, on the caller's thread
            got["error"] = exc

    worker = threading.Thread(target=read, name="item131-market-data", daemon=True)
    started = time.monotonic()
    if rep is not None:
        rep.phase("market data", total=1, unit="reads")
        rep.at("market data", f"reading Dolt IV/RV for {len(names_)} names")
        rep.flush()
    worker.start()
    while worker.is_alive():
        worker.join(MARKET_BEAT)
        if worker.is_alive() and rep is not None:
            rep.at("market data", f"reading Dolt IV/RV for {len(names_)} names, "
                                  f"{time.monotonic() - started:.0f} s")  # fmt: skip
            rep.flush()
    if "error" in got:
        raise got["error"]
    if rep is not None:
        rep.advance("market data", current=f"{len(names_)} names read")
    return got["data"]


def ratios(evs: list[dict], rep: progress.Reporter | None = None) -> dict[tuple[str, str], float | None]:
    """Each event's IV/RV ratio before its entry session, None where Dolt has none."""
    data = market_data(sorted({e["symbol"] for e in evs}), rep)
    out = {}
    for e in evs:
        got = data.iv_rv(e["symbol"], date.fromisoformat(e["entry_session"]))
        out[(e["symbol"], e["entry_session"])] = got["iv_rv_ratio"] if got.get("ok") else None
    return out


def trading_days(first: str, last: str) -> list[str]:
    """The exchange trading days from `first` through `last`, both included."""
    d, end, out = date.fromisoformat(first), date.fromisoformat(last), []
    while d <= end:
        if cal.is_trading_day(d):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


SKIPS: dict[str, dict[str, int]] = {}


def replay(
    inputs, conn, rep: progress.Reporter, evs: list[dict], ratio_of: dict, rate
) -> dict[str, list[dict]]:
    """Every arm's trades over `evs`, as the kit's rows; skips counted in `SKIPS` by reason."""
    arms: dict[str, list[dict]] = {a: [] for a in ARMS}
    SKIPS.clear()
    SKIPS.update({a: {} for a in [*ARMS, "event"]})
    rep.split("sessions", [e["symbol"] for e in evs], unit="events")
    for e in evs:
        sym, exp, entry = e["symbol"], e["expiration"], e["entry_session"]
        # Each trading day read by key: listing the stored sessions would scan the name's other expiries.
        rep.phase("chains", unit="sessions")
        path = []
        for day in trading_days(entry, exp):
            got = inputs.chain(conn, sym, day, exp)
            if got is not None:
                path.append((day, got))
            rep.advance("chains", current=f"{sym} {day}")
        em = admitted(path[0][1], entry, exp) if path and path[0][0] == entry else "no entry chain"
        if isinstance(em, str):
            SKIPS["event"][em] = SKIPS["event"].get(em, 0) + 1
            rep.advance("sessions", key=sym, current=entry)
            continue
        ratio = ratio_of.get((sym, entry))
        for arm in ARMS:
            t = trade(sym, arm, path, exp, em, ratio)
            if "skip" in t:
                SKIPS[arm][t["skip"]] = SKIPS[arm].get(t["skip"], 0) + 1
                continue
            r = rate(entry)
            arms[arm].append({
                "date": entry, "symbol": sym, "net": t["net"], "bp": t["bp"], "days": t["days"], "rate": r,
                "financed": ck.financed_delta(t["delta"], t["f0"], t["f1"], t["bp"], r, t["days"]),
                "how": t["exit_kind"], "credit": t["credit"], "gross": t["gross"], "fees": t["fees"],
                "slippage": t["slippage"], "band": band(ratio),
                "short_call_delta": t["short_call_delta"], "short_put_delta": t["short_put_delta"],
                "paper_name": sym in PAPER_NAMES, "strikes": t["strikes"], "readings": t["readings"],
            })  # fmt: skip
        rep.advance("sessions", key=sym, current=entry)
    return arms


def trades(inputs, conn, rep: progress.Reporter) -> dict[str, list[dict]]:
    """Each arm's trades from one run over the whole history (the smoke: the events whose paths the
    sample fetched)."""
    rep.phase("calendar", total=1, unit="reads")
    evs = events()
    rep.advance("calendar", current=f"{len(evs)} events")
    if inputs.smoke:
        rep.split("sample", [e["symbol"] for e in evs], unit="events")
        kept = []
        for e in evs:
            if inputs.chain(conn, e["symbol"], e["entry_session"], e["expiration"]) is not None:
                kept.append(e)
            rep.advance("sample", key=e["symbol"], current=e["entry_session"])
        evs = kept
    return replay(inputs, conn, rep, evs, ratios(evs, rep), common.rate_reader(10))


# --------------------------------------------------------------------------- the result
def _mean_return(rows: list[dict]) -> float | None:
    return statistics.fmean(r["net"] / r["bp"] for r in rows) if rows else None


def halves(rows: list[dict]) -> dict:
    """The mean net over buying power in each time-half and name-half."""
    cut = HALVES["date"]
    parts = {
        "before": [r for r in rows if r["date"] < cut],
        "after": [r for r in rows if r["date"] >= cut],
        "names_0": [r for r in rows if robustness.name_half(r["symbol"]) == 0],
        "names_1": [r for r in rows if robustness.name_half(r["symbol"]) == 1],
    }
    return {k: {"n": len(v), "mean_return": _mean_return(v)} for k, v in parts.items()}


def _by(rows: list[dict], key: str) -> dict:
    groups: dict = {}
    for r in rows:
        groups.setdefault(r[key], []).append(r)
    return {
        str(v): {"n": len(g), "net": sum(r["net"] for r in g), "mean_return": _mean_return(g)}
        for v, g in sorted(groups.items(), key=lambda kv: str(kv[0]))
    }


WORST_LISTED = 20
#: The paper arm's average short delta bands, read on history (reported only).
DELTA_BANDS = ((0.0, 0.20), (0.20, 0.25), (0.25, 0.30), (0.30, 1.0))


def delta_band(row: dict) -> str:
    d = (row["short_call_delta"] + abs(row["short_put_delta"])) / 2.0
    lo, hi = next(b for b in DELTA_BANDS if b[0] <= d < b[1])
    return f"{lo:.2f}-{hi:.2f}"


def exit_readings(rows: list[dict]) -> dict:
    """Each other exit's net on the same entries, beside the declared exit's, never judged."""
    out = {"verdict": {"n": len(rows), "net": sum(r["net"] for r in rows), "mean_return": _mean_return(rows)}}
    for name in [k for k in EXITS if k != "verdict"]:
        got = [(r, r["readings"][name]) for r in rows if r.get("readings", {}).get(name)]
        hows: dict[str, int] = {}
        for _, x in got:
            hows[x["how"]] = hows.get(x["how"], 0) + 1
        out[name] = {
            "n": len(got),
            "net": sum(x["net"] for _, x in got),
            "mean_return": statistics.fmean(x["net"] / r["bp"] for r, x in got) if got else None,
            "exits": hows,
        }
    return out


def report(rows: list[dict]) -> dict:
    """What is reported beside one arm's verdict, never judged."""
    if not rows:
        return {"n": 0}
    nets = sorted(r["net"] for r in rows)
    losses = -sum(n for n in nets if n < 0)
    worst_2pct = -sum(nets[: max(1, len(nets) // 50)])
    years: dict[str, list[dict]] = {}
    for r in rows:
        years.setdefault(r["date"][:4], []).append(r)
    return {
        "n": len(rows),
        "net": sum(nets),
        "gross": sum(r["gross"] for r in rows),
        "fees": sum(r["fees"] for r in rows),
        "slippage": sum(r["slippage"] for r in rows),
        "win_rate": sum(n > 0 for n in nets) / len(nets),
        "mean_return": _mean_return(rows),
        "worst_5pct_mean": statistics.fmean(nets[: max(1, len(nets) // 20)]),
        "worst_2pct_share_of_losses": worst_2pct / losses if losses else None,
        "short_call_delta_mean": statistics.fmean(r["short_call_delta"] for r in rows),
        "short_put_delta_mean": statistics.fmean(r["short_put_delta"] for r in rows),
        "exits": _by(rows, "how"),
        "bands": _by(rows, "band"),
        "paper_names": _by(rows, "paper_name"),
        "years": {y: {"n": len(g), "net": sum(r["net"] for r in g)} for y, g in sorted(years.items())},
        "halves": halves(rows),
        "exit_readings": exit_readings(rows),
        "short_delta_bands": _by([{**r, "delta_band": delta_band(r)} for r in rows], "delta_band"),
        "worst": [
            {"symbol": r["symbol"], "date": r["date"], "net": r["net"], "how": r["how"]}
            for r in sorted(rows, key=lambda r: r["net"])[:WORST_LISTED]
        ],
    }


def paired(arms: dict[str, list[dict]]) -> dict:
    """Each delta arm less the control on the same events (net, whole dollars), reported only."""
    base = {(r["symbol"], r["date"]): r["net"] for r in arms.get("em", [])}
    out = {}
    for a, rows in arms.items():
        if a == "em":
            continue
        diffs = [r["net"] - base[(r["symbol"], r["date"])] for r in rows if (r["symbol"], r["date"]) in base]
        out[a] = {"n": len(diffs), "mean": statistics.fmean(diffs) if diffs else None, "total": sum(diffs)}
    return out


def apply_halves(doc: dict, arms: dict[str, list[dict]]) -> dict:
    """A pass the bars gave fails when any half's mean net over buying power is not above zero."""
    for a, block in doc["arms"].items():
        if block["verdict"] != ck.PASS:
            continue
        bad = [
            k for k, v in halves(arms.get(a, [])).items() if v["mean_return"] is None or v["mean_return"] <= 0
        ]
        if bad:
            block["verdict"] = ck.FAIL
            block["failed"] = [*block.get("failed", []), "halves"]
            block["why"] = f"passed the bars, but not above zero in: {', '.join(bad)}"
    doc["verdict"] = {a: b["verdict"] for a, b in doc["arms"].items()}
    return doc


#: The paper condor arm the `em` arm is set beside, on the events both traded (reported only).
PAPER_ARM = "strat_test:iron_condor"


def paper_trades() -> list[dict]:
    """The paper ledger's closed condors of `PAPER_ARM`: symbol, entry session (Eastern), short and long
    strikes, credit and net in whole dollars per contract, and the exit reason. Empty without a ledger."""
    import json
    import re
    from datetime import datetime

    from cherrypick.core import home
    from cherrypick.core.clock import ET

    db = home.data_dir("earnings") / "paper_trades.db"
    if not db.exists():
        return []
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT symbol, opened_at, legs_json, entry_credit, pnl, entry_cost, exit_cost, exit_reason, "
            "quantity FROM trades WHERE arm = ? AND status = 'closed'",
            (PAPER_ARM,),
        ).fetchall()
    finally:
        conn.close()
    out = []
    for sym, opened, legs_json, credit, pnl, c_in, c_out, why, qty in rows:
        strikes = {}
        for leg in json.loads(legs_json or "[]"):
            got = re.search(r"([CP])(\d{8})$", leg.get("symbol", ""))
            if got:
                strikes[(got.group(1), leg.get("action", "").startswith("Sell"))] = int(got.group(2)) / 1000
        if len(strikes) != 4:
            continue
        q = qty or 1
        out.append({
            "symbol": sym, "date": datetime.fromtimestamp(opened, ET).date().isoformat(),
            "strikes": [strikes[k] for k in (("C", True), ("P", True), ("C", False), ("P", False))],
            "credit": 100.0 * (credit or 0.0), "net": ((pnl or 0.0) - (c_in or 0.0) - (c_out or 0.0)) / q,
            "how": why,
        })  # fmt: skip
    return out


def beside_paper(em_rows: list[dict], paper: list[dict]) -> dict:
    """The `em` arm beside the paper condor on the events both traded (same name, same entry session):
    how many match, the share whose four strikes agree within one listed strike, both credits and nets,
    and each side's exits. The rest of each side is counted. Reported, never judged."""
    mine = {(r["symbol"], r["date"]): r for r in em_rows}
    pairs, unmatched = [], 0
    for t in paper:
        r = mine.get((t["symbol"], t["date"]))
        if r is None:
            unmatched += 1
            continue
        pairs.append((t, r))
    if not pairs:
        return {"paper": len(paper), "matched": 0, "paper_unmatched": unmatched}

    def near(a: float, b: float, step: float) -> bool:
        return abs(a - b) <= step + 1e-9

    same = 0
    for t, r in pairs:
        steps = [abs(t["strikes"][0] - t["strikes"][2]) or 1.0, abs(t["strikes"][1] - t["strikes"][3]) or 1.0]
        tick = min(min(steps), 5.0)
        same += all(near(a, b, tick) for a, b in zip(t["strikes"], r["strikes"], strict=True))
    hows: dict[str, dict[str, int]] = {"paper": {}, "backtest": {}}
    for t, r in pairs:
        hows["paper"][t["how"]] = hows["paper"].get(t["how"], 0) + 1
        hows["backtest"][r["how"]] = hows["backtest"].get(r["how"], 0) + 1
    return {
        "paper": len(paper),
        "matched": len(pairs),
        "paper_unmatched": unmatched,
        "strikes_agree_share": same / len(pairs),
        "credit": {
            "paper": sum(t["credit"] for t, _ in pairs),
            "backtest": sum(r["credit"] for _, r in pairs),
        },
        "net": {
            "paper": sum(t["net"] for t, _ in pairs),
            "backtest": sum(r["net"] for _, r in pairs),
            "backtest_paper_rule": sum(
                (r["readings"].get("paper") or {}).get("net", 0.0) for _, r in pairs
            ),
        },
        "exits": hows,
        "events": [
            {"symbol": t["symbol"], "date": t["date"], "paper_net": t["net"], "backtest_net": r["net"],
             "paper_how": t["how"], "backtest_how": r["how"]}
            for t, r in sorted(pairs, key=lambda p: p[0]["date"])
        ],
    }  # fmt: skip


def result_doc(arms: dict[str, list[dict]]) -> dict:
    """The kit's verdict block judged by RULE, then the halves, with each arm's `why`, and what is
    reported beside it."""
    doc = apply_halves(common.result_doc(131, RULE, arms, report), arms)
    doc["paired_with_em"] = paired(arms)
    doc["skips"] = {k: dict(v) for k, v in SKIPS.items()}
    doc["beside_paper"] = beside_paper(arms.get("em", []), paper_trades())
    return doc


def main(argv: list[str] | None = None) -> int:
    """`plan` and `study` (`--smoke`, `--out`), run by the kit (`common.step`)."""
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, 131, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
