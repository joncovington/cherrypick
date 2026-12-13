"""`cherrypick hypotheses` — the hypothesis register and its yearly re-test (B7, B14).

The register lives on this machine only, never in the repo: `data/research/hypotheses.json` under the
home (`register_path`), one row per hypothesis: its four parts (what is measured, the expected outcome
as a number, the window and sample, the pass-or-fail rule), the mechanism, the rival explanations with
the check that rules each out, its status, its outcome and a pointer to its declaration, a section of
the repo's plan (`research/edge-hypotheses-plan.md`). Each item's Result paragraph is
`data/research/results/<study>.md` beside it (`results_path`). A home with no register reads as an
empty one. A study's verdict is written into its row by `verdictstore`.

A new study's row is declared in its plan section, as one fenced `register-row` block (`plan_rows`),
and `load` imports each declared row the register does not hold yet, so declaring a study is one PR and
no row is copied by hand. The repo never holds the register itself (`tools/check_docs.py` rule 13).
A Builder search's idea, setting or variant, or a library point, is declared from its result instead
(#1772): `add_declared` writes the row its tool drafted, which points back to that result (`BACK`)
in place of a plan section, scripts and tests.

- `check`: every row is well formed, and every pointer names a heading that exists in the repo plan.
  Rows from item 18 on must fill every field, and one with a verdict names its result files; legacy
  rows (1-17) point to the prose that holds theirs. The command also lists queue studies with no row
  (`unregistered`). A row and its Result file agree on whether the verdict is recorded: a verdict
  status with a Result that still says "not yet run" is a problem, and so is a declared row whose
  Result is written (`result_state`, #1067). It also lists `awaiting_verdict`: declared rows whose
  result file is written, so a verdict waits to be recorded.
- `similar`: before a new hypothesis is declared, the rejected rows with the same setup, side,
  structure and window, so a retest is a choice the declaration says out loud.
- `rereads`: every logged rule change, and whether it has had its first `REREAD_AFTER` trades and is
  due a re-read (the counts come from the module's ledger).
- **The study chain** (2026-11-07): a row from item 18 on names its `scripts` (under `SCRIPT_DIRS`) and
  `tests` (under `packages/*/tests/`), each a repo file that exists. With its `pointer` (the
  declaration), its research-queue rows (fetch, design, holdout, keyed by `study`) and its `results`,
  that is the whole study in one place. Scripts may be shared (items 60-62 run one); a result file
  may not: two rows listing one file is a problem. A paper arm judged by its `forward` check (item
  112) replays nothing, so its `scripts` may be empty; its `tests` may not.
- `next_id`: the next free item number across the register and the plan's own `### N.` headings (this
  checkout's and `origin/main`'s), so two sessions do not declare one number.
  `taken` names the ids and studies a proposal would reuse.
- `retests --year Y`: B14. Every declared, passed or failed row re-run unchanged on year Y, as
  research-queue rows `<study>/retest-<Y>`. A row with no recipe is listed as needing one. A
  re-test only confirms, weakens or prompts a new declaration: it never changes a past verdict.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from cherrypick.core import home as core_home
from cherrypick.core.clock import ET
from cherrypick.core.jsonio import write_json_atomic

from .researchqueue import SCRIPT_DIRS, repo_root
from .util import CREATE_NO_WINDOW, acquire_pid_lock, release_pid_lock
from .verdictdraft import PROVISIONAL, RECORDED

#: `retired` (2026-10-30): declared and closed without a run, its reason in the plan section. It has
#: no verdict and no result files, sits with the finished rows, and is never re-tested. A closed row
#: may name the item that replaced it (`superseded_by`, `supersede_problems`). `provisional`
#: (#1771): a history pass under the yearly rule, recorded with its result and not a pass until the
#: sessions after its declaration confirm it; never counted as judged or passed by `false_passes`, never
#: re-tested, and apart from `is_provisional`, which reads the word in an older verdict's outcome.
STATUSES = ("observation", "declared", "running", "passed", PROVISIONAL, "failed", "no_verdict", "retired")
REJECTED = ("failed",)
RETESTABLE = ("declared", "passed", "failed", "no_verdict")
MATCH_ON = ("setup", "side", "structure", "window")
FOUR_PARTS = ("measure", "expected", "sample", "rule")
REQUIRED_NEW = (*FOUR_PARTS, "mechanism", *MATCH_ON)
#: Judged: a verdict in the strict sense. `RECORDED` (from `verdictdraft`) adds `provisional`, a history
#: pass whose result is recorded and not yet judged forward; a reader of "has a result" wants that one.
VERDICTS = ("passed", "failed", "no_verdict")
RESULT_PREFIX = "{home}/"
ITEM_STUDY = re.compile(r"^item\d+$")
REREAD_AFTER = 100
#: From this item on a row names its scripts and tests (the study chain), as it must every other field.
CHAIN_FROM = 18
#: From this item on the first script declares its pass rule as data (`RULE`, the study kit's `rule`).
RULE_FROM = 78
CHAIN_PATHS: dict[str, tuple[str, ...]] = {"scripts": SCRIPT_DIRS, "tests": ("packages/",)}
PLAN_HEADING = re.compile(r"^#{1,3} (\d+)\.", re.M)
SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def notes_paths(result: Path) -> list[Path]:
    """Where a result file's Markdown notes may be, first match wins: `<stem>.md` beside it, then,
    for a per-window file (`results-design.json`), the study's one `results.md` that covers both."""
    paths = [result.with_suffix(".md")]
    if re.fullmatch(r"results-[a-z0-9]+", result.stem):
        paths.append(result.with_name("results.md"))
    return paths


def research_dir() -> Path:
    return core_home.data_dir("research")


def register_path() -> Path:
    return research_dir() / "hypotheses.json"


def results_path(study: str) -> Path:
    """The study's Result paragraph on this machine."""
    return research_dir() / "results" / f"{study}.md"


PLAN = "research/edge-hypotheses-plan.md"
#: One file per declared item, `itemN.md`, headed `# N. <title>`; the plan lists each by heading.
ITEMS = "research/items"
#: A plan section's register row: a fenced block with this info string, holding one JSON object.
ROW_FENCE = re.compile(r"^```register-row[ \t]*\n(.*?)^```[ \t]*$", re.M | re.S)
#: Recorded on this machine, never declared: a block carrying one is refused.
LOCAL_KEYS = ("status", "outcome", "recorded_at", "recorded_by", "retests", "acted", "forward_read")

#: A study's card (#1765): why it exists and what its result would change, each a sentence or two in
#: plain words. It sits beside the declaration and is never part of the rule.
CARD = ("purpose", "hypothesis", "hope", "if_pass", "if_fail")
#: The first item that declares its card in its `register-row` block. An older row's card is written
#: on this machine (`set_card`), since its declaration is never edited.
CARD_FROM = 117
#: What was done about a result (`act`); a row with no `acted` has had nothing done yet.
ACTED = ("proposed", "done", "declined")
#: A figure in words meant for every surface: a decimal or a dollar amount. Whole numbers pass (an
#: item number, a count of days, a delta), as they do in a recorded outcome.
FIGURE = re.compile(r"\d+\.\d|\$")
#: The key a row declared from a Builder search or a library result carries in place of a plan section
#: (#1772): the result it was drafted from and the item in it, the split already fixed there. Its one
#: held-out test is run from that tool, never by a script of the chain.
#: Each key: the item it names, the backtest verb group that declares it, the tool and what it found in
#: words, and whether its held-out test can be run yet.
BACK = {
    "idea_search": {
        "item": "idea", "group": "ideas", "tool": "the idea search", "held_out": True,
        "what": "an entry filter the Builder's idea search found",
    },
    "settings_grid": {
        "item": "setting", "group": "grid", "tool": "the settings grid", "held_out": True,
        "what": "an exit or width setting the Builder's settings grid found",
    },
    "advisor_variant": {
        "item": "variant", "group": "variants", "tool": "the variants", "held_out": True,
        "what": "a variant the advisor proposed and the Builder replayed",
    },
    "library": {
        "item": "point", "group": "library", "tool": "the library", "held_out": False,
        "what": "a strategy the library scout found and screened",
    },
}  # fmt: skip
BACKS = tuple(BACK)


class Refused(ValueError):
    """A card or an action this register will not take, with the reason."""


class Held(Refused):
    """An item declared from a result that the register holds already, as item `item`."""

    def __init__(self, item: int | None, words: str):
        super().__init__(f"this {words} is item {item} already")
        self.item = item


def words(text) -> str:
    """Text on one line, its runs of space made one."""
    return " ".join(str(text or "").split())


def _card_due(row: dict, rid) -> bool:
    """Whether a row must carry a whole card: one declared from `CARD_FROM` on, or any that has one."""
    return "card" in row or (isinstance(rid, int) and rid >= CARD_FROM)


def back_of(row: dict) -> tuple[str, dict] | None:
    """The back-pointer a row declared from a Builder search or a library result carries, or None."""
    return next(((k, row[k]) for k in BACKS if isinstance(row.get(k), dict)), None)


def same_item(a: tuple[str, dict] | None, b: tuple[str, dict] | None) -> bool:
    """Whether two back-pointers name one item: the same tool, result and item."""
    if a is None or b is None or a[0] != b[0]:
        return False
    item = BACK[a[0]]["item"]
    return a[1].get("result") == b[1].get("result") and a[1].get(item) == b[1].get(item)


def row_declared(reg: dict, back: tuple[str, dict] | None) -> dict | None:
    """The register's row for the item a back-pointer names, or None."""
    return next((r for r in reg.get("hypotheses", []) if same_item(back_of(r), back)), None)


def _back_problems(row: dict, tag: str) -> list[str]:
    key, back = back_of(row)
    out = []
    if not (isinstance(back.get("result"), str) and back["result"].startswith(RESULT_PREFIX)):
        out.append(f"{tag}: {key}.result must be a {RESULT_PREFIX}... path")
    if not back.get(BACK[key]["item"]):
        out.append(f"{tag}: {key} names its {BACK[key]['item']}")
    return out


def row_for(reg: dict, study: str) -> dict | None:
    """The register's row for `study`, or None."""
    return next((r for r in reg.get("hypotheses", []) if r.get("study") == study), None)


def names() -> dict[str, dict]:
    """Each study's title and its card's purpose, `{study: {title, purpose}}`, for a surface that
    names a study (#1765). Read as the register stands and never written: a reader on a timer imports
    no plan row. Empty when there is no register here or it cannot be read."""
    try:
        rows = load(register_path()).get("hypotheses") or []
        return {
            r["study"]: {
                "title": r.get("title"),
                "purpose": r["card"].get("purpose") if isinstance(r.get("card"), dict) else None,
            }
            for r in rows
            if isinstance(r, dict) and isinstance(r.get("study"), str)
        }
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def opening(about: dict | None) -> str:
    """A study's purpose as the sentence a notice opens with, on one line and ended, or ""."""
    text = " ".join(str((about or {}).get("purpose") or "").split())
    if not text:
        return ""
    return f"{text} " if text[-1] in ".?!" else f"{text}. "


def shown(task: dict, known: dict[str, dict]) -> str:
    """A queue row as a person reads it: its study's title with the row's `study/step` beside it, or
    the bare name for a study the register does not hold."""
    name = f"{task['study']}/{task['step']}"
    title = str((known.get(task["study"]) or {}).get("title") or "").strip()
    return f"{title} ({name})" if title else name


def card_problems(card) -> list[str]:
    """What is wrong with a card; empty means it is whole: the five fields of `CARD`, each some words,
    none with a figure (a card is shown wherever its study is named, notifications included)."""
    if not isinstance(card, dict):
        return [f"a study states its card: {', '.join(CARD)}"]
    out = [f"card: {k} is not a card field" for k in card if k not in CARD]
    for k in CARD:
        v = card.get(k)
        if not isinstance(v, str) or not v.strip():
            out.append(f"card: {k} is a sentence or two")
        elif FIGURE.search(v):
            out.append(f"card: {k} is words only, no figure")
    return out


def plan_path() -> Path:
    return repo_root() / PLAN


def item_files(plan: Path) -> list[Path]:
    """The item files beside a plan (`ITEMS`), in item order."""
    found = (plan.parent / "items").glob("item*.md")
    return sorted((f for f in found if f.stem[4:].isdigit()), key=lambda f: int(f.stem[4:]))


def declared_rows(plan: Path) -> tuple[list[dict], list[str]]:
    """The rows `plan_rows` reads from the plan and from each item file beside it, and their
    problems; an item file's row points at that file's heading."""
    rows, problems = [], []
    texts = [(plan, PLAN)] + [(f, f"{ITEMS}/{f.name}") for f in item_files(plan)]
    for path, source in texts:
        try:
            got = plan_rows(path.read_text(encoding="utf-8"), source=source)
        except OSError:
            continue
        rows += got[0]
        problems += got[1]
    return rows, problems


def index_problems(plan: Path) -> list[str]:
    """Each item file is listed in the plan under the same `### N. <title>` heading, and each
    `### N.` heading in the plan that links an item file names one that exists."""
    try:
        md = plan.read_text(encoding="utf-8")
    except OSError:
        return []
    listed = {int(m.group(1)): m.group(0) for m in re.finditer(r"^### (\d+)\..*$", md, re.M)}
    problems = []
    files = item_files(plan)
    for f in files:
        first = f.read_text(encoding="utf-8").split("\n", 1)[0]
        n = int(f.stem[4:])
        if not first.startswith(f"# {n}."):
            problems.append(f"{ITEMS}/{f.name}: its first line is `# {n}. <title>`")
        elif listed.get(n) != f"##{first}":
            problems.append(f"{ITEMS}/{f.name}: the plan lists it as `### {first[2:]}`")
    held = {int(f.stem[4:]) for f in files}
    for n in sorted(set(listed) - held):
        if f"(items/item{n}.md)" in md:
            problems.append(f"plan heading {n}: links items/item{n}.md, which does not exist")
    return problems


def plan_rows(md: str, *, source: str = PLAN) -> tuple[list[dict], list[str]]:
    """The register rows the plan declares, one per `### N.` section that carries a `register-row`
    block, and the problems with any block. A row's `id` is its section's number and its `study`
    `itemN`, filled where the block leaves them out; its `pointer` is the section's heading; its
    status is `declared`, its outcome none. A block that is not one JSON object, names another id or
    study, or carries a field only this machine records (`LOCAL_KEYS`) is a problem, never a row."""
    rows, problems = [], []
    heads = list(re.finditer(r"^#{1,3} ((\d+)\..*)$", md, re.M))
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(md)
        nxt = re.search(r"^#{1,2} ", md[h.end() : end], re.M)
        section = md[h.end() : h.end() + nxt.start()] if nxt else md[h.end() : end]
        blocks = ROW_FENCE.findall(section)
        if not blocks:
            continue
        rid = int(h.group(2))
        tag = f"plan section {rid}" if source == PLAN else f"{source}"
        if len(blocks) > 1:
            problems.append(f"{tag}: one register-row block per section")
            continue
        try:
            row = json.loads(blocks[0])
        except ValueError as exc:
            problems.append(f"{tag}: its register-row block is not JSON ({exc})")
            continue
        if not isinstance(row, dict):
            problems.append(f"{tag}: its register-row block is one JSON object")
            continue
        local = [k for k in LOCAL_KEYS if k in row]
        if local:
            problems.append(f"{tag}: {', '.join(local)} are recorded on the machine, never declared")
            continue
        if row.get("id", rid) != rid or row.get("study", f"item{rid}") != f"item{rid}":
            problems.append(f"{tag}: its register-row names id {row.get('id')}, study {row.get('study')}")
            continue
        wrong = card_problems(row.get("card")) if _card_due(row, rid) else []
        if wrong:
            problems.append(f"{tag}: {'; '.join(wrong)}")
            continue
        rows.append(
            {
                "id": rid,
                "study": f"item{rid}",
                **row,
                "status": "declared",
                "outcome": None,
                "pointer": row.get("pointer") or f"{source}#{_anchor(h.group(1))}",
            }
        )
    return rows, problems


def load(path: Path | None = None) -> dict:
    """The register on this machine; an empty one where there is none yet.

    The register itself (no `path`) first imports each row the repo plan declares that it does not
    hold yet (`plan_rows`, matched on id and study), saves it, and returns it, so a study declared by
    a plan PR is in the register as soon as anything reads it. A row it holds is never changed from
    the plan (its verdict and outcome are this machine's), but for the card a study declares from
    `CARD_FROM` on, which follows its declaration."""
    target = path or register_path()
    reg = (
        json.loads(target.read_text(encoding="utf-8"))
        if target.exists()
        else {"hypotheses": [], "rule_changes": []}
    )
    if path is not None:
        return reg
    try:
        declared, _problems = declared_rows(plan_path())
    except OSError:
        return reg
    ids = {r.get("id") for r in reg.get("hypotheses", [])}
    studies = {r.get("study") for r in reg.get("hypotheses", [])}
    new = [r for r in declared if r["id"] not in ids and r["study"] not in studies]
    if new:
        reg["hypotheses"] = sorted([*reg.get("hypotheses", []), *new], key=lambda r: r.get("id") or 0)
    # A declared card is words beside the rule, so a correction to it arrives with its PR.
    cards = {r["study"]: r["card"] for r in declared if r["id"] >= CARD_FROM}
    stale = [
        r for r in reg.get("hypotheses", []) if r.get("study") in cards and r.get("card") != cards[r["study"]]
    ]
    for r in stale:
        r["card"] = cards[r["study"]]
    if new or stale:
        write_json_atomic(target, reg, default=None)
    return reg


def _anchor(heading: str) -> str:
    s = re.sub(r"[^\w\s-]", "", heading.strip().lower())
    return re.sub(r"\s+", "-", s)


def anchors(md: str) -> set[str]:
    return {_anchor(m.group(1)) for m in re.finditer(r"^#{1,6} (.+)$", md, re.M)}


def check(reg: dict, *, root: Path | None = None, plan: bool = True) -> list[str]:
    """Problems with the register, and with any register-row block in the plan (`plan`); empty means
    sound."""
    root = root or repo_root()
    problems, seen_ids, seen_studies = [], set(), set()
    try:
        problems += declared_rows(root / PLAN)[1] + index_problems(root / PLAN) if plan else []
    except OSError:
        pass
    owners: dict[str, int] = {}
    docs: dict[str, set[str]] = {}
    texts: dict[str, str] = {}
    for row in reg.get("hypotheses", []):
        rid = row.get("id")
        tag = f"row {rid}"
        if not isinstance(rid, int) or rid in seen_ids:
            problems.append(f"{tag}: id must be a unique integer")
        seen_ids.add(rid)
        study = row.get("study")
        if not isinstance(study, str) or not SLUG.match(study) or study in seen_studies:
            problems.append(f"{tag}: study must be a unique lowercase slug")
        seen_studies.add(study)
        if row.get("status") not in STATUSES:
            problems.append(f"{tag}: status {row.get('status')!r} is not one of {', '.join(STATUSES)}")
        if _card_due(row, rid):
            problems += [f"{tag}: {p}" for p in card_problems(row.get("card"))]
        if not row.get("legacy"):
            missing = [k for k in REQUIRED_NEW if not row.get(k)]
            if missing:
                problems.append(f"{tag}: a new hypothesis must state {', '.join(missing)}")
            rivals = row.get("rivals") or []
            if not rivals or not all(
                isinstance(r, dict) and r.get("explanation") and r.get("check") for r in rivals
            ):
                problems.append(f"{tag}: a new hypothesis names its rival explanations, each with its check")
            if row.get("status") in RECORDED and not row.get("results"):
                problems.append(f"{tag}: a verdict names its result files in results")
        results = row.get("results")
        if results is not None and not (
            isinstance(results, list)
            and all(isinstance(p, str) and p.startswith(RESULT_PREFIX) for p in results)
        ):
            # Results are licensed or derived from licensed data: they live under the home, never the repo.
            problems.append(f"{tag}: results must be a list of {RESULT_PREFIX}... paths")
        elif results:
            for p in results:
                # A result is the study's JSON; its Markdown notes are found beside it (`notes()`), so
                # a listed .md would be read as a result that fails to parse and shows as missing.
                if not p.endswith(".json"):
                    problems.append(
                        f"{tag}: result {p} is not a .json file; notes beside a result are found on their own"
                    )
                if p in owners and owners[p] != rid:
                    problems.append(f"{tag}: result {p} is already row {owners[p]}'s")
                owners.setdefault(p, rid)
        if back_of(row) is None:
            problems += _chain_problems(row, tag, root)
        if "retest_forward" in row:
            problems += [f"{tag}: {p}" for p in forward_problems(row["retest_forward"])]
            script = (
                (row["retest_forward"] or {}).get("script")
                if isinstance(row["retest_forward"], dict)
                else None
            )
            if isinstance(script, str) and not (root / script).is_file():
                problems.append(f"{tag}: retest_forward script {script} does not exist")
        if "forward" in row:
            from .forwardcheck import problems as forwardcheck_problems

            problems += [f"{tag}: {p}" for p in forwardcheck_problems(row["forward"])]
        if row.get("outcome") is not None and not isinstance(row.get("outcome"), str):
            problems.append(f"{tag}: outcome is the decision in words")
        held = row.get("holdout_seen")
        if held is not None and not (
            isinstance(held, dict)
            and set(held) == {"on", "why"}
            and _is_day(held.get("on"))
            and isinstance(held.get("why"), str)
            and held["why"].strip()
        ):
            problems.append(f"{tag}: holdout_seen must be {{on: YYYY-MM-DD, why: words}}")
        recipe = row.get("retest")
        if recipe is not None and not (
            isinstance(recipe, dict) and recipe.get("kind") and isinstance(recipe.get("args"), dict)
        ):
            problems.append(f"{tag}: retest must be {{kind, args}} as the research queue takes them")
        if back_of(row) is not None and not row.get("pointer"):
            # Declared from its result (#1772): the back-pointer stands where the plan section would.
            problems += _back_problems(row, tag)
            continue
        pointer = str(row.get("pointer") or "")
        file, _, frag = pointer.partition("#")
        if not file or not frag:
            problems.append(f"{tag}: pointer must be <file>#<heading>")
            continue
        if file not in docs:
            try:
                texts[file] = (root / file).read_text(encoding="utf-8")
            except OSError:
                texts[file] = ""
            docs[file] = anchors(texts[file])
        if frag not in docs[file]:
            problems.append(f"{tag}: pointer {pointer} names no heading")
        elif not row.get("legacy"):
            problems += _result_problems(row, tag, result_state(_result_text(row)))
    problems += supersede_problems(reg.get("hypotheses", []))
    for i, rc in enumerate(reg.get("rule_changes", [])):
        missing = [k for k in ("date", "module", "arm", "change", "evidence") if not rc.get(k)]
        if missing:
            problems.append(f"rule change {i}: must state {', '.join(missing)}")
    return problems


#: A row closed without a run or judged may name the item that replaced it; an open one may not.
SUPERSEDABLE = ("retired", "failed", "no_verdict")


def successor(row: dict) -> int | None:
    """The item a row's sound `superseded_by` names, or None."""
    mark = row.get("superseded_by")
    by = mark.get("by") if isinstance(mark, dict) else None
    return by if isinstance(by, int) and not isinstance(by, bool) else None


def supersede_problems(rows: list[dict]) -> list[str]:
    """Each `superseded_by` mark, `{by, on, why}`: the item that replaced a closed study. It names
    another row of the register, sits on a closed row (`SUPERSEDABLE`), and no chain of them returns
    to where it started."""
    out, ids = [], {r.get("id") for r in rows}
    for row in rows:
        mark = row.get("superseded_by")
        if mark is None:
            continue
        tag = f"row {row.get('id')}"
        by = successor(row)
        if not (
            by is not None
            and set(mark) == {"by", "on", "why"}
            and _is_day(mark.get("on"))
            and isinstance(mark.get("why"), str)
            and mark["why"].strip()
            # Words only, as the tool refuses: the board shows the reason to every reader.
            and not re.search(r"[\d$]", mark["why"])
        ):
            out.append(f"{tag}: superseded_by must be {{by: item number, on: YYYY-MM-DD, why: words}}")
            continue
        if by == row.get("id"):
            out.append(f"{tag}: superseded_by names the row itself")
        elif by not in ids:
            out.append(f"{tag}: superseded_by names no register row ({by})")
        if row.get("status") not in SUPERSEDABLE:
            out.append(f"{tag}: superseded_by on a row still open ({row.get('status')})")
    out += [f"row {rid}: superseded_by makes a cycle" for rid in chain_cycles(rows)]
    return out


def chain_cycles(rows: list[dict], extra: tuple[int, int] | None = None) -> list[int]:
    """The rows whose `superseded_by` chain returns to them; `extra` adds one `(id, by)` link first,
    so a new mark can be tried before it is written."""
    links = {r.get("id"): successor(r) for r in rows if successor(r) is not None}
    if extra is not None:
        links[extra[0]] = extra[1]
    out = []
    for start in links:
        seen, at = set(), start
        while at in links and at not in seen:
            seen.add(at)
            at = links[at]
            if at == start:
                out.append(start)
                break
    return out


def card_missing(reg: dict) -> list[int]:
    """The rows declared before `CARD_FROM` that have no card yet: listed, never a failure."""
    return [
        r["id"]
        for r in reg.get("hypotheses", [])
        if isinstance(r.get("id"), int) and r["id"] < CARD_FROM and not r.get("card")
    ]


def _card_change(study: str, card):
    """The change that writes `card` into an older row, checked now so a bad card writes nothing."""
    wrong = card_problems(card)
    if wrong:
        raise Refused("; ".join(wrong))

    def change(row: dict) -> None:
        if isinstance(row.get("id"), int) and row["id"] >= CARD_FROM:
            raise Refused(f"{study}'s card is part of its declaration: correct it in the plan section")
        row["card"] = {k: card[k].strip() for k in CARD}

    return change


def _act_change(study: str, state: str, link: str | None, note: str | None, at: str | None):
    """The change that records (or, for `none`, takes back) what was done, checked now."""
    if state not in (*ACTED, "none"):
        raise Refused(f"state is one of {', '.join(ACTED)}, or none")
    link, note = (link or "").strip(), (note or "").strip()
    if state in ("proposed", "done") and not link:
        raise Refused(f"{state} names a link to where")
    if state == "declined" and not (link or note):
        raise Refused("declined names a link or a note saying why")
    if FIGURE.search(note):
        raise Refused("the note is words only, no figure")

    def change(row: dict) -> None:
        if state == "none":
            row.pop("acted", None)
            return
        if row.get("status") not in RECORDED:
            raise Refused(f"{study} has no result yet ({row.get('status')}): nothing to act on")
        acted = {"state": state, "link": link, "note": note}
        row["acted"] = {
            **{k: v for k, v in acted.items() if v},
            "at": at or datetime.now(ET).isoformat(timespec="seconds"),
        }

    return change


def write_card(
    study: str,
    *,
    card: dict | None = None,
    acted: str | None = None,
    link: str | None = None,
    note: str | None = None,
    at: str | None = None,
) -> dict:
    """Write what sits beside a study's declaration on this machine, all of it or none: the card of a
    row declared before `CARD_FROM` (a later row's card is its declaration's, `load`), and what was
    done about its result (`proposed` or `done` with a link to where, `declined` with a link or a note
    saying why, `none` to take the record back; only a row with a verdict has a result to act on).
    Every other field of the row is left as it was. Returns the row."""
    changes = []
    if card is not None:
        changes.append(_card_change(study, card))
    if acted:
        changes.append(_act_change(study, acted, link, note, at))
    reg = load()
    row = row_for(reg, study)
    if row is None:
        raise Refused(f"no register row for {study}")
    for change in changes:
        change(row)
    if changes:
        write_json_atomic(register_path(), reg, default=None)
    return row


def set_card(study: str, card: dict) -> dict:
    return write_card(study, card=card)


def act(study: str, state: str, *, link: str | None = None, note: str | None = None, at: str | None = None):
    return write_card(study, acted=state, link=link, note=note, at=at)


def _is_day(value) -> bool:
    """A real calendar day written YYYY-MM-DD."""
    from datetime import date

    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


HEADING = re.compile(r"^(#{1,6}) (.+)$", re.M)
RESULT_LINE = "- **Result"
PENDING = "not yet run"


def _result_text(row: dict) -> str | None:
    try:
        return results_path(str(row.get("study"))).read_text(encoding="utf-8")
    except OSError:
        return None


def result_state(md: str | None) -> str | None:
    """Whether a study's Result file records its result: "pending" when its first `- **Result` line
    says not yet run, "recorded" when it says anything else, None when there is no file or no such
    line (which this does not judge)."""
    for line in (md or "").splitlines():
        if line.startswith(RESULT_LINE):
            return "pending" if PENDING in line else "recorded"
    return None


def _result_problems(row: dict, tag: str, state: str | None) -> list[str]:
    """A row and its Result file must agree on whether the verdict is recorded (#1067): a verdict row
    whose Result still says not yet run, or a declared row whose Result is written."""
    status = row.get("status")
    if status in RECORDED and state == "pending":
        return [f"{tag}: status {status} but its Result still says {PENDING}"]
    if status == "declared" and state == "recorded":
        return [f"{tag}: its Result is recorded but its status is still declared"]
    return []


def awaiting_verdict(reg: dict, tasks: list[dict], *, home: Path | None = None) -> list[dict]:
    """Declared rows whose study has written a result: the register lists the file and it exists, or,
    with none listed, a `study*` queue step finished `done` and its output exists. A plan or fetch
    step's output is not a result. Read on this machine only (results live under the home)."""
    base = home or core_home.home()
    out = []
    for row in reg.get("hypotheses", []):
        if row.get("status") != "declared":
            continue
        listed = [
            base / p.removeprefix(RESULT_PREFIX) for p in row.get("results") or [] if isinstance(p, str)
        ]
        if listed:
            written = [str(p) for p in listed if p.is_file()]
        else:
            written = sorted(
                {
                    str(Path(t["output"]).expanduser())
                    for t in tasks
                    if t.get("study") == row.get("study")
                    and str(t.get("step") or "").startswith("study")
                    and t.get("status") == "done"
                    and t.get("output")
                    and Path(t["output"]).expanduser().is_file()
                }
            )
        if written:
            out.append({"id": row.get("id"), "study": row.get("study"), "written": written})
    return out


def _chain_problems(row: dict, tag: str, root: Path) -> list[str]:
    """A chain row's `scripts` and `tests`: non-empty lists of repo files that exist, each under its
    own folder. A legacy or retired row (closed without a run) may leave them out, and a paper arm read
    by its `forward` check replays nothing, so its `scripts` may be empty."""
    out = []
    rid = row.get("id")
    needed = (
        isinstance(rid, int)
        and rid >= CHAIN_FROM
        and not row.get("legacy")
        and row.get("status") != "retired"
    )
    for key, prefix in CHAIN_PATHS.items():
        paths = row.get(key)
        if paths is None:
            if needed:
                out.append(f"{tag}: a study names its {key} (the study chain)")
            continue
        if (
            not isinstance(paths, list)
            or (needed and not paths and not (key == "scripts" and row.get("forward")))
            or not all(isinstance(p, str) for p in paths)
        ):
            out.append(f"{tag}: {key} must be a list of repo paths")
            continue
        for p in paths:
            if not p.startswith(prefix) or ".." in p:
                out.append(f"{tag}: {key} path {p} must sit under {' or '.join(prefix)}")
            elif not (root / p).is_file():
                out.append(f"{tag}: {key} path {p} does not exist")
    return out


def rule_missing(reg: dict, *, root: Path | None = None) -> list[str]:
    """Rows from `RULE_FROM` on whose first script declares no rule literal: a pass rule still held
    only in prose. A trading study declares `RULE` (the study kit's `rule`, judged on the three
    bars); a forecast study, which has no trades for those bars, declares `FORECAST_RULE` (item 80).
    Listed by `cherrypick hypotheses`, not yet a failure, so a declaration written before the rule
    existed is not blocked."""
    root = root or repo_root()
    out = []
    for row in reg.get("hypotheses", []):
        rid, scripts = row.get("id"), row.get("scripts") or []
        if not isinstance(rid, int) or rid < RULE_FROM or row.get("legacy") or row.get("status") == "retired":
            continue
        first = root / scripts[0] if scripts and isinstance(scripts[0], str) else None
        if first is not None and first.is_file() and not any(declares(first, n) for n in RULE_NAMES):
            out.append(f"row {rid}: {scripts[0]} declares no RULE literal")
    return out


#: The literals that hold a declaration's pass rule: the kit's trade rule, or a forecast study's own.
RULE_NAMES = ("RULE", "FORECAST_RULE")


def declares(script: Path, name: str) -> bool:
    """Whether the script assigns `name` at module level to a literal (parsed, never imported)."""
    import ast

    try:
        tree = ast.parse(script.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return False
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            try:
                ast.literal_eval(node.value)
            except ValueError:
                return False
            return True
    return False


def next_id(*registers: dict, plan_md: str = "") -> int:
    """One past the highest item number in any register given and the plan's `### N.` headings."""
    ids = [r.get("id") for reg in registers for r in (reg or {}).get("hypotheses", [])]
    ids += [int(m) for m in PLAN_HEADING.findall(plan_md or "")]
    return max([i for i in ids if isinstance(i, int)], default=0) + 1


def plans_md() -> str:
    """The plan as `origin/main` holds it, last fetched, then as this checkout holds it: what `next_id`
    reads, so a number a merged or a local plan section took is never given again. A copy that cannot
    be read counts as empty."""
    try:
        res = subprocess.run(
            ["git", "show", f"origin/main:{PLAN}"],
            cwd=repo_root(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
            creationflags=CREATE_NO_WINDOW,
        )
        main = res.stdout if res.returncode == 0 else ""
        res = subprocess.run(
            ["git", "ls-tree", "--name-only", f"origin/main:{ITEMS}"],
            cwd=repo_root(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
            creationflags=CREATE_NO_WINDOW,
        )
        names = res.stdout.split() if res.returncode == 0 else []
        main += "".join(f"\n# {n[4:-3]}.\n" for n in names if re.fullmatch(r"item\d+\.md", n))
    except (OSError, subprocess.SubprocessError):
        main = ""
    try:
        here = plan_path().read_text(encoding="utf-8")
    except OSError:
        here = ""
    here += "".join(f"\n# {f.stem[4:]}.\n" for f in item_files(plan_path()))
    return main + "\n" + here


#: How long a Declare waits for another one writing the register before it is refused.
LOCK_WAIT_S = 10.0


@contextmanager
def _writing():
    """Hold the register for one read-number-write, so two Declares never take one item number."""
    path = research_dir() / "hypotheses.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + LOCK_WAIT_S
    while not acquire_pid_lock(path, stale_seconds=60):
        if time.monotonic() >= deadline:
            raise Refused("another Declare is writing the register: try again")
        time.sleep(0.1)
    try:
        yield
    finally:
        release_pid_lock(path)


def add_declared(
    draft: dict, *, mechanism: str, card: dict, retest_note: str, plan_md: str | None = None
) -> dict:
    """Write the row a Builder search or a library result drafted (#1772) into the register, once: the
    next free item number (`next_id`, over the register and the plans, `plans_md` unless given), its
    study `item<N>`, declared, with the mechanism the person gave, its card and why it has no yearly
    re-test. The draft must carry one back-pointer (`BACKS`); an item already in the register is
    refused (`Held`), and so is a row with no mechanism or one the register's check would refuse.
    Returns the row."""
    back = back_of(draft)
    if back is None:
        raise Refused("a declared row names the result it was drafted from")
    plans = plans_md() if plan_md is None else plan_md
    with _writing():
        return _add_declared(draft, back, words(mechanism), card, retest_note, plans)


def _add_declared(draft: dict, back, mechanism: str, card: dict, retest_note: str, plans: str) -> dict:
    reg = load()
    if (held := row_declared(reg, back)) is not None:
        raise Held(held.get("id"), BACK[back[0]]["item"])
    if not mechanism:
        raise Refused("type its mechanism, then Declare again")
    rid = next_id(reg, plan_md=plans)
    row = {
        **draft,
        "id": rid,
        "study": f"item{rid}",
        "status": "declared",
        "outcome": None,
        "mechanism": mechanism,
        "card": card,
        "retest_note": retest_note,
    }
    # The row's own problems only: the plan's are not this row's to answer.
    problems = check({"hypotheses": [row]}, plan=False)
    if problems:
        raise Refused("; ".join(problems))
    reg.setdefault("hypotheses", []).append(row)
    write_json_atomic(register_path(), reg, default=None)
    return row


def taken(proposal: dict, *registers: dict) -> list[str]:
    """What a proposal's `id` or `study` would reuse, in any register given (empty when neither is set)."""
    out = []
    for reg in registers:
        for r in (reg or {}).get("hypotheses", []):
            if proposal.get("id") is not None and r.get("id") == proposal["id"]:
                out.append(f"id {proposal['id']} is row {r.get('study')}")
            if proposal.get("study") and r.get("study") == proposal["study"]:
                out.append(f"study {proposal['study']} is row {r.get('id')}")
    return sorted(set(out))


def unregistered(reg: dict, queue_studies) -> list[str]:
    """Research-queue studies named `itemN` with no register row: a study ran before it was declared here."""
    known = {r.get("study") for r in reg.get("hypotheses", [])}
    return sorted({s for s in queue_studies if ITEM_STUDY.match(s or "") and s not in known})


GROUPS = ("in_progress", "declared", "finished", "observation")
ACTIVE = ("queued", "running")
TASK_FIELDS = ("id", "kind", "step", "status", "created_at", "started_at", "finished_at", "dismissed_at")
BOARD_FIELDS = (
    "id", "study", "title", "status", "legacy", "pointer", "outcome",
    "measure", "expected", "sample", "rule", "mechanism", "rivals", "scripts", "tests", "holdout_seen",
    "card", "acted", "superseded_by",
)  # fmt: skip


def judged_on(row: dict) -> str:
    """What a study is judged on: `forward` when its `forward` block is the whole test (no script),
    `replay+forward` when it has both, `replay` otherwise. A yearly `retest_forward` re-read is not
    a forward block."""
    if not row.get("forward"):
        return "replay"
    return "replay+forward" if row.get("scripts") else "forward"


def _word(v: str) -> str:
    return v.strip().lower().replace("_", " ")


def verdicts(data) -> list[dict] | None:
    """A result file's `verdict` as `[{arm, verdict}]`, from the three shapes studies write: one word,
    one word per arm, or per arm as `{"verdict": ...}`. None when there is no word to read: the
    board says so and never works one out from the figures."""
    v = data.get("verdict") if isinstance(data, dict) else None
    if isinstance(v, str):
        return [{"arm": None, "verdict": _word(v)}]
    if not isinstance(v, dict) or not v:
        return None
    out = []
    for arm, x in v.items():
        word = x if isinstance(x, str) else x.get("verdict") if isinstance(x, dict) else None
        if not isinstance(word, str):
            return None
        out.append({"arm": arm, "verdict": _word(word)})
    return out


def grid(data) -> dict | None:
    """A grid study's `grid` block (`cherrypick.backtest.grid`) as the study wrote it, or None when
    the file has none or its rows are not a list. Passed through, never recomputed here."""
    g = data.get("grid") if isinstance(data, dict) else None
    return g if isinstance(g, dict) and isinstance(g.get("rows"), list) else None


def _result(path: str, read, notes, version=lambda path: None, source: str = "register") -> dict:
    data, mtime = read(path)
    words = verdicts(data) if data is not None else None
    # A study may list a trade file (a JSON list) among its results: it is there, and carries no
    # window, run id or verdict of its own.
    meta = data if isinstance(data, dict) else {}
    window, span = meta.get("window"), meta.get("span")
    if isinstance(window, list):
        window, span = None, window
    distinct = sorted({w["verdict"] for w in words or []})
    return {
        "source": source,
        "path": path,
        "name": path.replace("\\", "/").rsplit("/", 1)[-1],
        "present": data is not None,
        "modified": mtime,
        "window": window if isinstance(window, str) else None,
        "span": span if isinstance(span, list) and len(span) == 2 else None,
        "run_id": meta.get("run_id"),
        "verdicts": words,
        "grid": grid(data),
        "summary": None if not distinct else distinct[0] if len(distinct) == 1 else "mixed",
        "notes": notes(path),
        "version": version(path) if data is not None else None,
        "smoke": meta.get("smoke") is True,
    }


def queue_outputs(tasks: list[dict], listed: set[str], key=lambda p: p) -> list[str]:
    """The JSON conclusions a study's finished script rows declared and the register does not list
    yet, newest row first, each once. A study writes its verdict before anyone records it; these let
    the board show that word meanwhile. `key` makes two spellings of one path compare equal."""
    out, seen = [], {key(p) for p in listed}
    for q in sorted(tasks, key=lambda q: q.get("id") or 0, reverse=True):
        p = q.get("output")
        if q.get("kind") != "script" or q.get("status") != "done" or not isinstance(p, str):
            continue
        if not p.endswith(".json") or key(p) in seen:
            continue
        seen.add(key(p))
        out.append(p)
    return out


def is_provisional(row: dict) -> bool:
    """Whether the register's outcome reads the verdict as provisional (an earlier study read the
    same data, or the holdout was too small). The outcome is the decision of record; a result file's
    own flag is not read, since its scripts used the word for different things."""
    return "provisional" in str(row.get("outcome") or "").lower()


def board(
    reg: dict,
    queue_rows: list[dict],
    read,
    notes=lambda path: None,
    version=lambda path: None,
    key=lambda path: path,
    licence_ended: bool = False,
    *,
    forward: list[dict] | None = None,
    has_script=lambda row: True,
    today=None,
    unqueued: dict[str, str] | None = None,
    chain_of=lambda row: (True, None),
    sample_of=lambda row: None,
) -> dict:
    """The studies board: each register row joined with its result
    files' verdicts and its research-queue rows, with its card, what was done about its result, and
    the one line saying what it is waiting on (`studycard.waiting_on`; `forward` are the forward
    checks, None when they were not read; `has_script(row)` whether its first script is in this
    checkout; `unqueued` why the auto-queue job could not queue a study; `chain_of(row)` whether its
    first script declares a CHAIN and its `REREAD_DAYS`, None when it is read once; `sample_of(row)` its
    script's declared paper sample as counted, or None).
    A study read again whose results say only `no verdict` is waiting for its sample, not a person.
    `awaiting_decision` lists the results that name a consequence nobody has acted on.

    `read(path)` returns `(data, modified)` for a
    `{home}/...` or absolute path, `(None, None)` when the file is absent or unreadable.
    `notes(path)` returns the Markdown a study left beside that file (`results.json` ->
    `results.md`), or None. `version(path)` returns the file's replay version against its script's
    correction log (`studyversion.state`), or None when neither is known. `key(path)` normalises a
    path so the register's and the queue's spellings of one file compare equal.

    Results are the register's files, then (2026-11-02) the conclusions the study's finished queue
    rows declared that the register does not list yet, marked `source: "queue"` and only when the
    file is there with a verdict word in it and is not a smoke. The register decides the status.
    A row marked `holdout_seen` has its results' `FIGURE_FIELDS` (notes, grid) set to None: they
    can carry the holdout its verdict did not read.
    Where the queue disagrees (a declared row with a task running, or a verdict written but not
    recorded) both are shown; the reader never rewrites the register."""
    from . import studycard  # it reads this module's verdict words

    by_study: dict[str, list[dict]] = {}
    for q in queue_rows:
        by_study.setdefault(q.get("study") or "", []).append(q)
    checks: dict[str, list[dict]] = {}
    for c in forward or []:
        checks.setdefault(str(c.get("study")), []).append(c)
    rows = []
    replaced: dict[int, list[int]] = {}
    for r in reg.get("hypotheses", []):
        if successor(r) is not None:
            replaced.setdefault(successor(r), []).append(r.get("id"))
    for r in reg.get("hypotheses", []):
        tasks = sorted(by_study.get(r.get("study"), []), key=lambda q: q.get("id") or 0, reverse=True)
        listed = list(r.get("results") or [])
        results = [_result(p, read, notes, version) for p in listed]
        for p in queue_outputs(tasks, set(listed), key):
            found = _result(p, read, notes, version, source="queue")
            # A step's working file (a request list, a coverage count) has no verdict word, and a smoke
            # (`"smoke": true`, a run on a 20-path sample before the full fetch) never judges: neither
            # is a result.
            if found["verdicts"] is not None and not found["smoke"]:
                results.append(found)
        if r.get("holdout_seen"):
            # Its notes and grid can hold figures from the holdout its verdict did not read, so the
            # board serves neither. The row's own fields are words only (the register check), and stay.
            for x in results:
                x.update(dict.fromkeys(FIGURE_FIELDS))
        active = any(q.get("status") in ACTIVE for q in tasks)
        status = r.get("status")
        if status in RECORDED or status == "retired":
            group = "finished"
        elif status == "observation":
            group = "observation"
        else:
            group = "in_progress" if active or status == "running" else "declared"
        has_chain, reread = chain_of(r)
        stamps = [q.get(k) for q in tasks for k in ("finished_at", "started_at", "created_at") if q.get(k)]
        stamps += [x["modified"] for x in results if x["modified"]]
        rows.append({
            **{k: r.get(k) for k in BOARD_FIELDS},
            "group": group,
            "judged_on": judged_on(r),
            "supersedes": sorted(replaced.get(r.get("id"), [])),
            "provisional": is_provisional(r),
            "results": results,
            "queue": {
                "active": active,
                "tasks": [
                    {k: q.get(k) for k in TASK_FIELDS}
                    for q in tasks[:10]
                ],
            },
            "last_activity": max(stamps) if stamps else None,
            "waiting_on": studycard.waiting_on(
                r,
                tasks,
                forward=None if forward is None else checks.get(str(r.get("study")), []),
                # A result with a verdict word in it and no verdict recorded: one to record. The
                # board has read the files already; `awaiting_verdict` answers from the file names.
                written=any(
                    x["present"]
                    and x["verdicts"] is not None
                    and not (reread and all(w["verdict"] == "no verdict" for w in x["verdicts"]))
                    for x in results
                ),
                has_script=has_script(r),
                has_chain=has_chain,
                reread=reread,
                sample=sample_of(r) if not has_chain else None,
                today=today,
                unqueued=(unqueued or {}).get(str(r.get("study"))),
            ),
        })  # fmt: skip
    rows.sort(key=lambda x: x["id"] or 0, reverse=True)
    rows.sort(key=lambda x: x["last_activity"] or "", reverse=True)
    rows.sort(key=lambda x: GROUPS.index(x["group"]))
    if licence_ended:
        # The stores and their results are purged with the licence (#1091): a result no longer on
        # disk is not reproducible, and its verdict stands on the register's words.
        for row in rows:
            for x in row["results"]:
                x["not_reproducible"] = not x["present"]
    return {
        "rows": rows,
        "unregistered": unregistered(reg, by_study),
        "awaiting_decision": studycard.awaiting_decision(reg),
        "false_passes": false_passes(reg, alpha=FALSE_PASS_ALPHA),
        "licence_ended": licence_ended,
    }


#: The parts of a board result that carry a study's figures; its verdict words do not.
FIGURE_FIELDS = ("notes", "grid")


def withhold_licensed(out: dict, is_licensed) -> dict:
    """The board with every licensed result's figures taken out (`FIGURE_FIELDS` set to None) and the
    result marked `withheld`, for when the results gate is closed. `is_licensed(path)` says whether a
    result file is derived from the vendor's data. Verdict words, presence and dates stay: the words
    are the register's, already public. A result on our own data is left whole."""
    for row in out["rows"]:
        for x in row["results"]:
            if is_licensed(x["path"]):
                x.update(dict.fromkeys(FIGURE_FIELDS))
                x["withheld"] = True
    out["withheld"] = True
    return out


#: The usual per-item bar: a one-sided t above 2 on the sample sizes the register's items use is a p
#: near 0.025, so that is the chance a null item passes. Reported, never a bar.
FALSE_PASS_ALPHA = 0.025
JUDGED = ("passed", "failed", "no_verdict")


def _binom_tail(n: int, k: int, p: float) -> float:
    """P(X >= k) for X ~ Binomial(n, p)."""
    from math import comb

    return float(sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1)))


def false_passes(reg: dict, *, alpha: float, by: str = "structure") -> dict:
    """How many of the register's passes chance alone would give (#1079). Holm runs inside a study,
    nothing across them: with n items judged at a per-item bar `alpha`, about n x alpha would pass
    with no edge at all. Overall and per family (`by`, a register tag), each with the binomial chance
    of seeing that many passes or more from luck alone. A `no_verdict` item counts as judged (it was
    tried); a retired or declared one does not. Reported beside the pass count, never a verdict."""

    def summary(rows: list[dict]) -> dict:
        n, k = len(rows), sum(1 for r in rows if r.get("status") == "passed")
        return {"judged": n, "passed": k, "expected_by_chance": round(n * alpha, 2),
                "p_this_many_by_chance": round(_binom_tail(n, k, alpha), 4) if n else None}  # fmt: skip

    judged = [r for r in reg.get("hypotheses", []) if r.get("status") in JUDGED]
    fams: dict[str, list[dict]] = {}
    for r in judged:
        fams.setdefault(str(r.get(by) or "none"), []).append(r)
    return {
        "alpha": alpha,
        "by": by,
        "overall": summary(judged),
        "families": {
            f: {**summary(rs), "passed_ids": sorted(r["id"] for r in rs if r.get("status") == "passed")}
            for f, rs in sorted(fams.items())
        },  # fmt: skip
    }


#: What `rows_for_setup` serves of a row: what it tried and how it ended, never its outcome text, sample
#: or figures. The advisor's brief whitelists the same five (`advisor.briefs.REGISTER_KEYS`), held equal
#: by `tests/test_register_rows.py`.
REGISTER_ROW_KEYS = ("title", "status", "side", "structure", "mechanism")


def rows_for_setup(reg: dict, setup: str) -> list[dict]:
    """The rows whose `setup` is `setup` (an automation's name, which the settings grid's, the idea
    search's and the advisor's declarations set), each cut to `REGISTER_ROW_KEYS`."""
    return [
        {k: r.get(k) for k in REGISTER_ROW_KEYS} for r in reg.get("hypotheses", []) if r.get("setup") == setup
    ]


def similar(reg: dict, proposal: dict) -> list[dict]:
    """Rejected rows matching `proposal` on every tag it states (setup, side, structure, window)."""
    keys = [k for k in MATCH_ON if proposal.get(k)]
    if not keys:
        return []
    return [
        r
        for r in reg.get("hypotheses", [])
        if r.get("status") in REJECTED and all(r.get(k) == proposal[k] for k in keys)
    ]


def rereads(reg: dict, trades_since) -> list[dict]:
    """Each rule change with its trade count since the change (`trades_since(module, arm, date)`)
    and whether its re-read is due. A change already re-read says so."""
    out = []
    for rc in reg.get("rule_changes", []):
        n = trades_since(rc["module"], rc["arm"], rc["date"])
        out.append(
            {**rc, "trades_since": n, "due": not rc.get("reread") and n is not None and n >= REREAD_AFTER}
        )
    return out


def _fill(value, year: int):
    if isinstance(value, str):
        return (
            value.replace("{year}", str(year))
            .replace("{start}", f"{year}-01-01")
            .replace("{end}", f"{year}-12-31")
            .replace("{home}", core_home.home().as_posix())
        )
    if isinstance(value, list):
        return [_fill(v, year) for v in value]
    if isinstance(value, dict):
        return {k: _fill(v, year) for k, v in value.items()}
    return value


def _fill_forward(value, subs: dict[str, str]):
    if isinstance(value, str):
        for k, v in subs.items():
            value = value.replace("{" + k + "}", v)
        return value
    if isinstance(value, list):
        return [_fill_forward(v, subs) for v in value]
    if isinstance(value, dict):
        return {k: _fill_forward(v, subs) for k, v in value.items()}
    return value


def forward_problems(recipe) -> list[str]:
    """What is wrong with a row's `retest_forward`: `{"script": <repo path>, "steps": [<CHAIN step>]}`."""
    from . import studychain

    if (
        not isinstance(recipe, dict)
        or set(recipe) != {"script", "steps"}
        or not isinstance(recipe["script"], str)
    ):
        return ["retest_forward is {script, steps}"]
    try:
        studychain.check(recipe["steps"], "retest_forward")
    except studychain.BadChain as exc:
        return [str(exc)]
    return []


def uses_vendor(recipe: dict) -> bool:
    """Whether a forward recipe rests on the licensed stores: a script under the backtest package
    (every study there reads them) or any fetch step."""
    script = str(recipe.get("script") or "")
    return script.startswith("packages/backtest/") or any(
        str(s.get("kind", "")).startswith("fetch") for s in recipe.get("steps") or []
    )


FORWARD_STEP = re.compile(r"^forward-\d{4}-\d{2}-")


def forward_step(stamp: str, step: str) -> str:
    """A forward retest's queue step: the recipe's step under the month it runs in."""
    return f"forward-{stamp}-{step}"


def is_forward_step(step: str) -> bool:
    """Whether a queue step is one of a forward retest's (`forward_step`)."""
    return bool(FORWARD_STEP.match(step or ""))


def forward_plan(
    reg: dict, today, results_for=None, *, queued=frozenset(), licence_ended: bool = False
) -> dict:
    """#1085: this month's forward retest of every passed row that declares `retest_forward`, and of
    every provisional row until its forward read is recorded (`forwardread`): its
    steps over the sessions since it was declared, through `today`, as queue rows named
    `forward-<YYYY-MM>-<step>`, each after the one before. Strings may carry `{through}` (today),
    `{stamp}` (the month), `{results}` and `{home}`. A month already recorded under `retests`
    (`"forward": "<YYYY-MM>"`) is skipped. Passed rows without a recipe are listed: one that says
    why (`retest_note`) is a decision, the rest need one.

    `queued` holds the `study/step` names already in the research queue (any status but cancelled):
    a month whose rows are there is skipped as `already_queued`, so a second run in a month (by hand,
    or a catch-up after a restart) queues nothing twice. With `licence_ended`, a recipe that rests on
    the vendor's stores (`uses_vendor`) is skipped as `licence_ended` (the user's decision, #1091)."""
    from . import studychain

    results_for = results_for or studychain.results_for
    stamp = today.strftime("%Y-%m")
    chains, missing, declined, done = {}, [], [], []
    already, lapsed = [], []
    for r in reg.get("hypotheses", []):
        # A provisional row is retested until its forward read is recorded (`verdictstore.read_forward`).
        due = r.get("status") == "passed" or (r.get("status") == PROVISIONAL and not r.get("forward_read"))
        if not due:
            continue
        if any(t.get("forward") == stamp for t in r.get("retests") or []):
            done.append(r["study"])
            continue
        recipe = r.get("retest_forward")
        if not recipe:
            (declined if r.get("retest_note") else missing).append(r["study"])
            continue
        if forward_problems(recipe):
            missing.append(r["study"])
            continue
        if licence_ended and uses_vendor(recipe):
            lapsed.append(r["study"])
            continue
        if any(name.startswith(f"{r['study']}/{forward_step(stamp, '')}") for name in queued):
            already.append(r["study"])
            continue
        subs = {"through": today.isoformat(), "stamp": stamp}
        steps = [{**_fill_forward(s, subs), "step": forward_step(stamp, s["step"])} for s in recipe["steps"]]
        chains[r["study"]] = {
            "script": recipe["script"],
            "rows": studychain.plan_rows(steps, r["study"], recipe["script"], results_for(r["study"])),
        }
    return {
        "stamp": stamp,
        "chains": chains,
        "needs_recipe": missing,
        "declined": declined,
        "already_recorded": done,
        "already_queued": already,
        "licence_ended": lapsed,
    }


def forward_unread(reg: dict, *, home=None) -> list[dict]:
    """Forward retest results written but not yet recorded: a passed row with a recipe whose study's
    result folder holds `forward-<YYYY-MM>.json` for a month its `retests` does not name. Listed
    by `cherrypick hypotheses`; the reading goes into the row's `retests` by hand."""
    from . import studychain

    out = []
    for r in reg.get("hypotheses", []):
        if r.get("status") != "passed" or not r.get("retest_forward"):
            continue
        folder = studychain.results_for(r["study"]) if home is None else home / r["study"]
        recorded = {t.get("forward") for t in r.get("retests") or []}
        for f in sorted(folder.glob("forward-????-??.json")) if folder.is_dir() else []:
            month = f.stem.removeprefix("forward-")
            if month not in recorded:
                out.append({"id": r["id"], "study": r["study"], "month": month, "file": str(f)})
    return out


def retest_plan(reg: dict, year: int) -> dict:
    """B14: queue rows for every re-testable hypothesis with a recipe; the rest listed as needing one.
    A recipe's strings may carry {year}, {start}, {end} and {home} (the cherrypick home, so a
    script is handed a real path)."""
    rows, missing, done, declined = [], [], [], []
    for r in reg.get("hypotheses", []):
        if r.get("status") not in RETESTABLE:
            continue
        if any(t.get("year") == year for t in r.get("retests") or []):
            done.append(r["study"])
            continue
        recipe = r.get("retest")
        if not recipe:
            # A row that says why it has none is a decision, not a gap.
            (declined if r.get("retest_note") else missing).append(r["study"])
            continue
        rows.append({
            "study": r["study"],
            "step": f"retest-{year}",
            "kind": recipe["kind"],
            "args": _fill(recipe["args"], year),
            "output": _fill(recipe.get("output"), year),
        })  # fmt: skip
    return {
        "year": year,
        "queue": rows,
        "needs_recipe": missing,
        "declined": declined,
        "already_recorded": done,
    }
