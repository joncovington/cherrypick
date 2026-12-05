"""The library screen (#1729): one scouted candidate and its settings grid, replayed on the design part of
its window only, every try counted in the library's ledger.

    python packages/backtest/scripts/library_screen.py plan --batch <scout batch> --candidate c1 \\
        --from 2024-01-02 --to 2026-12-03 [--source NAME]
    python packages/backtest/scripts/library_screen.py run --plan <plan path>

The rules are `cherrypick.backtest.library`; this script checks, replays and writes:

- **plan** reads the candidate from its sealed batch, resolves it as the module would load it (with no
  config of this machine's), runs the module's own check, names the grid's settings the check accepts,
  fixes the split and writes the plan (`library-<stamp>-<id>.plan.json`, no figure in it), then counts
  every point of it in the library's ledger. It runs when the candidate is queued, so a run that never
  finishes is still counted. A plan is write-once.
- **run** replays the plan's points in one pass of the driver over the design sessions only
  (`automation_backtest.prepare` and `replay_resumed`, the Builder backtest's own store choice and
  resume), refusing if any session reaches the split, and writes the result beside other licensed
  results when the store was the vendor's (`paths.library_dir`). Never into the repo. A licensed store
  is read only while the licence allows new work. A result is write-once.

Progress is reported overall and per symbol by the replay itself (`automation_backtest.replay_resumed`).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import automation_backtest as ab  # noqa: E402
import exit_grid  # noqa: E402
from cherrypick.automations import config as ens_config  # noqa: E402
from cherrypick.core import jsonio, progress  # noqa: E402
from cherrypick.core.clock import ET  # noqa: E402

from cherrypick.backtest import exitgrid, ideafiles, library, paths, settings  # noqa: E402

JOB = "library_screen-run"
REPLAY_CODE = (*ab.REPLAY_CODE, "packages/backtest/scripts/library_screen.py")
BATCH_FILE = re.compile(r"^scout-(\d{10})\.json$")
CANDIDATE_KEYS = ("id", "name", "title", "mechanism", "sources", "trade_sha256")


def _now() -> str:
    return datetime.now(ET).isoformat(timespec="seconds")


def resolved(cand: dict) -> dict:
    """The candidate as the module loads an automation, under its check name, from no config of this
    machine's: shipped defaults and the candidate's own keys only."""
    name = f"scout-{cand['name']}"
    try:
        return ens_config.load_arms({"automations": {name: cand["automation"]}})[name]
    except (ValueError, KeyError) as exc:
        raise library.Refused(f"the module cannot load candidate {cand['id']}: {exc}") from exc


def cmd_plan(args) -> int:
    batch_path = Path(args.batch)
    m = BATCH_FILE.match(batch_path.name)
    if not m:
        return exit_grid.fail(exit_grid.Stop("the batch is a scout batch file, scout-YYMMDDHHMM.json"))
    try:
        batch = json.loads(batch_path.read_text(encoding="utf-8"))
        cand = library.candidate(batch, args.candidate)
        name = library.result_name(m.group(1), args.candidate)
        win = library.window(args.start, args.end)
        arm = resolved(cand)
        if why := exit_grid.refusal(arm):
            raise library.Refused(f"the module's check refuses candidate {cand['id']}: {why}")
    except library.Refused as exc:
        return exit_grid.fail(exit_grid.Stop(str(exc)))
    grid, refused = exit_grid.checked(exitgrid.variants(arm))
    points = library.trials(cand["trade_sha256"], grid)
    plan = {
        "name": name,
        "kind": library.KIND_PLAN,
        "batch": ideafiles.home_path(batch_path),
        "batch_sha256": batch["sha256"],
        "candidate": {k: cand.get(k) for k in CANDIDATE_KEYS},
        "symbol": str(arm["symbol"]).upper(),
        "source": args.source,
        "window": win,
        "arm": arm,
        "grid": {vid: {k: row[k] for k in ("axis", "value", "words")} for vid, row in grid.items()},
        "refused": refused,
        "points": points,
        "planned_at": _now(),
    }
    out = paths.library_plans_dir() / f"{name}.plan.json"
    if out.exists():
        return exit_grid.fail(exit_grid.Stop(f"{out.name} is planned already: a plan is write-once"))
    # Counted before the plan is written: a plan on disk is always in the ledger.
    added = library.record(m.group(1), args.candidate, points, win)
    plan["sha256"] = library.sealed(plan)
    jsonio.write_json_atomic(out, plan)
    print(json.dumps({"ok": True, "plan": str(out), "name": name, "points": len(points), "added": added,
                      "library_trials": library.count()}))  # fmt: skip
    return 0


def the_plan(path: Path) -> tuple[dict, dict, dict]:
    """The plan, its base and its grid, refused where the plan was changed or the grid's code no longer
    names the points it counted."""
    plan = json.loads(path.read_text(encoding="utf-8"))
    if plan.get("kind") != library.KIND_PLAN or not isinstance(plan.get("arm"), dict):
        raise exit_grid.Stop("not a library plan")
    base = plan["arm"]
    if why := exit_grid.refusal(base):
        raise exit_grid.Stop(f"the module's check refuses the planned candidate: {why}")
    grid = {vid: row for vid, row in exitgrid.variants(base).items() if vid in (plan.get("grid") or {})}
    if plan.get("sha256") != library.sealed(plan):
        raise exit_grid.Stop("the plan was changed after it was written")
    w = plan.get("window") or {}
    try:
        if library.window(w.get("first"), w.get("last")) != w:
            raise exit_grid.Stop("the plan's split is not the one its window fixes")
    except library.Refused as exc:
        raise exit_grid.Stop(str(exc)) from exc
    base_sha = (plan.get("candidate") or {}).get("trade_sha256")
    if library.trials(base_sha, grid) != plan.get("points"):
        raise exit_grid.Stop("the grid no longer gives the points the plan counted: plan the candidate again")
    return plan, base, grid


def cmd_run(args) -> int:
    s = settings.load(None)
    try:
        plan, base, grid = the_plan(Path(args.plan))
    except exit_grid.Stop as exc:
        return exit_grid.fail(exc)
    win, symbol, name = plan["window"], plan["symbol"], plan["name"]
    # Each point once: its id, its automation and its words, the candidate as written first.
    points = [(library.BASE, base, "as published")]
    points += [(vid, row["arm"], plan["grid"][vid]["words"]) for vid, row in grid.items()]
    chosen = {arm["name"]: {**arm, "enabled": True} for _pid, arm, _words in points}
    with progress.Reporter(JOB) as rep:
        try:
            source, store, h, vix_daily, volumes = ab.prepare(
                chosen, symbol, win["first"], win["design_last"], plan.get("source"), s, min_density=0.0,
                rep=rep,
            )  # fmt: skip
        except ab.Refused as exc:
            rep.finish("failed")
            return exit_grid.fail(exit_grid.Stop(str(exc), 2))
        within = [d for d in h.sessions if win["first"] <= d <= win["design_last"]]
        sessions = library.design_only(within, win["split"])
        if sessions != within:
            rep.finish("failed")
            return exit_grid.fail(exit_grid.Stop("a held-out session reached the replay"))
        out = paths.library_dir(source.licensed) / f"{name}.json"
        if out.exists():
            rep.finish("failed")
            return exit_grid.fail(exit_grid.Stop(f"{out.name} is written already: a result is write-once"))
        by_arm, rs = exit_grid.replay(
            chosen, h, sessions, vix_daily, volumes, symbol, rep, source=source, store=store, job=JOB,
            code=REPLAY_CODE,
        )  # fmt: skip
    trades = {pid: by_arm.get(arm["name"], []) for pid, arm, _words in points}
    rows = [
        {
            "id": pid,
            "words": words,
            "trade_sha256": plan["points"][pid],
            **library.read(trades[pid], win["split"]),
        }
        for pid, _arm, words in points
    ]
    result = {
        "name": name,
        "kind": library.KIND_RESULT,
        "batch": plan["batch"],
        "batch_sha256": plan["batch_sha256"],
        "plan": ideafiles.home_path(Path(args.plan)),
        "candidate": plan["candidate"],
        "symbol": symbol,
        "source": source.name,
        "licensed": source.licensed,
        "window": win,
        "replayed": {"first": sessions[0], "last": sessions[-1], "count": len(sessions)}
        if sessions
        else None,
        "rows": rows,
        "trades": trades,
        "library_trials": library.count(),
        "declared": [],
        "generated_at": _now(),
    }
    jsonio.write_json_atomic(out, result)
    rs.finish()
    print(json.dumps({"ok": True, "path": str(out), "passes": [r["id"] for r in rows if r["passes"]],
                      "library_trials": result["library_trials"]}))  # fmt: skip
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("plan", help="check a candidate, fix its split and grid, count its points")
    pl.add_argument("--batch", required=True, help="the scout batch file, scout-YYMMDDHHMM.json")
    pl.add_argument("--candidate", required=True, help="the candidate's id in the batch: c1, c2, ..")
    pl.add_argument("--from", dest="start", required=True, help="the window's first day")
    pl.add_argument("--to", dest="end", required=True, help="the window's last day")
    pl.add_argument("--source", default=None, help="the store the suggestion found covering it")
    pl.set_defaults(fn=cmd_plan)
    rn = sub.add_parser("run", help="replay a plan's points on the design sessions and write the result")
    rn.add_argument("--plan", required=True, help="the plan's path")
    rn.set_defaults(fn=cmd_run)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
