"""Declare writes its register row (#1772).

A Builder search (an idea, a setting, a variant) or a library result (a point) is declared by the
backtest package's own verb, which drafts the row into the result's `declared[]` and refuses a second
Declare with the stored draft. `finish` takes that reply and writes the row into the register on this
machine through `hypotheses.add_declared`: the next free item number, the mechanism the person typed
(the library's scout gives its own), a card in fixed sentences, and why it has no yearly re-test.

The result's file is written first and the register second. When the second write fails, the next
Declare of the same item is refused by the backtest with its stored draft, and `finish` writes the row
from it; once the register holds the item, a Declare is refused with its item number.
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from . import hypotheses

#: A mechanism is one sentence or two, words only.
MECHANISM_MAX = 400

#: What each tool declares, as the card names it.
WHAT = {
    "idea_search": ("an entry filter the Builder's idea search found", "the idea search"),
    "settings_grid": ("an exit or width setting the Builder's settings grid found", "the settings grid"),
    "advisor_variant": ("a variant the advisor proposed and the Builder replayed", "the variants"),
    "library": ("a strategy the library scout found and screened", "the library"),
}

RETEST_NOTE = "Declared from its result: its one held-out test is run from that tool, never by year."


def card(key: str) -> dict[str, str]:
    """The card of a row declared from a result: fixed sentences, so no figure from the item's own
    words reaches it."""
    what, tool = WHAT[key]
    return {
        "purpose": f"Test {what} on the sessions its search never read.",
        "hypothesis": "Its effect in the design part holds on the held-out part.",
        "hope": "The held-out sessions show the same effect the design part did.",
        "if_pass": "The automation with it is offered for paper, switched off until a person switches it on.",
        "if_fail": f"It is set aside, and the automation runs as it was. Its result stays in {tool}.",
    }


def mechanism_problem(req: dict[str, Any], *, required: bool) -> str | None:
    """Why the mechanism a person typed cannot be used, or None. Checked before the backtest is asked,
    so a refusal writes nothing."""
    text = " ".join(str(req.get("mechanism") or "").split())
    if not text:
        return "type its mechanism: a sentence on why it might hold" if required else None
    if len(text) > MECHANISM_MAX:
        return f"the mechanism is a sentence or two (at most {MECHANISM_MAX} characters)"
    if hypotheses.FIGURE.search(text):
        return "the mechanism is words only, no figure"
    return None


def finish(out: dict[str, Any], req: dict[str, Any]) -> dict[str, Any]:
    """The backtest's Declare reply with the register row written: `item` and `study` added and `row`
    the register's. A refusal comes back as `{ok: False, error}`; a repeat Declare whose row the
    register lacks writes it from the stored draft."""
    draft = out.get("row")
    if not out.get("ok"):
        held = hypotheses.row_declared(hypotheses.load(), hypotheses.back_of(draft or {}))
        if not isinstance(draft, dict) or held is not None:
            error = str(out.get("error") or "refused")
            return {"ok": False, "error": f"{error} (item {held['id']})" if held else error}
    back = hypotheses.back_of(draft or {})
    if back is None:
        return {"ok": False, "error": "the backtest gave no row to declare"}
    # The person's words, else the draft's own (the library scout's); checked before the backtest ran.
    mechanism = " ".join(str(req.get("mechanism") or draft.get("mechanism") or "").split())
    if not mechanism:
        return {
            "ok": False,
            "error": "declared in its result, not yet in the register: type its mechanism, then Declare "
            "again",
        }
    try:
        row = hypotheses.add_declared(
            draft,
            mechanism=mechanism,
            card=card(back[0]),
            retest_note=RETEST_NOTE,
            plan_md=hypotheses.plans_md(),
        )
    except (hypotheses.Refused, OSError, ValueError) as exc:
        return {"ok": False, "error": f"declared in its result, not yet in the register: {exc}"}
    return {**out, "ok": True, "item": row["id"], "study": row["study"], "row": row}


#: The back-pointer each Builder tool's rows carry, by the backtest verb group that declares them.
BACK_OF_GROUP = {
    "ideas": "idea_search",
    "grid": "settings_grid",
    "variants": "advisor_variant",
    "library": "library",
}


def numbered(key: str, result: str) -> dict[str, int]:
    """The register's item number of each item declared from one result (`{item: id}`), so a page
    shows which study a declaration became. Read as the register stands, never written; empty when it
    cannot be read."""
    item = hypotheses.BACK_ITEM[key]
    try:
        reg = hypotheses.load(hypotheses.register_path())
    except (OSError, ValueError):
        return {}
    out = {}
    for r in reg.get("hypotheses") or []:
        back = hypotheses.back_of(r) if isinstance(r, dict) else None
        if back and back[0] == key and PurePosixPath(str(back[1].get("result") or "")).stem == result:
            out[str(back[1].get(item))] = r.get("id")
    return out
