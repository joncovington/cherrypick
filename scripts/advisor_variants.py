#!/usr/bin/env python3
"""Ask a model for variants of one saved automation (#1548): the advisor's one AI touchpoint for them.

Deliberately NOT a package, as `advisor_checkpoint.py` is not: a script the queue runs cannot be
imported by a loop, and no package acquires a model client. Everything deterministic is elsewhere and
driven by subprocess:

1. **The inputs** come from the backtest (`packages/backtest/scripts/variant_replay.py inputs`): the
   automation as its Builder run stored it, its schema in words, what the settings grid and idea search
   already try, and every variant already replayed on it with its design-part word. The register's rows
   for the automation come from the orchestrator (`run.py register-rows --setup <name>`).
2. **The brief** is the advisor's (`python -m cherrypick.advisor variant-brief`), built from those
   inputs by whitelist and sealed. No figure from any run can reach the model through it.
3. **The model** gets the brief on stdin and no tools at all (`_common.run_claude_json`, the fence the
   checkpoint uses): no file, shell, browser or MCP server. The exact model that answered is recorded.
4. **The batch** is the advisor's (`variant-admit`): the reply parsed, each variant admitted or refused
   with its reason, written once beside its brief. Nothing is tested here; the backtest's
   `variant_replay.py run` replays the batch as the next step, and judges it.

The script writes nothing of its own beyond a temporary copy of the inputs and the reply, which the
advisor's verbs read. Every failure is a JSON envelope with `ok` false and exit code 1, so the queue
row after it (the replay) does not start.

Usage:
    python scripts/advisor_variants.py --name iron-fly-1000 --run builder-iron-fly-1000-2611180930
                                       [--stamp YYMMDDHHMM] [--model NAME] [--timeout SECONDS]
                                       [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

# scripts/_common.py, beside this file (a test loading this script by path has no scripts/ on sys.path).
_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import _common  # noqa: E402

ET = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parents[1]
VARIANT_REPLAY = ROOT / "packages" / "backtest" / "scripts" / "variant_replay.py"
ORCHESTRATOR = ROOT / "packages" / "orchestrator" / "run.py"
TIMEOUT_SECONDS = 600
STEP_TIMEOUT = 300

PROMPT = """You propose variants of one saved options automation, for a backtest to test. The JSON on
stdin is your brief: the automation's settings (`arm`), the keys you may change (`patchable`) and those
you may not (`protected`, each with why), the schema in words (`schema`), what the settings grid and the
idea search already try (`covered`), and what was already tried on this automation (`tried`).

You have no tools and no results. No figure from any backtest of this automation is in the brief, on
purpose: a proposal made before any result is read keeps the count of what was tried honest. Reason
from the rules and from how options of this kind behave.

Each variant is one change the schema can express, written as a JSON merge patch over the automation
(an object merges key by key, null removes a key, a list such as `legs` is replaced whole). Change only
the patchable keys. Make each variant one idea, with a one-line hypothesis of why it should raise the
net after fees and slippage. Do not repeat what the grid or the idea search already try, or anything
under `tried`. A change of size or caps, or one that multiplies every leg by the same factor, only
scales exposure and is refused. A change the schema cannot express goes under `ideas`, for a person.

Reply with ONE JSON object and nothing else, in the shape of the brief's `reply`, with at most
`reply.batch_size` variants."""


def _envelope(payload: dict) -> int:
    print(json.dumps(payload, indent=2))
    return 0 if payload.get("ok") else 1


def _inputs(name: str, run: str) -> tuple[dict | None, str | None]:
    """The inputs document: the backtest's part, with the register's rows for the automation."""
    doc, error = _common.run_json(
        [sys.executable, str(VARIANT_REPLAY), "inputs", "--name", name, "--run", run],
        label="variant_replay inputs",
        timeout=STEP_TIMEOUT,
    )
    if error or doc is None or doc.get("ok") is False:
        return None, error or (doc or {}).get("error") or "variant_replay inputs failed"
    if doc.get("automation") != name or doc.get("run") != run or not isinstance(doc.get("arm"), dict):
        return None, "variant_replay inputs gave no inputs for this automation and run"
    register, error = _common.run_json(
        [sys.executable, str(ORCHESTRATOR), "register-rows", "--setup", name],
        label="register-rows",
        timeout=STEP_TIMEOUT,
    )
    if error or not (register or {}).get("ok"):
        return None, error or (register or {}).get("error") or "register-rows failed"
    return {**doc, "register": register.get("rows") or []}, None


def _advisor(*argv: str) -> tuple[dict | None, str | None]:
    doc, error = _common.run_json(
        [sys.executable, "-m", "cherrypick.advisor", *argv], label=f"advisor {argv[0]}", timeout=STEP_TIMEOUT
    )
    if error or not (doc or {}).get("ok"):
        return doc, error or (doc or {}).get("error") or f"advisor {argv[0]} failed"
    return doc, None


def _attempt(args, stamp: str, inputs: dict, tmp: Path) -> dict:
    """Brief, model, batch: the envelope's fields, `error` set at the first step that failed."""
    out: dict = {}
    inputs_path = tmp / "inputs.json"
    inputs_path.write_text(json.dumps(inputs), encoding="utf-8")
    built, error = _advisor("variant-brief", "--inputs", str(inputs_path), "--stamp", stamp)
    if error or not built.get("brief"):
        return {"error": error or "advisor variant-brief named no brief"}
    out["brief"] = built["brief"]
    try:
        brief_text = Path(out["brief"]).read_text(encoding="utf-8")
    except OSError as exc:
        return {**out, "error": f"brief unreadable: {type(exc).__name__}: {exc}"}
    reply, model_id, error = _common.run_claude_json(
        brief_text, prompt=PROMPT, model=args.model, timeout=args.timeout
    )
    out["model_id"] = model_id
    if reply is None:
        return {**out, "error": error or "claude produced nothing"}
    raw_path = tmp / "reply.txt"
    raw_path.write_text(reply, encoding="utf-8")
    admit = ["variant-admit", "--automation", args.name, "--stamp", stamp, "--raw", str(raw_path)]
    if args.model:
        admit += ["--model", args.model]
    if model_id:
        admit += ["--model-id", model_id]
    admitted, error = _advisor(*admit)
    if admitted is not None:
        out.update(
            batch=admitted.get("batch"),
            proposals=admitted.get("proposals") or [],
            refused=admitted.get("refused") or [],
            ideas=admitted.get("ideas") or 0,
        )
    return {**out, "error": error} if error else out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--name", required=True, help="the saved automation")
    ap.add_argument("--run", required=True, help="the Builder run the variants will be replayed over")
    ap.add_argument("--stamp", default=None, help="YYMMDDHHMM naming the batch; default now (ET)")
    ap.add_argument("--model", default=None, help="model name; comes from config, never from code")
    ap.add_argument("--timeout", type=int, default=TIMEOUT_SECONDS)
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="read the inputs, print them and the prompt, write nothing and ask no model",
    )
    args = ap.parse_args(argv)
    stamp = args.stamp or datetime.now(ET).strftime("%y%m%d%H%M")
    result: dict = {"ok": True, "automation": args.name, "run": args.run, "stamp": stamp, "model": args.model}
    inputs, error = _inputs(args.name, args.run)
    if error:
        return _envelope({**result, "ok": False, "error": error})
    if args.dry_run:
        print(f"--- prompt ---\n{PROMPT}\n--- inputs ---\n{json.dumps(inputs, indent=2)}")
        return 0
    with tempfile.TemporaryDirectory(prefix="advisor-variants-") as tmp:
        result.update(_attempt(args, stamp, inputs, Path(tmp)))
    return _envelope({**result, "ok": "error" not in result})


if __name__ == "__main__":
    sys.exit(main())
