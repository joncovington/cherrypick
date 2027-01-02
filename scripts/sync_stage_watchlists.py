"""Mirror our six stage lists to private tastytrade watchlists, where a person trades from.

**Why.** The vendor's stage watchlists (Early Breakout ... Early Breakdown) go with the subscription
on 2026-10-24. `packages/technicals` `stage-lists` rebuilds them from our own stage rule, options-
tradable names only; this puts them in the broker, one watchlist each (`cherrypick early breakout`,
`cherrypick early breakdown`, and so on), on every broker login the suite reads (`broker.logins`,
`main` first): tastytrade keeps watchlists per login, not per account.

A script rather than package code, because it reaches the broker. It is a write to the account -- a
watchlist, never an order -- so it follows the universe watchlist's rules (scripts/
build_stock_universe.py `watchlist`):

- it shows its plan and writes nothing without `--apply`. It runs by hand, or as the orchestrator's
  `technicals-stage-watchlists` job when `technicals.stage_watchlists` is on (off by default): a
  morning-pipeline step right after the lists are built, with `--built-today`, so a morning whose
  build failed writes nothing rather than mirroring the previous file;
- it only ever replaces a list it created, marked by the `cherrypick` group: a same-named list
  without it is a person's, and a replace drops every entry left out, so it is refused;
- a list our rule leaves empty today is left as it was, not emptied, and said so;
- a stage-lists file older than `MAX_AGE_DAYS` writes nothing: a stale list mirrored as current is
  worse than yesterday's.

Unlike the universe's, there is no shrink guard: a stage list turning over most of its names in a
day is the rule working, not a broken build.

    python scripts/sync_stage_watchlists.py [--apply] [--built-today]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import urllib.parse
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import _common  # noqa: E402
from cherrypick.core import exitcodes  # noqa: E402

GROUP = "cherrypick"
PREFIX = "cherrypick "
MAX_AGE_DAYS = 4


def watchlist_name(list_name: str) -> str:
    return PREFIX + list_name.lower()


def to_tastytrade(symbol: str) -> str:
    """The store writes a share class with a dot (BRK.B); tastytrade with a slash (BRK/B)."""
    return symbol.replace(".", "/")


def plan_one(name: str, symbols: list[str], existing: dict | None) -> dict:
    """What a sync does to one watchlist: create, replace, none, skip or refuse."""
    want = [to_tastytrade(s) for s in symbols]
    if existing is not None and existing.get("group_name") != GROUP:
        return {
            "name": name,
            "action": "refuse",
            "reason": f"a list named {name!r} exists without the {GROUP!r} group",
        }
    if not want:
        return {"name": name, "action": "skip", "reason": "our rule lists no name today; left as it was"}
    if existing is None:
        return {"name": name, "action": "create", "add": want, "remove": [], "entries": want}
    have = existing.get("symbols") or []
    add, remove = sorted(set(want) - set(have)), sorted(set(have) - set(want))
    if not add and not remove and have == want:
        return {"name": name, "action": "none", "add": [], "remove": [], "entries": want}
    return {"name": name, "action": "replace", "add": add, "remove": remove, "entries": want}


ET = ZoneInfo("America/New_York")


def built_day(doc: dict) -> date | None:
    """The Eastern date the stage-lists file was built, from its `built_at` stamp."""
    stamp = doc.get("built_at")
    return datetime.fromisoformat(stamp).astimezone(ET).date() if stamp else None


def plan(doc: dict | None, existing: dict[str, dict], today: date, built_on: date | None = None) -> dict:
    """The whole sync: refused outright when there is no stage-lists file, it is stale, or (given
    `built_on`) it was not built that day."""
    if not doc:
        return {"ok": False, "reason": "no stage-lists file; run python -m cherrypick.technicals stage-lists"}
    if built_on is not None and built_day(doc) != built_on:
        return {"ok": False, "reason": f"the stage lists for {doc['session']} were not built on {built_on}"}
    age = (today - date.fromisoformat(doc["session"])).days
    if age > MAX_AGE_DAYS:
        return {"ok": False, "reason": f"the stage lists are for {doc['session']}, {age} days old"}
    lists = [
        plan_one(watchlist_name(n), [r["symbol"] for r in rows], existing.get(watchlist_name(n)))
        for n, rows in (doc.get("lists") or {}).items()
    ]
    return {"ok": True, "session": doc["session"], "lists": lists}


def body(name: str, entries: list[str]) -> dict:
    return {
        "name": name,
        "group-name": GROUP,
        "watchlist-entries": [{"symbol": s, "instrument-type": "Equity"} for s in entries],
    }


def configured_logins(cfg: dict) -> list[str]:
    """Every broker login the suite reads, `main` first (`broker.logins`). Watchlists belong to a
    login, not an account, so each login gets its own copy of the lists."""
    from cherrypick.orchestrator.config import broker_login_names

    return broker_login_names(cfg)


def sync_logins(logins: list[str], sync_one) -> dict:
    """Run `sync_one(login)` for each login in turn. A login that fails or refuses is reported and
    the rest still sync; the whole run is ok only if every login was."""
    out = []
    for login in logins:
        try:
            r = sync_one(login)
        except Exception as exc:  # noqa: BLE001 -- one login's failure must not stop the others
            r = {
                "ok": False,
                "reason": f"{type(exc).__name__}: {exc}",
                "code": exitcodes.code_for(exc),
            }
        refused = [i for i in r.get("lists") or [] if i.get("action") == "refuse"]
        if refused and r.get("ok"):
            r = {**r, "ok": False, "reason": "; ".join(i["reason"] for i in refused)}
        out.append({"login": login, **r})
    return {"ok": all(r["ok"] for r in out), "logins": out}


def finish(results: list[dict]) -> int:
    """Warn about the logins that failed, and the exit code (`core.exitcodes`). A broker that cannot be
    reached is not warned about here: the step is tried again every few minutes, and the pipeline's own
    warning comes if it never answers."""
    failed = {r["login"]: r for r in results if not r["ok"]}
    codes = {r["login"]: 0 if r["ok"] else r.get("code", exitcodes.EXIT_FAILED) for r in results}
    text = "; ".join(f"{login}: {r['reason']}" for login, r in failed.items())
    if exitcodes.settle(codes) == exitcodes.EXIT_SOURCE_DOWN:
        print(f"Stage watchlists not synced yet: {text}", file=sys.stderr)
    elif failed:
        _common.warn("market_report.stage_watchlists", "Stage watchlists not synced", text)
    return exitcodes.report(codes, said={login: str(r["reason"])[:300] for login, r in failed.items()})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="write to tastytrade (default: show the plan)")
    ap.add_argument(
        "--built-today",
        action="store_true",
        help="write nothing unless the stage-lists file was built today, Eastern (the scheduled run)",
    )
    ap.add_argument(
        "--login",
        action="append",
        help="sync only this broker login (repeatable; default: every login in broker.logins, main first)",
    )
    args = ap.parse_args(argv)

    from cherrypick.core.auth import SessionManager
    from cherrypick.core.auth.credentials import SHARED_SERVICE, CredentialStore
    from cherrypick.core.auth.logins import DEFAULT_LOGIN, login_store
    from cherrypick.orchestrator import config as cfgmod
    from cherrypick.technicals import stagelists
    from tastytrade.watchlists import PrivateWatchlist

    doc = stagelists.latest()
    built_on = datetime.now(ET).date() if args.built_today else None

    def store_for(login: str):
        # `main` reads the shared service with its usual fallbacks; a further login only its own.
        return CredentialStore(SHARED_SERVICE) if login == DEFAULT_LOGIN else login_store(login)

    async def run(store) -> dict:
        session = SessionManager(store).get_session()
        existing = {
            w.name: {
                "group_name": w.group_name,
                "symbols": [e.get("symbol") for e in w.watchlist_entries or [] if e.get("symbol")],
            }
            for w in await PrivateWatchlist.get(session)
            if w.name.startswith(PREFIX)
        }
        p = plan(doc, existing, date.today(), built_on)
        if not p["ok"]:
            return p
        for item in p["lists"]:
            item["applied"] = False
            if args.apply and item["action"] in ("create", "replace"):
                payload = body(item["name"], item["entries"])
                if item["action"] == "create":
                    await session._post("/watchlists", json=payload)
                else:
                    await session._put(f"/watchlists/{urllib.parse.quote(item['name'])}", json=payload)
                item["applied"] = True
        for item in p["lists"]:
            item.pop("entries", None)
        return p

    def sync_one(login: str) -> dict:
        store = store_for(login)
        if store.missing_secrets():
            return {"ok": False, "reason": "credentials_missing"}
        return asyncio.run(run(store))

    logins = args.login or configured_logins(cfgmod.load_config())
    out = sync_logins(logins, sync_one)
    print(json.dumps(out, indent=1))
    return finish(out["logins"])


if __name__ == "__main__":
    sys.exit(main())
