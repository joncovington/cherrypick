"""The advisor's variants of one saved automation (#1548): what the model may be told, and the replay
that tests what it proposed.

    python packages/backtest/scripts/variant_replay.py inputs --name iron-fly-1000 \\
        --run builder-iron-fly-1000-2611180930
    python packages/backtest/scripts/variant_replay.py run --name iron-fly-1000 \\
        --run builder-iron-fly-1000-2611180930 --split 2026-03-02 \\
        --brief <brief.json> --batch <batch.json> --out variants-iron-fly-1000-2611181000

The rules are `cherrypick.backtest.variantgrid`; this script reads and writes.

- **`inputs`** prints the inputs document the advisor builds its brief from: the automation as the
  run stored it, the schema in words (`automations.builderform.tables`, the tables the module's own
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

A replay cut short resumes as the settings grid's does (`exit_grid.replay`), under this script's own
job and code.

Progress is reported overall and per symbol (`core.progress`): the load of the run's store by step,
the replay by session, then the placebo's draws.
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
from cherrypick.automations import builderform  # noqa: E402
from cherrypick.core import jsonio, progress  # noqa: E402
from cherrypick.core.clock import ET  # noqa: E402

from cherrypick.backtest import exitgrid, ideafiles, ideasearch, ledger, paths, settings  # noqa: E402
from cherrypick.backtest import variantgrid as vg  # noqa: E402

JOB = "variant_replay-run"
#: The code a batch's replay rests on, for resuming it (`exit_grid.replay`): the grid's, and this script.
REPLAY_CODE = (*eg.REPLAY_CODE, "packages/backtest/scripts/variant_replay.py")
PREFIX = "variants-"
OUT = re.compile(r"^variants-[a-z0-9][a-z0-9-]*-\d{10}$")


def _say(doc: dict) -> None:
    print(json.dumps(doc))


def _results(name: str) -> list[dict]:
    return [doc for _p, doc, _lic in ideafiles.named_results(PREFIX, name)]


# --------------------------------------------------------------------------- inputs
def schema_words() -> dict[str, str]:
    """Each setting of an automation in words, in the spelling the run stores (legs as `right` and a
    signed `side`), from the tables the module's own check reads (`builderform.tables`, which the
    Builder's schema serves too)."""

    def kinds(table: dict) -> str:
        return "; ".join(f"{k} ({', '.join(f'{p}' + ('' if req else '?') for p, req in v.items())})"
                         for k, v in table.items())  # fmt: skip

    sc = builderform.tables()
    strikes = "; ".join(f"{k} ({', '.join(v['keys'])})" for k, v in sc["strike_rules"].items())
    gate_list = "; ".join(f"{g['gate']} ({', '.join(p['name'] for p in g['params'])})" for g in sc["gates"])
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
    try:
        _doc, _licensed, base, split = eg.the_run(args.name, args.run, None, settings.load(None))
    except eg.Stop as exc:
        return eg.fail(exc)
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
def checker(base: dict):
    """Why the replay refuses a variant of `base`: the module's own check, or a history it cannot read
    on the run's store (`automation_backtest.history_kind`)."""
    kind = ab.history_kind({**base, "legs": ens_arms.internal_legs(base)})

    def check(arm: dict) -> str | None:
        if why := eg.refusal(arm):
            return why
        return None if ab.history_kind(arm) == kind else "it needs another kind of history than the run read"

    return check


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
    if any((paths.automations_dir(lic) / f"{args.out}.json").exists() for lic in (False, True)):
        _say({"ok": False, "error": f"{args.out} exists already: a result is never replaced"})
        return 1
    brief, batch = _read(args.brief), _read(args.batch)
    if brief is None or batch is None:
        _say({"ok": False, "error": "the brief and the batch must be readable JSON"})
        return 1
    s = settings.load(None)
    try:
        doc, licensed, base, _split = eg.the_run(args.name, args.run, args.split, s)
    except eg.Stop as exc:
        return eg.fail(exc)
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
    got = vg.admit(
        brief, batch, base, args.name, on_run, read_legs=ens_arms.internal_legs, check=checker(base)
    )
    symbol = str(doc["symbol"]).upper()
    start, end = doc["sessions"][0], doc["sessions"][-1]
    ran = bool(got["variants"])
    # Counted before the replay: a result on disk is in the suite's ledger, and a failure costs no replay.
    points = ledger.arm_points(
        {key: got["chosen"][arm] for key, arm in got["names"].items() if arm in got["chosen"]}
    )
    ledger.record("advisor_variants", args.out, points, start, end)
    with progress.Reporter(JOB) as rep:
        try:
            source, store, h, sessions, vix_daily, volumes = eg.the_store(args.name, base, doc, s, rep)
        except eg.Stop as exc:
            rep.finish("failed")
            return eg.fail(exc)
        by_arm, rs = {}, None
        if ran:
            by_arm, rs = eg.replay(
                got["chosen"], h, sessions, vix_daily, volumes, symbol, rep,
                source=source, store=store, job=JOB, code=REPLAY_CODE,
            )  # fmt: skip
        base_trades = by_arm.get(args.name, [])
        trades = {key: by_arm.get(arm, []) for key, arm in got["names"].items()}
        rep.split("draws", [symbol] * args.draws, unit="draws")
        searched = vg.search(
            base_trades,
            trades,
            got["variants"],
            got["leaves"],
            sessions,
            split,
            earlier=vg.family(on_run, args.run, split),
            draws=args.draws,
            tick=lambda _done: rep.advance("draws", key=symbol),
        )
    licensed = licensed or source.licensed
    result = {
        "name": args.out,
        "kind": "advisor_variants",
        "automation": args.name,
        "run": args.run,
        "symbol": symbol,
        "source": source.name,
        "licensed": licensed,
        "sessions": [start, end],
        "replayed_sessions": sessions,
        **(eg.matches_run(base_trades, doc) if ran else {"base_matches_run": None, "base_mismatch": None}),
        "batch": {k: batch.get(k) for k in ("sha256", "brief_sha256", "model", "model_id", "created_at")},
        "variants": got["variants"],
        "neighbors": got["leaves"],
        "refused": got["refused"],
        "ideas": batch.get("ideas") or [],
        **searched,
        "trades": {"base": base_trades, **trades},
        "declared": [],
        "held_out_uses": [],
        "generated_at": datetime.now(ET).isoformat(timespec="seconds"),
    }
    out = paths.automations_dir(licensed) / f"{args.out}.json"
    jsonio.write_json_atomic(out, result)
    if rs is not None:
        rs.finish()
    _say({"ok": True, "path": str(out), "tried": searched["tried"], "family": searched["family"],
          "survivors": searched["survivors"], "refused": len(got["refused"])})  # fmt: skip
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
