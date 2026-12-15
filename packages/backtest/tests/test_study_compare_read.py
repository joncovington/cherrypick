"""Compare › studies' read (`study.compare`, `read study-compare`): invented results and rows only."""

from __future__ import annotations

import json

import pytest

from cherrypick.backtest import __main__ as cli
from cherrypick.backtest.study import compare
from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import rule as kit_rule

RULE = {
    "t_bar": 2.0,
    "min_n": 5,
    "tail": {"per_year": 50, "resamples": 200, "seed": 7},
    "delta": True,
    "splits": [],
    "holm": {"alpha": 0.05, "bars": ["capital", "delta"]},
    "coverage": {"max_skipped_share": 0.1},
}


def _days(year: int) -> list[str]:
    return [f"{year}-{m:02d}-{d:02d}" for m in range(2, 12) for d in (5, 12, 19)]


def _row(day: str, i: int, net0: float) -> dict:
    return {"date": day, "net": net0 + (i % 5) - 2, "cost": 1.0, "bp": 1000.0, "days": 1, "rate": 0.04,
            "financed": 0.5, "credit": 2.0, "how": "settled 0 itm"}  # fmt: skip


def _arms(days: list[str], net0: float = 10.0) -> dict[str, list[dict]]:
    return {a: [_row(d, i, net0 + k) for i, d in enumerate(days)] for k, a in enumerate(("hold", "stop1"))}


def _write_study(
    root, name, *, judged_year, seen_year=None, fills=("model", "mid"), tamper=None, verdict_fill="model"
):
    """One study's folder: its result over the judged year and its rows file, both as the kit writes."""
    judged = _days(judged_year)
    seen = _days(seen_year) if seen_year else []
    arms = _arms(judged)
    every = {f: _arms(judged + seen, 10.0 if f == "model" else 12.0) for f in fills}
    cov = {a: {"eligible": judged, "skipped": []} for a in arms}
    doc = {"item": name, **kit_rule.evaluate(RULE, arms, coverage=cov), "inputs": {"sha256": name}}
    if tamper:
        tamper(doc)
    reported = (
        [{"key": "seen", "from": f"{seen_year}-01-01", "through": f"{seen_year}-12-31"}] if seen_year else []
    )
    lines = kit_rows.lines(
        study=name, block=doc, inputs=doc["inputs"], by_fill=every, verdict_fill=verdict_fill,
        judged={"from": f"{judged_year}-01-01", "through": f"{judged_year}-12-31"}, reported=reported,
    )  # fmt: skip
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "results.json").write_text(json.dumps(doc, default=str), encoding="utf-8")
    kit_rows.write(folder, lines, smoke=False)
    return folder


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "research"
    _write_study(r, "item1", judged_year=2020, seen_year=2022)
    _write_study(r, "item2", judged_year=2022)
    return r


def _cells(out, study):
    s = next(x for x in out["studies"] if x["study"] == study)
    return {a["arm"]: {c["column"]: c for c in a["cells"]} for a in s["arms"]}


def test_columns_are_each_picks_windows_merged_then_the_whole_span(root):
    out = compare.compare(root, ["item1", "item2"], workers=1)
    assert out["ok"]
    cols = [(c["from"], c["through"], c["whole"]) for c in out["columns"]]
    assert cols == [("2020-01-01", "2020-12-31", False), ("2022-01-01", "2022-12-31", False),
                    ("2020-01-01", "2022-12-31", True)]  # fmt: skip
    assert out["columns"][1]["judged"] == ["item2"] and out["columns"][1]["reported"] == ["item1"]


def test_each_cell_is_a_verdict_a_reading_or_words(root):
    out = compare.compare(root, ["item1", "item2"], workers=1)
    one, two = _cells(out, "item1")["hold"], _cells(out, "item2")["hold"]
    assert one["c0"]["kind"] == "verdict" and two["c1"]["kind"] == "verdict"
    assert one["c1"]["kind"] == "reading" and "verdict" not in one["c1"]
    assert one["c2"] == {"column": "c2", "kind": "empty", "words": compare.PARTLY}
    assert two["c0"] == {"column": "c0", "kind": "empty", "words": compare.NOT_HERE}
    assert one["c1"]["rows"] == 30 and one["c1"]["first"] == "2022-02-05"
    assert set(one["c1"]["bars"]) == {"capital", "tail", "delta"}


def test_a_verdict_cell_is_the_record_never_recomputed(tmp_path):
    def tamper(doc):
        doc["arms"]["hold"]["parts"][0]["bars"]["capital"]["t"] = -9.5
        doc["arms"]["hold"]["parts"][0]["verdict"] = "fail"

    root = tmp_path / "research"
    _write_study(root, "item3", judged_year=2020, tamper=tamper)
    cell = _cells(compare.compare(root, ["item3"], workers=1), "item3")["hold"]["c0"]
    assert cell["kind"] == "verdict" and cell["capital_t"] == -9.5 and cell["verdict"] == "fail"


def test_every_mid_cell_is_a_reading_and_a_model_only_study_says_so(root, tmp_path):
    out = compare.compare(root, ["item1", "item2"], "mid", workers=1)
    kinds = {c["kind"] for s in out["studies"] for a in s["arms"] for c in a["cells"]}
    assert "verdict" not in kinds and "reading" in kinds
    only = tmp_path / "only"
    _write_study(only, "item4", judged_year=2020, fills=("model",))
    cells = _cells(compare.compare(only, ["item4"], "mid", workers=1), "item4")["hold"]
    assert {c["kind"] for c in cells.values()} == {"empty"}
    assert cells["c0"]["words"] == "this study recorded the model fill only"


def test_a_study_that_recorded_only_its_verdict_fill_reads_on_model(tmp_path):
    root = tmp_path / "research"
    _write_study(root, "item5", judged_year=2020, seen_year=2022, fills=("verdict",), verdict_fill="verdict")
    out = compare.compare(root, ["item5"], workers=1)
    cells = _cells(out, "item5")["hold"]
    assert cells["c0"]["kind"] == "verdict" and cells["c1"]["kind"] == "reading"
    study = next(x for x in out["studies"] if x["study"] == "item5")
    assert study["fills"] == ["verdict"] and study["verdict_fill"] == "verdict"
    years = out["detail"]["years"]["arms"][0]["cells"]
    assert years[0] == {"year": 2020, "n": 30, "mean_net": 12.0}
    mid = _cells(compare.compare(root, ["item5"], "mid", workers=1), "item5")["hold"]
    assert {c["words"] for c in mid.values()} == {"this study recorded the verdict fill only"}


def test_rows_that_are_not_the_results_are_refused(root):
    res = root / "item2" / "results.json"
    doc = json.loads(res.read_text(encoding="utf-8"))
    res.write_text(json.dumps({**doc, "inputs": {"sha256": "another run"}}), encoding="utf-8")
    assert {"study": "item2", "comparable": False, "why": "rows do not match the result"} in compare.listing(
        root
    )
    doc["arms"]["hold"]["parts"][0]["n"] += 1
    res.write_text(json.dumps(doc), encoding="utf-8")
    out = compare.compare(root, ["item1", "item2"], workers=1)
    assert out["studies"][-1] == {
        "study": "item2",
        "comparable": False,
        "why": "rows do not match the result",
    }


def test_only_the_result_and_its_rows_file_are_read(root):
    before = compare.compare(root, ["item1", "item2"], workers=1)
    planted = root / "item2" / "holdout-read"
    planted.mkdir()
    (planted / "rows.json").write_text(
        json.dumps([{"date": "2020-03-03", "net": 999.0, "arm": "hold", "fill": "model"}]), encoding="utf-8"
    )
    (root / "item2" / "trades-2020.jsonl").write_text("{}\n", encoding="utf-8")
    assert compare.compare(root, ["item1", "item2"], workers=1) == before


def test_the_listing_says_why_a_study_cannot_be_compared(root):
    (root / "item5").mkdir()
    (root / "item5" / "results.json").write_text(json.dumps({"rule": RULE, "arms": {}}), encoding="utf-8")
    (root / "item6").mkdir()
    yearly = {"rule": {**RULE, "splits": "yearly"}, "arms": {}}
    (root / "item6" / "results.json").write_text(json.dumps(yearly), encoding="utf-8")
    got = {x["study"]: x.get("why") for x in compare.listing(root)}
    assert got == {"item1": None, "item2": None, "item5": "no rows file", "item6": "a yearly rule"}


def test_readings_in_parallel_match_readings_in_line(root):
    assert compare.compare(root, ["item1", "item2"], workers=2) == compare.compare(
        root, ["item1", "item2"], workers=1
    )


def test_the_read_verb_lists_and_compares(root, monkeypatch, capsys):
    from cherrypick.core import volindex

    from cherrypick.backtest import paths

    monkeypatch.setattr(paths, "results_dir", lambda: root.parent)
    monkeypatch.setattr(volindex, "closes", lambda index, folder=None: {})
    assert cli.main(["read", "study-compare"]) == 0
    assert [x["study"] for x in json.loads(capsys.readouterr().out)["studies"]] == ["item1", "item2"]
    assert cli.main(["read", "study-compare", "--ids", "item1,item2", "--fill", "mid"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["fill"] == "mid" and len(got["columns"]) == 3
    assert cli.main(["read", "study-compare", "--ids", ",".join(f"item{i}" for i in range(7))]) == 1


# --------------------------------------------------------------------------- slice 2: the detail block
from cherrypick.core.stats.welch import welch_t  # noqa: E402

from cherrypick.backtest.study import detail  # noqa: E402

SPLIT_RULE = {
    **{k: v for k, v in RULE.items() if k != "coverage"},
    "splits": ["2021-01-01"],
    "holdout_min_n": 5,
}


def _vix(days, value):
    """An invented VIX series: `value` on the trading day before each session (none on the session)."""
    from datetime import date, timedelta

    return {(date.fromisoformat(d) - timedelta(days=1)).isoformat(): value(d) for d in days}


def _write_split_study(root, name):
    """A study judged over 2020 and 2021 with a split at 2021-01-01, and a reported window in 2022."""
    days = _days(2020) + _days(2021)
    arms = _arms(days)
    doc = {"item": name, **kit_rule.evaluate(SPLIT_RULE, arms), "inputs": {"sha256": name}}
    every = {"model": _arms(days + _days(2022))}
    lines = kit_rows.lines(
        study=name, block=doc, inputs=doc["inputs"], by_fill=every, verdict_fill="model",
        judged={"from": "2020-01-01", "through": "2021-12-31"},
        reported=[{"key": "seen", "from": "2022-01-01", "through": "2022-12-31"}],
    )  # fmt: skip
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "results.json").write_text(json.dumps(doc, default=str), encoding="utf-8")
    kit_rows.write(folder, lines, smoke=False)


def test_detail_rides_beside_the_table_and_each_arm_names_its_baseline(root):
    out = compare.compare(root, ["item1", "item2"], workers=1)
    assert set(out["detail"]) == {"cumulative", "pairs", "bands", "filters", "years", "whole"}
    arms = {a["arm"]: a for a in out["studies"][0]["arms"]}
    assert arms["hold"]["baseline"] is True and arms["stop1"]["baseline"] is False
    assert isinstance(arms["hold"]["failed"], list)
    assert detail.baseline_of(["stop1", "stop2"]) == "stop1"


def test_a_design_only_pick_sums_nothing_past_its_first_split(tmp_path):
    root = tmp_path / "research"
    _write_split_study(root, "item7")
    cut = compare.compare(
        root, ["item7"], workers=1, design_only=["item7"], vix=_vix(_days(2022), lambda d: 20.0)
    )
    assert cut["studies"][0]["cut_before"] == "2021-01-01"
    d = cut["detail"]
    assert all(p[0] < "2021-01-01" for c in d["cumulative"] for p in c["points"])
    assert all(c["words"] == detail.PAST for a in d["years"]["arms"] for c in a["cells"] if c["year"] >= 2021)
    assert all(w["through"] < "2021-01-01" for w in d["whole"])
    assert all(sum(g["n"] for g in a["groups"]) == 30 for a in d["bands"]["arms"])
    whole = compare.compare(root, ["item7"], workers=1, vix=_vix(_days(2022), lambda d: 20.0))
    assert "cut_before" not in whole["studies"][0]
    assert any(p[0] >= "2022-01-01" for c in whole["detail"]["cumulative"] for p in c["points"])


def test_a_pair_in_a_column_reaching_a_design_only_split_says_so(tmp_path):
    # The table blanks every cell of such a column (`drop_seen_holdout`); its pairs say why too, even
    # where the design part alone would give a figure.
    root = tmp_path / "research"
    _write_split_study(root, "item7")
    out = compare.compare(root, ["item7"], workers=1, design_only=["item7"])
    reach = {c["key"] for c in out["columns"] if c["through"] >= "2021-01-01"}
    early = {c["key"] for c in out["columns"]} - reach
    cells = out["detail"]["pairs"][0]["cells"]
    assert reach and early
    assert all(c == {"column": c["column"], "words": detail.PAST} for c in cells if c["column"] in reach)
    assert all("sessions" in c for c in cells if c["column"] in early)


def test_a_model_only_study_on_mid_says_so_in_every_card(tmp_path):
    root = tmp_path / "only"
    _write_study(root, "item4", judged_year=2020, fills=("model",))
    _write_study(root, "item5", judged_year=2020)
    parents = {"item4": {"study": "item4", "filter": {"measure": "prior_vix_close", "above": 18.0}}}
    vix = _vix(_days(2020), lambda d: 20.0)
    d = compare.compare(root, ["item4", "item5"], "mid", workers=1, vix=vix, parents=parents)["detail"]
    words = "this study recorded the model fill only"
    assert {c["words"] for p in d["pairs"] if "item4" in (p["a"]["study"], p["b"]["study"])
            for c in p["cells"]} == {words}  # fmt: skip
    assert {c["words"] for a in d["years"]["arms"] if a["study"] == "item4" for c in a["cells"]} == {words}
    assert {w["words"] for w in d["whole"] if w["study"] == "item4"} == {words}
    assert {g["words"] for a in d["bands"]["arms"] if a["study"] == "item4" for g in a["groups"]} == {words}
    assert d["filters"][0]["note"] == words and d["filters"][0]["arms"] == []
    assert {c["words"] for c in d["cumulative"] if c["study"] == "item4"} == {words}


def test_cumulative_net_runs_in_cents_one_point_a_trade(root):
    d = compare.compare(root, ["item2"], workers=1)["detail"]
    hold = next(c for c in d["cumulative"] if c["arm"] == "hold")
    nets = [10 + (i % 5) - 2 for i in range(30)]
    assert [p[1] for p in hold["points"]] == [round(sum(nets[: i + 1]) * 100) for i in range(30)]
    assert hold["judged"] == [{"from": "2022-01-01", "through": "2022-12-31", "judged": True}]


def test_a_pair_is_the_mean_difference_on_shared_sessions_with_its_t():
    a = [
        {"date": f"2020-01-0{i}", "net": v}
        for i, v in zip((2, 3, 6, 7), (11.0, 12.0, 13.0, 99.0), strict=True)
    ]
    b = [{"date": f"2020-01-0{i}", "net": 10.0} for i in (2, 3, 6)]
    # By hand: differences 1, 2, 3 on the three shared days; mean 2, sd 1, t = 2 / (1 / sqrt 3).
    assert detail.pair_cell(a, b) == {"sessions": 3, "mean_diff": 2.0, "t": round(2 * 3**0.5, 2)}
    assert detail.pair_cell(b, b) == {"sessions": 3, "words": detail.NONE}
    plus = [{**r, "net": r["net"] + 1.5} for r in b]
    assert detail.pair_cell(plus, b) == {"sessions": 3, "mean_diff": 1.5, "words": detail.SAME}
    assert detail.pair_cell(a[:1], b) == {"sessions": 1, "words": detail.FEW}


def test_pairs_are_derived_within_each_study_and_across_picks(root):
    d = compare.compare(root, ["item1", "item2"], workers=1)["detail"]
    got = [(p["kind"], p["a"]["study"], p["a"]["arm"], p["b"]["study"], p["b"]["arm"]) for p in d["pairs"]]
    assert got == [
        ("within", "item1", "stop1", "item1", "hold"),
        ("within", "item2", "stop1", "item2", "hold"),
        ("across", "item2", "hold", "item1", "hold"),
        ("across", "item2", "stop1", "item1", "stop1"),
    ]
    across = d["pairs"][2]["cells"]
    assert across[0] == {"column": "c0", "words": detail.NOT_HERE}
    assert across[1]["sessions"] == 30


def test_a_session_never_reads_its_own_days_vix_close():
    # The session's own close would put it in `high`; the close before it is `low`.
    series = {"2020-02-04": 12.0, "2020-02-05": 30.0}
    assert detail.prior_closes(series, {"2020-02-05"}) == {"2020-02-05": 12.0}
    assert detail.prior_closes(series, {"2020-02-04"}) == {"2020-02-04": None}
    assert (
        detail.band_of(18.0) == "low"
        and detail.band_of(18.01) == "elevated"
        and detail.band_of(90) == "crisis"
    )


def test_bands_add_up_and_say_why_a_band_is_empty(root):
    days = _days(2022)
    vix = _vix(days[1:], lambda d: 30.0 if d < "2022-06-01" else 15.0)
    d = compare.compare(root, ["item2"], workers=1, vix=vix)["detail"]
    groups = {g["band"]: g for g in d["bands"]["arms"][0]["groups"]}
    assert sum(g["n"] for g in groups.values()) == 30
    assert groups["no prior close"]["n"] == 1 and groups["elevated"]["words"] == detail.NO_SESSIONS
    parents = {"item2": {"study": "item1", "filter": {"measure": "prior_vix_close", "above": 18.0}}}
    d = compare.compare(root, ["item2"], workers=1, vix=_vix(days, lambda d: 30.0), parents=parents)["detail"]
    groups = {g["band"]: g for g in d["bands"]["arms"][0]["groups"]}
    assert groups["low"]["words"] == detail.FILTERED and groups["elevated"]["words"] == detail.NO_SESSIONS
    assert compare.compare(root, ["item2"], workers=1)["detail"]["bands"]["words"] == detail.NO_VIX


def test_the_filter_card_splits_the_parent_by_the_childs_declared_filter(root):
    days = _days(2020) + _days(2022)
    # The 5th of each month sits exactly on the filter's value: set aside, never kept.
    vix = _vix(days[1:], lambda d: 25.0 if int(d[8:]) > 10 else 18.0 if d[8:] == "05" else 14.0)
    parents = {"item2": {"study": "item1", "filter": {"measure": "prior_vix_close", "above": 18.0},
                         "words": "prior close above 18"}}  # fmt: skip
    d = compare.compare(root, ["item1", "item2"], workers=1, vix=vix, parents=parents)["detail"]
    (f,) = d["filters"]
    assert (f["child"], f["parent"], f["words"]) == ("item2", "item1", "prior close above 18")
    hold = next(a for a in f["arms"] if a["arm"] == "hold")
    rows = [r for r in _arms(_days(2020) + _days(2022))["hold"]]
    kept = [r["net"] for r in rows if r["date"] != days[0] and int(r["date"][8:]) > 10]
    aside = [r["net"] for r in rows if r["date"] != days[0] and int(r["date"][8:]) <= 10]
    assert (hold["kept"]["n"], hold["set_aside"]["n"], hold["no_prior"]["n"]) == (len(kept), len(aside), 1)
    assert hold["t"] == round(welch_t(kept, aside)["t"], 2)
    assert compare.compare(root, ["item2"], workers=1, vix=vix, parents=parents)["detail"]["filters"] == []
    odd = {"item2": {"study": "item1", "filter": {"measure": "prior_rvol", "above": 1.0}}}
    (f,) = compare.compare(root, ["item1", "item2"], workers=1, vix=vix, parents=odd)["detail"]["filters"]
    assert f["arms"] == [] and f["note"]


def test_years_give_mean_and_trades_or_words(root):
    d = compare.compare(root, ["item1", "item2"], workers=1)["detail"]
    assert d["years"]["years"] == [2020, 2021, 2022]
    two = next(a for a in d["years"]["arms"] if (a["study"], a["arm"]) == ("item2", "hold"))
    assert two["cells"][0] == {"year": 2020, "words": detail.NOT_HERE}
    nets = [10 + (i % 5) - 2 for i in range(30)]
    assert two["cells"][2] == {"year": 2022, "n": 30, "mean_net": round(sum(nets) / 30, 2)}


def test_whole_span_tails_are_the_record_when_the_span_is_one_judged_part(tmp_path):
    def tamper(doc):
        doc["arms"]["hold"]["parts"][0]["bars"]["tail"].update(
            {"per_year": 77, "year_net": 12345.0, "drawdown_p99_year": 678.0}
        )

    root = tmp_path / "research"
    _write_study(root, "item3", judged_year=2020, tamper=tamper)
    (hold,) = [
        w for w in compare.compare(root, ["item3"], workers=1)["detail"]["whole"] if w["arm"] == "hold"
    ]
    assert (hold["source"], hold["per_year"], hold["year_net"], hold["drawdown_p99_year"]) == (
        "record",
        77,
        12345.0,
        678.0,
    )
    (mid,) = [
        w for w in compare.compare(root, ["item3"], "mid", workers=1)["detail"]["whole"] if w["arm"] == "hold"
    ]
    assert mid["source"] == "reading" and mid.get("year_net") != 12345.0 and mid["words"]


def test_no_detail_figure_carries_a_verdict(root):
    d = compare.compare(root, ["item1", "item2"], workers=1)["detail"]

    def walk(x):
        if isinstance(x, dict):
            assert "verdict" not in x and "kind" not in x or x.get("kind") in ("within", "across")
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        else:
            assert x not in (kit_rule.ck.PASS if hasattr(kit_rule, "ck") else "pass", "fail", "no verdict")

    walk(d)


def test_the_read_verb_passes_design_only_and_parents(root, monkeypatch, capsys):
    from cherrypick.core import volindex

    from cherrypick.backtest import paths

    monkeypatch.setattr(paths, "results_dir", lambda: root.parent)
    monkeypatch.setattr(
        volindex, "closes", lambda index, folder=None: _vix(_days(2020) + _days(2022), lambda d: 25.0)
    )
    parents = json.dumps(
        {"item2": {"study": "item1", "filter": {"measure": "prior_vix_close", "above": 18.0}}}
    )
    assert (
        cli.main(
            ["read", "study-compare", "--ids", "item1,item2", "--design-only", "item1", "--parents", parents]
        )
        == 0
    )
    got = json.loads(capsys.readouterr().out)
    assert got["detail"]["filters"][0]["parent"] == "item1"
    assert cli.main(["read", "study-compare", "--ids", "item1", "--parents", "[1]"]) == 1


# --------------------------------------------------------------------------- observations (slice 4)
from cherrypick.backtest.study import observation as kit_obs  # noqa: E402

#: An observation's reading bars: the studies' own with no split and no coverage, its own tail seed.
OBS_RULE = {k: v for k, v in RULE.items() if k != "coverage"} | {"tail": {**RULE["tail"], "seed": 11}}


def _write_obs(
    root,
    name,
    *,
    year,
    replays,
    own=(),
    rule=OBS_RULE,
    fills=("model", "mid"),
    head=None,
    doc_over=None,
    rows_n=None,
):
    """One observation's folder as `study.observation` writes it: every window unjudged."""
    days = _days(year)
    names = [*replays, *own]
    arms = {a: [_row(d, i, 10.0 + k) for i, d in enumerate(days)] for k, a in enumerate(names)}
    by_fill = {f: arms for f in fills}
    obs = {"replays": replays, "already_read": "invented sessions another study read"}
    doc = kit_obs.result_doc(rule=rule, observation=obs, arms=arms, inputs={"sha256": name})
    if rows_n is not None:
        doc["arms"][names[0]]["n"] = rows_n
    doc.update(doc_over or {})
    lines = kit_obs.lines(
        study=name,
        inputs=doc["inputs"],
        by_fill=by_fill,
        windows=[{"key": "read", "from": f"{year}-01-01", "through": f"{year}-12-31"}],
    )
    lines[0].update(head or {})
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "results.json").write_text(json.dumps(doc, default=str), encoding="utf-8")
    kit_rows.write(folder, lines, smoke=False)
    return folder


REPLAYS = {"r_hold": {"study": "item1", "arm": "hold"}, "r_stop1": {"study": "item1", "arm": "stop1"}}


def _study(out, name):
    return next(x for x in out["studies"] if x["study"] == name)


def test_an_observation_reads_as_readings_and_echoes_what_it_replays(root):
    _write_obs(root, "item9100", year=2021, replays=REPLAYS, own=("own",))
    out = compare.compare(root, ["item1", "item9100"], workers=1)
    s = _study(out, "item9100")
    assert s["comparable"] and s["observation"]["replays"] == REPLAYS
    assert s["observation"]["already_read"] == "invented sessions another study read"
    kinds = {c["kind"] for a in s["arms"] for c in a["cells"]}
    assert "verdict" not in kinds and "reading" in kinds
    arms = {a["arm"]: a for a in s["arms"]}
    assert arms["r_hold"]["verdict"] is None and arms["r_hold"]["why"] is None
    assert arms["r_hold"]["replays"] == {
        "study": "item1",
        "arm": "hold",
        "eligible": True,
        "why": None,
        "first_split": None,
        "last": "2021-11-19",
    }
    assert "replays" not in arms["own"]
    col = next(c for c in out["columns"] if c["from"] == "2021-01-01")
    assert col["reported"] == ["item9100"] and col["judged"] == []


def test_the_listing_reads_an_observation(root):
    _write_obs(root, "item9100", year=2021, replays=REPLAYS)
    seen = {x["study"]: x for x in compare.listing(root)}
    assert seen["item9100"] == {"study": "item9100", "comparable": True}


def test_an_observation_out_of_its_shape_is_listed_with_words(root):
    _write_obs(root, "item9101", year=2021, replays=REPLAYS, doc_over={"verdict": {"r_hold": "fail"}})
    seen = {x["study"]: x for x in compare.listing(root)}
    assert not seen["item9101"]["comparable"]
    assert seen["item9101"]["why"].startswith("not an observation's shape: an observation carries no verdict")


@pytest.mark.parametrize(
    "head",
    [
        {"verdict_fill": "model"},
        {
            "windows": [
                {"key": "read", "from": "2021-01-01", "through": "2021-12-31", "judged": True, "part": 0}
            ]
        },
    ],
)
def test_guard_an_observation_never_judges_a_window(root, head):
    # Guard 5. Mutant: drop the refusal in `_check_tie`; the first fixture then reads as an observation.
    _write_obs(root, "item9102", year=2021, replays=REPLAYS, head=head)
    seen = {x["study"]: x for x in compare.listing(root)}
    assert seen["item9102"] == {"study": "item9102", "comparable": False, "why": compare.OBS_JUDGED}


def test_an_observations_rows_must_number_its_counts(root):
    _write_obs(root, "item9103", year=2021, replays=REPLAYS, rows_n=3)
    seen = {x["study"]: x for x in compare.listing(root)}
    assert seen["item9103"]["why"] == "rows do not match the result"


def test_guard_a_replay_must_read_on_the_bars_of_the_arm_it_replays(root):
    # Guard 6. Mutant: skip the rule comparison; the arm then echoes eligible.
    _write_obs(root, "item9104", year=2021, replays=REPLAYS, rule={**OBS_RULE, "t_bar": 3.0})
    arms = {
        a["arm"]: a
        for a in _study(compare.compare(root, ["item1", "item9104"], workers=1), "item9104")["arms"]
    }
    assert arms["r_hold"]["replays"]["eligible"] is False
    assert arms["r_hold"]["replays"]["why"] == "its reading bars are not item1's"


def test_a_replay_of_a_study_not_picked_is_not_eligible_and_still_knows_its_first_split(root):
    other = root / "item7"
    other.mkdir()
    (other / "results.json").write_text(
        json.dumps({"rule": {**RULE, "splits": ["2021-06-01"]}}), encoding="utf-8"
    )
    _write_obs(root, "item9105", year=2021, replays={"r_hold": {"study": "item7", "arm": "hold"}})
    arm = _study(compare.compare(root, ["item9105"], workers=1), "item9105")["arms"][0]
    assert arm["replays"]["eligible"] is False and arm["replays"]["why"] == "item7 is not a comparable pick"
    assert arm["replays"]["first_split"] == "2021-06-01"


def test_a_replay_needs_both_to_have_recorded_the_fill_read(root, tmp_path):
    _write_obs(root, "item9106", year=2021, replays=REPLAYS, fills=("model",))
    arm = _study(compare.compare(root, ["item1", "item9106"], "mid", workers=1), "item9106")["arms"][0]
    assert arm["replays"]["eligible"] is False
    assert arm["replays"]["why"] == "this observation did not record the mid fill"


def test_an_observations_pairs_and_baselines_are_per_study_it_replays(root):
    # Criterion 7: arms replaying one study are paired against that group's baseline, never another's.
    replays = {**REPLAYS, "q_hold": {"study": "item2", "arm": "hold"}}
    _write_obs(root, "item9107", year=2021, replays=replays, own=("own",))
    out = compare.compare(root, ["item1", "item2", "item9107"], workers=1)
    base = {a["arm"]: a["baseline"] for a in _study(out, "item9107")["arms"]}
    assert base == {"r_hold": True, "r_stop1": False, "q_hold": True, "own": True}
    within = {
        (p["a"]["arm"], p["b"]["arm"])
        for p in out["detail"]["pairs"]
        if p["kind"] == "within" and p["a"]["study"] == "item9107"
    }
    assert within == {("r_stop1", "r_hold")}


def test_a_reading_judges_the_tail_bar_at_the_studys_own_multiple():
    import random
    from datetime import date, timedelta

    rng, d0 = random.Random(1), date(2010, 1, 1)
    rows = [
        {"date": (d0 + timedelta(days=7 * i)).isoformat(), "net": rng.gauss(0.004, 0.03), "bp": 1.0,
         "days": 7, "rate": 0.0}
        for i in range(600)
    ]  # fmt: skip
    base = {"t_bar": 2.0, "min_n": 80, "holdout_min_n": 30, "delta": False, "splits": ["2015-01-01"]}
    tail = {"per_year": "sample", "resamples": 2000, "seed": 7}

    def word(rule):
        block = kit_rule.evaluate(compare.reading_rule(rule), {"A": rows})
        return block["arms"]["A"]["parts"][0]["bars"]["tail"]["verdict"]

    assert word({**base, "tail": tail}) == "fail"
    assert word({**base, "tail": {**tail, "max_ratio": 2.0}}) == "pass"
