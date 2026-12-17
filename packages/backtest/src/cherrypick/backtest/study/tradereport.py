"""A kit study's trade-analysis report: `core.tradereport` over the rows a judged study wrote beside its
result (`trades.jsonl`), one report per arm and judged window, on the verdict fill only.

Read on demand and never saved: the report is a pure function of the two files the study already wrote
(`compare.load` checks they tie). No scope pools arms, windows or fills. A study is covered when
`compare.load` accepts it, it is judged (not an observation) and its nets are dollars: a verdict-fill row
with `bp` 1 is a return on buying power, refused.

The rows are thinner than a ledger record, so the mapping is narrow: the row's `cost` is the study's
lump under fees (gross is net plus cost), settlement and slippage are not recorded, `credit` is not
mapped (its unit differs by script), and each trade counts on its entry date. The counterfactual tile
reads n/r. The bands are weekday, MEIC's VIX band by the prior session's Cboe close, and how the trade
ended (an outcome, never a candidate). Every avoid and improve row reads `not adopted`: a band is a lead
for a new declared item, never a rule change.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path

from cherrypick.core import tradereport as _tr

from . import bands as _bands
from . import compare as _compare

MODE = "backtest"
NOT_RECORDED = "not recorded"
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_VIX = [name for name, _top in _bands.MEIC_BANDS] + [_bands.NO_PRIOR]

FILL_CAVEAT = (
    "A backtest fill is modelled on stored quotes: no order was sent or refused, and the store's cadence "
    "misses what happened between its samples."
)
METHOD = [
    "The recorded verdict is the kit's, on the study's Report tab; every figure here is a reading of the "
    "same rows, not a verdict.",
    "A band is a lead for a new declared item, never a change to this study's rule.",
]
FOOTNOTE = [
    "Each trade is counted on its entry date.",
    "Costs are the study's own lump, shown under fees; the split into fees, settlement and slippage is "
    "not recorded.",
]


def _weekday(day: str) -> str | None:
    try:
        return _WEEKDAYS[date.fromisoformat(day[:10]).weekday()]
    except ValueError:
        return None


def _record(i: int, row: Mapping, vix_prior: float | None) -> dict:
    cost = row.get("cost")
    net = row.get("net")
    how = row.get("how") or NOT_RECORDED
    return {
        "label": row["date"],
        "session": row["date"],
        "entry_time": None,
        "exit_time": None,
        "position_id": f"{i:06d}",
        "net_pnl": net,
        "gross_pnl": None if (cost is None or net is None) else round(net + cost, 2),
        "fees": cost,
        "settlement": None,
        "slippage": None,
        "slippage_basis": None,
        "entry_credit": None,
        "capital": row.get("bp"),
        "outcome": how,
        "fee_estimated": False,
        "features": {
            "weekday": _weekday(row["date"]),
            "vix_band": _bands.NO_PRIOR if vix_prior is None else _bands.band_of(vix_prior),
            "ending": how,
        },
    }


def spec(study: str, arm: str, window: Mapping, verdict_fill: str, endings: list[str]) -> dict:
    """The report's spec for one arm and window: constant text with the study's names, three bands."""
    return {
        "rules": [
            f"Study {study}, arm {arm}, its judged window {window['from']} to {window['through']}.",
            f"The trade rule is the study's declaration (research/items/{study}.md, the Declaration tab).",
        ],
        "fill_and_cost": {
            "text": [
                f"Fills are the study's verdict fill, recorded as {verdict_fill}.",
                "Costs are inside each net as the study's script charged them.",
            ],
            "caveat": FILL_CAVEAT,
        },
        "method": METHOD,
        "bands": [
            {"name": "Weekday", "feature": "weekday", "categories": ["Mon", "Tue", "Wed", "Thu", "Fri"]},
            {"name": "VIX band (prior close)", "feature": "vix_band", "categories": _VIX},
            {"name": "Ending", "feature": "ending", "outcome": True, "categories": endings},
        ],
        "exit_reasons": {},
        "counterfactual_multiple": None,
        "idea_status": [],
        "footnote": FOOTNOTE,
    }


def _loaded(folder: Path) -> dict:
    loaded = _compare.load(folder)
    if _compare.is_observation(loaded["doc"]):
        raise _compare.NotComparable("an observation has no judged window")
    fill = loaded["head"].get("verdict_fill")
    if any(r.get("fill") == fill and r.get("bp") == 1 for r in loaded["rows"]):
        raise _compare.NotComparable("its nets are returns on buying power, not dollars")
    return loaded


def covered(folder: Path) -> None:
    """None when the study's report can be built, else NotComparable with why."""
    _loaded(folder)


def document(folder: Path, *, vix: Mapping[str, float] | None = None, design_only: bool = False) -> dict:
    """The study's report document: `{mode, study, inputs, scopes: [{scope, report}], cut_before?}`."""
    loaded = _loaded(folder)
    study, head, rows = loaded["study"], loaded["head"], loaded["rows"]
    fill = head["verdict_fill"]
    recorded_fill = (head.get("recorded") or {}).get("verdict_fill", fill)
    judged = sorted((w for w in head["windows"] if w.get("judged")), key=lambda w: w["part"])
    cut = judged[1]["from"] if design_only and len(judged) > 1 else None
    if design_only:
        judged = [w for w in judged if w["part"] == 0]
    on_fill = [r for r in rows if r.get("fill") == fill]
    prior = _bands.prior_closes(dict(vix), {r["date"] for r in on_fill}) if vix else {}
    arms = list(loaded["doc"].get("arms") or {})
    scopes = []
    for w in judged:
        for arm in arms:
            mine = [r for r in on_fill if (r["window"], r["arm"]) == (w["key"], arm)]
            if not mine:
                continue
            records = [_record(i, r, prior.get(r["date"])) for i, r in enumerate(mine)]
            endings = sorted({rec["outcome"] for rec in records})
            scope = {
                "mode": MODE,
                "name": f"{arm} · {w['key']}",
                "arm": arm,
                "window": w["key"],
                "part": w["part"],
                "from": w["from"],
                "through": w["through"],
                "as_of": w["through"],
            }
            report = _tr.build(records, spec(study, arm, w, recorded_fill, endings), scope=scope)
            scopes.append({"scope": scope, "trades": len(records), "report": report})
    out = {"mode": MODE, "study": study, "inputs": head.get("inputs"), "scopes": scopes}
    if cut:
        out["cut_before"] = cut
    return out


def _asked(scope: Mapping, arm: str | None, window: str | None) -> bool:
    return (arm is None or scope["arm"] == arm) and (window is None or scope["window"] == window)


def reply(document_: dict, arm: str | None = None, window: str | None = None) -> dict:
    """The verb's reply: every scope listed, one scope's report (the asked one, else the first)."""
    scopes = document_["scopes"]
    pick = next((s for s in scopes if _asked(s["scope"], arm, window)), None)
    if pick is None and (arm or window):
        return {"ok": False, "error": "no such arm and window in this study"}
    out = {
        "ok": True,
        "mode": MODE,
        "study": document_["study"],
        "inputs": document_["inputs"],
        "scopes": [
            {
                "name": s["scope"]["name"],
                "arm": s["scope"]["arm"],
                "window": s["scope"]["window"],
                "part": s["scope"]["part"],
                "trades": s["trades"],
            }
            for s in scopes
        ],  # fmt: skip
        "report": pick["report"] if pick else None,
    }
    if "cut_before" in document_:
        out["cut_before"] = document_["cut_before"]
    return out


def listing(root: Path) -> list[dict]:
    """Every study folder with a result: whether its report can be built and, if not, why in words."""
    out = []
    folders = (p for p in Path(root).iterdir() if p.is_dir() and (p / _compare.RESULT_FILE).is_file())
    for folder in sorted(folders):
        try:
            _loaded(folder)
            out.append({"study": folder.name, "covered": True})
        except _compare.NotComparable as exc:
            out.append({"study": folder.name, "covered": False, "why": str(exc)})
    return out
