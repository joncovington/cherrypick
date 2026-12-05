"""The library screen (#1729): every candidate the advisor's scout admitted, replayed on the design part
of its window only, every try counted once across the whole library.

A candidate is an explore run, never a register item. Most are expected to fail; the screen fails them
cheaply and drafts a register row only for a survivor, which then gets one held-out test.

- **The candidate comes from its sealed batch** (`candidate`): the batch is the scout's kind and as it
  was sealed, the candidate is in it, and its automation still hashes to the trade it was admitted as
  (`core.automationkey.spec_sha`). A seal proves the batch was not edited, not that the module's check
  ran, so the driver runs the check again before anything is replayed.
- **The split is fixed when the candidate is planned** (`window`), two thirds of the way through its
  window, as the idea search fixes one. The replay ends the day before it (`design_last`), so a
  held-out session never reaches a library result: there is nothing past the split to read.
- **The grid** is the settings grid's (`exitgrid.variants`): each setting the module's check accepts is
  a trial of its own here, beside the candidate as written (`BASE`).
- **The trial ledger is library-wide** (`record`, `count`): one row per distinct trade (its spec hash)
  the library has planned, whatever batch or candidate it came in, written when the plan is fixed, so
  a run that crashed or was abandoned still counts. It holds hashes and names, never a figure, and
  sits beside the data rather than under `results/`, so `purge --derived` does not reset the count
  while results over our own recording remain.
- **A design pass** (`passes`): enough trades and sessions, and a positive net after fees and
  slippage, still positive at 1.5x those costs. A pass means "worth a look", not "survives the
  library's luck": the rank and the placebo read that.
- **The rank** (`ranks`, #1730) is the deflated Sharpe of each point's per-session net after fees and
  slippage (`stats.dsr`): the chance its true Sharpe beats the best the library's every try
  (`count`) would show by luck, the spread of luck taken from every point's own Sharpe. Read when the
  results are read, never stored, since the count only grows. Under `MIN_TRADES` trades or
  `MIN_SESSIONS` sessions a point reads "too few", never a rank. Never return on drawdown, win rate
  or profit factor alone: a tiny drawdown makes the first meaningless, and the others hide the size
  of the losses.
- **The placebo** (`placebo.py`): the candidate as published and each passing setting, replayed at
  random entry minutes on the design sessions, written once beside the result
  (`library-<stamp>-<id>.placebo.json`, by point). Each row reads "beats a random entry time?".
- **Each point's automation** (`automations`): the candidate as the scout wrote it, from its sealed
  batch, and each setting that automation with its one change, so a person can save any of them.
- **Declare** (`declaration`) drafts a passing point's register row, its sources and mechanism the
  scout's, its split already fixed. The row is added to the register by hand. A candidate that enters
  on a signal is declared only once its placebo answers yes (`why_not_declared`); a result whose plan
  cannot be read is never declared.
"""

from __future__ import annotations

import copy
import json
import re
import time
from collections.abc import Iterable, Mapping
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from cherrypick.core import automationkey, db, jsonio

from . import exitgrid, ideasearch, paths, placebo, stats, variantgrid

#: The scout's batch kind (`advisor.scout.KIND_BATCH`), held to its source by `tests/test_library.py`.
KIND_BATCH = "advisor-scout-batch"
KIND_PLAN = "library-plan"
KIND_RESULT = "library"
PREFIX = "library-"
#: The candidate as written, beside the grid's settings.
BASE = "base"
STAMP = re.compile(r"^\d{10}$")
CANDIDATE_ID = re.compile(r"^c[1-9][0-9]*$")
#: The design pass and the rank's floor: fewest trades, fewest sessions entered; the pass's cost stress.
MIN_TRADES = 30
MIN_SESSIONS = 20
STRESS = 1.5


class Refused(ValueError):
    """A candidate, plan or result the screen will not use, with why."""


#: A batch's hash over everything but its own `sha256`, as the advisor seals one.
sealed = variantgrid.sealed


def candidate(batch: Mapping[str, Any], cid: str) -> dict[str, Any]:
    """One admitted candidate of a scout batch, refused where the batch or the candidate was changed."""
    if batch.get("kind") != KIND_BATCH:
        raise Refused("not a scout batch")
    if batch.get("sha256") != sealed(batch):
        raise Refused("the batch was changed after it was sealed")
    found = next(
        (c for c in batch.get("candidates") or [] if isinstance(c, Mapping) and c.get("id") == cid), None
    )
    if found is None:
        raise Refused(f"no candidate {cid!r} in the batch")
    automation = found.get("automation")
    if not isinstance(automation, Mapping) or found.get("trade_sha256") != automationkey.spec_sha(automation):
        raise Refused(f"candidate {cid} no longer hashes to the trade it was admitted as")
    return copy.deepcopy(dict(found))


def result_name(stamp: str, cid: str) -> str:
    """`library-<batch stamp>-<candidate id>`: never a Builder run's, idea search's, grid's or variant
    batch's name, so none of their readers takes a design-only run for a whole one."""
    if not (isinstance(stamp, str) and STAMP.match(stamp)) or not (
        isinstance(cid, str) and CANDIDATE_ID.match(cid)
    ):
        raise Refused("a batch stamp is YYMMDDHHMM and a candidate id c1, c2, ..")
    return f"{PREFIX}{stamp}-{cid}"


def window(first: str, last: str) -> dict[str, str]:
    """The candidate's window and its split: the design part is `first`..`design_last`, the held-out
    part from `split` to `last`, never replayed here."""
    try:
        split = ideasearch.split_date(first, last)
    except (TypeError, ValueError) as exc:
        raise Refused(f"a window's days are YYYY-MM-DD: {exc}") from exc
    if not first < split <= last:
        raise Refused(f"the window {first}..{last} is too short to split")
    design_last = (date.fromisoformat(split) - timedelta(days=1)).isoformat()
    return {"first": first, "design_last": design_last, "split": split, "last": last}


def design_only(sessions: Iterable[str], split: str) -> list[str]:
    """The sessions before the split: the only ones a library replay may read."""
    return [d for d in sessions if d < split]


def trials(base_sha: str, grid: Mapping[str, Mapping[str, Any]]) -> dict[str, str]:
    """Each point the plan replays, by id, with its trade's hash: the candidate as the scout admitted it
    (its written spelling's hash, `base_sha`, so a row matches its batch) and every setting of its grid
    (the loaded form the grid writes)."""
    return {
        BASE: base_sha,
        **{vid: automationkey.spec_sha(row["arm"]) for vid, row in grid.items()},
    }


# --------------------------------------------------------------------------- the ledger
DDL = (
    "CREATE TABLE IF NOT EXISTS trials (trade_sha TEXT NOT NULL, first TEXT NOT NULL, last TEXT NOT NULL, "
    "batch TEXT NOT NULL, candidate TEXT NOT NULL, point TEXT NOT NULL, planned_at REAL NOT NULL, "
    "PRIMARY KEY (trade_sha, first, last))"
)


def ledger_path() -> Path:
    return paths.library_dir(False) / "trials.db"


def _ledger():
    conn = db.connect(ledger_path(), row_factory=None)
    conn.execute(DDL)
    return closing(conn)


def record(batch: str, cid: str, points: Mapping[str, str], win: Mapping[str, str]) -> int:
    """Count each point's trade once per window in the library: the rows added. The same trade on the
    same window adds none; on another window it is another look at the data, so another trial."""
    with _ledger() as conn, conn:
        return conn.executemany(
            "INSERT OR IGNORE INTO trials (trade_sha, first, last, batch, candidate, point, planned_at) "
            "VALUES (?,?,?,?,?,?,?)",
            [
                (sha, win["first"], win["last"], batch, cid, point, time.time())
                for point, sha in points.items()
            ],
        ).rowcount


def count() -> int:
    """Every distinct trade the library has planned: the trial count a ranking corrects for."""
    if not ledger_path().exists():
        return 0
    with _ledger() as conn:
        return conn.execute("SELECT COUNT(*) FROM trials").fetchone()[0]


# --------------------------------------------------------------------------- the read
def design_trades(trades: Iterable[Mapping[str, Any]], split: str) -> list[Mapping[str, Any]]:
    """The trades entered on a design session: before the split, never the held-out sessions."""
    return [t for t in trades if str(t.get("session") or "")[:10] < split]


def enough(trades: int, sessions: int) -> bool:
    """The floor a point needs before it is read at all: `MIN_TRADES` over `MIN_SESSIONS`."""
    return trades >= MIN_TRADES and sessions >= MIN_SESSIONS


def read(trades: list[Mapping[str, Any]], split: str) -> dict[str, Any]:
    """One point's design read: trades and sessions entered before the split, the net after fees and
    slippage, the net at `STRESS` times those costs, and the provisional pass."""
    design = design_trades(trades, split)
    nets = exitgrid.session_nets(design)
    stressed = exitgrid.session_nets(design, stress=STRESS)
    row = {
        "trades": len(design),
        "sessions": len(nets),
        "net": round(sum(nets.values()), 2),
        "net_stressed": round(sum(stressed.values()), 2),
    }
    row["passes"] = passes(row)
    return row


def passes(row: Mapping[str, Any]) -> bool:
    """The design pass: enough trades and sessions, a positive net, still positive under cost stress."""
    return enough(row["trades"], row["sessions"]) and row["net"] > 0 and row["net_stressed"] > 0


def declaration(result: Mapping[str, Any], row: Mapping[str, Any], *, result_path: str) -> dict[str, Any]:
    """A register row drafted from one passing point's row, its split already fixed. No figures: the id
    and the study are the declarer's to write. The sources and the mechanism are the scout's."""
    point = row["id"]
    c = result.get("candidate") or {}
    w = result.get("window") or {}
    setting = "" if point == BASE else f", {row.get('words') or point}"
    return {
        "id": None,
        "study": None,
        "title": f"{c.get('title')}{setting}",
        "status": "declared",
        "legacy": False,
        "setup": c.get("name"),
        "side": "entry",
        "structure": "a strategy found on the web, as published",
        "window": "held-out sessions of the candidate's window, from the split",
        "measure": "net per session after fees and slippage, every held-out session replayed",
        "expected": "positive: the strategy pays after costs",
        "sample": (
            f"design {w.get('first')}..{w.get('design_last')}, split fixed at {w.get('split')} when the "
            f"candidate was planned; the held-out part {w.get('split')}..{w.get('last')} was never replayed"
        ),
        "rule": (
            "one replay of the held-out sessions: the net after fees and slippage is positive, and still "
            f"positive at {STRESS}x those costs. Tested once."
        ),
        "mechanism": c.get("mechanism"),
        "sources": copy.deepcopy(c.get("sources") or []),
        "rivals": [
            {
                "explanation": "chance: the best of every candidate and setting the library tried",
                "check": f"{result.get('library_trials')} trials in the library when the result was written",
            },
        ],
        "library": {
            "result": result_path,
            "point": point,
            "batch": result.get("batch"),
            "candidate": c.get("id"),
            "trade_sha256": row.get("trade_sha256"),
            "split": w.get("split"),
        },
    }


# --------------------------------------------------------------------------- the rank
RANKED, TOO_FEW, NO_RANK = "ranked", "too few", "no rank"


def session_values(trades: list[Mapping[str, Any]], split: str) -> list[float]:
    """A point's net after fees and slippage, one value per design session it traded."""
    return list(exitgrid.session_nets(design_trades(trades, split)).values())


def ranks(points: Mapping[Any, Mapping[str, Any]], trials: int) -> dict[Any, dict[str, Any]]:
    """Each point's rank, by key: its Sharpe per session it traded and its deflated Sharpe at `trials`;
    "too few" under the floor, "no rank" when its sessions have no spread (no deflated Sharpe exists).
    A point is `{"trades": n, "values": [...]}`: its row's design trade count and `session_values`. A
    point that trades seldom is read over the sessions it traded, never padded with idle ones; the floor
    is what keeps a thin one out. The spread of luck is every point's own Sharpe, thin ones included:
    each was a try."""
    sharpes = {k: (stats.moments(p["values"]) or {}).get("sharpe") for k, p in points.items()}
    out: dict[Any, dict[str, Any]] = {}
    for k, p in points.items():
        sr = sharpes[k]
        if not enough(p["trades"], len(p["values"])):
            floor = f"{MIN_TRADES} over {MIN_SESSIONS}"
            why = f"{p['trades']} trades over {len(p['values'])} sessions, under {floor}"
            out[k] = {"read": TOO_FEW, "why": why, "sharpe": sr, "dsr": None}
            continue
        d = stats.dsr(p["values"], trials, list(sharpes.values()))
        if d is None:
            out[k] = {
                "read": NO_RANK,
                "why": "its sessions have no spread to read",
                "sharpe": sr,
                "dsr": None,
            }
            continue
        out[k] = {"read": RANKED, "sharpe": sr, "dsr": d}
    return out


def plan_file(name: str) -> Path:
    """A candidate's plan, by its result's name."""
    return paths.library_plans_dir() / f"{name}.plan.json"


def placebo_points(doc: Mapping[str, Any]) -> list[str]:
    """The points a result's placebo replays: the candidate as published and each passing setting."""
    return [r["id"] for r in doc.get("rows") or [] if r["id"] == BASE or r.get("passes")]


def _placebo_of(path: Path, doc: Mapping[str, Any], signal: bool | None) -> dict[str, Any]:
    """Each point's "beats a random entry time?": its answer once the placebo file is written, "not
    run" before for each point it replays, none for a fixed-time entry or a point it does not."""
    try:
        written = json.loads(placebo.file_for(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        written = None
    if isinstance(written, dict) and written.get("kind") == placebo.KIND:
        return dict(written.get("arms") or {})
    if not signal:
        return {}
    return {pid: {"question": placebo.QUESTION, "answer": placebo.NOT_RUN} for pid in placebo_points(doc)}


def sealed_plan(name: str) -> dict[str, Any]:
    """Result `name`'s plan as it was written, refused where it is missing or was changed."""
    try:
        plan = json.loads(plan_file(name).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refused(f"its plan cannot be read: {exc}") from exc
    if not isinstance(plan, dict) or plan.get("kind") != KIND_PLAN or plan.get("sha256") != sealed(plan):
        raise Refused("its plan was changed after it was written")
    return plan


def signal_entry(name: str) -> bool:
    """Whether result `name`'s candidate enters on a signal, read from its sealed plan; False without
    one, for a caller that only asks whether a placebo is owed. Declare asks `plan_read` instead."""
    return bool(plan_read(name)[1])


def plan_read(name: str) -> tuple[dict[str, Any] | None, bool | None, str | None]:
    """(result `name`'s sealed plan, whether its entry waits on a signal, why the plan was refused):
    the plan and the signal read are None where it was."""
    try:
        plan = sealed_plan(name)
    except Refused as exc:
        return None, None, str(exc)
    return plan, placebo.is_signal(plan.get("arm") or {}), None


def automations(plan: Mapping[str, Any], batches: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Each point of a plan as an automation a person can save, by id: the candidate as the scout wrote
    it, read from its sealed batch, and each setting that automation with its one change
    (`exitgrid.setting`). Refused where the batch is gone or no longer the one the plan was made from.
    `batches` keeps each batch read, by its written path, for a caller reading many plans."""
    from . import ideafiles

    batches = {} if batches is None else batches
    where = str(plan.get("batch"))
    if where not in batches:
        try:
            batches[where] = json.loads(ideafiles.from_home(where).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise Refused(f"its scout batch cannot be read: {exc}") from exc
    batch = batches[where]
    if not isinstance(batch, dict) or batch.get("sha256") != plan.get("batch_sha256"):
        raise Refused("its scout batch is not the one it was planned from")
    cand = candidate(batch, str((plan.get("candidate") or {}).get("id")))
    base = cand["automation"]
    legs = exitgrid.width_legs(plan.get("arm") or {})
    grid = plan.get("grid") or {}
    return {
        BASE: base,
        **{vid: exitgrid.setting(base, row["axis"], row["value"], legs) for vid, row in grid.items()},
    }


def why_not_declared(
    doc: Mapping[str, Any],
    row: Mapping[str, Any],
    beats: Mapping[str, Any],
    signal: bool | None,
    refused: str | None,
) -> str | None:
    """Why a point cannot be declared, or None when it can: it must pass the design read, not be
    declared already, and, where the candidate enters on a signal, beat a random entry time. `signal`
    and `refused` are `plan_read`'s: a plan that cannot be read refuses, since nobody can then tell
    what the entry waits for."""
    point = row.get("id")
    if not row.get("passes"):
        return "only a point that passed the design read can be declared"
    if any(d.get("point") == point for d in doc.get("declared") or []):
        return "this point is declared already"
    if signal is None:
        return refused or "its plan cannot be read"
    got = (beats.get(point) or {}).get("answer")
    if not signal or got == placebo.YES:
        return None
    return f"a signal entry is declared only once it beats a random entry time (it reads {got or 'not run'})"


# --------------------------------------------------------------------------- results and Declare
def _docs() -> list[tuple[Path, dict[str, Any], bool]]:
    """Every library result on this machine, once: (path, document, licensed). An unreadable one is
    skipped."""
    out, seen = [], set()
    for licensed in (True, False):
        folder = paths.library_dir(licensed)
        for path in sorted(folder.glob(f"{PREFIX}*.json")) if folder.exists() else []:
            if path.resolve() in seen:
                continue
            seen.add(path.resolve())
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(doc, dict) and doc.get("kind") == KIND_RESULT:
                out.append((path, doc, licensed))
    return out


def results() -> dict[str, Any]:
    """Every library result as a person reads it: the candidate, its window and each point's design
    read with its rank and its placebo, never the trades; the library's trial count now; and every
    ranked point, best first."""
    docs = _docs()
    trials = count()
    points = {
        (doc.get("name"), r["id"]): {
            "trades": r.get("trades", 0),
            "values": session_values(
                (doc.get("trades") or {}).get(r["id"]) or [], (doc.get("window") or {}).get("split", "")
            ),
        }
        for _path, doc, _lic in docs
        for r in doc.get("rows") or []
    }
    ranked = ranks(points, trials)
    rows, batches = [], {}
    for path, doc, licensed in docs:
        plan, signal, refused = plan_read(str(doc.get("name")))
        beats = _placebo_of(path, doc, signal)
        saved, unsaved = {}, refused
        if plan is not None:
            try:
                saved = automations(plan, batches)
            except Refused as exc:
                unsaved = str(exc)
        rows.append({
            **{k: doc.get(k) for k in ("name", "batch", "symbol", "source", "window", "replayed",
                                       "library_trials", "generated_at")},
            "licensed": licensed,
            "candidate": {k: (doc.get("candidate") or {}).get(k)
                          for k in ("id", "name", "title", "mechanism", "sources")},
            "signal": signal,
            "automations_refused": unsaved,
            "rows": [
                {**r, "rank": ranked[(doc.get("name"), r["id"])], "placebo": beats.get(r["id"]),
                 "automation": saved.get(r["id"]),
                 "why_not": why_not_declared(doc, r, beats, signal, refused)}
                for r in doc.get("rows") or []
            ],
            "declared": [d.get("point") for d in doc.get("declared") or []],
        })  # fmt: skip
    ranking = sorted(
        ({"result": k[0], "point": k[1], "dsr": v["dsr"]} for k, v in ranked.items() if v["dsr"] is not None),
        key=lambda r: r["dsr"],
        reverse=True,
    )
    return {"ok": True, "results": rows, "library_trials": trials, "ranking": ranking}


RESULT_NAME = re.compile(rf"^{PREFIX}\d{{10}}-c[1-9][0-9]*$")


def named(rid: str) -> tuple[Path, dict[str, Any]] | None:
    """One library result by its name, the licensed folder first: (path, document), or None."""
    if not (isinstance(rid, str) and RESULT_NAME.match(rid)):
        return None
    for licensed in (True, False):
        path = paths.library_dir(licensed) / f"{rid}.json"
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and doc.get("kind") == KIND_RESULT:
            return path, doc
    return None


def declare(rid: str, point: str, *, now: str) -> dict[str, Any]:
    """Draft one passing point's register row into its result, once. The row goes into the register by
    hand; its held-out test is a later replay of the sessions from the split."""
    found = named(rid)
    if found is None:
        return {"ok": False, "error": f"no library result {rid!r}"}
    path, doc = found
    row = next((r for r in doc.get("rows") or [] if r.get("id") == point), None)
    if row is None:
        return {"ok": False, "error": f"no point {point!r} in {rid}"}
    _plan, signal, refused = plan_read(rid)
    if why := why_not_declared(doc, row, _placebo_of(path, doc, signal), signal, refused):
        return {"ok": False, "error": why}
    from . import ideafiles

    draft = declaration(doc, row, result_path=ideafiles.home_path(path))
    doc.setdefault("declared", []).append({"point": point, "at": now, "row": draft})
    jsonio.write_json_atomic(path, doc)
    return {"ok": True, "id": rid, "point": point, "declared_at": now, "row": draft}
