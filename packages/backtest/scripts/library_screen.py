"""The library screen (#1729): one scouted candidate and its settings grid, replayed on the design part of
its window only, every try counted in the library's ledger.

    python packages/backtest/scripts/library_screen.py plan --batch <scout batch> --candidate c1 \\
        --from 2024-01-02 --to 2026-12-03 [--source NAME]
    python packages/backtest/scripts/library_screen.py run --plan <plan path>
    python packages/backtest/scripts/library_screen.py screen --batch <scout batch> --candidate c1 \\
        [--rescreen]
    python packages/backtest/scripts/library_screen.py rescreens --batch <scout batch> --candidate c1 \\
        [--candidate c2 ..]
    python packages/backtest/scripts/library_screen.py placebo --result library-<stamp>-c1
    python packages/backtest/scripts/library_screen.py reasons --result library-<stamp>-c1
    python packages/backtest/scripts/library_screen.py coverage --batch <scout batch> --candidate c1 \\
        [--candidate c2 ..]
    python packages/backtest/scripts/library_screen.py adapt --batch <scout batch> --candidate c1 \\
        --change monthly|daily

The rules are `cherrypick.backtest.library`; this script checks, replays and writes:

- **plan** reads the candidate from its sealed batch, resolves it as the module would load it (with no
  config of this machine's), runs the module's own check, names the grid's settings the check accepts,
  fixes the split and writes the plan (`library-<stamp>-<id>.plan.json`, no figure in it), then counts
  every point of it in the library's ledger before the plan is written, so a run that never finishes
  is still counted. A plan is write-once.
- **run** replays the plan's points in one pass of the driver over the design sessions only
  (`automation_backtest.prepare` and `replay_resumed`, the Builder backtest's own store choice and
  resume), refusing if any session reaches the split, and writes the result beside other licensed
  results when the store was the vendor's (`paths.library_dir`). Never into the repo. A licensed store
  is read only while the licence allows new work. A result is write-once. Each row keeps why its
  sessions did not enter (`entered`: the driver's reasons and `entries.entry_share`), which
  `library.ranks` reads to tell a point that could not enter ("not tested") from one that traded seldom.
- **screen** is the two as the research queue runs them for one candidate (the orchestrator's
  `library_queue`): whether our data covers it from the automations module's own suggestion
  (`drafts.draft` from shipped defaults only, which writes nothing; a candidate our data does not cover,
  or whose chains need different stores, is refused and never counted), its window the earliest
  start a store kept current covers whole (`long_window`: of the windows the module offers from a
  store kept current, the earliest-starting that is not thin,
  else the suggestion's twelve months, and the suggestion's too for a candidate reading an event the
  calendar does not hold over the long one; `window_rule` in the plan says which), then `plan`, then
  `run`. A retry
  keeps the plan an earlier attempt wrote, so it replays the same split and counts nothing twice.
  Once the result is written, and when the candidate enters on a signal, it queues the placebo.
- **screen --rescreen** is a candidate's second result, on its long window, for one whose first
  nobody could read: `library-<stamp>-<id>w`, its plan and result keeping `earlier` (the first result's
  name, window and replayed days). It is refused, before anything is planned or counted, where the
  candidate has no earlier result, where any point of that result reached the floor
  (`library.readable`), or where the stores hold no longer window than the earlier one (`rescreenable`;
  an event candidate and one first screened on its long window among them). Its points on the new
  window are new rows of the ledger. The first result and plan are never touched, and a re-screen is
  never screened again. Its placebo and reasons steps carry its own name.
- **rescreens** answers whether each named candidate may be screened again and writes nothing:
  `screened` (the re-screen exists), `planned`, `eligible` with its window, or `refused` with why. The
  orchestrator's `library-rescreen` verb asks it.
- **placebo** replays the candidate as published and each passing setting at random entry minutes on
  the same design sessions (`automation_backtest.replay_placebo`, `cherrypick.backtest.placebo`), and
  writes `library-<stamp>-<id>.placebo.json` beside the result, by point, once. It costs several
  times the run, so it is a queue row of its own. `placebo --filtered` is the filtered control
  (#1792), for a candidate whose signal keeps `only_when` filters: the same draws entered only where
  they hold, into `library-<stamp>-<id>.filtered-placebo.json`. `screen` queues each that is due.
- **reasons** writes those reasons for a result written before its rows kept them: it replays the
  result's sealed plan on the design sessions of the store the result records and writes
  `library-<stamp>-<id>.reasons.json` beside it, by point, once. It plans and counts nothing, and is
  refused unless the replay reads the result's own store and sessions and gives its trades again.
  A retried `screen` queues it for a result that has neither.
- **coverage** answers each named candidate's state and writes nothing: `screened`, `planned`,
  `covered` (the window a screen would plan on and its store), `not_covered` (each uncovered need as
  the suggestion gave it, with
  its fixes, `library.fixes`) or `refused`. `screen` refuses on the same answer (`assess`). The
  orchestrator's `library-uncovered` review and `library-requeue` job (`libraryqueue`) ask it.
- **adapt** writes a copy of one candidate our data does not cover with one named change
  (`library.CHANGES`: `monthly` or `daily`), only where the copy reads covered, the module's check
  accepts it, and no copy of the same trade exists: `adapted-<stamp>-<id>a<n>.json` in
  `paths.library_adapted_dir`, sealed, naming its parent batch and candidate. It counts nothing and
  queues nothing. Every other verb takes the copy by its id under the parent's scout batch
  (`--candidate c4a1`) and checks it as its parent's named change (`library.adapted_candidate`); it
  is counted when it is planned, as any candidate is.

Progress is reported overall and per symbol by the replay itself (`automation_backtest.replay_resumed`).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime
from functools import cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import automation_backtest as ab  # noqa: E402
import exit_grid  # noqa: E402
from cherrypick.automations import config as ens_config  # noqa: E402
from cherrypick.automations import entries  # noqa: E402
from cherrypick.core import automationkey, jsonio, progress  # noqa: E402
from cherrypick.core.clock import ET  # noqa: E402

from cherrypick.backtest import exitgrid, ideafiles, library, paths, placebo, settings  # noqa: E402

JOB = "library_screen-run"
PLACEBO_JOB = "library_screen-placebo"
REASONS_JOB = "library_screen-reasons"
DRIVER = "packages/backtest/scripts/library_screen.py"
STUDY = "library"
REPLAY_CODE = (*ab.REPLAY_CODE, "packages/backtest/scripts/library_screen.py")
BATCH_FILE = re.compile(r"^scout-(\d{10})\.json$")
CANDIDATE_KEYS = ("id", "name", "title", "mechanism", "sources", "trade_sha256")
#: The coverage refusal's opening words. The orchestrator's review and requeue (`libraryqueue`) find
#: these refusals by them in a failed row's note, so they are held equal to its copy by its test.
NOT_COVERED_WORDS = "our data does not cover a backtest of it"
#: A candidate's states as `coverage` answers them.
SCREENED, PLANNED, COVERED, NOT_COVERED, REFUSED = "screened", "planned", "covered", "not_covered", "refused"
#: A candidate `rescreens` answers may be screened again on its long window.
ELIGIBLE = "eligible"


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


def the_batch(path: Path, cid: str) -> tuple[str, dict, dict, Path]:
    """(the batch's stamp, the batch the candidate is read from, the candidate, that batch's path),
    refused where the file is not a scout batch or the candidate is not in it as admitted. A copy's id
    (`c4a1`) reads the copy's derived batch, checked as its parent's named change."""
    m = BATCH_FILE.match(path.name)
    if not m:
        raise exit_grid.Stop("the batch is a scout batch file, scout-YYMMDDHHMM.json")
    try:
        batch = json.loads(path.read_text(encoding="utf-8"))
        if not (isinstance(cid, str) and library.COPY_ID.match(cid)):
            return m.group(1), batch, library.candidate(batch, cid), path
        where = library.adapted_file(m.group(1), cid)
        if not where.exists():
            raise library.Refused(f"no copy {cid!r} of this batch")
        derived = json.loads(where.read_text(encoding="utf-8"))
        return m.group(1), derived, library.adapted_candidate(batch, derived, cid), where
    except (OSError, ValueError) as exc:  # library.Refused is a ValueError
        raise exit_grid.Stop(f"the batch cannot be used: {exc}") from exc


def plan_path(stamp: str, cid: str, rescreen: bool = False) -> Path:
    return library.plan_file(library.result_name(stamp, cid, rescreen))


def plan_candidate(
    batch_path: Path,
    cid: str,
    start: str,
    end: str,
    source: str | None,
    rule: str = library.SUGGESTED,
    earlier: dict | None = None,
) -> dict:
    """Check one candidate, fix its split and grid, count its points in the ledger, then write its plan:
    the answer `plan` prints. A plan is write-once. `rule` is what fixed the window, kept in the plan:
    `screen` passes its own (`suggested`), and the `plan` verb, whose window a person names, `BY_HAND`.
    With `earlier` (`library.earlier_look` of the first result) the plan is a re-screen's: it takes the
    re-screen's name, keeps `earlier`, and its points on the new window are new rows of the ledger."""
    stamp, batch, cand, read_from = the_batch(batch_path, cid)
    try:
        win = library.window(start, end)
        arm = resolved(cand)
        if why := exit_grid.refusal(arm):
            raise library.Refused(f"the module's check refuses candidate {cand['id']}: {why}")
    except library.Refused as exc:
        raise exit_grid.Stop(str(exc)) from exc
    out = plan_path(stamp, cid, earlier is not None)
    if out.exists():
        raise exit_grid.Stop(f"{out.name} is planned already: a plan is write-once")
    grid, refused = exit_grid.checked(exitgrid.variants(arm))
    points = library.trials(cand["trade_sha256"], grid)
    plan = {
        "name": library.result_name(stamp, cid, earlier is not None),
        "kind": library.KIND_PLAN,
        "batch": ideafiles.home_path(read_from),
        "batch_sha256": batch["sha256"],
        "candidate": {
            **{k: cand.get(k) for k in CANDIDATE_KEYS},
            **({"adapted": cand["adapted"]} if "adapted" in cand else {}),  # a copy says what it changed
        },
        "symbol": str(arm["symbol"]).upper(),
        "source": source,
        "window": win,
        "window_rule": rule,
        **({"earlier": earlier} if earlier is not None else {}),
        "arm": arm,
        "grid": {vid: {k: row[k] for k in ("axis", "value", "words")} for vid, row in grid.items()},
        "refused": refused,
        "points": points,
        "planned_at": _now(),
    }
    # Counted before the plan is written: a plan on disk is always in the ledger.
    added = library.record(stamp, cid, points, win)
    plan["sha256"] = library.sealed(plan)
    jsonio.write_json_atomic(out, plan)
    return {"ok": True, "plan": str(out), "name": plan["name"], "points": len(points), "added": added,
            "library_trials": library.tried()}  # fmt: skip


def offered(arm: dict, licence=None) -> list[dict]:
    """The windows the automations module offers a run of `arm` from what the stores hold
    (`enrollment.windows`, the Builder's own list), the vendor's while the licence allows new work
    (`licence`, or the module's own ask)."""
    from cherrypick.automations import enrollment
    from cherrypick.automations import licence as licence_mod
    from cherrypick.core import sources
    from cherrypick.core.clock import now_et
    from cherrypick.core.sources import inventory

    allowed = (licence or licence_mod.allows_new_work)()
    return enrollment.windows(arm, inventory.load(), now_et().date(), sources.coverage, licensed_ok=allowed)


def kept_current(source: str) -> bool:
    """Whether a store is one a new screen may plan a long window on: one of our own, or a vendor store
    kept current (`stores.REFRESHED`). A vendor store nothing refreshes stays for reproducing finished
    results and takes no new reader; a source the registry does not name is not kept current."""
    from cherrypick.core import sources

    from cherrypick.backtest import stores

    try:
        probe = sources.by_name(source).probe
    except KeyError:
        return False
    return probe.backend != "store_cache" or probe.where in stores.REFRESHED


def named_events(arm: dict) -> set[str]:
    """Every event label the automation reads: the ones it skips entries on, the ones its exit closes
    ahead of (`exit.avoid_events`) and the ones its signals name."""
    from cherrypick.automations import engine

    listed = [arm.get("skip_events"), (arm.get("exit") or {}).get("avoid_events")]
    return {x for part in listed for x in (part or {}).get("labels") or []} | engine.event_labels(arm)


def long_window(cand: dict, window: list[str], licence=None) -> dict | None:
    """The window a new screen takes in place of the suggestion's twelve months: of the windows the
    stores offer whole (`offered`), among those from a store kept current (`kept_current`) the one
    that starts earliest and is not thin, the first offered on a tie; None where none starts before
    the suggestion's. None too where the candidate reads an event
    whose dates the calendar does not hold over all of it: an unknown date passes its gate, so the
    candidate would trade through events its rule skips. Never chosen by a person."""
    try:
        arm = resolved(cand)
    except library.Refused:
        return None
    best = None
    for w in offered(arm, licence):
        if w.get("thin") or not kept_current(str(w.get("source") or "")):
            continue
        if best is None or w["start"] < best["start"]:
            best = w
    if best is None or not window or best["start"] >= window[0]:
        return None
    cfg = ens_config.load_config()
    calendar = exit_grid.events.load_calendar((cfg.get("events") or {}).get("path"))
    calendar = calendar or exit_grid.events.EventCalendar()
    first, last = date.fromisoformat(best["start"]), date.fromisoformat(best["end"])
    for label in sorted(named_events(arm)):
        if calendar.dates(label, first, last, str(arm.get("symbol") or "")) is None:
            return None
    return best


def assess(cand: dict, licence=None) -> dict:
    """Whether our data covers a backtest of the candidate, as the automations module suggests one
    (`drafts.draft`, which writes nothing): `covered` with its window and chain store (`long_window`'s,
    marked `window_rule`, where the stores hold a longer span than the suggestion's; else the
    suggestion's own), `not_covered` with each uncovered need and its fixes (`library.fixes`), or
    `refused` with why. The state is the suggestion's alone. `screen` and `coverage` both answer from
    here, so the two cannot disagree. `licence` answers whether the vendor licence allows new work, for a
    caller assessing several; without it the module asks for itself."""
    from cherrypick.automations import drafts
    from cherrypick.core.clock import now_et

    # Shipped defaults only, as `resolved` loads the arm the plan replays: no config of this machine's.
    check = drafts.draft({}, f"scout-{cand['name']}", cand["automation"], now_et().date(), licence=licence)
    if check.get("problems"):
        return {
            "state": REFUSED,
            "why": f"the module's check refuses candidate {cand['id']}: {check['problems'][0]}",
        }
    sug = (check.get("view") or {}).get("suggestion")
    if not sug:
        return {"state": REFUSED, "why": "the module suggests no backtest of it"}
    window = list(sug.get("window") or [])
    if not sug.get("possible"):
        symbol = str((cand.get("automation") or {}).get("symbol") or "").upper()
        short = [str(n.get("field")) for n in sug.get("needs") or [] if not n.get("covered")]
        return {
            "state": NOT_COVERED,
            "why": f"{NOT_COVERED_WORDS} ({', '.join(short) or 'a need'})",
            "symbol": symbol,
            "window": window,
            "full_set": bool(sug.get("full_set")),
            "needs": library.fixes(sug, symbol),
        }
    stores = {n["source"] for n in sug.get("needs") or [] if n.get("field") == "chain" and n.get("source")}
    if len(stores) > 1:
        return {
            "state": REFUSED,
            "why": f"its chains are covered by different stores ({', '.join(sorted(stores))})",
        }
    if longer := long_window(cand, window, licence):
        return {
            "state": COVERED,
            "window": [longer["start"], longer["end"]],
            "source": longer["source"],
            "window_rule": library.STORE_SPAN,
        }
    return {"state": COVERED, "window": window, "source": next(iter(stores), None)}


def suggested(cand: dict) -> tuple[str, str, str | None, str]:
    """The window a screen plans the candidate on, its chain's store and what fixed the window
    (`assess`), refused where our data does not cover a backtest of it or the module will not suggest
    one."""
    got = assess(cand)
    if got["state"] != COVERED:
        raise exit_grid.Stop(got["why"])
    return got["window"][0], got["window"][1], got["source"], got.get("window_rule", library.SUGGESTED)


def rescreenable(batch_path: Path, cid: str) -> dict:
    """The long window a candidate already screened may be screened again on, with what the re-screen
    keeps of the first result (`library.earlier_look`): {"start", "end", "source", "earlier"}. Refused
    where it has no earlier result, where any point of that result reached the floor
    (`library.readable`: a candidate somebody could read is never screened again), or where the stores
    hold no longer window than the earlier one (`assess`: an event candidate, and one first screened on
    its long window, among them). It writes and counts nothing."""
    stamp, _batch, cand, _at = the_batch(batch_path, cid)
    found = library.named(library.result_name(stamp, cid))
    if found is None:
        raise exit_grid.Stop(f"candidate {cid} has no earlier result: it is screened, not re-screened")
    doc = found[1]
    if library.readable(doc):
        raise exit_grid.Stop(
            f"a point of {doc.get('name')} had enough trades to be read: a candidate somebody could read "
            "is never screened again"
        )
    got = assess(cand)
    if got["state"] != COVERED:
        raise exit_grid.Stop(got["why"])
    first = (doc.get("window") or {}).get("first")
    if got.get("window_rule") != library.STORE_SPAN or not first or got["window"][0] >= first:
        raise exit_grid.Stop(f"the stores hold no longer window for candidate {cid} than {doc.get('name')}'s")
    return {
        "start": got["window"][0],
        "end": got["window"][1],
        "source": got["source"],
        "earlier": library.earlier_look(doc),
    }


def rescreens(batch_path: Path, cids: list[str]) -> dict:
    """Whether each named candidate may be screened again, writing nothing: `screened` (its re-screen's
    result exists), `planned` (its re-screen's plan exists, so a retry replays it), `eligible` with the
    window (`rescreenable`), or `refused` with why. The answer `rescreens` prints."""
    out = {}
    for cid in cids:
        try:
            stamp, _batch, _cand, _at = the_batch(batch_path, cid)
            name = library.result_name(stamp, cid, True)
            if library.named(name) is not None:
                out[cid] = {"state": SCREENED}
            elif plan_path(stamp, cid, True).exists():
                out[cid] = {"state": PLANNED}
            else:
                got = rescreenable(batch_path, cid)
                out[cid] = {"state": ELIGIBLE, "window": [got["start"], got["end"]], "source": got["source"]}
        except exit_grid.Stop as exc:
            out[cid] = {"state": REFUSED, "why": str(exc)}
    return {"ok": True, "candidates": out}


def coverage(batch_path: Path, cids: list[str]) -> dict:
    """Each named candidate's state, writing nothing: `screened` (a result exists), `planned` (a plan
    exists), or `assess`'s answer. The answer `coverage` prints. The licence is asked about at most once
    for all of them: each ask starts a process."""
    from cherrypick.automations import licence as licence_mod

    licence = cache(lambda: licence_mod.allows_new_work())
    out = {}
    for cid in cids:
        try:
            stamp, _batch, cand, _at = the_batch(batch_path, cid)
        except exit_grid.Stop as exc:
            out[cid] = {"state": REFUSED, "why": str(exc)}
            continue
        name = library.result_name(stamp, cid)
        if any((paths.library_dir(lic) / f"{name}.json").exists() for lic in (True, False)):
            out[cid] = {"state": SCREENED}
        elif plan_path(stamp, cid).exists():
            out[cid] = {"state": PLANNED}
        else:
            out[cid] = assess(cand, licence)
        out[cid]["title"] = cand.get("title")
    return {"ok": True, "candidates": out}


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


def entered(why) -> dict:
    """What a point keeps of why its sessions did not enter (`library.ENTRY_KEYS`): the driver's count
    of sessions by their last reason, the sessions entered against those open to it with the floor
    (`entries.entry_share`), the sessions lost by step, and every skip with its step, most first."""
    counts = {str(k): int(v) for k, v in dict(why or {}).items() if int(v) > 0}
    share = entries.entry_share(counts)
    skips = sorted(((r, n) for r, n in counts.items() if r != "entered"), key=lambda c: (-c[1], c[0]))
    return {
        "reasons": counts,
        **{k: share[k] for k in ("entered", "available", "share", "floor", "lost")},
        "skips": [{"reason": r, "step": entries.step(r), "sessions": n} for r, n in skips],
    }


def replay_points(plan: dict, base: dict, grid: dict, s: dict, job: str, check):
    """A plan's points in one pass of the driver over its design sessions: (points, source, store,
    sessions, trades by point, `entered` by point, the resume). Refused before anything replays where a
    session reaches the split, or where `check(source, store, sessions)` raises."""
    win, symbol = plan["window"], plan["symbol"]
    # Each point once: its id, its automation and its words, the candidate as written first.
    adapted_from = (plan.get("candidate") or {}).get("adapted") or {}
    as_written = library.change_words(adapted_from["change"]) if adapted_from else "as published"
    points = [(library.BASE, base, as_written)]
    points += [(vid, row["arm"], plan["grid"][vid]["words"]) for vid, row in grid.items()]
    chosen = {arm["name"]: {**arm, "enabled": True} for _pid, arm, _words in points}
    with progress.Reporter(job) as rep:
        try:
            source, store, h, vix_daily, volumes = ab.prepare(
                chosen, symbol, win["first"], win["design_last"], plan.get("source"), s, min_density=0.0,
                rep=rep,
            )  # fmt: skip
        except ab.Refused as exc:
            rep.finish("failed")
            raise exit_grid.Stop(str(exc), 2) from exc
        within = [d for d in h.sessions if win["first"] <= d <= win["design_last"]]
        sessions = library.design_only(within, win["split"])
        try:
            if sessions != within:
                raise exit_grid.Stop("a held-out session reached the replay")
            check(source, store, sessions)
        except exit_grid.Stop:
            rep.finish("failed")
            raise
        book, rs = exit_grid.replay_book(
            chosen, h, sessions, vix_daily, volumes, symbol, rep, source=source, store=store, job=job,
            code=REPLAY_CODE,
        )  # fmt: skip
    trades = {pid: [t for t in book.trades if t["arm"] == arm["name"]] for pid, arm, _words in points}
    told = {pid: entered(book.why.get(arm["name"])) for pid, arm, _words in points}
    return points, source, store, sessions, trades, told, rs


def _span(sessions: list[str]) -> dict | None:
    """The sessions a replay read, as a result records them."""
    return {"first": sessions[0], "last": sessions[-1], "count": len(sessions)} if sessions else None


def run_plan(path: Path) -> dict:
    """Replay a plan's points on the design sessions and write the result once: the answer `run` prints.
    Each row keeps why its sessions did not enter (`entered`)."""
    s = settings.load(None)
    plan, base, grid = the_plan(path)
    win, symbol, name = plan["window"], plan["symbol"], plan["name"]

    def unwritten(source, _store, _sessions) -> None:
        there = paths.library_dir(source.licensed) / f"{name}.json"
        if there.exists():
            raise exit_grid.Stop(f"{there.name} is written already: a result is write-once")

    points, source, store, sessions, trades, told, rs = replay_points(plan, base, grid, s, JOB, unwritten)
    out = paths.library_dir(source.licensed) / f"{name}.json"
    rows = [
        {
            "id": pid,
            "words": words,
            "trade_sha256": plan["points"][pid],
            **library.read(trades[pid], win["split"]),
            **told[pid],
        }
        for pid, _arm, words in points
    ]
    result = {
        "name": name,
        "kind": library.KIND_RESULT,
        "batch": plan["batch"],
        "batch_sha256": plan["batch_sha256"],
        "plan": ideafiles.home_path(path),
        "candidate": plan["candidate"],
        "symbol": symbol,
        "source": source.name,
        "store": ab.stored(store),
        "licensed": source.licensed,
        "window": win,
        "window_rule": plan.get("window_rule") or library.SUGGESTED,
        **({"earlier": plan["earlier"]} if plan.get("earlier") else {}),
        "replayed": _span(sessions),
        "rows": rows,
        "trades": trades,
        "library_trials": library.tried(),
        "declared": [],
        "generated_at": _now(),
    }
    jsonio.write_json_atomic(out, result)
    rs.finish()
    return {"ok": True, "path": str(out), "passes": [r["id"] for r in rows if r["passes"]],
            "library_trials": result["library_trials"]}  # fmt: skip


def _answer(work) -> int:
    """Print one verb's answer, or its refusal as the scripts answer one."""
    try:
        out = work()
    except exit_grid.Stop as exc:
        return exit_grid.fail(exc)
    print(json.dumps(out))
    return 0


def cmd_plan(args) -> int:
    return _answer(
        lambda: plan_candidate(
            Path(args.batch), args.candidate, args.start, args.end, args.source, library.BY_HAND
        )
    )


def cmd_run(args) -> int:
    return _answer(lambda: run_plan(Path(args.plan)))


def screen(batch_path: Path, cid: str, rescreen: bool = False) -> dict:
    """One candidate from batch to result, as the research queue runs it: its window (`suggested`: the
    earliest start a store kept current covers, else the module's suggestion), its plan (kept from an
    earlier attempt, so a retry replays the same plan), its run. A
    candidate already screened answers with its result and replays nothing. A signal candidate whose
    placebo is not written yet has it queued, on a retry too: the queue refuses a second live row.
    With `rescreen`, the candidate's second result (`library.RESCREEN` after its name and its steps), on
    the long window `rescreenable` allows it; every refusal comes before anything is planned or
    counted, and the first result and plan are left as they are."""
    stamp, _batch, cand, _at = the_batch(batch_path, cid)
    name = library.result_name(stamp, cid, rescreen)
    tag = f"{cid}{library.RESCREEN if rescreen else ''}"
    done = next((p for lic in (True, False) if (p := paths.library_dir(lic) / f"{name}.json").exists()), None)
    if done is not None:
        out = {"ok": True, "path": str(done), "already": True}
    else:
        path = plan_path(stamp, cid, rescreen)
        planned = None
        if not path.exists() and rescreen:
            again = rescreenable(batch_path, cid)
            planned = plan_candidate(
                batch_path, cid, again["start"], again["end"], again["source"], library.STORE_SPAN,
                again["earlier"],
            )  # fmt: skip
        elif not path.exists():
            planned = plan_candidate(batch_path, cid, *suggested(cand))
        out = {**run_plan(path), "planned": planned is not None}
    written = library.named(name)
    store = written is not None and written[1].get("store")  # a result from before stores were recorded: none
    if not store:
        return out
    if not library.reasons_kept(*written):  # a result written before reasons were kept
        out["reasons"] = ab.queue_step(STUDY, DRIVER, ["reasons", "--result", name], f"{stamp}-{tag}-reasons")
    due = {f: not placebo.file_for(written[0], filtered=f).exists() for f in placebo.CONTROLS}
    if not any(due.values()):
        return out
    plan, signal, refused = library.plan_read(name)
    if signal is None:  # said, never skipped quietly: Declare refuses this result for the same reason
        if due[False]:
            out["placebo"] = {"queued": False, "error": refused}
        return out
    step = f"{stamp}-{tag}-placebo"
    if signal and due[False]:
        out["placebo"] = ab.queue_step(STUDY, DRIVER, ["placebo", "--result", name], step)
    if due[True] and placebo.filters_of(plan.get("arm") or {}):
        out["placebo_filtered"] = ab.queue_step(
            STUDY, DRIVER, ["placebo", "--result", name, "--filtered"], f"{step}-filtered"
        )
    return out


def run_placebo(name: str, filtered: bool = False) -> dict:
    """Replay result `name`'s candidate as published and each passing setting at random entry minutes
    on its design sessions, and write the placebo file once: the answer `placebo` prints. With
    `filtered`, the filtered control, entered only where the signal's filters hold."""
    found = library.named(name)
    if found is None:
        raise exit_grid.Stop(f"no library result {name!r}")
    path, doc = found
    if not doc.get("store"):
        raise exit_grid.Stop(
            f"{name} records no store: its placebo could replay other data than its run's", 2
        )
    out = placebo.file_for(path, filtered=filtered)
    if out.exists():
        raise exit_grid.Stop(f"{out.name} is written already: a placebo is write-once")
    plan, base, grid = the_plan(library.plan_file(name))
    if not placebo.is_signal(base):
        return {"ok": True, "path": None, "why": "the candidate does not enter on a signal"}
    if filtered and placebo.filters_of(base) is None:
        return {"ok": True, "path": None, "why": "the candidate's signal keeps no filters"}
    by_point = {library.BASE: base, **{vid: row["arm"] for vid, row in grid.items()}}
    chosen = [pid for pid in library.placebo_points(doc) if pid in by_point]
    arms = {by_point[pid]["name"]: {**by_point[pid], "enabled": True} for pid in chosen}
    trades = {by_point[pid]["name"]: doc["trades"].get(pid) or [] for pid in chosen}
    win = doc["window"]
    try:
        sessions, book = ab.replay_placebo(
            arms, trades, doc["symbol"], win["first"], win["design_last"], doc.get("source"),
            job=PLACEBO_JOB, store=doc.get("store"), count=(doc.get("replayed") or {}).get("count"),
            filtered=filtered,
        )  # fmt: skip
    except ab.Refused as exc:
        raise exit_grid.Stop(str(exc), 2) from exc
    if library.design_only(sessions, win["split"]) != sessions:
        raise exit_grid.Stop("a held-out session reached the placebo")
    written = placebo.document(name, sessions, trades, book.trades, now=_now(), filtered=filtered)
    written["arms"] = {pid: written["arms"][by_point[pid]["name"]] for pid in chosen}
    if out.exists():  # again: another placebo of this result may have finished while this one replayed
        raise exit_grid.Stop(f"{out.name} is written already: a placebo is write-once")
    jsonio.write_json_atomic(out, written)
    return {"ok": True, "path": str(out), "answers": {pid: a["answer"] for pid, a in written["arms"].items()}}


def run_reasons(name: str) -> dict:
    """Replay result `name`'s sealed plan on the design sessions of the store it records and write why
    each point's sessions did not enter beside it, once: the answer `reasons` prints. For a result
    written before its rows kept them. It plans nothing and counts nothing. It is refused, writing
    nothing, unless the replay reads the result's own store and sessions; one that gives other trades
    than the result's is refused too, and the sidecar then holds that refusal and no point."""
    found = library.named(name)
    if found is None:
        raise exit_grid.Stop(f"no library result {name!r}")
    path, doc = found
    if not doc.get("store"):
        raise exit_grid.Stop(
            f"{name} records no store: its reasons could replay other data than its run's", 2
        )
    out = library.reasons_file(path)
    if out.exists():
        raise exit_grid.Stop(f"{out.name} is written already: a result's reasons are write-once")
    try:
        plan, base, grid = the_plan(library.plan_file(name))
    except (OSError, ValueError) as exc:
        raise exit_grid.Stop(f"{name}'s plan cannot be read: {exc}") from exc

    def its_own(_source, store, sessions) -> None:
        if ab.stored(store) != doc["store"]:
            raise exit_grid.Stop(f"the replay would read {ab.stored(store)}, not the result's store", 2)
        if _span(sessions) != doc.get("replayed"):
            raise exit_grid.Stop("the store's design sessions are no longer the ones the result replayed", 2)

    _points, _source, _store, _sessions, trades, told, rs = replay_points(
        {**plan, "source": doc.get("source")}, base, grid, settings.load(None), REASONS_JOB, its_own
    )
    # A replay that gives other trades is another run's: the sidecar then holds the refusal and no
    # point, so the result keeps reading as it did and no retried screen replays it again.
    differs = (
        None
        if library.same_trades(trades, doc.get("trades") or {})
        else f"the replay's trades differ from {name}'s: its reasons would be another run's"
    )
    written = {
        "name": name,
        "kind": library.KIND_REASONS,
        "result": ideafiles.home_path(path),
        "points": {} if differs else told,
        **({"refused": differs} if differs else {}),
        "generated_at": _now(),
    }
    rs.finish()
    if out.exists():  # again: another replay of this result may have finished while this one ran
        raise exit_grid.Stop(f"{out.name} is written already: a result's reasons are write-once")
    jsonio.write_json_atomic(out, written)
    if differs:
        raise exit_grid.Stop(differs, 2)
    return {"ok": True, "path": str(out), "points": len(told)}


def adapt(batch_path: Path, cid: str, change: str) -> dict:
    """Write one copy of candidate `cid` with the named change, once: the answer `adapt` prints.
    Refused, writing nothing, unless the parent reads not covered, the copy reads covered and the
    module's check accepts it, and no copy of the same trade exists. It counts and queues nothing."""
    if isinstance(cid, str) and library.COPY_ID.match(cid):
        raise exit_grid.Stop(f"{cid} is a copy already: only a scout candidate is adapted")
    if change not in library.CHANGES:
        raise exit_grid.Stop(f"a copy's change is one of {', '.join(library.CHANGES)}, never {change!r}")
    stamp, scout, parent, _at = the_batch(batch_path, cid)
    try:
        automation = library.adapted(parent["automation"], change)
    except library.Refused as exc:
        raise exit_grid.Stop(str(exc)) from exc
    sha = automationkey.spec_sha(automation)
    if sha == parent["trade_sha256"]:
        raise exit_grid.Stop(f"the change {change!r} leaves candidate {cid}'s trade as it is")
    taken = library.copies(stamp, cid)
    for other, path in taken.items():
        try:
            held = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if any(c.get("trade_sha256") == sha for c in held.get("candidates") or [] if isinstance(c, dict)):
            raise exit_grid.Stop(f"copy {other} is this trade already")
    n = 1 + max((int(library.COPY_ID.match(k).group(2)) for k in taken), default=0)
    copy_id = f"{cid}a{n}"
    doc = library.adapted_batch(scout, ideafiles.home_path(batch_path), parent, change, copy_id, now=_now())
    cand = doc["candidates"][0]
    try:
        if why := exit_grid.refusal(resolved(cand)):
            raise library.Refused(f"the module's check refuses copy {copy_id}: {why}")
    except library.Refused as exc:
        raise exit_grid.Stop(str(exc)) from exc
    if (was := assess(parent))["state"] != NOT_COVERED:
        raise exit_grid.Stop(
            f"candidate {cid} reads {was['state']}: only one our data does not cover is adapted"
        )
    if (now := assess(cand))["state"] != COVERED:
        raise exit_grid.Stop(f"copy {copy_id} reads {now['state']}: {now.get('why') or 'not covered'}")
    out = library.adapted_file(stamp, copy_id)
    try:
        library.write_adapted(out, doc)
    except library.Refused as exc:
        raise exit_grid.Stop(str(exc)) from exc
    return {"ok": True, "path": str(out), "candidate": copy_id, "change": change}


def cmd_adapt(args) -> int:
    return _answer(lambda: adapt(Path(args.batch), args.candidate, args.change))


def cmd_screen(args) -> int:
    return _answer(lambda: screen(Path(args.batch), args.candidate, args.rescreen))


def cmd_rescreens(args) -> int:
    return _answer(lambda: rescreens(Path(args.batch), args.candidate))


def cmd_coverage(args) -> int:
    return _answer(lambda: coverage(Path(args.batch), args.candidate))


def cmd_placebo(args) -> int:
    return _answer(lambda: run_placebo(args.result, args.filtered))


def cmd_reasons(args) -> int:
    return _answer(lambda: run_reasons(args.result))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("plan", help="check a candidate, fix its split and grid, count its points")
    pl.add_argument("--batch", required=True, help="the scout batch file, scout-YYMMDDHHMM.json")
    pl.add_argument(
        "--candidate",
        required=True,
        help="the candidate's id in the batch: c1, c2, .., or a copy's: c1a1, ..",
    )
    pl.add_argument("--from", dest="start", required=True, help="the window's first day")
    pl.add_argument("--to", dest="end", required=True, help="the window's last day")
    pl.add_argument("--source", default=None, help="the store the suggestion found covering it")
    pl.set_defaults(fn=cmd_plan)
    rn = sub.add_parser("run", help="replay a plan's points on the design sessions and write the result")
    rn.add_argument("--plan", required=True, help="the plan's path")
    rn.set_defaults(fn=cmd_run)
    sc = sub.add_parser("screen", help="one candidate from batch to result: window, plan, run (the queue's)")
    sc.add_argument("--batch", required=True, help="the scout batch file, scout-YYMMDDHHMM.json")
    sc.add_argument(
        "--candidate",
        required=True,
        help="the candidate's id in the batch: c1, c2, .., or a copy's: c1a1, ..",
    )
    sc.add_argument(
        "--rescreen",
        action="store_true",
        help="screen it again on its long window, as a second result: only where no point of the "
        "first had enough trades to be read",
    )
    sc.set_defaults(fn=cmd_screen)
    rr = sub.add_parser(
        "rescreens", help="whether each candidate may be screened again on its long window; writes nothing"
    )
    rr.add_argument("--batch", required=True, help="the scout batch file, scout-YYMMDDHHMM.json")
    rr.add_argument("--candidate", required=True, action="append", help="a candidate's id; once or more")
    rr.set_defaults(fn=cmd_rescreens)
    cv = sub.add_parser(
        "coverage", help="each candidate's state and, where not covered, its fixes; writes nothing"
    )
    cv.add_argument("--batch", required=True, help="the scout batch file, scout-YYMMDDHHMM.json")
    cv.add_argument("--candidate", required=True, action="append", help="a candidate's id; once or more")
    cv.set_defaults(fn=cmd_coverage)
    ad = sub.add_parser(
        "adapt", help="write a copy of a candidate our data does not cover, with one named change"
    )
    ad.add_argument("--batch", required=True, help="the scout batch file, scout-YYMMDDHHMM.json")
    ad.add_argument("--candidate", required=True, help="the scout candidate's id: c1, c2, ..")
    ad.add_argument("--change", required=True, help="the change: monthly or daily")
    ad.set_defaults(fn=cmd_adapt)
    pb = sub.add_parser(
        "placebo", help="replay a result's passing points at random entry minutes (the queue's)"
    )
    pb.add_argument(
        "--result",
        required=True,
        help="the result's name, library-YYMMDDHHMM-cN (a copy's -cNaM, a re-screen's with w after)",
    )
    pb.add_argument(
        "--filtered", action="store_true", help="the filtered control: inside the signal's filters"
    )
    pb.set_defaults(fn=cmd_placebo)
    rs = sub.add_parser(
        "reasons", help="why each point's sessions did not enter, for a result written without them"
    )
    rs.add_argument(
        "--result", required=True, help="the result's name, library-YYMMDDHHMM-cN (a copy's -cNaM)"
    )
    rs.set_defaults(fn=cmd_reasons)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
