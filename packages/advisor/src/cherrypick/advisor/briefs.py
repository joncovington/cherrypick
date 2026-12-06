"""What the variants' and the scout's briefs and batches share (#1548, #1728). Pure.

Bounded text, rows cut to named keys, the register's rows as the variants' brief may show them (the
scout's shows none), ideas kept as text, and the seal that makes a brief or a batch refuse an edit. Both
`variants.py` and `scout.py` call these, so every brief and batch is sealed one way.
"""

from __future__ import annotations

import copy
import hashlib
from collections.abc import Callable, Mapping
from typing import Any

from cherrypick.core import jsonio as _jsonio

#: The register fields a brief shows: no outcome, no expected figure, no sample.
REGISTER_KEYS = ("title", "status", "side", "structure", "mechanism")
REGISTER_STATUSES = ("declared", "passed", "failed", "no_verdict", "provisional")
REGISTER_TEXT_MAX = 500
IDEAS_MAX = 10
IDEA_TITLE_MAX = 120
IDEA_TEXT_MAX = 1000
MISSING_MAX = 5
MISSING_TEXT_MAX = 120

canonical = _jsonio.canonical_json
sha256 = _jsonio.canonical_sha256


def sealed(doc: Mapping[str, Any]) -> str:
    """A document's hash over everything but its own `sha256`."""
    return sha256({k: v for k, v in doc.items() if k != "sha256"})


def intact(doc: Mapping[str, Any]) -> bool:
    """Whether a brief or a batch is as it was built: its own hash still matches."""
    return doc.get("sha256") == sealed(doc)


def raw_sha256(raw: str) -> str:
    """The hash of a model's raw reply, as a batch records it."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def pick(row: Any, keys: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(row, Mapping):
        return {}
    return {k: copy.deepcopy(row[k]) for k in keys if k in row}


def rows(items: Any, keys: tuple[str, ...], keep: Callable) -> list[dict[str, Any]]:
    """Each item of a list cut to `keys`, then shaped by `keep`, which returns the row or None to drop it."""
    out = []
    for item in items if isinstance(items, list) else []:
        row = keep(pick(item, keys))
        if row is not None:
            out.append(row)
    return out


def words(value: Any, limit: int) -> str | None:
    return value[:limit] if isinstance(value, str) and value.strip() else None


def register_row(row: dict[str, Any]) -> dict[str, Any] | None:
    """A register row as a brief shows it: short text only, and only a row with a status and a title."""
    row = {k: w for k, v in row.items() if (w := words(v, REGISTER_TEXT_MAX)) is not None}
    return row if row.get("status") in REGISTER_STATUSES and row.get("title") else None


def register(items: Any) -> list[dict[str, Any]]:
    """The register's rows as a brief shows them."""
    return rows(items, REGISTER_KEYS, register_row)


def ideas(items: Any, *, missing: bool = False) -> list[dict[str, Any]]:
    """Ideas the schema cannot express, kept as text for a person; with `missing`, each also names
    what the schema lacks (the scout's)."""
    out = []
    for idea in (items if isinstance(items, list) else [])[:IDEAS_MAX]:
        if not isinstance(idea, Mapping):
            continue
        title, text = words(idea.get("title"), IDEA_TITLE_MAX), words(idea.get("text"), IDEA_TEXT_MAX)
        if not (title and text):
            continue
        row: dict[str, Any] = {"title": title, "text": text}
        if missing:
            given = idea.get("missing") if isinstance(idea.get("missing"), list) else []
            row["missing"] = [w for m in given[:MISSING_MAX] if (w := words(m, MISSING_TEXT_MAX)) is not None]
        out.append(row)
    return out
