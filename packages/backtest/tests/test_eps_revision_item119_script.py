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
    inputs: dict = {
        "reports": [], "estimates": {}, "sales": {}, "history": {}, "prices": {}, "splits": {},
        "window": {"from": RULE["first_report"], "through": RULE["through"]},
    }  # fmt: skip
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
    assert abs(m.revision_pct(2.0, 2.2, 0.10) - 10.0) < 1e-9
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
        {"symbol": f"{s}{i}", "quarter": "2020Q1", "year": 2020, "revision": 5.0}
        for i, s in enumerate("EDCBA" * 5)
    ]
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


PASSED = {n: {"verdict": "pass"} for n in RULE["tests"]}


def test_the_forward_read_judges_only_the_tests_that_passed_history_and_names_it():
    rows = _rows(world(0.3, 0.1), first="2024-01-01")
    rule = dict(RULE, forward=dict(RULE["forward"], min_movers=400))
    doc = m.forward_doc(
        rows, {"beat": {"verdict": "pass"}, "move1": {"verdict": "fail"}}, rule, resamples=200
    )
    assert list(doc["arms"]) == ["beat"] and doc["verdict"] == {"beat": "pass"}
    assert "history: pass" in doc["arms"]["beat"]["why"]
    few = m.forward_doc(
        rows, PASSED, dict(rule, forward=dict(rule["forward"], min_movers=10**6)), resamples=50
    )
    assert set(few["verdict"].values()) == {"no verdict"}
    wrong = m.forward_doc(_rows(world(-0.3, -0.1), first="2024-01-01"), PASSED, rule, resamples=200)
    assert wrong["verdict"]["beat"] == "fail"
    declared = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(json.loads(json.dumps(doc, default=str)), declared) == []


def test_the_forward_read_runs_once_after_its_date_on_late_inputs_and_only_with_a_history_pass():
    rule, fw = RULE, RULE["forward"]
    after = date.fromisoformat(fw["read_after"])
    hist = {"arms": {"beat": {"verdict": "pass"}}}
    fresh = {"fetched_on": after.isoformat(), "window": {"from": fw["from"], "through": fw["through"]}}

    def refuse(today=after, history=hist, inputs=fresh, spent=False):
        return m.forward_refusal(rule, today, history, inputs, spent=spent)

    assert refuse() is None
    assert "waits" in refuse(today=after - timedelta(days=1))
    assert "spent" in refuse(spent=True)
    assert "no forward inputs" in refuse(inputs=None)
    early = dict(fresh, fetched_on=(after - timedelta(days=1)).isoformat())
    assert "fetch again" in refuse(inputs=early) and "fetch again" in refuse(
        inputs={"window": fresh["window"]}
    )
    assert "cover" in refuse(inputs=dict(fresh, window={"from": fw["from"], "through": "2027-03-31"}))
    assert "no history result" in refuse(history=None)
    assert "smoke" in refuse(history=dict(hist, smoke=True)) and "smoke" in refuse(
        history=dict(hist, verdict="smoke")
    )
    assert "nothing to confirm" in refuse(history={"arms": {"beat": {"verdict": "fail"}}})
    assert date.fromisoformat(fw["through"]) + timedelta(days=28) <= after  # the last 21-session window


def test_the_study_refuses_inputs_that_do_not_cover_its_window():
    assert (
        m.window_problem(
            {"window": {"from": "2017-12-01", "through": "2026-10-30"}}, "2017-12-01", "2026-10-30"
        )
        is None
    )
    assert "cover" in m.window_problem(
        {"window": {"from": "2018-06-01", "through": "2026-10-30"}}, "2017-12-01", "2026-10-30"
    )
    assert "cover" in m.window_problem(
        {"window": {"from": "2017-12-01", "through": "2026-06-30"}}, "2017-12-01", "2026-10-30"
    )
    assert "cover" in m.window_problem({}, "2017-12-01", "2026-10-30")


# --------------------------------------------------------------------------- the clone


class _Cursor:
    def __init__(self, tables: dict):
        self.tables, self.sql, self.params = tables, [], []
        self._rows: list = []

    def execute(self, sql: str, params: tuple = ()) -> None:
        assert sql.count("%s") == len(params)
        self.sql.append(sql)
        self.params.append(params)
        self._rows = self.tables[next(k for k in self.tables if f"FROM {k}" in sql)]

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


# --------------------------------------------------------------------------- one check at a time


def _synthetic(spread_of, per_quarter=(lambda year: 70)) -> list[dict]:
    """Movers built by hand: 32 quarters of 2018-2025, each with equal counts in the five quintiles and
    a beat spread `spread_of(year, quarter_index, half)` between the top and bottom ones."""
    rows = []
    for year in range(2018, 2026):
        for qi in range(4):
            n = per_quarter(year) // 5
            for q in range(5):
                for i in range(n):
                    half = i % 2
                    gap = spread_of(year, qi, half)
                    rows.append(
                        {
                            "q": q,
                            "year": year,
                            "quarter": f"{year}Q{qi + 1}",
                            "half": half,
                            "beat": 0.5 + (gap / 2 if q == 4 else -gap / 2 if q == 0 else 0.0),
                        }
                    )
    return rows


def _beat(rows: list[dict]) -> dict:
    return m.judge_test(rows, RULE, "beat", resamples=300)


def test_a_spread_above_its_floor_with_a_wide_standard_error_fails_on_the_t_bar_alone():
    doc = _beat(_synthetic(lambda y, qi, h: 0.06 + 0.4 * (-1) ** (y + qi)))
    assert doc["checks"] == {"effect": True, "t": False, "years": True, "halves": True}
    assert doc["verdict"] == "fail" and 0 < doc["t"] < RULE["t_bar"]


def test_an_effect_in_one_name_half_alone_fails_on_the_halves():
    doc = _beat(_synthetic(lambda y, qi, h: 0.3 + 0.02 * (-1) ** (y + qi) if h == 0 else -0.01))
    assert doc["checks"] == {"effect": True, "t": True, "years": True, "halves": False}
    assert doc["verdict"] == "fail"


def test_half_the_years_signed_is_not_most_of_them():
    doc = _beat(_synthetic(lambda y, qi, h: 0.4 if y % 2 == 0 else -0.1))
    assert doc["checks"] == {"effect": True, "t": True, "years": False, "halves": True}
    assert doc["verdict"] == "fail"


def test_enough_years_with_too_few_movers_is_no_verdict_and_a_thin_year_does_not_count():
    few = _synthetic(lambda y, qi, h: 0.3, per_quarter=lambda y: 55)  # 8 years of 220: 1,760 movers
    assert _beat(few)["verdict"] == "no verdict" and _beat(few)["years_counted"] == 8
    mixed = _synthetic(lambda y, qi, h: 0.3, per_quarter=lambda y: 150 if y < 2023 else 40)
    doc = _beat(mixed)  # the last three years hold 160 movers each, under the 200 a year needs
    assert doc["years_counted"] == 5 and doc["verdict"] == "pass"


def test_a_quarter_with_exactly_25_movers_is_kept_and_one_with_24_is_thin():
    keep, counts = m.quintiled(_movers(25), RULE)
    thin, thin_counts = m.quintiled(_movers(24), RULE)
    assert len(keep) == 25 and counts["thin_quarters"] == 0
    assert thin == [] and thin_counts["thin_quarters"] == 1


# --------------------------------------------------------------------------- the forward bar


def _forward_rows(slope: float, seed: int = 3) -> list[dict]:
    rng = random.Random(seed)
    rows = []
    for label in ("2026Q4", "2027Q1", "2027Q2"):
        for i in range(150):
            rows.append(
                {
                    "symbol": f"S{i:03d}", "quarter": label, "year": int(label[:4]), "half": i % 2,
                    "revision": float(i + 1), "early": 1.0, "sales_revision": None, "prior4w": None,
                    "beat": 0.5 + slope * (i / 150 - 0.5) + rng.gauss(0, 0.25),
                    "move1": 0.0, "drift5": 0.0, "drift21": 0.0, "surprise": 0.0, "beat_vs_history": None,
                }
            )  # fmt: skip
    return rows


def test_the_forward_bar_is_a_t_of_1645_in_the_declared_direction():
    rule = dict(RULE, forward=dict(RULE["forward"], min_movers=400))
    weak = m.forward_doc(_forward_rows(0.05), PASSED, rule, resamples=300)
    assert 0 < weak["tests"]["beat"]["t"] < RULE["forward"]["t_bar"] and weak["verdict"]["beat"] == "fail"
    strong = m.forward_doc(_forward_rows(0.5), PASSED, rule, resamples=300)
    assert strong["verdict"]["beat"] == "pass"
    wrong = m.forward_doc(_forward_rows(-0.5), PASSED, rule, resamples=300)
    assert wrong["tests"]["beat"]["t"] < 0 and wrong["verdict"]["beat"] == "fail"
    assert strong["verdict"]["move1"] == "no verdict"  # a test with no spread to read, however many movers


# --------------------------------------------------------------------------- guards on the pieces


def test_a_snapshot_on_the_report_day_or_far_from_its_mark_is_never_read():
    d = date(2020, 2, 10)
    snaps = [[(d - timedelta(days=k)).isoformat(), "2019-12-31", float(k), 5] for k in (28, 7, 0, -3)]
    early, late, _ = m.snapshot_pair(snaps, "2019-12-31", d, RULE)
    assert (early[2], late[2]) == (28.0, 7.0)  # the day-of and the later ones are not the late snapshot
    far = [[(d - timedelta(days=k)).isoformat(), "2019-12-31", float(k), 5] for k in (42, 7)]
    assert m.snapshot_pair(far, "2019-12-31", d, RULE)[2] == "no early snapshot"  # 14 days off its mark


def test_a_period_ending_on_the_report_day_is_not_the_quarter_just_ended_and_the_latest_wins():
    d = date(2020, 2, 10)
    hist = [["2019-11-15", 1.0, 1.0], ["2019-12-31", 2.0, 1.9], ["2020-02-10", 9.0, 9.0]]
    assert m.target_period(hist, d, RULE) == ("2019-12-31", 2.0, 1.9)


def test_a_split_on_the_last_close_drops_the_report_and_one_on_the_base_day_does_not():
    days, closes = _tape()
    d = date.fromisoformat(days[30])  # before the open: base 29, reaction 30, last drift close 51
    assert m.price_outcomes(days, closes, d, BO, [days[51]], RULE)[1] == "split in the window"
    assert m.price_outcomes(days, closes, d, BO, [days[29]], RULE)[0] is not None
    assert m.price_outcomes(days, closes, d, BO, [days[52]], RULE)[0] is not None


def _one_report(reported: float, consensus: float, at: int = 30) -> dict:
    days, closes = _tape()
    d = date.fromisoformat(days[at])
    snaps = [
        [(d - timedelta(days=k)).isoformat(), "2019-12-31", c, 5] for k, c in ((28, 2.0), (7, consensus))
    ]
    return {
        "reports": [["AAA", d.isoformat(), BO]], "estimates": {"AAA": snaps}, "sales": {},
        "history": {"AAA": [["2019-12-31", reported, 2.0]]}, "prices": {"AAA": {"d": days, "c": closes}},
        "splits": {},
    }  # fmt: skip


def test_a_report_equal_to_the_consensus_is_not_a_beat():
    for reported, beat in ((2.2, 0.0), (2.3, 1.0), (2.1, 0.0)):
        rows, dropped = m.build_reports(
            _one_report(reported, 2.2), RULE, first="2017-12-01", through="2026-10-30"
        )
        assert [r["beat"] for r in rows] == [beat] and not dropped


# --------------------------------------------------------------------------- the clone and the steps


def test_the_snapshot_query_is_bounded_by_the_window_and_a_snapshot_after_the_last_report_is_ignored():
    d = date(2020, 2, 3)
    earn = _Conn(
        {
            "earnings_calendar": [("AAA", d, BO)],
            "eps_estimate": [
                ("AAA", d - timedelta(days=7), date(2019, 12, 31), 2, 6),
                ("AAA", d + timedelta(days=10), date(2019, 12, 31), 3, 4),  # after the name's last report
            ],
            "sales_estimate": [],
            "eps_history": [],
        }
    )
    out = m.read_clone(earn, _Conn({"ohlcv": [], "split": []}), ["AAA"], "2020-01-01", "2020-03-01")
    assert out["estimates"] == {"AAA": [["2020-01-27", "2019-12-31", 2.0, 6]]}
    assert earn.cur.params[1][:2] == ("2019-11-27", "2020-03-01")
    assert " date >= %s AND date < %s " in earn.cur.sql[1]


def test_the_study_step_writes_a_result_and_a_smoke_the_queue_can_record(tmp_path):
    inp = tmp_path / "inputs.json"
    inp.write_text(json.dumps(world(0.3, 0.1, 20)), encoding="utf-8")
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    for flag, name in (([], "results.json"), (["--smoke"], "smoke.json")):
        out = tmp_path / name
        assert m.main(["study", *flag, "--inputs", str(inp), "--out", str(out)]) == 0
        doc = json.loads(out.read_text(encoding="utf-8"))
        assert studyresult.problems(doc, rule) == [] and doc.get("smoke", False) is bool(flag)


def test_a_zero_close_drops_the_report_instead_of_dividing_by_it():
    days, closes = _tape()
    d = date.fromisoformat(days[30])
    for bad in (29, 30, 35, 51):  # the base, the reaction and each drift close
        broken = [0.0 if i == bad else c for i, c in enumerate(closes)]
        assert m.price_outcomes(days, broken, d, BO, [], RULE) == (None, "bad close")


def test_a_history_pass_reads_as_provisional_until_the_forward_read():
    doc = _judge(world(0.3, 0.1))
    assert "provisional until the forward read" in doc["arms"]["beat"]["why"]
    assert "provisional" not in doc["arms"]["drift5"]["why"]  # a fail is not provisional


def test_the_smoke_rule_reaches_the_bootstrap_and_the_checks_on_two_years_of_reports():
    rows = _rows(world(0.3, 0.1), first="2024-11-01")
    doc = m.result_doc(rows, m.Counter(), m.smoke_rule(RULE), resamples=100)
    assert doc["tests"]["beat"]["verdict"] in ("pass", "fail") and "checks" in doc["tests"]["beat"]
    assert m.result_doc(rows, m.Counter(), RULE, resamples=100)["verdict"]["beat"] == "no verdict"


def test_a_split_in_the_four_weeks_before_the_report_leaves_the_prior_return_unread():
    days, closes = _tape(90)
    d = date.fromisoformat(days[50])
    out, _ = m.price_outcomes(days, closes, d, BO, [], RULE)
    assert out["prior4w"] is not None
    cut = max(i for i, x in enumerate(days) if x <= (d - timedelta(days=28)).isoformat())
    split, _ = m.price_outcomes(days, closes, d, BO, [days[cut + 2]], RULE)
    assert split["prior4w"] is None and split["move1"] == out["move1"]


def test_a_revised_report_date_replaces_the_tentative_one_for_the_same_quarter():
    inputs = _one_report(2.3, 2.2)
    inputs["reports"].insert(0, ["AAA", _tape()[0][27], BO])  # an earlier calendar row for the same quarter
    rows, dropped = m.build_reports(inputs, RULE, first="2017-12-01", through="2026-10-30")
    assert [r["date"] for r in rows] == [inputs["reports"][1][1]] and dropped["duplicate report"] == 1


def test_every_test_reports_the_spread_its_t_bar_can_detect():
    doc = _judge(world(0.3, 0.1))
    beat = doc["tests"]["beat"]
    assert abs(beat["detectable"] - RULE["t_bar"] * beat["se"]) < 1e-12
    assert "the t bar detects" in doc["arms"]["drift5"]["why"]
    thin = m.result_doc(_rows(world(0.3, 0.1), first="2022-01-01"), m.Counter(), RULE, resamples=50)
    assert "can be told from noise" in thin["arms"]["beat"]["why"] and thin["tests"]["beat"]["detectable"] > 0


def test_two_spellings_of_one_name_make_one_date_ordered_series():
    d = date(2020, 2, 3)
    earn = _Conn({"earnings_calendar": [], "eps_estimate": [], "sales_estimate": [], "eps_history": []})
    stocks = _Conn(
        {
            "ohlcv": [("BRK.B", d + timedelta(days=1), 11), ("BRK/B", d, 10), ("BRK.B", d, 10.5)],
            "split": [("BRK/B", d), ("BRK.B", d)],
        }
    )
    out = m.read_clone(earn, stocks, ["BRK/B"], "2020-01-01", "2020-03-01")
    assert (
        out["prices"]["BRK/B"]["d"] == ["2020-02-03", "2020-02-04"] and len(out["prices"]["BRK/B"]["c"]) == 2
    )
    assert out["splits"] == {"BRK/B": ["2020-02-03"]}


def test_the_study_step_refuses_inputs_for_another_window(tmp_path, capsys):
    bad = dict(world(0.3, 0.1, 20), window={"from": "2022-01-01", "through": "2026-10-30"})
    inp = tmp_path / "inputs.json"
    inp.write_text(json.dumps(bad), encoding="utf-8")
    assert m.main(["study", "--inputs", str(inp), "--out", str(tmp_path / "r.json")]) == 1
    assert "cover" in capsys.readouterr().out and not (tmp_path / "r.json").exists()
