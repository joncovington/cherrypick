"""The scout (#1728): option strategies found on the web, admitted as candidate automations. Pure.

The variants (`variants.py`) vary one saved automation. The scout finds new ones: a model with web
search and web fetch, and nothing else, reads what people publish about option trades entered on
signals and writes each as an automation the schema expresses. The model is called by a script
outside every package (`scripts/advisor_scout.py`); everything that decides what it may see, and
what of its reply survives, is here.

- **The brief is built by whitelist and holds no suite data** (`brief`). Only the Builder's schema
  (`SCHEMA_KEYS` of it), worked examples cut to their trade (`core.automationkey.SPEC_KEYS`), the
  register's rows cut as the variants cut them (title, status, side, structure, mechanism), the earlier
  candidates' names and titles, and an optional focus a person typed. Nothing of this machine's
  config, no run figure, no account, no ledger: the model's fetches reach the open web, so the brief
  is written as if it were public.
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
import hashlib
import re
from collections.abc import Mapping
from typing import Any

from cherrypick.core import automationkey as _key

from cherrypick.advisor import reply as _reply
from cherrypick.advisor import variants as _v

KIND_BRIEF = "advisor-scout-brief"
KIND_BATCH = "advisor-scout-batch"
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
MISSING_MAX = 5
MISSING_TEXT_MAX = 120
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


def _earlier(rows: Any) -> list[dict[str, str]]:
    out = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, Mapping):
            continue
        name, title = _v._words(row.get("name"), 40), _v._words(row.get("title"), TITLE_MAX)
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
        "focus": _v._words(focus, FOCUS_MAX),
        "schema": _schema(catalog),
        "examples": _examples(catalog),
        "tried": {
            "register": _v._rows(inputs.get("register"), _v.REGISTER_KEYS, _v._register_row),
            "earlier": _earlier(inputs.get("earlier")),
        },
        "protected": dict(PROTECTED),
        "reply": REPLY_CONTRACT,
    }
    doc["sha256"] = _v._sealed(doc)
    return doc


def _sources(items: Any) -> list[dict[str, str]] | None:
    if not isinstance(items, list) or not items:
        return None
    out = []
    for s in items[:SOURCES_MAX]:
        if not isinstance(s, Mapping) or not (isinstance(s.get("url"), str) and URL.match(s["url"])):
            return None
        title = _v._words(s.get("title"), SOURCE_TITLE_MAX)
        if title is None:
            return None
        row = {"url": s["url"], "title": title}
        if (passage := _v._words(s.get("passage"), PASSAGE_MAX)) is not None:
            row["passage"] = passage
        out.append(row)
    return out


def _first_stage(c: Any, name: str | None, seen_names: set) -> tuple[str | None, dict | None]:
    """(why it is refused, the candidate's fields) from the reply alone."""
    if not isinstance(c, Mapping):
        return "not_an_object", None
    if not (name and NAME.match(name)):
        return "bad_name", None
    if name in seen_names:
        return "duplicate_name", None
    title = c.get("title")
    if not (isinstance(title, str) and title.strip()) or len(title) > TITLE_MAX:
        return "bad_title", None
    mechanism = c.get("mechanism")
    if not (isinstance(mechanism, str) and mechanism.strip()):
        return "no_mechanism", None
    if len(mechanism) > MECHANISM_MAX:
        return "mechanism_too_long", None
    sources = _sources(c.get("sources"))
    if sources is None:
        return "bad_sources", None
    automation = c.get("automation")
    if not (isinstance(automation, Mapping) and automation):
        return "no_automation", None
    for k in automation:
        if k in PROTECTED:
            return f"protected_key:{k}", None
        if k not in _key.SPEC_KEYS:
            return f"unknown_key:{k}", None
    for k in REQUIRED:
        if k not in automation:
            return f"missing_key:{k}", None
    fields = {
        "name": name,
        "title": title.strip(),
        "mechanism": mechanism.strip(),
        "sources": sources,
        "automation": copy.deepcopy(dict(automation)),
        "submitted_sha": _key.spec_sha(automation),
    }
    return None, fields


def _parse(raw: str) -> tuple[dict, str | None]:
    try:
        payload = _reply.locate_json(raw)
    except _reply.ParseError as exc:
        return {}, f"no readable reply: {exc}"
    if not isinstance(payload.get("candidates"), list):
        return payload, "the reply holds no candidates list"
    return payload, None


def _name(c: Any) -> str | None:
    return c.get("name") if isinstance(c, Mapping) and isinstance(c.get("name"), str) else None


def candidates(raw: str) -> dict[str, Any]:
    """The first stage alone, for the script to ask the module's check about: each candidate that
    passed it (`index`, `name`, `submitted_sha`, `automation`), every other refused with its reason."""
    payload, error = _parse(raw)
    out: dict[str, Any] = {"candidates": [], "refused": [], "error": error}
    seen: set = set()
    for i, c in enumerate(payload.get("candidates") or [] if error is None else []):
        why, fields = _first_stage(c, _name(c), seen)
        if why is not None:
            out["refused"].append({"index": i, "name": _name(c), "reason": why})
            continue
        seen.add(fields["name"])
        out["candidates"].append(
            {"index": i, **{k: fields[k] for k in ("name", "submitted_sha", "automation")}}
        )
    return out


def _ideas(items: Any) -> list[dict[str, Any]]:
    out = []
    for idea in (items if isinstance(items, list) else [])[: _v.IDEAS_MAX]:
        if not isinstance(idea, Mapping):
            continue
        title, text = (
            _v._words(idea.get("title"), _v.IDEA_TITLE_MAX),
            _v._words(idea.get("text"), _v.IDEA_TEXT_MAX),
        )
        if not (title and text):
            continue
        missing = [
            w for m in (idea.get("missing") if isinstance(idea.get("missing"), list) else [])[:MISSING_MAX]
            if (w := _v._words(m, MISSING_TEXT_MAX)) is not None
        ]  # fmt: skip
        out.append({"title": title, "text": text, "missing": missing})
    return out


def _second_stage(fields: dict, check: Any, known: set, seen_trades: set) -> tuple[str | None, dict | None]:
    """(why it is refused, the entry to keep) from the module's check of the candidate."""
    if not isinstance(check, Mapping):
        return "not_checked", None
    if check.get("submitted_sha") != fields["submitted_sha"]:
        return "check_of_another_trade", None
    problems = check.get("problems")
    if not isinstance(problems, list):
        return "not_checked", None
    if problems:
        return "module_check", None
    entry = check.get("entry")
    if not isinstance(entry, Mapping):
        return "not_checked", None
    entry = {**_key.spec(entry), "enabled": False}
    sha = _key.spec_sha(entry)
    if sha in known:
        return "already_saved", None
    if sha in seen_trades:
        return "duplicate_in_batch", None
    return None, {**entry, "_sha": sha}


def admit(
    raw: str,
    brief_doc: Mapping[str, Any],
    *,
    checks: Mapping[str, Any],
    known: set[str],
    model: str | None,
    model_id: str | None,
    at: str,
) -> dict:
    """The batch a reply becomes: every candidate admitted or refused with its reason, nothing run.
    `checks` is the module's check of each first-stage candidate, by name; `known` the trade hash of
    every automation saved on this machine."""
    out: dict[str, Any] = {
        "kind": KIND_BATCH,
        "version": VERSION,
        "brief_sha256": _v.sha256(brief_doc),
        "raw_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "model": model,
        "model_id": model_id,
        "created_at": at,
        "candidates": [],
        "refused": [],
        "ideas": [],
        "error": None,
    }
    payload, out["error"] = _parse(raw)
    seen_names: set = set()
    seen_trades: set = set()
    for i, c in enumerate(payload.get("candidates") or [] if out["error"] is None else []):
        name = _name(c)
        why, fields = _first_stage(c, name, seen_names)
        entry = None
        if why is None:
            why, entry = _second_stage(fields, checks.get(name), known, seen_trades)
        if why is None and len(out["candidates"]) >= BATCH_SIZE:
            why = "over_batch_size"
        if why is not None:
            row = {"index": i, "name": name, "reason": why}
            if why == "module_check":
                row["problems"] = [str(p)[:300] for p in checks[name]["problems"][:PROBLEMS_MAX]]
            out["refused"].append(row)
            continue
        seen_names.add(name)
        sha = entry.pop("_sha")
        seen_trades.add(sha)
        out["candidates"].append(
            {
                "id": f"c{len(out['candidates']) + 1}",
                **{k: fields[k] for k in ("name", "title", "mechanism", "sources")},
                "automation": entry,
                "trade_sha256": sha,
            }
        )
    out["ideas"] = _ideas(payload.get("ideas"))
    out["sha256"] = _v._sealed(out)
    return out


intact = _v.intact
