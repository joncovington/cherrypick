"""Item 119's script (eps_revision_item119.py): invented reports only, the clone never read."""

from __future__ import annotations

import importlib.util
import json
import random
from datetime import date, timedelta
from functools import cache
from pathlib import Path

from cherrypick.core import studyresult

_spec = importlib.util.spec_from_file_location(
    "eps_revision_item119", Path(__file__).resolve().parents[1] / "scripts" / "eps_revision_item119.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

RULE = m.FORECAST_RULE
BO, AC = m.BEFORE_OPEN, m.AFTER_CLOSE


# --------------------------------------------------------------------------- an invented market


@cache
def world(effect_beat: float = 0.0, effect_move: float = 0.0, n_names: int = 150, seed: int = 1) -> dict:
    """150 names reporting each calendar quarter of 2018-2025, a consensus that moves up to 10% over the
    last five weeks, and a planted link from that move to the beat and to the reaction day's return."""
    rng = random.Random(seed)
    cal, d = [], date(2017, 11, 1)
    while d < date(2026, 3, 1):
        if d.weekday() < 5:
            cal.append(d)
        d += timedelta(days=1)
    index = {d: i for i, d in enumerate(cal)}
    iso = [d.isoformat() for d in cal]
    inputs: dict = {"reports": [], "estimates": {}, "sales": {}, "history": {}, "prices": {}, "splits": {}}
    for n in range(n_names):
        sym = f"N{n:03d}"
        when = BO if n % 2 else AC
        jumps: dict[int, float] = {}
        eps, sales, hist = [], [], []
        for year in range(2018, 2026):
            for qi in range(4):
                day = date(year, 3 * qi + 2, 12)
                while day.weekday() >= 5:
                    day += timedelta(days=1)
                period_end = (date(year, 3 * qi + 1, 1) - timedelta(days=1)).isoformat()
                rev = rng.uniform(-10, 10)
                c0 = rng.uniform(0.5, 3.0)
                s0 = 1e9 * rng.uniform(1, 5)
                for back, share in ((35, 0.0), (28, 0.0), (21, 0.3), (14, 0.6), (7, 1.0)):
                    snap = (day - timedelta(days=back)).isoformat()
                    eps.append([snap, period_end, c0 * (1 + share * rev / 100), 5])
                    sales.append([snap, period_end, s0 * (1 + share * rev / 200), 5])
                late = c0 * (1 + rev / 100)
                p = min(0.95, max(0.05, 0.5 + effect_beat * rev / 10))
                hist.append([period_end, late + (0.05 if rng.random() < p else -0.05), late])
                react = index[day] + (0 if when == BO else 1)
                jumps[react] = effect_move * rev / 100
                inputs["reports"].append([sym, day.isoformat(), when])
        px, closes = 100.0, []
        for i in range(len(cal)):
            px *= 1 + rng.gauss(0, 0.01) + jumps.get(i, 0.0)
            closes.append(px)
        inputs["estimates"][sym], inputs["sales"][sym], inputs["history"][sym] = eps, sales, hist
        inputs["prices"][sym] = {"d": iso, "c": closes}
    inputs["reports"].sort(key=lambda r: (r[1], r[0]))
    return inputs


def _rows(w: dict, **kw) -> list[dict]:
    rows, _ = m.build_reports(w, RULE, first=kw.get("first", RULE["first_report"]), through=RULE["through"])
    return rows


def _judge(w: dict) -> dict:
    return m.result_doc(_rows(w), m.Counter(), RULE, resamples=300)


# --------------------------------------------------------------------------- the declaration


def test_the_rule_is_complete_with_four_signed_tests_and_a_three_step_chain():
    assert RULE["kind"] == "forecast"
    assert {k: v["sign"] for k, v in RULE["tests"].items()} == dict.fromkeys(
        ("beat", "move1", "drift5", "drift21"), 1
    )
    assert RULE["t_bar"] >= 2.5  # Holm across four one-sided tests at 0.025 never binds
    assert RULE["bootstrap"]["seed"] == 119 and RULE["bootstrap"]["resamples"] == 10000
    assert RULE["first_report"] < RULE["through"] < RULE["forward"]["from"] < RULE["forward"]["through"]
    assert [s["step"] for s in m.CHAIN] == ["fetch", "smoke", "study"]


# --------------------------------------------------------------------------- the pieces


def test_the_target_period_is_the_latest_reported_quarter_before_the_report_within_the_window():
    hist = [
        ["2019-09-30", 1.0, 1.0],
        ["2019-12-31", 2.0, 1.9],  # the quarter just ended
        ["2020-03-31", 3.0, 2.9],  # after the report
        ["2019-11-30", None, 1.0],  # no reported EPS
    ]
    assert m.target_period(hist, date(2020, 2, 10), RULE) == ("2019-12-31", 2.0, 1.9)
    assert m.target_period(hist, date(2020, 5, 1), RULE)[0] == "2020-03-31"
    assert m.target_period([["2019-09-30", 1.0, 1.0]], date(2020, 2, 10), RULE) is None  # over 120 days old


def test_the_snapshots_are_the_last_before_the_report_and_the_last_four_weeks_earlier():
    d = date(2020, 2, 10)
    snaps = [
        [(d - timedelta(days=k)).isoformat(), "2019-12-31", float(k), 5] for k in (49, 42, 35, 28, 21, 14, 7)
    ]
    early, late, why = m.snapshot_pair(snaps, "2019-12-31", d, RULE)
    assert (early[2], late[2], why) == (28.0, 7.0, "")
    e2, l2, why = m.snapshot_pair(snaps[:3], "2019-12-31", d, RULE)  # nothing within 7 days of the report
    assert (e2, l2, why) == (None, None, "no late snapshot")
    near = [s for s in snaps if s[2] <= 21.0]  # nothing at or before 28 days out
    assert m.snapshot_pair(near, "2019-12-31", d, RULE)[2] == "no early snapshot"
    only_late = [s for s in snaps if s[2] == 7.0]
    assert m.snapshot_pair(only_late, "2019-12-31", d, RULE)[2] == "no early snapshot"
    assert m.snapshot_pair(snaps, "2019-09-30", d, RULE)[2] == "no late snapshot"  # another period's


def test_the_revision_is_percent_of_the_earlier_consensus_and_needs_a_base():
    assert m.revision_pct(2.0, 2.2, 0.10) == 10.0 or abs(m.revision_pct(2.0, 2.2, 0.10) - 10.0) < 1e-9
    assert abs(m.revision_pct(-2.0, -1.0, 0.10) - 50.0) < 1e-9  # a loss that shrank is a rise
    assert m.revision_pct(0.05, 0.5, 0.10) is None and m.revision_pct(0.0, 1.0, 0.0) is None
    assert m.revision_pct(None, 1.0, 0.10) is None


def _tape(n: int = 60, start: date = date(2020, 1, 2)) -> tuple[list[str], list[float]]:
    days, d = [], start
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d.isoformat())
        d += timedelta(days=1)
    return days, [100.0 + i for i in range(n)]


def test_before_the_open_reacts_that_day_and_after_the_close_the_next():
    days, closes = _tape()
    d = date.fromisoformat(days[30])
    bo, why = m.price_outcomes(days, closes, d, BO, [], RULE)
    ac, _ = m.price_outcomes(days, closes, d, AC, [], RULE)
    assert why == ""
    assert abs(bo["move1"] - (closes[30] / closes[29] - 1)) < 1e-12
    assert abs(ac["move1"] - (closes[31] / closes[30] - 1)) < 1e-12
    assert abs(bo["drift5"] - (closes[35] / closes[30] - 1)) < 1e-12  # from the reaction close
    assert abs(ac["drift21"] - (closes[52] / closes[31] - 1)) < 1e-12


def test_a_report_off_the_tape_or_too_near_its_end_or_across_a_split_is_dropped():
    days, closes = _tape()
    assert (
        m.price_outcomes(days, closes, date(2020, 1, 4), BO, [], RULE)[1] == "no reaction session"
    )  # a Saturday
    assert (
        m.price_outcomes(days, closes, date.fromisoformat(days[50]), BO, [], RULE)[1] == "window not closed"
    )
    assert (
        m.price_outcomes(days, closes, date.fromisoformat(days[30]), BO, [days[40]], RULE)[1]
        == "split in the window"
    )
    assert m.price_outcomes(days, closes, date.fromisoformat(days[30]), BO, [days[10]], RULE)[0] is not None


def _movers(n: int, quarter: str = "2020Q1", key: str = "revision") -> list[dict]:
    return [{"symbol": f"S{i:03d}", "quarter": quarter, "year": 2020, key: float(i + 1)} for i in range(n)]


def test_quintiles_are_inside_each_quarter_and_the_baseline_and_thin_quarters_are_left_out():
    rows = _movers(50) + _movers(10, "2020Q2")  # the second quarter is thin
    rows += [{"symbol": "ZERO", "quarter": "2020Q1", "year": 2020, "revision": 0.3}]  # inside the band
    rows += [{"symbol": "NONE", "quarter": "2020Q1", "year": 2020, "revision": None}]
    movers, counts = m.quintiled(rows, RULE)
    assert counts == {"baseline": 1, "thin_quarters": 1}
    assert len(movers) == 50 and {r["quarter"] for r in movers} == {"2020Q1"}
    assert [sum(1 for r in movers if r["q"] == q) for q in range(5)] == [10] * 5
    assert {r["symbol"] for r in movers if r["q"] == 4} == {
        f"S{i:03d}" for i in range(40, 50)
    }  # the biggest rises


def test_a_tied_revision_is_ranked_by_symbol():
    rows = [
        {"symbol": s, "quarter": "2020Q1", "year": 2020, "revision": 5.0} for s in "EDCBA" * 5 for _ in (0,)
    ]
    rows = [dict(r, symbol=f"{r['symbol']}{i}") for i, r in enumerate(rows)]
    movers, _ = m.quintiled(rows, RULE)
    assert movers[0]["symbol"].startswith("A") and [r["q"] for r in movers[:5]] == [0] * 5


def test_the_spread_is_the_top_quintile_less_the_bottom():
    rows = [
        {"q": 4, "x": 3.0},
        {"q": 4, "x": 5.0},
        {"q": 0, "x": 1.0},
        {"q": 2, "x": 100.0},
        {"q": 4, "x": None},
    ]
    assert m.spread(rows, "x", 4) == 3.0 and m.spread(rows[2:], "x", 4) is None


# --------------------------------------------------------------------------- the judgement


def test_planted_links_pass_beat_and_the_announcement_move_but_not_the_drifts():
    doc = _judge(world(0.3, 0.1))
    assert doc["verdict"] == {"beat": "pass", "move1": "pass", "drift5": "fail", "drift21": "fail"}, doc[
        "arms"
    ]
    assert all(t["checks"]["halves"] for n, t in doc["tests"].items() if n in ("beat", "move1"))
    assert "priced in" not in doc["arms"]["beat"]["why"]


def test_a_beat_effect_with_no_return_effect_is_priced_in():
    doc = _judge(world(0.3, 0.0))
    assert doc["verdict"]["beat"] == "pass" and doc["verdict"]["move1"] == "fail"
    assert "priced in" in doc["arms"]["beat"]["why"]


def test_the_wrong_sign_fails_every_test():
    doc = _judge(world(-0.3, -0.1))
    assert set(doc["verdict"].values()) == {"fail"}
    assert not doc["tests"]["beat"]["checks"]["effect"] and not doc["tests"]["beat"]["checks"]["years"]


def test_no_link_fails_on_the_floor_or_the_bar_never_passes():
    doc = _judge(world(0.0, 0.0))
    assert "pass" not in doc["verdict"].values()


def test_too_few_counted_years_or_movers_is_no_verdict():
    rows = _rows(world(0.3, 0.1), first="2022-01-01")  # four years
    doc = m.result_doc(rows, m.Counter(), RULE, resamples=50)
    assert set(doc["verdict"].values()) == {"no verdict"}
    assert "too few" in doc["arms"]["beat"]["why"]


def test_a_year_counts_only_with_four_quarters_and_enough_movers():
    movers, _ = m.quintiled(_rows(world(0.3, 0.1)), RULE)
    assert len(m.counted_years(movers, RULE)) == 8
    only_two_quarters = [r for r in movers if r["quarter"][-2:] in ("Q1", "Q2")]
    assert m.counted_years(only_two_quarters, RULE) == {}


# --------------------------------------------------------------------------- the result's shape


def test_the_result_and_the_smoke_are_in_the_shape_the_queue_records():
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    doc = json.loads(json.dumps(_judge(world(0.3, 0.1)), default=str))
    assert studyresult.problems(doc, rule) == []
    assert studyresult.verdicts(doc, rule)["beat"] == "pass"
    smoke = dict(doc, smoke=True, verdict="smoke")
    assert studyresult.problems(smoke, rule) == []


def test_the_reported_block_holds_the_declared_cuts():
    rep = _judge(world(0.3, 0.1))["reported"]
    assert len(rep["quintiles"]) == 5 and set(rep["spreads"]) == set(RULE["tests"])
    assert set(rep["sales_revision"]) == set(RULE["tests"]) and len(rep["within_prior_return_terciles"]) == 3
    assert rep["baseline"]["n"] >= 0 and rep["beat_vs_history_estimate"] is not None
    assert rep["quintiles"][4]["beat"]["mean"] > rep["quintiles"][0]["beat"]["mean"]


# --------------------------------------------------------------------------- the forward read


def test_the_forward_read_judges_each_test_on_its_own_bar_and_names_the_history():
    w = world(0.3, 0.1)
    rows = _rows(w, first="2024-01-01")
    fw = dict(RULE["forward"], min_movers=400)
    rule = dict(RULE, forward=fw)
    doc = m.forward_doc(rows, {"beat": {"verdict": "pass"}}, rule, resamples=200)
    assert doc["verdict"]["beat"] == "pass" and doc["verdict"]["move1"] == "pass"
    assert (
        "history: pass" in doc["arms"]["beat"]["why"] and "history: not read" in doc["arms"]["move1"]["why"]
    )
    few = m.forward_doc(rows, {}, dict(rule, forward=dict(fw, min_movers=10**6)), resamples=50)
    assert set(few["verdict"].values()) == {"no verdict"}
    wrong = m.forward_doc(_rows(world(-0.3, -0.1), first="2024-01-01"), {}, rule, resamples=200)
    assert wrong["verdict"]["beat"] == "fail"
    assert (
        studyresult.problems(
            json.loads(json.dumps(doc, default=str)),
            studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8")),
        )
        == []
    )


# --------------------------------------------------------------------------- the clone


class _Cursor:
    def __init__(self, tables: dict):
        self.tables, self.sql, self.params = tables, [], []
        self._rows: list = []

    def execute(self, sql: str, params: tuple = ()) -> None:
        assert sql.count("%s") == len(params)
        self.sql.append(sql)
        self.params.append(params)
        key = next(k for k in self.tables if f"FROM {k}" in sql)
        self._rows = self.tables[k] if (k := key) else []

    def fetchall(self) -> list:
        return self._rows


class _Conn:
    def __init__(self, tables: dict):
        self.cur = _Cursor(tables)

    def cursor(self) -> _Cursor:
        return self.cur


def test_the_clone_read_keeps_stated_timings_and_maps_spellings_back_to_the_names():
    d = date(2020, 2, 3)
    earn = _Conn(
        {
            "earnings_calendar": [
                ("BRK.B", d, AC),
                ("AAA", d, BO),
                ("AAA", date(2020, 2, 4), ""),
                ("AAA", d, AC),
            ],
            "eps_estimate": [("BRK.B", d - timedelta(days=7), date(2019, 12, 31), 2, 6)],
            "sales_estimate": [
                ("AAA", d - timedelta(days=7), date(2019, 12, 31), 5 * 10**9, 7),
                ("AAA", d - timedelta(days=60), date(2019, 12, 31), 4 * 10**9, 7),  # no report reads it
            ],
            "eps_history": [("AAA", date(2019, 12, 31), 1.5, None)],
        }
    )
    stocks = _Conn(
        {
            "ohlcv": [("AAA", date(2020, 2, 3), 10), ("AAA", date(2020, 2, 4), 11)],
            "split": [("AAA", date(2020, 1, 20))],
        }
    )
    out = m.read_clone(earn, stocks, ["BRK/B", "AAA"], "2020-01-01", "2020-03-01")
    assert out["reports"] == [
        ["AAA", "2020-02-03", BO],
        ["BRK/B", "2020-02-03", AC],
    ]  # first timing wins, blank dropped
    assert out["estimates"] == {"BRK/B": [["2020-01-27", "2019-12-31", 2.0, 6]]}
    assert (
        len(out["sales"]["AAA"]) == 1
        and out["sales"]["AAA"][0][2] == 5e9
        and out["history"]["AAA"] == [["2019-12-31", 1.5, None]]
    )
    assert out["prices"]["AAA"] == {"d": ["2020-02-03", "2020-02-04"], "c": [10.0, 11.0]} and out[
        "splits"
    ] == {"AAA": ["2020-01-20"]}
    assert "date <" in earn.cur.sql[1] and "JOIN" not in earn.cur.sql[1]


def test_the_fingerprint_holds_counts_and_a_hash_never_a_value():
    fp = m.fingerprint(world(0.3, 0.1, 20))
    assert set(fp) == {"counts", "sha256"} and fp["counts"]["reports"] == 20 * 32
    assert fp["sha256"] != m.fingerprint(world(0.3, 0.1, 20, 2))["sha256"]
