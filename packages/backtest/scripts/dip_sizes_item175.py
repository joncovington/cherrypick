"""Item 175: the share dip ladder on six leveraged funds at three dip and recovery sizes, against random
entries, holding the fund and bills: a retest of items 26, 27, 28, 95, 129 and 135.

The declaration is research/items/item175.md; this script runs it. It reads item 26's daily bars
(`~/.cherrypick/data/research/item26/bars.db`, Yahoo's and the broker's, nothing licensed) and item
28's stored Treasury curves. Nothing is fetched.

**Fills** are item 26's `once` on daily bars: a buy or a target is met at the open when the session
opens through it, else at the level when the session's range reaches it; nothing bought in a session
sells in it; a slot freed in a session opens the next; one lot a session, at most `CAP` open. Each side
pays `COST` of the fill.

**The arms**, one per fund and size (`TQQQ-7-4`): `7-4`, `4-2` and `matched` (`MATCHED`).

**A close nobody should buy from.** A session whose close moved over `MISMATCH` away from three times its
1x fund's move (`ONE_X`) takes no new lot the next session, in the arm and in its random entries alike.

**Rows.** One per arm per session: `net` the change in the arm's marked book (cash from fills plus open
lots at the close), `bp` the budget (`CAP` lots), `financed` the same budget held in the fund at constant
dollars, `rate` the 3-month bill before the session.

**The verdict.** `RULE` is the kit's. `CONTROL_RULE` is this script's own: the arm's net must beat its
random entries (`control`). It must also stay above zero at 1.5 times the cost. An arm
passes only on all of it.

**The matrix** (reported, never judged): every dip of `MATRIX_DROPS` with every recovery of `MATRIX_GAINS`
on the six funds and five more (`MATRIX_FUNDS`), the same replay, each cell beside its own random entries.

- `study --smoke`: each fund's first `SMOKE_SESSIONS` sessions and `SMOKE_DRAWS` draws (`smoke.json`).
- `study`: the declared run (`results.json`).
"""

from __future__ import annotations

import bisect
import hashlib
import math
import random
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import NamedTuple

from cherrypick.core import progress, treasury
from cherrypick.core.home import data_dir
from cherrypick.core.robustness import drawdown_range, planned_mde

from cherrypick.backtest.study import cli, common

#: The correction log: one entry per fix to this replay, oldest first (orchestrator/studyversion.py).
REPLAY_CORRECTIONS = ()

#: The pass rule as data: one read of each fund's whole window, Holm across the eighteen arms.
RULE = {
    "t_bar": 2.0,
    "min_n": 500,
    "tail": {"per_year": 252, "resamples": 10_000, "seed": 175, "max_ratio": 2.0},
    "delta": True,
    "splits": [],
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
}

#: The random-entry check: the share of draws that did as well as the arm, at most `alpha`.
CONTROL_RULE = {"draws": 1000, "seed": 175, "alpha": 0.05, "min_lots": 30, "cost_stress": 1.5}

#: The research-queue chain: the smoke on each fund's first sessions, then the study. Nothing to fetch.
CHAIN = (
    {"step": "smoke", "kind": "script", "args": ["study", "--smoke"], "output": "{results}/smoke.json"},
    {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
)

#: Each fund's first session read (None: its first bar).
FUNDS = {"TQQQ": None, "TNA": None, "NAIL": "2017-01-03", "KORU": None, "TSLL": None, "NVDL": None}
THROUGH = "2026-10-28"
#: The 1x fund of each index fund, each fund three times it. TSLL and NVDL have none in the store.
ONE_X = {
    "TQQQ": "QQQ", "TNA": "IWM", "NAIL": "ITB", "KORU": "EWY",
    "SOXL": "SOXX", "TECL": "XLK", "SPXL": "SPY", "FAS": "XLF", "LABU": "XBI",
}  # fmt: skip
#: The matrix's funds: the judged six, then the live fund and four more, each from its first bar.
MATRIX_FUNDS = {**FUNDS, "SOXL": None, "TECL": None, "SPXL": None, "FAS": None, "LABU": None}
MATRIX_DROPS = (0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.10)
MATRIX_GAINS = (0.02, 0.03, 0.04, 0.05, 0.06, 0.08)
MATRIX_DRAWS = 50
LEVERAGE = 3
MISMATCH = 0.10
SIZES = {"7-4": (0.07, 0.04), "4-2": (0.04, 0.02)}
#: Each fund's own size: the dip it reached as often as SOXL reached 7% from 2024-01-02 to 2026-10-29,
#: and four sevenths of it.
MATCHED = {
    "TQQQ": (0.034, 0.019),
    "TNA": (0.037, 0.021),
    "NAIL": (0.054, 0.031),
    "KORU": (0.049, 0.028),
    "TSLL": (0.063, 0.036),
    "NVDL": (0.053, 0.030),
}
CAP = 3
TRANCHE = 10_000.0
BUDGET = CAP * TRANCHE
COST = 0.0005
STRESSES = (1.5, 2.0, 3.0)
DISAGREE = 0.01
SMOKE_SESSIONS = 300
SMOKE_DRAWS = 20
STORE = data_dir("research") / "item26" / "bars.db"
TREASURY = data_dir("research") / "item28" / "treasury"


class Bar(NamedTuple):
    day: str
    o: float
    h: float
    l: float  # noqa: E741 - item 26's field names
    c: float


@dataclass
class Book:
    """One replay: the marked book after each session (the first is 0) and what its lots did."""

    marks: list[float]
    bought: int = 0
    holds: list[int] = field(default_factory=list)
    still_open: int = 0


def sizes(fund: str) -> dict[str, tuple[float, float]]:
    return {**SIZES, "matched": MATCHED[fund]}


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


# --------------------------------------------------------------------------- the replay
def ladder(
    bars: list[Bar],
    drop: float,
    gain: float,
    *,
    barred: frozenset[int] = frozenset(),
    drawn: set[int] | None = None,
    cost: float = COST,
) -> Book:
    """One fund at one size. `barred` sessions take no new lot. `drawn` turns it into the control: a lot
    at the open of each drawn session, with the same target, cap and cost."""
    lots: list[tuple[float, int, str]] = []  # target, shares, bought on
    cash = 0.0
    book = Book([0.0])
    for i in range(1, len(bars)):
        bar = bars[i]
        slots = CAP - len(lots)  # a slot freed today opens the next session
        if lots:
            keep = []
            for lot in lots:
                target, shares, opened = lot
                if bar.h < target:
                    keep.append(lot)
                    continue
                cash += shares * max(bar.o, target) * (1 - cost)
                book.holds.append(_days(opened, bar.day))
            lots = keep
        px = None
        if slots > 0 and i not in barred:
            if drawn is not None:
                px = bar.o if i in drawn else None
            else:
                level = bars[i - 1].c * (1 - drop)
                px = min(bar.o, level) if bar.l <= level else None
        if px is not None and (shares := math.floor(TRANCHE / px)) >= 1:
            cash -= shares * px * (1 + cost)
            lots.append((px * (1 + gain), shares, bar.day))
            book.bought += 1
        book.marks.append(cash + bar.c * sum(x[1] for x in lots))
    book.still_open = len(lots)
    book.holds.extend(_days(x[2], bars[-1].day) for x in lots)
    return book


def control(
    bars: list[Bar], gain: float, barred: frozenset[int], entries: int, draws: int, key: str, tick=None
) -> list[float]:
    """Each draw's net: `entries` sessions at random among those the arm could buy in."""
    rng = random.Random(f"{CONTROL_RULE['seed']}:{key}")
    pool = [i for i in range(1, len(bars)) if i not in barred]
    out = []
    for _ in range(draws):
        drawn = set(rng.sample(pool, min(entries, len(pool))))
        out.append(ladder(bars, 0.0, gain, barred=barred, drawn=drawn).marks[-1])
        if tick is not None:
            tick()
    return out


def beaten_by_chance(net: float, draws: list[float]) -> float:
    """The one-sided p: the share of draws at or over the arm's net, the arm counted as one of them."""
    return (1 + sum(x >= net for x in draws)) / (1 + len(draws))


def mistrusted(bars: list[Bar], one_x: dict[str, float]) -> frozenset[int]:
    """The sessions after a close that moved over `MISMATCH` from `LEVERAGE` times the 1x fund's move."""
    out = set()
    for i in range(1, len(bars) - 1):
        a, b = one_x.get(bars[i - 1].day), one_x.get(bars[i].day)
        if a is None or b is None:
            continue
        if abs(bars[i].c / bars[i - 1].c - 1 - LEVERAGE * (b / a - 1)) > MISMATCH:
            out.add(i + 1)
    return frozenset(out)


def cell(bars: list[Bar], drop: float, gain: float, barred: frozenset[int], draws: int, key: str) -> dict:
    """One matrix cell, each money figure a percentage of the budget a year: the ladder's net, the same in
    each half of the one run, and the mean of its random entries; with its lots a year, its longest hold
    and its deepest fall as a percentage of the budget."""
    book = ladder(bars, drop, gain, barred=barred)
    n = len(bars) - 1
    half = n // 2

    def a_year(net: float, sessions: int) -> float:
        return round(100 * net / BUDGET / sessions * 252, 2)

    peak = fall = 0.0
    for mark in book.marks:
        peak = max(peak, mark)
        fall = max(fall, peak - mark)
    chance = control(bars, gain, barred, book.bought, draws, key)
    return {
        "drop": drop,
        "gain": gain,
        "net": a_year(book.marks[-1], n),
        "first_half": a_year(book.marks[half], half),
        "second_half": a_year(book.marks[-1] - book.marks[half], n - half),
        "random": a_year(sum(chance) / len(chance), n),
        "lots": round(book.bought / n * 252, 1),
        "still_open": book.still_open,
        "longest_days": max(book.holds, default=0),
        "deepest_fall": round(100 * fall / BUDGET, 1),
    }


def held_a_year(bars: list[Bar]) -> float:
    """Holding the budget in the fund at constant dollars, as a percentage of it a year."""
    moves = sum(b.c / a.c - 1 for a, b in zip(bars, bars[1:], strict=False))
    return round(100 * moves / (len(bars) - 1) * 252, 2)


def rows(bars: list[Bar], marks: list[float], rate) -> list[dict]:
    """The arm's one row per session from the second bar on."""
    out = []
    for i in range(1, len(bars)):
        a, b = bars[i - 1], bars[i]
        out.append({
            "date": b.day, "net": marks[i] - marks[i - 1], "bp": BUDGET, "days": _days(a.day, b.day),
            "rate": rate(b.day), "financed": BUDGET * (b.c / a.c - 1), "cost": None, "credit": None,
        })  # fmt: skip
    return out


# --------------------------------------------------------------------------- the data
class Inputs:
    """The sessions read and a hash of the bars and rates they came from."""

    def __init__(self, smoke: bool):
        self.smoke = smoke
        self.sessions = 0
        self._digest = hashlib.sha256()

    def saw(self, text: str) -> None:
        self._digest.update(text.encode())

    def fingerprint(self, conn=None) -> dict:
        return {"stores": [STORE.name], "sessions": self.sessions, "sha256": self._digest.hexdigest()}


class Source:
    """Item 26's bars, read-only. Nothing is planned or fetched."""

    plan = None

    def __init__(self, store: Path = STORE):
        self.store = store

    def open(self, results: Path, smoke: bool) -> tuple[Inputs, sqlite3.Connection]:
        return Inputs(smoke), sqlite3.connect(f"file:{self.store}?mode=ro", uri=True)


def years() -> range:
    return range(2008, int(THROUGH[:4]) + 1)


def whole(bar: Bar) -> bool:
    """Its low and high hold its open and close. The broker's bar before a split can carry a post-split
    open, high and low beside a right close, which would replay as a deep dip that never traded."""
    return bar.l <= min(bar.o, bar.c) + 1e-6 and bar.h >= max(bar.o, bar.c) - 1e-6


def daily(conn, symbol: str, tick=None) -> list[Bar]:
    """Item 26's merge, read a year at a time by key: the broker's bar unless missing, its close is
    over 1% from Yahoo's, or its own prices disagree (`whole`). A session with
    neither is left out."""
    sql = (
        "SELECT start, open, high, low, close FROM bars WHERE symbol = ? AND source = ? "
        "AND interval = '1d' AND start >= ? AND start < ?"
    )
    got: dict[str, dict[str, Bar]] = {"broker": {}, "yahoo": {}}
    for y in years():
        for source, into in got.items():
            for r in conn.execute(sql, (symbol, source, f"{y}-01-01", f"{y + 1}-01-01")):
                if r[0][:10] <= THROUGH:
                    into[r[0][:10]] = Bar(r[0][:10], *r[1:])
        if tick is not None:
            tick(str(y))
    broker, yahoo = got["broker"], got["yahoo"]
    out = []
    for d in sorted(set(broker) | set(yahoo)):
        b, y = broker.get(d), yahoo.get(d)
        if b and not whole(b):
            b = None
        if b or y:
            out.append(b if b and (y is None or abs(b.c / y.c - 1) <= DISAGREE) else y)
    return out


def load_rates(folder: Path = TREASURY) -> list[tuple[str, float]]:
    """(day, 3-month bill %) oldest first, from item 28's stored yearly files."""
    got = []
    for path in sorted(folder.glob("*.csv")):
        curves = treasury.parse(path.read_text(encoding="utf-8"))
        got.extend((d.isoformat(), c["3m"]) for d, c in curves if "3m" in c)
    return sorted(got)


def bill(rates: list[tuple[str, float]]):
    """The 3-month bill of the last curve strictly before a session, as a fraction."""
    days = [d for d, _ in rates]

    def rate(day: str) -> float:
        k = bisect.bisect_left(days, day)
        if not k:
            raise SystemExit(f"no 3-month bill stored before {day}")
        return rates[k - 1][1] / 100.0

    return rate


def trades(inputs: Inputs, conn, rep: progress.Reporter, rates=None) -> common.Fills:
    """Each arm's session rows, and beside them its random entries and its lots (`extra`)."""
    rates = load_rates() if rates is None else rates
    rate = bill(rates)
    draws = SMOKE_DRAWS if inputs.smoke else CONTROL_RULE["draws"]
    inputs.saw(f"rates:{rates}")
    store = {}
    wanted = [*MATRIX_FUNDS, *ONE_X.values()]
    rep.split("read", [s for s in wanted for _ in years()], unit="years")
    for symbol in wanted:

        def seen(year, symbol=symbol):
            rep.advance("read", key=symbol, current=f"{symbol} {year}")

        store[symbol] = daily(conn, symbol, seen)
    rep.split("draws", [f for f in FUNDS for _ in range(3 * draws)], unit="draws")
    cells = [(d, g) for d in MATRIX_DROPS for g in MATRIX_GAINS]
    rep.split("matrix", [f for f in MATRIX_FUNDS for _ in cells], unit="cells")
    arms, extra, matrix = {}, {}, {}
    for fund, first in MATRIX_FUNDS.items():
        bars = [b for b in store[fund] if first is None or b.day >= first]
        one_x = {b.day: b.c for b in store[ONE_X[fund]]} if fund in ONE_X else {}
        if inputs.smoke:
            bars = bars[:SMOKE_SESSIONS]
        barred = mistrusted(bars, one_x)
        inputs.saw(f"{fund}:{bars}:{sorted(barred)}")
        inputs.sessions += len(bars) - 1
        matrix[fund] = {"from": bars[0].day, "held": held_a_year(bars), "cells": []}
        for drop, gain in cells:
            key = f"{fund} {drop} {gain}"
            matrix[fund]["cells"].append(
                cell(bars, drop, gain, barred, SMOKE_DRAWS if inputs.smoke else MATRIX_DRAWS, key)
            )
            rep.advance("matrix", key=fund, current=key)
        for size, (drop, gain) in (sizes(fund) if fund in FUNDS else {}).items():
            arm = f"{fund}-{size}"
            book = ladder(bars, drop, gain, barred=barred)

            def tick(key=fund, arm=arm):
                rep.advance("draws", key=key, current=arm)

            chance = control(bars, gain, barred, book.bought, draws, arm, tick)
            net = book.marks[-1]
            arms[arm] = rows(bars, book.marks, rate)
            extra[arm] = {
                "drop": drop,
                "gain": gain,
                "lots": book.bought,
                "still_open": book.still_open,
                "longest_days": max(book.holds, default=0),
                "barred_sessions": [bars[i].day for i in sorted(barred)],
                "net_at_cost_times": {
                    str(k): round(ladder(bars, drop, gain, barred=barred, cost=k * COST).marks[-1], 2)
                    for k in STRESSES
                },
                "random_mean": round(sum(chance) / len(chance), 2),
                "p": beaten_by_chance(net, chance),
            }
    if not any(x["lots"] for x in extra.values()):
        raise SystemExit("item 175: no arm bought a lot")
    return common.Fills(arms, extra={"control": extra, "matrix": matrix})


# --------------------------------------------------------------------------- the verdict
def report(got: list[dict]) -> dict:
    """Beside the verdict for one arm: its sessions, its net, holding's, its deepest fall, and the
    smallest mean a session its own spread could show."""
    total = peak = fall = 0.0
    for r in got:
        total += r["net"]
        peak = max(peak, total)
        fall = max(fall, peak - total)
    return {
        "sessions": len(got),
        "net": round(total, 2),
        "held": round(sum(r["financed"] for r in got), 2),
        "drawdown_share_of_budget": round(fall / BUDGET, 4),
        "drawdown_range": drawdown_range([r["net"] for r in got], sessions=len(got), horizon=252),
        "detectable_per_session": planned_mde([r["net"] for r in got], len(got)),
    }


def both(word: str, why: str, chance: dict) -> tuple[str, str]:
    """The kit's word joined with this script's checks: a pass needs every one, and a fail stands."""
    if chance["lots"] < CONTROL_RULE["min_lots"]:
        note = f"{chance['lots']} lots, under the {CONTROL_RULE['min_lots']} the random-entry check needs"
        return ("fail" if word == "fail" else "no verdict"), f"{why}; {note}"
    if chance["net_at_cost_times"][str(CONTROL_RULE["cost_stress"])] <= 0:
        return "fail", f"{why}; loses money at {CONTROL_RULE['cost_stress']} times the cost"
    if chance["p"] <= CONTROL_RULE["alpha"]:
        return word, f"{why}; beats random entries (p {chance['p']:.3f})"
    return "fail", f"{why}; does not beat random entries (p {chance['p']:.3f})"


def result_doc(arms: dict[str, list[dict]], extra: dict) -> dict:
    doc = common.result_doc(175, RULE, arms, report)
    for arm, block in doc["arms"].items():
        block["kit_verdict"] = block["verdict"]
        block["verdict"], block["why"] = both(block["verdict"], block["why"], extra["control"][arm])
    doc["verdict"] = {arm: block["verdict"] for arm, block in doc["arms"].items()}
    doc["control_rule"] = CONTROL_RULE
    doc["control"] = extra["control"]
    doc["matrix"] = {"reading": "reported, never judged", "funds": extra["matrix"]}
    doc["spec"] = {
        "funds": FUNDS, "through": THROUGH, "cap": CAP, "tranche": TRANCHE, "cost": COST,
        "stresses": STRESSES, "mismatch": MISMATCH,
    }  # fmt: skip
    return doc


def main(argv: list[str] | None = None) -> int:
    """`study` (`--smoke`, `--out`), run by the kit (`common.step`) on item 26's bars."""
    args = cli.parse(argv, plan=False, description=__doc__.split("\n\n")[0])
    return common.step(args, 175, Source(), trades=trades, result_doc=result_doc)


if __name__ == "__main__":
    sys.exit(main())
