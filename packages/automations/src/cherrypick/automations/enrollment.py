"""Taking an automation to paper: its start date, what of it a backtest has judged, and the forward-check
rule its paper record is read by. Pure functions over an arm.

**Start.** `start` (ISO date) is the first session the paper loop may enter it; a backtest ignores it,
since a backtest is not a forward test. A member of a group whose `groups.<name>.start` is later joins
then (`config.apply_groups`): a group is judged from one boundary.

**Blocks and labels.** An automation is five blocks (`BLOCKS`): the structure (symbol, expiry, legs),
the entry (entry, weekdays, event skips), the gates, the exit, and the size (size and limits). A
register label may carry `blocks`, each block's hash (`block_hash`) as it was when the study ran. A
block is `backtested` while its hash still matches, `changed` once it does not (the verdict no longer
speaks for it), and `not_backtested` with no hash at all. So a paper result is labelled for what it is,
block by block: "entry backtested, exit not".

**Backtest suggestion.** An automation with a block not backtested gets `suggestion`: what its blocks
read (`needs`: the chain at its expiry class and the entry's cadence, the greeks when a leg is placed by
delta, the spot trail for an intraday trigger) and, from the source registry's inventory
(`core.sources.coverage`), whether each is covered over the `SUGGEST_DAYS` up to the last finished
session. Our own stores are asked first; a licensed (vendor) store only where they fall short and the
caller says the licence allows new work (`licensed_ok`, which `paper_loop.backtest_suggestions` reads
through `licence.allows_new_work`, the driver's own test). A need a licensed store covers is marked
`licensed`, and so is the suggestion, since its result will be. Where every need is covered the suite
says the backtest can run; it never runs one.

**Forward rule.** `forward` declares, at enrollment and before any paper is read, how the paper record
is judged, in the shape the orchestrator's `forward-checks` reads (`forwardcheck` there):
`measure`, `field`, `min_obs`, `kill_z`, `drift_z`, optionally `per`, `reference` (default null: paper
judged on its own) and `beside`. `forward_rows` fills in the module, the ledger schema, the arm and
`since` (the start), so the paper results become evidence without a separate declaration.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date

from cherrypick.core import calendar as cal
from cherrypick.core import sources as src

from .model import hhmm

BLOCKS: dict[str, tuple[str, ...]] = {
    "structure": ("symbol", "expiry", "far_expiry", "legs"),
    "entry": ("entry", "weekdays", "skip_events"),
    "gates": ("gates",),
    "exit": ("exit",),
    "size": ("size", "limits"),
}
BACKTESTED, CHANGED, NOT_BACKTESTED = "backtested", "changed", "not_backtested"

FORWARD_KEYS = frozenset({"measure", "field", "per", "min_obs", "kill_z", "drift_z", "reference", "beside"})
FORWARD_NEEDED = ("measure", "field", "min_obs", "kill_z", "drift_z")
MEASURES = ("cycle_mean", "session_sum")
MODULE, SCHEMA = "automations", "automations_trade"


def block_hash(arm: dict, block: str) -> str:
    """The first 12 hex digits of sha256 over the block's keys as canonical JSON (a key the arm leaves
    out is absent, not null)."""
    part = {k: arm[k] for k in BLOCKS[block] if k in arm}
    text = json.dumps(part, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def block_hashes(arm: dict) -> dict[str, str]:
    return {b: block_hash(arm, b) for b in BLOCKS}


def labels(arm: dict) -> dict[str, dict]:
    """{block: {"state": backtested|changed|not_backtested, "item", "verdict"}}."""
    reg = arm.get("register") or {}
    recorded = reg.get("blocks") or {}
    out = {}
    for b in BLOCKS:
        if b not in recorded:
            state = NOT_BACKTESTED
        else:
            state = BACKTESTED if recorded[b] == block_hash(arm, b) else CHANGED
        row = {"state": state}
        if state != NOT_BACKTESTED:
            row.update(item=reg.get("item"), verdict=reg.get("verdict"))
        out[b] = row
    return out


def summary(arm: dict) -> str:
    """One line: "structure, entry backtested (item 75, passed); exit changed; size not backtested"."""
    by: dict[str, list[str]] = {}
    for b, row in labels(arm).items():
        by.setdefault(row["state"], []).append(b)
    reg = arm.get("register") or {}
    parts = []
    if by.get(BACKTESTED):
        parts.append(f"{', '.join(by[BACKTESTED])} backtested (item {reg.get('item')}, {reg.get('verdict')})")
    if by.get(CHANGED):
        parts.append(f"{', '.join(by[CHANGED])} changed since its backtest")
    if by.get(NOT_BACKTESTED):
        parts.append(f"{', '.join(by[NOT_BACKTESTED])} not backtested")
    return "; ".join(parts)


def _iso(v) -> bool:
    if not isinstance(v, str):
        return False
    try:
        date.fromisoformat(v)
    except ValueError:
        return False
    return len(v) == 10


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def problems(arm: dict) -> list[str]:
    """The arm's `start`, `forward` and `register.blocks` problems, each with its path."""
    name = arm.get("name", "?")
    p = []
    if "start" in arm and not _iso(arm["start"]):
        p.append(f"{name}.start: an ISO date, YYYY-MM-DD")
    blocks = (arm.get("register") or {}).get("blocks")
    if blocks is not None:
        if not isinstance(blocks, dict) or set(blocks) - set(BLOCKS):
            p.append(f"{name}.register.blocks: {{block: hash}} for blocks {sorted(BLOCKS)}")
        elif not all(isinstance(v, str) and len(v) == 12 for v in blocks.values()):
            p.append(f"{name}.register.blocks: each a 12-digit hash (`enrollment.block_hash`)")
    fw = arm.get("forward")
    if fw is None:
        return p
    where = f"{name}.forward"
    if not isinstance(fw, dict):
        return p + [f"{where}: an object"]
    extra = set(fw) - FORWARD_KEYS
    if extra:
        return p + [f"{where}: unknown key {sorted(extra)[0]!r}"]
    p += [f"{where}: needs {k!r}" for k in FORWARD_NEEDED if k not in fw]
    if "start" not in arm:
        p.append(f"{where}: a forward rule reads from the start date, and there is none")
    if "measure" in fw and fw["measure"] not in MEASURES:
        p.append(f"{where}.measure: one of {list(MEASURES)}")
    if "min_obs" in fw and not (
        isinstance(fw["min_obs"], int) and not isinstance(fw["min_obs"], bool) and fw["min_obs"] >= 1
    ):
        p.append(f"{where}.min_obs: a whole number of at least 1")
    for k in ("kill_z", "drift_z"):
        if k in fw and not (_num(fw[k]) and fw[k] < 0):
            p.append(f"{where}.{k}: a negative number")
    if _num(fw.get("kill_z")) and _num(fw.get("drift_z")) and not fw["kill_z"] < fw["drift_z"]:
        p.append(f"{where}.kill_z: below drift_z")
    for k in ("field", "per"):
        if k in fw and not (isinstance(fw[k], str) and fw[k]):
            p.append(f"{where}.{k}: a ledger field name")
    if "beside" in fw and not (
        isinstance(fw["beside"], list) and all(isinstance(x, str) for x in fw["beside"])
    ):
        p.append(f"{where}.beside: a list of automation names")
    return p


SUGGEST_DAYS = 365


def _expiry_class(arm: dict) -> str:
    e = arm["expiry"]
    if e.get("kind") in ("dte", "market_days") and e.get("days") in (0, 1) and not e.get("tolerance"):
        return "0dte" if e["days"] == 0 else "1dte"
    if e.get("monthly"):
        return "monthly"  # standard monthlies only, which a monthlies store holds
    return "all"  # a nearer or farther listed expiry: a weekly or a monthly, which only `all` holds both of


CLOSE_TICK = 15 * 60 + 59  # the end-of-day chains' one tick on a full session (`DailyChainHistory.tick`)


def _cadence(arm: dict) -> str:
    """1d when the end-of-day chains can price the entry: a daily trigger, or a time entry whose window
    holds the 15:59 tick by the engine's own test (`entry_due`); else 1m."""
    e = arm["entry"]
    daily = e.get("kind") == "trigger" and (e.get("trigger") or {}).get("daily")
    at_close = False
    if e.get("kind") == "time":
        at = hhmm(e["at"])
        at_close = at <= CLOSE_TICK < at + e.get("window", 5)
    return "1d" if daily or at_close else "1m"


#: Why an entry inside the session on a later expiry is not covered: only the full set's intraday chain
#: stores replay it (the end-of-day chains price only the close), and none holds it yet.
NO_REPLAY = (
    "an entry inside the session on a later expiry is replayed from the full set's intraday chain stores, "
    "and none holds it yet"
)


#: The full set's intraday chain stores (backtest `fullset`): expiries 1-7 days out at one minute, 8-90
#: at five. An entry inside the session on a later expiry asks for its chain at five minutes, the
#: coarser of the two, so either store can cover it.
INTRADAY_STORES = ("-near-1m.db", "-mid-5m.db")
INTRADAY_CADENCE = "5m"


def _intraday_sources(symbol: str) -> list[src.Source]:
    """The full set's intraday chain stores that hold `symbol`: its own, or for an underlying added to
    the set the shared additions' stores, which name no symbols."""
    sym = symbol.upper()
    out = []
    for s in src.SOURCES:
        if s.probe.where.endswith(INTRADAY_STORES):
            if sym in s.symbols or (not s.symbols and sym not in src.FULL_SET):
                out.append(s)
    return out


def every_expiry_days(symbol: str) -> int:
    """How many calendar days out the symbol's intraday stores hold every listed expiry, without a
    gap from a day out (the registry's `every_expiry`: the near store's 1-7, and a middle store's own
    range where it declares one); 0 where none does. Past it they hold only the standard weeklies and
    monthlies, so a rule that lands only inside it is covered whatever the weekday, and one that can
    land further out on a day those do not hold is not."""
    reach = 0
    for first, last in sorted(s.every_expiry for s in _intraday_sources(symbol) if s.every_expiry):
        if first <= reach + 1:
            reach = max(reach, last)
    return reach


def past_reach(days: int) -> str:
    """Why an entry inside the session on a rule that can land past `days` is not covered."""
    return (
        f"past {days} days out the full set's intraday stores hold only the standard weeklies and "
        f"monthlies for this underlying, and this expiry rule can land on another day; keep both "
        f"expiries within {days} days, or take monthlies"
    )


def _whole(value) -> bool:
    return type(value) is int  # a bool is not a number of days


def span(rule: dict) -> tuple[int, int] | None:
    """The fewest and most calendar days out an expiry rule can land, or None where it has no bound
    (`at_least`, `after_near`, `market_days`, or a rule whose days are not whole numbers). A `weekly`
    rule lands within four days short of its `days`."""
    kind = rule.get("kind")
    if kind in ("dte", "calendar") and _whole(rule.get("days")):
        tol = rule.get("tolerance", 0)
        return (rule["days"] - tol, rule["days"] + tol) if _whole(tol) else None
    if kind == "weekly" and _whole(rule.get("days")):
        # The entry is the first session on or after the expiry less `days`: up to three days late
        # (a holiday Friday and the weekend), and the expiry up to a day early (a holiday Friday).
        return (max(rule["days"] - 4, 0), rule["days"])
    if kind == "between" and _whole(rule.get("max")):
        low = rule.get("min", 0)
        return (low, rule["max"]) if _whole(low) else None
    return None


def farthest(rule: dict, near: dict | None = None) -> int | None:
    """The farthest calendar day out an expiry rule can land, or None where it has no bound. `span`'s
    last day; `market_days` N within 7 days for every 4 trading days (no 7 days hold two market
    holidays), plus its tolerance. The standard monthlies are always listed, so the nearest listed
    expiry at or past a day lands within `cal.MONTHLY_REACH` of it, monthly or not: an `at_least`
    rule's days plus that, and an `after_near` rule's days past the farthest its near rule lands
    (`near`), plus that."""
    days = span(rule)
    if days is not None:
        return days[1]
    kind, n = rule.get("kind"), rule.get("days")
    if not _whole(n):
        return None
    if kind == "market_days":
        tol = rule.get("tolerance", 0)
        return 7 * -(-n // 4) + tol if _whole(tol) else None
    if kind == "at_least":
        return n + cal.MONTHLY_REACH
    base = farthest(near) if kind == "after_near" and near else None
    return None if base is None else base + n + cal.MONTHLY_REACH


def _store_reach(source: src.Source, expiry: str | None) -> int | None:
    """How many days out `source` holds the `expiry` class, where the registry bounds it (`reach`)."""
    return dict(source.reach).get(expiry)


def past_store_reach(need: dict, symbol: str) -> str | None:
    """Why a need inside the session is not held by the symbol's intraday stores that bound its class:
    its rule can land past the farthest of them (`farthest`), or has no farthest day. None otherwise."""
    if need["cadence"] != INTRADAY_CADENCE:
        return None
    bounds = [b for s in _intraday_sources(symbol) if (b := _store_reach(s, need.get("expiry"))) is not None]
    if not bounds:
        return None
    last, far = max(bounds), need.get("farthest")
    if far is not None and far <= last:
        return None
    lands = "has no farthest day" if far is None else f"can land {far} days out"
    return (
        f"this expiry rule {lands}, and the full set's intraday stores hold {need['expiry']} expiries only "
        f"to {last} days out; keep it within {last} days, or enter at the close"
    )


def _held_to(rule: dict | None, symbol: str) -> int | None:
    """The farthest day out a rule lands when the symbol's intraday stores hold every listed expiry
    over all of its days (1 to `every_expiry_days`; a same-day expiry is the same-day store's); else
    None."""
    days = span(rule) if rule else None
    if days is None or days[0] < 1 or days[1] > every_expiry_days(symbol):
        return None
    return days[1]


def asked_expiry(need: dict) -> str | None:
    """The expiry class coverage is asked for: none for a need held `within` the stores that hold
    every listed expiry over its days, though no single class names them."""
    return None if need.get("within") else need.get("expiry")


def replays(need: dict, source: src.Source) -> bool:
    """Whether the automation driver can replay `need` from `source`. A chain (and its greeks) on a
    same-day expiry comes from a store in the recorder's schema (`history.StoreHistory`); a later
    expiry at the close from end-of-day chains at the 15:59 tick (`history.DailyChainHistory`), and
    inside the session from the full set's intraday chain stores (`history.IntradayChainHistory`).
    A need held `within` N days reads each store claiming every listed expiry from a day out to N
    (`_parts`), and each of them must cover it (`_every_part`). Other fields are read as they are."""
    if need["field"] not in ("chain", "greeks"):
        return True
    if need.get("expiry") == "0dte":
        return "0dte" in source.expiries and source.probe.backend in ("sqlite", "store_cache")
    if need["cadence"] == "1d":
        return source.cadence == "1d"
    if need.get("within"):
        return source.every_expiry is not None  # which of them, `_parts` says
    if not source.probe.where.endswith(INTRADAY_STORES):
        return False
    bound = _store_reach(source, need.get("expiry"))
    return bound is None or (need.get("farthest") is not None and need["farthest"] <= bound)


def _reader(need: dict):
    """`replays` for one need, as `coverage`'s `only`."""
    return lambda source: replays(need, source)


def _parts(need: dict, symbol: str) -> list[tuple[int, int]]:
    """The ranges a need held `within` N days reads: each claimed range starting no later than N (the
    near store's 1-7, and a middle store's beside it when N is past a week). A position held to its
    near expiry walks down through every one of them."""
    held = _intraday_sources(symbol)
    return sorted({s.every_expiry for s in held if s.every_expiry and s.every_expiry[0] <= need["within"]})


def _every_part(ask, need: dict, symbol: str) -> dict:
    """`ask(only)`, a coverage answer, for each of a held need's `_parts`, as one answer: covered only
    when every part is, from the farthest part's store, through the earliest any of them reaches and
    at the thinnest density; not covered, the sources of the parts that fall short."""
    answers = [ask(lambda s, p=p: replays(need, s) and s.every_expiry == p) for p in _parts(need, symbol)]
    if len(answers) == 1:
        return answers[0]
    if not all(a.get("covered") for a in answers):
        short = [row for a in answers if not a.get("covered") for row in a.get("sources") or []]
        return {"covered": False, "best": None, "sources": short}
    rows = [next((r for r in a.get("sources") or [] if r.get("source") == a["best"]), {}) for a in answers]
    far = dict(rows[-1])
    far["through"] = min((r["through"] for r in rows if r.get("through")), default=far.get("through"))
    densities = [r["density"] for r in rows if r.get("density") is not None]
    far["density"] = min(densities) if densities else far.get("density")
    return {"covered": True, "best": answers[-1]["best"], "sources": [far]}


def _far_class(arm: dict) -> str:
    """The far expiry's class: an `after_near` rule's monthly or every expiry, any other rule's own."""
    rule = arm["far_expiry"]
    if rule.get("kind") == "after_near":
        return "monthly" if rule.get("monthly") else "all"
    return _expiry_class({"expiry": rule})


def _far_leg(leg: dict) -> bool:
    return leg.get("expiry") == "far"


def needs(arm: dict) -> list[dict]:
    """What a backtest of `arm` reads: [{"field", "expiry"?, "cadence", "far"?}]. The near chain
    comes first. A structure with a far leg also reads the far expiry's chain (`"far": True`): a
    later expiry, so at the close from the end-of-day chains and inside the session from the full
    set's intraday chain stores.

    A chain need inside the session for every expiry (`all`) whose rule lands only where the symbol's
    intraday stores hold every listed expiry (`every_expiry_days`) carries `within`: the farthest day
    out it lands, which names the store asked for it (`replays`). Any other inside the session for
    `all` or monthlies carries `farthest` (see there), as the intraday stores hold monthlies only so
    far out."""
    expiry, cadence = _expiry_class(arm), _cadence(arm)
    # A later expiry inside the session: the intraday chain stores, the coarser at five minutes.
    chain_cadence = INTRADAY_CADENCE if cadence == "1m" and expiry != "0dte" else cadence

    def held(cls: str, rule: dict | None, cadence: str) -> dict:
        if cadence != INTRADAY_CADENCE or cls not in ("all", "monthly"):
            return {}
        to = _held_to(rule, arm["symbol"]) if cls == "all" else None
        # Not held within: the farthest it lands, also for the monthly alternative to an `all` need.
        return {"within": to} if to else {"farthest": farthest(rule or {}, arm.get("expiry"))}

    near_held = held(expiry, arm.get("expiry"), chain_cadence)
    out = [{"field": "chain", "expiry": expiry, "cadence": chain_cadence, **near_held}]
    legs = arm["legs"]
    near = [g for g in legs if not _far_leg(g)]
    if any((leg.get("strike") or {}).get("rule") == "delta" for leg in near):
        out.append({"field": "greeks", "expiry": expiry, "cadence": chain_cadence, **near_held})
    far = [g for g in legs if _far_leg(g)]
    if far and arm.get("far_expiry"):
        far_class, far_cadence = _far_class(arm), INTRADAY_CADENCE if cadence == "1m" else cadence
        far_held = held(far_class, arm["far_expiry"], far_cadence)
        out.append({"field": "chain", "expiry": far_class, "cadence": far_cadence, "far": True, **far_held})
        if any((leg.get("strike") or {}).get("rule") == "delta" for leg in far):
            out.append(
                {"field": "greeks", "expiry": far_class, "cadence": far_cadence, "far": True, **far_held}
            )
    e = arm["entry"]
    intraday_trigger = e.get("kind") == "orb" or (
        e.get("kind") == "trigger" and not (e.get("trigger") or {}).get("daily")
    )
    if intraday_trigger:
        out.append({"field": "spot", "cadence": "1m"})
    return out


def run_chain(arm: dict) -> dict:
    """The chain need a run's source is named for: the near chain, or with a far leg entered inside
    the session the far one, since the run then reads the full set's intraday chain stores (which
    hold the same-day expiry beside them)."""
    chains = [n for n in needs(arm) if n["field"] == "chain"]
    far = next((n for n in chains if n.get("far")), None)
    return far if far is not None and far["cadence"] == INTRADAY_CADENCE else chains[0]


def _past_near(need: dict) -> bool:
    """A chain need inside the session on every expiry that the near store alone does not hold."""
    return (
        need["field"] in CHAIN_FIELDS
        and need.get("expiry") == "all"
        and need["cadence"] == INTRADAY_CADENCE
        and not need.get("within")
    )


def _holding(answer: dict) -> bool:
    """Whether a coverage answer lists a source holding anything (one that comes near)."""
    return any(s.get("first") for s in answer.get("sources") or [])


def suggestion(
    arm: dict, inventory: dict, today: date, coverage, *, licensed_ok: bool = False
) -> dict | None:
    """None when every block is backtested; else {"blocks", "window", "needs": [{..., "covered",
    "source", "licensed"}], "possible", "licensed"}. `coverage` is `core.sources.coverage` (passed in,
    so this stays pure). The window ends at the last finished session, or where the covering stores
    stop when one is a few sessions behind (`sources.LAG`). A need for every expiry that our own stores
    miss but would cover for monthlies only says so (`monthly`, asked as the need is, `licensed` where a
    licensed store covers them). Our own stores are asked first for
    each need; only when they fall short and `licensed_ok` (the licence allows new work) is a licensed
    store asked, and a need it covers is marked `licensed`. The suggestion is `licensed` when any need
    is, so its result will be too."""
    lab = labels(arm)
    open_blocks = [b for b, r in lab.items() if r["state"] != BACKTESTED]
    if not open_blocks:
        return None
    last = cal.previous_trading_day(today)  # the last finished session; today's is not in a store yet
    end = last.isoformat()
    start = date.fromordinal(last.toordinal() - SUGGEST_DAYS).isoformat()
    rows = []
    for need in needs(arm):

        def ask(licensed: bool, need=need) -> dict:
            def call(only):
                return coverage(inventory, need["field"], arm["symbol"], start, end, cadence=need["cadence"],
                                expiry=asked_expiry(need), licensed=licensed, only=only)  # fmt: skip

            return _every_part(call, need, arm["symbol"]) if need.get("within") else call(_reader(need))

        got, licensed, nearest_licensed = ask(False), False, False
        if not got.get("covered") and licensed_ok:
            vendor = ask(True)
            if vendor.get("covered"):
                got, licensed = vendor, True
            elif not _holding(got) and _holding(vendor):
                # Not covered either way: the reason names the licensed store that comes nearest.
                got, nearest_licensed = vendor, True
        row = {**need, "covered": bool(got.get("covered")), "source": got.get("best"), "licensed": licensed}
        if row["covered"]:
            best = next((s for s in got.get("sources") or [] if s.get("source") == got["best"]), {})
            row["through"] = best.get("through") or end
        else:
            # The nearest our stores come: the first source holding anything, with its span and why it
            # falls short (own recordings that began recently, a source without the expiry).
            near = next((s for s in got.get("sources") or [] if s.get("first")), None)
            beyond = past_store_reach(need, arm["symbol"])
            if beyond is not None:
                # The symbol's intraday stores hold this class, never as far out as the rule lands.
                row["why"] = beyond
            elif near is not None:
                row["nearest"] = {k: near.get(k) for k in ("source", "first", "last", "why")}
                if nearest_licensed:
                    row["nearest"]["licensed"] = True
            elif _past_near(need) and _holding(
                coverage(
                    inventory,
                    need["field"],
                    arm["symbol"],
                    start,
                    end,
                    cadence=need["cadence"],
                    licensed=licensed_ok,
                    only=_reader(need),
                )  # fmt: skip
            ):
                # The symbol's intraday stores hold it, only not on every expiry this rule can land on.
                row["why"] = past_reach(every_expiry_days(arm["symbol"]))
            elif (
                need["field"] in ("chain", "greeks")
                and need.get("expiry") != "0dte"
                and need["cadence"] != "1d"
            ):
                row["why"] = NO_REPLAY
            elif not got.get("sources"):
                row["why"] = (
                    f"none of our stores holds {need.get('expiry') or 'its'} expiries at {need['cadence']}"
                )
            if need.get("expiry") == "all" and not need.get("within"):
                # Every expiry is asked for since the rule can land on a weekly; monthlies may be held.
                # A rule held within the near store's reach lands no further out than a week, so
                # monthlies are no alternative to it.
                # Asked as the need itself is: our own stores first, a licensed one only where they
                # fall short and the licence allows new work.
                def monthlies(licensed: bool, need=need) -> dict:
                    return coverage(inventory, need["field"], arm["symbol"], start, end,
                                    cadence=need["cadence"], expiry="monthly", licensed=licensed,
                                    only=_reader({**need, "expiry": "monthly"}))  # fmt: skip

                alt, alt_licensed = monthlies(False), False
                if not alt.get("covered") and licensed_ok:
                    alt, alt_licensed = monthlies(True), True
                if alt.get("covered"):
                    held = next((s for s in alt.get("sources") or [] if s.get("source") == alt["best"]), {})
                    row["monthly"] = {
                        "source": alt["best"],
                        "first": held.get("first"),
                        "through": held.get("through"),
                        **({"licensed": True} if alt_licensed else {}),
                    }
        rows.append(row)
    possible = all(r["covered"] for r in rows)
    if possible and rows:
        end = min(r["through"] for r in rows)  # a store a session or two behind: the run ends where it does
    return {
        "blocks": open_blocks,
        "window": [start, end],
        "needs": rows,
        "possible": possible,
        "licensed": any(r["licensed"] for r in rows),
        # One of the full set's own seven; any other underlying can be added to it (the Builder offers to).
        "full_set": arm["symbol"].upper() in src.FULL_SET,
        "windows": windows(arm, inventory, today, coverage, licensed_ok=licensed_ok),
    }


#: No window starts before this: the chain stores reach no further back.
EARLIEST = "2010-01-04"
#: A store holding less of its span's sessions than this is not offered (a short sample store); Dolt's
#: thin early years (about three days a week) are above it and offered as thin.
OFFER_DENSITY = 0.5
CHAIN_FIELDS = ("chain", "greeks")


def _window(arm: dict, inventory: dict, start: str, end: str, coverage, source: src.Source) -> dict | None:
    """A run over `start`..`end` with the chain (and its greeks) from `source`, every other need from a
    store as `suggestion` asks one (our own, the vendor's only alongside a licensed chain). None unless
    every need is covered. The chain is taken at any density and the density is reported, so a thin
    span (Dolt before 2025) is a choice made knowingly, never a refusal."""
    out = {"start": start, "end": end, "source": source.name, "licensed": source.licensed, "density": None}
    run = run_chain(arm)
    for need in needs(arm):
        # The run's own chain (and every chain at the close, one end-of-day source) from `source`;
        # the other expiry inside the session from whichever store replays it.
        pinned = need["field"] in CHAIN_FIELDS and (
            need["cadence"] == "1d" or bool(need.get("far")) == bool(run.get("far"))
        )
        only = (lambda s, n=need: s.name == source.name and replays(n, s)) if pinned else _reader(need)
        if need.get("within"):
            # Every part of the held range must cover the window. The run's own chain is taken at any
            # density from the window's licence; the other leg's asks our own first, at the floor.
            def held(part_only, licensed, n=need, floor=0.0 if pinned else src.DENSE):
                return coverage(
                    inventory, n["field"], arm["symbol"], start, end, cadence=n["cadence"],
                    expiry=None, licensed=licensed, only=part_only, min_density=floor,
                )  # fmt: skip

            first = source.licensed if pinned else False
            got = _every_part(lambda o, lic=first: held(o, lic), need, arm["symbol"])
            if not got.get("covered") and not pinned and source.licensed:
                got = _every_part(lambda o: held(o, True), need, arm["symbol"])
        else:
            got = coverage(inventory, need["field"], arm["symbol"], start, end, cadence=need["cadence"],
                           expiry=asked_expiry(need), licensed=source.licensed if pinned else False,
                           only=only, min_density=0.0 if pinned else src.DENSE)  # fmt: skip
        if not got.get("covered") and not pinned and source.licensed and not need.get("within"):
            got = coverage(inventory, need["field"], arm["symbol"], start, end, cadence=need["cadence"],
                           expiry=asked_expiry(need), licensed=True, only=only)  # fmt: skip
        if not got.get("covered"):
            return None
        row = next((s for s in got.get("sources") or [] if s.get("source") == got.get("best")), {})
        out["end"] = min(out["end"], row.get("through") or end)
        if pinned and row.get("density") is not None:
            out["density"] = row["density"] if out["density"] is None else min(out["density"], row["density"])
    out["thin"] = out["density"] is not None and out["density"] < src.DENSE
    out["holds"] = source.holds
    out["key"] = f"{source.name}:{out['start']}:{out['end']}"
    return out


def windows(arm: dict, inventory: dict, today: date, coverage, *, licensed_ok: bool = False) -> list[dict]:
    """The windows a Builder run may take, from what the stores hold, our own first: for each store the
    driver can replay the chain from, the last year it holds and everything it holds, each ending where
    the store stops (a store that stopped early still offers its span). A licensed store is offered
    only while the licence allows new work, and only for a window that starts before every one of our
    own. A store holding under `OFFER_DENSITY` of its span is left out, and of two stores with the same
    span the first (finest cadence) is kept; a window inside one already offered (as licensed or not)
    is left out. Each is {"key", "start", "end", "source", "licensed", "density", "thin", "holds"};
    `key` is what a run names. Pure over `coverage` and the registry."""
    last = cal.previous_trading_day(today).isoformat()
    year = date.fromordinal(cal.previous_trading_day(today).toordinal() - SUGGEST_DAYS).isoformat()
    chain = run_chain(arm)
    out: list[dict] = []
    for licensed in (False, True) if licensed_ok else (False,):
        spans = coverage(inventory, "chain", arm["symbol"], EARLIEST, last, cadence=chain["cadence"],
                         expiry=asked_expiry(chain), licensed=licensed, only=_reader(chain),
                         min_density=0.0)  # fmt: skip
        for row in spans.get("sources") or []:
            if not row.get("first") or row.get("licensed", False) != licensed:
                continue
            try:
                source = src.by_name(row["source"])
            except KeyError:
                continue
            first, stop = max(row["first"], EARLIEST), min(row.get("last") or last, last)
            if first > stop:
                continue
            earliest_own = min((w["start"] for w in out if not w["licensed"]), default=None)
            for lo in dict.fromkeys((max(first, year), first)):
                if licensed and earliest_own is not None and lo >= earliest_own:
                    continue  # the vendor's only where it reaches further back than our own
                w = _window(arm, inventory, lo, stop, coverage, source)
                if w is None or (w["density"] is not None and w["density"] < OFFER_DENSITY):
                    continue
                inside = any(
                    x["licensed"] == w["licensed"] and x["start"] <= w["start"] and w["end"] <= x["end"]
                    for x in out
                )
                if not inside:
                    out.append(w)
    return out


def structure_name(arm: dict, strategy: dict | None) -> str | None:
    """What `arm` trades in a few words: its legs' own name, else the label of the `strategy` recognized in
    them (`strategies.recognize`)."""
    from . import arms, daywords, strategies

    named = daywords.structure(arms.internal_legs(arm))
    if strategy is not None and (named is None or " legs" in named):
        return strategies.STRATEGIES[strategy["strategy"]]["label"]
    return named


def builder_view(arm: dict, suggestion_row: dict | None) -> dict:
    """One automation as the Builder page shows it: its identity, each block with its keys and label,
    its start and forward rule, and the backtest suggestion when it has one. `structure` names what it
    trades and `strategy` is the one whose settings write its legs (`strategies.recognize`), or None."""
    from . import strategies

    strategy = strategies.recognize(arm)
    lab = labels(arm)
    reg = arm.get("register") or {}
    return {
        "name": arm["name"],
        "group": arm.get("group"),
        "symbol": arm["symbol"],
        "structure": structure_name(arm, strategy),
        "strategy": strategy,
        "enabled": bool(arm.get("enabled", True)),
        "note": arm.get("note"),
        "start": arm.get("start"),
        "register": {"item": reg["item"], "verdict": reg["verdict"]} if reg else None,
        "summary": summary(arm),
        "blocks": [
            {"block": b, "state": lab[b]["state"], "keys": {k: arm[k] for k in keys if k in arm}}
            for b, keys in BLOCKS.items()
        ],
        "forward": arm.get("forward"),
        "suggestion": suggestion_row,
    }


def joins(arm: dict, today: date) -> bool:
    """Whether the paper loop may enter `arm` on `today`: on or after its start, when it has one."""
    return "start" not in arm or today.isoformat() >= arm["start"]


def forward_rows(arms: dict[str, dict]) -> list[dict]:
    """Each enrolled automation's forward check as a register-shaped row: {"id", "study", "forward"}.
    The orchestrator's `forward-checks` reads these beside the register's own."""
    out = []
    for name, arm in sorted(arms.items()):
        fw = arm.get("forward")
        if not fw or "start" not in arm:
            continue
        block = {
            "module": MODULE,
            "schema": SCHEMA,
            "arm": name,
            "since": arm["start"],
            "reference": None,
            **fw,
        }
        out.append({"id": f"automation:{name}", "study": f"{name}, forward test", "forward": block})
    return out
