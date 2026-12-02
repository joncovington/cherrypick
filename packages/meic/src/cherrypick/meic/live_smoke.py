#!/usr/bin/env python3
"""User-supervised DRY-RUN smoke of the core.broker write path — the phase-5 gate.

Builds a real 0DTE iron-condor order from live chains and submits it through
`tt.py execute_trade` **without** `--live`: tastytrade's dry-run endpoint runs the real
preflight against the real (designated) account — auth, order validation, margin /
buying-power effect, and the account deploy-limit governor verdict — but places nothing.
This is the one step of live enablement that can't be simulated: its whole point is
verifying our order construction and the broker's real responses agree BEFORE any live
loop is built on those assumptions.

What this harness will never do:
  - pass `--live` (there is no code path here that can);
  - require or touch `enable_live_trading` (it should stay false throughout);
  - write to any DB, config, or state.

Run it during regular hours on a trading day (0DTE chains + live quotes), with a human
watching: the exact order JSON is printed and must be confirmed by typing DRY-RUN before
anything is sent. Afterwards, verify in the tastytrade UI that no working order exists —
the one check only a human on the broker side can make.

The orchestrator can also run it unattended each morning (`meic-live-smoke`, off unless
`modules.meic.paper.live_smoke.enabled`), with `--yes`. Nobody watches that run or checks the
broker UI after it; a failure is a scheduled-job failure notice quoting the last stderr line.

Usage:
    python src/live_smoke.py                 # XSP, 1 contract, interactive confirm
    python src/live_smoke.py --symbol SPX --wing_width 10
    python src/live_smoke.py --symbol SPX --wing_width 10 --deploy_limit_pct 50

`--deploy_limit_pct` exercises the deploy governor at that limit for this dry run alone; the
configured `account_deploy_limit_pct` is neither used nor changed, and `tt` refuses the flag on a live
submit.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from cherrypick.core.redact import mask_account

_SRC = Path(__file__).resolve().parent
_TT = [sys.executable, "-m", "cherrypick.meic.tt"]


def _run_tt(args: list[str], timeout: int = 90) -> dict:
    """Run a tt.py command and parse its JSON. {"ok": False, "error"} on any failure."""
    try:
        r = subprocess.run(
            [*_TT, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        return {"ok": False, "error": f"tt.py {args[0]} failed to run: {exc}"}
    for line in reversed((r.stdout or "").strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return {"ok": False, "error": (r.stderr or "no JSON output").strip()[:300]}


def spec_from_strategy(strategy: dict, quantity: int = 1) -> dict:
    """An execute_trade order spec from a get_strategies iron-condor result. Pure.

    Shorts sell-to-open, longs buy-to-open, priced as a Day limit at the scan's natural
    mid credit rounded DOWN to a nickel — conservative (a lower credit asks the broker for
    less), and index options tick in 0.05s so the preflight can't reject the increment.
    """
    legs_in = strategy["legs"]

    def leg(name: str, action: str) -> dict:
        li = legs_in[name]
        return {
            "instrument_type": li.get("instrument_type") or li.get("instrument-type") or "Equity Option",
            "symbol": li["symbol"],
            "action": action,
            "quantity": quantity,
        }

    credit = strategy.get("net_credit")
    if credit is None:
        raise ValueError("strategy has no net_credit (quotes incomplete)")
    price = int(round(credit * 100)) // 5 * 5 / 100.0  # floor to a nickel
    if price <= 0:
        raise ValueError(f"non-positive credit {credit!r} — not a submittable IC")
    return {
        "time_in_force": "Day",
        "order_type": "Limit",
        "price": price,
        "price_effect": "credit",
        "legs": [
            leg("short_put", "sell to open"),
            leg("long_put", "buy to open"),
            leg("short_call", "sell to open"),
            leg("long_call", "buy to open"),
        ],
    }


def evaluate(result: dict, expect_account: str | None, deploy_limit_pct: float | None = None) -> list[dict]:
    """PASS/FAIL checks over the execute_trade dry-run response. Pure.

    The checks encode what the smoke exists to prove: the submission stayed a dry run, the
    preflight priced a real buying-power effect, it landed on the designated account, and
    the deploy governor produced a verdict (or is visibly off — a note, not a failure). With
    `deploy_limit_pct` given the governor was asked for, so no verdict is a failure.
    """
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    add(
        "broker accepted the order (ok)",
        result.get("ok") is True,
        result.get("error") or "preflight returned ok",
    )
    add(
        "submission stayed a DRY RUN",
        result.get("dry_run") is True,
        f"dry_run={result.get('dry_run')!r} — must be True",
    )
    bp = result.get("buying_power") or {}
    has_bp = any(v is not None for v in bp.values()) if isinstance(bp, dict) else False
    add(
        "preflight priced a buying-power effect",
        has_bp,
        json.dumps(bp) if bp else "no buying_power fields in response",
    )
    acct = result.get("account_number")
    if expect_account:
        add(
            "ran against the designated account",
            # execute_trade's output is masked (tt.FULL_ACCOUNT_VERBS); compare the masked forms
            mask_account(acct) == mask_account(expect_account),
            f"response account ...{str(acct)[-4:] if acct else '?'} vs designated ...{expect_account[-4:]}",
        )
    else:
        add(
            "account designated",
            False,
            "no designated account — run `cherrypick account --module meic --set <last4>` first",
        )
    gov = result.get("governor")
    if deploy_limit_pct is not None:
        # Asked for, only an enforced verdict counts: `unverified` means it could not read the
        # account, so the governor was not exercised.
        enforced = isinstance(gov, dict) and gov.get("deploy_governor") == "enforced"
        add(
            f"deploy governor verdict at {deploy_limit_pct:g}%",
            enforced,
            json.dumps(gov) if gov else "the preflight returned no governor verdict",
        )
    elif gov is None:
        add(
            "deploy governor verdict (informational)",
            True,
            "governor OFF (account_deploy_limit_pct=0) — pass --deploy_limit_pct (e.g. 50) to exercise it",
        )
    else:
        add("deploy governor verdict (informational)", True, json.dumps(gov))
    return checks


def _fail(reason: str) -> int:
    """A failure before the checks: on stdout for the person watching, and as the last stderr line,
    which is what a scheduled run's failure notice quotes. Returns the exit code."""
    print(f"FAIL: {reason}")
    print(f"live smoke FAILED: {reason}", file=sys.stderr)
    return 1


def _designated_account() -> str | None:
    try:
        from cherrypick.meic.credentials import store

        return store.designated_account()
    except Exception:  # noqa: BLE001 -- a smoke test reports "none designated", never crashes here
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbol", default="XSP", help="0DTE index/ETF symbol (default XSP)")
    ap.add_argument("--quantity", type=int, default=1)
    ap.add_argument("--wing_width", type=int, default=None)
    ap.add_argument(
        "--deploy_limit_pct",
        type=float,
        default=None,
        help="Exercise the deploy governor at this %% of account capacity for this dry run only "
        "(config is not touched; default: the configured account_deploy_limit_pct)",
    )
    ap.add_argument(
        "--yes", action="store_true", help="Skip the interactive confirmation (still a dry run, always)"
    )
    args = ap.parse_args()
    if args.deploy_limit_pct is not None and not 0 < args.deploy_limit_pct <= 100:
        ap.error("--deploy_limit_pct must be above 0 and at most 100")

    print("== core.broker dry-run smoke (nothing will be placed) ==\n")

    print("[1/4] broker connection…")
    conn = _run_tt(["get_connection_status"])
    if not conn.get("ok"):
        return _fail(str(conn.get("error", "connection check failed")))
    print("      connected.")

    designated = _designated_account()
    print(
        f"      designated account: "
        f"{'****' + designated[-4:] if designated else 'NONE (evaluate() will flag this)'}"
    )

    print(f"[2/4] scanning a 0DTE iron condor on {args.symbol}…")
    scan_args = ["get_strategies", "--symbol", args.symbol, "--target_dte", "0"]
    if args.wing_width:
        scan_args += ["--wing_width", str(args.wing_width)]
    strategy = _run_tt(scan_args, timeout=180)
    if not strategy.get("ok"):
        return _fail(str(strategy.get("error", "scan failed")))
    if strategy.get("dte") != 0:
        return _fail(f"nearest expiration is dte={strategy.get('dte')} — not a 0DTE session/symbol")
    if not strategy.get("quotes_complete"):
        return _fail("quotes incomplete — start the streamer / retry during regular hours")

    try:
        spec = spec_from_strategy(strategy, quantity=args.quantity)
    except (KeyError, ValueError) as exc:
        return _fail(f"could not build order spec: {exc}")

    print(f"      credit ~${strategy.get('net_credit')}, POP ~{strategy.get('estimated_pop')}")
    print("\n[3/4] the EXACT order that will be preflighted (dry run):")
    print(json.dumps(spec, indent=2))
    if not args.yes:
        answer = input("\nType DRY-RUN to send this to the broker's dry-run preflight: ").strip()
        if answer != "DRY-RUN":
            print("aborted — nothing was sent.")
            return 1

    print("\n[4/4] preflighting (execute_trade WITHOUT --live)…")
    exec_args = ["execute_trade", "--order", json.dumps(spec)]
    if designated:
        exec_args += ["--account_number", designated]
    if args.deploy_limit_pct is not None:
        exec_args += ["--deploy_limit_pct", str(args.deploy_limit_pct)]
    result = _run_tt(exec_args, timeout=120)

    checks = evaluate(result, designated, args.deploy_limit_pct)
    print()
    failed = 0
    for c in checks:
        mark = "PASS" if c["ok"] else "FAIL"
        failed += 0 if c["ok"] else 1
        print(f"  [{mark}] {c['check']}: {c['detail']}")

    print(
        "\nManual verification (only a human on the broker side can do these):\n"
        "  1. tastytrade UI -> confirm NO working order and NO new position exists.\n"
        "  2. config.json -> confirm enable_live_trading is still false."
    )
    # The governor hint only where it applies: not asked for, and off on a preflight the broker
    # accepted. A refused preflight never reached the governor, and asked for, the governor's own
    # check above already says whether it gave a verdict.
    if args.deploy_limit_pct is None and result.get("ok") is True and result.get("governor") is None:
        print(
            "\nNote: the deploy governor is OFF in config. Re-run with --deploy_limit_pct (e.g. 50)\n"
            "so the live loop is built against an exercised governor."
        )
    if failed == 0:
        print("\nSMOKE PASSED")
        return 0
    print(f"\nSMOKE FAILED ({failed} check(s))")
    # The last stderr line is what a scheduled run's failure notice quotes: the first failed check,
    # with its detail, since the broker's refusal there usually explains the rest.
    first = next(c for c in checks if not c["ok"])
    print(f"live smoke FAILED ({failed} check(s)): {first['check']}: {first['detail']}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
