"""A study's chain, declared in its own script and queued in one go (`queue-chain`, #1070).

A study used to be queued row by row by hand: the order, every `--after` link, the script path, each
output path, and an empty requests file made first so a fetch row would be accepted before the plan
row that writes it had run. A study script now declares its chain as a module-level literal:

    CHAIN = (
        {"step": "plan", "kind": "script", "args": ["plan"], "output": "{results}/path_requests.json"},
        {"step": "fetch-chains", "kind": "fetch-chain-paths",
         "task_args": {"requests": "{results}/path_requests.json"}},
        {"step": "study", "kind": "script", "args": ["study"], "output": "{results}/results.json"},
    )

and `queue-chain --script <path>` queues every step in order, each `--after` the one before (the first
after `--after` when given). It is read by parsing the file, never by importing it, as the correction
log is (`studyversion`). In any string, `{results}` is the study's own result folder under the
backtest data directory (`$BACKTEST_DATA_DIR`, else the home's `data/backtest`, then
`results/research/<study>`), `{home}` the suite's home, and `{last_session}` the last trading day
before the ET date the chain is queued (a fetch that runs through the last finished session).

- A `script` step's task is the script itself with the step's `args`; any other kind takes the step's
  `task_args`, checked by the queue's allow-list like any row (`researchqueue.add`).
- A fetch whose requests or plan file is an earlier step's declared `output` gets an empty placeholder
  (`{"requests": []}` or `{"sessions": {}}`) so it can be queued; that earlier step overwrites it
  before the fetch can start, and a failed earlier step holds the fetch.
- A fetch step may declare `"repeat": N` (1 to `MAX_REPEAT`): it is unrolled into N rows (`step`,
  `step-2`, ...), each after the one before, so a later pass retries what an earlier one could
  not get, and a pass with nothing left to do is done. A plan that must plan again from what was
  fetched declares its second plan and fetch steps explicitly.
- A step may declare `"once": true`: a setup step (the full set's probe) that `queue-chain` queues and the
  nightly refresh (`fullsetrefresh`) leaves out. No later step should read its `output`.
- A forward-only study, whose rows arrive after its declaration, may declare `REREAD_DAYS = N` beside its
  CHAIN (1 to `MAX_REREAD_DAYS`): once it has been read, the auto-queue job (`studyautoqueue`) queues
  the chain again N days after its last row finished, while its newest result says only `no verdict`.
- Every step is checked before any row is added: one live row per name, and each kind's arguments. A
  chain is queued whole or not at all.

The study name is the script's `itemNN` (from `..._itemNN.py`) unless `--study` names it.
"""

from __future__ import annotations

import ast
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from cherrypick.core import calendar as _cal
from cherrypick.core import clock as _clock
from cherrypick.core import home as _home

from . import researchqueue as rq

STEP_KEYS = frozenset({"step", "kind", "args", "task_args", "output", "priority", "repeat", "once"})
#: The most passes a repeated fetch unrolls to.
MAX_REPEAT = 10
#: The longest a forward-only study may wait between reads (`REREAD_DAYS`).
MAX_REREAD_DAYS = 90


def step_names(step: str, repeat: int = 1) -> list[str]:
    """A step's row names: itself, then `-2`, `-3`, ... for each further pass of a repeated fetch."""
    return [step] + [f"{step}-{i}" for i in range(2, repeat + 1)]


ITEM = re.compile(r"_item(\d+)\.py$")
#: The empty file a fetch accepts, by the argument naming its input.
PLACEHOLDERS = {"requests": {"requests": []}, "plan": {"sessions": {}}}


class BadChain(ValueError):
    """A CHAIN that is not a literal tuple of well-formed steps."""


def read_chain(script: Path, name: str = "CHAIN", subs: dict[str, str] | None = None) -> list[dict]:
    """The script's CHAIN (or the literal `name`, a template such as the full set's `ADD_CHAIN`, with
    `subs` filled in before it is checked), checked; empty when it declares none."""
    tree = ast.parse(Path(script).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            try:
                chain = ast.literal_eval(node.value)
            except ValueError as exc:
                raise BadChain(f"{Path(script).name}: {name} must be a literal") from exc
            return check(_fill(chain, subs) if subs else chain, Path(script).name)
    return []


def read_reread(script: Path) -> int | None:
    """The script's `REREAD_DAYS`, a whole number of days from 1 to `MAX_REREAD_DAYS`, or None when it
    declares none. Read by parsing, as the CHAIN is; any other value is a `BadChain`."""
    tree = ast.parse(Path(script).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "REREAD_DAYS" for t in node.targets
        ):
            try:
                days = ast.literal_eval(node.value)
            except ValueError as exc:
                raise BadChain(f"{Path(script).name}: REREAD_DAYS must be a literal") from exc
            if type(days) is not int or not 1 <= days <= MAX_REREAD_DAYS:
                raise BadChain(f"{Path(script).name}: REREAD_DAYS is a whole number, 1 to {MAX_REREAD_DAYS}")
            return days
    return None


#: A `SAMPLE`'s keys, and the units it may count.
SAMPLE_KEYS = frozenset({"module", "schema", "arm", "since", "needed", "unit"})
SAMPLE_UNITS = ("cycles", "sessions")
#: The largest sample a script may declare.
MAX_SAMPLE = 1000
_ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}$")


def read_sample(script: Path) -> dict | None:
    """The script's `SAMPLE`, or None when it declares none: the paper sample a study with no CHAIN
    waits for before its script is run by hand, counted on the board (`forwardcheck.sample_count`)
    and never judged. `module`, `schema` (a `core.ledgers` reader) and `arm` name the closed paper
    trades, `since` the first session counted, `needed` the count declared, and `unit` what one
    session of them is called. Read by parsing; anything else is a `BadChain`."""
    tree = ast.parse(Path(script).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "SAMPLE" for t in node.targets
        ):
            name = Path(script).name
            try:
                s = ast.literal_eval(node.value)
            except ValueError as exc:
                raise BadChain(f"{name}: SAMPLE must be a literal") from exc
            if not isinstance(s, dict) or set(s) != SAMPLE_KEYS:
                raise BadChain(f"{name}: SAMPLE has exactly {', '.join(sorted(SAMPLE_KEYS))}")
            if not all(isinstance(s[k], str) and s[k] for k in ("module", "schema", "arm", "since")):
                raise BadChain(f"{name}: SAMPLE's module, schema, arm and since are non-empty text")
            if not _ISO_DAY.match(s["since"]):
                raise BadChain(f"{name}: SAMPLE's since is a day, YYYY-MM-DD")
            if type(s["needed"]) is not int or not 1 <= s["needed"] <= MAX_SAMPLE:
                raise BadChain(f"{name}: SAMPLE's needed is a whole number, 1 to {MAX_SAMPLE}")
            if s["unit"] not in SAMPLE_UNITS:
                raise BadChain(f"{name}: SAMPLE's unit is one of {', '.join(SAMPLE_UNITS)}")
            return s
    return None


def check(chain, name: str = "CHAIN") -> list[dict]:
    if not isinstance(chain, (tuple, list)) or not chain:
        raise BadChain(f"{name}: CHAIN must be a non-empty tuple of steps")
    seen = set()
    for i, s in enumerate(chain):
        if not isinstance(s, dict) or not {"step", "kind"} <= set(s) or set(s) - STEP_KEYS:
            raise BadChain(
                f"{name}: step {i + 1} needs step and kind, and only {', '.join(sorted(STEP_KEYS))}"
            )
        if not isinstance(s["step"], str) or not rq.SLUG.match(s["step"]):
            raise BadChain(f"{name}: step {s['step']!r} must be a lowercase slug, as the queue's names are")
        repeat = s.get("repeat", 1)
        if "repeat" in s:
            if s["kind"] == "script":
                raise BadChain(
                    f"{name}: step {s['step']!r}: only a fetch repeats (a re-run retries what it missed)"
                )
            if type(repeat) is not int or not 1 <= repeat <= MAX_REPEAT:
                raise BadChain(f"{name}: step {s['step']!r}: repeat is a whole number, 1 to {MAX_REPEAT}")
        if "once" in s and type(s["once"]) is not bool:
            raise BadChain(f"{name}: step {s['step']!r}: once is true or false")
        for n in step_names(s["step"], repeat):
            if n in seen:
                raise BadChain(f"{name}: step {n!r} appears twice")
            seen.add(n)
        if s["kind"] == "script" and "task_args" in s:
            raise BadChain(f"{name}: step {s['step']!r} is a script: its task is the script, with args")
        if s["kind"] != "script" and "args" in s:
            raise BadChain(f"{name}: step {s['step']!r} is a {s['kind']}: it takes task_args, not args")
    return [dict(s) for s in chain]


def study_of(script: Path, study: str | None = None) -> str:
    if study:
        return study
    m = ITEM.search(Path(script).name)
    if not m:
        raise BadChain(f"{Path(script).name}: no _itemNN in the name; pass --study")
    return f"item{m.group(1)}"


def results_for(study: str) -> Path:
    """The study's result folder, as the backtest package places it (`paths.results_dir`)."""
    return _home.data_dir("backtest", env="BACKTEST_DATA_DIR") / "results" / "research" / study


def _fill(value: Any, subs: dict[str, str]) -> Any:
    if isinstance(value, str):
        for k, v in subs.items():
            value = value.replace("{" + k + "}", v)
        return value
    if isinstance(value, (list, tuple)):
        return [_fill(v, subs) for v in value]
    if isinstance(value, dict):
        return {k: _fill(v, subs) for k, v in value.items()}
    return value


def previous_session(today: date | None = None) -> str:
    """The last finished session: the trading day before `today` (the ET date now, unless given). The
    one source of the chain's `{last_session}` and of the night a refresh runs through."""
    return _cal.previous_trading_day(today or _clock.now_et().date()).isoformat()


def plan_rows(
    chain: list[dict],
    study: str,
    script_rel: str,
    results: Path,
    after: str | None = None,
    last_session: str | None = None,
) -> list[dict]:
    """The rows a chain queues, in order: each one's study, step, kind, task args, output and after.
    `last_session` fills `{last_session}` (the trading day before today ET, unless a caller fixes it)."""
    if last_session is None:
        last_session = previous_session()
    subs = {"results": results.as_posix(), "home": _home.home().as_posix(), "last_session": last_session}
    rows, prev = [], after
    for s in chain:
        s = _fill(s, subs)
        if s["kind"] == "script":
            task = {"path": script_rel, "args": list(s.get("args", []))}
        else:
            task = dict(s.get("task_args") or {})
        # A repeated fetch is unrolled into one row a pass, each after the one before: a later pass
        # retries what an earlier one could not get (a refusal), and finds nothing to do (done) when
        # the first got it all.
        for name in step_names(s["step"], s.get("repeat", 1)):
            rows.append(
                {
                    "study": study,
                    "step": name,
                    "kind": s["kind"],
                    "args": dict(task),
                    "output": s.get("output"),
                    "after": prev,
                    "priority": int(s.get("priority", 0)),
                }
            )
            prev = f"{study}/{name}"
    return rows


def placeholders(rows: list[dict]) -> list[tuple[Path, dict]]:
    """The input files a fetch row names that an EARLIER row of the chain declares as its output and
    that do not exist yet: each once (a sample fetch and the full fetch name the same file), with the
    empty content the fetch accepts."""
    out, outputs, seen = [], set(), set()
    for r in rows:
        for key, empty in PLACEHOLDERS.items():
            f = r["args"].get(key) if r["kind"] != "script" else None
            if isinstance(f, str) and Path(f).as_posix() in outputs and not Path(f).exists():
                if Path(f).as_posix() not in seen:
                    seen.add(Path(f).as_posix())
                    out.append((Path(f), empty))
        if r.get("output"):
            outputs.add(Path(r["output"]).as_posix())
    return out


def queue_chain(
    script_rel: str,
    *,
    study: str | None = None,
    after: str | None = None,
    dry_run: bool = False,
    path: Path | None = None,
    root: Path | None = None,
    tracked=None,
    stores=None,
    results: Path | None = None,
) -> dict:
    """Queue a script's CHAIN whole: every step checked first, then each row added in order."""
    root = root or rq.repo_root()
    script = (root / script_rel).resolve()
    chain = read_chain(script)
    if not chain:
        raise BadChain(f"{script_rel} declares no CHAIN")
    study = study_of(script, study)
    rows = plan_rows(chain, study, script_rel, results or results_for(study), after)
    return queue_rows(rows, study, dry_run=dry_run, path=path, root=root, tracked=tracked, stores=stores)


def queue_rows(
    rows: list[dict],
    study: str,
    *,
    dry_run: bool = False,
    path: Path | None = None,
    root: Path | None = None,
    tracked=None,
    stores=None,
) -> dict:
    """Queue planned rows whole (`plan_rows`' output): checked first, placeholders made, each row
    added in order, and the rows already added cancelled if a later one is refused. Shared by
    `queue-chain` and the forward retests (`hypotheses.forward_plan`)."""
    root = root or rq.repo_root()
    holders = placeholders(rows)
    live = {
        f"{r['study']}/{r['step']}": r["status"] for r in rq.rows(path, study=study) if r["status"] in rq.LIVE
    }
    clash = [f"{r['study']}/{r['step']}" for r in rows if f"{r['study']}/{r['step']}" in live]
    if clash:
        raise rq.Refused(f"already queued or running: {', '.join(clash)}")
    if dry_run:
        return {"ok": True, "dry_run": True, "study": study, "rows": rows,
                "placeholders": [str(p) for p, _ in holders]}  # fmt: skip
    made = []
    for p, empty in holders:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(empty), encoding="utf-8")
        made.append(p)
    try:
        # Check every row's kind and arguments before adding any, so a bad step leaves nothing queued.
        for r in rows:
            rq.build_argv(r["kind"], r["args"], "python", root=root, tracked=tracked)
    except rq.Refused:
        for p in made:
            p.unlink(missing_ok=True)
        raise
    added = []
    try:
        for r in rows:
            added.append(
                rq.add(
                    r["study"],
                    r["kind"],
                    r["args"],
                    step=r["step"],
                    output=r["output"],
                    after=r["after"],
                    priority=r["priority"],
                    path=path,
                    root=root,
                    tracked=tracked,
                    stores=stores,
                )
            )
    except (rq.Refused, ValueError):
        # A step the up-front check could not see (its output named like a vendor store, say): cancel
        # what was added, so the chain is queued whole or not at all.
        for a in added:
            rq.cancel(a["id"], path)
        for p in made:
            p.unlink(missing_ok=True)
        raise
    return {"ok": True, "study": study, "added": added, "placeholders": [str(p) for p in made]}
