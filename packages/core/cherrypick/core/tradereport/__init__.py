"""One module's trade-analysis report, built from its closed trades: a pure function, no clock, file or
network.

(packages/core/docs/module-map.md) `build(records, spec, scope=...)` returns the report as a dict, its
sections in a fixed order (`SECTIONS`): the rules, the fill and cost model with its caveat, the optional
method note, the headline, the running net, the session calendar, every trade sorted, the feature bands,
the largest losses, the computed avoid and improve candidates, the footnote and the full history. The
same records and spec always give the same JSON (`dumps`).

A record is in `core.ledgers`' closed-record shape (`net_pnl`, `gross_pnl`, `fees`, `settlement`,
`slippage`, `slippage_basis`, `entry_credit`, `capital`, `session`, `entry_time`, `exit_time`,
`position_id`, `outcome`, `fee_estimated`) plus `label` (what the trade is called on a chart) and
`features` (feature name -> value, read by the spec's bands). The module spec supplies text and names
only (`validate_spec`); every figure is computed here, and no sentence is.

Money (docs/conventions/money-layout.md): a record with no net makes every headline figure and every
band's average and win rate `n/r`, and the running net stops before the first session holding one. A
`fee_estimated` record counts everywhere and is counted in the footnote. Win rate, averages and profit
factor are per trade; max drawdown is over session nets, since a module may enter many trades a session.

The two advice sections are candidates, never advice: `avoid` is every band bucket with at least
`slices.MIN_N` trades and a negative average, `improve` each band's best bucket with at least that many
and an average above the scope's. A band the spec marks `outcome` (known only once the trade ended: how
it ended, which side stopped) is shown and never a candidate. Each carries a status, `not adopted` unless
the spec names that feature and bucket with another status and its reason. Under `MIN_TRADES` netted
trades the bands and both lists are withheld.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

from cherrypick.core import metrics as _metrics
from cherrypick.core import slices as _slices
from cherrypick.core.analysis import buckets as _buckets
from cherrypick.core.analysis import session_calendar as _session_calendar

#: Under this many netted trades in a scope, the bands and the avoid and improve lists are withheld.
MIN_TRADES = 50

#: The statuses an avoid or improve candidate may carry.
STATUSES = ("not adopted", "confounded", "forward-test")

SECTIONS = (
    "rules",
    "fill_and_cost",
    "method",
    "headline",
    "cumulative",
    "calendar",
    "trades_sorted",
    "bands",
    "largest_losses",
    "avoid",
    "improve",
    "footnote",
    "history",
)

NR = "n/r"
_LARGEST = 5
_OUTLIERS = 3


class SpecRefused(ValueError):
    """A module spec the generator will not build from."""


def validate_spec(spec: Mapping) -> None:
    """Refuse a spec missing what every report must say, or naming a status that is not one of `STATUSES`."""
    fill = spec.get("fill_and_cost") or {}
    if not str(fill.get("caveat") or "").strip():
        raise SpecRefused("the fill and cost model needs its caveat")
    if not spec.get("rules"):
        raise SpecRefused("the spec needs its rules text")
    for band in spec.get("bands", ()):
        if not band.get("name") or not band.get("feature"):
            raise SpecRefused(f"a band needs a name and a feature: {band!r}")
        if bool(band.get("edges")) == bool(band.get("categories")):
            raise SpecRefused(f"band {band['name']!r} needs edges or categories, not both")
    for idea in spec.get("idea_status", ()):
        if idea.get("status") not in STATUSES:
            raise SpecRefused(f"status {idea.get('status')!r} is not one of {', '.join(STATUSES)}")
        if not str(idea.get("reason") or "").strip():
            raise SpecRefused(
                f"status {idea['status']!r} on {idea.get('feature')}/{idea.get('bucket')} needs its reason"
            )


# --------------------------------------------------------------------------- bands


def _fmt(v: float) -> str:
    return f"{v:g}"


def bucket_names(band: Mapping) -> list[str]:
    """A band's buckets in display order: `<a`, `a–b`, ..., `≥z` for edges; the categories as given."""
    if band.get("categories"):
        return [str(c) for c in band["categories"]]
    edges = list(band["edges"])
    names = [f"<{_fmt(edges[0])}"]
    names += [f"{_fmt(a)}–{_fmt(b)}" for a, b in zip(edges, edges[1:], strict=False)]
    names.append(f"≥{_fmt(edges[-1])}")
    return names


def bucket_of(band: Mapping, value) -> str | None:
    """The bucket `value` falls in, or None when it has no value or is not one of the categories."""
    if value is None:
        return None
    if band.get("categories"):
        return str(value) if str(value) in bucket_names(band) else None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    names = bucket_names(band)
    for i, edge in enumerate(band["edges"]):
        if v < edge:
            return names[i]
    return names[-1]


def _band_table(records: Sequence[Mapping], band: Mapping, unscored: bool) -> dict:
    order = bucket_names(band)
    table = _buckets.table(records, lambda r: bucket_of(band, (r.get("features") or {}).get(band["feature"])))
    rows = sorted(
        table["rows"], key=lambda row: order.index(row["bucket"]) if row["bucket"] in order else len(order)
    )
    out = []
    for row in rows:
        out.append(
            {
                "bucket": row["bucket"],
                "trades": row["trades"],
                "sessions": row["sessions"],
                "avg_net": NR if unscored else row["avg_net"],
                "win_rate": NR if unscored else row["win_rate"],
                "net": NR if unscored else row["net"],
                "thin": row["trades"] < _slices.MIN_N,
            }
        )
    return {
        "name": band["name"],
        "feature": band["feature"],
        "outcome": bool(band.get("outcome")),
        "rows": out,
        "no_value": table["skipped"],
    }


# --------------------------------------------------------------------------- pieces


def _netted(records: Sequence[Mapping]) -> list[Mapping]:
    return [r for r in records if r.get("net_pnl") is not None]


def _closed_order(r: Mapping) -> tuple:
    return (str(r.get("exit_time") or r.get("session") or ""), str(r.get("position_id") or ""))


def _round(v: float | None, places: int = 2):
    return None if v is None else round(v, places)


def _counterfactual(nets_credits: Sequence[tuple[float, float | None]], multiple: float) -> float:
    total = 0.0
    for net, credit in nets_credits:
        total += max(net, -multiple * credit) if (credit and net < 0) else net
    return round(total, 2)


def _headline(records: Sequence[Mapping], spec: Mapping, unscored: bool) -> dict:
    netted = _netted(records)
    nets = [r["net_pnl"] for r in sorted(netted, key=_closed_order)]
    raw = spec.get("counterfactual_multiple", 1.0)
    multiple = None if raw is None else float(raw)
    label = "credit not recorded" if multiple is None else f"losses held to {_fmt(multiple)}× credit"
    out: dict = {"trades": len(records), "counterfactual_label": label}
    if unscored:
        for k in (
            "win_rate",
            "net",
            "avg_win",
            "avg_loss",
            "profit_factor",
            "top3_loss_share",
            "max_drawdown",
            "counterfactual_net",
        ):
            out[k] = NR
        return out
    losses = sorted(v for v in nets if v < 0)
    pay = _metrics.payoff(nets)
    out.update(
        win_rate=_round(sum(1 for v in nets if v > 0) / len(nets), 4) if nets else None,
        net=round(sum(nets), 2),
        avg_win=pay.get("avg_win"),
        avg_loss=pay.get("avg_loss"),
        profit_factor=_metrics.profit_factor(nets),
        top3_loss_share=_round(sum(losses[:3]) / sum(losses), 4) if losses else None,
        max_drawdown=_metrics.max_drawdown([v for _, v in _metrics.session_nets_dated(records)]),
        counterfactual_net=(
            NR
            if multiple is None
            else _counterfactual([(r["net_pnl"], r.get("entry_credit")) for r in netted], multiple)
        ),
    )
    return out


def _cumulative(records: Sequence[Mapping]) -> dict:
    stop = _metrics.first_unscored(records)["session"]
    ordered = [
        r for r in sorted(_netted(records), key=_closed_order) if stop is None or str(r.get("session")) < stop
    ]
    labelled = {id(r) for r in sorted(ordered, key=lambda r: r["net_pnl"])[:_OUTLIERS] if r["net_pnl"] < 0}
    best = max(ordered, key=lambda r: r["net_pnl"], default=None)
    if best is not None and best["net_pnl"] > 0:
        labelled.add(id(best))
    running = 0.0
    points = []
    for r in ordered:
        running += r["net_pnl"]
        point = {"session": r.get("session"), "net": round(r["net_pnl"], 2), "running": round(running, 2)}
        if id(r) in labelled:
            point["label"] = r.get("label")
        points.append(point)
    return {"points": points, "stops_before": stop}


def _calendar(records: Sequence[Mapping]) -> list[dict]:
    dated = _metrics.session_nets_dated(records)
    sessions = sorted(str(r["session"]) for r in records if r.get("session"))
    return _session_calendar(
        dated, sessions[0] if sessions else None, None, sessions[-1] if sessions else None
    )


def _largest_losses(records: Sequence[Mapping], spec: Mapping) -> list[dict]:
    losers = sorted(
        (r for r in _netted(records) if r["net_pnl"] < 0), key=lambda r: (r["net_pnl"], _closed_order(r))
    )
    out = []
    for r in losers[:_LARGEST]:
        credit = r.get("entry_credit")
        feats = r.get("features") or {}
        out.append(
            {
                "label": r.get("label"),
                "session": r.get("session"),
                "net": round(r["net_pnl"], 2),
                "exit": _exit_label(spec, r.get("outcome")),
                "loss_over_credit": round(-r["net_pnl"] / credit, 2) if credit else None,
                "bands": {b["name"]: bucket_of(b, feats.get(b["feature"])) for b in spec.get("bands", ())},
            }
        )
    return out


def _exit_label(spec: Mapping, outcome) -> str | None:
    if outcome is None:
        return None
    return (spec.get("exit_reasons") or {}).get(outcome, outcome)


def _status(spec: Mapping, feature: str, bucket: str) -> dict:
    for idea in spec.get("idea_status", ()):
        if idea.get("feature") == feature and idea.get("bucket") == bucket:
            return {"status": idea["status"], "reason": idea["reason"]}
    return {"status": "not adopted", "reason": None}


def _ideas(bands: Sequence[dict], scope_avg: float | None, spec: Mapping) -> tuple[list[dict], list[dict]]:
    avoid: list[dict] = []
    improve: list[dict] = []
    for band in bands:
        if band.get("outcome"):
            continue
        sized = [row for row in band["rows"] if row["trades"] >= _slices.MIN_N and row["avg_net"] != NR]
        for row in sized:
            if row["avg_net"] < 0:
                avoid.append(_idea(band, row, spec))
        best = max(sized, key=lambda row: row["avg_net"], default=None)
        if best is not None and scope_avg is not None and best["avg_net"] > scope_avg:
            improve.append(_idea(band, best, spec))
    avoid.sort(key=lambda i: (i["avg_net"], i["band"], i["bucket"]))
    improve.sort(key=lambda i: (-i["avg_net"], i["band"], i["bucket"]))
    return avoid, improve


def _idea(band: Mapping, row: Mapping, spec: Mapping) -> dict:
    return {
        "band": band["name"],
        "bucket": row["bucket"],
        "trades": row["trades"],
        "avg_net": row["avg_net"],
        "win_rate": row["win_rate"],
        **_status(spec, band["feature"], row["bucket"]),
    }


def _history(records: Sequence[Mapping], spec: Mapping) -> list[dict]:
    rows = []
    for r in sorted(
        records,
        key=lambda r: (str(r.get("entry_time") or r.get("session") or ""), str(r.get("position_id") or "")),
    ):
        gross, credit = r.get("gross_pnl"), r.get("entry_credit")
        rows.append(
            {
                "label": r.get("label"),
                "session": r.get("session"),
                "entry_time": r.get("entry_time"),
                "exit_time": r.get("exit_time"),
                # Signed cash: the credit taken in, and what closing it paid (gross less that credit).
                "entry": _round(credit),
                "exit": _round(gross - credit) if (gross is not None and credit is not None) else None,
                "gross": _round(gross),
                "fees": _round(r.get("fees")),
                "settlement": _round(r.get("settlement")),
                "slippage": _round(r.get("slippage")),
                "slippage_basis": r.get("slippage_basis"),
                "net": _round(r.get("net_pnl")),
                "fee_estimated": bool(r.get("fee_estimated")),
                "ended": _exit_label(spec, r.get("outcome")),
            }
        )
    return rows


# --------------------------------------------------------------------------- the report


def build(records: Sequence[Mapping], spec: Mapping, *, scope: Mapping | None = None) -> dict:
    """The report over `records` (one scope: never two modes or two pooled groups) as a dict, its keys
    `SECTIONS` plus `scope` (what the caller says this scope is: mode, name, window, as_of). Pure."""
    validate_spec(spec)
    records = list(records)
    netted = _netted(records)
    unscored = len(netted) < len(records)
    fill = spec["fill_and_cost"]
    report: dict = {"scope": dict(scope or {})}
    report["rules"] = list(spec["rules"])
    report["fill_and_cost"] = {"text": list(fill.get("text") or ()), "caveat": fill["caveat"]}
    if spec.get("method"):
        report["method"] = list(spec["method"])
    report["headline"] = _headline(records, spec, unscored)
    report["cumulative"] = _cumulative(records)
    report["calendar"] = _calendar(records)
    report["trades_sorted"] = [
        {"label": r.get("label"), "session": r.get("session"), "net": round(r["net_pnl"], 2)}
        for r in sorted(netted, key=lambda r: (r["net_pnl"], _closed_order(r)))
    ]
    if len(netted) < MIN_TRADES:
        withheld = {"withheld": True, "trades": len(netted), "needed": MIN_TRADES}
        report["bands"] = dict(withheld)
        report["largest_losses"] = _largest_losses(records, spec)
        report["avoid"] = dict(withheld)
        report["improve"] = dict(withheld)
    else:
        bands = [_band_table(records, b, unscored) for b in spec.get("bands", ())]
        scope_avg = None if unscored or not netted else sum(r["net_pnl"] for r in netted) / len(netted)
        avoid, improve = _ideas(bands, scope_avg, spec)
        report["bands"] = {"withheld": False, "min_n": _slices.MIN_N, "tables": bands}
        report["largest_losses"] = _largest_losses(records, spec)
        report["avoid"] = {"withheld": False, "rows": avoid}
        report["improve"] = {"withheld": False, "rows": improve}
    report["footnote"] = {
        "trades": len(records),
        "netted": len(netted),
        "no_net": len(records) - len(netted),
        "fee_estimated": sum(1 for r in records if r.get("fee_estimated")),
        "sessions": len({r.get("session") for r in records if r.get("session")}),
        "notes": list(spec.get("footnote") or ()),
    }
    report["history"] = _history(records, spec)
    return {k: report[k] for k in ("scope", *SECTIONS) if k in report}


def dumps(report: Mapping) -> str:
    """The report as JSON, byte-identical for the same report."""
    return json.dumps(report, sort_keys=True, indent=2, ensure_ascii=False)
