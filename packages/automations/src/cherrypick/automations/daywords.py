"""The day read's words: what an automation trades, what kept it out and what it checks. Pure.

`day.read` gives these to the console's today page, which words nothing of its own:

- `structure` names what an automation trades from its legs and their strike rules ("Double calendar").
- `verdict` sorts a session's decision for the page's groups: it entered, it is waiting, an input was
  missing, it or its group already holds the most it may, one of its rules said no (`entries.by_rule`), or
  no trade could be placed (no listed expiry, no strike, no price, a size of none).
- `gate_reading` is a gate that said no as numbers and words: the reading, what it needs, both ends of its
  range, and the 0 to 100 scale for a reading that has one.
- `brief` is the same in one short line, and `rules` every rule an automation checks before it enters.

A gate's sentence is the Builder's (`words.GATES`), filled by `ahead._fill`.
"""

from __future__ import annotations

from . import ahead as ahead_mod
from . import entries, gates, words

#: Refusals for what is already held or already at risk, its own or its group's.
FULL = frozenset({"max_open", "group_max_open", "group_risk"})
#: Gates whose reading runs from 0 to 100 by definition.
HUNDRED = frozenset({"rsi", "stoch", "vol_index_rank", "vol_index_percentile"})
#: Names shorter than `words.GATES`' labels, for one line.
SHORT = {
    "change_pct": "move today",
    "sd_change": "move today",
    "open_change_pct": "move since the open",
    "vix_level": "VIX",
    "vix_change_pct": "VIX today",
    "gex_ratio": "gamma ratio",
    "mid_price": "price of the trade",
    "bid_ask": "bid to ask",
}


# --------------------------------------------------------------------------- what it trades
def _credit(short: dict, long: dict) -> bool | None:
    """Whether the strike rules put the sold leg of a one-expiry spread nearer the money than the bought
    one; None where they do not say."""
    s, b = short.get("strike") or {}, long.get("strike") or {}
    further = 1 if short["right"] == "C" else -1  # the way a strike goes out of the money
    if b.get("rule") == "from_leg" and b.get("leg") == short.get("name") and b.get("points"):
        return b["points"] * further > 0
    if s.get("rule") == "from_leg" and s.get("leg") == long.get("name") and s.get("points"):
        return s["points"] * further < 0
    if s.get("rule") == b.get("rule") == "delta" and s.get("target") != b.get("target"):
        return s["target"] > b["target"]
    return None


def _same_strike(legs: list[dict]) -> bool:
    """Whether every far leg sits at a near leg's strike: placed on it, or both placed by one rule."""
    near = [g.get("strike") for g in legs if g.get("expiry") != "far"]

    def at_near(strike: dict) -> bool:
        on_it = strike.get("rule") == "from_leg" and not strike.get("points")
        return strike.get("rule") == "same_as" or on_it or strike in near

    return all(at_near(g.get("strike") or {}) for g in legs if g.get("expiry") == "far")


def _one_strike(a: dict, b: dict) -> bool:
    """Whether two legs of one expiry are sold at one strike: one is placed on the other."""

    def on(x: dict, y: dict) -> bool:
        s = x.get("strike") or {}
        at = s.get("rule") == "same_as" or (s.get("rule") == "from_leg" and not s.get("points"))
        return at and not s.get("pct") and s.get("leg") == y.get("name")

    return on(a, b) or on(b, a)


def structure(legs: list[dict]) -> str | None:
    """What these legs make, in a few words; "N legs" where it has no common name."""
    if not legs:
        return None
    puts = [g for g in legs if g["right"] == "P"]
    calls = [g for g in legs if g["right"] == "C"]
    sold, bought = [g for g in legs if g["side"] < 0], [g for g in legs if g["side"] > 0]
    single = all(abs(g["side"]) == 1 for g in legs)
    side = "put" if not calls else "call" if not puts else None
    if any(g.get("expiry") == "far" for g in legs):
        kind = "calendar" if _same_strike(legs) else "diagonal"
        if single and len(legs) == 2 and len(sold) == 1 and side:
            return f"{side.capitalize()} {kind}"
        if single and len(puts) == len(calls) == 2 and len(sold) == 2:
            return f"Double {kind}"
        return f"{len(legs)} legs, two expiries"
    if len(legs) == 1 and single:
        return f"{'Short' if sold else 'Long'} {side}"
    if single and len(legs) == 2 and len(sold) == 1 and side:
        credit = _credit(sold[0], bought[0])
        return f"{side.capitalize()} {'' if credit is None else 'credit ' if credit else 'debit '}spread"
    if single and len(legs) == 2 and side is None and len(sold) != 1:
        return f"{'Short' if sold else 'Long'} strangle"
    if single and len(puts) == len(calls) == 2 and len(sold) == 2:
        if len({g["right"] for g in sold}) == 2:
            return "Iron fly" if _one_strike(*sold) else "Iron condor"
    if side and len(legs) == 3 and sum(g["side"] for g in legs) == 0:
        return f"{side.capitalize()} butterfly"
    return f"{len(legs)} leg{'' if len(legs) == 1 else 's'}"


# --------------------------------------------------------------------------- what it decided
def verdict(state: str, reason: str | None) -> str:
    """Which group of the page a decision belongs to."""
    if state in ("entered", "pending", "no_data"):
        return state
    if reason in FULL:
        return "full"
    return "rule" if reason is not None and entries.by_rule(reason) else "unplaced"


def _stopped(arm: dict | None, gate: str, value) -> list[dict]:
    """The automation's gates this refusal can be of: the one of that name, or where it has several, those
    whose range the reading is outside. Two that read different strikes can both be left."""
    same = [g for g in (arm or {}).get("gates") or [] if g.get("gate") == gate]
    if len(same) < 2 or not isinstance(value, int | float) or isinstance(value, bool):
        return same
    out = [
        g
        for g in same
        if (g.get("min") is not None and value < g["min"]) or (g.get("max") is not None and value > g["max"])
    ]
    return out or same


def needs(gate: dict) -> str | None:
    """What a gate lets through, without its name: "50 or more", "0 to 0.7%", "flat or down"."""
    name = gate.get("gate")
    sentence = words.GATES.get(name, {}).get("sentence", "")
    lo, hi = gate.get("min"), gate.get("max")
    if name in ahead_mod.ZERO_BOUND and (lo is None) != (hi is None) and 0 in (lo, hi):
        return "flat or down" if hi == 0 else "flat or up"
    if name == "reward_risk":
        return f"{ahead_mod.number(lo)}% of the risk or more"
    if name == "bid_ask":
        return f"${ahead_mod.number(hi)} wide or less"
    if "{range}" not in sentence:
        # A yes-or-no gate: its sentence is the rule, less the subject its name gives.
        said = ahead_mod._fill(sentence, gate)
        return said.removeprefix("the price is ") or None
    before, after = sentence.split("{range}")
    unit = "$" if before.endswith("$") else ""
    low, high = (None if v is None else f"{unit}{ahead_mod.number(v)}" for v in (lo, hi))
    if lo is not None and hi is not None:
        return f"{low} to {high}{after}"
    if lo is not None:
        return f"above {unit}0{after}" if 0 < lo < ahead_mod.TINY else f"{low}{after} or more"
    return None if hi is None else f"{high}{after} or less"


def _read(gate: str, value, spec: dict) -> str | None:
    """A reading in its unit, with as many decimals as it takes to show which side of a bound it fell."""
    if value is None or isinstance(value, bool | dict | list):
        return None
    sentence = words.GATES.get(gate, {}).get("sentence", "")
    for digits in range(2, 7):
        shown = round(value, digits)
        outside = any(
            b is not None and (value < b if low else value > b)
            for b, low in ((spec.get("min"), True), (spec.get("max"), False))
        )
        kept = all(
            b is None or not (value < b if low else value > b) or (shown < b if low else shown > b)
            for b, low in ((spec.get("min"), True), (spec.get("max"), False))
        )
        if not outside or kept:
            break
    text = f"{shown:,.{digits}f}".rstrip("0").rstrip(".")
    text = "0" if text == "-0" else text
    percent = "}%" in sentence
    dollars = "${" in sentence
    return f"{'$' if dollars else ''}{text}{'%' if percent else ''}"


def bounds(gate: dict) -> list[dict]:
    """The ends of a gate's range that are set, as numbers and in its unit: {side, value, read}."""
    ends = ((side_, gate.get(side_)) for side_ in ("min", "max"))
    return [{"side": s, "value": v, "read": _read(gate["gate"], v, {})} for s, v in ends if v is not None]


def gate_reading(arm: dict | None, gate: str, value) -> dict:
    """A gate that said no: its label, what it read, what it needs and the numbers to draw it with."""
    w = words.GATES.get(gate, {})
    found = _stopped(arm, gate, value)
    spec = found[0] if found and len({needs(g) for g in found}) == 1 else {}
    said = {ahead_mod._fill(w["sentence"], g) for g in found} if "sentence" in w else set()
    rule = f"It enters only when {said.pop()}." if len(said) == 1 else None
    numeric = isinstance(value, int | float) and not isinstance(value, bool)
    return {
        "gate": gate,
        "label": w.get("label", gate.replace("_", " ")),
        "value": value,
        "read": _read(gate, value, spec),
        "rule": rule,
        "needs": needs(spec) if spec else None,
        "min": spec.get("min") if numeric else None,
        "max": spec.get("max") if numeric else None,
        "scale": [0, 100] if numeric and gate in HUNDRED else None,
    }


def gate_words(g: dict) -> str:
    """A gate that said no, as sentences."""
    if g["read"] is not None:
        return f"{g['label']} was {g['read']}." + (f" {g['rule']}" if g["rule"] else "")
    if g["gate"] == "above_ma" and g["needs"]:
        return f"The price was not {g['needs']}. {g['rule']}"
    if g["gate"] == "no_position_today":
        return f"Another automation had already entered or held a trade. {g['rule'] or ''}".strip()
    return f"{g['label']}: no."


def brief(reason: str | None, decision: dict) -> str | None:
    """Why it did not enter, in one short line: "stochastic 31, needs 50 or more"."""
    g = decision.get("gate")
    if g is not None and decision["state"] == "passed":
        name = SHORT.get(g["gate"], g["label"][:1].lower() + g["label"][1:])
        if g["label"][:2].isupper() and g["gate"] not in SHORT:
            name = g["label"]
        if g["read"] is None:
            if g["gate"] == "no_position_today":
                return "another automation held a trade"
            return f"price not {g['needs']}" if g["gate"] == "above_ma" and g["needs"] else f"{name}: no"
        return f"{name} {g['read']}" + (f", needs {g['needs']}" if g["needs"] else "")
    if reason is not None and reason.startswith("event:"):
        return f"skips {ahead_mod._event_name(reason[len('event:') :])}"
    text = decision.get("words")
    if not text:
        return None
    said = text.rstrip(".").removeprefix("It ")
    return said[:1].lower() + said[1:] if not said[:2].isupper() else said


#: What stopped an entry, in the few words a list of reasons has room for. A gate's is `kept_out`'s.
KEPT_OUT = {
    "max_open": "Already full",
    "group_max_open": "Its group was full",
    "group_risk": "Its group's risk was full",
    "group_per_day": "Its group had entered enough",
    "group_same_side": "Its group held a trade like it",
    "entered_today": "Had entered already that day",
    "every_days": "Too soon after its last entry",
    "one_per_expiry": "Held a trade on that expiry",
    "half_day_no_entries": "Half day",
    "weekday": "Not one of its weekdays",
    "off_cycle": "Not its turn in the cycle",
    "entry_not_due": "Its signal did not fire",
    "no_breakout": "No breakout",
    "no_expiry": "No expiry fits its rule",
    "no_far_expiry": "No far expiry fits its rule",
    "unpriced": "A leg had no price",
    "unrealistic_price": "Its price made no sense",
    "undefined_risk": "Its risk had no limit",
    "size": "Too big for its budget",
    "no_spot": "No price for its underlying",
    "no_prev_close": "No previous close",
    "no_chain": "No option chain",
    "no_fresh_quote": "Old quotes",
    "no_fresh_quotes": "Old quotes",
    "no_snapshot": "No view of the market",
    "no_tick_in_window": "The loop did not run",
    "trail_incomplete": "Prices missing since the open",
    "no_volume": "No volume recorded",
    "event_dates_unknown": "Event dates not known",
    "stale_bars": "Daily bars missing a session",
    "no_data": "Its data was missing",
    "needs_intraday": "Its data was missing",
}
#: A gate's subject in those words, where `SHORT` and its label do not start a line well.
SUBJECT = {
    "change_pct": "Day's move",
    "sd_change": "Day's move",
    "open_change_pct": "Move since the open",
    "vix_level": "VIX",
    "vix_change_pct": "VIX's move",
    "gex_ratio": "Gamma ratio",
    "mid_price": "Price of the trade",
    "bid_ask": "Bid to ask",
}


def side(g: dict) -> str | None:
    """How a reading missed, without its name: "too low", "too high", "not flat or down". None for one that
    is not a number, or that the rule as given lets through."""
    v = g["value"]
    if not isinstance(v, int | float) or isinstance(v, bool):
        return None
    low = g["min"] is not None and v < g["min"]
    if not low and not (g["max"] is not None and v > g["max"]):
        return None
    if g["needs"] in ("flat or down", "flat or up"):
        return f"not {g['needs']}"
    return "too low" if low else "too wide" if g["gate"] == "bid_ask" else "too high"


def kept_out(reason: str | None, decision: dict) -> str | None:
    """What kept an automation out, short enough to count by: "Stochastic too low", "Already full". None for
    one that entered or has still to decide."""
    if decision["state"] in ("entered", "pending"):
        return None
    reason = reason or "no_tick_in_window"
    g = decision.get("gate")
    if g is not None:
        name = SUBJECT.get(g["gate"], g["label"])
        if decision["state"] == "no_data":
            return f"{name} could not be read"
        if g["gate"] == "above_ma":
            return "Price under its average"
        if g["gate"] == "no_position_today":
            return "Another automation held a trade"
        return f"{name} {side(g) or 'outside its range'}"
    if reason.startswith("event:"):
        return f"Skips {ahead_mod._event_name(reason[len('event:') :])}"
    if reason.startswith("strike:"):
        return "No strike fits its rule"
    return KEPT_OUT.get(reason) or reason.replace("_", " ").capitalize()


# --------------------------------------------------------------------------- what it checks
#: The checks `engine.decide` reads that are no gate and no event, as the Builder's page names them.
CHECKS = {
    "symbol": "Symbol",
    "weekday": "Weekday",
    "off_cycle": "Its cycle",
    "entry_due": "Entry time",
    "entry_not_due": "Entry time",
    "half_day_no_entries": "Full session",
    "limits": "Open positions",
    "max_open": "Open positions",
    "entered_today": "Entries today",
    "every_days": "Days since its last entry",
    "group_per_day": "Its group's entries today",
    "group_max_open": "Its group's open positions",
    "expiry": "Expiry",
    "no_expiry": "Expiry",
    "one_per_expiry": "One per expiry",
    "far_expiry": "Far expiry",
    "no_far_expiry": "Far expiry",
    "strikes": "Strikes",
    "group_same_side": "Its group's other trades",
    "unpriced": "Prices of the legs",
    "unrealistic_price": "Price of the trade",
    "undefined_risk": "Risk of the trade",
    "size": "Contracts",
    "group_risk": "Its group's risk",
}


def signal_wait(arm: dict, value, minute: int | None) -> tuple[str, str] | None:
    """(reading, sentence) where an entry that waits on the market is inside its window and is not due:
    the clock is not what stops it. None for an entry at a fixed time, and outside the window."""
    from . import feed

    e = arm.get("entry") or {}
    trigger = e.get("trigger") or {}
    if minute is None or e.get("kind") not in ("trigger", "orb") or (
        "at" in trigger and not trigger.get("only_when")
    ):  # fmt: skip
        return None
    first, last = feed.entry_window(arm)
    if not first <= minute <= last:
        return None
    if e["kind"] == "orb":
        if value is None:
            return "no breakout yet", "The price has not broken out of its opening range yet"
        return "broke out earlier", "The price broke out earlier, and it enters only at that minute"
    if value not in ("not_yet", "missed"):
        return "could not be read", "What its signal reads was missing"
    if value == "missed":
        return "fired earlier", "Its signal fired earlier, and its time to enter has passed"
    if "at" in trigger:
        return "not met", "Its time has come, and what it waits for is not so"
    return "not fired yet", "Its signal has not fired yet"


def _plain(name: str, value, arm: dict, held: int | None, window: str | None, clock: str | None):
    """(what it read, what it needs) for a check that is no gate and no event."""
    if name == "weekday" and isinstance(value, int):
        days = ", ".join(ahead_mod.DAY_NAMES[d][:-1] for d in sorted(arm["weekdays"]) if 0 <= d < 5)
        return (ahead_mod.DAY_NAMES[value][:-1] if value < 5 else "the weekend"), days
    if name in ("entry_due", "entry_not_due"):
        minute = None if clock is None else int(clock[:2]) * 60 + int(clock[3:])
        waits = signal_wait(arm, value, minute) if name == "entry_not_due" else None
        return (clock if waits is None else f"{clock}, {waits[0]}"), window
    if name == "every_days":
        gap = (arm.get("limits") or {}).get("every_days")
        return (None if value is None else str(value)), (None if gap is None else f"{gap} or more")
    if name in ("group_per_day", "group_max_open"):
        return (None if value is None else str(value)), None
    if name in ("limits", "max_open"):
        most = (arm.get("limits") or {}).get("max_open")
        return (None if held is None else str(held)), (None if most is None else f"fewer than {most}")
    if name in ("expiry", "far_expiry"):
        return (None if value is None else str(value)), None
    if name == "strikes" and isinstance(value, dict):
        return " / ".join(ahead_mod.number(v) for v in value.values()), None
    if name == "size":
        count = value.get("count") if isinstance(value, dict) else value
        return (None if count is None else str(count)), None
    return None, None


def checks(arm: dict, read: list, *, held: int | None = None, window: str | None = None,
           clock: str | None = None) -> dict:  # fmt: skip
    """The checks the engine read deciding `arm` (`Decision.checks`, in order), each named with its
    reading and what it needs, and under `rest` the rules it never reached: the engine stops at the first
    that says no, so those have no reading. `held` is how many positions it holds, `window` its entry
    window and `clock` the minute it was decided at."""
    market = {"market": [], "structure": []}
    for g in arm.get("gates") or []:
        market[gates.stage_of(g)].append(g)
    left = [*market["market"], *market["structure"]]  # the order `decide` reads them in
    skip = arm.get("skip_events") or {}
    events_left = list(skip.get("labels") or [])
    rows = []
    for name, passed, value in read:
        row = {"check": name, "passed": bool(passed), "value": value, "read": None, "needs": None}
        kind, _, rest = name.partition(":")
        if kind == "gate":
            g = next((x for x in left if x.get("gate") == rest), {"gate": rest})
            left = [x for x in left if x is not g]
            row["label"] = words.GATES.get(rest, {}).get("label", rest.replace("_", " "))
            row["read"], row["needs"] = _read(rest, value, g), needs(g)
        elif kind == "event":
            events_left = [x for x in events_left if x != rest]
            row["label"] = ahead_mod._event_name(rest)
            row["read"] = "not known" if value == "unknown" else "in the way" if value else "none"
            row["needs"] = "none"
        elif kind == "strike":
            row["label"] = "Strikes"
        else:
            row["label"] = CHECKS.get(name, name.replace("_", " ").capitalize())
            row["read"], row["needs"] = _plain(name, value, arm, held, window, clock)
        rows.append(row)
    unread = [{"label": ahead_mod._event_name(x), "needs": "none"} for x in events_left]
    unread += [
        {"label": words.GATES.get(g.get("gate"), {}).get("label", str(g.get("gate"))), "needs": needs(g)}
        for g in left
    ]
    return {"checks": rows, "rest": unread}


#: The checks that only say it was due and had room, which one row covers when they all passed.
DUE = ("weekday", "entry_due", "limits")


def checked(arm: dict, read: list, *, window: str | None = None, clock: str | None = None) -> list[dict]:
    """Every rule in the order the engine reads them, each {check, label, state, read, needs}: `state` is
    "ok", "bad" for the one that ended the try, or "rest" for one never reached. Being due with room is one
    row ("due"), and so are the events that were not in the way ("events")."""
    held = next((v for name, ok, v in read if name == "max_open" and not ok), None)
    got = checks(arm, read, held=held, window=window, clock=clock)
    rows: list[dict] = []
    due = [r for r in got["checks"] if r["check"] in DUE and r["passed"]]
    if due:
        room = any(r["check"] == "limits" for r in due)
        rows.append(_row("due", "Due, with room" if room else "Due", "ok"))
    passed: list[dict] = []

    def events(found: list[dict], state: str) -> None:
        if found:
            names = ", ".join(r["label"] for r in found)
            rows.append(_row("events", "Events it skips", state, "none" if state == "ok" else None, names))

    for r in got["checks"]:
        if r in due:
            continue
        if r["check"].startswith("event:") and r["passed"] and r["read"] == "none":
            passed.append(r)
            continue
        events(passed, "ok")
        passed = []
        rows.append(_row(r["check"], r["label"], "ok" if r["passed"] else "bad", r["read"], r["needs"]))
    events(passed, "ok")
    skips = list((arm.get("skip_events") or {}).get("labels") or [])
    names = {ahead_mod._event_name(x) for x in skips}
    events([r for r in got["rest"] if r["label"] in names], "rest")
    rows += [
        _row("gate", r["label"], "rest", None, r["needs"]) for r in got["rest"] if r["label"] not in names
    ]
    return rows


def _row(check: str, label: str, state: str, read: str | None = None, need: str | None = None) -> dict:
    return {"check": check, "label": label, "state": state, "read": read, "needs": need}


def rules(arm: dict | None, stopped: str | None = None, value=None) -> list[dict]:
    """Every rule an automation checks before it enters: the events it skips, then its gates in their
    order, each with what it needs. `stopped` is the session's refusal and `value` its reading, marked on
    its rule; on none where two rules of one name could each have said no."""
    if arm is None:
        return []
    out = []
    skip = arm.get("skip_events") or {}
    labels = skip.get("labels") or []
    if labels:
        names = ", ".join(ahead_mod._event_name(x) for x in labels)
        through = ", through its expiry" if skip.get("through_expiry") else ""
        out.append(
            {
                "name": "Skips",
                "needs": f"{names}{through}",
                "stopped": stopped is not None and stopped.startswith("event:"),
            }
        )
    no = _stopped(arm, stopped[len("gate:") :], value) if (stopped or "").startswith("gate:") else []
    for g in arm.get("gates") or []:
        w = words.GATES.get(g.get("gate"), {})
        out.append(
            {
                "name": w.get("label", str(g.get("gate")).replace("_", " ")),
                "needs": needs(g) or "",
                "stopped": len(no) == 1 and g is no[0],
            }
        )
    return out
