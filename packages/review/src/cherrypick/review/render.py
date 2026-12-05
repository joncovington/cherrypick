"""Markdown render of a fact set.

Renders, never computes. Every number here comes from the written artifact, so this file and the
console page and the narrative cannot disagree about what happened — the failure mode that produced
six incomparable report families in the first place.

Layout follows the reading it is for: the daily exception first (what needs attention today), then
what each module did, then the trend. Anything unmeasured prints as `—` rather than `0`, because a
report that renders "not recorded" as a number is how a cost model came to look 90% cheaper than it
was.
"""

from __future__ import annotations

from cherrypick.core.config import first_present as _first_present
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.review import facts as _facts
from cherrypick.review import paths as _paths
from cherrypick.review import trends as _trends


def _money(value) -> str:
    return "—" if value is None else f"{value:,.2f}"


def _pct(value) -> str:
    return "—" if value is None else f"{value * 100:.1f}%"


def _count(value) -> str:
    return "—" if value is None else f"{value:,}"


def _value(value) -> str:
    """A number of unknown units -- module-native expectations are counts for one module and
    dollars for another, so this formats without asserting which."""
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:,.2f}"
    return f"{value:,}"


def _attention(facts: dict) -> list[str]:
    """What a reader needs to see before anything else. Empty is a real and good answer."""
    out = []
    for name, m in (facts.get("modules") or {}).items():
        if not m.get("ok"):
            out.append(f"**{name}** could not be read — {m.get('reason')}")
            continue
        health = m.get("health") or {}
        if not health.get("loop_ticked"):
            out.append(f"**{name}** did not tick at all this session — a stopped loop, not a quiet day")
        if health.get("errors"):
            out.append(f"**{name}** logged {health['errors']} iteration error(s)")
        suspected = (m.get("sample") or {}).get("suspected_break")
        if suspected:
            out.append(
                f"**{name}** looks like a regime change with no journaled break — "
                f"{suspected['trades']} trades against a trailing median of "
                f"{suspected['trailing_median_trades']:.0f} ({suspected['ratio']}x). "
                "Trends either side of it are not comparable until it is journaled."
            )
        if (m.get("sample") or {}).get("breaks") is None:
            out.append(
                f"**{name}** does not track measurement breaks — its trend assumes a "
                "continuity nothing verified"
            )
    return out


def _slippage_cell(r: dict) -> str:
    basis = r.get("slippage_basis")
    if r.get("slippage") is None:
        return "n/r"
    tag = {"in_gross": " (in gross)", "cost": " (cost)"}.get(basis or "", "")
    return f"{_money(r['slippage'])}{tag}"


def _money_table(facts: dict) -> list[str]:
    """Each module's costs as separate columns (fact set v10 on): gross - fees - settlement -
    charged slippage = net, where slippage `(in gross)` is already inside gross and is shown as a
    measure only. Settlement never recorded reads n/r, not 0. A set written before v10 has only the
    total, and the table says so instead of inventing the split."""
    rows = [(n, m) for n, m in (facts.get("modules") or {}).items() if m.get("ok")]
    if not rows:
        return []
    if not any("fees" in (m.get("results") or {}) for _, m in rows):
        return ["_Costs are one total (`cost`) in this fact set; the split arrived with v10._", ""]
    out = ["| Module | Gross | Fees | Settlement | Slippage | Net |", "|---|---:|---:|---:|---:|---:|"]
    for name, m in rows:
        r = m["results"]
        settlement = "n/r" if r.get("settlement") is None else _money(r["settlement"])
        if r.get("settlement") is not None and r.get("settlement_unrecorded"):
            settlement += f" ({r['settlement_unrecorded']} n/r)"
        out.append(
            f"| {name} | {_money(r.get('gross'))} | {_money(r.get('fees'))} | {settlement} | "
            f"{_slippage_cell(r)} | {_money(r.get('net'))} |"
        )
    out += [
        "",
        "_Slippage **(in gross)** is already conceded in the modelled fill (meic, flies) and is a "
        "measure, never subtracted again; **(cost)** is charged against fills at mid and is part of "
        "the net. n/r = not recorded._",
        "",
    ]
    return out


def render(session: str, window: int = _trends.DEFAULT_WINDOW) -> str:
    facts = _facts.read(session)
    if not facts:
        return f"# Review — {session}\n\n_No fact set written for this session._\n"

    L: list[str] = []
    L.append(f"# Suite review — {session}")
    L.append("")
    L.append(
        f"_Status **{facts['status']}** · fact set v{facts['fact_version']} · paper books._"
        + (
            "  \n_Provisional: the overnight module has not settled yet, so its realised P&L lands "
            "in the next session's report._"
            if facts["status"] == _facts.STATUS_PROVISIONAL
            else ""
        )
    )
    L.append("")

    # --- needs attention -----------------------------------------------------
    L.append("## Needs attention")
    L.append("")
    attention = _attention(facts)
    if attention:
        for item in attention:
            L.append(f"- {item}")
    else:
        L.append("_Nothing flagged: every module ticked, none errored, and no unjournaled regime change._")
    L.append("")

    # --- the day -------------------------------------------------------------
    L.append("## What each module did")
    L.append("")
    L.append(
        "_No suite total, deliberately: these books differ in scale by more than an order of "
        "magnitude, so a combined figure describes the largest one and implies it describes all "
        "three._"
    )
    L.append("")
    L.append("| Module | Closed | Net | Capital at risk | Return on risk | Wins | Raw n | Events |")
    L.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    set_apart: list[str] = []
    for name, m in (facts.get("modules") or {}).items():
        if not m.get("ok"):
            L.append(f"| {name} | — | — | — | — | — | — | — |")
            continue
        # A module that sets arms apart (MEIC, fact_version 11) is a row of its pooled arms and one row
        # per group left out, each adding up on its own; the money table below keeps the whole ledger.
        lines = [(name, {**m["results"], "return": m["return"], "sample": m.get("sample") or {}})]
        if "pooled" in m:
            lines = [(f"{name} (arms)", m["pooled"])]
            lines += [(f"{name} · {group}", line) for group, line in m["set_apart"].items()]
            set_apart.append(name)
        for label, r in lines:
            ret, sample = r["return"], r["sample"]
            L.append(
                f"| {label} | {_count(r['closed'])} | {_money(r['net'])} | "
                f"{_money(ret.get('capital_at_risk'))} | {_pct(ret.get('on_max_risk'))} | "
                f"{_count(r['wins'])} | {_count(sample.get('n'))} | {_count(sample.get('effective_n'))} |"
            )
    L.append("")
    if set_apart:
        L.append(
            f"_**{', '.join(set_apart)}** is split: the arms pooled, then each arm group set apart from them "
            "(the sampling arm `control`, the past advisor arms `advised:*`) on a row of its own, because "
            "each trades hundreds of condors a session against the arms' handful. Its money table below is "
            "the whole ledger._"
        )
        L.append("")
    L.append(
        "_**Events** is the independent-observation count: trades sharing a symbol and session "
        "share one market event. A book with hundreds of trades on one name in one session has "
        "one event, not hundreds._"
    )
    L.append("")
    L.extend(_money_table(facts))

    # --- arms ----------------------------------------------------------------
    # For MEIC and flies the comparison between arms IS the experiment: they run against the same
    # underlying on the same sessions, which makes it a paired test. A module-level row averages
    # them and hides it — MEIC's `open` takes no stops at all while its width arms stop most of
    # the book on a moving day, and the module total shows none of that.
    # `by_arm` from fact_version 8; `by_profile` in every set written before it. Renders are run
    # over old sessions routinely, so both spellings are read here for good.
    arm_blocks = {
        n: _first_present(m, "by_arm", "by_profile", default={})
        for n, m in (facts.get("modules") or {}).items()
        if m.get("ok") and len(_first_present(m, "by_arm", "by_profile", default={}) or {}) > 1
    }
    if arm_blocks:
        L.append("## By arm")
        L.append("")
        L.append(
            "_Same underlying, same sessions — a paired comparison, which is why these are worth "
            "more than their sample size alone suggests._"
        )
        L.append("")
        L.append("| Module | Arm | Centred by | Closed | Net | Capital at risk | Return on risk | Wins |")
        L.append("|---|---|---|---:|---:|---:|---:|---:|")
        collapsed: list[str] = []
        for name, arms in arm_blocks.items():
            # An arm whose entries all used one centring rule, where another arm used the same one,
            # ran that arm's strategy under a different name for the session.
            by_rule: dict[str, list[str]] = {}
            for arm, g in arms.items():
                if g.get("centred_by"):
                    by_rule.setdefault(g["centred_by"], []).append(arm)
            for rule, sharing in by_rule.items():
                if len(sharing) > 1:
                    collapsed.append(f"**{name}**: {', '.join(sorted(sharing))} all centred `{rule}`")
            for arm, g in sorted(arms.items(), key=lambda kv: -kv[1]["net"]):
                ret = g.get("return") or {}
                L.append(
                    f"| {name} | {arm} | {g.get('centred_by') or '—'} | {_count(g['closed'])} | "
                    f"{_money(g['net'])} | {_money(ret.get('capital_at_risk'))} | "
                    f"{_pct(ret.get('on_max_risk'))} | {_count(g['wins'])} |"
                )
        L.append("")
        if collapsed:
            L.append(
                "_Arms sharing a centring rule for a whole session are **not independent that "
                "session** — a GEX-centred arm degrades to ATM when the streamer has no open "
                "interest cached, at which point it is the control arm under another name. Read "
                "their agreement as one arm run twice, not as two arms concurring:_"
            )
            for item in collapsed:
                L.append(f"- {item}")
            L.append("")

    # --- expected vs observed ------------------------------------------------
    L.append("## Expected against observed")
    L.append("")
    L.append("_Each module against its own model — they are not comparable with each other._")
    L.append("")
    for name, m in (facts.get("modules") or {}).items():
        if not m.get("ok"):
            continue
        e = m.get("expected_vs_observed") or {}
        expected, observed = e.get("expected"), e.get("observed")
        if expected is None and observed is None:
            L.append(f"- **{name}** ({e.get('basis', 'n/a')}): nothing to compare this session")
            continue
        # Half a comparison is still worth printing -- flies books carry an actual with no model
        # on some days -- but the missing half prints as unmeasured, never as the string "None".
        L.append(
            f"- **{name}** ({e.get('basis')}): expected {_value(expected)}, observed {_value(observed)}"
            + ("  _(no model recorded for this session)_" if expected is None else "")
        )
    L.append("")

    # --- carried overnight ---------------------------------------------------
    carried = {
        n: m["carried_overnight"]
        for n, m in (facts.get("modules") or {}).items()
        if m.get("ok") and m["carried_overnight"]["positions"]
    }
    if carried:
        L.append("## Carried overnight")
        L.append("")
        for name, c in carried.items():
            unknown = c.get("capital_unknown") or 0
            missing = f" (+{unknown} of unknown capital)" if unknown else ""
            L.append(
                f"- **{name}**: {c['positions']} position(s), "
                f"{_money(c['capital_at_risk'])} at risk{missing} — no realised P&L until they settle"
            )
        L.append("")

    # --- trend ---------------------------------------------------------------
    L.append(f"## Trend (up to {window} sessions)")
    L.append("")
    L.append(
        "_A trend never crosses a measurement break: results either side of one are not the same "
        "experiment. Where a window collapsed to a session or two, that is the evidence there is._"
    )
    L.append("")
    L.append("| Module | Sessions | Stopped at break | Closed | Net | Win rate | Events |")
    L.append("|---|---:|---|---:|---:|---:|---:|")
    apart_lines = []
    for name in _facts.MODULES:
        t = _trends.trend(name, session, window)
        stopped = t["stopped_at_break"] or ("— (none tracked)" if t["tracks_breaks"] is False else "—")
        # A module that sets arms apart (MEIC, #1738) reads its pooled arms in the row, as its section
        # does; each group set apart gets a line of its own under the table.
        row = t["arms"] or t
        L.append(
            f"| {name} | {t['sessions_used']}/{t['sessions_requested']} | {stopped} | "
            f"{_count(row['closed'])} | {_money(row['net'])} | {_pct(row['win_rate'])} | "
            f"{_count(t['effective_n'])} |"
        )
        for group, g in t["set_apart"].items():
            apart_lines.append(
                f"- {name}, set apart: **{group}** ({', '.join(g['arms'])}) — {_count(g['closed'])} closed, "
                f"{_money(g['net'])}, win rate {_pct(g['win_rate'])}"
            )
    L.append("")
    if apart_lines:
        L.extend(apart_lines)
        L.append("")

    L.append("---")
    L.append("")
    L.append(
        f"_Generated from `{_paths.facts_path(session).name}`. Every figure above is read from that "
        "artifact, never recomputed — if this disagrees with the console or the narrative, one of "
        "them has a bug rather than a different opinion._"
    )
    L.append("")
    return "\n".join(L)


def write(session: str, window: int = _trends.DEFAULT_WINDOW):
    target = _paths.render_path(session)
    write_text_atomic(target, render(session, window))
    return target
