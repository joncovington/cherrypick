"""Item 157: credit-spread selectors on the owner's 2:1 structure, from 2020, on names the store holds.

The declaration is research/items/item157.md; this script runs it. Results are
derived from licensed data and stay under the backtest results directory, never the repo.

    python packages/backtest/scripts/credit_spread_selectors_item157.py plan
    python packages/backtest/scripts/credit_spread_selectors_item157.py study [--smoke]

Items 14, 15 and 17 read again as one family. A **selector** picks a name and a side:

- the four chart setups (`cherrypick.technicals.setups`: trend, pullback, reversion, breakout), each
  long one a put spread and each short mirror a call spread (item 17's eight setup-sides);
- the signal board (item 14's B, `scripts/board_history.py`'s build): a put spread where three or
  more of its methods turn bullish, a call spread where three or more turn bearish;
- `reversion-early`: the reversion put spread closed at half its credit or at 21 days (item 15's exit).

Each is one arm, held to expiry unless named otherwise, judged on the kit's three bars with Holm across
all eleven. SPY, QQQ and IWM with no selector, both sides every fifth session, are the reference
(item 14's D): reported beside the verdict, never judged.

**The structure, the same for every arm** (the owner's 2:1 rule): the latest standard monthly 30-45
days after entry; of every out-of-the-money short and a long beyond it, the pair whose working credit
(`core.legbars.structure_prices`) is nearest a third of the width, inside `CREDIT_SHARE`, with a max
loss of at most `MAX_LOSS` dollars on one contract. A tie goes to the short further out of the money,
then the narrower width. No pair, no trade, counted.

**Settlement:** at intrinsic from the stock's raw close on the expiry session (local bars, recorded by
the plan), capped at the width; the expiry chain's parity forward only where no close is held.

**The names** (`NAMES`): those whose monthly paths from 2020 the end-of-day store already holds,
fetched for other studies (hindsight, declared), less the leveraged and volatility funds and the index
roots. On each session a name counts only while it trades `FLOOR` a day over 50 sessions on raw bars,
the session before entry. A trade is priced only from a stored path that covers it; a trade with none,
no entry chain or no settlement chain is skipped and counted against `RULE["coverage"]`.

- `plan`: every trade's entry from local bars, the board build and Dolt's earnings calendar, written
  to `{results}/entries.json`, and the stored paths they read, to `{results}/path_requests.json`.
- `study`: one run over the whole window, to `{results}/results.json`. A smoke reads the first
  `SMOKE_NAMES` names only.
"""

from __future__ import annotations

import bisect
import json
import sqlite3
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from cherrypick.core import calendar as cal
from cherrypick.core import fees, legbars
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest.study import chainsource, cli, common
from cherrypick.backtest.study import checks as ck
from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study import run as study_run

ITEM = 157

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data, fixed by the declaration before any run.
RULE = {
    "t_bar": 2.0,
    "min_n": 100,
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 157, "max_ratio": 2.0},
    "delta": True,
    "splits": [],
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
    "coverage": {"max_skipped_share": 0.10},
}

#: The names the store holds monthly paths for from 2020 (read before declaring: path records only,
#: never a price), less SOXL, TQQQ and VXX and the index roots SPX, SPXW and XSP.
NAMES = (
    "AAPL", "ABBV", "ABT", "ACN", "ADBE", "ADI", "AEM", "AMD", "AMZN", "APO", "ARM", "ASML", "AVGO",
    "AXP", "B", "BA", "BABA", "BAC", "BE", "BLK", "BMY", "BX", "C", "CAT", "CCL", "CEG", "CL", "CMG",
    "COF", "COIN", "COP", "COST", "CRM", "CRWD", "CRWV", "CSCO", "CVX", "DDOG", "DELL", "DIS", "DKS",
    "EEM", "ETN", "EWZ", "EXPE", "FCX", "FTNT", "GDX", "GE", "GILD", "GLD", "GLW", "GOOG", "GOOGL",
    "HD", "HOOD", "HPE", "HYG", "IBIT", "IBM", "IEF", "INTC", "IONQ", "IWM", "JNJ", "JPM", "KLAC",
    "KMB", "KO", "LLY", "LNG", "LOW", "LRCX", "LULU", "MCD", "META", "MO", "MRK", "MRNA", "MRVL", "MS",
    "MSFT", "MSTR", "MU", "NBIS", "NEE", "NEM", "NFLX", "NKE", "NOW", "NVDA", "NVO", "OKTA", "ORCL",
    "OXY", "PANW", "PBR", "PEP", "PFE", "PG", "PLTR", "PM", "QCOM", "QQQ", "RBLX", "RBRK", "RCL",
    "RDDT", "RIVN", "RKLB", "RTX", "SAP", "SBUX", "SLB", "SLV", "SMCI", "SMH", "SNDK", "SNOW", "SOFI",
    "SPCX", "SPY", "T", "TER", "TGT", "TJX", "TLN", "TLT", "TSLA", "TSM", "TTWO", "TXN", "UAL", "UBER",
    "UNH", "URA", "USO", "V", "VLO", "VRT", "VST", "WBD", "WFC", "WMT", "WULF", "XBI", "XLE", "XLF",
    "XLP", "XLU", "XLV", "XOM", "ZM",
)  # fmt: skip
REFERENCE = ("SPY", "QQQ", "IWM")
REFERENCE_EVERY = 5
SETUPS = ("trend", "pullback", "reversion", "breakout")
#: Selector arm -> (signal, side). A long setup sells a put spread, its short mirror a call spread.
SELECTORS = {
    **{s: (s, "put") for s in SETUPS},
    **{f"{s}-short": (f"{s}-short", "call") for s in SETUPS},
    "board-put": ("board", "put"),
    "board-call": ("board", "call"),
}
EARLY = "reversion-early"  # the reversion put spread under item 15's exit
JUDGED = (*SELECTORS, EARLY)

START = "2020-01-22"  # Dolt's earnings calendar is exact from here
FLOOR = 100e6
DTE_RANGE = (30, 45)
CREDIT_SHARE = (0.30, 0.40)
TARGET_SHARE = 1 / 3
MAX_LOSS = 350.0
EARLY_TAKE = 0.5  # close once the spread costs half the credit or less
EARLY_DAYS = 21  # else close at 21 days to expiry
BOARD_AT = 3
RATE_STALE_DAYS = 10
SMOKE_NAMES = 3
ENTRIES = "entries.json"

#: The research-queue chain. Nothing is fetched: every path read is one the store already holds.
CHAIN = (
    {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/path_requests.json"},
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)


# --------------------------------------------------------------------------- the calendar
def monthly(y: int, m: int) -> date:
    d = date(y, m, 15)
    d += timedelta(days=(4 - d.weekday()) % 7)
    return d if cal.is_trading_day(d) else cal.previous_trading_day(d)


MONTHLIES = sorted(monthly(y, m) for y in range(2019, 2028) for m in range(1, 13))


def expiry_for(entry: str) -> str | None:
    """The latest standard monthly 30-45 days after `entry`, or None."""
    d = date.fromisoformat(entry)
    inside = [e for e in MONTHLIES if DTE_RANGE[0] <= (e - d).days <= DTE_RANGE[1]]
    return inside[-1].isoformat() if inside else None


def any_between(sorted_days: list[str], lo: str, hi: str, *, include_lo: bool = True) -> bool:
    i = bisect.bisect_left(sorted_days, lo) if include_lo else bisect.bisect_right(sorted_days, lo)
    return i < len(sorted_days) and sorted_days[i] <= hi


def excluded(
    entry: str, exp: str, side: str, reports: list[str], exdates: list[str], split: bool
) -> str | None:
    """Why a trade from `entry` to `exp` is left out, or None (item 14's exclusions)."""
    if any_between(reports, entry, exp):
        return "earnings report inside the trade"
    if side == "call" and any_between(exdates, entry, exp, include_lo=False):
        return "ex-dividend date inside a call spread"
    if split:
        return "suspected unadjusted split inside the trade"
    return None


# --------------------------------------------------------------------------- the structure
def pick(chain, side: str) -> dict | None:
    """The 2:1 pair on one chain: short, long, credit and width per share, or None."""
    right = "P" if side == "put" else "C"
    otm = chain.otm(right)
    best = None
    for i, short in enumerate(otm):
        for long_ in otm[i + 1 :]:
            width = abs(short["strike"] - long_["strike"])
            p = legbars.structure_prices([(short, -1), (long_, 1)])
            if p is None or width <= 0:
                continue
            credit = p["working"]
            share = credit / width
            if not (CREDIT_SHARE[0] <= share <= CREDIT_SHARE[1]) or (width - credit) * 100 > MAX_LOSS:
                continue
            key = (abs(share - TARGET_SHARE), -i, width)
            if best is None or key < best[0]:
                best = (key, {"short": short, "long": long_, "credit": credit, "width": width})
    return None if best is None else best[1]


def intrinsic(side: str, strike: float, spot: float) -> float:
    return max(strike - spot, 0.0) if side == "put" else max(spot - strike, 0.0)


def settle_value(side: str, legs: dict, spot: float) -> tuple[float, int]:
    """Per share, what the spread costs at expiry (short's intrinsic less long's, capped at the
    width), and how many legs settle in the money."""
    s = intrinsic(side, legs["short"]["strike"], spot)
    lg = intrinsic(side, legs["long"]["strike"], spot)
    return min(s - lg, legs["width"]), int(s > 0) + int(lg > 0)


def close_cost(chain, side: str, legs: dict) -> float | None:
    """Per share, the working price to buy the spread back on a session's chain, or None."""
    right = "P" if side == "put" else "C"
    s, lg = chain.by[right].get(legs["short"]["strike"]), chain.by[right].get(legs["long"]["strike"])
    if s is None or lg is None:
        return None
    p = legbars.structure_prices([(s, 1), (lg, -1)])
    return None if p is None else -p["working"]


def position_delta(chain, side: str, legs: dict) -> float:
    """The spread's delta in shares on one contract (short sold, long bought)."""
    ds, dl = chain.delta(legs["short"]) or 0.0, chain.delta(legs["long"]) or 0.0
    return round((dl - ds) * 100, 4)


def trade(
    sym: str, side: str, entry: str, exp: str, path: dict, early: bool, close: float | None = None
) -> dict:
    """One spread from `entry` to its exit. `path` is {session: chain} for the sessions held, the entry
    and the expiry included when stored. `close` is the stock's raw close on the expiry session, which
    settles it; without one the expiry chain's parity forward does. Returns the trade, or
    {"skip": why} / {"none": why}."""
    c0 = path.get(entry)
    if c0 is None or not c0.forward:
        return {"skip": "no entry chain"}
    legs = pick(c0, side)
    if legs is None:
        return {"none": "no pair at a third of the width inside the max loss"}
    credit = legs["credit"]
    open_fee = fees.ic_open_fee(sym, 1, legs=2, sell_legs=1, ndigits=4)
    exit_day, cost, how, settled_itm, f1 = None, None, None, 0, None
    if early:
        for day in sorted(d for d in path if entry < d < exp):
            ch = path[day]
            c = close_cost(ch, side, legs)
            if c is None:
                continue
            left = (date.fromisoformat(exp) - date.fromisoformat(day)).days
            if c <= EARLY_TAKE * credit or left <= EARLY_DAYS:
                exit_day, cost, how, f1 = day, c, "half" if c <= EARLY_TAKE * credit else "days", ch.forward
                break
    if exit_day is None:
        last = path.get(exp)
        spot = close if close else (last.forward if last is not None else None)
        if not spot:
            return {"skip": "no settlement close"}
        cost, settled_itm = settle_value(side, legs, spot)
        exit_day, how, f1 = exp, "expiry", spot
        close_fee = settled_itm * fees.ASSIGNMENT_FEE_PER_SETTLEMENT
    else:
        close_fee = fees.ic_close_fee(sym, 1, legs=2, sell_legs=1, ndigits=4)
    net = round((credit - cost) * 100 - open_fee - close_fee, 2)
    return {
        "symbol": sym, "side": side, "entry": entry, "expiry": exp, "exit": exit_day, "how": how,
        "credit": credit, "width": legs["width"], "short": legs["short"]["strike"],
        "long": legs["long"]["strike"], "net": net, "bp": round((legs["width"] - credit) * 100, 2),
        "days": max((date.fromisoformat(exit_day) - date.fromisoformat(entry)).days, 1),
        "delta": position_delta(c0, side, legs), "f0": c0.forward, "f1": f1,
    }  # fmt: skip


def row(t: dict, rate: float) -> dict:
    return {
        "date": t["entry"], "symbol": t["symbol"], "net": t["net"], "bp": t["bp"], "days": t["days"],
        "rate": rate, "credit": t["credit"], "width": t["width"], "how": t["how"],
        "financed": ck.financed_delta(t["delta"], t["f0"], t["f1"], t["bp"], rate, t["days"]),
    }  # fmt: skip


# --------------------------------------------------------------------------- the plan
def board_signals(dates, member, dollar, counts: dict[str, tuple[int, int]]) -> list[tuple[int, str]]:
    """(signal index, side) where a board count on a side reaches BOARD_AT from below it (item 14's B)."""
    out = []
    for i in range(1, len(dates)):
        now, before = counts.get(dates[i]), counts.get(dates[i - 1], (0, 0))
        if now is None or not member[i] or (dollar[i] or 0.0) < FLOOR:
            continue
        for k, side in ((0, "put"), (1, "call")):
            if now[k] >= BOARD_AT and before[k] < BOARD_AT:
                out.append((i, side))
    return out


def _earnings() -> dict[str, list[str]]:
    from cherrypick.technicals import land

    db = land._connect(land.DEFAULTS, "earnings")
    try:
        cur = db.cursor()
        cur.execute("SELECT act_symbol, date FROM earnings_calendar")
        out: dict[str, list[str]] = {}
        for sym, d in cur.fetchall():
            out.setdefault(str(sym).replace("/", "."), []).append(str(d)[:10])
    finally:
        db.close()
    return {k: sorted(v) for k, v in out.items()}


def plan_name(conn, board, sym: str, data_end: str, reports: list[str]) -> tuple[list[dict], Counter]:
    """Every entry one name takes, each arm, with the reason each dropped signal was dropped."""
    from cherrypick.technicals import setups, store, study

    nm = study.load(conn, sym, data_end)
    dropped: Counter = Counter()
    if nm is None:
        return [], dropped
    exdates = [
        r[0] for r in conn.execute("SELECT ex_date FROM dividends WHERE symbol = ? ORDER BY ex_date", (sym,))
    ]

    def allow(i: int) -> bool:
        return (nm.dollar_volume[i] or 0.0) >= FLOOR

    def eligible(j: int) -> bool:
        return j >= 1 and nm.member[j - 1] and allow(j - 1) and not (nm.shadow and nm.shadow[j])

    def entry_at(j: int, side: str) -> tuple[str | None, str | None]:
        entry = nm.dates[j]
        exp = expiry_for(entry)
        if exp is None:
            return None, "no monthly 30-45 days out"
        if exp > data_end:
            return None, "not expired by the last bar"
        k = bisect.bisect_right(nm.dates, exp)
        split = bool(nm.suspects) and any(j <= s < k for s in nm.suspects)
        why = excluded(entry, exp, side, reports, exdates, split)
        return (None, why) if why else (exp, None)

    raw = {b.date: b.close for b in store.raw_bars(conn, sym)}
    out = []
    signals: list[tuple[str, int]] = []
    for arm, (sig, _side) in SELECTORS.items():
        if sig == "board":
            continue
        signals += [
            (arm, t.entry)
            for t in setups.run(sig, nm.readings, allow=allow)
            if study.counted(nm, sig, t.entry)
        ]
    if board is not None:
        counts = {
            d: (bu, be)
            for d, bu, be in board.execute(
                "SELECT session, bullish, bearish FROM board WHERE symbol = ?", (sym,)
            )
        }
        signals += [
            (f"board-{side}", i) for i, side in board_signals(nm.dates, nm.member, nm.dollar_volume, counts)
        ]
    open_until: dict[str, str] = {}
    for arm, i in sorted(signals, key=lambda s: s[1]):
        side = SELECTORS[arm][1]
        j = i + 1
        if j >= len(nm.dates) or nm.dates[j] < START or not eligible(j):
            continue
        if arm.startswith("board") and open_until.get(arm, "") >= nm.dates[j]:
            dropped[f"{arm}: a trade on that side still open"] += 1
            continue
        exp, why = entry_at(j, side)
        if why:
            dropped[f"{arm}: {why}"] += 1
            continue
        open_until[arm] = exp
        arms = [arm, EARLY] if arm == "reversion" else [arm]
        out += [
            {
                "arm": a,
                "symbol": sym,
                "side": side,
                "entry": nm.dates[j],
                "expiry": exp,
                "close": raw.get(exp),
            }
            for a in arms
        ]
    if sym in REFERENCE:
        days = [j for j in range(1, len(nm.dates)) if nm.dates[j] >= START]
        for n, j in enumerate(days):
            if n % REFERENCE_EVERY:
                continue
            for side in ("put", "call"):
                exp, why = entry_at(j, side)
                if why:
                    dropped[f"ref-{side}: {why}"] += 1
                    continue
                out.append(
                    {
                        "arm": f"ref-{side}",
                        "symbol": sym,
                        "side": side,
                        "entry": nm.dates[j],
                        "expiry": exp,
                        "close": raw.get(exp),
                    }
                )
    return out, dropped


def stored_path(conn, sym: str, entry: str, exp: str) -> dict | None:
    """The stored, complete path of `sym`'s `exp` that covers entry through expiry, else None."""
    r = conn.execute(
        "SELECT start, through FROM eod_chain_paths WHERE symbol = ? AND expiration = ? "
        "AND status = 'complete' "
        "AND start <= ? AND through >= ? ORDER BY start LIMIT 1",
        (sym, exp, entry, exp),
    ).fetchone()
    return None if r is None else {"symbol": sym, "expiration": exp, "start": r[0], "through": r[1]}


def requests() -> list[dict]:
    """Every entry (to `entries.json`) and the stored paths they read, each once."""
    from cherrypick.core import progress as core_progress
    from cherrypick.technicals import paths, store

    out = common.out_dir(ITEM)
    reports = _earnings()
    conn = store.connect(paths.history_db())
    bpath = paths.history_db().parent / "board_history.db"
    board = sqlite3.connect(f"file:{bpath.as_posix()}?mode=ro", uri=True) if bpath.exists() else None
    chains = chainsource.chain_store()
    entries, dropped, wanted = [], Counter(), {}
    try:
        data_end = conn.execute("SELECT MAX(date) FROM bars").fetchone()[0]
        with core_progress.Reporter(f"item{ITEM}-plan") as rep:
            rep.split("names", list(NAMES), unit="names")
            for sym in NAMES:
                got, why = plan_name(conn, board, sym, data_end, reports.get(sym, []))
                dropped.update(why)
                for e in got:
                    p = stored_path(chains, sym, e["entry"], e["expiry"])
                    e["path"] = p
                    if p:
                        wanted[(p["symbol"], p["expiration"], p["start"], p["through"])] = p
                entries += got
                rep.advance("names", key=sym, current=sym)
    finally:
        conn.close()
        chains.close()
        if board is not None:
            board.close()
    write_text_atomic(out / ENTRIES, json.dumps({"entries": entries, "dropped": dict(dropped)}, indent=1))
    return [wanted[k] for k in sorted(wanted)]


# --------------------------------------------------------------------------- the study
def load_entries(results: Path) -> dict:
    return json.loads((results / ENTRIES).read_text(encoding="utf-8"))


def smoke_names(entries: list[dict]) -> set[str]:
    return set(sorted({e["symbol"] for e in entries})[:SMOKE_NAMES])


def trades(inputs: chainsource.Inputs, conn, rep, *, results: Path | None = None, rate=None) -> common.Fills:
    """Each arm's trades, priced on the stored paths the plan named; the reference beside them."""
    plan = load_entries(results or inputs.file.parent)
    entries = plan["entries"]
    if getattr(inputs, "smoke", False):
        keep = smoke_names(entries)
        entries = [e for e in entries if e["symbol"] in keep]
    rate = rate or common.rate_reader(RATE_STALE_DAYS)
    arms: dict[str, list[dict]] = {a: [] for a in JUDGED}
    ref: dict[str, list[dict]] = {"ref-put": [], "ref-call": []}
    cover = {a: {"eligible": [], "skipped": []} for a in JUDGED}
    none: Counter = Counter()
    rep.split("entries", [e["symbol"] for e in entries], unit="entries")
    for e in entries:
        arm = e["arm"]
        p = e.get("path")
        if arm in cover:
            cover[arm]["eligible"].append(e["entry"])
        got: dict
        if not p:
            got = {"skip": "no stored path"}
        else:
            days = [
                d for d in inputs.sessions(conn, e["symbol"], e["expiry"]) if e["entry"] <= d <= e["expiry"]
            ]
            early = arm == EARLY
            wanted = days if early else [d for d in days if d in (e["entry"], e["expiry"])]
            path = {
                d: c for d in wanted if (c := inputs.chain(conn, e["symbol"], d, e["expiry"])) is not None
            }
            got = trade(e["symbol"], e["side"], e["entry"], e["expiry"], path, early, e.get("close"))
        if "skip" in got:
            if arm in cover:
                cover[arm]["skipped"].append(e["entry"])
            none[f"{arm}: {got['skip']}"] += 1
        elif "none" in got:
            none[f"{arm}: {got['none']}"] += 1
        else:
            (arms if arm in arms else ref)[arm].append(row(got, rate(e["entry"])))
        rep.advance("entries", key=e["symbol"], current=e["entry"])
    return common.Fills(
        model=arms,
        extra={
            "reference": ref,
            "coverage": cover,
            "not_traded": dict(none),
            "dropped": plan.get("dropped", {}),
        },
    )


def report(rows: list[dict]) -> dict:
    nets = [r["net"] for r in rows]
    return {
        "n": len(rows),
        "net": round(sum(nets), 2),
        "mean": round(sum(nets) / len(nets), 2) if nets else None,
        "median_bp": sorted(r["bp"] for r in rows)[len(rows) // 2] if rows else None,
        "by_exit": dict(Counter(r.get("how") for r in rows)),
    }


def result_doc(arms: dict[str, list[dict]], extra: dict | None = None) -> dict:
    extra = extra or {}
    coverage = extra.get("coverage") or {
        a: {"eligible": [r["date"] for r in rows], "skipped": []} for a, rows in arms.items()
    }
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage))
    doc = {"licence": common.LICENSE, "item": ITEM, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    doc["reference"] = {a: report(rows) for a, rows in extra.get("reference", {}).items()}
    doc["coverage_counts"] = {
        a: {"eligible": len(c["eligible"]), "skipped": len(c["skipped"])}
        for a, c in extra.get("coverage", {}).items()
    }
    doc["not_traded"] = extra.get("not_traded", {})
    doc["dropped_at_plan"] = extra.get("dropped", {})
    return doc


def main(argv: list[str] | None = None) -> int:
    args = cli.parse(argv, plan=True, description=__doc__.split("\n\n")[0])
    return common.step(args, ITEM, chainsource.source(requests), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
