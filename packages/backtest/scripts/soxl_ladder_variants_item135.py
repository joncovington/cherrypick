"""Item 135: SOXL alone, the share ladder with four changes, against holding the fund: a retest of
items 27 and 129.

The declaration is research/edge-hypotheses-plan.md section 135; this script runs it. It reads item
28's daily bars (`~/.cherrypick/data/research/item28/bars.db`, Yahoo's and the broker's, nothing
licensed) and rebuilds SOXL from SOXX with item 28's `rebuild` (3x the 1x fund's total return, less
the fee and the financing), from SOXX's first bar. Nothing is fetched.

**Fills** are item 26's on daily bars: a level or target is met at the open when the session opens
through it, else at the level when the session's range reaches it; nothing bought in a session sells
in it; a slot freed in a session opens the next; one lot a session. Each side pays `COST` of the fill.

**The arms**, each item 26's `once-3` (a lot of `TRANCHE` when the low reaches 7% under the previous
close, sold at 4% over its fill, at most 3 open) with one change, and `hold`:
- `once-3`: the base, unchanged.
- `trend`: no new lot while SOXX's previous close is under its 200-session average (none until it has
  200 closes). Item 27's arm.
- `time-120`: a lot older than 120 calendar days at a session's open sells at that open. Item 27's arm.
- `atr`: the level is the previous close less 1x the 20-session average true range (none until 20).
- `core-50`: half the budget held in SOXL at constant dollars, the other half `once-3` at half the
  tranche.
- `hold`: the whole budget in SOXL at constant dollars, no cost: the delta bar's baseline.

**Rows.** One per arm per session: `net` the change in the arm's marked book that session (cash from
fills plus open lots at the close), `bp` the budget (3 tranches), `days` the calendar days since the
previous session, `rate` the 3-month bill (item 28's stored curves), `financed` the `hold` arm's net.

- `study --smoke`: SMOKE_THROUGH's sessions, judged by nothing (`smoke.json`); refused unless a lot
  was bought.
- `study`: the declared run (`results.json`), one run cut at 2020-01-01.
"""

from __future__ import annotations

import hashlib
import importlib.util
import math
import sqlite3
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from cherrypick.core import progress
from cherrypick.core.home import data_dir

from cherrypick.backtest.study import cli, common

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data: the suite's split (design to 2019, holdout from 2020), Holm across the arms.
RULE = {
    "t_bar": 2.0,
    "min_n": 1000,
    "holdout_min_n": 500,
    "tail": {"per_year": 252, "resamples": 10_000, "seed": 135},
    "delta": True,
    "splits": ["2020-01-01"],
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
}

#: The research-queue chain: the smoke on the first sessions, then the study. Nothing to fetch.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)

FUND, ONE_X, LEVERAGE = "SOXL", "SOXX", 3
DROP, GAIN, CAP = 0.07, 0.04, 3
TRANCHE = 10_000.0
BUDGET = CAP * TRANCHE
COST = 0.0005
TREND_SESSIONS = 200
TIME_STOP_DAYS = 120
ATR_SESSIONS, ATR_MULT = 20, 1.0
CORE_SHARE = 0.5
HOLD = "hold"
ARMS = ("once-3", "trend", "time-120", "atr", "core-50", HOLD)
SMOKE_THROUGH = "2004-06-30"
STORE = data_dir("research") / "item28" / "bars.db"
ROOT_SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"


def _item28():
    sys.path.insert(0, str(ROOT_SCRIPTS))
    spec = importlib.util.spec_from_file_location(
        "share_ladder_item28", ROOT_SCRIPTS / "share_ladder_item28.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["share_ladder_item28"] = module
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------- the replay
@dataclass
class Bar:
    start: str
    o: float
    h: float
    l: float  # noqa: E741 - item 26's field names
    c: float


@dataclass
class Lot:
    price: float
    shares: int
    opened: str
    target: float


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days


def atr(bars: list, i: int, n: int = ATR_SESSIONS) -> float | None:
    """The average true range of the `n` sessions before session `i`."""
    if i < n + 1:
        return None
    tr = [max(bars[j].h, bars[j - 1].c) - min(bars[j].l, bars[j - 1].c) for j in range(i - n, i)]
    return sum(tr) / n


def trend_ok(one_x: list[float | None], i: int, n: int = TREND_SESSIONS) -> bool:
    """SOXX's previous close at or over its `n`-session average (closes before session `i`)."""
    window = one_x[max(0, i - n) : i]
    if len(window) < n or any(x is None for x in window):
        return False
    return window[-1] >= sum(window) / n


def ladder(
    bars: list, arm: str, one_x: list[float | None], tranche: float = TRANCHE
) -> tuple[list[float], int]:
    """The ladder arm's marked book each session (index-aligned with `bars`; the first is 0), and the
    lots it bought."""
    lots: list[Lot] = []
    cash = 0.0
    book = [0.0]
    bought = 0
    for i in range(1, len(bars)):
        bar, prev = bars[i], bars[i - 1]
        n_before = len(lots)
        keep = []
        for lot in lots:
            if arm == "time-120" and _days(lot.opened, bar.start) > TIME_STOP_DAYS:
                px = bar.o
            elif bar.o >= lot.target:
                px = bar.o
            elif bar.h >= lot.target:
                px = lot.target
            else:
                keep.append(lot)
                continue
            cash += lot.shares * px * (1 - COST)
        lots = keep
        slots = CAP - n_before
        level = None
        if slots > 0:
            if arm == "atr":
                a = atr(bars, i)
                level = None if a is None else prev.c - ATR_MULT * a
            elif arm != "trend" or trend_ok(one_x, i):
                level = prev.c * (1 - DROP)
        if level is not None and level > 0 and bar.l <= level:
            px = min(bar.o, level)
            shares = math.floor(tranche / px)
            if shares >= 1:
                cash -= shares * px * (1 + COST)
                lots.append(Lot(px, shares, bar.start, px * (1 + GAIN)))
                bought += 1
        book.append(cash + sum(x.shares * bar.c for x in lots))
    return book, bought


def hold_nets(bars: list, budget: float = BUDGET) -> list[float]:
    """`budget` in the fund at constant dollars: each session's net (the first is 0)."""
    return [0.0] + [budget * (bars[i].c / bars[i - 1].c - 1) for i in range(1, len(bars))]


def session_rows(bars: list, one_x: list[float | None], rate, rep=None) -> dict[str, list[dict]]:
    """Each arm's one row per session from the second bar on."""
    hold = hold_nets(bars)
    books = {}
    for arm in ARMS:
        if arm == HOLD:
            continue
        if arm == "core-50":
            half, _ = ladder(bars, "once-3", one_x, TRANCHE * (1 - CORE_SHARE))
            books[arm] = (half, CORE_SHARE)
        else:
            books[arm] = (ladder(bars, arm, one_x)[0], 0.0)
    out: dict[str, list[dict]] = {a: [] for a in ARMS}
    for i in range(1, len(bars)):
        day, days = bars[i].start[:10], _days(bars[i - 1].start, bars[i].start)
        r = rate(day)
        base = {"bp": BUDGET, "days": days, "rate": r, "financed": hold[i], "cost": None, "credit": None}
        for arm, (book, core) in books.items():
            out[arm].append({"date": day, "net": book[i] - book[i - 1] + core * hold[i], **base})
        out[HOLD].append({"date": day, "net": hold[i], **base})
        if rep is not None:
            rep.advance("sessions", key=FUND, current=day)
    return out


# --------------------------------------------------------------------------- the kit
class Inputs:
    """The sessions read and a hash of the bars and rates they came from."""

    def __init__(self, smoke: bool):
        self.smoke = smoke
        self.sessions: list[str] = []
        self._digest = hashlib.sha256()

    def saw(self, text: str) -> None:
        self._digest.update(text.encode())

    def fingerprint(self, conn=None) -> dict:
        return {
            "stores": [str(STORE.name)],
            "sessions": len(self.sessions),
            "sha256": self._digest.hexdigest(),
        }


class Source:
    """Item 28's bars, read-only. Nothing is planned or fetched."""

    plan = None

    def __init__(self, store: Path = STORE):
        self.store = store

    def open(self, results: Path, smoke: bool) -> tuple[Inputs, sqlite3.Connection]:
        return Inputs(smoke), sqlite3.connect(f"file:{self.store}?mode=ro", uri=True)


def _years(conn, symbol: str) -> list[int]:
    first, last = conn.execute(
        "SELECT MIN(date), MAX(date) FROM adjclose WHERE symbol = ?", (symbol,)
    ).fetchone()
    return list(range(int(first[:4]), int(last[:4]) + 1)) if first else []


def read_bars(conn, symbol: str, rep) -> tuple[list, dict[str, float]]:
    """Item 26's merged daily bars (`merge_daily`) and the adjusted closes, read a year at a time by
    key, each year counted."""
    sl = _item28().sl
    years = _years(conn, symbol)
    rep.split("read", [symbol for _ in years], unit="years")
    broker: dict = {}
    yahoo: dict = {}
    adj: dict[str, float] = {}
    for y in years:
        lo, hi = f"{y}-01-01", f"{y + 1}-01-01"
        for source, into in (("broker", broker), ("yahoo", yahoo)):
            for r in conn.execute(
                "SELECT start, open, high, low, close FROM bars WHERE symbol = ? AND source = ? "
                "AND interval = '1d' AND start >= ? AND start < ?",
                (symbol, source, lo, hi),
            ):
                into[r[0]] = sl.Bar(*r)
        sql = "SELECT date, adjclose FROM adjclose WHERE symbol = ? AND date >= ? AND date < ?"
        adj.update(conn.execute(sql, (symbol, lo, hi)).fetchall())
        rep.advance("read", key=symbol, current=str(y))
    return sl.merge_daily(broker, yahoo), adj


def series(conn, rates: list[tuple[str, float]], rep) -> tuple[list, list[float | None]]:
    """The rebuilt SOXL bars and SOXX's close on each of their sessions."""
    under, adj = read_bars(conn, ONE_X, rep)
    rebuilt, _ = _item28().rebuild(under, adj, LEVERAGE, rates, start=under[0].start)
    closes = {b.start: b.c for b in under}
    bars = [Bar(b.start, b.o, b.h, b.l, b.c) for b in rebuilt]
    return bars, [closes.get(b.start) for b in bars]


def bill(rates: list[tuple[str, float]]):
    s28 = _item28()
    return lambda day: s28.rate_before(rates, day) / 100.0


def trades(inputs: Inputs, conn, rep: progress.Reporter, rates=None) -> dict[str, list[dict]]:
    """Each arm's session rows over the rebuilt history (the smoke through SMOKE_THROUGH)."""
    rates = _item28().load_rates() if rates is None else rates
    bars, one_x = series(conn, rates, rep)
    if inputs.smoke:
        keep = [i for i, b in enumerate(bars) if b.start[:10] <= SMOKE_THROUGH]
        bars, one_x = bars[: len(keep)], one_x[: len(keep)]
    for b in bars:
        inputs.saw(f"{b.start[:10]},{b.o:.6f},{b.h:.6f},{b.l:.6f},{b.c:.6f};")
    inputs.saw(f"rates:{len(rates)}")
    inputs.sessions = [b.start[:10] for b in bars[1:]]
    rep.split("sessions", [FUND for _ in inputs.sessions], unit="days")
    arms = session_rows(bars, one_x, bill(rates), rep)
    if inputs.smoke and not ladder(bars, "once-3", one_x)[1]:
        raise SystemExit("item 135 smoke: the base arm bought no lot")
    return arms


def report(rows: list[dict]) -> dict:
    """Beside the verdict for one arm, over the rows its verdict read: sessions and net."""
    return {"sessions": len(rows), "net": round(sum(r["net"] for r in rows), 2)}


def result_doc(arms: dict[str, list[dict]]) -> dict:
    doc = common.result_doc(135, RULE, arms, report)
    doc["spec"] = {
        "fund": FUND, "one_x": ONE_X, "leverage": LEVERAGE, "drop": DROP, "gain": GAIN, "cap": CAP,
        "tranche": TRANCHE, "cost": COST, "trend_sessions": TREND_SESSIONS,
        "time_stop_days": TIME_STOP_DAYS, "atr": [ATR_SESSIONS, ATR_MULT], "core_share": CORE_SHARE,
    }  # fmt: skip
    return doc


def main(argv: list[str] | None = None) -> int:
    """`study` (`--smoke`, `--out`), run by the kit (`common.step`) on item 28's bars."""
    args = cli.parse(argv, plan=False, description=__doc__.split("\n\n")[0])
    return common.step(args, 135, Source(), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
