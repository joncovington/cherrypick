"""What the ladder's real accounts share, for a person to see. Each account trades its own symbols inside its
own caps, and nothing here stops a trade: no tick reads this, and no gate does.

It is shown by `cli check`, by `--status` (`overlap`) and when an account is armed. The ledgers are opened
read-only. One that was never written holds nothing; one that cannot be read makes the dollars unknown.
"""

from __future__ import annotations

import os

from cherrypick.ladder import live_account, live_db, live_gates

MAIN = "main"


def _open_dollars(name: str) -> dict[str, float] | None:
    """{symbol: what the account's open lots cost}, or None when its ledger cannot be read."""
    folder = live_account.main_dir()
    path = os.path.join(folder, *([] if name == MAIN else [name]), live_account.LEDGER)
    if not os.path.exists(path):
        return {}
    out: dict[str, float] = {}
    try:
        conn = live_db.connect_ro(path)
        try:
            for lot in live_db.open_lots(conn):
                symbol = str(lot["symbol"]).upper()
                out[symbol] = out.get(symbol, 0.0) + int(lot["quantity"]) * float(lot["buy_price"])
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 -- unknown is not nothing
        return None
    return out


def _groups(block: dict) -> dict[str, set[str]]:
    groups = block.get("correlated_groups")
    return {
        str(name): {str(m).strip().upper() for m in members}
        for name, members in (groups.items() if isinstance(groups, dict) else [])
        if not str(name).startswith("_") and isinstance(members, list)
    }


def _sells_at_a_loss(config: dict, block: dict) -> bool:
    """Whether the account's rule can sell under cost: any target but the fixed gain."""
    rules = config.get("arms")
    rule = rules.get(str(block.get("arm") or "").strip()) if isinstance(rules, dict) else None
    return isinstance(rule, dict) and rule.get("target") not in (None, "fixed")


def shared(config: dict) -> list[dict]:
    """One row for each symbol, and each correlated group of several, that two real accounts trade: the
    accounts, what their open lots cost together (None when a ledger cannot be read), and the accounts whose
    rule can sell at a loss. An account counts while it is switched on or holds a lot."""
    listed, held, lossy, groups = {}, {}, [], {}
    for name, block in live_account.real_blocks(config).items():
        block = block if isinstance(block, dict) else {}
        held[name] = _open_dollars(name)
        on = set(live_gates.live_symbols({"live": block})) if block.get("enabled") is True else set()
        listed[name] = on | set(held[name] or {})
        if _sells_at_a_loss(config, block):
            lossy.append(name)
        for group, members in _groups(block).items():
            groups[group] = groups.get(group, set()) | members

    def row(symbols: set[str], group: str | None) -> dict | None:
        who = [n for n, mine in listed.items() if mine & symbols]
        if len(who) < 2:
            return None
        unknown = any(h is None for h in held.values())
        dollars = None if unknown else sum(h.get(s, 0.0) for h in held.values() for s in symbols)
        return {
            "group": group,
            "symbols": sorted(symbols),
            "accounts": who,
            "open_dollars": None if dollars is None else round(dollars, 2),
            "can_sell_at_a_loss": [n for n in who if n in lossy],
        }

    traded = set().union(*listed.values())
    rows = [row({s}, None) for s in sorted(traded)]
    rows += [row(traded & m, g) for g, m in sorted(groups.items()) if len(traded & m) > 1]
    return [r for r in rows if r is not None]


def notes(config: dict) -> list[str]:
    """`shared` in words, and a cap over every account left in the config from when one was read."""
    out = []
    for r in shared(config):
        what = f"{r['group']} ({', '.join(r['symbols'])})" if r["group"] else r["symbols"][0]
        open_now = "unknown" if r["open_dollars"] is None else f"${r['open_dollars']:,.2f}"
        out.append(
            f"{what} trades in {' and '.join(r['accounts'])}: open lots cost {open_now} together. "
            "Allowed, and one fall hits them all."
        )
        if r["can_sell_at_a_loss"] and not r["group"]:
            out.append(
                f"{what}: {' and '.join(r['can_sell_at_a_loss'])} can sell at a loss. Bought in another "
                "account within 30 days, that loss is a wash sale."
            )
    if "live_total" in config:
        out.append("live_total is no longer read: each account has its own caps. Remove it.")
    return out
