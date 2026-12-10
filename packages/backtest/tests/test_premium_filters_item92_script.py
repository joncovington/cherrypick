"""Item 92's script (premium_filters_item92.py): invented trades only, the store never read."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from cherrypick.backtest.study import rule as kit_rule

_spec = importlib.util.spec_from_file_location(
    "premium_filters_item92", Path(__file__).resolve().parents[1] / "scripts" / "premium_filters_item92.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_the_declared_rule_is_complete():
    # Fails until the declaration fills every value of RULE.
    kit_rule.check_rule(m.RULE)


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_the_declaration_is_what_the_plan_states():
    # A change to any of these is a change to the declared test: it needs a logged correction.
    assert m.RULE["splits"] == ["2021-06-01"] and m.RULE["delta"] is True and m.RULE["t_bar"] == 2.4
    assert (m.RULE["min_n"], m.RULE["holdout_min_n"]) == (30, 30)
    assert m.ARMS == ("put-ivr30", "put-hv_lt_iv", "spread-ivr30", "spread-hv_lt_iv")
    assert m.FILTER_RULE == {
        "t_bar": 2.4,
        "min_entries": 20,
        "holdout_min_entries": 20,
        "cluster": "cycle",
        "split": "2021-06-01",
    }
    assert m.SPEC["funds"] == {"SPY": "VIX", "QQQ": "VXN", "IWM": "RVX", "GLD": "GVZ"}
    assert m.SPEC["structures"] == {
        "put": {"short_delta": 0.16},
        "spread": {"short_delta": 0.20, "long_delta": 0.10},
    }
    assert (
        m.SPEC["exit"]["profit_target_pct_of_credit"] == 50 and m.SPEC["exit"]["close_days_to_expiry"] == 21
    )
    assert not set(m.ARMS) & set(m.REPORTED)


# ------------------------------------------------------------------------------------------------
# The replay, on invented chains priced from a model: the store is never read.

from datetime import date, timedelta  # noqa: E402

from cherrypick.core import bs  # noqa: E402

from cherrypick.backtest.study.chains import Chain  # noqa: E402

EXPIRY = "2025-03-21"


def chain(session: str, spot: float, vol: float = 0.18, expiry: str = EXPIRY, spread: float = 0.04) -> Chain:
    years = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    rows = []
    for k in range(300, 900, 5):  # one fixed strike grid, as a listed chain has, whatever the spot
        for r in ("C", "P"):
            px = bs.price(spot, float(k), years, vol, r, 0.0)
            rows.append((float(k), "CALL" if r == "C" else "PUT", max(px - spread / 2, 0.0), px + spread / 2))
    return Chain(rows, session, expiry)


def path(spots: list[float], start: str = "2025-01-21", vol: float = 0.18) -> list[tuple[str, Chain]]:
    out, d = [], date.fromisoformat(start)
    for s in spots:
        out.append((d.isoformat(), chain(d.isoformat(), s, vol)))
        d += timedelta(days=1)
    return out


def test_the_entry_is_60_days_out_or_the_next_session_and_never_under_45():
    assert m.entry_day("2025-03-21") == "2025-01-21"  # 60 days before is a Tuesday
    assert m.entry_day("2025-04-17") == "2025-02-18"  # 2025-02-16 is a Sunday, the 17th a holiday
    assert all(
        (date.fromisoformat(e) - date.fromisoformat(m.entry_day(e))).days >= 45
        for e in ("2025-03-21", "2025-04-17")
    )


def test_the_filters_read_the_rank_and_realised_vol_as_declared():
    assert m.iv_rank([10, 20, 30], 3) == pytest.approx(100.0)
    assert m.iv_rank([10, 20, 15], 3) == pytest.approx(50.0)
    assert m.iv_rank([10, 20], 3) is None and m.iv_rank([5, 5, 5], 3) is None
    flat = [100.0 * (1.01 if i % 2 else 1.0) for i in range(40)]
    assert m.realised_vol(flat, 30) > 0 and m.realised_vol(flat[:30], 30) is None
    assert m.filters(31, 15, 16) == {"ivr30": True, "ivr50": False, "ivr70": False, "hv_lt_iv": True}
    assert m.filters(29, 17, 16) == {"ivr30": False, "ivr50": False, "ivr70": False, "hv_lt_iv": False}
    assert m.filters(None, 15, 16) is None


def test_the_exit_rules_stop_first_then_target_then_time():
    assert m.exit_rule(100, None, 200, 40) == "stop"  # a loss equal to the credit
    assert m.exit_rule(100, None, 199, 40) is None
    assert m.exit_rule(100, None, 50, 40) == "target"
    assert m.exit_rule(100, None, 120, 21) == "time"
    assert m.exit_rule(100, None, 250, 10) == "stop"
    # A spread whose credit is more than half the width: the stop is half the max loss instead.
    assert m.exit_rule(300, 500, 399, 40) is None and m.exit_rule(300, 500, 400, 40) == "stop"
    # One whose credit stop can fire keeps it.
    assert m.exit_rule(200, 500, 399, 40) is None and m.exit_rule(200, 500, 400, 40) == "stop"


def _check_money(t):
    assert t["gross"] - t["fees"] - t["settlement"] - t["slippage"] == pytest.approx(t["net"], abs=1e-3)


def test_a_quiet_put_is_closed_at_the_target_and_its_money_adds_up():
    t = m.trade("SPY", "put", EXPIRY, path([600.0] + [610.0] * 59))
    assert t["exit_kind"] == "target" and t["gross"] > 0 and t["bp"] == 100.0 * t["strikes"][0]
    assert t["delta"] > 0  # a short put is long the fund
    _check_money(t)


def test_a_fall_stops_the_put_and_the_spread_holds_its_width():
    falling = [600.0 - 4.0 * i for i in range(60)]
    put = m.trade("SPY", "put", EXPIRY, path(falling))
    assert put["exit_kind"] == "stop" and put["net"] < 0
    spread = m.trade("SPY", "spread", EXPIRY, path(falling))
    width = 100.0 * (spread["strikes"][0] - spread["strikes"][1])
    assert spread["bp"] == pytest.approx(width - spread["credit"]) and spread["net"] > -width
    _check_money(put)
    _check_money(spread)


def test_a_flat_market_is_closed_at_21_days():
    t = m.trade("SPY", "put", EXPIRY, path([600.0] * 60, vol=0.18))
    assert t["exit_kind"] in ("time", "target")
    if t["exit_kind"] == "time":
        assert (date.fromisoformat(EXPIRY) - date.fromisoformat(t["exit"])).days <= 21


def test_a_session_without_a_mark_holds_to_the_next():
    p = path([600.0] + [610.0] * 59)
    p[1] = (p[1][0], None)
    t = m.trade("SPY", "put", EXPIRY, p)
    assert t["exit"] != p[1][0]


def test_cycle_rows_pool_the_funds_entered_that_cycle():
    ts = [
        {
            "cycle": "2025-03-21",
            "entry": "2025-01-21",
            "net": 10.0,
            "bp": 100.0,
            "days": 20,
            "delta": 30.0,
            "f0": 600,
            "f1": 610,
        },
        {
            "cycle": "2025-03-21",
            "entry": "2025-01-21",
            "net": -4.0,
            "bp": 300.0,
            "days": 40,
            "delta": 10.0,
            "f0": 200,
            "f1": 190,
        },
    ]
    (row,) = m.cycle_rows(ts, lambda s: 0.04)
    assert row["net"] == pytest.approx(6.0) and row["bp"] == pytest.approx(400.0)
    assert row["days"] == pytest.approx((20 * 100 + 40 * 300) / 400) and row["funds"] == 2


def test_the_clustered_difference_is_kept_less_skipped_and_none_when_one_side_is_empty():
    wobble = [((i * 7) % 11 - 5) / 10.0 for i in range(30)]  # varied, deterministic
    kept = [{"net": 3.0 + w, "bp": 100.0, "cycle": f"k{i}"} for i, w in enumerate(wobble)]
    skipped = [{"net": -1.0 - w, "bp": 100.0, "cycle": f"s{i}"} for i, w in enumerate(wobble)]
    d = m.clustered_difference(kept, skipped)
    want = sum(t["net"] for t in kept) / 3000 - sum(t["net"] for t in skipped) / 3000
    assert d["difference"] == pytest.approx(want) and d["t"] > 2.4 and d["clusters"] == 60
    assert m.clustered_difference(kept, [])["t"] is None
    flipped = m.clustered_difference(skipped, kept)
    assert flipped["difference"] == pytest.approx(-want) and flipped["t"] == pytest.approx(-d["t"])
    # Two entries of one cycle count once: the same values in fewer clusters give a smaller t.
    paired = [{**s, "cycle": k["cycle"]} for k, s in zip(kept, skipped, strict=True)]
    assert m.clustered_difference(kept, paired)["clusters"] == 30


def test_the_filter_rule_reads_its_holdout_only_after_both_design_passes():
    good = {"kept": 30, "skipped": 30, "difference": 0.02, "t": 3.0}
    thin = {"kept": 19, "skipped": 30, "difference": 0.02, "t": 3.0}
    assert m.filter_verdict(thin, good, True)["verdict"] == "no verdict"
    out = m.filter_verdict(good, good, False)
    assert out["holdout"]["verdict"] == "not read"
    out = m.filter_verdict(good, {**good, "difference": -0.01}, True)
    assert out["holdout"]["verdict"] == "fail" and out["verdict"] == "fail"
    assert m.filter_verdict(good, good, True)["verdict"] == "pass"
    assert m.filter_verdict({**good, "t": 2.0}, good, True)["verdict"] == "fail"


def test_the_requests_are_item_46s_paths_for_the_four_funds(tmp_path):
    reqs = [
        {"symbol": s, "expiration": e, "start": "x", "through": e}
        for s in ("SPY", "QQQ", "IWM", "GLD", "SLV", "SPXW")
        for e in ("2016-03-18", "2026-10-16", "2026-11-20")
    ]
    f = tmp_path / "path_requests.json"
    f.write_text(__import__("json").dumps({"requests": reqs}), encoding="utf-8")
    got = m.requests(f)
    assert {r["symbol"] for r in got} == {"SPY", "QQQ", "IWM", "GLD"}
    assert {r["expiration"] for r in got} == {"2016-03-18", "2026-10-16"}


# --------------------------------------------------------------------------- the result's shape

MARKET = ({}, {})  # no SPY or VIX closes: the long run's market words stay empty, nothing local is read
SPLIT = m.RULE["splits"][0]
CYCLES = [
    f"{y}-{mo:02d}"
    for y in range(2016, 2027)
    for mo in range(1, 13)
    if "2016-03" <= f"{y}-{mo:02d}" <= "2026-10"
]
KEEPS = {  # which funds each filter keeps
    "ivr30": {"SPY", "QQQ"}, "ivr50": {"SPY"}, "ivr70": {"SPY"}, "hv_lt_iv": {"SPY", "IWM"},
}  # fmt: skip


def _entries(net):
    """One entry per cycle, fund and structure, two cycles a month so the kit's tail bar has its 100
    rows in each part; `net(fund, entry, i)` gives its net."""
    out = []
    for i, (c, entry) in enumerate(
        (f"{c}{half}", f"{c}-{day}") for c in CYCLES for half, day in (("a", "05"), ("b", "19"))
    ):
        for f in m.SPEC["funds"]:
            for s in m.STRUCTURES:
                out.append({
                    "symbol": f, "structure": s, "cycle": c, "entry": entry, "net": net(f, entry, i),
                    "bp": 1000.0, "days": 30, "delta": 0.0, "f0": 100.0, "f1": 100.0, "credit": 1.0,
                    "exit_kind": "target", "filters": {k: f in v for k, v in KEEPS.items()},
                })  # fmt: skip
    return out


def _wobble(i):
    return ((i * 7) % 11 - 5) * 1.0


def _failing():
    """Every entry loses in design, so the bars leave the holdout unread; the holdout entries win."""
    return _entries(lambda f, e, i: (-20.0 if e < SPLIT else 40.0) + _wobble(i))


def _passing():
    best = {"SPY": 30.0, "QQQ": 15.0, "IWM": 15.0, "GLD": -10.0}
    return _entries(lambda f, e, i: best[f] + _wobble(i + ord(f[0])))


def _doc(entries):
    rows = m.arm_rows(entries, lambda _s: 0.05)
    return m.document(entries=entries, rows=rows, skips={}, market=MARKET), rows


def test_the_verdict_is_the_bars_and_the_filter_combined():
    doc, rows = _doc(_failing())
    block = kit_rule.evaluate(m.RULE, {a: rows[a] for a in m.ARMS})
    assert doc["verdict_rule_only"] == block["verdict"]
    for a in m.ARMS:
        words = (block["verdict"][a], doc["filter_rule"][a]["verdict"])
        assert doc["verdict"][a] == (
            "pass" if words == ("pass", "pass") else "fail" if "fail" in words else "no verdict"
        )


def test_a_filter_that_fails_fails_bars_that_pass():
    best = {"SPY": 15.0, "QQQ": 15.0, "IWM": 40.0, "GLD": 40.0}  # the skipped funds do better
    doc, _ = _doc(_entries(lambda f, e, i: best[f] + _wobble(i + ord(f[0]))))
    a = "put-ivr30"
    assert doc["verdict_rule_only"][a] == "pass" and doc["filter_rule"][a]["verdict"] == "fail"
    assert doc["verdict"][a] == "fail" and doc["arms"][a]["why"].startswith("the bars passed")


def test_each_case_of_the_why():
    kit = "the design part failed on t"
    nr = {"verdict": "not read"}
    assert m.explain(kit, "fail", {"verdict": "pass", "holdout": nr}) == kit, "the bars decided"
    assert m.explain(kit, "no verdict", {"verdict": "pass", "holdout": nr}) == kit
    said = m.explain("passed", "pass", {"verdict": "fail", "design": {"verdict": "fail"}, "holdout": nr})
    assert "skipped" in said and said.startswith("the bars passed")
    said = m.explain(
        "passed", "pass", {"verdict": "fail", "design": {"verdict": "pass"}, "holdout": {"verdict": "fail"}}
    )
    assert "holdout" in said
    said = m.explain("no", "no verdict", {"verdict": "fail", "design": {"verdict": "fail"}, "holdout": nr})
    assert not said.startswith("the bars passed")
    said = m.explain(
        "passed", "pass", {"verdict": "no verdict", "design": {"verdict": "no verdict"}, "holdout": nr}
    )
    assert "20" in said, "the filter's design floor"
    said = m.explain(
        "passed",
        "pass",
        {"verdict": "no verdict", "design": {"verdict": "pass"}, "holdout": {"verdict": "no verdict"}},
    )
    assert "holdout" in said
    assert "both" in m.explain(
        "passed", "pass", {"verdict": "pass", "design": {"verdict": "pass"}, "holdout": {"verdict": "pass"}}
    )


def test_every_judged_arm_carries_its_why():
    doc, _ = _doc(_failing())
    assert set(doc["arms"]) == set(m.ARMS)
    assert all(doc["arms"][a]["why"] and "\n" not in doc["arms"][a]["why"] for a in m.ARMS)


def test_nothing_reported_shows_a_holdout_the_verdict_did_not_read():
    doc, _ = _doc(_failing())
    design_years = {c[:4] for c in CYCLES if f"{c}-19" < SPLIT}
    for a, b in doc["reported"]["beside"].items():
        assert b["holdout"] == {"entries": 0}, a
        assert set(b["years"]) <= design_years, a
        assert sum(s.get("entries", 0) for s in b["funds"].values()) == b["design"].get("entries", 0), a
        assert b["without_2020_crash"].get("entries", 0) <= b["design"].get("entries", 0), a
    for a in m.ARMS:
        assert doc["long_run"]["arms"][a]["left_out"], a


def test_a_holdout_the_verdict_read_is_reported_with_the_rest():
    doc, _ = _doc(_passing())
    a = "put-ivr30"
    assert doc["arms"][a]["parts"][0]["verdict"] == "pass"
    assert doc["reported"]["beside"][a]["holdout"]["entries"] > 0
    assert doc["long_run"]["arms"][a]["left_out"] == []


def test_the_rows_file_holds_the_judged_arms_only():
    doc, rows = _doc(_failing())
    doc = {**doc, "inputs": {"paths": "x"}}
    lines = m.trade_lines(doc, rows)
    head, rest = lines[0], lines[1:]
    assert head["inputs"] == doc["inputs"] and head["verdict_fill"] == "verdict"
    assert rest and all(r["date"] < SPLIT for r in rest), "no unread holdout row"
    assert {r["arm"] for r in rest} == set(m.ARMS), "never a reported-only name"


@pytest.mark.parametrize("make", [_failing, _passing])
def test_compare_can_read_the_result_and_its_rows(make, tmp_path):
    import json

    from cherrypick.backtest.study import compare
    from cherrypick.backtest.study import rows as kit_rows

    doc, rows = _doc(make())
    doc = {**doc, "inputs": {"paths": "x"}}
    (tmp_path / "results.json").write_text(json.dumps(doc, default=str), encoding="utf-8")
    kit_rows.write(tmp_path, m.trade_lines(doc, rows), smoke=False)
    assert compare.load(tmp_path)["head"]["inputs"] == doc["inputs"]


def test_a_smoke_writes_no_rows_file_and_a_study_does(tmp_path, monkeypatch):
    import json

    class Conn:
        def close(self):
            pass

    class FakeInputs:
        def __init__(self, _path):
            pass

        def fingerprint(self, _conn):
            return {"paths": "x"}

    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(m, "Inputs", FakeInputs)
    monkeypatch.setattr(m, "chain_store", Conn)
    monkeypatch.setattr(m, "vol_closes", lambda _ix: [])
    monkeypatch.setattr(m, "fund_closes", lambda _f: [])
    monkeypatch.setattr(m, "rate_reader", lambda: lambda _s: 0.05)
    monkeypatch.setattr(m, "collect", lambda *a, **k: (_failing(), {}))
    from cherrypick.backtest.study import longrun

    monkeypatch.setattr(longrun, "market_closes", lambda *a: {})
    out = tmp_path / "smoke" / "smoke.json"
    assert m.main(["study", "--smoke", "--out", str(out)]) == 0
    assert not (out.parent / "trades.jsonl").exists()
    out = tmp_path / "study" / "results.json"
    assert m.main(["study", "--out", str(out)]) == 0
    lines = (out.parent / "trades.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["inputs"] == json.loads(out.read_text(encoding="utf-8"))["inputs"]
    (prog,) = (tmp_path / "home").rglob("premium_filters_item92-study*.json")
    assert json.loads(prog.read_text(encoding="utf-8"))["state"] == "done"


def test_the_correction_log_names_the_new_shape():
    (entry,) = m.REPLAY_CORRECTIONS
    assert entry["before_read"] is False
    for word in ("why", "long_run", "trades.jsonl", "holdout"):
        assert word in entry["what"]


def test_the_studies_board_reads_the_correction_log():
    studyversion = pytest.importorskip("cherrypick.orchestrator.studyversion")  # not in backtest's own CI
    assert studyversion.corrections(Path(m.__file__)) == list(m.REPLAY_CORRECTIONS)
