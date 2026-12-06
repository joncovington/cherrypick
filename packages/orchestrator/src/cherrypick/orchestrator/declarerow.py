"""Declare writes its register row (#1772).

A Builder search (an idea, a setting, a variant) or a library result (a point) is declared by the
backtest package's own verb, which drafts the row into the result's `declared[]` and refuses a second
Declare with the stored draft. `declare` checks the mechanism a person typed, asks that verb, and
`finish` writes the drafted row into the register on this machine through `hypotheses.add_declared`:
the next free item number, the mechanism (the library's scout gives its own), a card in fixed
sentences, and why it has no yearly re-test.

The result's file is written first and the register second. When the second write fails, the next
Declare of the same item is refused by the backtest with its stored draft, and `finish` writes the row
from it; once the register holds the item, a Declare is refused with its item number.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import PurePosixPath
from typing import Any

from . import hypotheses

#: A mechanism is one sentence or two, words only.
MECHANISM_MAX = 400

RETEST_NOTE = "Declared from its result: its one held-out test is run from that tool, never by year."
NOT_YET = "declared in its result, not yet in the register"


def card(key: str) -> dict[str, str]:
    """The card of a row declared from a result: fixed sentences, so no figure from the item's own
    words reaches it."""
    tool = hypotheses.BACK[key]
    return {
        "purpose": f"Test {tool['what']} on the sessions its search never read.",
        "hypothesis": "Its effect in the design part holds on the held-out part.",
        "hope": "The held-out sessions show the same effect the design part did.",
        "if_pass": "The automation with it is offered for paper, switched off until a person switches it on.",
        "if_fail": f"It is set aside, and the automation runs as it was. Its result stays in {tool['tool']}.",
    }


def mechanism_problem(req: dict[str, Any], *, required: bool) -> str | None:
    """Why the mechanism a person typed cannot be used, or None. Checked before the backtest is asked,
    so a refusal writes nothing."""
    text = hypotheses.words(req.get("mechanism"))
    if not text:
        return "type its mechanism: a sentence on why it might hold" if required else None
    if len(text) > MECHANISM_MAX:
        return f"the mechanism is a sentence or two (at most {MECHANISM_MAX} characters)"
    if hypotheses.FIGURE.search(text):
        return "the mechanism is words only, no figure"
    return None


def declare(
    ask: Callable[[], dict[str, Any] | None], req: dict[str, Any], *, required: bool
) -> dict[str, Any] | None:
    """One Declare: the typed mechanism checked (`required` where the tool's draft has none of its
    own), the backtest asked (`ask`), then the row written (`finish`). None when the backtest could
    not be asked."""
    if why := mechanism_problem(req, required=required):
        return {"ok": False, "error": why, "code": "bad_request"}
    out = ask()
    return None if out is None else finish(out, req)


def finish(out: dict[str, Any], req: dict[str, Any]) -> dict[str, Any]:
    """The backtest's Declare reply with the register row written: `item` and `study` added and `row`
    the register's. A refusal with no draft is passed on; a repeat Declare (refused with its stored
    draft) writes the row the register lacks, and one the register holds names its item."""
    draft = out.get("row")
    if not isinstance(draft, dict) or hypotheses.back_of(draft) is None:
        return {"ok": False, "error": str(out.get("error") or "the backtest gave no row to declare")}
    try:
        row = hypotheses.add_declared(
            draft,
            # The person's words, else the draft's own (the library scout's).
            mechanism=req.get("mechanism") or draft.get("mechanism"),
            card=card(hypotheses.back_of(draft)[0]),
            retest_note=RETEST_NOTE,
        )
    except hypotheses.Held as held:
        return {"ok": False, "error": f"{out.get('error') or 'declared already'} (item {held.item})"}
    except (hypotheses.Refused, OSError, ValueError) as exc:
        return {"ok": False, "error": f"{NOT_YET}: {exc}"}
    # A repeat Declare's reply is the backtest's refusal: its words do not belong to a write that worked.
    done = {k: v for k, v in out.items() if k not in ("error", "code")}
    return {**done, "ok": True, "item": row["id"], "study": row["study"], "row": row}


def key_of(group: str) -> str:
    """The back-pointer key of the rows a backtest verb group declares."""
    return next(k for k, tool in hypotheses.BACK.items() if tool["group"] == group)


def numbered(key: str) -> dict[str, dict[str, int]]:
    """The register's item number of each item declared through `key`, by result name and item
    (`{result: {item: id}}`), so a page shows which study a declaration became. Read once as the
    register stands, never written; empty when it cannot be read."""
    item = hypotheses.BACK[key]["item"]
    try:
        reg = hypotheses.load(hypotheses.register_path())
    except (OSError, ValueError):
        return {}
    out: dict[str, dict[str, int]] = {}
    for r in reg.get("hypotheses") or []:
        back = hypotheses.back_of(r) if isinstance(r, dict) else None
        if back and back[0] == key:
            result = PurePosixPath(str(back[1].get("result") or "")).stem
            out.setdefault(result, {})[str(back[1].get(item))] = r.get("id")
    return out
