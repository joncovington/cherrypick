"""The read surface the console bridges (`python -m cherrypick.backtest read ...`). Read-only.

Everything here is derived from licensed data and goes only to the operator's own console on this
machine (127.0.0.1); nothing is published. The console hides the page unless the orchestrator's
`features.backtest` is true, and its server routes refuse on their own, so this verb is never the
gate: it answers whoever asks on this machine, as every other read verb does.

`overview` -> {ok, license, windows, stores, inventory, runs, trials}
`run --id X [--capital N]` -> {ok, report, cards} (the run's own report, as written, and its cards:
cards.py, each arm on its own peak session risk unless one capital is chosen for all)
`stores` -> {ok, dir, files} (where the declared vendor stores live; the research queue's check)
`summaries --ids A,B` -> {ok, runs, missing} (each run's arms in brief, for the studies tiles: the
report's own mean, sessions and trades per arm, and the running net thinned to SUMMARY_POINTS)
`portfolio-sources` -> {ok, sources, unreadable} (the Builder runs and study results Compare's portfolio
tab can hold beside paper arms: id, kind, label, path, arms, window, licensed)
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

from cherrypick.core import clock
from cherrypick.core.db import connect_ro

from . import licensing, paths, results, store

RUNS_LISTED = 50
#: Points on a tile's running-net line: enough for its shape, small enough for every tile at once.
SUMMARY_POINTS = 48
#: Runs one `summaries` read answers for: a board's worth of studies.
SUMMARY_RUNS = 80
RUN_ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{6}$")


def _ro(path: Path) -> sqlite3.Connection:
    conn = connect_ro(path, row_factory=None)
    conn.row_factory = sqlite3.Row
    return conn


def _stores(settings: dict) -> list[dict]:
    d = paths.vendor_dir(settings)
    out = []
    for f in sorted(d.glob("*-*s.db")) if d.exists() else []:
        symbol, cadence = f.stem.rsplit("-", 1)
        conn = _ro(f)
        try:
            rows = conn.execute(
                "SELECT trade_date, status, reason FROM vendor_sessions WHERE symbol = ?", (symbol,)
            ).fetchall()
        finally:
            conn.close()
        complete = sorted(r["trade_date"] for r in rows if r["status"] == store.COMPLETE)
        refused = [r for r in rows if r["status"] != store.COMPLETE]
        out.append(
            {
                "symbol": symbol,
                "cadence": int(cadence.rstrip("s")),
                "file": f.name,
                "complete": len(complete),
                "span": [complete[0], complete[-1]] if complete else None,
                "refused": len(refused),
                "refused_reasons": dict(Counter(r["reason"] or "unknown" for r in refused)),
            }
        )
    return out


def _runs() -> tuple[list[dict], dict]:
    if not paths.results_db().exists():
        return [], {}
    conn = results.connect()
    try:
        runs = [
            {
                "run_id": r["run_id"],
                "created_at": r["created_at"],
                "module": r["module"],
                "window": r["window_name"],
                "arms": json.loads(r["arms"]),
                "span": [r["start"], r["end"]],
                "cadence": r["cadence"],
                "sessions": r["sessions"],
                "refused": len(json.loads(r["refused"] or "{}")),
            }
            for r in conn.execute("SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (RUNS_LISTED,))
        ]
        trials = {r[0]: r[1] for r in conn.execute("SELECT module, COUNT(*) FROM trials GROUP BY module")}
    finally:
        conn.close()
    return runs, trials


def _additions() -> dict:
    from . import fullsetadd

    try:
        return fullsetadd.load()
    except (OSError, ValueError):
        return {}


def store_freshness(settings: dict, inventory: dict | None = None, additions: dict | None = None) -> dict:
    """How far each refreshed store has been answered against the latest closed session
    (`stores.freshness`), from the inventory as last counted: it never counts a store."""
    from . import stores

    additions = _additions() if additions is None else additions
    inv = (
        inventory if inventory is not None else stores.inventory(settings, recount=False, additions=additions)
    )
    through = stores.latest_closed(clock.now_et())
    return {
        "through": through,
        "stores": stores.freshness(inv["stores"], through=through, additions=additions),
    }


def _stores_inventory(settings: dict) -> dict:
    from . import stores

    try:
        # Never counts: the bridge's 30 s cannot hold a cold count (`stores.inventory`).
        additions = _additions()
        inv = stores.inventory(settings, recount=False, additions=additions)
        try:
            fresh = store_freshness(settings, inv, additions)
        except Exception as exc:  # noqa: BLE001 -- freshness never takes the store list with it
            fresh = {"error": str(exc)}
        return {**inv, "freshness": fresh}
    except Exception as exc:  # noqa: BLE001 -- the inventory never breaks the overview
        return {"error": str(exc), "stores": [], "undeclared": []}


def overview(settings: dict) -> dict:
    runs, trials = _runs()
    return {
        "ok": True,
        "license": licensing.status(settings),
        "windows": settings["windows"],
        "stores": _stores(settings),
        # Every vendor store against the declared registry (stores.py): counts only, and any undeclared file.
        "inventory": _stores_inventory(settings),
        "runs": runs,
        "trials": trials,
    }


def store_locations(settings: dict) -> dict:
    """Where every declared vendor store lives (`stores.STORES` in `paths.vendor_dir`): names and the
    directory only, no file is opened."""
    from . import stores

    return {"ok": True, "dir": str(paths.vendor_dir(settings)), "files": [e["file"] for e in stores.STORES]}


def run_report(
    run_id: str,
    capital: float | None = None,
    risk_pct: float | None = None,
    risk_unit: str = "max_loss",
    dd_pct: float | None = None,
) -> dict:
    path = paths.results_dir() / "runs" / f"{run_id}.json"
    if not run_id.replace("-", "").isalnum() or not path.exists():
        return {"ok": False, "error": f"no run {run_id!r}"}
    report = without_old_marks(json.loads(path.read_text(encoding="utf-8")))
    return {
        "ok": True,
        "report": report,
        "cards": _cards(run_id, report, capital, risk_pct, risk_unit, dd_pct),
    }


#: What a run written while the vendor's data was checked against the recorder still carries: its
#: mark that history had not unlocked. Nothing locks history now, so a reader never shows it.
OLD_MARKS = ("provisional", "provisional_note", "unvalidated_holdout")


def without_old_marks(report: dict) -> dict:
    """A stored run report as it reads now: the old validation marks left out, the rest as written."""
    return {k: v for k, v in report.items() if k not in OLD_MARKS}


def thin(values: list[float], points: int = SUMMARY_POINTS) -> list[float]:
    """`values` at `points` evenly spaced places, the first and last always kept; all of them when
    there are no more than `points`. For a sparkline's shape only: no figure is read from it."""
    if len(values) <= points:
        return list(values)
    last = len(values) - 1
    return [values[round(i * last / (points - 1))] for i in range(points)]


def run_summaries(run_ids: list[str]) -> dict:
    """Each run's arms in brief, for the studies board's tiles: the mean net a session, sessions and
    trades as the run's own report states them (never recomputed), and the running net over its
    sessions from `session_results`, thinned to SUMMARY_POINTS. An id that is not a run id or has no
    report is listed in `missing`; one read answers for at most SUMMARY_RUNS ids."""
    wanted = list(dict.fromkeys(i for i in run_ids if i))[:SUMMARY_RUNS]
    reports: dict[str, dict] = {}
    missing: list[str] = []
    for rid in wanted:
        path = paths.results_dir() / "runs" / f"{rid}.json"
        if not RUN_ID.match(rid) or not path.exists():
            missing.append(rid)
            continue
        try:
            reports[rid] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            missing.append(rid)
    cums: dict[str, dict[str, list[float]]] = {rid: {} for rid in reports}
    if reports and paths.results_db().exists():
        conn = _ro(paths.results_db())
        try:
            marks = ",".join("?" * len(reports))
            for r in conn.execute(
                f"SELECT run_id, arm, net FROM session_results WHERE run_id IN ({marks}) "
                "ORDER BY run_id, arm, session",
                list(reports),
            ):
                line = cums[r["run_id"]].setdefault(r["arm"], [])
                line.append((line[-1] if line else 0.0) + (r["net"] or 0.0))
        finally:
            conn.close()
    runs = {}
    for rid, report in reports.items():
        arms = {}
        for arm, entry in (report.get("arms") or {}).items():
            summary = (entry or {}).get("summary") or {}
            arms[arm] = {
                "mean": summary.get("mean"),
                "sessions": summary.get("sessions"),
                "trades": (entry or {}).get("trades"),
                "path": [round(v, 2) for v in thin(cums[rid].get(arm, []))],
            }
        runs[rid] = {
            "module": report.get("module"),
            "window": report.get("window"),
            "span": report.get("span"),
            "arms": arms,
        }
    return {"ok": True, "runs": runs, "missing": missing}


def run_trades(run_id: str, arm: str) -> dict:
    """One arm's trade log from a run (cards.trades_for_run): every trade with its own exit reason."""
    from . import cards, runner

    path = paths.results_dir() / "runs" / f"{run_id}.json"
    if not run_id.replace("-", "").isalnum() or not path.exists():
        return {"ok": False, "error": f"no run {run_id!r}"}
    report = json.loads(path.read_text(encoding="utf-8"))
    if arm not in (report.get("arms") or {}):
        return {"ok": False, "error": f"run {run_id} has no arm {arm!r}"}
    mod = runner.MODULES[report.get("module") or runner.MODULE]
    return {"ok": True, "run_id": run_id, "arm": arm, "trades": cards.trades_for_run(run_id, mod.schema, arm)}


def _cards(
    run_id: str,
    report: dict,
    capital: float | None,
    risk_pct: float | None = None,
    risk_unit: str = "max_loss",
    dd_pct: float | None = None,
) -> dict:
    """The run's cards (cards.py). A failure here is the cards' own error, never the report's."""
    from . import cards, runner

    try:
        mod = runner.MODULES[report.get("module") or runner.MODULE]
        arms = list(report.get("arms") or {})
        pct = cards.DEFAULT_RISK_PCT if risk_pct is None else risk_pct
        dd = cards.DEFAULT_DD_PCT if dd_pct is None else dd_pct
        out = {"ok": True, **cards.for_run(run_id, mod.schema, arms, capital, pct, risk_unit, dd)}
        strips = cards.arm_settings(_arm_specs(report, mod.name))
        for arm, c in (out.get("arms") or {}).items():
            c["settings"] = strips.get(arm, {"recorded": False})
        return out
    except Exception as exc:  # noqa: BLE001 -- the report still reads without its cards
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _arm_specs(report: dict, module: str) -> dict[str, dict | None]:
    """Each arm's spec: the report's own (runs from 2026-11-01), else the trial row its hash
    recorded (a design run records one), else None."""
    specs: dict[str, dict | None] = {}
    wanted: dict[str, str] = {}
    for arm, entry in (report.get("arms") or {}).items():
        spec = (entry or {}).get("spec")
        specs[arm] = spec if isinstance(spec, dict) else None
        if specs[arm] is None and (entry or {}).get("spec_hash"):
            wanted[arm] = entry["spec_hash"]
    if wanted:
        conn = results.connect()
        try:
            for arm, h in wanted.items():
                row = conn.execute(
                    "SELECT spec FROM trials WHERE module = ? AND spec_hash = ?", (module, h)
                ).fetchone()
                specs[arm] = json.loads(row[0]) if row else None
        finally:
            conn.close()
    return specs


# --- signal studies (signalstudy.py) ----------------------------------------------------------------

SIGNAL_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def _signal_files() -> list[tuple[Path, bool]]:
    out = []
    for licensed in (False, True):
        d = paths.signals_dir(licensed)
        if d.is_dir():
            out.extend((p, licensed) for p in sorted(d.glob("*.json")))
    return out


def signal_studies() -> dict:
    """Every signal study's result in brief, newest first: name, symbol, source, signal kind, span,
    firings and whether it is licensed. A file that does not parse is listed in `unreadable`."""
    rows, unreadable = [], []
    for p, licensed in _signal_files():
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
            req = doc["request"]
            rows.append(
                {
                    "name": doc["name"],
                    "symbol": req["symbol"],
                    "source": req["source"],
                    "kind": req["signal"]["kind"],
                    "bar_minutes": req.get("bar_minutes"),
                    "first": doc["bars"]["first"],
                    "last": doc["bars"]["last"],
                    "firings": doc["firings_n"],
                    "licensed": licensed,
                    "generated_at": doc.get("generated_at"),
                }
            )
        except (OSError, ValueError, KeyError, TypeError):
            unreadable.append(p.name)
    rows.sort(key=lambda r: r.get("generated_at") or "", reverse=True)
    return {"ok": True, "studies": rows, "unreadable": unreadable}


#: An automation's name, as the automations module allows it (`drafts.NAME`).
AUTOMATION_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,47}$")
#: The result file of a backtest the Builder queued: `builder-<automation>-<YYMMDDHHMM>.json`.
BUILDER_RUN = "builder-{name}-"


def _builder_docs(name: str) -> tuple[list[tuple[dict, bool]], list[str]]:
    """Every Builder result for automation `name`, oldest first, each with whether it is licensed (it
    says so, or it lives in the licensed folder), and the file names that did not parse."""
    pattern = re.compile(re.escape(BUILDER_RUN.format(name=name)) + r"\d{10}\.json$")
    docs, unreadable = [], []
    for licensed in (False, True):
        d = paths.automations_dir(licensed)
        if not d.is_dir():
            continue
        for p in sorted(d.glob("builder-*.json")):
            if not pattern.fullmatch(p.name):
                continue
            try:
                doc = json.loads(p.read_text(encoding="utf-8"))
                if not isinstance(doc, dict) or not isinstance(doc.get("name"), str):
                    raise ValueError("not a result")
                docs.append((doc, bool(doc.get("licensed", licensed)) or licensed))
            except (OSError, ValueError, TypeError):
                unreadable.append(p.name)
    docs.sort(key=lambda dl: str(dl[0].get("generated_at") or ""))
    return docs, unreadable


def automation_runs(name: str) -> dict:
    """The Builder page's explore-runs list: every result of a backtest the Builder queued for
    automation `name`, newest first, each in brief (its source and span, each arm's sessions, trades
    and net as the run wrote them), its net curve thinned for a sparkline and what it changed from the
    run before, with whether it is licensed. No trades are listed. A file that does not parse is
    listed in `unreadable`."""
    from . import automationcards

    if not AUTOMATION_NAME.match(name or ""):
        return {"ok": False, "error": "name must be an automation's name"}
    docs, unreadable = _builder_docs(name)
    runs = []
    for i, (doc, licensed) in enumerate(docs):
        try:
            runs.append(
                {
                    "run": doc["name"],
                    "symbol": doc["symbol"],
                    "source": doc["source"],
                    "licensed": licensed,
                    "cadence": doc.get("cadence"),
                    "sessions": doc.get("sessions"),
                    "session_count": doc.get("session_count"),
                    "summary": doc.get("summary") or {},
                    "still_open": doc.get("still_open"),
                    "generated_at": doc.get("generated_at"),
                    **automationcards.brief(doc, name, docs[i - 1][0] if i else None),
                }
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            unreadable.append(f"{doc.get('name')}.json")
    runs.reverse()
    return {"ok": True, "name": name, "runs": runs, "unreadable": unreadable}


def _placebo_doc(run: str, licensed: bool, *, filtered: bool = False) -> dict | None:
    """Run `run`'s random-entry placebo file beside its result (with `filtered`, its filtered control's),
    or None while it is not written."""
    from . import placebo

    try:
        path = placebo.file_for(paths.automations_dir(licensed) / f"{run}.json", filtered=filtered)
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def automation_run(name: str, run: str) -> dict:
    """One Builder result's whole run card (`automationcards.card`), with whether it is licensed."""
    from . import automationcards

    if not AUTOMATION_NAME.match(name or ""):
        return {"ok": False, "error": "name must be an automation's name"}
    docs, _unreadable = _builder_docs(name)
    for i, (doc, licensed) in enumerate(docs):
        if doc.get("name") == run:
            try:
                out = automationcards.card(
                    doc,
                    name,
                    docs[i - 1][0] if i else None,
                    _placebo_doc(run, licensed),
                    _placebo_doc(run, licensed, filtered=True),
                )
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                return {"ok": False, "error": f"the result could not be read: {exc}"}
            return {"ok": True, "licensed": licensed, **out}
    return {"ok": False, "error": f"no Builder run {run!r} for {name}"}


def automation_reference(name: str, run: str) -> dict:
    """Automation `name`'s backtest reference from its Builder run `run` (`automationref.reference`):
    the usual range of a trade's net, the entry rate, the exit mix, the band of running-net paths and
    the computed sample, with whether the run is licensed."""
    from . import automationref

    if not AUTOMATION_NAME.match(name or ""):
        return {"ok": False, "error": "name must be an automation's name"}
    docs, _unreadable = _builder_docs(name)
    for doc, licensed in docs:
        if doc.get("name") == run:
            try:
                out = automationref.reference(doc, name)
            except (KeyError, TypeError, ValueError, AttributeError, ZeroDivisionError) as exc:
                return {"ok": False, "error": f"the result could not be read: {exc}"}
            return {"ok": True, "licensed": licensed, **out}
    return {"ok": False, "error": f"no Builder run {run!r} for {name}"}


def automation_reading(name: str, run: str, declared: int | None = None) -> dict:
    """Automation `name`'s paper record set against its pinned Builder run `run`
    (`automationref.reading`): each trade's place in the run's usual range, the running net in its band,
    the sample (`declared`, the forward rule's `min_obs`, else computed) and the entry rates."""
    from . import automationref

    if not AUTOMATION_NAME.match(name or ""):
        return {"ok": False, "error": "name must be an automation's name"}
    docs, _unreadable = _builder_docs(name)
    for doc, licensed in docs:
        if doc.get("name") == run:
            paper, entries = automationref.paper_record(automationref.paper_db_path(), name)
            try:
                out = automationref.reading(doc, name, paper, entries, declared=declared)
            except (KeyError, TypeError, ValueError, AttributeError, ZeroDivisionError) as exc:
                return {"ok": False, "error": f"the result could not be read: {exc}"}
            return {"ok": True, "licensed": licensed, "run": run, "automation": name, **out}
    return {"ok": False, "error": f"no Builder run {run!r} for {name}"}


def automation_readings(pairs: str) -> dict:
    """Every pinned automation's reading in one read, for the automations' vs-backtest tab.

    `pairs` is `name=run` or `name=run:declared`, comma-separated, each run one of that automation's own
    Builder runs. Each answer is `automation_reading`'s, cut to what a row shows: the state, whether the
    run is licensed, paper's trades, place counts, mean and entry rate, the sample, and the run's mean,
    entry rate and trades, each side with its floor-close count and mean without them. A pair that
    cannot be read carries its own `error`; the others still read."""
    out: dict[str, dict] = {}
    for pair in [p for p in (pairs or "").split(",") if p]:
        name, _, rest = pair.partition("=")
        run, _, declared = rest.partition(":")
        if not AUTOMATION_NAME.match(name) or not run.startswith(f"builder-{name}-"):
            return {"ok": False, "error": f"not an automation and its own run: {pair!r}"}
        if declared and not declared.isdigit():
            return {"ok": False, "error": f"a declared sample is a whole number: {pair!r}"}
        r = automation_reading(name, run, int(declared) if declared else None)
        if not r.get("ok"):
            out[name] = {"ok": False, "run": run, "error": r.get("error")}
            continue
        ref, paper = r.get("reference") or {}, r.get("paper") or {}
        out[name] = {
            "ok": True,
            "run": run,
            "licensed": r.get("licensed"),
            "state": r.get("state"),
            "paper": {
                "trades": paper.get("trades"),
                "counts": paper.get("counts"),
                "net": paper.get("net"),
                "mean": paper.get("mean"),
                "floor_settled": paper.get("floor_settled"),
                "mean_priced": paper.get("mean_priced"),
                "entry_rate": (paper.get("entry") or {}).get("rate"),
            },
            "sample": r.get("sample"),
            "reference": {
                "trades": ref.get("trades"),
                "mean": ref.get("mean"),
                "floor_settled": ref.get("floor_settled"),
                "mean_priced": ref.get("mean_priced"),
                "entry_rate": ref.get("entry_rate"),
                "min_trades": ref.get("min_trades"),
            },
        }
    return {"ok": True, "readings": out}


def group_budget(pairs: str) -> dict:
    """A group's budget from its members' pinned Builder runs (`groupbudget.read`). `pairs` is
    `automation=run,automation=run`: each run must be one of that automation's own Builder results, made
    at its saved size."""
    from . import automationcards, groupbudget

    members = []
    for pair in [p for p in (pairs or "").split(",") if p]:
        name, _, run = pair.partition("=")
        if not AUTOMATION_NAME.match(name) or not run.startswith(f"builder-{name}-"):
            return {"ok": False, "error": f"not an automation and its own run: {pair!r}"}
        docs, _unreadable = _builder_docs(name)
        found = next(((d, lic) for d, lic in docs if d.get("name") == run), None)
        if found is None:
            return {"ok": False, "error": f"no Builder run {run!r} for {name}"}
        doc, licensed = found
        if automationcards.sizing_of(doc) == automationcards.ONE_CONTRACT:
            return {
                "ok": False,
                "error": f"{run} was made at one contract: a budget reads a run at the saved size",
            }
        trades = [t for t in doc.get("trades") or [] if isinstance(t, dict) and t.get("arm") == name]
        members.append(
            {"name": name, "run": run, "trades": trades, "span": doc.get("sessions"), "licensed": licensed}
        )
    try:
        return groupbudget.read(members)
    except (KeyError, TypeError, ValueError) as exc:
        return {"ok": False, "error": f"the runs could not be read: {exc}"}


def signal_study(name: str) -> dict:
    """One signal study's whole result, or a refusal naming why."""
    if not SIGNAL_NAME.match(name or ""):
        return {"ok": False, "error": f"not a study name: {name!r}"}
    for p, _ in _signal_files():
        if p.stem == name:
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                return {"ok": False, "error": f"unreadable: {exc}"}
    return {"ok": False, "error": f"no signal study named {name}"}


#: A portfolio source's id: its path under the backtest data folder, without `.json`.
SOURCE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]*(/[a-z0-9][a-z0-9._-]*){1,3}$")


def _engine_arms(doc: dict) -> list[str]:
    """The arms of a result whose trades are engine trade records (a net, a session), by name."""
    arms = doc.get("arms")
    if isinstance(doc.get("trades"), list):
        names = {t.get("arm") for t in doc["trades"] if isinstance(t, dict) and "net" in t}
        if isinstance(arms, dict):
            names |= set(arms)
        return sorted(n for n in names if isinstance(n, str))
    if isinstance(arms, dict):
        return sorted(
            n
            for n, v in arms.items()
            if isinstance(v, dict)
            and isinstance(v.get("trades"), list)
            and v["trades"]
            and isinstance(v["trades"][0], dict)
            and "net" in v["trades"][0]
            and ("session" in v["trades"][0] or "exit_session" in v["trades"][0])
        )
    return []


def _source_files() -> list[tuple[str, Path, bool]]:
    """(kind, path, licensed) for every file a portfolio reading may name: each Builder run, and each
    item's study result (`research/<item>/study*.json`; reproduction copies are left out). A file under
    `results/` is derived from licensed data, so it is licensed whatever it says."""
    out: list[tuple[str, Path, bool]] = []
    for licensed in (False, True):
        d = paths.automations_dir(licensed)
        if d.is_dir():
            out += [("builder", p, licensed) for p in sorted(d.glob("builder-*.json"))]
    research = paths.results_dir() / "research"
    if research.is_dir():
        out += [("study", p, True) for p in sorted(research.glob("*/study*.json"))]
    return out


def portfolio_sources() -> dict:
    """The backtest results Compare's portfolio tab can hold beside paper arms: each Builder run and
    each study result whose arms carry engine trade records, with its id (its path under the backtest
    data folder), arms, window and whether it is licensed. `path` is for the caller to hand
    `cherrypick.core.portfolio` and only ever names a listed file. A file that does not parse is
    named in `unreadable`; a study whose trades are another shape is left out."""
    root = paths.data_dir()
    sources, unreadable = [], []
    for kind, p, licensed in _source_files():
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            unreadable.append(p.name)
            continue
        if not isinstance(doc, dict):
            continue
        arms = _engine_arms(doc)
        if not arms:
            continue
        try:
            sid = p.relative_to(root).with_suffix("").as_posix()
        except ValueError:
            continue
        if not SOURCE_ID.match(sid):
            continue
        window = doc.get("sessions") if kind == "builder" else doc.get("window")
        item = doc.get("item")
        sources.append(
            {
                "id": sid,
                "kind": kind,
                "label": doc.get("name") if kind == "builder" else (f"item {item} {p.stem}" if item else sid),
                "path": str(p),
                "arms": arms,
                "window": window if isinstance(window, list) and len(window) == 2 else None,
                "licensed": licensed or bool(doc.get("licensed")) or bool(doc.get("licence")),
                "generated_at": doc.get("generated_at") or None,
            }
        )
    return {"ok": True, "sources": sources, "unreadable": unreadable}
