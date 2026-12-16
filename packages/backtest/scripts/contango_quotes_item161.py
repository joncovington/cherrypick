"""Item 161: contango's rule at real fund quotes, the prior close's ratio filled at 15:50, from 2021.

The declaration is research/items/item161.md; this script runs it. It reads the stock minute store
(`stock_minutes.db`, `cherrypick.backtest.stockfetch`): SVXY's and SHV's bid and ask each minute from
2021-01-04, as served. Results are derived from licensed data and stay under the backtest results
directory, never the repo.

**The rules are the module's, imported.** Which fund an arm holds comes from
`cherrypick.contango.regime.target_state` at each arm's thresholds, and the decision window from
`cherrypick.contango.clock.decision_window` (ten minutes before the close, eight minutes long). The
signal is the PRIOR session's ratio of the exchange's VIX and VIX3M closes (the public daily files),
since no store holds VIX3M by the minute before 2026-08. `vix9d-exit` also needs that session's
VIX9D/VIX below 1.0 and `rv-gate` VIX above SPX's 10-session realised volatility through that
session; an arm whose gate does not clear holds SHV.

**Fills.** Each session, at the first minute in the window where both funds hold a usable quote: a
switch sells the held fund at its bid and buys the other at its ask, so the cost is half the quoted
spread each side and nothing else. The book is marked at the held fund's bid at that minute. A half
day takes no switch (the suite trades no half day) and is marked at its own window. Prices are split
adjusted (`study.splits`), so a share count carries across SVXY's 2024-04-11 split; SHV's
distributions (the technicals store's `dividends`) are credited on the ex-date and reinvested at that
session's mark.

**Rows.** One per arm per session: `net` the change in the book's mark since the previous session,
`bp` the book at the previous mark (the capital at risk), `days`, `rate` the 3-month bill, and
`financed` holding SVXY over the same session on the same capital (the delta bar's comparison). A
session with no signal or no usable minute holds what it held and is counted skipped.

**Reported beside, never judged:** holding SVXY's own line; the same arms on the SAME session's close
ratio, filled at the first usable minute at or after 16:15 (the exchange's close); and each arm's
switches, whipsaws, share of sessions in SVXY, spread paid and deepest drawdown.

- `study --smoke`: 2021-01-04 to 2021-03-31, judged by nothing (`smoke.json`).
- `study`: every stored session, judged by RULE (`results.json`).
"""

from __future__ import annotations

import bisect
import csv
import hashlib
import json
import math
import sqlite3
import sys
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from cherrypick.core import calendar as cal
from cherrypick.core import home, progress, treasury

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
    "tail": {"per_year": "sample", "resamples": 10_000, "seed": 161, "max_ratio": 2.0},
    "delta": True,
    "splits": "yearly",
    "years": {
        "declared": "2026-12-15",
        "min_trades": 100,
        "baseline": "control",
        "forward": {"sessions": 120, "min_trades": 120, "kill_z": -2.0, "drift_z": -1.0},
    },
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
    "coverage": {"max_skipped_share": 0.05},
}

RISK, CASH = "SVXY", "SHV"
FUNDS = (RISK, CASH)

#: arm: the module's thresholds and its gate (None, "vix9d" or "rv").
ARMS = {
    "control": ({"enter_below": 0.97, "exit_at_or_above": 0.97}, None),
    "flipexit": ({"enter_below": 0.97, "exit_at_or_above": 1.0}, None),
    "vix9d-exit": ({"enter_below": 0.97, "exit_at_or_above": 0.97}, "vix9d"),
    "rv-gate": ({"enter_below": 0.97, "exit_at_or_above": 0.97}, "rv"),
}

#: The declared constants.
SPEC = {
    "start_book": 10_000.0,
    "vix9d_max": 1.0,
    "rv_sessions": 10,
    "after_close": ("16:15", "20:00"),
    "whipsaw_sessions": 5,
    "rate_stale_days": 10,
}

#: A gate that does not clear reads as this ratio: above every exit, so the arm holds SHV.
OFF = 99.0

FIRST = "2021-01-04"
SMOKE_THROUGH = "2021-03-31"

#: The research-queue chain: the store is kept current nightly, so the smoke and then the study.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)

NY = ZoneInfo("America/New_York")


# --------------------------------------------------------------------------- signals (pure)
def realised_vol(closes: list[float]) -> float | None:
    """The sample standard deviation of the log returns of `closes`, times the square root of 252,
    times 100: volatility points beside VIX."""
    if len(closes) < 3 or any(c <= 0 for c in closes):
        return None
    rets = [math.log(b / a) for a, b in zip(closes, closes[1:], strict=False)]
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(var * 252) * 100.0


def realised_series(spx: dict[str, float], sessions: int) -> dict[str, float]:
    """Realised volatility at each SPX close that has `sessions` returns before it, on SPX's own dates."""
    days = sorted(spx)
    out = {}
    for i in range(sessions, len(days)):
        v = realised_vol([spx[d] for d in days[i - sessions : i + 1]])
        if v is not None:
            out[days[i]] = v
    return out


def signals(gate: str | None, inputs: dict[str, dict[str, float]]) -> dict[str, float]:
    """Each close's signal for an arm: VIX/VIX3M when its gate clears, `OFF` when it does not. A close
    missing an input the arm reads has no signal."""
    vix, v3m = inputs["vix"], inputs["vix3m"]
    rv = realised_series(inputs["spx"], SPEC["rv_sessions"]) if gate == "rv" else {}
    out = {}
    for d, v in vix.items():
        if not v3m.get(d):
            continue
        r = v / v3m[d]
        if gate == "vix9d":
            if d not in inputs["vix9d"]:
                continue
            r = r if inputs["vix9d"][d] / v < SPEC["vix9d_max"] else OFF
        elif gate == "rv":
            if d not in rv:
                continue
            r = r if v > rv[d] else OFF
        out[d] = r
    return out


def target(arm: str, sig: float, held: str | None) -> str:
    """The fund the module's rule holds on `sig`, given what the arm holds now."""
    from cherrypick.contango import regime

    state = regime.target_state(sig, {RISK: regime.RISK, CASH: regime.CASH}.get(held), ARMS[arm][0])
    return RISK if state == regime.RISK else CASH


# --------------------------------------------------------------------------- the replay (pure)
def usable(q) -> bool:
    return q is not None and q[0] is not None and q[1] is not None and 0 < q[0] <= q[1]


def replay(days, sig_of: dict[str, dict[str, float]], *, same_day: bool = False, start: float | None = None):
    """Run every arm and holding SVXY over `days`: (session, prior, {fund: (bid, ask) or None},
    dividend per SHV share or 0, half day) in order, quotes split adjusted. `sig_of` is each arm's
    signal by close; the session reads its prior close's, or its own with `same_day`. Returns
    {"rows": {arm: [rows]}, "skipped": {arm: [sessions]}, "books": {arm: book}, "hold": [marks]}."""
    start = SPEC["start_book"] if start is None else start
    books = {a: {"held": None, "shares": 0.0, "cash": start, "mark": start, "switches": [], "spread": 0.0,
                 "in_risk": 0, "peak": start, "drawdown": 0.0} for a in sig_of}  # fmt: skip
    hold = {"shares": 0.0, "cash": start, "mark": start, "peak": start, "drawdown": 0.0}
    rows = {a: [] for a in sig_of}
    skipped = {a: [] for a in sig_of}
    marks = []
    for i, (s, prior, q, div, half) in enumerate(days):
        # Holding SVXY: bought at the first usable ask, marked at the bid.
        h_before = hold["mark"]
        if usable(q.get(RISK)):
            bid, ask = q[RISK]
            if hold["cash"]:
                hold["shares"], hold["cash"] = hold["cash"] / ask, 0.0
            hold["mark"] = hold["shares"] * bid
        h_ret = hold["mark"] / h_before - 1.0 if h_before else 0.0
        _peak(hold)
        marks.append((s, hold["mark"]))
        for a, book in books.items():
            before = book["mark"]
            if div and book["held"] == CASH and usable(q.get(CASH)):
                book["shares"] += book["shares"] * div / q[CASH][0]
            sig = sig_of[a].get(s if same_day else prior)
            both = usable(q.get(RISK)) and usable(q.get(CASH))
            if sig is None or not both:
                skipped[a].append(s)
            elif not half:
                want = target(a, sig, book["held"])
                if want != book["held"]:
                    value = book["cash"] + (book["shares"] * q[book["held"]][0] if book["held"] else 0.0)
                    bid, ask = q[want]
                    book["shares"], book["cash"], book["held"] = value / ask, 0.0, want
                    book["spread"] += book["shares"] * (ask - bid)
                    book["switches"].append(i)
            held_q = q.get(book["held"]) if book["held"] else None
            if book["held"] is None:
                book["mark"] = book["cash"]
            elif usable(held_q):
                book["mark"] = book["shares"] * held_q[0]
            book["in_risk"] += book["held"] == RISK
            _peak(book)
            rows[a].append(
                {"date": s, "net": book["mark"] - before, "bp": before, "financed": before * h_ret}
            )
    return {"rows": rows, "skipped": skipped, "books": books, "hold": marks}


def _peak(book: dict) -> None:
    book["peak"] = max(book["peak"], book["mark"])
    book["drawdown"] = min(book["drawdown"], book["mark"] / book["peak"] - 1.0)


def whipsaws(switch_at: list[int], within: int) -> int:
    """Switches undone within `within` sessions."""
    return sum(1 for a, b in zip(switch_at, switch_at[1:], strict=False) if b - a <= within)


def book_report(result: dict, sessions: int) -> dict:
    """Per arm: switches, whipsaws, share of sessions in SVXY, spread paid, final book, deepest drawdown."""
    out = {}
    for a, b in result["books"].items():
        out[a] = {
            "switches": len(b["switches"]),
            "whipsaws": whipsaws(b["switches"], SPEC["whipsaw_sessions"]),
            "share_in_svxy": round(b["in_risk"] / sessions, 4) if sessions else None,
            "spread_paid": round(b["spread"], 2),
            "final_book": round(b["mark"], 2),
            "max_drawdown": round(b["drawdown"], 4),
            "skipped": len(result["skipped"][a]),
        }
    return out


# --------------------------------------------------------------------------- the store
def _ts(session: str, hhmm: str) -> float:
    h, mm = (int(x) for x in hhmm.split(":"))
    return datetime.combine(date.fromisoformat(session), time(h, mm), NY).timestamp()


def window(session: str) -> tuple[str, str]:
    """The module's decision window on a session, as (first, end) clock times."""
    from cherrypick.contango import clock

    lo, hi = clock.decision_window(date.fromisoformat(session))
    return f"{lo // 60:02d}:{lo % 60:02d}", f"{hi // 60:02d}:{hi % 60:02d}"


def first_quote(conn, fund: str, session: str, lo: str, hi: str):
    """(minute, bid, ask) for each usable quote in [lo, hi), by one seek on the key."""
    rows = conn.execute(
        "SELECT ts, bid, ask FROM stock_quotes WHERE symbol = ? AND session = ? AND ts >= ? AND ts < ? "
        "ORDER BY ts",
        (fund, session, _ts(session, lo), _ts(session, hi)),
    ).fetchall()
    return [(ts, b, a) for ts, b, a in rows if usable((b, a))]


def both_at(conn, session: str, lo: str, hi: str, f: dict[str, float]) -> dict:
    """The two funds' quotes at the first minute in [lo, hi) where both are usable, split adjusted;
    a fund absent at every such minute is None."""
    got = {fund: first_quote(conn, fund, session, lo, hi) for fund in FUNDS}
    by_minute = [{int(ts // 60): (b, a) for ts, b, a in got[fund]} for fund in FUNDS]
    common_minutes = sorted(by_minute[0].keys() & by_minute[1].keys())
    if not common_minutes:
        return dict.fromkeys(FUNDS)
    k = common_minutes[0]
    return {fund: tuple(x * f[fund] for x in by_minute[j][k]) for j, fund in enumerate(FUNDS)}


def stored_sessions(conn, first: str, through: str) -> list[str]:
    """The calendar's sessions from `first` through the last one both funds hold complete."""
    lasts = []
    for fund in FUNDS:
        row = conn.execute(
            "SELECT session FROM stock_days WHERE symbol = ? AND status = 'complete' "
            "ORDER BY session DESC LIMIT 1",
            (fund,),
        ).fetchone()
        if row is None:
            return []
        lasts.append(row[0])
    last = min(*lasts, through)
    out, d = [], date.fromisoformat(first)
    d = d if cal.is_trading_day(d) else cal.next_trading_day(d)
    while d.isoformat() <= last:
        out.append(d.isoformat())
        d = cal.next_trading_day(d)
    return out


def read_days(conn, sessions: list[str], rep: progress.Reporter, dividends: dict[str, float], calendar=None):
    """Two day lists in step, the module's window and after the close: (session, prior, quotes,
    dividend, half day) each."""
    f = {}
    for fund in FUNDS:
        factors = study_splits.split_factors(sessions, study_splits.splits_for(fund, calendar))
        f[fund] = dict(zip(sessions, factors, strict=True))
    rep.split("sessions", [fund for _ in sessions for fund in FUNDS], unit="days")
    window_days, close_days = [], []
    for s in sessions:
        prior = cal.previous_trading_day(date.fromisoformat(s)).isoformat()
        half = cal.is_early_close(date.fromisoformat(s))
        fs = {fund: f[fund][s] for fund in FUNDS}
        window_days.append((s, prior, both_at(conn, s, *window(s), fs), dividends.get(s, 0.0), half))
        rep.advance("sessions", key=RISK, current=s)
        close_days.append((s, prior, both_at(conn, s, *SPEC["after_close"], fs), dividends.get(s, 0.0), half))
        rep.advance("sessions", key=CASH, current=s)
    return window_days, close_days


def session_rows(result: dict, rate) -> dict[str, list[dict]]:
    """The replay's rows with `days` and `rate` filled."""
    out = {}
    for a, rows in result["rows"].items():
        prev = None
        out[a] = []
        for r in rows:
            prior = prev or cal.previous_trading_day(date.fromisoformat(r["date"])).isoformat()
            days = (date.fromisoformat(r["date"]) - date.fromisoformat(prior)).days
            out[a].append({**r, "net": round(r["net"], 4), "financed": round(r["financed"], 4),
                           "days": days, "rate": rate(r["date"])})  # fmt: skip
            prev = r["date"]
    return out


# --------------------------------------------------------------------------- inputs off the store
def index_inputs() -> dict[str, dict[str, float]]:
    """VIX, VIX3M, VIX9D and SPX closes from the exchange's public daily files."""
    from cherrypick.overview import files

    def close(name):
        return {
            d.isoformat(): v for d, v in files.parse_cboe(files.cboe_path(name).read_text(encoding="utf-8"))
        }

    return {"vix": close("VIX"), "vix3m": close("VIX3M"), "vix9d": close("VIX9D"), "spx": close("SPX")}


def shv_dividends() -> dict[str, float]:
    """SHV's distributions by ex-date (the technicals store)."""
    from cherrypick.technicals import paths as tpaths

    conn = sqlite3.connect(f"file:{tpaths.history_db()}?mode=ro", uri=True)
    try:
        return dict(
            conn.execute("SELECT ex_date, amount FROM dividends WHERE symbol = ?", (CASH,)).fetchall()
        )
    finally:
        conn.close()


def bill_reader(fred_path: Path | None = None):
    """The 3-month bill on a session: `core.treasury` before it, else FRED's DGS3MO (item 129's); stale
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
    stale = SPEC["rate_stale_days"]

    def rate(session: str) -> float:
        if session in seen:
            return seen[session]
        got = treasury.yield_before(session, "3m")
        if got is not None and (date.fromisoformat(session) - got[0]).days <= stale:
            seen[session] = got[1] / 100.0
            return seen[session]
        k = bisect.bisect_left(days, session) - 1
        if k < 0 or (date.fromisoformat(session) - date.fromisoformat(days[k])).days > stale:
            raise SystemExit(f"no 3-month bill within {stale} days before {session}")
        seen[session] = fred[k][1] / 100.0
        return seen[session]

    return rate


# --------------------------------------------------------------------------- the run
def trades(
    conn, rep, *, through: str, rate, inputs: dict, dividends: dict, calendar=None, first: str = FIRST
) -> dict:
    """One pass over every stored session through `through`: the judged run's rows and coverage, and
    the after-close run beside it."""
    sessions = stored_sessions(conn, first, through)
    window_days, close_days = read_days(conn, sessions, rep, dividends, calendar)
    sig_of = {a: signals(gate, inputs) for a, (_, gate) in ARMS.items()}
    judged = replay(window_days, sig_of)
    beside = replay(close_days, sig_of, same_day=True)
    arms = session_rows(judged, rate)
    coverage = {a: {"eligible": list(sessions), "skipped": judged["skipped"][a]} for a in arms}
    return {"arms": arms, "coverage": coverage, "sessions": sessions, "judged": judged, "beside": beside}


def fingerprint(conn, sessions: list[str]) -> dict:
    """The store days read: symbol, session, minutes and when fetched (no price), hashed."""
    if not sessions:
        return {"days": 0, "sha256": None}
    rows = conn.execute(
        "SELECT symbol, session, status, rows, fetched_at FROM stock_days WHERE symbol IN (?, ?) "
        "AND session >= ? AND session <= ? ORDER BY symbol, session",
        (*FUNDS, sessions[0], sessions[-1]),
    ).fetchall()
    blob = json.dumps([list(r) for r in rows]).encode()
    return {"days": len(rows), "sha256": hashlib.sha256(blob).hexdigest()}


def report(rows: list[dict]) -> dict:
    """Beside the verdict for one arm, over the rows its verdict read: sessions and net."""
    return {"sessions": len(rows), "net": round(sum(r["net"] for r in rows), 2)}


def result_doc(
    arms: dict[str, list[dict]], coverage: dict | None = None, sessions: list[str] | None = None
) -> dict:
    """The kit's verdict block judged by RULE with each arm's `why`, and what is reported beside it."""
    if coverage is None:
        coverage = {a: {"eligible": [r["date"] for r in rs], "skipped": []} for a, rs in arms.items()}
    if sessions is None:
        sessions = sorted({r["date"] for rs in arms.values() for r in rs})
    block = study_run.with_reasons(kit_rule.evaluate(RULE, arms, coverage=coverage, sessions=sessions))
    doc = {"licence": "derived from licensed vendor data: never commit or publish", "item": 161, **block}
    doc["reported"] = study_run.reported_beside(block, arms, RULE["splits"], report)
    doc["long_run"] = study_run.long_run(block, arms, RULE["splits"])
    return doc


def store_conn():
    from cherrypick.backtest import paths, settings

    db = paths.vendor_dir(settings.load()) / "stock_minutes.db"
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


class Inputs:
    """The sessions the run reads and the store days' fingerprint."""

    def __init__(self, sessions: list[str], smoke: bool):
        self.sessions, self.smoke = sessions, smoke

    def fingerprint(self, conn) -> dict:
        return fingerprint(conn, self.sessions)


class Source:
    """Item 161's source for `common.step`: the stock minute store, read-only. Nothing is planned."""

    plan = None

    def open(self, results: Path, smoke: bool) -> tuple[Inputs, sqlite3.Connection]:
        conn = store_conn()
        through = SMOKE_THROUGH if smoke else "9999-12-31"
        return Inputs(stored_sessions(conn, FIRST, through), smoke), conn


def kit_trades(rate, inputs_fn=index_inputs, dividends_fn=shv_dividends):
    """`trades` as the kit calls it, as `Fills`."""

    def run_it(inputs: Inputs, conn, rep) -> common.Fills:
        through = SMOKE_THROUGH if inputs.smoke else "9999-12-31"
        run = trades(conn, rep, through=through, rate=rate, inputs=inputs_fn(), dividends=dividends_fn())
        if not any(b["switches"] for b in run["judged"]["books"].values()):
            raise SystemExit("item 161: no arm bought a fund")
        return common.Fills(run["arms"], extra={"run": run})

    return run_it


def full_doc(arms: dict[str, list[dict]], *, extra: dict) -> dict:
    """The result: RULE's verdict over the run's coverage, and what is reported beside it."""
    run = extra["run"]
    doc = result_doc(arms, run["coverage"], run["sessions"])
    n = len(run["sessions"])
    hold = run["judged"]["hold"]
    doc["hold_svxy"] = {"final_book": round(hold[-1][1], 2) if hold else None}
    doc["books"] = book_report(run["judged"], n)
    doc["after_close"] = book_report(run["beside"], n)
    doc["spec"] = {**SPEC, "after_close": list(SPEC["after_close"]), "funds": list(FUNDS),
                   "arms": {a: {"thresholds": p, "gate": g} for a, (p, g) in ARMS.items()}}  # fmt: skip
    return doc


def rows_file(arms: dict[str, list[dict]], doc: dict) -> list[dict]:
    """The rows file beside the result (`study.rows`): each arm's history rows."""
    before = RULE["years"]["declared"]
    days = sorted(r["date"] for rows in arms.values() for r in rows if r["date"] < before)
    span = {"from": days[0], "through": days[-1]} if days else {"from": "", "through": ""}
    return kit_rows.lines(
        study="item161", block=doc, inputs=doc["inputs"], by_fill={"model": arms}, verdict_fill="model",
        judged=span,
    )  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    """`study` (`--smoke`, `--out`), run by the kit (`common.step`) on the stock minute store."""
    args = cli.parse(argv, plan=False, description=__doc__.split("\n\n")[0])
    return common.step(
        args, 161, Source(), trades=kit_trades(bill_reader()), result_doc=full_doc,
        rows_file=lambda got, doc: rows_file(got.model, doc),
    )  # fmt: skip


if __name__ == "__main__":
    sys.exit(main())
