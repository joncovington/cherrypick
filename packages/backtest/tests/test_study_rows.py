"""The kit's rows file: a study's per-trade rows beside its result, cut to what its verdict read."""

from __future__ import annotations

import json

from cherrypick.backtest.study import rows as kit_rows
from cherrypick.backtest.study import rule as kit_rule

SPLIT_RULE = {
    "t_bar": 2.0,
    "min_n": 5,
    "holdout_min_n": 3,
    "tail": {"per_year": 250, "resamples": 200, "seed": 1},
    "delta": True,
    "splits": ["2024-01-01"],
}


def _days(year: int, n: int) -> list[str]:
    return [f"{year}-{m:02d}-{d:02d}" for m in range(1, 13) for d in (3, 10, 17, 24)][:n]


def _row(day: str, net: float) -> dict:
    return {"date": day, "net": net, "cost": 1.0, "bp": 1000.0, "days": 1, "rate": 0.04, "financed": 0.0,
            "credit": 2.0, "how": "settled 0 itm", "em": 30.0}  # fmt: skip


def _losing(days):
    return [_row(d, -10.0 - i % 3) for i, d in enumerate(days)]


def test_a_failed_design_writes_no_holdout_row_in_any_fill():
    days = _days(2023, 30) + _days(2024, 20)
    arms = {"hold": _losing(days)}
    block = kit_rule.evaluate(SPLIT_RULE, arms)
    assert block["arms"]["hold"]["parts"][1]["verdict"] == kit_rule.NOT_READ
    out = kit_rows.lines(
        study="item1",
        block=block,
        inputs={"sha256": "x"},
        by_fill={"model": arms, "mid": {"hold": _losing(days)}},
        verdict_fill="model",
        judged={"from": "2023-01-01", "through": "2024-12-31"},
    )
    head, body = out[0], out[1:]
    assert [w["key"] for w in head["windows"]] == ["design", "holdout1"]
    design = {"key": "design", "from": "2023-01-01", "through": "2023-12-31", "judged": True, "part": 0}
    assert head["windows"][0] == design
    assert body and all(r["date"] < "2024-01-01" for r in body)
    assert {r["fill"] for r in body} == {"model", "mid"}
    assert sum(1 for r in body if r["fill"] == "model") == block["arms"]["hold"]["parts"][0]["n"]


def test_reported_windows_are_written_whole_and_marked_unjudged():
    judged_days, seen_days = _days(2020, 10), _days(2022, 6)
    rule = {**SPLIT_RULE, "splits": []}
    rule.pop("holdout_min_n")
    block = kit_rule.evaluate(rule, {"a": _losing(judged_days)})
    out = kit_rows.lines(
        study="item2",
        block=block,
        inputs={"sha256": "y"},
        by_fill={"model": {"a": _losing(judged_days + seen_days)}},
        verdict_fill="model",
        judged={"from": "2020-01-01", "through": "2020-12-31"},
        reported=[{"key": "seen", "from": "2022-01-01", "through": "2022-12-31"}],
    )
    head = out[0]
    assert head["windows"][0]["key"] == "judged" and head["windows"][1] == {
        "key": "seen", "from": "2022-01-01", "through": "2022-12-31", "judged": False}  # fmt: skip
    assert (
        head["inputs"] == {"sha256": "y"} and head["verdict_fill"] == "model" and head["fills"] == ["model"]
    )
    keys = [r["window"] for r in out[1:]]
    assert keys.count("judged") == 10 and keys.count("seen") == 6
    assert set(out[1]) == {"window", "fill", "arm", *kit_rows.FIELDS}


def test_a_smoke_writes_no_file_and_a_study_writes_jsonl(tmp_path):
    assert kit_rows.write(tmp_path, [{"study": "x"}], smoke=True) is None
    assert not (tmp_path / kit_rows.FILE).exists()
    path = kit_rows.write(tmp_path, [{"study": "x"}, {"arm": "a"}], smoke=False)
    assert [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] == [
        {"study": "x"},
        {"arm": "a"},
    ]
