"""Recording a finished study's verdict in the register, on this machine (`hypotheses.register_path`).

The register and each study's Result paragraph live under the home, never in the repo. When a study's
queue row finishes, the queue records its verdict (`record_finished`); `tools/record_verdict.py` records
one by hand. A record sets the study's `declared` row's `status`, `outcome`, `results` (where the row
lists none), `recorded_at` and `recorded_by`, and writes its Result paragraph
(`hypotheses.results_path`) where there is none yet.

A study's verdict comes from the study kit's block in its result (`cherrypick.backtest.study.rule`): a
`rule` of the kit's keys and, per arm, its `n`, `parts` and `verdict`, which the kit computes from the
declared rule itself. From item `studyautoqueue.AUTO_FROM` on, a study may judge itself instead: its
result in `cherrypick.core.studyresult`'s shape (each arm's word and one-line why, and the rule it
judged by echoed), recorded when that rule is the RULE (or FORECAST_RULE) literal its script declares
on main (`declared_verdicts`). An older script's verdict field can apply a check its declaration does
not, so an older result without the kit's block is refused here and recorded by hand with its status
and outcome.

The status is `passed` when an arm passed (`provisional` under the kit's yearly rule, #1771: a
history pass the sessions after its declaration have yet to confirm), `no_verdict` when no arm was
judged, else `failed`; the
outcome is words (each arm and its word, never a figure); the result file is a `{home}/` path. A study
is recorded once: a row that is not `declared` is refused, so a re-run never rewrites a verdict.

An observation (`cherrypick.core.observationresult`) is declared and run, never judged. It is recorded
as one, with the status `observation` and a constant outcome, only when both its script on main
declares an `OBSERVATION` and its result echoes one, and the result is in the observation shape against
the script's literals. A script that declares one with a result that does not, or a result that says
observation from a script that does not, is refused: an observation is never recorded as a verdict,
nor a verdict as an observation. Every other record reads no script beyond what it did before.

A recorded study whose result files show a holdout its verdict did not read is marked
`holdout_seen` (`mark_holdout_seen`, `tools/mark_holdout_seen.py`): a re-test has no clean holdout.
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path

from cherrypick.core import home as core_home
from cherrypick.core import observationresult, studyresult
from cherrypick.core.clock import ET
from cherrypick.core.jsonio import write_json_atomic

from . import verdictdraft

#: The kit's RULE keys, its optional `holm` and `coverage` among them; a test holds this to the kit's own.
KIT_KEYS = {"t_bar", "min_n", "holdout_min_n", "tail", "delta", "splits", "holm", "coverage", "years"}
UNJUDGED = {"no verdict", "not read"}
STATUSES = verdictdraft.RECORDED
ITEM_STUDY = re.compile(r"^item\d+$")
RESULT_PREFIX = "{home}/"

#: `provisional` reads "history pass", never the word itself: `hypotheses.is_provisional` reads that
#: word in an outcome for an older meaning (an earlier study read the same data).
HEAD = {
    "passed": "pass",
    "failed": "fail",
    "no_verdict": "no verdict",
    "provisional": "history pass",
    "observation": "observation",
}
OBSERVATION = "observation"
OBSERVATION_OUTCOME = "observation: declared and run, never judged"


class Refused(ValueError):
    """The study cannot be recorded this way."""


class NotProvisional(Refused):
    """`read_forward` on a study that is not provisional: nothing to read, which is not a fault."""


def kit_verdicts(doc: dict) -> dict[str, str]:
    """Each arm's verdict word from the kit's block; `Refused` when the result does not carry one."""
    rule, arms, verdict = doc.get("rule"), doc.get("arms"), doc.get("verdict")
    if not (isinstance(rule, dict) and set(rule) <= KIT_KEYS and {"t_bar", "min_n"} <= set(rule)):
        raise Refused("the result carries no study-kit rule: record it by hand")
    if not (
        isinstance(arms, dict) and arms and all({"n", "parts", "verdict"} <= set(a) for a in arms.values())
    ):
        raise Refused("the result carries no study-kit arms block: record it by hand")
    if not (isinstance(verdict, dict) and set(verdict) == set(arms)):
        raise Refused("the result's verdict does not name each arm: record it by hand")
    return {a: str(w) for a, w in verdict.items()}


def status_of(verdicts: dict[str, str], rule: dict | None = None) -> str:
    """`passed` when an arm passed (`provisional` under the yearly rule, a history pass until its
    forward read), `no_verdict` when no arm was judged, else `failed`."""
    words = set(verdicts.values())
    if "pass" in words:
        return verdictdraft.status_for(verdictdraft.PASS, rule)
    if words <= UNJUDGED:
        return "no_verdict"
    return "failed"


def outcome_of(verdicts: dict[str, str], rule: dict | None = None) -> str:
    arms = "; ".join(f"{a} {w}" for a, w in verdicts.items())
    return f"{HEAD[status_of(verdicts, rule)]}: {arms}, by the declared rule"


def home_path(p: Path | str, home: Path | None = None) -> str:
    """`p` as a `{home}/...` path; `Refused` when it is not under the home."""
    # Compared as written, never through a link: a home's data folder may be a junction to another drive
    # (`data/backtest` here), and a resolved path would no longer sit under the home it is read from.
    base = Path(os.path.abspath(home or core_home.home()))
    try:
        rel = Path(os.path.abspath(Path(p).expanduser())).relative_to(base)
    except ValueError as exc:
        raise Refused(f"the result {p} is not under the home") from exc
    return RESULT_PREFIX + rel.as_posix()


def _head(status: str, day: str) -> str:
    return f"- **Result ({day}): {HEAD[status]}.**"


def forward_line(words: str, day: str) -> str:
    """The Result paragraph's line for a closed forward read (`read_forward`)."""
    return f"- **Forward read ({day}):** {words}."


def plain_paragraph(status: str, outcome: str, day: str) -> str:
    """A Result paragraph for a hand record: the verdict word, then the outcome as given."""
    return f"{_head(status, day)}\n  {outcome}."


def record(
    study: str,
    status: str,
    outcome: str,
    result: str,
    *,
    by: str,
    paragraph: str | None = None,
    now: datetime | None = None,
    observation: bool = False,
) -> dict:
    """Write one study's verdict into its register row, and its Result paragraph where it has none.
    Refuses a study that is not a `declared` row, a status that is not a verdict, an outcome with a
    figure, and a result that is not a `{home}/` path. `observation` records the status `observation`
    instead, which only `record_finished` sends, from a result it has held to the shape."""
    from . import hypotheses

    if not ITEM_STUDY.match(study or ""):
        raise Refused(f"{study!r} is not a study slug like item90")
    if observation:
        if status != OBSERVATION:
            raise Refused("an observation's status is observation")
    elif status not in STATUSES:
        raise Refused(f"status is one of {', '.join(STATUSES)}")
    if not (isinstance(result, str) and result.startswith(RESULT_PREFIX) and result.endswith(".json")):
        raise Refused(f"the result must be a {RESULT_PREFIX}....json path")
    if not outcome or hypotheses.FIGURE.search(outcome):
        raise Refused("the outcome is words only: no figures")
    target = hypotheses.register_path()
    reg = hypotheses.load()  # imports a row the plan declared but the register does not hold yet
    row = next((r for r in reg.get("hypotheses", []) if r.get("study") == study), None)
    if row is None:
        raise Refused(f"no register row for {study}")
    if row.get("status") != "declared":
        raise Refused(f"{study} is recorded already ({row.get('status')})")
    at = now or datetime.now(ET)
    row["status"] = status
    row["outcome"] = outcome
    row["results"] = row.get("results") or [result]
    row["recorded_at"] = at.isoformat(timespec="seconds")
    row["recorded_by"] = by
    write_json_atomic(target, reg, default=None)
    rpath = hypotheses.results_path(study)
    wrote = None
    if not rpath.exists():
        text = paragraph or plain_paragraph(status, outcome, at.date().isoformat())
        rpath.parent.mkdir(parents=True, exist_ok=True)
        rpath.write_text(text.rstrip() + "\n", encoding="utf-8")
        wrote = str(rpath)
    return {
        "study": study,
        "status": status,
        "outcome": outcome,
        "results": row["results"],
        "result_md": wrote,
    }


def declared_verdicts(doc: dict, script: str, root: Path | None = None) -> dict[str, str]:
    """Each arm's word from a result a study judged itself (`core.studyresult`'s shape), when the rule
    it echoes is the one `script` declares in the checkout at `root`, which must be on main with the
    script committed as it stands. `Refused` with why otherwise."""
    from . import researchqueue, studyautoqueue

    if doc.get("smoke") is True:
        raise Refused("the result is a smoke's: a smoke is never a verdict")
    root = root or researchqueue.repo_root()
    why = studyautoqueue.on_branch(root) or studyautoqueue.on_main(root, script)
    if why:
        raise Refused(f"{why}, so its declared rule cannot be read from main")
    try:
        rule = studyresult.declared_rule((root / script).read_text(encoding="utf-8"))
        return studyresult.verdicts(doc, rule)
    except studyresult.Unrecordable as exc:
        raise Refused(f"{script}: {exc}") from None
    except OSError as exc:
        raise Refused(f"{script} could not be read ({type(exc).__name__})") from None


def _script_source(script: str | None, root: Path | None) -> str | None:
    """The script's text in the checkout, or None when no script is named or it cannot be read."""
    from . import researchqueue

    if script is None:
        return None
    try:
        return ((root or researchqueue.repo_root()) / script).read_text(encoding="utf-8")
    except OSError:
        return None


def observation_paragraph(day: str) -> str:
    """An observation's Result paragraph: the word, then what it is."""
    return f"{_head(OBSERVATION, day)}\n  Declared and run, never judged: every figure of it is a reading."


def record_observation(
    study: str, result: str, doc: dict, script: str, *, by: str, root: Path | None
) -> dict:
    """Record an observation whose result is in the shape against the RULE and OBSERVATION its script
    declares on main. `Refused` with why otherwise."""
    from . import researchqueue, studyautoqueue

    if doc.get("smoke") is True:
        raise Refused("the result is a smoke's: a smoke is never recorded")
    root = root or researchqueue.repo_root()
    why = studyautoqueue.on_branch(root) or studyautoqueue.on_main(root, script)
    if why:
        raise Refused(f"{why}, so its declared observation cannot be read from main")
    try:
        rule, obs = observationresult.declared((root / script).read_text(encoding="utf-8"))
    except observationresult.Unrecordable as exc:
        raise Refused(f"{script}: {exc}") from None
    except OSError as exc:
        raise Refused(f"{script} could not be read ({type(exc).__name__})") from None
    found = observationresult.problems(doc, rule, obs)
    if found:
        raise Refused(f"{script}: {'; '.join(found)}")
    day = datetime.now(ET).date().isoformat()
    return record(
        study,
        OBSERVATION,
        OBSERVATION_OUTCOME,
        result,
        by=by,
        paragraph=observation_paragraph(day),
        observation=True,
    )


def declared_paragraph(status: str, doc: dict, day: str) -> str:
    """A Result paragraph for a study that judged itself: the verdict word, then each arm's why."""
    arms = "\n".join(f"  `{a}` {b['verdict']}: {b['why']}." for a, b in doc["arms"].items())
    return f"{_head(status, day)}\n{arms}"


def record_finished(
    study: str,
    output: str | Path,
    doc: dict | None,
    *,
    item: int,
    by: str,
    script: str | None = None,
    root: Path | None = None,
) -> dict:
    """The record of a finished study's result: its verdict from `doc`, `output` as the result, and its
    Result paragraph. A kit result's verdict is the kit's, its paragraph drafted (`verdictdraft`); a
    study the queue records by itself (`studyautoqueue.records_itself`) may instead have judged itself,
    read by `declared_verdicts` against `script`. `Refused` when the study is not an item, the result is
    neither, or it is recorded already."""
    from . import studyautoqueue

    if not ITEM_STUDY.match(study or ""):
        raise Refused(f"{study} is not a register study")
    if not isinstance(doc, dict):
        raise Refused("the row wrote no result")
    result = home_path(output)
    source = _script_source(script, root)
    declares = source is not None and observationresult.declares_observation(source)
    if declares or "observation" in doc:
        if not (declares and "observation" in doc):
            raise Refused(
                "an observation is recorded only when its script declares OBSERVATION and its result echoes "
                "it: the script and the result must both be an observation's"
            )
        return record_observation(study, result, doc, str(script), by=by, root=root)
    day = datetime.now(ET).date().isoformat()
    try:
        verdicts = kit_verdicts(doc)
    except Refused as kit:
        if script is None or not studyautoqueue.records_itself(study):
            raise
        try:
            verdicts = declared_verdicts(doc, script, root)
        except Refused as exc:
            raise Refused(f"{exc}; nor is it the study kit's block ({kit})") from None
        paragraph = declared_paragraph(status_of(verdicts, doc.get("rule")), doc, day)
    else:
        where = "~/.cherrypick/" + result.removeprefix(RESULT_PREFIX).rsplit("/", 1)[0] + "/"
        try:
            paragraph = verdictdraft.draft(item, doc, day=day, provisional=False, results_dir=where)[
                "paragraph"
            ]
        except (KeyError, TypeError, ValueError):
            paragraph = None
    rule = doc.get("rule")
    return record(
        study, status_of(verdicts, rule), outcome_of(verdicts, rule), result, by=by, paragraph=paragraph
    )


def read_forward(
    study: str, output: str | Path, doc: dict | None, *, by: str, now: datetime | None = None
) -> dict:
    """A provisional study's forward read from a later run's result (`forwardread`), recorded once as
    the row's `forward_read`. A read that confirms or kills sets the row's status, adds its words to
    the outcome and a line to the Result paragraph (`result_line: false` when that file could not be
    written); a drift is recorded and leaves the row provisional
    for the user. Nothing is written while it collects. `NotProvisional` when the study is not
    provisional; `Refused` when its read is recorded already or the result is not a yearly kit block."""
    from . import forwardread, hypotheses

    if not ITEM_STUDY.match(study or ""):
        raise Refused(f"{study!r} is not a study slug like item90")
    if not isinstance(doc, dict) or doc.get("smoke") is True or not verdictdraft.is_yearly(doc.get("rule")):
        raise Refused("the result is not a yearly rule's verdict block")
    try:
        reads = forwardread.arm_reads(doc)
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise Refused(f"the result's forward windows cannot be read ({type(exc).__name__})") from None
    state = forwardread.row_state(reads)
    target = hypotheses.register_path()
    reg = hypotheses.load()
    row = hypotheses.row_for(reg, study)
    if row is None:
        raise Refused(f"no register row for {study}")
    if row.get("status") != verdictdraft.PROVISIONAL:
        raise NotProvisional(f"{study} is not provisional ({row.get('status')})")
    if row.get("forward_read"):
        raise Refused(f"{study}'s forward read is recorded already")
    if state == forwardread.COLLECTING:
        return {"study": study, "state": state, "recorded": False, "status": row["status"]}
    # Fixed words around the arms' names, so no figure can reach the outcome. An arm named like one
    # (`a1.5`) is a name: refusing it would leave the row provisional for good.
    words = forwardread.outcome(reads, state)
    at = now or datetime.now(ET)
    row["forward_read"] = {
        "state": state, "arms": reads, "result": home_path(output),
        "at": at.isoformat(timespec="seconds"), "by": by,
    }  # fmt: skip
    closed = state in forwardread.STATUS
    if closed:
        row["status"] = forwardread.STATUS[state]
        row["outcome"] = f"{row.get('outcome')}; {words}" if row.get("outcome") else words
    write_json_atomic(target, reg, default=None)
    out = {"study": study, "state": state, "recorded": True, "status": row["status"]}
    rpath = hypotheses.results_path(study)
    if closed and rpath.exists():
        try:
            text = rpath.read_text(encoding="utf-8").rstrip()
            rpath.write_text(f"{text}\n{forward_line(words, at.date().isoformat())}\n", encoding="utf-8")
        except OSError:  # the read is recorded; its Result line is for a person to add
            return {**out, "result_line": False}
    return out


def mark_holdout_seen(study: str, why: str, *, now: datetime | None = None) -> dict:
    """Mark a recorded study's holdout as seen though its verdict did not read it: `holdout_seen`,
    `{on, why}`, on its register row. Its result files hold holdout figures written beside a verdict
    that left the holdout unread, so a re-test of the idea has no clean holdout, and the console's
    report shows such a study's design rows only (`studyreport`). Refuses a study that is not
    recorded yet (a verdict comes first), one marked already, and a reason with any digit or dollar
    sign: the date is the mark's `on`, so a digit in the reason can only be a figure."""
    from . import hypotheses

    if not ITEM_STUDY.match(study or ""):
        raise Refused(f"{study!r} is not a study slug like item90")
    if not isinstance(why, str) or not why.strip() or re.search(r"[\d$]", why):
        raise Refused("the reason is words only: no figures")
    target = hypotheses.register_path()
    reg = hypotheses.load()
    row = next((r for r in reg.get("hypotheses", []) if r.get("study") == study), None)
    if row is None:
        raise Refused(f"no register row for {study}")
    if row.get("status") == "declared":
        raise Refused(f"{study} has no verdict yet: record it first")
    if row.get("holdout_seen"):
        raise Refused(f"{study} is marked already")
    row["holdout_seen"] = {"on": (now or datetime.now(ET)).date().isoformat(), "why": why.strip()}
    write_json_atomic(target, reg, default=None)
    return {"study": study, "holdout_seen": row["holdout_seen"]}


def supersede(study: str, by: int, why: str, *, retire: bool = False, now: datetime | None = None) -> dict:
    """Name the item that replaced a study: `superseded_by`, `{by, on, why}`, on its register row.
    The row must be closed (`hypotheses.SUPERSEDABLE`); `retire` closes a `declared` row as `retired`
    in the same write and is refused on any other status. The status and outcome are otherwise
    untouched. Refuses the row itself, an item the register does not hold, a mark that would close a
    cycle, a row replaced already, and a reason with any digit or dollar sign (the item is the mark's
    `by`). The register is copied beside itself first."""
    import shutil

    from . import hypotheses

    if not ITEM_STUDY.match(study or ""):
        raise Refused(f"{study!r} is not a study slug like item90")
    if not isinstance(why, str) or not why.strip() or re.search(r"[\d$]", why):
        raise Refused("the reason is words only: no figures (the item is --by)")
    target = hypotheses.register_path()
    reg = hypotheses.load()
    rows = reg.get("hypotheses", [])
    row = next((r for r in rows if r.get("study") == study), None)
    if row is None:
        raise Refused(f"no register row for {study}")
    if row.get("superseded_by") is not None:
        raise Refused(f"{study} is replaced already: undo it first")
    if by == row.get("id"):
        raise Refused(f"{study} cannot replace itself")
    if not any(r.get("id") == by for r in rows):
        raise Refused(f"no register row for item {by}")
    status = row.get("status")
    if retire and status != "declared":
        raise Refused(f"--retire closes only a declared row; {study} is {status}")
    if not retire and status not in hypotheses.SUPERSEDABLE:
        raise Refused(f"{study} is still open ({status}): pass --retire to close it")
    if row.get("id") in hypotheses.chain_cycles(rows, (row.get("id"), by)):
        raise Refused(f"item {by} leads back to {study}: that would make a cycle")
    at = now or datetime.now(ET)
    shutil.copy2(target, target.with_name(f"hypotheses.{at:%Y%m%d-%H%M%S}-pre-supersede.json"))
    if retire:
        row["status"] = "retired"
    row["superseded_by"] = {"by": by, "on": at.date().isoformat(), "why": why.strip()}
    write_json_atomic(target, reg, default=None)
    return {"study": study, "status": row["status"], "superseded_by": row["superseded_by"]}


def unsupersede(study: str) -> dict:
    """Take a study's `superseded_by` off. Its status stays: a row retired with the mark stays
    retired."""
    from . import hypotheses

    target = hypotheses.register_path()
    reg = hypotheses.load()
    row = next((r for r in reg.get("hypotheses", []) if r.get("study") == study), None)
    if row is None:
        raise Refused(f"no register row for {study}")
    if row.pop("superseded_by", None) is None:
        raise Refused(f"{study} is not replaced")
    write_json_atomic(target, reg, default=None)
    return {"study": study, "status": row.get("status"), "superseded_by": None}
