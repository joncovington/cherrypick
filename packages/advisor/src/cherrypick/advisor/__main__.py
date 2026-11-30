"""CLI for the advisor's variants (#1548), the deterministic half.

    python -m cherrypick.advisor variant-brief --inputs <path> --stamp YYMMDDHHMM
    python -m cherrypick.advisor variant-admit --automation A --stamp YYMMDDHHMM --raw <path>
                                               [--model NAME] [--model-id ID]

Every verb prints one JSON object on stdout and nothing else: the caller is the variants script
(`scripts/advisor_variants.py`), which parses it. Errors come back as ``{"ok": false, "error": ...}``
with a non-zero exit code, so a caller can branch on either.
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

from cherrypick.advisor import paths as _paths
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
    if not brief_path.exists():
        return {"ok": False, "error": f"no brief {brief_path.name}: build it first"}
    if batch_path.exists():
        return {"ok": False, "error": f"{batch_path.name} is written already: a batch is write-once"}
    brief_doc = json.loads(brief_path.read_text(encoding="utf-8"))
    if not _variants.intact(brief_doc):
        return {"ok": False, "error": f"{brief_path.name} was changed after it was built"}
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
