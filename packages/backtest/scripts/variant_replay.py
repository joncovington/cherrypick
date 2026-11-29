"""The advisor's variants of one saved automation (#1548): what the model may be told, and the replay
that tests what it proposed.

    python packages/backtest/scripts/variant_replay.py inputs --name iron-fly-1000 \\
        --run builder-iron-fly-1000-2611180930
    python packages/backtest/scripts/variant_replay.py run --name iron-fly-1000 \\
        --run builder-iron-fly-1000-2611180930 --split 2026-03-02 \\
        --brief <brief.json> --batch <batch.json> --out variants-iron-fly-1000-2611181000

The rules are `cherrypick.backtest.variantgrid`; this script reads and writes.

- **`inputs`** prints the inputs document the advisor builds its brief from: the automation as the
  run stored it, the schema in words (`automations.builderform.schema`, the tables the module's own
  check reads), what the settings grid and the idea search already try, and every variant already
  replayed on this automation with its design-part word only (`variantgrid.verdict`). No figure from
  any run is in it; the advisor whitelists it again.
- **`run`** replays a batch the advisor sealed, over the run its brief named, as the settings grid
  replays its settings (`exit_grid`'s run, store and one pass of the driver). The batch is checked
  first (`variantgrid.problems`); each variant is the run's automation with its patchable keys the
  proposal's (`variantgrid.arm_of`), its legs read in the engine's spelling, and is refused before the
  replay where the module's check refuses it, where it needs another kind of history than the run
  read, or where it repeats the base, a grid setting or a variant already replayed on this run. A
  variant that changes one number or one time is replayed a step either side as well, for its
  plateau. Every variant already replayed on this run is in the count (`family`).
- **The result** (`--out`, `variants-<automation>-<YYMMDDHHMM>`) goes beside the run it read: licensed
  when the run was, never into the repo. It keeps each variant's name, change and hypothesis, so a
  later brief is built without reading the advisor's files, and every replay's trades over the span.

Progress is reported overall and per symbol (`core.progress`): the replay by session, then the
placebo's draws.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import automation_backtest as ab  # noqa: E402  (the Builder backtest's own store choice)
import exit_grid as eg  # noqa: E402  (the grid's run, store and replay)
from cherrypick.automations import arms as ens_arms  # noqa: E402
from cherrypick.automations import builderform, events, gates  # noqa: E402
from cherrypick.core import jsonio, progress  # noqa: E402
from cherrypick.core.clock import ET  # noqa: E402

from cherrypick.backtest import exitgrid, ideafiles, ideasearch, paths, settings  # noqa: E402
from cherrypick.backtest import variantgrid as vg  # noqa: E402

JOB = "variant_replay-run"
PREFIX = "variants-"
OUT = re.compile(r"^variants-[a-z0-9][a-z0-9-]*-\d{10}$")


def _say(doc: dict) -> None:
    print(json.dumps(doc))


def _results(name: str) -> list[dict]:
    return [doc for _p, doc, _lic in ideafiles.named_results(PREFIX, name)]


# --------------------------------------------------------------------------- inputs
def schema_words() -> dict[str, str]:
    """Each setting of an automation in words, in the spelling the run stores (legs as `right` and a
    signed `side`), from the tables the module's own check reads (those `builderform.schema` serves the
    Builder, without its dated event lookups)."""

    def kinds(table: dict) -> str:
        return "; ".join(f"{k} ({', '.join(f'{p}' + ('' if req else '?') for p, req in v.items())})"
                         for k, v in table.items())  # fmt: skip

    labels = sorted({*events.RULE_LABELS, *events.STORE_LABELS, *events.SYMBOL_LABELS})
    sc = {
        "expiry": ens_arms.EXPIRY_KEYS,
        "far_expiry": {**ens_arms.EXPIRY_KEYS, "after_near": ens_arms.AFTER_NEAR_KEYS},
        "entry": builderform.ENTRY_KINDS,
        "event_labels": labels,
        "exits": sorted(ens_arms.EXIT_KEYS),
    }
    strikes = "; ".join(f"{k} ({', '.join(v)})" for k, v in ens_arms.STRIKE_KEYS.items())
    gate_list = "; ".join(
        f"{g['gate']} ({', '.join(p['name'] for p in g['params'])})"
        for g in (builderform._gate(n, fn) for n, (_, fn) in gates.REGISTRY.items())
    )
    return {
        "name": "the automation's name (not patchable)",
        "symbol": "the underlying (not patchable)",
        "size": "the contracts or risk per trade (not patchable)",
        "limits": "the caps on open positions and entries a day (not patchable)",
        "expiry": f"an object, its kind one of: {kinds(sc['expiry'])}; ? marks an optional key",
        "far_expiry": f"an object for legs on a second expiry, its kind one of: {kinds(sc['far_expiry'])}",
        "entry": f"an object, its kind one of: {kinds(sc['entry'])}; times are HH:MM Eastern",
        "weekdays": "a list of the weekdays it enters on, 0 Monday to 4 Friday",
        "skip_events": f"an object: labels, a list of {', '.join(sc['event_labels'])}; through_expiry, "
        "true or false",
        "legs": "a list, replaced whole; each leg {name, right C or P, side: signed contracts (+ bought, "
        f"- sold, 1 to {ens_arms.MAX_LEG_QUANTITY} either way), strike: {{rule, ...}}, expiry near or far "
        f"(optional)}}; strike rules: {strikes}",
        "gates": f"a list of filters, each {{gate, its parameters}}: {gate_list}",
        "exit": f"an object of exit rules, any of: {', '.join(sc['exits'])}",
    }


def covered() -> dict[str, list[dict]]:
    """What the settings grid and the idea search already try, in words: a variant should not repeat them."""
    grid = [
        {"axis": axis, "words": spec["words"].replace("{v}", "N"), "values": list(spec["values"])}
        for axis, spec in exitgrid.AXES.items()
    ]
    ideas = [
        {"dim": dim, "words": words, "bins": list(bins)}
        for dim, (words, _e, bins, _u) in ideasearch.DIMS.items()
    ]
    ideas.append({"dim": "event", "words": "skip an event day", "bins": list(ideasearch.EVENT_LABELS)})
    return {"grid": grid, "ideas": ideas}


def earlier(name: str) -> list[dict]:
    """Every variant already replayed or refused on this automation: its name, change, hypothesis and
    design-part word, never a figure."""
    out = []
    for doc in _results(name):
        rows = [
            {"name": v.get("name"), "diff": v.get("diff"), "hypothesis": v.get("hypothesis"),
             "verdict": vg.verdict(doc, vid)}
            for table in ("variants", "refused")
            for vid, v in (doc.get(table) or {}).items()
        ]  # fmt: skip
        out.append({"variants": rows})
    return out


def cmd_inputs(args) -> int:
    s = settings.load(None)
    found = ideafiles._runs_by_name(args.name).get(args.run)
    split = ideafiles.run_split(found[0]) if found else None
    if split is None:
        _say({"ok": False, "error": f"no Builder run {args.run!r} of {args.name} with a span"})
        return 1
    try:
        _doc, _licensed, base = eg.the_run(args.name, args.run, split, s)
    except eg.Stop as exc:
        _say({"ok": False, "error": str(exc)})
        return exc.code
    _say(
        {
            "automation": args.name,
            "run": args.run,
            "split": split,
            "arm": base,
            "schema": {"fields": schema_words()},
            "covered": covered(),
            "earlier": earlier(args.name),
        }
    )
    return 0


# --------------------------------------------------------------------------- the replay
def _history_kind(arm: dict) -> tuple:
    one = {"_": {**arm, "enabled": True}}
    return ab.same_day(one), ab.intraday(one), tuple(sorted(ab.volume_symbols(one)))


def _module_check(arm: dict) -> str | None:
    problems = ens_arms.validate({k: v for k, v in arm.items() if k != "budget"})
    return problems[0] if problems else None


def admitted(brief: dict, batch: dict, base: dict, name: str, earlier_docs: list[dict]):
    """The batch's variants the replay takes, their neighbours, and why each other was refused:
    (menu, variants, leaves, chosen, refused)."""
    base_i = {**base, "legs": ens_arms.internal_legs(base)}
    seen = {vg.fingerprint(base_i, name): "the automation itself"}
    for vid, row in exitgrid.variants(base_i).items():
        seen.setdefault(vg.fingerprint(row["arm"], row["arm"]["name"]), f"the grid's {vid}")
    for doc in earlier_docs:
        for vid, v in (doc.get("variants") or {}).items():
            seen.setdefault(vg.fingerprint(v["arm"], v["arm"]["name"]), f"{doc.get('name')}'s {vid}")
    kind = _history_kind(base_i)
    menu, variants, leaves, refused = {}, {}, {}, {}
    chosen = {name: {**base, "enabled": True}}
    for p in batch.get("proposals") or []:
        vid = p["id"]
        about = {"name": p.get("name"), "diff": p.get("diff"), "hypothesis": p.get("hypothesis")}
        arm = vg.arm_of(base, brief["patchable"], p.get("arm") or {})
        arm["legs"] = ens_arms.internal_legs(arm)
        why = _module_check(arm)
        if why is None and _history_kind(arm) != kind:
            why = "it needs another kind of history than the run read"
        fp = vg.fingerprint(arm, name)
        if why is None and fp in seen:
            why = f"the same as {seen[fp]}"
        if why is not None:
            refused[vid] = {**about, "reason": why}
            continue
        seen[fp] = f"this batch's {vid}"
        own = exitgrid._own(arm, exitgrid.variant_name(name, vid), name)
        variants[vid] = {**about, "arm": own}
        menu[vid] = {"axis": vg.AXIS, "words": p.get("name")}
        chosen[own["name"]] = {**own, "enabled": True}
        sides = {}
        for side, nb in vg.neighbours(base_i, arm).items():
            if _module_check(nb["arm"]) is not None or _history_kind(nb["arm"]) != kind:
                continue
            nid = vg.neighbour_id(vid, side)
            chosen[exitgrid.variant_name(name, nid)] = {
                **exitgrid._own(nb["arm"], exitgrid.variant_name(name, nid), name),
                "enabled": True,
            }
            sides[side] = nb["value"]
        leaf = vg.changed_leaf(base_i, arm)
        if leaf is not None:
            leaves[vid] = {"path": list(leaf[0]), "base": leaf[1], "value": leaf[2], "sides": sides}
    return menu, variants, leaves, chosen, refused


def _read(path: str) -> dict | None:
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def cmd_run(args) -> int:
    if not OUT.match(args.out) or not args.out.startswith(f"{PREFIX}{args.name}-"):
        _say({"ok": False, "error": f"--out must be {PREFIX}{args.name}-YYMMDDHHMM"})
        return 1
    brief, batch = _read(args.brief), _read(args.batch)
    if brief is None or batch is None:
        _say({"ok": False, "error": "the brief and the batch must be readable JSON"})
        return 1
    s = settings.load(None)
    try:
        doc, licensed, base = eg.the_run(args.name, args.run, args.split, s)
    except eg.Stop as exc:
        _say({"ok": False, "error": str(exc)})
        return exc.code
    split = ideafiles.run_split(doc)
    if args.split != split:
        _say({"ok": False, "error": f"the split is {split} for this run, not {args.split}"})
        return 1
    on_run = [d for d in _results(args.name) if d.get("run") == args.run]
    replayed = {(d.get("batch") or {}).get("sha256") for d in on_run}
    problems = vg.problems(
        brief, batch, base, automation=args.name, run=args.run, split=split, replayed=replayed
    )
    if problems:
        _say({"ok": False, "error": problems[0], "problems": problems})
        return 1
    menu, variants, leaves, chosen, refused = admitted(brief, batch, base, args.name, on_run)
    symbol = str(doc["symbol"]).upper()
    start, end = doc["sessions"][0], doc["sessions"][-1]
    try:
        source, h, sessions, vix_daily, volumes = eg.the_store(args.name, base, doc, s)
    except eg.Stop as exc:
        _say({"ok": False, "error": str(exc)})
        return exc.code
    with progress.Reporter(JOB) as rep:
        by_arm = eg.replay(chosen, h, sessions, vix_daily, volumes, symbol, rep) if menu else {}
        base_trades = by_arm.pop(args.name, [])
        trades = {vid: by_arm.get(exitgrid.variant_name(args.name, vid), []) for vid in variants}
        for vid, leaf in leaves.items():
            for side in leaf["sides"]:
                nid = vg.neighbour_id(vid, side)
                trades[nid] = by_arm.get(exitgrid.variant_name(args.name, nid), [])
        rep.split("draws", [symbol] * args.draws, unit="draws")
        searched = vg.search(
            base_trades,
            trades,
            menu,
            leaves,
            sessions,
            split,
            earlier=vg.family(on_run, args.run, split),
            draws=args.draws,
            tick=lambda _done: rep.advance("draws", key=symbol),
        )
    result = {
        "name": args.out,
        "kind": "advisor_variants",
        "automation": args.name,
        "run": args.run,
        "symbol": symbol,
        "source": source.name,
        "licensed": licensed or source.licensed,
        "sessions": [start, end],
        "replayed_sessions": sessions,
        "base_matches_run": eg.matches_run(base_trades, doc) if menu else None,
        "batch": {k: batch.get(k) for k in ("sha256", "brief_sha256", "model", "model_id", "created_at")},
        "variants": variants,
        "neighbours": leaves,
        "refused": refused,
        "ideas": batch.get("ideas") or [],
        **searched,
        "trades": {"base": base_trades, **trades},
        "declared": [],
        "held_out_uses": [],
        "generated_at": datetime.now(ET).isoformat(timespec="seconds"),
    }
    out = paths.automations_dir(result["licensed"]) / f"{args.out}.json"
    jsonio.write_json_atomic(out, result)
    _say({"ok": True, "path": str(out), "tried": searched["tried"], "family": searched.get("family"),
          "survivors": searched["survivors"], "refused": len(refused)})  # fmt: skip
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    ip = sub.add_parser("inputs", help="the inputs document the advisor builds its brief from")
    ip.add_argument("--name", required=True, help="the saved automation")
    ip.add_argument("--run", required=True, help="the Builder run's result name")
    ip.set_defaults(fn=cmd_inputs)
    rn = sub.add_parser("run", help="replay one sealed batch over its run and write the result")
    rn.add_argument("--name", required=True, help="the saved automation")
    rn.add_argument("--run", required=True, help="the Builder run's result name")
    rn.add_argument("--split", required=True, help="the first held-out day, fixed when queued")
    rn.add_argument("--brief", required=True, help="the advisor's sealed brief")
    rn.add_argument("--batch", required=True, help="the advisor's sealed batch, made from that brief")
    rn.add_argument("--out", required=True, help="the result's file name")
    rn.add_argument("--draws", type=int, default=exitgrid.DRAWS)
    rn.set_defaults(fn=cmd_run)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
