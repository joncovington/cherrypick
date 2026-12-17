"""A kit study's trade-analysis report (`study.tradereport`, `read study-trade-report`): invented results
and rows only."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from cherrypick.core import tradereport as core_tr

from cherrypick.backtest import __main__ as cli
from cherrypick.backtest.study import compare, tradereport
from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import rule as kit_rule

RULE = {
    "t_bar": 2.0,
    "min_n": 5,
    "holdout_min_n": 5,
    "tail": {"per_year": 50, "resamples": 200, "seed": 7},
    "delta": True,
    "splits": [],
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
}


def _weekdays(year: int) -> list[str]:
    d, out = date(year, 1, 2), []
    while d.year == year:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _row(day: str, arm_shift: float, bp: float) -> dict:
    monday = date.fromisoformat(day).weekday() == 0
    net = (-60.0 if monday else 25.0) + arm_shift
    how = "stopped" if monday else "expired"
    return {"date": day, "net": net, "cost": 3.0, "bp": bp, "days": 1, "rate": 0.04, "financed": 0.5,
            "credit": 2.0, "how": how}  # fmt: skip


def _write(root, name, *, years=(2020,), splits=(), bp=1000.0):
    days = [d for y in years for d in _weekdays(y)]
    arms = {a: [_row(d, k, bp) for d in days] for k, a in enumerate(("hold", "stop1"))}
    rule = {**RULE, "splits": list(splits)}
    doc = {"item": name, **kit_rule.evaluate(rule, arms), "inputs": {"sha256": name}}
    lines = kit_rows.lines(
        study=name, block=doc, inputs=doc["inputs"], by_fill={"model": arms, "mid": arms},
        verdict_fill="model",
        judged={"from": f"{years[0]}-01-01", "through": f"{years[-1]}-12-31"},
    )  # fmt: skip
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "results.json").write_text(json.dumps(doc, default=str), encoding="utf-8")
    kit_rows.write(folder, lines, smoke=False)
    return folder


def test_one_scope_per_arm_and_judged_window(tmp_path):
    folder = _write(tmp_path, "item1", years=(2020, 2021), splits=["2021-01-01"])
    doc = tradereport.document(folder)
    assert doc["mode"] == "backtest" and doc["study"] == "item1"
    keys = [(s["scope"]["arm"], s["scope"]["part"]) for s in doc["scopes"]]
    assert sorted(keys) == sorted({(a, p) for a in ("hold", "stop1") for p in (0, 1)} & set(keys))
    assert {p for _a, p in keys} >= {0}
    for s in doc["scopes"]:
        sc = s["scope"]
        assert sc["mode"] == "backtest" and sc["name"] == f"{sc['arm']} · {sc['window']}"
        assert sc["as_of"] == sc["through"]
        assert s["trades"] == s["report"]["headline"]["trades"]
    one = tradereport.document(_write(tmp_path, "item2"))
    assert [s["scope"]["arm"] for s in one["scopes"]] == ["hold", "stop1"]


def test_record_mapping(tmp_path):
    doc = tradereport.document(_write(tmp_path, "item1"))
    rep = doc["scopes"][0]["report"]
    assert rep["headline"]["counterfactual_net"] == core_tr.NR
    raw = {"date": "2020-01-06", "net": 10.0, "cost": 3.0, "bp": 900.0, "how": None}
    row = tradereport._record(0, raw, None)
    assert row["gross_pnl"] - row["fees"] == row["net_pnl"]
    assert (row["entry_time"], row["exit_time"], row["settlement"], row["slippage"]) == (None,) * 4
    assert row["entry_credit"] is None and row["outcome"] == tradereport.NOT_RECORDED
    no_cost = tradereport._record(1, {"date": "2020-01-06", "net": 10.0, "bp": 900.0}, None)
    assert no_cost["gross_pnl"] is None and no_cost["fees"] is None


def test_bands_and_candidates(tmp_path):
    # Friday's close is Monday's prior close, so the losing Mondays read high and the rest low.
    days = _weekdays(2019) + _weekdays(2020)
    vix = {d: 30.0 if date.fromisoformat(d).weekday() == 4 else 14.0 for d in days}
    doc = tradereport.document(_write(tmp_path, "item1"), vix=vix)
    rep = doc["scopes"][0]["report"]
    assert [b["name"] for b in rep["bands"]["tables"]] == ["VIX band (prior close)", "Ending"]
    avoid = rep["avoid"]["rows"]
    assert any(c.get("bucket") == "high" and c["status"] == "not adopted" for c in avoid), avoid
    assert all(c.get("band") != "Ending" for c in avoid + rep["improve"]["rows"])
    no_vix = tradereport.document(_write(tmp_path, "item2"))["scopes"][0]["report"]
    vix_band = next(b for b in no_vix["bands"]["tables"] if b["name"] == "VIX band (prior close)")
    assert json.dumps(vix_band).count("no prior close") >= 1


def test_text_sections(tmp_path):
    rep = tradereport.document(_write(tmp_path, "item1"))["scopes"][0]["report"]
    assert "research/items/item1.md" in " ".join(rep["rules"])
    assert "model" in " ".join(rep["fill_and_cost"]["text"])
    assert rep["fill_and_cost"]["caveat"] == tradereport.FILL_CAVEAT
    assert rep["method"] == tradereport.METHOD
    assert rep["footnote"]["notes"] == tradereport.FOOTNOTE


def test_refusals(tmp_path, monkeypatch):
    bare = tmp_path / "item1"
    bare.mkdir()
    (bare / "results.json").write_text(json.dumps({"rule": RULE, "arms": {}}), encoding="utf-8")
    with pytest.raises(compare.NotComparable, match="no rows file"):
        tradereport.document(bare)
    yearly = tmp_path / "item2"
    yearly.mkdir()
    doc = {"rule": {**RULE, "splits": "yearly"}, "arms": {}}
    (yearly / "results.json").write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(compare.NotComparable, match="yearly"):
        tradereport.document(yearly)
    with pytest.raises(compare.NotComparable, match="returns on buying power"):
        tradereport.document(_write(tmp_path, "item3", bp=1))
    real = compare.load
    monkeypatch.setattr(compare, "load", lambda f: {**real(f), "doc": {**real(f)["doc"], "observation": {}}})
    with pytest.raises(compare.NotComparable, match="an observation has no judged window"):
        tradereport.document(_write(tmp_path, "item4"))


def test_design_only_drops_later_parts(tmp_path):
    folder = _write(tmp_path, "item1", years=(2020, 2021), splits=["2021-01-01"])
    whole = tradereport.document(folder)
    cut = tradereport.document(folder, design_only=True)
    assert {s["scope"]["part"] for s in cut["scopes"]} == {0}
    assert len(cut["scopes"]) < len(whole["scopes"]) and cut["cut_before"] == "2021-01-01"
    plain = tradereport.document(_write(tmp_path, "item2"), design_only=True)
    assert "cut_before" not in plain and plain["scopes"]


def test_read_verb(tmp_path, monkeypatch, capsys):
    from cherrypick.core import volindex

    from cherrypick.backtest import paths

    root = tmp_path / "research"
    _write(root, "item1")
    _write(root, "item2", bp=1)
    before = sorted(p.relative_to(root) for p in root.rglob("*"))
    monkeypatch.setattr(paths, "results_dir", lambda: root.parent)
    monkeypatch.setattr(volindex, "closes", lambda index, folder=None: {})
    assert cli.main(["read", "study-trade-report"]) == 0
    listed = json.loads(capsys.readouterr().out)["studies"]
    assert [(x["study"], x["covered"]) for x in listed] == [("item1", True), ("item2", False)]
    assert cli.main(["read", "study-trade-report", "--ids", "item1", "--arm", "stop1"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["ok"] and got["report"]["scope"]["arm"] == "stop1" and len(got["scopes"]) == 2
    assert cli.main(["read", "study-trade-report", "--ids", "item2"]) == 1
    assert "returns" in json.loads(capsys.readouterr().out)["error"]
    assert sorted(p.relative_to(root) for p in root.rglob("*")) == before
