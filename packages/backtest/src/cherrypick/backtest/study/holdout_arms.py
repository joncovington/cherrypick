"""The arms a holdout run through the runner may spend: those whose design passed (`passed`).

The runner spends the holdout once per spec (`runner.run(..., spend_holdout=True)`), but it has no
verdict: what counts as a design pass is each study's rule. So a study that spends the holdout through
the runner reads its own design result and hands the runner only the arms that passed, as item 40's
script does (`holdout_arms`), and spends nothing when none did. A source-reading test holds every
script that spends the holdout to that (`tests/test_holdout_spend_guard.py`).

Per arm, unlike `study.holdout.refusal`'s every-arm rule for scripts whose holdout run writes every
arm: a runner run replays exactly the arms it is handed (with `control`, which is never judged and
spends nothing), so the failed arms' holdout is never replayed.

The verdict is read in the shapes the runner studies write: `arms: {a: {verdict}}`, `verdict: {a:
word}` or `verdicts: {a: word}`, and item 40's `windows: {design: {arms: {a: {verdict}}}}`.
"""

from __future__ import annotations

PASS = "pass"


def _word(x) -> str | None:
    if isinstance(x, str):
        return x.strip().lower()
    if isinstance(x, dict) and isinstance(x.get("verdict"), str):
        return x["verdict"].strip().lower()
    return None


def passed(design: dict | None, arms) -> list[str]:
    """The arms of `arms`, in order, whose verdict in the design result `design` is a pass in every
    table that names them: a result that says pass in one place and fail in another passes nothing
    for that arm. Words are compared lower-cased and stripped. A missing result passes none."""
    doc = design if isinstance(design, dict) else {}
    tables = [
        doc.get("arms"),
        doc.get("verdict"),
        doc.get("verdicts"),
        ((doc.get("windows") or {}).get("design") or {}).get("arms"),
    ]
    out = []
    for a in arms:
        words = {_word(t.get(a)) for t in tables if isinstance(t, dict)} - {None}
        if words == {PASS}:
            out.append(a)
    return out
