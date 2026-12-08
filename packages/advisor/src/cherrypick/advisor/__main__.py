"""CLI for the advisor's variants (#1548) and scout (#1728), the deterministic half.

    python -m cherrypick.advisor variant-brief --inputs <path> --stamp YYMMDDHHMM
    python -m cherrypick.advisor variant-admit --automation A --stamp YYMMDDHHMM --raw <path>
                                               [--model NAME] [--model-id ID]
    python -m cherrypick.advisor scout-brief --inputs <path> --stamp YYMMDDHHMM
    python -m cherrypick.advisor scout-candidates --raw <path>
    python -m cherrypick.advisor scout-members --raw <path> --structures <path>
    python -m cherrypick.advisor scout-verify --stamp YYMMDDHHMM --raw <path> --checks <path>
                                              [--structures <path>]
    python -m cherrypick.advisor scout-admit --stamp YYMMDDHHMM --raw <path> --checks <path>
                                             --known <path> --verify-raw <path> [--model NAME]
                                             [--model-id ID] [--verifier-model-id ID]
                                             [--verifier-error TEXT] [--usage JSON]
                                             [--verifier-usage JSON] [--structures <path>]

Every verb prints one JSON object on stdout and nothing else: the callers are the variants and scout
scripts (`scripts/advisor_variants.py`, `scripts/advisor_scout.py`), which parse it. Errors come back
as ``{"ok": false, "error": ...}`` with a non-zero exit code, so a caller can branch on either.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from cherrypick.core.clock import now_et
from cherrypick.core.jsonio import write_text_atomic

from cherrypick.advisor import briefs as _briefs
from cherrypick.advisor import paths as _paths
from cherrypick.advisor import scout as _scout
from cherrypick.advisor import variants as _variants


def _bad_stamp(stamp: str) -> dict[str, Any] | None:
    return None if _variants.STAMP.match(stamp or "") else {"ok": False, "error": "stamp must be YYMMDDHHMM"}


def _write_once(path: Path, doc: dict[str, Any]) -> bool:
    """Place `doc` at `path` only if nothing is there: written whole beside it, then hard-linked into
    place, which fails when the name is taken, so two calls racing for one stamp cannot both win.
    False when it was taken."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(doc, indent=2, default=str), encoding="utf-8")
    try:
        os.link(tmp, path)
        return True
    except FileExistsError:
        return False
    finally:
        tmp.unlink(missing_ok=True)


def cmd_variant_brief(args) -> dict[str, Any]:
    """Build one batch's brief from an inputs document and keep it, write-once: it is what the model saw."""
    if bad := _bad_stamp(args.stamp):
        return bad
    inputs = json.loads(Path(args.inputs).read_text(encoding="utf-8"))
    try:
        doc = _variants.brief(inputs)
    except _variants.InputsError as exc:
        return {"ok": False, "error": str(exc)}
    path = _paths.variant_path(doc["automation"], args.stamp, "brief")
    if not _write_once(path, doc):
        return {"ok": False, "error": f"{path.name} is written already: a brief is write-once"}
    return {
        "ok": True,
        "automation": doc["automation"],
        "stamp": args.stamp,
        "brief": str(path),
        "sha256": doc["sha256"],
        "bytes": path.stat().st_size,
    }


def _brief_for_batch(brief_path: Path, batch_path: Path) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The sealed brief a batch is about to be built from: (the brief, None), or ({}, the refusal) when
    there is no brief, the batch is written already, or the brief was changed after it was built."""
    if not brief_path.exists():
        return {}, {"ok": False, "error": f"no brief {brief_path.name}: build it first"}
    if batch_path.exists():
        return {}, {"ok": False, "error": f"{batch_path.name} is written already: a batch is write-once"}
    brief_doc = json.loads(brief_path.read_text(encoding="utf-8"))
    if not _briefs.intact(brief_doc):
        return {}, {"ok": False, "error": f"{brief_path.name} was changed after it was built"}
    return brief_doc, None


def cmd_variant_admit(args) -> dict[str, Any]:
    """Turn the model's reply to a brief into its batch, write-once. A reply with nothing readable is
    still written, with its error, so a failed call is on the record as one. The raw reply is kept
    beside it, and the batch records its hash."""
    if bad := _bad_stamp(args.stamp):
        return bad
    if not _variants.NAME.match(args.automation or ""):
        return {"ok": False, "error": "automation must be an automation's name"}
    brief_path = _paths.variant_path(args.automation, args.stamp, "brief")
    batch_path = _paths.variant_path(args.automation, args.stamp, "batch")
    brief_doc, refused = _brief_for_batch(brief_path, batch_path)
    if refused:
        return refused
    raw = Path(args.raw).read_text(encoding="utf-8", errors="replace")
    at = now_et().isoformat(timespec="seconds")
    batch = _variants.admit(raw, brief_doc, model=args.model, model_id=args.model_id, at=at)
    if not _write_once(batch_path, batch):
        return {"ok": False, "error": f"{batch_path.name} is written already: a batch is write-once"}
    # Only the call that placed the batch keeps its raw reply, so the two always match (`raw_sha256`).
    write_text_atomic(_paths.variant_path(args.automation, args.stamp, "raw"), raw)
    return {
        "ok": batch["error"] is None,
        "automation": args.automation,
        "stamp": args.stamp,
        "batch": str(batch_path),
        "proposals": [{"id": p["id"], "name": p["name"]} for p in batch["proposals"]],
        "refused": batch["refused"],
        "ideas": len(batch["ideas"]),
        "error": batch["error"],
    }


def _earlier_candidates() -> list[dict[str, Any]]:
    """Every candidate an earlier scout batch admitted, by name and title, a share signal's members once
    by their family's name: the brief lists them so a model does not bring the same one back. A batch
    that is unreadable or was changed is skipped."""
    out: list[dict[str, Any]] = []
    seen: set = set()
    directory = _paths.scout_dir()
    for path in sorted(directory.glob("scout-*.json")) if directory.exists() else []:
        if path.name.endswith(".brief.json"):
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if doc.get("kind") != _scout.KIND_BATCH or not _scout.intact(doc):
            continue
        for c in doc.get("candidates") or []:
            name = c.get("family") or c.get("name")
            if c.get("family") and (path.name, name) in seen:
                continue
            seen.add((path.name, name))
            out.append({"name": name, "title": c.get("title")})
    return out


def cmd_scout_brief(args) -> dict[str, Any]:
    """Build one scout batch's brief from an inputs document and keep it, write-once."""
    if bad := _bad_stamp(args.stamp):
        return bad
    inputs = json.loads(Path(args.inputs).read_text(encoding="utf-8"))
    try:
        doc = _scout.brief({**inputs, "earlier": _earlier_candidates()})
    except _scout.InputsError as exc:
        return {"ok": False, "error": str(exc)}
    path = _paths.scout_path(args.stamp, "brief")
    if not _write_once(path, doc):
        return {"ok": False, "error": f"{path.name} is written already: a brief is write-once"}
    return {
        "ok": True,
        "stamp": args.stamp,
        "brief": str(path),
        "sha256": doc["sha256"],
        "bytes": path.stat().st_size,
    }


def cmd_scout_candidates(args) -> dict[str, Any]:
    """A reply's candidates that pass its own checks, for the script to ask the module's check about.
    Writes nothing."""
    raw = Path(args.raw).read_text(encoding="utf-8", errors="replace")
    return {"ok": True, **_scout.candidates(raw)}


def cmd_scout_members(args) -> dict[str, Any]:
    """The members of the reply's `shares` candidates the automations module built (`--structures`),
    each with the name and trade hash the script asks the module's check about. Writes nothing."""
    raw = Path(args.raw).read_text(encoding="utf-8", errors="replace")
    try:
        structures = _json_object(args.structures, "structures")
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "members": _scout.members(raw, structures)}


def cmd_scout_verify(args) -> dict[str, Any]:
    """What the verifier is asked about the candidates the module's check passed (`--checks`), in the
    reply's own words, with the sealed brief's schema. Writes nothing."""
    if bad := _bad_stamp(args.stamp):
        return bad
    brief_doc, refused = _brief_for_batch(
        _paths.scout_path(args.stamp, "brief"), _paths.scout_path(args.stamp, "batch")
    )
    if refused:
        return refused
    checks = json.loads(Path(args.checks).read_text(encoding="utf-8"))
    if not isinstance(checks, dict):
        return {"ok": False, "error": "checks must be an object by name"}
    raw = Path(args.raw).read_text(encoding="utf-8", errors="replace")
    try:
        structures = _json_object(args.structures, "structures")
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "request": _scout.verify_request(raw, brief_doc, checks, structures)}


def _json_object(path: str | None, what: str) -> dict | None:
    if not path:
        return None
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if doc is not None and not isinstance(doc, dict):
        raise ValueError(f"{what} must be an object")
    return doc


def cmd_scout_admit(args) -> dict[str, Any]:
    """Turn the model's reply to a scout brief into its batch, write-once, with the module's check of
    each candidate (`--checks`), the trade hashes saved on this machine (`--known`) and the verifier's
    reply (`--verify-raw`; `--verifier-error` when its call failed). The raw reply is kept beside it.
    `--structures` is what the automations module built for each `shares` candidate and the settings
    it built them from. `ok` is false when either the reply or the verifier's is unreadable; the batch
    is written anyway."""
    if bad := _bad_stamp(args.stamp):
        return bad
    brief_path = _paths.scout_path(args.stamp, "brief")
    batch_path = _paths.scout_path(args.stamp, "batch")
    brief_doc, refused = _brief_for_batch(brief_path, batch_path)
    if refused:
        return refused
    checks = json.loads(Path(args.checks).read_text(encoding="utf-8"))
    known = json.loads(Path(args.known).read_text(encoding="utf-8"))
    if not isinstance(checks, dict) or not isinstance(known, dict) or not isinstance(known.get("shas"), list):
        return {"ok": False, "error": "checks must be an object by name, known an object with shas"}
    try:
        usage = _json_object(args.usage, "usage")
        verifier_usage = _json_object(args.verifier_usage, "verifier usage")
        structures = _json_object(args.structures, "structures")
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    raw = Path(args.raw).read_text(encoding="utf-8", errors="replace")
    verify_raw = Path(args.verify_raw).read_text(encoding="utf-8", errors="replace")
    at = now_et().isoformat(timespec="seconds")
    batch = _scout.admit(
        raw,
        brief_doc,
        checks=checks,
        known=set(known["shas"]),
        model=args.model,
        model_id=args.model_id,
        at=at,
        usage=usage,
        verify_raw=verify_raw,
        verifier_model_id=args.verifier_model_id,
        verifier_error=args.verifier_error,
        verifier_usage=verifier_usage,
        structures=structures,
    )
    if not _write_once(batch_path, batch):
        return {"ok": False, "error": f"{batch_path.name} is written already: a batch is write-once"}
    write_text_atomic(_paths.scout_path(args.stamp, "raw"), raw)
    return {
        "ok": batch["error"] is None and batch["verifier"]["error"] is None,
        "stamp": args.stamp,
        "batch": str(batch_path),
        "candidates": [{"id": c["id"], "name": c["name"]} for c in batch["candidates"]],
        "refused": batch["refused"],
        "ideas": len(batch["ideas"]),
        "error": batch["error"],
        "verifier_error": batch["verifier"]["error"],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cherrypick.advisor", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_vbrief = sub.add_parser("variant-brief", help="build one variant batch's brief, write-once (#1548)")
    p_vbrief.add_argument("--inputs", required=True, help="the inputs document (JSON)")
    p_vbrief.add_argument("--stamp", required=True, help="YYMMDDHHMM, naming the batch")
    p_vbrief.set_defaults(func=cmd_variant_brief)

    p_vadmit = sub.add_parser("variant-admit", help="turn a model's reply into its variant batch, write-once")
    p_vadmit.add_argument("--automation", required=True)
    p_vadmit.add_argument("--stamp", required=True)
    p_vadmit.add_argument("--raw", required=True, help="the model's raw reply")
    p_vadmit.add_argument("--model", default=None, help="the model name the script asked for")
    p_vadmit.add_argument(
        "--model-id", dest="model_id", default=None, help="the exact model id that answered"
    )
    p_vadmit.set_defaults(func=cmd_variant_admit)

    p_sbrief = sub.add_parser("scout-brief", help="build one scout batch's brief, write-once (#1728)")
    p_sbrief.add_argument("--inputs", required=True, help="the inputs document (JSON)")
    p_sbrief.add_argument("--stamp", required=True, help="YYMMDDHHMM, naming the batch")
    p_sbrief.set_defaults(func=cmd_scout_brief)

    p_scand = sub.add_parser("scout-candidates", help="a reply's candidates that pass its own checks")
    p_scand.add_argument("--raw", required=True, help="the model's raw reply")
    p_scand.set_defaults(func=cmd_scout_candidates)

    p_smembers = sub.add_parser("scout-members", help="the members of the reply's share signals to check")
    p_smembers.add_argument("--raw", required=True, help="the model's raw reply")
    p_smembers.add_argument("--structures", required=True, help="what the automations module built (JSON)")
    p_smembers.set_defaults(func=cmd_scout_members)

    p_sverify = sub.add_parser("scout-verify", help="what the verifier is asked; writes nothing")
    p_sverify.add_argument("--stamp", required=True)
    p_sverify.add_argument("--raw", required=True, help="the model's raw reply")
    p_sverify.add_argument("--checks", required=True, help="the module's check of each candidate, by name")
    p_sverify.add_argument(
        "--structures",
        default=None,
        help="what the automations module built for each shares candidate (JSON)",
    )
    p_sverify.set_defaults(func=cmd_scout_verify)

    p_sadmit = sub.add_parser("scout-admit", help="turn a model's reply into its scout batch, write-once")
    p_sadmit.add_argument("--stamp", required=True)
    p_sadmit.add_argument("--raw", required=True, help="the model's raw reply")
    p_sadmit.add_argument("--checks", required=True, help="the module's check of each candidate, by name")
    p_sadmit.add_argument("--known", required=True, help="the trade hashes saved on this machine")
    p_sadmit.add_argument("--model", default=None, help="the model name the script asked for")
    p_sadmit.add_argument("--usage", default=None, help="what the model's call reported it used (JSON)")
    p_sadmit.add_argument("--verify-raw", dest="verify_raw", required=True, help="the verifier's raw reply")
    p_sadmit.add_argument("--verifier-model-id", dest="verifier_model_id", default=None)
    p_sadmit.add_argument(
        "--verifier-error", dest="verifier_error", default=None, help="its call failed: why"
    )
    p_sadmit.add_argument("--verifier-usage", dest="verifier_usage", default=None, help="its usage (JSON)")
    p_sadmit.add_argument(
        "--model-id", dest="model_id", default=None, help="the exact model id that answered"
    )
    p_sadmit.add_argument(
        "--structures",
        default=None,
        help="what the automations module built for each shares candidate (JSON)",
    )
    p_sadmit.set_defaults(func=cmd_scout_admit)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = args.func(args)
    except Exception as exc:  # one JSON contract on stdout, success or failure
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 1
    print(json.dumps(result, indent=2, default=str))
    return 0 if result.get("ok", False) else 1


if __name__ == "__main__":
    sys.exit(main())
