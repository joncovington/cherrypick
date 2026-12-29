"""The Alpaca paper account's key and designation. Reads only: nothing here places an order.

python -m cherrypick.core.alpaca key set
python -m cherrypick.core.alpaca key status
python -m cherrypick.core.alpaca designate
python -m cherrypick.core.alpaca status
"""

from __future__ import annotations

import argparse
import json
import sys

from cherrypick.core.auth.credentials import ACCOUNT_NUMBER, CredentialError, prompt_and_store
from cherrypick.core.redact import mask_account

from . import client


def _read_account() -> tuple[client.Client, dict]:
    session = client.open_client()
    answer = session.request("GET", "/v2/account")
    session.hide(str(answer.get("account_number") or ""), str(answer.get("id") or ""))
    return session, answer


def cmd_key(args) -> dict:
    if args.action == "set":
        print("Paste the key ID, then the secret, of the PAPER account (Alpaca's dashboard > API Keys).")
        return {"written": prompt_and_store(client.store(), (client.KEY_ID, client.SECRET))}
    return client.key_status()


def cmd_designate(_args) -> dict:
    _session, answer = _read_account()
    number = str(answer.get("account_number") or "")
    if not number:
        raise client.AlpacaError("the answer names no account")
    print(f"This key trades Alpaca paper account {mask_account(number)} ({answer.get('status')}).")
    if input("Type YES to designate it: ").strip() != "YES":
        return {"designated": False}
    client.store().set_secret(ACCOUNT_NUMBER, number)
    return {"designated": True, "account": mask_account(number)}


def cmd_status(_args) -> dict:
    out: dict = {"key": client.key_status()}
    designated = client.store().designated_account()
    out["designated"] = mask_account(designated) if designated else None
    if not all(out["key"].values()):
        return out
    session, answer = _read_account()
    out["account"] = {
        "number": mask_account(answer.get("account_number")),
        "matches_designation": bool(designated) and answer.get("account_number") == designated,
        "status": answer.get("status"),
        "trading_blocked": answer.get("trading_blocked"),
        "equity": answer.get("equity"),
        "options_level": answer.get("options_trading_level"),
    }
    out["positions"] = len(session.request("GET", "/v2/positions"))
    out["open_orders"] = len(session.request("GET", "/v2/orders", params={"status": "open"}))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cherrypick.core.alpaca", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    key = sub.add_parser("key", help="store the key, or say whether one is stored")
    key.add_argument("action", choices=("set", "status"))
    key.set_defaults(fn=cmd_key)
    sub.add_parser("designate", help="store which account may be traded").set_defaults(fn=cmd_designate)
    sub.add_parser("status", help="read the account").set_defaults(fn=cmd_status)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(args.fn(args)))
    except (client.AlpacaError, client.RequestRefused, CredentialError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
