"""A declared pass rule as data, and the verdict block it produces (#1069, with #1077's cut).

A study script declares its rule as a module-level `RULE` literal, committed with the declaration and
before any run:

    RULE = {
        "t_bar": 2.0,                  # the capital and delta bars' one-sided t
        "min_n": 80,                   # the design part's floor; fewer is no verdict
        "holdout_min_n": 30,           # each later part's floor (needed when there are splits)
        "tail": {"per_year": "sample", "resamples": 10_000, "seed": 77},
        "delta": True,                 # False: a neutral structure, the delta bar not applicable
        "splits": ["2021-06-01"],      # the dates the one run is cut at; [] reads it whole
    }

`evaluate(rule, arms)` takes each arm's trades from ONE run over the whole history, each a dict with
its entry `date`, `net`, `bp` (the buying power it held; 1 when `net` is already a return on it),
`days` held, the bill `rate`, and `financed` (its entry delta financed on the same capital) when the
delta bar applies. It cuts them at the splits by entry date: the first part is the design part, each
later part a holdout, read only while every part before it passed (so a holdout is never spent on a
design that failed). Each part is judged on the three bars (`checks`): capital and delta on the part
alone, the tail bar on every trade read so far (the drawdown bootstrap needs more trades than a
holdout usually holds, and a bad year inside a holdout still shows). An arm passes only when every
part read passes.

`per_year` is a whole number of trades a year, or `"sample"` for the part's own (a year's days over
the mean gap between its entries).

Two keys are optional, each judged inside the loop above, never by rewriting the block afterwards:

    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
    "coverage": {"max_skipped_share": 0.10},

- `holm`: once every arm's design part is judged and before any holdout is read, Holm across the arms
  (`core.stats.holm`) on each arm's design p, the largest p of the named bars (1 when one has none).
  A design part the bars passed but Holm refuses fails, `holm` joins its `failed`, and its holdouts
  are not read. Each arm carries `holm` (`p`, `ok`) and the block `holm_alpha`.
- `coverage`: a part where more than the share of an arm's eligible entries could not be priced is no
  verdict for that arm (`why` says so), and its later parts are not read; a fail stands. `evaluate`
  then takes `coverage={arm: {"eligible": [dates], "skipped": [dates]}}`, cut at the splits like the
  trades, and the block carries each arm's counts per part under `coverage`.

**The yearly rule** (#1771) cuts the run at every year instead of at listed dates:

    "splits": "yearly",
    "years": {
        "declared": "2026-12-07",      # the declaration's date: the history ends the day before it
        "min_trades": 20,              # a year with fewer is shown and not counted
        "baseline": "control",         # the arm whose losing years are the hard ones
        "forward": {                   # the forward check, declared with the rule
            "sessions": 40, "min_trades": 10,   # its window: stored sessions, and the arm's trades in them
            "kill_z": -2.0, "drift_z": -1.0,    # what the register reads its z against
        },
    },

The cuts (`year_cuts`) are each new year from the first trade of any arm, then the declared date,
one list for every arm (so the first year starts at the first trade and the last ends the day before
the declaration, each counted like any other once it holds `min_trades`), written into the block as
`splits` (the rule keeps its literal, which the
result echoes); `cuts_of` reads either kind of block. Each year is a part: its `net`, its `excess`
(the net less the bill on its buying power, the capital bar's measure summed), `above_zero`,
`beat_bills`, `counted` (at least `min_trades` trades) and `hard` (a counted year the baseline's net
lost), and its verdict pass, fail or no verdict for beat, fell short or under the floor. The part
from the declared date is the forward part, never read here, and an arm's `n` counts the history's
trades only. The history, every trade before the
declared date, is judged on the three bars as one part (`history`; `holm` reads its p and `coverage`
its counts summed). An arm passes when the history passes and it beat bills in a majority of its
counted years (more than half) and in at least half of its counted hard years; the baseline arm,
which names the hard years and lost money in each, is not judged on them (`hard_half` null), nor is
an arm with no hard year. A history pass with no counted year is no verdict; a year bar that fails
is a fail with `failed: ["years"]`. Each arm also carries `reference`, the history's net over bills
per session traded (`session_excess`: `mean`, `sd`, `n`), what the forward check compares the
sessions after the declaration with. The kit's word stays pass, fail or no verdict.

**The forward window.** `evaluate` takes the run's stored sessions (`sessions`, every session the
study could read, traded or not) with a yearly rule. The forward part then carries `stored`, the
sessions stored from the declared date on, and once they hold the window its `window`: `through`, the
first stored session by which there are at least `forward.sessions` of them and the arm has entered at
least `forward.min_trades` trades (so a window is never closed on too few trades, and it is the same
on every later run), its `sessions` and `n`, and `values`, its trades' net over bills per session
traded (`session_excess`, the reference's unit). The part's verdict stays "not read": the register
reads the window once, against `reference`, with the declared `kill_z` and `drift_z`, and nothing
reported beside the verdict shows it. Without `sessions` the forward part is the span and count alone.

The block is the one shape the queue and the register read: per arm its `n` (trades judged, which
the queue fails at zero), each part's range, `n` and bars, and the arm's `verdict`; and the top-level
`verdict` per arm the studies board reads. `read_rule` parses a script's RULE without importing it.
"""

from __future__ import annotations

import ast
import math
import re
from bisect import bisect_right
from collections import Counter
from datetime import date
from pathlib import Path

from cherrypick.core import stats as core_stats

from .. import splitrule
from . import checks as ck

KEYS = {"t_bar", "min_n", "holdout_min_n", "tail", "delta", "splits"}
OPTIONAL = {"holm", "coverage", "years"}
TAIL_KEYS = {"per_year", "resamples", "seed"}
#: The tail bar's multiple of a year's net, the one value a rule may declare as `tail.max_ratio`. A
#: rule without the key reads at one year, so each bar has one spelling and an older rule's echo
#: never changes.
TAIL_MAX_RATIO = 2.0
#: The first item declared at that multiple (the owner's call of 2026-12-14). Its own number, never
#: derived: a script from it on declares `tail.max_ratio`, and one before it never does, so no
#: declaration already written changes its bar (`tail_boundary_problems`).
TAIL_MAX_RATIO_FROM = 147
HOLM_KEYS = {"alpha", "bars"}
HOLM_BARS = {"capital", "delta"}
COVERAGE_KEYS = {"max_skipped_share"}
YEARLY = "yearly"
YEARS_KEYS = {"declared", "min_trades", "baseline", "forward"}
FORWARD_KEYS = {"sessions", "min_trades", "kill_z", "drift_z"}
UNPRICED = "too many entries unpriced"
NOT_READ = "not read"


class BadRule(ValueError):
    """A RULE that is not a literal of the declared shape."""


def check_rule(rule) -> dict:
    """The rule, its every key present and of the right kind: a declaration fixes all of them."""
    if not isinstance(rule, dict):
        raise BadRule("RULE must be a dict")
    yearly = rule.get("splits") == YEARLY
    need = KEYS - ({"holdout_min_n"} if yearly or not rule.get("splits") else set())
    missing, extra = need - set(rule), set(rule) - KEYS - OPTIONAL
    if yearly and "years" not in rule:
        missing.add("years")
    if not yearly and "years" in rule:
        raise BadRule("RULE: years goes with splits 'yearly', and only with it")
    if yearly and "holdout_min_n" in rule:
        raise BadRule("RULE: a yearly rule reads no holdout, so it sets no holdout_min_n")
    if missing or extra:
        raise BadRule(f"RULE: missing {sorted(missing)}, unknown {sorted(extra)}")
    if not isinstance(rule["t_bar"], (int, float)) or rule["t_bar"] <= 0:
        raise BadRule("RULE: t_bar must be a positive number")
    for k in ("min_n", "holdout_min_n"):
        if k in rule and (not isinstance(rule[k], int) or rule[k] < 1):
            raise BadRule(f"RULE: {k} must be a whole number of trades, 1 or more")
    tail = rule["tail"]
    if not isinstance(tail, dict) or set(tail) - {"max_ratio"} != TAIL_KEYS:
        raise BadRule(f"RULE: tail needs exactly {sorted(TAIL_KEYS)}, and max_ratio when it declares one")
    if "max_ratio" in tail and (isinstance(tail["max_ratio"], bool) or tail["max_ratio"] != TAIL_MAX_RATIO):
        raise BadRule(f"RULE: tail.max_ratio is {TAIL_MAX_RATIO}, or absent for one year")
    if tail["per_year"] != "sample" and (not isinstance(tail["per_year"], int) or tail["per_year"] < 1):
        raise BadRule("RULE: tail.per_year is a whole number or 'sample'")
    if not isinstance(rule["delta"], bool):
        raise BadRule("RULE: delta is true or false")
    splits = rule["splits"]
    if yearly:
        _check_years(rule["years"])
    elif not isinstance(splits, list) or any(not isinstance(s, str) for s in splits):
        raise BadRule(f"RULE: splits is a list of YYYY-MM-DD dates, or '{YEARLY}'")
    else:
        try:
            parsed = [date.fromisoformat(s) for s in splits]
        except ValueError as exc:
            raise BadRule(f"RULE: {exc}") from None
        if parsed != sorted(set(parsed)):
            raise BadRule("RULE: splits run oldest first, each once")
    if "holm" in rule:
        holm = rule["holm"]
        if not isinstance(holm, dict) or set(holm) != HOLM_KEYS:
            raise BadRule(f"RULE: holm needs exactly {sorted(HOLM_KEYS)}")
        if not isinstance(holm["alpha"], (int, float)) or not 0 < holm["alpha"] < 1:
            raise BadRule("RULE: holm.alpha is between 0 and 1")
        bars = holm["bars"]
        allowed = HOLM_BARS if rule["delta"] else HOLM_BARS - {"delta"}
        if not isinstance(bars, list) or not bars or len(set(bars)) != len(bars) or not set(bars) <= allowed:
            raise BadRule(f"RULE: holm.bars names some of {sorted(allowed)}, each once")
    if "coverage" in rule:
        cov = rule["coverage"]
        if not isinstance(cov, dict) or set(cov) != COVERAGE_KEYS:
            raise BadRule(f"RULE: coverage needs exactly {sorted(COVERAGE_KEYS)}")
        share = cov["max_skipped_share"]
        if not isinstance(share, (int, float)) or not 0 <= share < 1:
            raise BadRule("RULE: coverage.max_skipped_share is from 0 up to 1")
    return rule


def _whole(value, least: int = 1) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= least


def _check_years(years) -> None:
    if not isinstance(years, dict) or set(years) != YEARS_KEYS:
        raise BadRule(f"RULE: years needs exactly {sorted(YEARS_KEYS)}")
    try:
        canonical = date.fromisoformat(years["declared"]).isoformat() == years["declared"]
    except (TypeError, ValueError):
        canonical = False
    if not canonical:  # the cuts compare dates as text, so only YYYY-MM-DD orders right
        raise BadRule("RULE: years.declared is a YYYY-MM-DD date")
    if not _whole(years["min_trades"]):
        raise BadRule("RULE: years.min_trades is a whole number of trades, 1 or more")
    if not isinstance(years["baseline"], str) or not years["baseline"]:
        raise BadRule("RULE: years.baseline names an arm")
    fwd = years["forward"]
    if not isinstance(fwd, dict) or set(fwd) != FORWARD_KEYS:
        raise BadRule(f"RULE: years.forward needs exactly {sorted(FORWARD_KEYS)}")
    if not (_whole(fwd["sessions"]) and _whole(fwd["min_trades"])):
        raise BadRule("RULE: years.forward sessions and min_trades are whole numbers from 1")
    k, d = fwd["kill_z"], fwd["drift_z"]
    if not (_number(k) and _number(d) and k < d <= 0):
        raise BadRule("RULE: years.forward needs kill_z < drift_z <= 0")


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


_ITEM = re.compile(r"_item(\d+)\.py$")


def _assigned(tree: ast.Module, name: str) -> ast.expr | None:
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            return node.value
    return None


def tail_boundary_problems(scripts) -> list[str]:
    """What is wrong with each item script's tail bar for its item number: one from
    `TAIL_MAX_RATIO_FROM` on that declares a `RULE` must declare `tail.max_ratio`, and one before it
    must not. Parsed, never imported. An observation reads at the bars of the study it replays and a
    forecast declares no `RULE`, so neither is held to the boundary."""
    out = []
    for path in scripts:
        found = _ITEM.search(Path(path).name)
        if not found:
            continue
        item = int(found.group(1))
        tree = ast.parse(Path(path).read_text(encoding="utf-8"))
        value = _assigned(tree, "RULE")
        if value is None or _assigned(tree, "OBSERVATION") is not None:
            continue
        try:
            tail = ast.literal_eval(value).get("tail")
        except (ValueError, AttributeError):
            tail = None
        declared = isinstance(tail, dict) and "max_ratio" in tail
        if item >= TAIL_MAX_RATIO_FROM and not declared:
            out.append(f"item{item} ({Path(path).name}): RULE must declare tail.max_ratio {TAIL_MAX_RATIO}")
        elif item < TAIL_MAX_RATIO_FROM and declared:
            out.append(
                f"item{item} ({Path(path).name}): declared before {TAIL_MAX_RATIO_FROM}, so no tail.max_ratio"
            )
    return out


def read_rule(script: Path) -> dict | None:
    """The script's RULE, checked; None when it declares none. Parsed, never imported."""
    tree = ast.parse(Path(script).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "RULE" for t in node.targets
        ):
            try:
                return check_rule(ast.literal_eval(node.value))
            except ValueError as exc:
                if isinstance(exc, BadRule):
                    raise
                raise BadRule(f"{Path(script).name}: RULE must be a literal") from exc
    return None


def part_of(day: str, splits: list[str]) -> int:
    """The index of the part `day` falls in: 0 before the first split, 1 from it, and so on."""
    if not isinstance(splits, list):
        raise TypeError("part_of: splits is a list of dates (a yearly block's are `cuts_of(block)`)")
    return splitrule.part(day, splits)


def cut(rows: list[dict], splits: list[str]) -> list[list[dict]]:
    """The rows in each part, by entry date: before the first split, between each pair, from the last."""
    parts: list[list[dict]] = [[] for _ in range(len(splits) + 1)]
    for r in sorted(rows, key=lambda r: r["date"]):
        parts[part_of(r["date"], splits)].append(r)
    return parts


def year_cuts(first: str, declared: str) -> list[str]:
    """Each new year after the one `first` falls in, up to `declared`, then `declared`: the cuts of a
    yearly rule. A pure function of the run's first trade and the declaration, so a later re-run over
    a longer store cuts the history the same way."""
    starts = [f"{y}-01-01" for y in range(int(first[:4]) + 1, int(declared[:4]) + 1)]
    return [s for s in starts if s < declared] + [declared]


def cuts_of(block: dict) -> list[str]:
    """The dates a verdict block's run was cut at: a yearly block's own, else its rule's."""
    return block["splits"] if block["rule"]["splits"] == YEARLY else block["rule"]["splits"]


def cuts_for(block: dict, splits=None) -> list[str]:
    """The cuts a tail helper reads the block's rows at: a yearly block's own (`cuts_of`) whatever it is
    given, since its parts are numbered by them, and any block's own when given none; else the dates
    given (a dated rule's, as a script passing `RULE["splits"]` does)."""
    yearly = splits == YEARLY or block.get("rule", {}).get("splits") == YEARLY
    return cuts_of(block) if splits is None or yearly else splits


def _excess(r: dict) -> float:
    return r["net"] - ck.bill_on(r.get("bp", 1.0), r["rate"], r["days"])


def session_excess(rows: list[dict]) -> list[float]:
    """Each session's net less the bill on its buying power, its trades summed, oldest first: the
    unit the forward check reads a yearly rule's history and its later sessions in."""
    by_day: dict[str, float] = {}
    for r in sorted(rows, key=lambda r: r["date"]):
        by_day[r["date"]] = by_day.get(r["date"], 0.0) + _excess(r)
    return list(by_day.values())


def per_year_of(rows: list[dict]) -> int:
    """A year's days over the mean gap between the part's entries (1 for fewer than two)."""
    if len(rows) < 2:
        return 1
    first, last = date.fromisoformat(rows[0]["date"]), date.fromisoformat(rows[-1]["date"])
    gap = max((last - first).days, 1) / (len(rows) - 1)
    return max(1, round(365.25 / gap))


def judge_part(rule: dict, rows: list[dict], min_n: int, so_far: list[dict] | None = None) -> dict:
    """One part on the three bars. Capital and delta read the part alone; the tail bar reads
    `so_far`, every trade read up to and including this part (the part itself for the design), since
    the drawdown bootstrap needs more trades than a holdout usually holds (`killcriteria`'s floor)."""
    nets = [r["net"] for r in rows]
    tail = rule["tail"]
    capital = ck.capital_check(
        nets, [r.get("bp", 1.0) for r in rows], [r["days"] for r in rows], [r["rate"] for r in rows],
        t_bar=rule["t_bar"], min_n=min_n,
    )  # fmt: skip
    tail_rows = so_far if so_far is not None else rows
    per_year = per_year_of(tail_rows) if tail["per_year"] == "sample" else tail["per_year"]
    tail_out = ck.tail_check(
        [r["net"] for r in tail_rows], per_year=per_year, min_n=min_n, resamples=tail["resamples"],
        seed=tail["seed"], max_ratio=tail.get("max_ratio", 1.0),
    )  # fmt: skip
    tail_out["reads"] = "so far" if so_far is not None else "this part"
    delta = (
        ck.delta_check(nets, [r["financed"] for r in rows], t_bar=rule["t_bar"], min_n=min_n)
        if rule["delta"]
        else None
    )
    return ck.verdict(capital, tail_out, delta)


def _coverage_counts(splits: list[str], coverage: dict) -> dict[str, dict[int, dict]]:
    """Each arm's eligible and skipped entries per part, for the parts holding an eligible entry."""
    out = {}
    for arm, c in coverage.items():
        eligible = Counter(part_of(d, splits) for d in c["eligible"])
        skipped = Counter(part_of(d, splits) for d in c["skipped"])
        out[arm] = {i: {"eligible": eligible[i], "skipped": skipped[i]} for i in sorted(eligible)}
    return out


def _holm_p(part: dict, bars: list[str]) -> float:
    """The design p Holm reads: the largest p of the named bars, 1 when one has none."""
    got = part.get("bars") or {}
    ps = [got.get(k, {}).get("p") for k in bars]
    return max(ps) if all(p is not None for p in ps) else 1.0


def _holm(rule: dict, designs: dict[str, dict]) -> tuple[dict, dict[str, dict]]:
    """Holm across the arms on each design part's p: each arm's `holm` (`p`, `ok`), and the design
    parts again, a pass Holm refuses turned to a fail with `holm` joining its `failed`."""
    ps = {arm: _holm_p(part, rule["holm"]["bars"]) for arm, part in designs.items()}
    ok = core_stats.holm(ps, alpha=rule["holm"]["alpha"])
    out = {}
    for arm, part in designs.items():
        if part["verdict"] == ck.PASS and not ok[arm]:
            part = {**part, "verdict": ck.FAIL, "failed": [*part.get("failed", []), "holm"]}
        out[arm] = part
    return {arm: {"p": ps[arm], "ok": ok[arm]} for arm in designs}, out


def evaluate(
    rule: dict, arms: dict[str, list[dict]], coverage: dict | None = None, sessions: list[str] | None = None
) -> dict:
    """The verdict block for every arm of one run, cut at the rule's splits. `sessions`, the run's
    stored sessions, goes with a yearly rule only (its forward window)."""
    rule = check_rule(rule)
    if sessions is not None and rule["splits"] != YEARLY:
        raise ValueError("evaluate: stored sessions go with a yearly rule, and only with one")
    if ("coverage" in rule) != (coverage is not None):
        raise ValueError("evaluate: coverage counts go with a declared coverage floor, and only with one")
    if coverage is not None and set(coverage) != set(arms):
        raise ValueError("evaluate: coverage counts for every arm and no other")
    if rule["splits"] == YEARLY:
        return _evaluate_yearly(rule, arms, coverage, sessions)
    splits = rule["splits"]
    bounds = [None, *splits, None]
    counts = _coverage_counts(splits, coverage) if coverage is not None else None
    max_share = rule["coverage"]["max_skipped_share"] if counts is not None else None
    cuts = {arm: cut(rows, splits) for arm, rows in arms.items()}
    state = {arm: {"parts": [], "word": None, "read": []} for arm in arms}

    def step(arm: str, i: int) -> None:
        st, part = state[arm], cuts[arm][i]
        span = {"from": bounds[i], "before": bounds[i + 1]}
        if st["word"] is not None and st["word"] != ck.PASS:
            st["parts"].append({**span, "n": len(part), "verdict": NOT_READ})
            return
        st["read"] += part
        floor = rule["min_n"] if i == 0 else rule["holdout_min_n"]
        block = judge_part(rule, part, floor, so_far=list(st["read"]) if i > 0 else None)
        st["parts"].append({**span, "n": len(part), **block})
        st["word"] = block["verdict"]

    def floor_coverage(arm: str, i: int) -> None:
        st = state[arm]
        if counts is None or st["parts"][i]["verdict"] in (NOT_READ, ck.FAIL):
            return
        c = counts[arm].get(i)
        if c and c["eligible"] and c["skipped"] / c["eligible"] > max_share:
            st["parts"][i] = {**st["parts"][i], "verdict": ck.NO_VERDICT, "why": UNPRICED}
            st["word"] = ck.NO_VERDICT

    for arm in arms:
        step(arm, 0)
    holm_out = None
    if "holm" in rule:
        holm_out, designs = _holm(rule, {arm: state[arm]["parts"][0] for arm in arms})
        for arm, design in designs.items():
            state[arm]["parts"][0], state[arm]["word"] = design, design["verdict"]
    for arm in arms:
        floor_coverage(arm, 0)
        for i in range(1, len(splits) + 1):
            step(arm, i)
            floor_coverage(arm, i)

    out = {}
    for arm, rows in arms.items():
        out[arm] = {"n": len(rows), "parts": state[arm]["parts"], "verdict": state[arm]["word"]}
        if holm_out is not None:
            out[arm]["holm"] = holm_out[arm]
    block = {"rule": rule, "arms": out, "verdict": {a: b["verdict"] for a, b in out.items()}}
    if holm_out is not None:
        block["holm_alpha"] = rule["holm"]["alpha"]
    if counts is not None:
        block["coverage"] = counts
    return block


def _year_part(span: dict, rows: list[dict], min_trades: int, hard: bool) -> dict:
    net, excess = sum(r["net"] for r in rows), sum(_excess(r) for r in rows)
    counted = len(rows) >= min_trades
    word = (ck.PASS if excess > 0 else ck.FAIL) if counted else ck.NO_VERDICT
    return {
        **span, "n": len(rows), "net": net, "excess": excess, "above_zero": net > 0,
        "beat_bills": excess > 0, "counted": counted, "hard": hard, "verdict": word,
    }  # fmt: skip


def _year_bar(years: list[dict], judged_on_hard: bool) -> dict:
    counted = [p for p in years if p["counted"]]
    hard = [p for p in counted if p["hard"]]
    beat, hard_beat = sum(p["beat_bills"] for p in counted), sum(p["beat_bills"] for p in hard)
    return {
        "counted": len(counted),
        "above_zero": sum(p["above_zero"] for p in counted),
        "beat_bills": beat,
        "hard": len(hard),
        "hard_beat": hard_beat,
        "majority": 2 * beat > len(counted),
        "hard_half": 2 * hard_beat >= len(hard) if judged_on_hard and hard else None,
    }


def _reference(rows: list[dict]) -> dict:
    values = session_excess(rows)
    mean, sd = core_stats.mean_sd(values)
    return {"mean": mean, "sd": sd, "n": len(values)}


def forward_window(rows: list[dict], stored: list[str], forward: dict) -> dict | None:
    """The forward window over `stored`, the sessions stored from the declared date on, in order:
    closed at the first one by which there are `forward["sessions"]` of them and `rows` (the forward
    part's trades) hold `forward["min_trades"]` entered; None while they do not."""
    entered = sorted(r["date"] for r in rows)
    for i, day in enumerate(stored):
        if i + 1 >= forward["sessions"] and bisect_right(entered, day) >= forward["min_trades"]:
            inside = [r for r in rows if r["date"] <= day]
            return {"through": day, "sessions": i + 1, "n": len(inside), "values": session_excess(inside)}
    return None


def _evaluate_yearly(
    rule: dict, arms: dict[str, list[dict]], coverage: dict | None, sessions: list[str] | None
) -> dict:
    """`evaluate` for a yearly rule: the history judged whole and year by year, the forward part
    left unread (the module docstring)."""
    years = rule["years"]
    declared, min_trades, baseline = years["declared"], years["min_trades"], years["baseline"]
    if baseline not in arms:
        raise ValueError(f"evaluate: the baseline arm {baseline!r} is not one of the arms")
    dates = [r["date"] for rows in arms.values() for r in rows]
    cuts = year_cuts(min(dates) if dates else declared, declared)
    bounds = [None, *cuts, None]
    spans = [{"from": bounds[i], "before": bounds[i + 1]} for i in range(len(cuts) + 1)]
    years_of, forward_of = {}, {}
    for arm, rows in arms.items():
        *years_of[arm], forward_of[arm] = cut(rows, cuts)
    hard_years = {
        i for i, rows in enumerate(years_of[baseline])
        if len(rows) >= min_trades and sum(r["net"] for r in rows) < 0
    }  # fmt: skip
    history = {arm: [r for rows in y for r in rows] for arm, y in years_of.items()}
    stored = None if sessions is None else sorted({s for s in sessions if s >= declared})
    judged = {arm: judge_part(rule, rows, rule["min_n"]) for arm, rows in history.items()}

    holm_out = None
    if "holm" in rule:
        holm_out, judged = _holm(rule, judged)
    counts = _coverage_counts(cuts, coverage) if coverage is not None else None
    if counts is not None:
        for arm in arms:
            hist = [c for i, c in counts[arm].items() if i < len(cuts)]
            eligible, skipped = sum(c["eligible"] for c in hist), sum(c["skipped"] for c in hist)
            share = rule["coverage"]["max_skipped_share"]
            if judged[arm]["verdict"] != ck.FAIL and eligible and skipped / eligible > share:
                judged[arm] = {**judged[arm], "verdict": ck.NO_VERDICT, "why": UNPRICED}

    out = {}
    for arm in arms:
        year_parts = [
            _year_part(spans[i], part, min_trades, i in hard_years) for i, part in enumerate(years_of[arm])
        ]
        forward = {**spans[-1], "n": len(forward_of[arm]), "verdict": NOT_READ}
        if stored is not None:
            forward["stored"] = len(stored)
            window = forward_window(forward_of[arm], stored, years["forward"])
            if window is not None:
                forward["window"] = window
        bar = _year_bar(year_parts, judged_on_hard=arm != baseline)
        word = judged[arm]["verdict"]
        if word == ck.PASS and not bar["counted"]:
            word = ck.NO_VERDICT
        elif word == ck.PASS and not (bar["majority"] and bar["hard_half"] is not False):
            word = ck.FAIL
        out[arm] = {
            "n": len(history[arm]),
            "history": {"from": None, "before": declared, "n": len(history[arm]), **judged[arm]},
            "years": bar,
            "parts": [*year_parts, forward],
            "reference": _reference(history[arm]),
            "verdict": word,
        }
        if word == ck.FAIL and judged[arm]["verdict"] == ck.PASS:
            out[arm]["failed"] = ["years"]
        if holm_out is not None:
            out[arm]["holm"] = holm_out[arm]
    block = {"rule": rule, "splits": cuts, "arms": out, "verdict": {a: b["verdict"] for a, b in out.items()}}
    if holm_out is not None:
        block["holm_alpha"] = rule["holm"]["alpha"]
    if counts is not None:
        block["coverage"] = counts
    return block


def zero_trade_arms(block: dict) -> list[str]:
    """The arms a verdict block judged on no trades at all: a study that read nothing."""
    arms = block.get("arms") if isinstance(block, dict) else None
    if not isinstance(arms, dict):
        return []
    return sorted(a for a, b in arms.items() if isinstance(b, dict) and b.get("n") == 0)
