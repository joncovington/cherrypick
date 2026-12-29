"""A broker's public status page: where it is, and what it says is wrong.

Both brokers the suite knows publish the same summary document, so one reader serves them. A page needs
no login and `fetch` sends none. Whether to ask, how often and what to say belong to the caller (the
orchestrator's `brokerstatus`)."""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime, timezone
from typing import Any

DEFAULT_BROKER = "tastytrade"
#: broker name -> its summary document. A config may name another broker with its own address.
PAGES = {
    "tastytrade": "https://status.tastytrade.com/api/v2/summary.json",
    "alpaca": "https://status.alpaca.markets/api/v2/summary.json",
}
_MAX_BYTES = 512 * 1024
_MAX_COMPONENTS = 6
_CLOSED = {"resolved", "completed", "postmortem"}


def fetch(url: str, opener=None, timeout: float = 10) -> Any:
    """The page's document, one GET. Raises on any failure."""
    if not url.startswith("https://"):
        raise ValueError("a status page address must be https")
    # A generic agent: the request says nothing about who or what is asking.
    req = urllib.request.Request(url, headers={"User-Agent": "status-check", "Accept": "application/json"})
    with (opener or urllib.request.urlopen)(req, timeout=timeout) as resp:
        return json.loads(resp.read(_MAX_BYTES))


def instant(value: Any) -> datetime | None:
    """An ISO time as an aware datetime (UTC when it names no zone), or None."""
    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _text(value: Any, limit: int = 240) -> str:
    """The page's words as one short plain line: it is someone else's text going into our messages."""
    line = " ".join(str(value or "").split()).replace("@", "(at)")
    return line if len(line) <= limit else line[: limit - 3] + "..."


def parse(doc: Any) -> dict[str, Any] | None:
    """The open problem the page reports, or None when it reports none. Pure.

    `{title, since, components, update, mark}`; `mark` changes when the page's report does. Raises
    ValueError on a document that is not the summary, so a changed or half-served page reads as "could
    not tell" and never as "all clear"."""
    if not isinstance(doc, dict) or not isinstance(doc.get("components"), list):
        raise ValueError("not a status summary")
    down = [
        _text(c.get("name"), 40)
        for c in doc["components"]
        if isinstance(c, dict) and not c.get("group") and c.get("status") not in (None, "operational")
    ]
    incidents = [
        i for i in doc.get("incidents") or [] if isinstance(i, dict) and i.get("status") not in _CLOSED
    ]
    if not down and not incidents:
        return None
    updates = [u for i in incidents for u in i.get("incident_updates") or [] if isinstance(u, dict)]
    latest = max(updates, key=lambda u: str(u.get("created_at") or ""), default={})
    starts = [at for i in incidents if (at := instant(i.get("created_at")))]
    title = "; ".join(_text(i.get("name"), 120) for i in incidents)
    more = len(down) - _MAX_COMPONENTS
    return {
        "title": title or _text((doc.get("status") or {}).get("description"), 120) or "a problem",
        "since": min(starts).isoformat() if starts else None,
        "components": down[:_MAX_COMPONENTS] + ([f"{more} more"] if more > 0 else []),
        "update": _text(latest.get("body")),
        "mark": [sorted(str(i.get("id")) for i in incidents), str(latest.get("id") or ""), sorted(down)],
    }
