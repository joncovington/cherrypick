"""Variants of one saved automation (#1548): the brief a model reads, and the batch its reply becomes.

Pure, and no AI: the model is called by a script outside every package, which hands this module an
inputs document and, later, the model's raw reply. Everything that decides what the model may see,
and what of its reply survives, is here.

- **The brief is built by whitelist** (`brief`). Only named keys of the inputs reach it, at every
  level: the automation's own settings (never its note, register entry, group or budget), the schema
  in words, what the settings grid and idea search already cover, and what was already tried on
  this automation (each register row's status, title, side, structure and mechanism; each earlier
  variant's name, change, hypothesis and verdict word). No figure from any run can reach the model,
  whatever the inputs carry, and a proposal made before any result is read keeps the trial count
  honest.
- **A variant is a change the automation's schema expresses** (a JSON merge patch over the
  automation), touching only `PATCHABLE` keys. `PROTECTED` keys are refused with the reason: a
  change of size or caps, or a uniform multiple of every leg's quantity, only scales exposure, and
  the judge scores the net, so it would pass every check while proving nothing.
- **A batch is write-once** (`admit`): its proposals, each with a stable id (`v1`..), the run and
  split it was handed, and the hashes of the brief, the base, the raw reply and itself
  (`core.jsonio.canonical_sha256`), so the replay can refuse a batch that was edited. Refusals are
  kept with their reason. Ideas the schema cannot express are kept as text for a person, never
  tested. The brief is sealed the same way and checked before a reply is admitted against it.
- **What is not here.** The module's own check, duplicates of the base, of a grid setting or of an
  earlier batch, the replay and the trial count are the backtest's, at replay, as the
  settings grid does it: this package imports only core.
"""

from __future__ import annotations

import copy
import hashlib
import re
from collections.abc import Mapping
from typing import Any

from cherrypick.core import jsonio as _jsonio

from cherrypick.advisor import reply as _reply

KIND_BRIEF = "advisor-variants-brief"
KIND_BATCH = "advisor-variants-batch"
VERSION = 1
#: The most variants one batch admits; the rest are refused `over_batch_size`.
BATCH_SIZE = 5
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,47}$")
VARIANT_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")
STAMP = re.compile(r"^\d{10}$")
SPLIT = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HYPOTHESIS_MAX = 300
IDEAS_MAX = 10
IDEA_TITLE_MAX = 120
IDEA_TEXT_MAX = 1000
REGISTER_TEXT_MAX = 500
MENU_TEXT_MAX = 200
MENU_ITEMS_MAX = 20

#: The keys a variant may change.
PATCHABLE = ("expiry", "far_expiry", "entry", "weekdays", "skip_events", "legs", "gates", "exit")
#: The patchable keys an automation cannot run without (a null in a patch removes a key), and the
#: type each patchable key holds. Only the top level is checked here: the module's own check runs
#: on every variant at replay, before anything is replayed.
REQUIRED = ("expiry", "entry", "weekdays", "legs")
SHAPES = {
    "expiry": dict,
    "far_expiry": dict,
    "entry": dict,
    "skip_events": dict,
    "exit": dict,
    "weekdays": list,
    "legs": list,
    "gates": list,
}
#: The keys a variant may not change, each with the reason a refusal gives.
PROTECTED = {
    "name": "a variant is replayed under its own name",
    "symbol": "another underlying is another automation, on other data",
    "enabled": "switching an automation on is a person's",
    "group": "the group and its budget are a person's",
    "register": "the register entry is a person's",
    "retired": "retiring is a person's",
    "start": "when it starts is a person's",
    "forward": "forward running is a person's",
    "note": "free text, not a setting",
    "size": "size only scales exposure: more net by more risk",
    "limits": "caps only scale exposure: more net by more risk",
}
#: The automation's keys the brief shows the model: its settings, never its note or bookkeeping.
#: Deny by default: a key added to `PROTECTED` is hidden from the model until it is named here.
ARM_KEYS = ("name", "symbol", "size", "limits", *PATCHABLE)
#: The register fields the brief shows: no outcome, no expected figure, no sample.
REGISTER_KEYS = ("title", "status", "side", "structure", "mechanism")
REGISTER_STATUSES = ("declared", "passed", "failed", "no_verdict", "provisional")
#: An earlier variant's fields, and the verdict words it may carry.
EARLIER_KEYS = ("name", "diff", "hypothesis", "verdict")
VERDICT_WORDS = ("survived", "failed", "passed", "no_verdict", "not_testable", "refused", "untested")
COVERED_GRID_KEYS = ("axis", "words", "values")
COVERED_IDEA_KEYS = ("dim", "words", "bins")

#: What the reply must be. Data, so the script's prompt and this check read the same contract.
REPLY_CONTRACT = {
    "variants": [
        {
            "name": "lowercase-with-dashes, at most 40 characters, unique in the reply",
            "diff": "a JSON merge patch over the automation, touching only the patchable keys "
            "(a list such as legs is replaced whole; null removes a key)",
            "hypothesis": f"one line, at most {HYPOTHESIS_MAX} characters: why this should raise the net",
        }
    ],
    "ideas": [{"title": "short", "text": "a change the schema cannot express, for a person to read"}],
    "batch_size": BATCH_SIZE,
}


class InputsError(ValueError):
    pass


canonical = _jsonio.canonical_json
sha256 = _jsonio.canonical_sha256


def _sealed(doc: Mapping[str, Any]) -> str:
    """A document's hash over everything but its own `sha256`."""
    return sha256({k: v for k, v in doc.items() if k != "sha256"})


def _pick(row: Any, keys: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(row, Mapping):
        return {}
    return {k: copy.deepcopy(row[k]) for k in keys if k in row}


def _rows(items: Any, keys: tuple[str, ...], keep) -> list[dict[str, Any]]:
    """Each item of a list cut to `keys`, then shaped by `keep`, which returns the row or None to drop it."""
    out = []
    for item in items if isinstance(items, list) else []:
        row = keep(_pick(item, keys))
        if row is not None:
            out.append(row)
    return out


def _words(value: Any, limit: int) -> str | None:
    return value[:limit] if isinstance(value, str) and value.strip() else None


def _arm(arm: Any) -> dict[str, Any]:
    if not isinstance(arm, Mapping) or not isinstance(arm.get("name"), str):
        raise InputsError("inputs.arm must be the automation's settings, with its name")
    return _pick(arm, ARM_KEYS)


def _schema(schema: Any) -> dict[str, str]:
    fields = schema.get("fields") if isinstance(schema, Mapping) else None
    if not isinstance(fields, Mapping):
        return {}
    return {k: v for k, v in fields.items() if k in ARM_KEYS and isinstance(v, str)}


def _menu(first: str, listed: str, item_ok):
    """A covered row's shaper: its name and words as short text, its list kept only while every item
    is a menu entry (`item_ok`) and the list is short; anything else under it is dropped whole."""

    def shape(row: dict[str, Any]) -> dict[str, Any] | None:
        name = _words(row.get(first), MENU_TEXT_MAX)
        if name is None:
            return None
        out = {first: name}
        if (words := _words(row.get("words"), MENU_TEXT_MAX)) is not None:
            out["words"] = words
        items = row.get(listed)
        if isinstance(items, list) and len(items) <= MENU_ITEMS_MAX and all(item_ok(x) for x in items):
            out[listed] = items
        return out

    return shape


def _setting_value(x: Any) -> bool:
    """A grid axis value is a setting the code fixed (a stop multiple, a minutes count), never a result."""
    return x is None or isinstance(x, (bool, str)) or (isinstance(x, (int, float)) and abs(x) < 10_000)


def _bin_name(x: Any) -> bool:
    return isinstance(x, str) and len(x) <= MENU_TEXT_MAX


def _covered(covered: Any) -> dict[str, list[dict[str, Any]]]:
    covered = covered if isinstance(covered, Mapping) else {}
    return {
        "grid": _rows(covered.get("grid"), COVERED_GRID_KEYS, _menu("axis", "values", _setting_value)),
        "ideas": _rows(covered.get("ideas"), COVERED_IDEA_KEYS, _menu("dim", "bins", _bin_name)),
    }


def _register_row(row: dict[str, Any]) -> dict[str, Any] | None:
    row = {k: w for k, v in row.items() if (w := _words(v, REGISTER_TEXT_MAX)) is not None}
    return row if row.get("status") in REGISTER_STATUSES and row.get("title") else None


def _earlier_row(row: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(row.get("name"), str) or not isinstance(row.get("diff"), Mapping):
        return None
    row["diff"] = {k: x for k, x in row["diff"].items() if k in PATCHABLE}
    row["hypothesis"] = _words(row.get("hypothesis"), HYPOTHESIS_MAX)
    row["verdict"] = row.get("verdict") if row.get("verdict") in VERDICT_WORDS else "untested"
    return row


def _earlier(batches: Any) -> list[dict[str, Any]]:
    out = []
    for b in batches if isinstance(batches, list) else []:
        out += _rows(b.get("variants") if isinstance(b, Mapping) else None, EARLIER_KEYS, _earlier_row)
    return out


def brief(inputs: Mapping[str, Any]) -> dict[str, Any]:
    """What the model reads, from the inputs document, by whitelist at every level."""
    automation = inputs.get("automation")
    if not (isinstance(automation, str) and NAME.match(automation)):
        raise InputsError("inputs.automation must be an automation's name")
    if not (isinstance(inputs.get("run"), str) and inputs["run"]):
        raise InputsError("inputs.run must name the Builder run the variants will be replayed over")
    if not (isinstance(inputs.get("split"), str) and SPLIT.match(inputs["split"])):
        raise InputsError("inputs.split must be the run's fixed split, YYYY-MM-DD")
    arm = _arm(inputs.get("arm"))
    if arm["name"] != automation:
        raise InputsError("inputs.arm is not the automation named")
    doc = {
        "kind": KIND_BRIEF,
        "version": VERSION,
        "automation": automation,
        "run": inputs["run"],
        "split": inputs["split"],
        "arm": arm,
        "patchable": list(PATCHABLE),
        "protected": dict(PROTECTED),
        "schema": _schema(inputs.get("schema")),
        "covered": _covered(inputs.get("covered")),
        "tried": {
            "register": _rows(inputs.get("register"), REGISTER_KEYS, _register_row),
            "earlier": _earlier(inputs.get("earlier")),
        },
        "reply": REPLY_CONTRACT,
    }
    doc["sha256"] = _sealed(doc)
    return doc


def merge_patch(target: Any, patch: Any) -> Any:
    """RFC 7386: objects merge key by key, null removes a key, anything else replaces. The target
    is copied once and never changed."""

    def merge(into: Any, p: Any) -> Any:
        if not isinstance(p, Mapping):
            return copy.deepcopy(p)
        out = into if isinstance(into, dict) else {}
        for k, v in p.items():
            if v is None:
                out.pop(k, None)
            else:
                out[k] = merge(out.get(k), v)
        return out

    return merge(copy.deepcopy(target), patch)


def _contracts(leg: Any) -> int | None:
    """A leg's contracts in either spelling: `qty` (the Builder's), or the signed `side` (the older)."""
    if not isinstance(leg, Mapping):
        return None
    for key, value in (("qty", leg.get("qty")), ("side", leg.get("side"))):
        if isinstance(value, int) and not isinstance(value, bool) and value != 0:
            return abs(value) if key == "side" else value
    return 1 if "qty" not in leg else None


def _scales_exposure(base: Mapping, patched: Mapping) -> bool:
    """Every leg's contracts multiplied by one factor other than 1, whatever else the variant changes:
    more of a trade scores more net and proves nothing, so a variant may change the ratio between
    legs but never the size of them all."""
    a, b = base.get("legs"), patched.get("legs")
    if not (isinstance(a, list) and isinstance(b, list) and a and len(a) == len(b)):
        return False
    ratios = set()
    for x, y in zip(a, b, strict=True):
        qx, qy = _contracts(x), _contracts(y)
        if not (qx and qy and qx > 0 and qy > 0):
            return False
        ratios.add(qy / qx)
    return len(ratios) == 1 and ratios != {1.0}


def _checked(variant: Any, name: str | None, base: Mapping, base_key: str, seen_names: set, seen_arms: set):
    """(why it is refused or None, the automation it makes, that automation's canonical text)."""
    if not isinstance(variant, Mapping):
        return "not_an_object", None, None
    if not (name and VARIANT_NAME.match(name)):
        return "bad_name", None, None
    if name in seen_names:
        return "duplicate_name", None, None
    hypothesis = variant.get("hypothesis")
    if not (isinstance(hypothesis, str) and hypothesis.strip()):
        return "no_hypothesis", None, None
    if len(hypothesis) > HYPOTHESIS_MAX:
        return "hypothesis_too_long", None, None
    diff = variant.get("diff")
    if not (isinstance(diff, Mapping) and diff):
        return "no_diff", None, None
    for k in diff:
        if k in PROTECTED:
            return f"protected_key:{k}", None, None
        if k not in PATCHABLE:
            return f"unknown_key:{k}", None, None
    patched = merge_patch(base, diff)
    for k in diff:
        if k in REQUIRED and k not in patched:
            return f"removes_required:{k}", None, None
        if k in patched and not isinstance(patched[k], SHAPES[k]):
            return f"bad_shape:{k}", None, None
    if not (patched.get("legs") and all(isinstance(leg, Mapping) for leg in patched["legs"])):
        return "bad_shape:legs", None, None
    key = canonical(patched)
    if key == base_key:
        return "no_change", None, None
    if key in seen_arms:
        return "duplicate_in_batch", None, None
    if _scales_exposure(base, patched):
        return "scales_exposure", None, None
    return None, patched, key


def _ideas(items: Any) -> list[dict[str, str]]:
    out = []
    for idea in (items if isinstance(items, list) else [])[:IDEAS_MAX]:
        if not isinstance(idea, Mapping):
            continue
        title, text = _words(idea.get("title"), IDEA_TITLE_MAX), _words(idea.get("text"), IDEA_TEXT_MAX)
        if title and text:
            out.append({"title": title, "text": text})
    return out


def admit(
    raw: str, brief_doc: Mapping[str, Any], *, model: str | None, model_id: str | None, at: str
) -> dict:
    """The batch a reply becomes: every variant admitted or refused with its reason, nothing tested."""
    base = brief_doc["arm"]
    out: dict[str, Any] = {
        "kind": KIND_BATCH,
        "version": VERSION,
        "automation": brief_doc["automation"],
        "run": brief_doc["run"],
        "split": brief_doc["split"],
        "brief_sha256": sha256(brief_doc),
        "base_sha256": sha256(base),
        "raw_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "model": model,
        "model_id": model_id,
        "created_at": at,
        "proposals": [],
        "refused": [],
        "ideas": [],
        "error": None,
    }
    try:
        payload = _reply.locate_json(raw)
    except _reply.ParseError as exc:
        payload = {}
        out["error"] = f"no readable reply: {exc}"
    variants = payload.get("variants")
    if out["error"] is None and not isinstance(variants, list):
        out["error"] = "the reply holds no variants list"
    base_key = canonical(base)
    seen_names: set = set()
    seen_arms: set = set()
    for i, v in enumerate(variants if isinstance(variants, list) else []):
        name = v.get("name") if isinstance(v, Mapping) and isinstance(v.get("name"), str) else None
        why, patched, key = _checked(v, name, base, base_key, seen_names, seen_arms)
        if why is None and len(out["proposals"]) >= BATCH_SIZE:
            why = "over_batch_size"
        if why is not None:
            out["refused"].append({"index": i, "name": name, "reason": why})
            continue
        seen_names.add(name)
        seen_arms.add(key)
        out["proposals"].append(
            {
                "id": f"v{len(out['proposals']) + 1}",
                "name": name,
                "hypothesis": v["hypothesis"].strip(),
                "diff": copy.deepcopy(v["diff"]),
                "arm": patched,
            }
        )
    out["ideas"] = _ideas(payload.get("ideas"))
    out["sha256"] = _sealed(out)
    return out


def intact(doc: Mapping[str, Any]) -> bool:
    """Whether a brief or a batch is as it was built: its own hash still matches."""
    return doc.get("sha256") == _sealed(doc)
