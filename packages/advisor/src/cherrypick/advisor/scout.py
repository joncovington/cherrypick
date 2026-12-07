"""The scout (#1728): option strategies found on the web, admitted as candidate automations. Pure.

The variants (`variants.py`) vary one saved automation. The scout finds new ones: a model with web
search and web fetch, and nothing else, reads what people publish about option trades entered on
signals and writes each as an automation the schema expresses. The model is called by a script
outside every package (`scripts/advisor_scout.py`); everything that decides what it may see, and
what of its reply survives, is here.

- **The brief is built by whitelist and holds no suite data** (`brief`). Only the Builder's schema
  (`SCHEMA_KEYS` of it), worked examples cut to their trade (`core.automationkey.SPEC_KEYS`), the
  earlier scout candidates' names and titles (the model's own words), and an optional focus a person
  typed. Not the register, nothing of this machine's config, no run figure, no account, no ledger:
  the model's fetches reach the open web, and a page it reads could ask it to put its brief in a URL,
  so the brief is written as if it were public.
- **A candidate is checked in two stages.** `candidates` reads the reply alone: the name, title,
  mechanism, sources and an automation using only `SPEC_KEYS`. The script then asks the automations
  module's own check (`cli draft`) about each, by subprocess, since this package imports only core,
  and hands the answers to `admit` keyed by each candidate's trade hash. `admit` repeats the first
  stage, refuses a candidate whose check is missing, was of another trade or found problems, and
  refuses one already saved on this machine or already in this batch (`known`: trade hashes only,
  never shown to the model). An admitted candidate is the entry the check returned: switched off.
- **A batch is write-once and sealed** as a variants batch is: the brief's, the raw reply's and its
  own hashes, the exact model id, every refusal with its reason, and ideas the schema cannot express
  kept as text, each naming what is missing, for the signal catalog to grow from.
- **Not here:** the run of any candidate. A candidate becomes an explore run in the library screen,
  never a register item; only a survivor is declared.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Mapping
from typing import Any

from cherrypick.core import automationkey as _key

from cherrypick.advisor import briefs as _b
from cherrypick.advisor import reply as _reply
from cherrypick.advisor import variants as _v

KIND_BRIEF = "advisor-scout-brief"
KIND_BATCH = "advisor-scout-batch"
KIND_VERIFY = "advisor-scout-verify"
VERSION = 1
#: The most candidates one batch admits; the rest are refused `over_batch_size`.
BATCH_SIZE = 20
NAME = _v.VARIANT_NAME
TITLE_MAX = 120
MECHANISM_MAX = 500
FOCUS_MAX = 300
SOURCES_MAX = 5
SOURCE_TITLE_MAX = 200
PASSAGE_MAX = 600
URL = re.compile(r"^https?://\S{4,2000}$")
PROBLEMS_MAX = 10
EXAMPLES_MAX = 30
EARLIER_MAX = 400
#: The Builder schema's top-level keys the brief keeps: the engine's own tables and their words.
#: Deny by default, so a key added to the schema later reaches no model until it is named here.
SCHEMA_KEYS = (
    "blocks",
    "entry",
    "trigger_forms",
    "signals",
    "signal_rules",
    "sources",
    "types",
    "weekdays",
    "event_labels",
    "expiry",
    "far_expiry",
    "leg_expiries",
    "expiry_flags",
    "strike_rules",
    "gates",
    "exits",
    "limits",
    "sizes",
    "progression",
    "credit_rules",
    "words",
)
#: The keys a candidate's automation may not carry, each with the reason a refusal gives.
PROTECTED = {
    "name": "the candidate's name is its own field",
    "enabled": "a candidate is never switched on",
    "group": "a candidate joins no group",
    "register": "the register entry is a person's",
    "retired": "retiring is a person's",
    "start": "when it starts is a person's",
    "forward": "forward running is a person's",
    "note": "free text, not a setting",
}
REQUIRED = ("symbol", "expiry", "entry", "legs")

REPLY_CONTRACT = {
    "candidates": [
        {
            "name": "lowercase-with-dashes, at most 40 characters, unique in the reply",
            "title": f"one line, at most {TITLE_MAX} characters",
            "automation": "the trade as the schema writes it, only these keys: " + ", ".join(_key.SPEC_KEYS),
            "mechanism": f"at most {MECHANISM_MAX} characters: why it should make money after costs, "
            "and who is on the other side",
            "sources": [
                {
                    "url": "the page it came from",
                    "title": "the page's title",
                    "passage": f"at most {PASSAGE_MAX} characters, the rule as the page states it",
                }
            ],
        }
    ],
    "ideas": [
        {
            "title": "short",
            "text": "a strategy the schema cannot express, for a person to read",
            "missing": ["each piece the schema lacks: a signal, an indicator, an exit, ..."],
        }
    ],
    "batch_size": BATCH_SIZE,
}


class InputsError(ValueError):
    pass


def _schema(catalog: Mapping[str, Any]) -> dict[str, Any]:
    schema = catalog.get("schema")
    if not isinstance(schema, Mapping):
        raise InputsError("inputs.catalog.schema must be the Builder's schema")
    return {k: copy.deepcopy(schema[k]) for k in SCHEMA_KEYS if k in schema}


def _examples(catalog: Mapping[str, Any]) -> dict[str, list]:
    specs = [_key.spec(x) for x in catalog.get("examples") or [] if isinstance(x, Mapping)]
    entries = [
        {"preset": x["preset"], "entry": copy.deepcopy(x["entry"])}
        for x in catalog.get("entry_examples") or []
        if isinstance(x, Mapping) and isinstance(x.get("preset"), str) and isinstance(x.get("entry"), Mapping)
    ]
    return {"automations": copy.deepcopy(specs[:EXAMPLES_MAX]), "entries": entries[:EXAMPLES_MAX]}


def _earlier(items: Any) -> list[dict[str, str]]:
    out = []
    for row in items if isinstance(items, list) else []:
        if not isinstance(row, Mapping):
            continue
        name, title = _b.words(row.get("name"), 40), _b.words(row.get("title"), TITLE_MAX)
        if name and title:
            out.append({"name": name, "title": title})
    return out[-EARLIER_MAX:]


def brief(inputs: Mapping[str, Any]) -> dict[str, Any]:
    """What the model reads, from the inputs document, by whitelist at every level."""
    catalog = inputs.get("catalog")
    if not isinstance(catalog, Mapping):
        raise InputsError("inputs.catalog must be the automations module's scout catalog")
    focus = inputs.get("focus")
    if focus is not None and not isinstance(focus, str):
        raise InputsError("inputs.focus must be text")
    doc = {
        "kind": KIND_BRIEF,
        "version": VERSION,
        "focus": _b.words(focus, FOCUS_MAX),
        "schema": _schema(catalog),
        "examples": _examples(catalog),
        "tried": {"earlier": _earlier(inputs.get("earlier"))},
        "protected": dict(PROTECTED),
        "reply": REPLY_CONTRACT,
    }
    doc["sha256"] = _b.sealed(doc)
    return doc


class _Refused(Exception):
    """A candidate refused, with the reason the batch records."""


def _sources(items: Any) -> list[dict[str, str]]:
    if not isinstance(items, list) or not items:
        raise _Refused("bad_sources")
    out = []
    for s in items[:SOURCES_MAX]:
        if not isinstance(s, Mapping) or not (isinstance(s.get("url"), str) and URL.fullmatch(s["url"])):
            raise _Refused("bad_sources")
        if (title := _b.words(s.get("title"), SOURCE_TITLE_MAX)) is None:
            raise _Refused("bad_sources")
        row = {"url": s["url"], "title": title}
        if (passage := _b.words(s.get("passage"), PASSAGE_MAX)) is not None:
            row["passage"] = passage
        out.append(row)
    return out


def _first_stage(c: Any, seen_names: set) -> dict[str, Any]:
    """The candidate's fields, from the reply alone; raises `_Refused`."""
    if not isinstance(c, Mapping):
        raise _Refused("not_an_object")
    name = c.get("name")
    if not (isinstance(name, str) and NAME.fullmatch(name)):
        raise _Refused("bad_name")
    if name in seen_names:
        raise _Refused("duplicate_name")
    title = c.get("title")
    if not (isinstance(title, str) and title.strip()) or len(title) > TITLE_MAX:
        raise _Refused("bad_title")
    mechanism = c.get("mechanism")
    if not (isinstance(mechanism, str) and mechanism.strip()):
        raise _Refused("no_mechanism")
    if len(mechanism) > MECHANISM_MAX:
        raise _Refused("mechanism_too_long")
    sources = _sources(c.get("sources"))
    automation = c.get("automation")
    if not (isinstance(automation, Mapping) and automation):
        raise _Refused("no_automation")
    for k in automation:
        if k in PROTECTED:
            raise _Refused(f"protected_key:{k}")
        if k not in _key.SPEC_KEYS:
            raise _Refused(f"unknown_key:{k}")
    for k in REQUIRED:
        if k not in automation:
            raise _Refused(f"missing_key:{k}")
    return {
        "name": name,
        "title": title.strip(),
        "mechanism": mechanism.strip(),
        "sources": sources,
        "automation": copy.deepcopy(dict(automation)),
        "submitted_sha": _key.spec_sha(automation),
    }


def _parse(raw: str) -> tuple[dict, list, str | None]:
    """(the reply, its candidates, None), or with no candidates list (the reply, [], why)."""
    try:
        payload = _reply.locate_json(raw)
    except _reply.ParseError as exc:
        return {}, [], f"no readable reply: {exc}"
    if not isinstance(payload.get("candidates"), list):
        return payload, [], "the reply holds no candidates list"
    return payload, payload["candidates"], None


def _stage_one(items: list):
    """Each candidate with the first stage's answer: (index, name as given, reason or None, fields)."""
    seen: set = set()
    for i, c in enumerate(items):
        given = c.get("name") if isinstance(c, Mapping) and isinstance(c.get("name"), str) else None
        try:
            fields = _first_stage(c, seen)
        except _Refused as why:
            yield i, given, str(why), None
            continue
        seen.add(fields["name"])
        yield i, given, None, fields


def candidates(raw: str) -> dict[str, Any]:
    """The first stage alone, for the script to ask the module's check about: each candidate that
    passed it (`index`, `name`, `submitted_sha`, `automation`), every other refused with its reason."""
    _payload, items, error = _parse(raw)
    out: dict[str, Any] = {"candidates": [], "refused": [], "error": error}
    for i, name, why, fields in _stage_one(items):
        if why is not None:
            out["refused"].append({"index": i, "name": name, "reason": why})
        else:
            out["candidates"].append(
                {"index": i, **{k: fields[k] for k in ("name", "submitted_sha", "automation")}}
            )
    return out


#: The verifier's reply: one verdict per candidate it was sent, by name.
VERIFY_CONTRACT = {
    "format": "ONE JSON object and nothing else",
    "verdicts": [
        {
            "name": "the candidate's name, as sent",
            "sources": [
                {
                    "url": "one of the candidate's own source urls",
                    "opened": "true if you fetched the page itself, false if you could not",
                    "passage_on_page": "true only if the quoted passage, or its exact words, is on that page",
                }
            ],
            "matches_rule": "true only if the automation trades the rule the pages state, nothing added or"
            " changed",
            "differences": ["each way the automation differs from the stated rule"],
            "rule_complete": "true only if the pages state every value the automation uses",
            "unstated": ["each value the automation uses that no page states"],
        }
    ],
}
DIFFERENCE_MAX = 300
_VERDICT_BOOLS = ("matches_rule", "rule_complete")


def _checked(fields: dict, check: Any) -> Mapping:
    """The module's check of the candidate when it passed; raises `_Refused`, with the check's problems
    when it found some."""
    if not (isinstance(check, Mapping) and isinstance(check.get("problems"), list)):
        raise _Refused("not_checked")
    if check.get("submitted_sha") != fields["submitted_sha"]:
        raise _Refused("check_of_another_trade")
    if check["problems"]:  # the module's check gives no entry when it finds problems
        raise _Refused("module_check", [str(p)[:300] for p in check["problems"][:PROBLEMS_MAX]])
    if not isinstance(check.get("entry"), Mapping):
        raise _Refused("not_checked")
    return check


def verify_request(raw: str, brief_doc: Mapping[str, Any], checks: Mapping[str, Any]) -> dict[str, Any]:
    """What the verifier is asked: each candidate the module's check passed, in the reply's own words
    (name, title, the automation as submitted, its sources), with the brief's schema to read the
    automation by. Nothing of the check's (problems, entry) and nothing saved on this machine."""
    out = []
    for _i, _name, why, fields in _stage_one(_parse(raw)[1]):
        if why is not None:
            continue
        try:
            _checked(fields, checks.get(fields["name"]))
        except _Refused:
            continue
        out.append({k: copy.deepcopy(fields[k]) for k in ("name", "title", "automation", "sources")})
    return {
        "kind": KIND_VERIFY,
        "schema": copy.deepcopy(brief_doc.get("schema")),
        "candidates": out,
        "reply": VERIFY_CONTRACT,
    }


def _bounded(items: Any) -> list[str]:
    if not isinstance(items, list):
        return []
    return [w for w in (_b.words(x, DIFFERENCE_MAX) for x in items[:PROBLEMS_MAX]) if w is not None]


def _verdict(v: Any, urls: set) -> dict | None:
    """One verdict as kept, or None when it is not one: its booleans must be booleans."""
    if not isinstance(v, Mapping) or not all(isinstance(v.get(k), bool) for k in _VERDICT_BOOLS):
        return None
    sources = []
    for s in v.get("sources") if isinstance(v.get("sources"), list) else []:
        if not (isinstance(s, Mapping) and s.get("url") in urls):
            continue
        if not (isinstance(s.get("opened"), bool) and isinstance(s.get("passage_on_page"), bool)):
            return None
        sources.append({"url": s["url"], "opened": s["opened"], "passage_on_page": s["passage_on_page"]})
    return {
        "sources": sources,
        "matches_rule": v["matches_rule"],
        "differences": _bounded(v.get("differences")),
        "rule_complete": v["rule_complete"],
        "unstated": _bounded(v.get("unstated")),
    }


def verdicts(verify_raw: str | None, sources_by_name: Mapping[str, list]) -> tuple[dict, str | None]:
    """({name: verdict}, None) from the verifier's reply, keeping only a candidate's own sources; or
    ({}, why) when the reply holds nothing readable. A verdict that is not one is left out, so its
    candidate is refused `not_verified` alone."""
    if verify_raw is None:
        return {}, None
    try:
        payload = _reply.locate_json(verify_raw)
    except _reply.ParseError as exc:
        return {}, f"no readable verdicts: {exc}"
    if not isinstance(payload.get("verdicts"), list):
        return {}, "the verifier's reply holds no verdicts list"
    out = {}
    for v in payload["verdicts"]:
        name = v.get("name") if isinstance(v, Mapping) else None
        if name in sources_by_name and name not in out:
            kept = _verdict(v, {s["url"] for s in sources_by_name[name]})
            if kept is not None:
                out[name] = kept
    return out, None


def _verified(fields: dict, verdict: dict | None) -> None:
    """Raises `_Refused` with the first verifier reason that applies, the verdict kept beside it. One
    opened source whose passage is on its page is enough."""
    if verdict is None:
        raise _Refused("not_verified")
    opened = [s for s in verdict["sources"] if s["opened"]]
    if not opened:
        raise _Refused("source_not_opened", None, verdict)
    given = {s["url"] for s in fields["sources"] if s.get("passage")}
    if not any(s["passage_on_page"] and s["url"] in given for s in opened):
        raise _Refused("passage_not_on_page", None, verdict)
    if not verdict["matches_rule"]:
        raise _Refused("rule_mismatch", None, verdict)
    if not verdict["rule_complete"]:
        raise _Refused("rule_incomplete", None, verdict)


def _second_stage(
    fields: dict, check: Any, known: set, seen_trades: set, verdict: dict | None
) -> tuple[dict, str]:
    """(the entry to keep, its trade hash) from the module's check and the verifier's verdict of the
    candidate; raises `_Refused`, with the check's problems or the verdict when there are some."""
    check = _checked(fields, check)
    _verified(fields, verdict)
    entry = {**_key.spec(check["entry"]), "enabled": False}
    sha = _key.spec_sha(entry)
    if sha in known:
        raise _Refused("already_saved")
    if sha in seen_trades:
        raise _Refused("duplicate_in_batch")
    return entry, sha


def admit(
    raw: str,
    brief_doc: Mapping[str, Any],
    *,
    checks: Mapping[str, Any],
    known: set[str],
    model: str | None,
    model_id: str | None,
    at: str,
    usage: Mapping[str, Any] | None = None,
    verify_raw: str | None = None,
    verifier_model_id: str | None = None,
    verifier_error: str | None = None,
    verifier_usage: Mapping[str, Any] | None = None,
) -> dict:
    """The batch a reply becomes: every candidate admitted or refused with its reason, nothing run.
    `checks` is the module's check of each first-stage candidate, by name; `known` the trade hash of
    every automation saved on this machine; `usage` what the model's call reported it used (cost,
    turns, web searches, tokens per model), kept as given inside the seal.

    `verify_raw` is the verifier's reply about the candidates the check passed (`verify_request`);
    `verifier_error` says its call failed. Either way the batch is written: a candidate with no
    verdict is refused `not_verified`, and the batch's `verifier` records the error."""
    payload, items, error = _parse(raw)
    sources_by_name = {f["name"]: f["sources"] for _i, _n, why, f in _stage_one(items) if why is None}
    found, verify_error = verdicts(None if verifier_error else verify_raw, sources_by_name)
    out: dict[str, Any] = {
        "kind": KIND_BATCH,
        "version": VERSION,
        "brief_sha256": _b.sha256(brief_doc),
        "raw_sha256": _b.raw_sha256(raw),
        "model": model,
        "model_id": model_id,
        "usage": dict(usage) if usage else None,
        "verifier": {
            "model": model,
            "model_id": verifier_model_id,
            "error": verifier_error or verify_error,
            "usage": dict(verifier_usage) if verifier_usage else None,
        },
        "created_at": at,
        "candidates": [],
        "refused": [],
        "ideas": [],
        "error": error,
    }
    seen_trades: set = set()
    for i, name, why, fields in _stage_one(items):
        try:
            if why is not None:
                raise _Refused(why)
            entry, sha = _second_stage(fields, checks.get(name), known, seen_trades, found.get(name))
            if len(out["candidates"]) >= BATCH_SIZE:
                raise _Refused("over_batch_size")
        except _Refused as refused:
            row = {"index": i, "name": name, "reason": refused.args[0]}
            if len(refused.args) > 1 and refused.args[1] is not None:
                row["problems"] = refused.args[1]
            if fields is not None and found.get(fields["name"]) is not None:
                row["verdict"] = found[fields["name"]]
            out["refused"].append(row)
            continue
        seen_trades.add(sha)
        out["candidates"].append(
            {
                "id": f"c{len(out['candidates']) + 1}",
                **{k: fields[k] for k in ("name", "title", "mechanism", "sources")},
                "automation": entry,
                "trade_sha256": sha,
                "verdict": found[fields["name"]],
            }
        )
    out["ideas"] = _b.ideas(payload.get("ideas"), missing=True)
    out["sha256"] = _b.sealed(out)
    return out


intact = _b.intact
