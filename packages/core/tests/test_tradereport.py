"""core.tradereport: one module's trade-analysis report, a pure function over closed records."""

from __future__ import annotations

import pytest

from cherrypick.core import metrics, slices, tradereport


def _spec(**over):
    spec = {
        "rules": ["Sell a condor."],
        "fill_and_cost": {"text": ["Mid less slippage."], "caveat": "Optimistic by an unknown amount."},
        "bands": [
            {"name": "Credit", "feature": "credit", "edges": [100, 200]},
            {"name": "Side", "feature": "side", "categories": ["none", "put", "call", "both"]},
        ],
        "exit_reasons": {"stopped": "stop"},
        "counterfactual_multiple": 1.0,
    }
    spec.update(over)
    return spec


_WEEKDAYS = [f"2026-11-{d:02d}" for d in (2, 3, 4, 5, 6, 9, 10, 11, 12, 13, 16, 17, 18, 19, 20)]


def _rec(i, net, *, session=None, credit=150.0, side="none", outcome="expired", fee_estimated=False):
    session = session or _WEEKDAYS[i % len(_WEEKDAYS)]
    return {
        "label": f"T{i}",
        "session": session,
        "entry_time": f"{session}T10:{i % 60:02d}:00",
        "exit_time": f"{session}T15:{i % 60:02d}:00",
        "position_id": f"p{i:04d}",
        "net_pnl": net,
        "gross_pnl": None if net is None else net + 5.0,
        "fees": 5.0,
        "settlement": 0.0,
        "slippage": 1.0,
        "slippage_basis": "in_gross",
        "entry_credit": credit,
        "capital": 500.0,
        "outcome": outcome,
        "fee_estimated": fee_estimated,
        "features": {"credit": credit, "side": side},
    }


def _many(n=60):
    out = []
    for i in range(n):
        net = (-200.0 - i) if i % 4 == 0 else (40.0 + i)
        out.append(
            _rec(
                i,
                net,
                credit=50.0 + (i % 3) * 80,
                side=("put" if i % 4 == 0 else "none"),
                outcome=("stopped" if i % 4 == 0 else "expired"),
            )
        )
    return out


def test_same_records_give_identical_report():
    a = tradereport.dumps(tradereport.build(_many(), _spec(), scope={"mode": "paper"}))
    b = tradereport.dumps(tradereport.build(list(reversed(_many())), _spec(), scope={"mode": "paper"}))
    assert a == b


def test_sections_and_order():
    report = tradereport.build(_many(), _spec())
    assert list(report) == ["scope", *(s for s in tradereport.SECTIONS if s != "method")]
    with_method = tradereport.build(_many(), _spec(method=["How the move is read."]))
    assert list(with_method) == ["scope", *tradereport.SECTIONS]


def test_spec_without_caveat_is_refused():
    with pytest.raises(tradereport.SpecRefused):
        tradereport.build(_many(), _spec(fill_and_cost={"text": ["x"], "caveat": ""}))


def test_headline_matches_core_metrics():
    recs = _many()
    h = tradereport.build(recs, _spec())["headline"]
    nets = [r["net_pnl"] for r in sorted(recs, key=lambda r: r["exit_time"])]
    assert h["profit_factor"] == metrics.profit_factor(nets)
    pay = metrics.payoff(nets)
    assert (h["avg_win"], h["avg_loss"]) == (pay["avg_win"], pay["avg_loss"])
    assert h["max_drawdown"] == metrics.max_drawdown([v for _, v in metrics.session_nets_dated(recs)])
    assert h["net"] == round(sum(nets), 2)
    losses = sorted(v for v in nets if v < 0)
    assert h["top3_loss_share"] == round(sum(losses[:3]) / sum(losses), 4)
    # every loss floored at 1x its credit
    assert h["counterfactual_net"] == round(sum(max(r["net_pnl"], -r["entry_credit"]) for r in recs), 2)


def test_no_net_row_makes_totals_nr():
    recs = _many()
    recs[10] = _rec(10, None, session="2026-11-12")
    report = tradereport.build(recs, _spec())
    for k in ("net", "win_rate", "profit_factor", "avg_win", "max_drawdown", "counterfactual_net"):
        assert report["headline"][k] == tradereport.NR
    for table in report["bands"]["tables"]:
        assert all(
            row["avg_net"] == tradereport.NR and row["win_rate"] == tradereport.NR for row in table["rows"]
        )
    assert all(p["session"] < "2026-11-12" for p in report["cumulative"]["points"])
    assert report["cumulative"]["stops_before"] == "2026-11-12"
    assert report["footnote"]["no_net"] == 1


def test_fee_estimated_counts_and_is_flagged():
    recs = _many()
    recs[3] = _rec(3, 77.0, fee_estimated=True)
    report = tradereport.build(recs, _spec())
    assert report["footnote"]["fee_estimated"] == 1
    assert report["headline"]["net"] == round(sum(r["net_pnl"] for r in recs), 2)
    assert any(row["fee_estimated"] for row in report["history"])


def test_cumulative_outliers_calendar_sorted():
    recs = _many()
    report = tradereport.build(recs, _spec())
    pts = report["cumulative"]["points"]
    assert pts[-1]["running"] == report["headline"]["net"]
    labelled = {p["label"] for p in pts if "label" in p}
    worst3 = {r["label"] for r in sorted(recs, key=lambda r: r["net_pnl"])[:3]}
    best = max(recs, key=lambda r: r["net_pnl"])["label"]
    assert labelled == worst3 | {best}
    nets = [t["net"] for t in report["trades_sorted"]]
    assert nets == sorted(nets) and len(nets) == len(recs)
    cal = {c["date"]: c.get("net") for c in report["calendar"]}
    for day, net in metrics.session_nets_dated(recs):
        assert cal[day] == net


@pytest.mark.parametrize("n,withheld", [(49, True), (50, False)])
def test_bands_withheld_under_fifty(n, withheld):
    report = tradereport.build(_many(n), _spec())
    for section in ("bands", "avoid", "improve"):
        assert report[section]["withheld"] is withheld
    if withheld:
        assert report["bands"] == {"withheld": True, "trades": 49, "needed": 50}
        assert "tables" not in report["bands"]


def test_largest_losses_rows():
    recs = _many()
    rows = tradereport.build(recs, _spec())["largest_losses"]
    worst = sorted(recs, key=lambda r: r["net_pnl"])[:5]
    assert [r["label"] for r in rows] == [w["label"] for w in worst]
    first = rows[0]
    assert first["exit"] == "stop"
    assert first["loss_over_credit"] == round(-worst[0]["net_pnl"] / worst[0]["entry_credit"], 2)
    assert set(first["bands"]) == {"Credit", "Side"}
    nocredit = [_rec(0, -50.0, credit=None)]
    assert tradereport.build(nocredit, _spec())["largest_losses"][0]["loss_over_credit"] is None


def test_idea_status_default_override_and_refusal():
    recs = []
    for i in range(100):
        put = i < 40
        recs.append(_rec(i, -30.0 if put else 60.0, side="put" if put else "none", credit=150.0))
    report = tradereport.build(recs, _spec())
    avoid = report["avoid"]["rows"]
    assert [(a["band"], a["bucket"]) for a in avoid] == [("Side", "put")]
    assert avoid[0]["status"] == "not adopted" and avoid[0]["trades"] >= slices.MIN_N
    assert [(i["band"], i["bucket"]) for i in report["improve"]["rows"]] == [("Side", "none")]
    over = _spec(
        idea_status=[{"feature": "side", "bucket": "put", "status": "forward-test", "reason": "item 150"}]
    )
    assert tradereport.build(recs, over)["avoid"]["rows"][0]["status"] == "forward-test"
    with pytest.raises(tradereport.SpecRefused):
        tradereport.build(
            recs,
            _spec(idea_status=[{"feature": "side", "bucket": "put", "status": "adopted", "reason": "x"}]),
        )


def test_history_rows_add_up():
    rows = tradereport.build(_many(), _spec())["history"]
    for row in rows:
        assert round(row["entry"] + row["exit"], 2) == row["gross"]
        assert round(row["gross"] - row["fees"] - row["settlement"], 2) == row["net"]


def test_outcome_band_is_never_a_candidate():
    recs = [_rec(i, -30.0 if i < 40 else 60.0, side="put" if i < 40 else "none") for i in range(100)]
    spec = _spec()
    spec["bands"] = [dict(b, outcome=True) if b["feature"] == "side" else b for b in spec["bands"]]
    report = tradereport.build(recs, spec)
    assert all(i["band"] != "Side" for i in report["avoid"]["rows"] + report["improve"]["rows"])
    assert any(t["outcome"] for t in report["bands"]["tables"])


def test_counterfactual_off_reads_nr():
    rep = tradereport.build(_many(), _spec(counterfactual_multiple=None))
    h = rep["headline"]
    assert h["counterfactual_net"] == tradereport.NR
    assert "not recorded" in h["counterfactual_label"]


def test_counterfactual_key_omitted_builds_as_one():
    spec = _spec()
    del spec["counterfactual_multiple"]
    assert tradereport.build(_many(), spec) == tradereport.build(_many(), _spec())
