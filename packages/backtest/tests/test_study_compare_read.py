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


def _write_study(root, name, *, judged_year, seen_year=None, fills=("model", "mid"), tamper=None):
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
        study=name, block=doc, inputs=doc["inputs"], by_fill=every, verdict_fill="model",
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
    from cherrypick.backtest import paths

    monkeypatch.setattr(paths, "results_dir", lambda: root.parent)
    assert cli.main(["read", "study-compare"]) == 0
    assert [x["study"] for x in json.loads(capsys.readouterr().out)["studies"]] == ["item1", "item2"]
    assert cli.main(["read", "study-compare", "--ids", "item1,item2", "--fill", "mid"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["fill"] == "mid" and len(got["columns"]) == 3
    assert cli.main(["read", "study-compare", "--ids", ",".join(f"item{i}" for i in range(7))]) == 1
