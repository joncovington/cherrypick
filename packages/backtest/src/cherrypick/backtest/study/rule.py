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

The block is the one shape the queue and the register read: per arm its `n` (trades judged, which
the queue fails at zero), each part's range, `n` and bars, and the arm's `verdict`; and the top-level
`verdict` per arm the studies board reads. `read_rule` parses a script's RULE without importing it.
"""

from __future__ import annotations

import ast
from collections import Counter
from datetime import date
from pathlib import Path

from cherrypick.core import stats as core_stats

from . import checks as ck

KEYS = {"t_bar", "min_n", "holdout_min_n", "tail", "delta", "splits"}
OPTIONAL = {"holm", "coverage"}
TAIL_KEYS = {"per_year", "resamples", "seed"}
HOLM_KEYS = {"alpha", "bars"}
HOLM_BARS = {"capital", "delta"}
COVERAGE_KEYS = {"max_skipped_share"}
UNPRICED = "too many entries unpriced"
NOT_READ = "not read"


class BadRule(ValueError):
    """A RULE that is not a literal of the declared shape."""


def check_rule(rule) -> dict:
    """The rule, its every key present and of the right kind: a declaration fixes all of them."""
    if not isinstance(rule, dict):
        raise BadRule("RULE must be a dict")
    need = KEYS - ({"holdout_min_n"} if not rule.get("splits") else set())
    missing, extra = need - set(rule), set(rule) - KEYS - OPTIONAL
    if missing or extra:
        raise BadRule(f"RULE: missing {sorted(missing)}, unknown {sorted(extra)}")
    if not isinstance(rule["t_bar"], (int, float)) or rule["t_bar"] <= 0:
        raise BadRule("RULE: t_bar must be a positive number")
    for k in ("min_n", "holdout_min_n"):
        if k in rule and (not isinstance(rule[k], int) or rule[k] < 1):
            raise BadRule(f"RULE: {k} must be a whole number of trades, 1 or more")
    tail = rule["tail"]
    if not isinstance(tail, dict) or set(tail) != TAIL_KEYS:
        raise BadRule(f"RULE: tail needs exactly {sorted(TAIL_KEYS)}")
    if tail["per_year"] != "sample" and (not isinstance(tail["per_year"], int) or tail["per_year"] < 1):
        raise BadRule("RULE: tail.per_year is a whole number or 'sample'")
    if not isinstance(rule["delta"], bool):
        raise BadRule("RULE: delta is true or false")
    splits = rule["splits"]
    if not isinstance(splits, list) or any(not isinstance(s, str) for s in splits):
        raise BadRule("RULE: splits is a list of YYYY-MM-DD dates")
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


def cut(rows: list[dict], splits: list[str]) -> list[list[dict]]:
    """The rows in each part, by entry date: before the first split, between each pair, from the last."""
    parts: list[list[dict]] = [[] for _ in range(len(splits) + 1)]
    for r in sorted(rows, key=lambda r: r["date"]):
        i = sum(1 for s in splits if r["date"] >= s)
        parts[i].append(r)
    return parts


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
        seed=tail["seed"],
    )  # fmt: skip
    tail_out["reads"] = "so far" if so_far is not None else "this part"
    delta = (
        ck.delta_check(nets, [r["financed"] for r in rows], t_bar=rule["t_bar"], min_n=min_n)
        if rule["delta"]
        else None
    )
    return ck.verdict(capital, tail_out, delta)


def part_of(day: str, splits: list[str]) -> int:
    """The index of the part `day` falls in: 0 before the first split, 1 from it, and so on."""
    return sum(1 for s in splits if day >= s)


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


def evaluate(rule: dict, arms: dict[str, list[dict]], coverage: dict | None = None) -> dict:
    """The verdict block for every arm of one run, cut at the rule's splits."""
    rule = check_rule(rule)
    if ("coverage" in rule) != (coverage is not None):
        raise ValueError("evaluate: coverage counts go with a declared coverage floor, and only with one")
    if coverage is not None and set(coverage) != set(arms):
        raise ValueError("evaluate: coverage counts for every arm and no other")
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
        ps = {arm: _holm_p(state[arm]["parts"][0], rule["holm"]["bars"]) for arm in arms}
        ok = core_stats.holm(ps, alpha=rule["holm"]["alpha"])
        holm_out = {arm: {"p": ps[arm], "ok": ok[arm]} for arm in arms}
        for arm in arms:
            design = state[arm]["parts"][0]
            if design["verdict"] == ck.PASS and not ok[arm]:
                state[arm]["parts"][0] = {
                    **design,
                    "verdict": ck.FAIL,
                    "failed": [*design.get("failed", []), "holm"],
                }
                state[arm]["word"] = ck.FAIL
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


def zero_trade_arms(block: dict) -> list[str]:
    """The arms a verdict block judged on no trades at all: a study that read nothing."""
    arms = block.get("arms") if isinstance(block, dict) else None
    if not isinstance(arms, dict):
        return []
    return sorted(a for a, b in arms.items() if isinstance(b, dict) and b.get("n") == 0)
