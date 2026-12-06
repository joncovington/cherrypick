"""How many contracts an entry takes: the arm's `size` rule, its progression over the arm's own closed
trades, and the caps of the automation group it belongs to. Pure functions over the decision's data.

Risk is the structure's maximum loss at the mid, whole-position dollars (per-share loss x 100 x count),
the measure `max_risk` has always read; an allocation and a group cap are budgets of that same measure.

A `size` rule is one of:

    {"contracts": N}
    {"max_risk": dollars, "minimum": n}       the most contracts whose risk fits, never fewer than `minimum`
    {"allocation_pct": p, "allocation": dollars, "max_dollars": x, "max_contracts": n, "minimum": n,
     "compound": bool}
        the most contracts whose risk fits p% of the allocation, that budget capped at `max_dollars`
        and the count at `max_contracts`; `allocation` may be left to the group (`config.groups`),
        which gives each member its share of the group's allocation
    {"group_allocation_pct": p, "max_dollars": x, "max_contracts": n, "minimum": n}
        the same, from the whole of its group's allocation whatever its share: the share, where the
        group sets one, is then only a cap on its risk (`member_max_risk`, under the group's max risk).
        It needs a group with an allocation, and never compounds: a group's allocation is fixed

**Compounding.** The allocation a percent size reads can move with results: the allocation plus the
net P&L (verdict fill, the ledger's `net_pnl`) of the trades closed so far, floored at nothing. The
rule's own `compound` decides: true is its own closed trades, false or absent is a fixed allocation.
Compounding belongs to one automation: a group's allocation is fixed. `max_dollars` still caps the
budget. `max_risk` and a count do not compound.

with an optional `"progression": {"after": "loss"|"win", "step": n|"double", "floor": a, "ceiling": b}` on
any of them: after each consecutive loss (or win) among the arm's closed trades, latest first, the count
steps by n contracts (or doubles) from the rule's count, and is held between `floor` and `ceiling`. The
first trade the other way, or one that nets exactly zero, ends the run and the count is the rule's again.
A trade's outcome is its net P&L at the verdict fill, the ledger's `net_pnl`.

A group's caps (`budget`, set on each member by `config.apply_groups`, never written by hand) are hard:
the count is cut to fit the group's open risk under `group_max_risk` and the member's under
`member_max_risk`, and no `minimum` lifts it back over them.
"""

from __future__ import annotations

import math

from . import pricing

SIZE_KEYS = {
    "contracts": frozenset({"contracts", "progression"}),
    "max_risk": frozenset({"max_risk", "minimum", "progression"}),
    "allocation_pct": frozenset(
        {"allocation_pct", "allocation", "max_dollars", "max_contracts", "minimum", "progression", "compound"}
    ),
    "group_allocation_pct": frozenset(
        {"group_allocation_pct", "max_dollars", "max_contracts", "minimum", "progression"}
    ),
}
#: The percent sizes: the allocation each reads (`allocation_of`).
PERCENT_KINDS = ("allocation_pct", "group_allocation_pct")
#: Why a percent of the group's allocation states no key of its own for these.
_GROUP_READS = {
    "allocation": "a group_allocation_pct size reads its group's allocation",
    "compound": "a group's allocation is fixed, so a group_allocation_pct size does not compound",
}
PROGRESSION_KEYS = frozenset({"after", "step", "floor", "ceiling"})
#: The keys `config.apply_groups` sets on a member as its `budget`.
BUDGET_KEYS = frozenset(
    {"group", "allocation", "group_allocation", "group_max_risk", "member_max_risk", "members"}
)


def _whole(v, least: int = 1) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= least


def _positive(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0


def kind_of(rule: dict) -> str | None:
    """Which kind a rule is: the one of `SIZE_KEYS` whose key it states."""
    found = [k for k in SIZE_KEYS if k in rule]
    return found[0] if len(found) == 1 else None


def problems(where: str, rule) -> list[str]:
    """A `size` rule's problems, each with its path."""
    if not isinstance(rule, dict):
        return [f"{where}: an object"]
    kind = kind_of(rule)
    if kind is None:
        return [f"{where}: one of {sorted(SIZE_KEYS)}"]
    extra = set(rule) - SIZE_KEYS[kind]
    if kind == "group_allocation_pct" and extra & set(_GROUP_READS):
        k = sorted(extra & set(_GROUP_READS))[0]
        return [f"{where}.{k}: {_GROUP_READS[k]}"]
    if extra:
        return [f"{where}: unknown key {sorted(extra)[0]!r} for {kind}"]
    p = []
    if kind == "contracts" and not _whole(rule["contracts"]):
        p.append(f"{where}.contracts: a whole number of at least 1")
    if kind == "max_risk" and not _positive(rule["max_risk"]):
        p.append(f"{where}.max_risk: dollars, more than 0")
    if kind in PERCENT_KINDS:
        pct = rule[kind]
        if not (_positive(pct) and pct <= 100):
            p.append(f"{where}.{kind}: a percent, more than 0 and at most 100")
        for k in ("allocation", "max_dollars"):
            if k in rule and not _positive(rule[k]):
                p.append(f"{where}.{k}: dollars, more than 0")
        if "max_contracts" in rule and not _whole(rule["max_contracts"]):
            p.append(f"{where}.max_contracts: a whole number of at least 1")
        if "compound" in rule and not isinstance(rule["compound"], bool):
            p.append(f"{where}.compound: true or false")
    if "minimum" in rule and not _whole(rule["minimum"], 0):
        p.append(f"{where}.minimum: a whole number, 0 or more")
    if "progression" in rule:
        p += _progression_problems(f"{where}.progression", rule["progression"])
    return p


def _progression_problems(where: str, prog) -> list[str]:
    if not isinstance(prog, dict):
        return [f"{where}: an object of after, step, floor, ceiling"]
    extra = set(prog) - PROGRESSION_KEYS
    if extra:
        return [f"{where}: unknown key {sorted(extra)[0]!r}"]
    missing = sorted(PROGRESSION_KEYS - set(prog))
    if missing:
        return [f"{where}.{missing[0]}: required"]
    p = []
    if prog["after"] not in ("loss", "win"):
        p.append(f"{where}.after: 'loss' or 'win'")
    step = prog["step"]
    if step != "double" and not (isinstance(step, int) and not isinstance(step, bool) and step != 0):
        p.append(f"{where}.step: a whole number of contracts (not 0), or 'double'")
    if not _whole(prog["floor"]):
        p.append(f"{where}.floor: a whole number of at least 1")
    if not _whole(prog["ceiling"]):
        p.append(f"{where}.ceiling: a whole number of at least 1")
    elif _whole(prog["floor"]) and prog["ceiling"] < prog["floor"]:
        p.append(f"{where}.ceiling: at least the floor")
    return p


def risk_per_contract(loss_per_share: float) -> float:
    return loss_per_share * pricing.MULTIPLIER


def compounding(rule: dict) -> bool:
    """Whether the allocation compounds: a percent size whose own `compound` is true. Absent is fixed."""
    return "allocation_pct" in rule and rule.get("compound") is True


def reads(name: str, rule: dict) -> list[str]:
    """The arms whose closed results the arm's compounding allocation reads: none, or itself."""
    return [name] if compounding(rule) else []


def gain(name: str, rule: dict, by_arm: dict[str, list[float]]) -> float:
    """The closed net the allocation has gained, whole-position dollars: the arm's own."""
    return sum(sum(by_arm.get(n, [])) for n in reads(name, rule))


def allocation_of(rule: dict, budget: dict) -> float | None:
    """The allocation a percent size reads from its group's `budget` when it states none of its own: the
    whole group's for `group_allocation_pct`, else the member's share of it."""
    return budget.get("group_allocation" if "group_allocation_pct" in rule else "allocation")


def base(rule: dict, loss_per_share: float, *, allocation: float | None = None, gained: float = 0.0) -> int:
    """The rule's own count, before any progression or group cap. `allocation` is what a percent size
    reads from its group (`allocation_of`) when the rule states none; `gained` is what compounding adds to
    it (`gain`); an allocation compounded to nothing or less sizes no entry."""
    if "contracts" in rule:
        return int(rule["contracts"])
    per = risk_per_contract(loss_per_share)
    if "max_risk" in rule:
        budget = float(rule["max_risk"])
        cap = None
    else:
        alloc = rule.get("allocation", allocation)
        if alloc is None:
            return 0
        alloc = float(alloc) + gained
        if alloc <= 0:
            return 0
        pct = rule["allocation_pct"] if "allocation_pct" in rule else rule["group_allocation_pct"]
        budget = alloc * float(pct) / 100.0
        if "max_dollars" in rule:
            budget = min(budget, float(rule["max_dollars"]))
        cap = rule.get("max_contracts")
    n = int(math.floor(budget / per + 1e-9)) if per > 0 else 0
    if cap is not None:
        n = min(n, int(cap))
    return max(n, int(rule.get("minimum", 0)))


def run_length(results: list[float], after: str) -> int:
    """How many of the latest closed trades, back from the last, are all losses (`after` "loss") or all
    wins; a trade the other way, or one at exactly zero, ends the run."""
    n = 0
    for net in reversed(results):
        if (net < 0) if after == "loss" else (net > 0):
            n += 1
        else:
            break
    return n


def progressed(count: int, prog: dict, results: list[float]) -> int:
    """`count` stepped once per trade of the current run, held between floor and ceiling."""
    k = run_length(results, prog["after"])
    if prog["step"] == "double":
        # Doubling past the ceiling is the ceiling; stop before the power grows without bound.
        n = count
        for _ in range(k):
            if n >= prog["ceiling"]:
                break
            n *= 2
    else:
        n = count + int(prog["step"]) * k
    return max(int(prog["floor"]), min(int(prog["ceiling"]), n))


def open_risk(open_positions, members) -> float:
    """The open risk of the positions whose arm is in `members`."""
    names = set(members)
    return sum(float(p.risk or 0.0) for p in open_positions if p.arm in names)


def group_room(budget: dict, arm_name: str, open_positions) -> tuple[float | None, dict]:
    """The dollars of risk the arm may still add under its group's caps (None: no cap), and what was
    read: {cap: (open, limit)}."""
    room: float | None = None
    read: dict = {}
    for key, members in (("group_max_risk", budget["members"]), ("member_max_risk", [arm_name])):
        limit = budget.get(key)
        if limit is None:
            continue
        held = round(open_risk(open_positions, members), 2)
        read[key] = (held, float(limit))
        left = float(limit) - held
        room = left if room is None else min(room, left)
    return room, read


def count(
    arm: dict,
    loss_per_share: float,
    *,
    results_by_arm: dict[str, list[float]] | None = None,
    open_positions=(),
) -> tuple[int, dict]:
    """The entry's contract count and how it was reached: {"base", "compounded"?, "progressed"?,
    "group"?}. 0 means no entry; `why` names the step that left none ("size" or "group_risk").
    `results_by_arm` is each arm's closed nets in close order: this arm's own, for a progression or for
    compounding."""
    rule = arm["size"]
    budget = arm.get("budget") or {}
    results_by_arm = results_by_arm or {}
    gained = gain(arm["name"], rule, results_by_arm)
    n = base(rule, loss_per_share, allocation=allocation_of(rule, budget), gained=gained)
    how: dict = {"base": n}
    if compounding(rule):
        how["compounded"] = round(gained, 2)
    if n < 1:
        how["why"] = "size"
        return 0, how
    if "progression" in rule:
        n = progressed(n, rule["progression"], results_by_arm.get(arm["name"], []))
        how["progressed"] = n
    if budget:
        room, read = group_room(budget, arm["name"], open_positions)
        if room is not None:
            per = risk_per_contract(loss_per_share)
            fits = int(math.floor(max(room, 0.0) / per + 1e-9)) if per > 0 else n
            how["group"] = {k: list(v) for k, v in read.items()}
            if fits < n:
                n = fits
                how["cut_to"] = n
            if n < 1:
                how["why"] = "group_risk"
                return 0, how
    return n, how
