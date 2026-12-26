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
  (`count`) would show by luck, the spread of luck taken from the Sharpes of every point under the
  same window rule (`SUGGESTED`, `STORE_SPAN`). Read when the
  results are read, never stored, since the count only grows. Under `MIN_TRADES` trades or
  `MIN_SESSIONS` sessions a point reads "too few", never a rank, or "not tested" with why where its
  kept reasons say it could not enter (`untested`; the reasons are its row's, else its result's
  `.reasons.json` sidecar's, and they move no rank). Never return on drawdown, win rate
  or profit factor alone: a tiny drawdown makes the first meaningless, and the others hide the size
  of the losses.
- **The placebo** (`placebo.py`): the candidate as published and each passing setting, replayed at
  random entry minutes on the design sessions, written once beside the result
  (`library-<stamp>-<id>.placebo.json`, by point). Each row reads "beats a random entry time?". A
  candidate whose signal keeps `only_when` filters also has the filtered control (#1792,
  `.filtered-placebo.json`): the same draws entered only where its filters hold, read "beats a random
  entry time inside its filters?" beside it (`placebo_filtered`).
- **Each point's automation** (`automations`): the candidate as the scout wrote it, from its sealed
  batch, and each setting that automation with its one change, so a person can save any of them.
- **Declare** (`declaration`) drafts a passing point's register row, its sources and mechanism the
  scout's, its split already fixed. The orchestrator writes the row into the register. A candidate that enters
  on a signal is declared only once its placebo answers yes, and one whose signal keeps filters only once
  its filtered control does too (`why_not_declared`); a result whose plan cannot be read is never
  declared.
- **A read keeps a summary of each result** (`_summarize`, `summaries.py`), in a `summaries` folder
  inside the result's own, so a read with nothing changed opens no result file. It holds what that one
  result and the files beside it say, each point's net per design session included, and never what
  depends on the rest of the library: the trial count, a deflated Sharpe, a rank or the ranking.
- **Fixes for a candidate our data does not cover** (`fixes`): for each need the module's suggestion
  left uncovered, what could cover it, from the suggestion alone and keyed on the need's shape:
  adding the underlying to the full set, the store that comes nearest, monthlies (a different
  candidate: a sealed one is never rewritten), no store holding it, or none known. A list only:
  nothing here fetches or writes.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import time
from collections.abc import Callable, Iterable, Mapping
from contextlib import closing
from pathlib import Path
from typing import Any

from cherrypick.core import automationkey, db, jsonio

from . import exitgrid, ideasearch, ledger, paths, placebo, splitrule, stats, summaries, variantgrid

#: The scout's batch kind (`advisor.scout.KIND_BATCH`), held to its source by `tests/test_library.py`.
KIND_BATCH = "advisor-scout-batch"
KIND_PLAN = "library-plan"
#: A copy of one scout candidate with one named change (`adapt`), sealed and written once.
KIND_ADAPTED = "library-adapted-batch"
KIND_RESULT = "library"
#: What fixed a plan's window: the module's suggestion (its last twelve months), or the earliest
#: start a store kept current covers whole (`library_screen.long_window`). A plan or result written before
#: the rule was kept reads `SUGGESTED`.
SUGGESTED, STORE_SPAN = "suggested", "store_span"
#: A window a person named to the `plan` verb: neither rule's, so its points share neither's spread.
BY_HAND = "by_hand"
#: What a re-screen's name ends in: a second result of a candidate whose first nobody could read, on
#: its `STORE_SPAN` window (`library_screen.rescreenable`). Its plan and result carry `earlier`.
RESCREEN = "w"
#: Why each point's sessions did not enter, replayed afterwards for a result written before its rows
#: kept them (`reasons_file`). Never a result: `_docs` reads `KIND_RESULT` only.
KIND_REASONS = "library-reasons"
REASONS_SUFFIX = ".reasons.json"
#: What a row keeps of why its sessions did not enter, as `library_screen.entered` writes it.
ENTRY_KEYS = ("reasons", "entered", "available", "share", "floor", "lost", "skips")
PREFIX = "library-"
#: The candidate as written, beside the grid's settings.
BASE = "base"
STAMP = re.compile(r"^\d{10}$")
#: A scout candidate's id, and a copy's: its parent's id and `a<n>` (`c4a1`), never a copy of a copy.
SCOUT_ID = re.compile(r"^c[1-9][0-9]*$")
COPY_ID = re.compile(r"^(c[1-9][0-9]*)a([1-9][0-9]*)$")
CANDIDATE_ID = re.compile(r"^c[1-9][0-9]*(?:a[1-9][0-9]*)?$")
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
    if not (isinstance(cid, str) and SCOUT_ID.match(cid)):
        raise Refused(f"a scout batch holds candidates c1, c2, .., never {cid!r}")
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


# --------------------------------------------------------------------------- adapted copies
#: The changes a copy may make, each in words. Closed: a third is a reviewed addition.
CHANGES = {
    "monthly": "monthly expiries only",
    "daily": "the entry (and a signal exit) read daily bars at the close, 15:55 to 16:00",
}
#: The window a `daily` change gives a trigger: it holds the end-of-day chains' 15:59 tick.
CLOSE_WINDOW = {"open": "15:55", "close": "16:00"}


def change_words(change: str) -> str:
    """A copy's change as its result's base row and its draft word it: "adapted: ..."."""
    return f"adapted: {CHANGES[change]}"


def _daily(holder: dict[str, Any]) -> None:
    trigger = holder.get("trigger")
    if not isinstance(trigger, dict):
        raise Refused("the daily change needs a trigger")
    trigger["daily"] = True
    trigger["window"] = dict(CLOSE_WINDOW)
    holder.pop("bar_minutes", None)


def adapted(automation: Mapping[str, Any], change: str) -> dict[str, Any]:
    """The automation with one named change and nothing else; the one given is left as it was.
    `monthly` sets `expiry.monthly`; `daily` makes the entry trigger, and a signal exit's, read daily
    bars in the closing window (`CLOSE_WINDOW`), with no `bar_minutes`."""
    if change not in CHANGES:
        raise Refused(f"a copy's change is one of {', '.join(CHANGES)}, never {change!r}")
    out = copy.deepcopy(dict(automation))
    if change == "monthly":
        if not isinstance(out.get("expiry"), dict):
            raise Refused("the monthly change needs an expiry rule")
        out["expiry"]["monthly"] = True
        return out
    entry = out.get("entry")
    if not isinstance(entry, dict) or entry.get("kind") != "trigger":
        raise Refused("the daily change needs an entry of kind trigger")
    _daily(entry)
    signal = (out.get("exit") or {}).get("signal")
    if isinstance(signal, dict):
        _daily(signal)
    return out


def adapted_file(stamp: str, copy_id: str) -> Path:
    """Where copy `copy_id` of a candidate in scout batch `stamp` is written: beside the plans."""
    if not (isinstance(stamp, str) and STAMP.match(stamp)) or not (
        isinstance(copy_id, str) and COPY_ID.match(copy_id)
    ):
        raise Refused("a batch stamp is YYMMDDHHMM and a copy id c1a1, c1a2, ..")
    return paths.library_adapted_dir() / f"adapted-{stamp}-{copy_id}.json"


def copies(stamp: str, parent_id: str) -> dict[str, Path]:
    """Every copy written of one scout candidate, by copy id."""
    folder = paths.library_adapted_dir()
    out = {}
    for path in sorted(folder.glob(f"adapted-{stamp}-{parent_id}a*.json")) if folder.exists() else []:
        cid = path.stem[len(f"adapted-{stamp}-") :]
        m = COPY_ID.match(cid)
        if m and m.group(1) == parent_id:
            out[cid] = path
    return out


def adapted_batch(
    scout: Mapping[str, Any],
    scout_path: str,
    parent: Mapping[str, Any],
    change: str,
    copy_id: str,
    *,
    now: str,
) -> dict[str, Any]:
    """The sealed derived batch of one copy: its parent's batch (home path and hash), the parent's id
    and trade hash, the change, and the copy, the parent's words with the changed automation."""
    automation = adapted(parent["automation"], change)
    doc = {
        "kind": KIND_ADAPTED,
        "version": 1,
        "parent": {
            "batch": scout_path,
            "sha256": scout.get("sha256"),
            "candidate": parent.get("id"),
            "trade_sha256": parent.get("trade_sha256"),
        },
        "change": change,
        "created_at": now,
        "candidates": [
            {
                **{k: copy.deepcopy(parent.get(k)) for k in ("name", "title", "mechanism", "sources")},
                "id": copy_id,
                "automation": automation,
                "trade_sha256": automationkey.spec_sha(automation),
                "adapted": {"from": parent.get("id"), "change": change, "words": change_words(change)},
            }
        ],
    }
    doc["sha256"] = sealed(doc)
    return doc


def write_adapted(path: Path, doc: Mapping[str, Any]) -> None:
    """Write a derived batch once: a second write to the same file is refused."""
    if path.exists():
        raise Refused(f"{path.name} is written already: a copy is write-once")
    jsonio.write_json_atomic(path, dict(doc))


def adapted_candidate(scout: Mapping[str, Any], derived: Mapping[str, Any], copy_id: str) -> dict[str, Any]:
    """Copy `copy_id` from its derived batch, refused unless it is exactly the named change of its
    parent in the scout batch as admitted: the derived batch sealed, its parent hash the scout batch's,
    the parent still its trade, and the copy's automation the change applied to the parent's."""
    m = COPY_ID.match(copy_id) if isinstance(copy_id, str) else None
    if m is None:
        raise Refused(f"{copy_id!r} is not a copy's id")
    if derived.get("kind") != KIND_ADAPTED:
        raise Refused("not an adapted batch")
    if derived.get("sha256") != sealed(derived):
        raise Refused("the adapted batch was changed after it was sealed")
    lineage = derived.get("parent") or {}
    if lineage.get("sha256") != scout.get("sha256") or lineage.get("candidate") != m.group(1):
        raise Refused("the adapted batch names another parent than this scout candidate")
    parent = candidate(scout, m.group(1))
    if lineage.get("trade_sha256") != parent["trade_sha256"]:
        raise Refused("the parent no longer hashes to the trade the copy was made from")
    found = [c for c in derived.get("candidates") or [] if isinstance(c, Mapping)]
    if len(found) != 1 or found[0].get("id") != copy_id:
        raise Refused(f"the adapted batch does not hold copy {copy_id}")
    cand, change = found[0], derived.get("change")
    want = adapted(parent["automation"], str(change))
    if cand.get("automation") != want or cand.get("trade_sha256") != automationkey.spec_sha(want):
        raise Refused(f"copy {copy_id} is not its parent with the change {change!r}")
    if (cand.get("adapted") or {}).get("change") != change:
        raise Refused(f"copy {copy_id} does not name its change")
    return copy.deepcopy(dict(cand))


def result_name(stamp: str, cid: str, rescreen: bool = False) -> str:
    """`library-<batch stamp>-<candidate id>`, a re-screen's with `RESCREEN` after it: never a Builder
    run's, idea search's, grid's or variant batch's name, so none of their readers takes a design-only
    run for a whole one."""
    if not (isinstance(stamp, str) and STAMP.match(stamp)) or not (
        isinstance(cid, str) and CANDIDATE_ID.match(cid)
    ):
        raise Refused("a batch stamp is YYMMDDHHMM and a candidate id c1, c2, .. (a copy's c1a1, ..)")
    return f"{PREFIX}{stamp}-{cid}{RESCREEN if rescreen else ''}"


def window(first: str, last: str) -> dict[str, str]:
    """The candidate's window and its split: the design part is `first`..`design_last`, the held-out
    part from `split` to `last`, never replayed here."""
    try:
        split = ideasearch.split_date(first, last)
    except (TypeError, ValueError) as exc:
        raise Refused(f"a window's days are YYYY-MM-DD: {exc}") from exc
    if not first < split <= last:
        raise Refused(f"the window {first}..{last} is too short to split")
    return {"first": first, "design_last": splitrule.day_before(split), "split": split, "last": last}


def design_only(sessions: Iterable[str], split: str) -> list[str]:
    """The sessions before the split: the only ones a library replay may read."""
    return splitrule.design_days(sessions, split)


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
        added = conn.executemany(
            "INSERT OR IGNORE INTO trials (trade_sha, first, last, batch, candidate, point, planned_at) "
            "VALUES (?,?,?,?,?,?,?)",
            [
                (sha, win["first"], win["last"], batch, cid, point, time.time())
                for point, sha in points.items()
            ],
        ).rowcount
    ledger.try_record(
        "library", f"{batch}/{cid}", points, win["first"], win["last"]
    )  # the suite's, unread yet
    return added


def count() -> int:
    """Every distinct trade the library has planned, on each window: the ledger's rows, counted when a
    plan is written and never taken back."""
    if not ledger_path().exists():
        return 0
    with _ledger() as conn:
        return conn.execute("SELECT COUNT(*) FROM trials").fetchone()[0]


def traded_alike(trades: Iterable[Mapping[str, Any]]) -> str:
    """A hash of a point's design trades without the name it ran under (`arm`): two points whose
    replays gave the same trades share it, whatever setting they are."""
    plain = sorted(
        json.dumps({k: v for k, v in t.items() if k != "arm"}, sort_keys=True, default=str) for t in trades
    )
    return hashlib.sha256("\n".join(plain).encode("utf-8")).hexdigest()


def _written_points(
    docs: Iterable[tuple[Path, Mapping[str, Any], bool]],
) -> dict[tuple[str, str, str, str, str], str | None]:
    """Each point a written result holds, by the ledger's key for it (batch, candidate, point, first,
    last): None where it entered no design session, else `traded_alike` of its trades on that window. A
    result's name gives its batch and candidate (a re-screen's mark dropped: its window tells it apart)."""
    out: dict[tuple[str, str, str, str, str], str | None] = {}
    for _path, doc, _lic in docs:
        m = RESULT_PARTS.match(str(doc.get("name") or ""))
        w = doc.get("window") or {}
        if not m:
            continue
        trades = doc.get("trades") or {}
        for r in doc.get("rows") or []:
            key = (m.group(1), m.group(2), str(r.get("id")), str(w.get("first")), str(w.get("last")))
            mine = trades.get(r.get("id")) or []
            out[key] = traded_alike(mine) if int(r.get("trades") or 0) and mine else None
            if int(r.get("trades") or 0) and not mine:
                out[key] = f"unkept:{'/'.join(key)}"  # trades not kept: counted alone
    return out


def tried(docs: Iterable[tuple[Path, Mapping[str, Any], bool]] | None = None) -> int:
    """The trial count a ranking corrects for (#2098): the ledger's rows (`count`) less each point whose
    written result shows it entering no design session, which tried nothing on the data, with points
    that gave the same trades on the same window counted once, whichever candidate or setting they are.
    A point planned and not yet replayed counts alone, so a run that dies is never a free look."""
    if not ledger_path().exists():
        return 0
    return _tried(_written_points(_docs() if docs is None else docs))


def _tried(written: Mapping[tuple[str, ...], str | None]) -> int:
    """`tried`, from the points the written results hold (`_written_points`)."""
    if not ledger_path().exists():
        return 0
    with _ledger() as conn:
        rows = conn.execute("SELECT batch, candidate, point, first, last FROM trials").fetchall()
    seen: set[tuple[str, ...]] = set()
    for row in rows:
        key = tuple(row)
        if key not in written:
            seen.add(("planned", *key))
        elif (alike := written[key]) is not None:
            seen.add((key[3], key[4], alike))
    return len(seen)


# --------------------------------------------------------------------------- the read
def design_trades(trades: Iterable[Mapping[str, Any]], split: str) -> list[Mapping[str, Any]]:
    """The trades entered on a design session: before the split, never the held-out sessions."""
    return splitrule.design_trades(trades, split)


def enough(trades: int, sessions: int) -> bool:
    """The floor a point needs before it is read at all: `MIN_TRADES` over `MIN_SESSIONS`."""
    return trades >= MIN_TRADES and sessions >= MIN_SESSIONS


def readable(doc: Mapping[str, Any]) -> bool:
    """Whether any point of a result reached the floor (`enough`): somebody could read it, so its
    candidate is never screened again on another window."""
    return any(enough(int(r.get("trades") or 0), int(r.get("sessions") or 0)) for r in doc.get("rows") or [])


def earlier_look(doc: Mapping[str, Any]) -> dict[str, Any]:
    """What a re-screen keeps of the first result: its name, its window and the sessions it replayed
    (its design part's days, for a result written before the span was kept; none, for one that
    replayed no session)."""
    w = doc.get("window") or {}
    span = {"first": w.get("first"), "last": w.get("design_last")}
    if "replayed" in doc:
        span = doc["replayed"] or {}
    return {
        "name": doc.get("name"),
        "window": dict(w),
        "replayed": {k: span.get(k) for k in ("first", "last")},
    }


def earlier_read(result: Mapping[str, Any]) -> str | None:
    """The days of a re-screen's held-out part its earlier screen replayed, as words for the draft, or
    None where the result is no re-screen or the earlier screen read none of them."""
    before = result.get("earlier")
    if not isinstance(before, Mapping):
        return None
    w, span = result.get("window") or {}, before.get("replayed") or {}
    if not all((span.get("first"), span.get("last"), w.get("split"), w.get("last"))):
        return None
    first, last = max(str(span["first"]), str(w["split"])), min(str(span["last"]), str(w["last"]))
    if first > last:
        return None
    return (
        f"an earlier screen of this candidate ({before.get('name')}) replayed {first}..{last} of it, "
        "and no point of that screen had enough trades to be read"
    )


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


#: The kinds of fix `fixes` lists, in the order it lists them.
FIX_KINDS = ("add_to_full_set", "nearest_store", "monthly_candidate", "no_store", "none_known")
#: The need keys a review carries, as the suggestion gave them.
NEED_KEYS = ("field", "expiry", "cadence", "why", "nearest", "monthly")


def fixes(suggestion: Mapping[str, Any], symbol: str) -> list[dict[str, Any]]:
    """Each need the suggestion left uncovered (`NEED_KEYS`), with what could cover it: a list of fixes
    from `FIX_KINDS`, at least one each. Keyed on the need's shape, never its field's name, so a field
    added later is listed too. Pure: it reads the suggestion only, and starts nothing."""
    out = []
    for need in suggestion.get("needs") or []:
        if not isinstance(need, Mapping) or need.get("covered"):
            continue
        found: list[dict[str, Any]] = []
        if not suggestion.get("full_set"):
            found.append({"kind": "add_to_full_set", "symbol": str(symbol).upper(), "spends_vendor": True})
        if isinstance(near := need.get("nearest"), Mapping):
            found.append(
                {"kind": "nearest_store", **{k: near.get(k) for k in ("source", "first", "last", "why")}}
            )
        if isinstance(monthly := need.get("monthly"), Mapping):
            found.append({
                "kind": "monthly_candidate",
                **{k: monthly.get(k) for k in ("source", "first", "through")},
                **({"licensed": True} if monthly.get("licensed") is True else {}),
                "why": "monthlies are covered: a candidate on monthly expiries is a different candidate",
            })  # fmt: skip
        if need.get("why") and not isinstance(near, Mapping):
            found.append({"kind": "no_store", "why": need["why"]})
        if not found:
            found.append({"kind": "none_known"})
        out.append({**{k: need.get(k) for k in NEED_KEYS}, "fixes": found})
    return out


def declaration(result: Mapping[str, Any], row: Mapping[str, Any], *, result_path: str) -> dict[str, Any]:
    """A register row drafted from one passing point's row, its split already fixed. No figures: the id
    and the study are the declarer's to write. The sources and the mechanism are the scout's."""
    point = row["id"]
    c = result.get("candidate") or {}
    w = result.get("window") or {}
    setting = "" if point == BASE else f", {row.get('words') or point}"
    adapted_from = c.get("adapted") if isinstance(c.get("adapted"), Mapping) else None
    held = f"the held-out part {w.get('split')}..{w.get('last')}"
    seen = earlier_read(result)
    return {
        "id": None,
        "study": None,
        "title": f"{c.get('title')}{setting}",
        "status": "declared",
        "legacy": False,
        "setup": c.get("name"),
        "side": "entry",
        "structure": (
            f"a strategy found on the web, adapted from candidate {adapted_from.get('from')}: "
            f"{CHANGES.get(str(adapted_from.get('change')), adapted_from.get('change'))}"
            if adapted_from
            else "a strategy found on the web, as published"
        ),
        "window": "held-out sessions of the candidate's window, from the split",
        "measure": "net per session after fees and slippage, every held-out session replayed",
        "expected": "positive: the strategy pays after costs",
        "sample": (
            f"design {w.get('first')}..{w.get('design_last')}, split fixed at {w.get('split')} when the "
            f"candidate was planned; "
            + (f"{held} was not replayed by this screen; {seen}" if seen else f"{held} was never replayed")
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
            **(
                {"adapted": {"from": adapted_from.get("from"), "change": adapted_from.get("change")}}
                if adapted_from
                else {}
            ),
        },
    }


# --------------------------------------------------------------------------- the rank
RANKED, TOO_FEW, NO_RANK, NOT_TESTED = "ranked", "too few", "no rank", "not tested"


def untested(point: Mapping[str, Any]) -> str | None:
    """Why a point under the floor was never tested, or None where it only traded seldom. It was not
    tested when no session was replayed (`unreplayed`), or when its kept reasons (`entry`, a row's
    `ENTRY_KEYS`) say it entered no session, or entered under the floor's share of the sessions open
    to it. The words name its largest skip by the engine's own key and step. A point with no reasons
    kept is never read this way."""
    if point.get("unreplayed"):
        return "no session replayed"
    entry = point.get("entry")
    if not isinstance(entry, Mapping) or not entry.get("reasons"):
        return None
    took, share, floor = int(entry.get("entered") or 0), entry.get("share"), entry.get("floor")
    if took and (share is None or floor is None or share >= floor):
        return None
    top = next(iter(entry.get("skips") or []), None)
    if not top:
        return None
    open_to_it = int(entry.get("available") or 0)
    lead = (
        f"entered {took} of the {open_to_it} sessions open to it"
        if open_to_it
        else "its own rule passed over every session"
    )
    return f"{lead}; chiefly {top['reason']} ({top['step']}), {top['sessions']} sessions"


def session_values(trades: list[Mapping[str, Any]], split: str) -> list[float]:
    """A point's net after fees and slippage, one value per design session it traded."""
    return list(exitgrid.session_nets(design_trades(trades, split)).values())


def ranks(points: Mapping[Any, Mapping[str, Any]], trials: int) -> dict[Any, dict[str, Any]]:
    """Each point's rank, by key: its Sharpe per session it traded and its deflated Sharpe at `trials`;
    "too few" under the floor, "no rank" when its sessions have no spread (no deflated Sharpe exists).
    A point is `{"trades": n, "values": [...]}`: its row's design trade count and `session_values`. A
    point that trades seldom is read over the sessions it traded, never padded with idle ones; the floor
    is what keeps a thin one out. The spread of luck is every point's own Sharpe, thin ones included:
    each was a try, among the points of its own window rule (`rule`, `SUGGESTED` where none is kept);
    `trials` is the whole library's. A point under the floor that could not enter reads "not tested" with why
    (`untested`), never "too few"; its Sharpe stays in the spread, so the reasons move no rank."""
    sharpes = {k: (stats.moments(p["values"]) or {}).get("sharpe") for k, p in points.items()}
    # The spread of luck is read among points of the same window rule: a Sharpe over a few months and
    # one over years are not draws from one spread. The trial count stays the whole library's.
    pool: dict[str, list] = {}
    for k, p in points.items():
        pool.setdefault(p.get("rule") or SUGGESTED, []).append(sharpes[k])
    spread = {rule: stats.trial_variance(known) for rule, known in pool.items()}
    out: dict[Any, dict[str, Any]] = {}
    for k, p in points.items():
        sr = sharpes[k]
        if not enough(p["trades"], len(p["values"])):
            floor = f"{MIN_TRADES} over {MIN_SESSIONS}"
            why = f"{p['trades']} trades over {len(p['values'])} sessions, under {floor}"
            told = untested(p)
            out[k] = {"read": NOT_TESTED if told else TOO_FEW, "why": told or why, "sharpe": sr, "dsr": None}
            continue
        d = stats.dsr(p["values"], trials, sharpe_variance=spread[p.get("rule") or SUGGESTED])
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


def reasons_file(path: Path) -> Path:
    """A result's reasons sidecar, beside it."""
    return path.with_name(f"{path.stem}{REASONS_SUFFIX}")


#: How a file beside a result is read: `summaries.read_json`, or an `Inputs` that notes what it opened.
Read = Callable[[Path], Any]


def entries_of(
    path: Path, doc: Mapping[str, Any], read: Read = summaries.read_json
) -> dict[str, dict[str, Any]]:
    """Each point's kept reasons (`ENTRY_KEYS`): its row's own, else its result's sidecar's, else none."""
    try:
        side = read(reasons_file(path))
    except (OSError, ValueError):
        side = None
    later = (side.get("points") or {}) if isinstance(side, dict) and side.get("kind") == KIND_REASONS else {}
    out = {}
    for r in doc.get("rows") or []:
        kept = r if "reasons" in r else later.get(r.get("id"))
        if isinstance(kept, Mapping) and "reasons" in kept:
            out[r["id"]] = {k: kept[k] for k in ENTRY_KEYS if k in kept}
    return out


def reasons_kept(path: Path, doc: Mapping[str, Any]) -> bool:
    """Whether a result's reasons are on disk: in every row, or in its sidecar."""
    return all("reasons" in r for r in doc.get("rows") or []) or reasons_file(path).exists()


def same_trades(replayed: Mapping[str, Any], stored: Mapping[str, Any]) -> bool:
    """Whether a later replay gave a result's trades again, point by point, as the file holds them."""
    # `default=str` as the result's writer spells a value that is not JSON's own (`jsonio`).
    return json.loads(json.dumps(replayed, default=str)) == json.loads(json.dumps(dict(stored), default=str))


def plan_file(name: str) -> Path:
    """A candidate's plan, by its result's name."""
    return paths.library_plans_dir() / f"{name}.plan.json"


def placebo_points(doc: Mapping[str, Any]) -> list[str]:
    """The points a result's placebo replays: the candidate as published and each passing setting."""
    return [r["id"] for r in doc.get("rows") or [] if r["id"] == BASE or r.get("passes")]


def _placebo_of(
    path: Path,
    doc: Mapping[str, Any],
    signal: bool | None,
    *,
    filtered: bool = False,
    read: Read = summaries.read_json,
) -> dict[str, Any]:
    """Each point's "beats a random entry time?": its answer once the placebo file is written, "not
    run" before for each point it replays, none for a fixed-time entry or a point it does not. With
    `filtered`, the filtered control's, `signal` then saying whether the candidate's signal keeps filters."""
    kind, question = placebo.CONTROLS[filtered].kind, placebo.CONTROLS[filtered].question
    try:
        written = read(placebo.file_for(path, filtered=filtered))
    except (OSError, ValueError):
        written = None
    if isinstance(written, dict) and written.get("kind") == kind:
        return dict(written.get("arms") or {})
    if not signal:
        return {}
    return {pid: {"question": question, "answer": placebo.NOT_RUN} for pid in placebo_points(doc)}


def _inside_of(
    path: Path,
    doc: Mapping[str, Any],
    plan: Mapping[str, Any] | None,
    read: Read = summaries.read_json,
) -> dict[str, Any] | None:
    """Each point's filtered control (`_placebo_of`), or None where the candidate's signal keeps no
    filters (or its plan cannot be read): what `why_not_declared` reads as `inside`."""
    if plan is None or placebo.filters_of(plan.get("arm") or {}) is None:
        return None
    return _placebo_of(path, doc, True, filtered=True, read=read)


def sealed_plan(name: str, read: Read = summaries.read_json) -> dict[str, Any]:
    """Result `name`'s plan as it was written, refused where it is missing or was changed."""
    try:
        plan = read(plan_file(name))
    except (OSError, ValueError) as exc:  # the reason names no path: a reader shows it
        raise Refused("its plan cannot be read") from exc
    if not isinstance(plan, dict) or plan.get("kind") != KIND_PLAN or plan.get("sha256") != sealed(plan):
        raise Refused("its plan was changed after it was written")
    return plan


def plan_read(
    name: str, read: Read = summaries.read_json
) -> tuple[dict[str, Any] | None, bool | None, str | None]:
    """(result `name`'s sealed plan, whether its entry waits on a signal, why the plan was refused):
    the plan and the signal read are None where it was."""
    try:
        plan = sealed_plan(name, read)
    except Refused as exc:
        return None, None, str(exc)
    return plan, placebo.is_signal(plan.get("arm") or {}), None


def automations(plan: Mapping[str, Any], read: Read = summaries.read_json) -> dict[str, dict[str, Any]]:
    """Each point of a plan as an automation a person can save, by id: the candidate as the scout wrote
    it, read from its sealed batch, and each setting that automation with its one change
    (`exitgrid.setting`). Refused where the batch is gone or no longer the one the plan was made from.
    `read` opens the batches: a caller reading many plans gives one that opens each once."""
    from . import ideafiles

    try:
        batch = read(ideafiles.from_home(str(plan.get("batch"))))
    except (OSError, ValueError) as exc:
        raise Refused("its scout batch cannot be read") from exc
    if not isinstance(batch, dict) or batch.get("sha256") != plan.get("batch_sha256"):
        raise Refused("its scout batch is not the one it was planned from")
    cid = str((plan.get("candidate") or {}).get("id"))
    if batch.get("kind") == KIND_ADAPTED:
        # A copy: its parent's scout batch is read too, and the copy checked as its named change.
        try:
            scout = read(ideafiles.from_home(str((batch.get("parent") or {}).get("batch"))))
        except (OSError, ValueError) as exc:
            raise Refused("its parent's scout batch cannot be read") from exc
        cand = adapted_candidate(scout, batch, cid)
    else:
        cand = candidate(batch, cid)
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
    inside: Mapping[str, Any] | None = None,
) -> str | None:
    """Why a point cannot be declared, or None when it can: it must pass the design read, not be
    declared already, and, where the candidate enters on a signal, beat a random entry time, and where
    that signal keeps filters, beat one inside them too (`inside`, the filtered control's answers; None
    for a signal without filters). `signal` and `refused` are `plan_read`'s: a plan that cannot be read
    refuses, since nobody can then tell what the entry waits for."""
    point = row.get("id")
    if not row.get("passes"):
        return "only a point that passed the design read can be declared"
    if any(d.get("point") == point for d in doc.get("declared") or []):
        return "this point is declared already"
    if signal is None:
        return refused or "its plan cannot be read"
    got = (beats.get(point) or {}).get("answer")
    if signal and got != placebo.YES:
        return (
            f"a signal entry is declared only once it beats a random entry time (it reads {got or 'not run'})"
        )
    if inside is not None and (within := (inside.get(point) or {}).get("answer")) != placebo.YES:
        return (
            "a signal entry with filters is declared only once it also beats a random entry time inside them"
            f" (it reads {within or 'not run'})"
        )
    return None


# --------------------------------------------------------------------------- results and Declare
#: The files kept beside a result under its name, which the results' glob also matches: each has its
#: own reader (`entries_of`, `_placebo_of`), and a result's name never ends in one (`RESULT_NAME`).
BESIDE = (REASONS_SUFFIX, *(control.suffix for control in placebo.CONTROLS.values()))


def _result_files() -> list[tuple[Path, bool]]:
    """Every file named as a library result on this machine, once: (path, licensed). A file kept beside
    a result (`BESIDE`) is not one."""
    out, seen = [], set()
    for licensed in (True, False):
        folder = paths.library_dir(licensed)
        for path in sorted(folder.glob(f"{PREFIX}*.json")) if folder.exists() else []:
            if path.name.endswith(BESIDE) or path.resolve() in seen:
                continue
            seen.add(path.resolve())
            out.append((path, licensed))
    return out


def _result_at(path: Path, read: Read = summaries.read_json) -> dict[str, Any] | None:
    """The result a file holds, or None where it cannot be read or is not one."""
    try:
        doc = read(path)
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("kind") == KIND_RESULT else None


def _docs() -> list[tuple[Path, dict[str, Any], bool]]:
    """Every library result on this machine, once: (path, document, licensed). An unreadable one is
    skipped, and a file kept beside a result (`BESIDE`) is never opened."""
    return [(p, doc, lic) for p, lic in _result_files() if (doc := _result_at(p)) is not None]


#: What a summary holds (`_summarize`): one that lacks a key is built again.
SUMMARY_KEYS = ("name", "head", "trials_when_written", "window_rule", "unreplayed", "rows", "tried")


def _summarize(path: Path, read: summaries.Inputs) -> dict[str, Any] | None:
    """What one result, its plan, its batch and the files beside it say, all of it JSON's own values:
    the read's fields for it, and per point its row, its net per design session, its kept reasons, its
    placebos, its automation and why it cannot be declared. Nothing here depends on another result or
    on the ledger: `results` works those out each time. None where the file holds no result."""
    doc = _result_at(path, read)
    if doc is None:
        return None
    name, trades = doc.get("name"), doc.get("trades") or {}
    split = (doc.get("window") or {}).get("split", "")
    entries = entries_of(path, doc, read)
    plan, signal, refused = plan_read(str(name), read)
    beats = _placebo_of(path, doc, signal, read=read)
    inside = _inside_of(path, doc, plan, read)
    saved, unsaved = {}, refused
    if plan is not None:
        try:
            saved = automations(plan, read.shared)
        except Refused as exc:
            unsaved = str(exc)
    return {
        "name": name,
        "head": {
            **{k: doc.get(k) for k in ("batch", "symbol", "source", "window", "replayed", "generated_at",
                                       "earlier")},
            "candidate": {k: (doc.get("candidate") or {}).get(k)
                          for k in ("id", "name", "title", "mechanism", "sources", "adapted")},
            "signal": signal,
            "automations_refused": unsaved,
            "declared": [d.get("point") for d in doc.get("declared") or []],
        },
        "trials_when_written": doc.get("library_trials"),
        "window_rule": doc.get("window_rule") or SUGGESTED,
        "unreplayed": "replayed" in doc and doc["replayed"] is None,
        "rows": [
            {"row": r,
             "values": session_values(trades.get(r["id"]) or [], split),
             "entry": entries.get(r["id"]),
             "placebo": beats.get(r["id"]),
             "placebo_filtered": None if inside is None else inside.get(r["id"]),
             "automation": saved.get(r["id"]),
             "why_not": why_not_declared(doc, r, beats, signal, refused, inside)}
            for r in doc.get("rows") or []
        ],
        "tried": [[list(key), alike] for key, alike in _written_points([(path, doc, False)]).items()],
    }  # fmt: skip


def _summaries() -> list[tuple[dict[str, Any], bool]]:
    """Each result's summary, with whether the result is licensed: the kept one while nothing it was
    built from has changed, else built and kept. A summary whose result is gone is removed."""
    files, out, batches, writable = _result_files(), [], {}, True
    for path, licensed in files:
        body = summaries.load(path, SUMMARY_KEYS)
        if body is None:
            read = summaries.Inputs(batches)
            body = _summarize(path, read)
            if body is None:
                continue
            # A folder that refused one write is not asked again this read: each refusal can wait.
            writable = writable and (not read.sure or summaries.save(path, body, read))
        out.append((body, licensed))
    for licensed in (True, False):
        folder = paths.library_dir(licensed)
        summaries.sweep(folder, {path.name for path, _lic in files if path.parent == folder})
    return out


def results() -> dict[str, Any]:
    """Every library result as a person reads it: the candidate, its window and each point's design
    read with its rank and its placebo, never the trades; the library's trial count now; and every
    ranked point, best first. What one result says comes from its summary (`_summaries`); the count, the
    ranks and the ranking are worked out here on every read."""
    kept = _summaries()
    trials = _tried({tuple(key): alike for one, _lic in kept for key, alike in one["tried"]})
    entries = {one["name"]: {p["row"]["id"]: p["entry"] for p in one["rows"]} for one, _lic in kept}
    points = {
        (one["name"], p["row"]["id"]): {
            "trades": p["row"].get("trades", 0),
            "values": p["values"],
            "entry": entries[one["name"]].get(p["row"]["id"]),
            "unreplayed": one["unreplayed"],
            "rule": one["window_rule"],
        }
        for one, _lic in kept
        for p in one["rows"]
    }
    ranked = ranks(points, trials)
    rows = [
        {
            "name": one["name"],
            **one["head"],
            "library_trials": one["trials_when_written"],
            "window_rule": one["window_rule"],
            "licensed": licensed,
            "rows": [
                {**p["row"], **(entries[one["name"]].get(p["row"]["id"]) or {}),
                 "window_rule": one["window_rule"],
                 "rank": ranked[(one["name"], p["row"]["id"])],
                 **{k: p[k] for k in ("placebo", "placebo_filtered", "automation", "why_not")}}
                for p in one["rows"]
            ],
        }
        for one, licensed in kept
    ]  # fmt: skip
    ranking = sorted(
        (
            {"result": k[0], "point": k[1], "dsr": v["dsr"], "window_rule": points[k]["rule"]}
            for k, v in ranked.items()
            if v["dsr"] is not None
        ),
        key=lambda r: r["dsr"],
        reverse=True,
    )
    return {"ok": True, "results": rows, "library_trials": trials, "ranking": ranking}


RESULT_NAME = re.compile(rf"^{PREFIX}\d{{10}}-c[1-9][0-9]*(?:a[1-9][0-9]*)?{RESCREEN}?$")
#: A result's name in parts: its batch's stamp and its candidate's id, a re-screen's mark apart.
RESULT_PARTS = re.compile(rf"^{PREFIX}(\d{{10}})-(c[1-9][0-9]*(?:a[1-9][0-9]*)?){RESCREEN}?$")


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
    """Draft one passing point's register row into its result, once; a second Declare is refused with
    the stored draft. The orchestrator, which asked for it, writes the row into the register; its
    held-out test is a later replay of the sessions from the split."""
    found = named(rid)
    if found is None:
        return {"ok": False, "error": f"no library result {rid!r}"}
    path, doc = found
    row = next((r for r in doc.get("rows") or [] if r.get("id") == point), None)
    if row is None:
        return {"ok": False, "error": f"no point {point!r} in {rid}"}
    if before := next((d for d in doc.get("declared") or [] if d.get("point") == point), None):
        # The stored draft comes back with the refusal, so a register write that failed after this
        # file was written can be made from it (#1772).
        return {"ok": False, "error": "this point is declared already", "row": before.get("row")}
    plan, signal, refused = plan_read(rid)
    inside = _inside_of(path, doc, plan)
    if why := why_not_declared(doc, row, _placebo_of(path, doc, signal), signal, refused, inside):
        return {"ok": False, "error": why}
    from . import ideafiles

    draft = declaration(doc, row, result_path=ideafiles.home_path(path))
    doc.setdefault("declared", []).append({"point": point, "at": now, "row": draft})
    jsonio.write_json_atomic(path, doc)
    return {"ok": True, "id": rid, "point": point, "declared_at": now, "row": draft}
