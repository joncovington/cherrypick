"""CLI for the AI advisor's deterministic half.

    python -m cherrypick.advisor init-db
    python -m cherrypick.advisor factpack --slot {open,am1,am2,midday,pm1,pm2,close,deep}
                                          [--session YYYY-MM-DD]
    python -m cherrypick.advisor admit --slot S --raw <path> [--session YYYY-MM-DD]
    python -m cherrypick.advisor enact [--session YYYY-MM-DD]
    python -m cherrypick.advisor verdicts [--session YYYY-MM-DD]
    python -m cherrypick.advisor status [--session YYYY-MM-DD]
    python -m cherrypick.advisor propose --module M --name N --param KEY=VALUE [--param ...]
                                         --hypothesis TEXT --success-metric TEXT [--sessions N]
    python -m cherrypick.advisor kill <experiment_id>
    python -m cherrypick.advisor activate <experiment_id>
    python -m cherrypick.advisor dismiss <proposal_id>
    python -m cherrypick.advisor variant-brief --inputs <path> --stamp YYMMDDHHMM
    python -m cherrypick.advisor variant-admit --automation A --stamp YYMMDDHHMM --raw <path>
                                               [--model NAME] [--model-id ID]

Every verb prints one JSON object on stdout and nothing else: the callers are
``scripts/advisor_checkpoint.py``, the variants script (#1548) and the console, all of which parse
it. Errors come back as
``{"ok": false, "error": ...}`` with a non-zero exit code, so a caller can branch on either.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from cherrypick.core.jsonio import write_text_atomic

from cherrypick.advisor import clock as _clock
from cherrypick.advisor import enact as _enact
from cherrypick.advisor import enactment as _enactment
from cherrypick.advisor import experiments as _experiments
from cherrypick.advisor import factpack as _factpack
from cherrypick.advisor import paths as _paths
from cherrypick.advisor import proposals as _proposals
from cherrypick.advisor import settings as _settings
from cherrypick.advisor import store as _store
from cherrypick.advisor import variants as _variants
from cherrypick.advisor import verdicts as _verdicts


def _session(args) -> str:
    return args.session or _clock.session_today()


def cmd_init_db(args) -> dict[str, Any]:
    conn = _store.connect()
    tables = [
        r["name"]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name").fetchall()
    ]
    conn.close()
    return {
        "ok": True,
        "db": str(_paths.db_path()),
        "tables": tables,
        "schema_version": _store.SCHEMA_VERSION,
    }


def cmd_factpack(args) -> dict[str, Any]:
    session = _session(args)
    modules = [m.strip() for m in args.modules.split(",")] if args.modules else None
    warnings: list[str] = []

    def _warn(message: str) -> None:
        warnings.append(message)
        _factpack._warn_stderr(message)

    path = _factpack.write(session, args.slot, modules, warn=_warn)
    size = path.stat().st_size
    # The budget travels with the pack rather than living only in a test. The test measures a seeded
    # fixture, which is how the real deep pack grew from 250KB to 731KB across nine sessions with
    # nothing reporting it; `scripts/advisor_checkpoint.py` already reads this response.
    ceiling = _factpack.DEEP_MAX_BYTES if args.slot == _factpack.DEEP_SLOT else _factpack.LIGHT_MAX_BYTES
    return {
        "ok": True,
        "session": session,
        "slot": args.slot,
        "pack": str(path),
        "bytes": size,
        "budget": {
            "ceiling": ceiling,
            "over_budget": size > ceiling,
            "ratio": round(size / ceiling, 2),
            "warning": warnings[0] if warnings else None,
        },
    }


def cmd_admit(args) -> dict[str, Any]:
    """Parse a raw reply and record every proposal in it — admitted, queued or rejected.

    A reply that holds no readable JSON is a failed checkpoint, not a crash: the checkpoint row is
    written with the error so the ok rate stays honest, and the raw text is already on disk.
    """
    session = _session(args)
    # The freeze lives HERE, not only in the checkpoint script (2026-09-12): the console and any
    # operator re-run reach this verb directly, and a second admission of the same slot used to
    # re-record every proposal and queue a duplicate experiment behind the first.
    if _paths.checkpoint_path(session, args.slot).exists() and not getattr(args, "force", False):
        return {
            "ok": False,
            "session": session,
            "slot": args.slot,
            "skipped": "slot already recorded (frozen); pass --force",
        }
    raw = Path(args.raw).read_text(encoding="utf-8", errors="replace")
    conn = _store.connect()
    try:
        try:
            reply = _proposals.parse(raw)
        except _proposals.ParseError as exc:
            _store.record_checkpoint(
                conn,
                session=session,
                slot=args.slot,
                model=args.model,
                model_id=getattr(args, "model_id", None),
                ok=False,
                error=str(exc),
                raw_path=args.raw,
            )
            return {"ok": False, "session": session, "slot": args.slot, "error": str(exc)}

        return _experiments.admit_reply(
            conn,
            session=session,
            slot=args.slot,
            reply=reply,
            model=args.model,
            model_id=getattr(args, "model_id", None),
            pack_path=str(_paths.pack_path(session, args.slot)),
            raw_path=args.raw,
        )
    finally:
        conn.close()


def _parse_param(text: str) -> tuple[str, Any]:
    """`KEY=VALUE`, the value read as JSON when it parses (`true`, `0.95`, `"13:30"`), else as text."""
    key, sep, raw = text.partition("=")
    if not sep or not key.strip():
        raise ValueError(f"--param must be KEY=VALUE, got {text!r}")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        value = raw
    return key.strip(), value


def cmd_propose(args) -> dict[str, Any]:
    """A person proposes an experiment, through the SAME admission a model proposal takes.

    Until 2026-09-29 only the model could start one (a reply admitted at a checkpoint), so a person
    with a question had to hand-write a model-shaped reply and `admit` it -- which recorded a
    checkpoint row with no model behind it and skewed the checkpoint ok-rate and the attribution of
    every experiment to a model. This calls `admit_spec` directly, so the bounds, the cap/queue, the
    dedup and the experiment's own book are exactly a model proposal's; it writes no checkpoint row,
    and journals `proposed_by_human` so the experiment's record says who asked. It can never reach
    past the module's declared `advice.bounds` -- the validator is the one enact uses.
    """
    session = _session(args)
    params = dict(_parse_param(p) for p in args.param)
    conn = _store.connect()
    try:
        result = _experiments.admit_spec(
            conn,
            session=session,
            module=args.module,
            params=params,
            name=args.name,
            hypothesis=args.hypothesis,
            success_metric=args.success_metric,
            sessions=args.sessions,
            dedup=True,
        )
        if result.get("ok") and not result.get("already_admitted"):
            _store.journal(
                conn,
                result["experiment_id"],
                "proposed_by_human",
                session=session,
                detail={"params": params, "note": args.note} if args.note else {"params": params},
            )
        return {"session": session, "module": args.module, **result}
    finally:
        conn.close()


def cmd_checkpoint_failed(args) -> dict[str, Any]:
    """Record a slot whose model call never produced a reply (timeout, non-zero exit, no `claude`
    on PATH, nothing on stdout). Until 2026-09-12 only a reply that failed to PARSE left a row, so
    the more common failure read as a slot that never ran -- and `status`'s ok-rate could not see
    it. The slot stays re-runnable: no summary file is written, so the freeze does not engage."""
    session = _session(args)
    conn = _store.connect()
    try:
        checkpoint_id = _store.record_checkpoint(
            conn,
            session=session,
            slot=args.slot,
            model=args.model,
            model_id=getattr(args, "model_id", None),
            ok=False,
            error=args.error,
            pack_path=str(_paths.pack_path(session, args.slot)),
        )
        return {
            "ok": True,
            "session": session,
            "slot": args.slot,
            "checkpoint_id": checkpoint_id,
            "error": args.error,
        }
    finally:
        conn.close()


def cmd_enact(args) -> dict[str, Any]:
    session = _session(args)
    modules = [m.strip() for m in args.modules.split(",")] if args.modules else None
    conn = _store.connect()
    try:
        return _enact.run(conn, session, modules=modules)
    finally:
        conn.close()


def cmd_recount(args) -> dict[str, Any]:
    """Re-derive sessions_run for every active experiment from what the loops actually recorded.

    Read-only without --apply, on purpose: this rewrites the denominator every verdict is judged
    against, and it should be read before it is run.
    """
    conn = _store.connect()
    try:
        return _enactment.recount(conn, apply=bool(args.apply))
    finally:
        conn.close()


def cmd_enactment(args) -> dict[str, Any]:
    """Which modules applied the artifact issued for a session, and which did not."""
    return {"ok": True, "session": _session(args), "modules": _enactment.audit(_session(args))}


def cmd_verdicts(args) -> dict[str, Any]:
    """The computed comparison for every experiment that has one — no model involved."""
    conn = _store.connect()
    try:
        bodies = [
            # Each experiment judged by its own module's configured rule, matching what the fact
            # pack shows the model and what expiry stores.
            _verdicts.for_experiment(e, rule=_settings.calibration_rule(e["module"]) or None)
            for e in _store.experiments(conn)
            if e["status"] in (_experiments.STATUS_ACTIVE, _experiments.STATUS_EXPIRED)
        ]
    finally:
        conn.close()
    return {"ok": True, "session": _session(args), "verdicts": bodies}


def cmd_kill(args) -> dict[str, Any]:
    conn = _store.connect()
    try:
        return _experiments.kill(conn, args.experiment_id, session=_clock.session_today(), reason=args.reason)
    finally:
        conn.close()


def cmd_activate(args) -> dict[str, Any]:
    conn = _store.connect()
    try:
        return _experiments.activate(conn, args.experiment_id, session=_clock.session_today())
    finally:
        conn.close()


def cmd_dismiss(args) -> dict[str, Any]:
    conn = _store.connect()
    try:
        return _experiments.dismiss(conn, int(args.proposal_id))
    finally:
        conn.close()


def cmd_backtest_requests(args) -> dict[str, Any]:
    """The queued (or all) backtest specs, for packages/backtest's runner to pick up."""
    conn = _store.connect()
    try:
        return {"ok": True, "requests": _store.backtest_requests(conn, args.status)}
    finally:
        conn.close()


def cmd_backtest_result(args) -> dict[str, Any]:
    """Record one request's design-window result (written by packages/backtest's runner)."""
    import pathlib

    result = json.loads(pathlib.Path(args.result_file).read_text(encoding="utf-8"))
    conn = _store.connect()
    try:
        ok = _store.record_backtest_result(
            conn, int(args.id), status=args.status, run_id=args.run_id, result=result
        )
        conn.commit()
        return {"ok": ok, "id": int(args.id)}
    finally:
        conn.close()


def cmd_status(args) -> dict[str, Any]:
    conn = _store.connect()
    session = args.session
    checkpoints = _store.rows(
        conn,
        "SELECT session, slot, model, ok, error, created_at FROM checkpoints"
        + (" WHERE session = ?" if session else "")
        + " ORDER BY session DESC, slot LIMIT 20",
        (session,) if session else (),
    )
    active = _store.experiments(conn, status="active")
    queued = _store.experiments(conn, status="queued")
    conn.close()

    def brief(e: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": e["id"],
            "module": e["module"],
            "base_profile": e["base_profile"],
            "params": json.loads(e["params_json"]),
            "sessions_run": e["sessions_run"],
            "expires_after_sessions": e["expires_after_sessions"],
            "activated_session": e.get("activated_session"),
            "held_because": e.get("held_because"),
        }

    return {
        "ok": True,
        "db": str(_paths.db_path()),
        "checkpoints": checkpoints,
        "active": [brief(e) for e in active],
        "queued": [brief(e) for e in queued],
    }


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
    at = _clock.now_et().isoformat(timespec="seconds")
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

    p_init = sub.add_parser("init-db", help="create or migrate advisor.db (idempotent)")
    p_init.set_defaults(func=cmd_init_db)

    p_pack = sub.add_parser("factpack", help="build one deterministic fact pack")
    p_pack.add_argument("--slot", required=True, choices=list(_factpack.SLOTS))
    p_pack.add_argument("--session", help="ISO date; defaults to today (ET)")
    p_pack.add_argument("--modules", help="csv subset of the modules the advisor covers (bounds.MODULES)")
    p_pack.set_defaults(func=cmd_factpack)

    p_admit = sub.add_parser("admit", help="parse a raw model reply and record its proposals")
    p_admit.add_argument("--slot", required=True, choices=list(_factpack.SLOTS))
    p_admit.add_argument("--session", help="ISO date; defaults to today (ET)")
    p_admit.add_argument("--raw", required=True, help="path to the raw reply text")
    p_admit.add_argument("--model", help="which model produced it (recorded, never used to decide)")
    p_admit.add_argument(
        "--model-id", dest="model_id", help="the exact model id the CLI resolved the alias to"
    )
    p_admit.add_argument("--force", action="store_true", help="re-admit a slot that is already recorded")
    p_admit.set_defaults(func=cmd_admit)

    p_propose = sub.add_parser(
        "propose", help="a person proposes an experiment (same bounds and admission as a model's)"
    )
    p_propose.add_argument("--module", required=True)
    p_propose.add_argument("--name", required=True, help="the experiment's name; its book is advised:<slug>")
    p_propose.add_argument(
        "--param", action="append", required=True, help="KEY=VALUE (JSON value when it parses); repeatable"
    )
    p_propose.add_argument("--hypothesis", required=True)
    p_propose.add_argument("--success-metric", dest="success_metric", required=True)
    p_propose.add_argument("--sessions", type=int, help="length; clamped to the advisor's min/max")
    p_propose.add_argument("--note", help="why a person proposed it (journaled)")
    p_propose.add_argument("--session", help="ISO date; defaults to today (ET)")
    p_propose.set_defaults(func=cmd_propose)

    p_failed = sub.add_parser("checkpoint-failed", help="record a slot whose model call produced no reply")
    p_failed.add_argument("--slot", required=True, choices=list(_factpack.SLOTS))
    p_failed.add_argument("--session", help="ISO date; defaults to today (ET)")
    p_failed.add_argument("--error", required=True, help="what failed, verbatim")
    p_failed.add_argument("--model", help="the alias the slot was configured with")
    p_failed.add_argument("--model-id", dest="model_id", help="the exact model id, when known")
    p_failed.set_defaults(func=cmd_checkpoint_failed)

    p_enact = sub.add_parser("enact", help="issue the next session's advice for active experiments")
    p_enact.add_argument("--session", help="ISO date; defaults to today (ET)")
    p_enact.add_argument("--modules", help="csv subset of the modules the advisor covers (bounds.MODULES)")
    p_enact.set_defaults(func=cmd_enact)

    p_recount = sub.add_parser(
        "recount", help="re-derive sessions_run from what the loops recorded (read-only by default)"
    )
    p_recount.add_argument("--apply", action="store_true", help="write the corrected counts")
    p_recount.set_defaults(func=cmd_recount)

    p_enacted = sub.add_parser("enactment", help="did each module apply the artifact issued for a session?")
    p_enacted.add_argument("--session", help="ISO date; defaults to today (ET)")
    p_enacted.set_defaults(func=cmd_enactment)

    p_verdicts = sub.add_parser("verdicts", help="computed advised-vs-base comparisons")
    p_verdicts.add_argument("--session", help="ISO date; defaults to today (ET)")
    p_verdicts.set_defaults(func=cmd_verdicts)

    p_kill = sub.add_parser("kill", help="stop an experiment tonight")
    p_kill.add_argument("experiment_id")
    p_kill.add_argument(
        "--reason",
        default="killed by user",
        help="journaled with the kill — a retired stream keeps its written verdict",
    )
    p_kill.set_defaults(func=cmd_kill)

    p_activate = sub.add_parser(
        "activate", help="release a queued experiment the pause held (refused while still paused)"
    )
    p_activate.add_argument("experiment_id")
    p_activate.set_defaults(func=cmd_activate)

    p_dismiss = sub.add_parser("dismiss", help="mark a proposal dismissed by the user")
    p_dismiss.add_argument("proposal_id")
    p_dismiss.set_defaults(func=cmd_dismiss)

    p_btq = sub.add_parser(
        "backtest-requests", help="backtest specs the model proposed (for packages/backtest)"
    )
    p_btq.add_argument("--status", default="queued", help="queued|done|refused (default queued)")
    p_btq.set_defaults(func=cmd_backtest_requests)

    p_btr = sub.add_parser("backtest-result", help="record a backtest spec's design-window result")
    p_btr.add_argument("--id", required=True)
    p_btr.add_argument("--status", choices=("done", "refused"), required=True)
    p_btr.add_argument("--run-id", dest="run_id", default=None)
    p_btr.add_argument("--result-file", dest="result_file", required=True)
    p_btr.set_defaults(func=cmd_backtest_result)

    p_status = sub.add_parser("status", help="checkpoints, experiments, and what is queued")
    p_status.add_argument("--session", help="ISO date; defaults to every recent session")
    p_status.set_defaults(func=cmd_status)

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
