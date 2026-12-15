"""The settings grid for one saved automation's Builder run (#1294): exit and width settings, each a
full replay, guarded against overfitting.

    python packages/backtest/scripts/exit_grid.py run --name iron-fly-1000 \\
        --run builder-iron-fly-1000-2611180930 --split 2026-03-02 --out grid-iron-fly-1000-2611181000

The rules are `cherrypick.backtest.exitgrid`; this script replays and writes the result:

- **The run** is one Builder result of the automation (`ideafiles.plan` names the newest long enough,
  and the split, as for the idea search). The automation replayed is the one that run stored, so the
  base here is the run itself: `base_matches_run` says whether the replay gave its trades again,
  and `base_mismatch` which sessions it did not (half days named).
- **The replay** reads that run's own store over its whole span (`automation_backtest.prepare`, the
  Builder run's own choice) and replays the base and every setting `exitgrid.variants` names in one pass
  of `cherrypick.automations.driver`, each setting under its own name with its own group cap. A setting
  the module's check refuses is left out, named, before anything is replayed. A licensed store is read
  only while the licence allows new work.
- **The result** (`--out`, `grid-<automation>-<YYMMDDHHMM>`) goes beside the run it read
  (`paths.automations_dir`): licensed when the run was. Never into the repo. It stores every setting's
  trades over the whole span; the search reads the design part only, and the held-out part is read once
  per declared setting (`gridfiles.holdout`).

- **A run cut short resumes** (`cherrypick.backtest.replayresume`, as the Builder backtest does): the
  replay's book is saved as it goes, keyed on what the Builder backtest keys on and this script's own
  code, and a retry of the same run carries on from the session it stopped at. The saved state goes
  once the result is written. The placebo's draws are not saved; they run again.

Progress is reported overall and per symbol (`core.progress`): the load of the run's store by step,
the replay by session, then the placebo's draws.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import automation_backtest as ab  # noqa: E402  (the Builder backtest's own store choice)
from cherrypick.automations import arms as ens_arms  # noqa: E402
from cherrypick.automations import config as ens_config  # noqa: E402
from cherrypick.automations import events  # noqa: E402
from cherrypick.core import jsonio, progress  # noqa: E402
from cherrypick.core.clock import ET  # noqa: E402

from cherrypick.backtest import exitgrid, ideafiles, ledger, licensing, paths, settings  # noqa: E402

JOB = "exit_grid-run"
#: The code a grid's replay rests on, for resuming it: the Builder backtest's, and this script.
REPLAY_CODE = (*ab.REPLAY_CODE, "packages/backtest/scripts/exit_grid.py")


def refusal(arm: dict) -> str | None:
    """The module's own check of a replayed copy (its group's budget set aside): its first problem."""
    problems = ens_arms.validate({k: v for k, v in arm.items() if k != "budget"})
    return problems[0] if problems else None


def checked(grid: dict[str, dict]) -> tuple[dict[str, dict], dict[str, str]]:
    """The settings the module's own check accepts, and why each other was left out."""
    kept, refused = {}, {}
    for vid, row in grid.items():
        why = refusal(row["arm"])
        if why:
            refused[vid] = why
        else:
            kept[vid] = row
    return kept, refused


class Stop(Exception):
    """A run refused before anything is replayed: its message and the exit code."""

    def __init__(self, error: str, code: int = 1):
        super().__init__(error)
        self.code = code


def fail(exc: Stop) -> int:
    """Print a refusal as the scripts answer one, and give its exit code."""
    print(json.dumps({"ok": False, "error": str(exc)}))
    return exc.code


def the_run(name: str, run: str, split: str | None, s: dict) -> tuple[dict, bool, dict, str]:
    """The Builder run (its document, whether it is licensed, the automation as it stored it, and the
    split), refused where it is missing, licensed while the licence allows no new work, or the split is
    not inside its span. With no `split`, the run's own (`ideafiles.run_split`)."""
    found = ideafiles._runs_by_name(name).get(run)
    if found is None:
        raise Stop(f"no Builder run {run!r} of {name}")
    doc, licensed = found
    if licensed and not licensing.status(s)["active"]:
        raise Stop("the licence does not allow new work on this licensed run", 2)
    base = (doc.get("arms") or {}).get(name)
    if not isinstance(base, dict):
        raise Stop(f"the run does not hold {name} as it ran")
    split = split or ideafiles.run_split(doc)
    start, end = (doc.get("sessions") or [None, None])[0], (doc.get("sessions") or [None, None])[-1]
    if not start or not split or not start < split <= end:
        raise Stop(f"the split {split} is not inside the run's span")
    return doc, licensed, base, split


def the_store(name: str, base: dict, doc: dict, s: dict, rep=None):
    """The run's own store and history over its span: (source, store, history, sessions, VIX closes,
    volumes). With `rep`, the load reports its steps there (`automation_backtest.prepare`)."""
    start, end = doc["sessions"][0], doc["sessions"][-1]
    try:
        source, store, h, vix_daily, volumes = ab.prepare(
            {name: {**base, "enabled": True}}, str(doc["symbol"]).upper(), start, end, doc.get("source"), s,
            min_density=0.0, rep=rep,
        )  # fmt: skip
    except ab.Refused as exc:
        raise Stop(str(exc), 2) from exc
    return source, store, h, [d for d in h.sessions if start <= d <= end], vix_daily, volumes


def replay_book(
    chosen: dict[str, dict],
    h,
    sessions: list[str],
    vix_daily,
    volumes,
    symbol: str,
    rep,
    *,
    source,
    store,
    job: str = JOB,
    code: tuple[str, ...] = REPLAY_CODE,
):
    """`replay`'s pass as the driver leaves it: the whole book (its trades, and `why`, each automation's
    count of sessions by their last reason) and the resume. The library screen keeps the reasons."""
    cfg = ens_config.load_config()
    calendar = events.load_calendar((cfg.get("events") or {}).get("path"))
    return ab.replay_resumed(
        job, code, chosen, h, sessions, symbol=symbol, source=source.name, store=store, cfg=cfg,
        calendar=calendar, vix_daily=vix_daily, volumes=volumes, rep=rep,
    )  # fmt: skip


def replay(
    chosen: dict[str, dict],
    h,
    sessions: list[str],
    vix_daily,
    volumes,
    symbol: str,
    rep,
    *,
    source,
    store,
    job: str = JOB,
    code: tuple[str, ...] = REPLAY_CODE,
):
    """Every automation of `chosen` in one pass of the driver over `sessions`: its trades by name, and
    the resume to `finish` once the result is written. A stopped replay of the same inputs under the same
    `job` and `code` carries on from where it stopped (`automation_backtest.replay_resumed`)."""
    book, rs = replay_book(
        chosen, h, sessions, vix_daily, volumes, symbol, rep, source=source, store=store, job=job, code=code
    )
    by_arm: dict[str, list[dict]] = {n: [] for n in chosen}
    for t in book.trades:
        by_arm.setdefault(t["arm"], []).append(t)
    return by_arm, rs


def matches_run(base_trades: list[dict], doc: dict) -> dict:
    """Whether the replayed base gave the run's own trades again, and where it did not
    (`exitgrid.base_mismatch`): the result's two fields."""
    mismatch = exitgrid.base_mismatch(base_trades, doc.get("trades") or [])
    return {"base_matches_run": mismatch is None, "base_mismatch": mismatch}


def cmd_run(args) -> int:
    s = settings.load(None)
    try:
        doc, licensed, base, _split = the_run(args.name, args.run, args.split, s)
    except Stop as exc:
        return fail(exc)
    symbol = str(doc["symbol"]).upper()
    start, end = doc["sessions"][0], doc["sessions"][-1]
    grid, refused = checked(exitgrid.variants(base))
    if not grid:
        print(json.dumps({"ok": False, "error": "no setting of the grid applies to this automation"}))
        return 1
    chosen = {args.name: {**base, "enabled": True}}
    chosen.update({row["arm"]["name"]: {**row["arm"], "enabled": True} for row in grid.values()})
    # Counted before the replay: a result on disk is in the suite's ledger, and a failure costs no replay.
    ledger.record(
        "settings_grid", args.out, ledger.arm_points({v: row["arm"] for v, row in grid.items()}), start, end
    )
    with progress.Reporter(JOB) as rep:
        try:
            source, store, h, sessions, vix_daily, volumes = the_store(args.name, base, doc, s, rep)
        except Stop as exc:
            rep.finish("failed")
            return fail(exc)
        by_arm, rs = replay(chosen, h, sessions, vix_daily, volumes, symbol, rep, source=source, store=store)
        base_trades = by_arm.pop(args.name, [])
        settings_trades = {vid: by_arm.get(row["arm"]["name"], []) for vid, row in grid.items()}
        rep.split("draws", [symbol] * args.draws, unit="draws")
        searched = exitgrid.search(
            base_trades,
            settings_trades,
            grid,
            base,
            sessions,
            args.split,
            draws=args.draws,
            tick=lambda _done: rep.advance("draws", key=symbol),
        )
    match = matches_run(base_trades, doc)
    result = {
        "name": args.out,
        "kind": "settings_grid",
        "automation": args.name,
        "run": args.run,
        "symbol": symbol,
        "source": source.name,
        "licensed": licensed or source.licensed,
        "sessions": [start, end],
        "replayed_sessions": sessions,
        **match,
        "grid": {vid: {k: row[k] for k in ("axis", "value", "words")} for vid, row in grid.items()},
        "refused": refused,
        **searched,
        "trades": {"base": base_trades, **settings_trades},
        "declared": [],
        "held_out_uses": [],
        "generated_at": datetime.now(ET).isoformat(timespec="seconds"),
    }
    out = paths.automations_dir(result["licensed"]) / f"{args.out}.json"
    jsonio.write_json_atomic(out, result)
    rs.finish()
    print(
        json.dumps(
            {
                "ok": True,
                "path": str(out),
                "tried": searched["tried"],
                "survivors": searched["survivors"],
                "base_matches_run": match["base_matches_run"],
            }
        )
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    rn = sub.add_parser("run", help="replay the grid over one Builder run's span and write the result")
    rn.add_argument("--name", required=True, help="the saved automation")
    rn.add_argument("--run", required=True, help="the Builder run's result name")
    rn.add_argument("--split", required=True, help="the first held-out day, fixed when queued")
    rn.add_argument("--out", required=True, help="the result's file name")
    rn.add_argument("--draws", type=int, default=exitgrid.DRAWS)
    rn.set_defaults(fn=cmd_run)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
