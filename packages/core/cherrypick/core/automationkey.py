"""One automation's trade, as a hash: whether two automations are the same trade, whatever their names.

The scout (#1728) refuses a candidate that is already a saved automation or an earlier candidate. The
automations module hashes the saved ones and the advisor hashes the candidates, so both call this and
can never disagree on what makes two specs one trade. Only the keys that decide the trade count
(`SPEC_KEYS`): the name, the switch, the group, the register label, the start and the note do not.
Legs are compared in whatever spelling they arrive in, so callers hash the written spelling the
Builder's check returns (`automations.drafts`).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from cherrypick.core import jsonio as _jsonio

#: The keys that decide what an automation trades, and when.
SPEC_KEYS = (
    "symbol",
    "expiry",
    "far_expiry",
    "entry",
    "weekdays",
    "skip_events",
    "legs",
    "gates",
    "exit",
    "size",
    "limits",
)


def spec(automation: Mapping[str, Any]) -> dict[str, Any]:
    """`automation` cut to `SPEC_KEYS`."""
    return {k: automation[k] for k in SPEC_KEYS if k in automation}


def spec_sha(automation: Mapping[str, Any]) -> str:
    """The canonical hash of the trade `automation` describes (`spec`)."""
    return _jsonio.canonical_sha256(spec(automation))
