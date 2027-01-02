"""check-adjust: our adjusted closes against Yahoo's, read as the ratio of the two.

Each fixture lands a name's RAW bars in a fixture store and writes Yahoo's adjusted closes as the
correct adjustment of those bars (`adjust.adjust` with every true event). Leaving an event out of
the store is then exactly the defect the check exists for, and it must name the date.
"""

from __future__ import annotations

import importlib.util
import math
import urllib.error
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import exitcodes

from cherrypick.technicals import adjust, adjust_check, paths, store

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "fetch_yahoo_adjusted.py"


def _sessions(n: int, start: date = date(2026, 3, 2)) -> list[str]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _raw(days: list[str], split_on: str | None = None, ratio: float = 2.0) -> list[adjust.Bar]:
    """A wandering price; from `split_on` the raw prices are divided by `ratio` (a split)."""
    bars = []
    for i, d in enumerate(days):
        p = 100 + 5 * math.sin(i / 4) + i * 0.1
        if split_on and d >= split_on:
            p /= ratio
        bars.append(adjust.Bar(d, p, p * 1.01, p * 0.99, p, 1000))
    return bars


def _land(symbol, bars, splits=(), dividends=(), yahoo_closes=None, yahoo_divs=(), yahoo_splits=()):
    """The store holds `bars` with `splits`/`dividends`; Yahoo's file holds `yahoo_closes`
    (default: the correct adjustment of the bars by the store's own events)."""
    conn = store.connect()
    store.upsert_bars(conn, [(symbol, b.date, b.open, b.high, b.low, b.close, b.volume) for b in bars])
    store.upsert_splits(conn, [(symbol, s.ex_date, s.to_factor, s.for_factor) for s in splits])
    store.upsert_dividends(conn, [(symbol, d.ex_date, d.amount) for d in dividends])
    conn.commit()
    conn.close()
    if yahoo_closes is None:
        yahoo_closes = {b.date: b.close for b in adjust.adjust(bars, list(splits), list(dividends))}
    y = adjust_check.connect_yahoo()
    with y:
        y.execute("DELETE FROM closes WHERE symbol = ?", (symbol,))
        y.executemany(
            "INSERT INTO closes VALUES (?, ?, ?, ?)",
            [(symbol, d, c, c) for d, c in sorted(yahoo_closes.items())],
        )
        last = max(yahoo_closes)
        y.execute(
            "INSERT OR REPLACE INTO series VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                symbol,
                "2026-10-27T00:00:00+00:00",
                "2026-10-27",
                "USD",
                min(yahoo_closes),
                last,
                str([list(e) for e in yahoo_divs]).replace("'", '"'),
                str([list(e) for e in yahoo_splits]).replace("'", '"'),
            ),
        )
    y.close()


def _yahoo_truth(bars, splits=(), dividends=()) -> dict[str, float]:
    return {b.date: b.close for b in adjust.adjust(bars, list(splits), list(dividends))}


@pytest.fixture
def days():
    return _sessions(80)


def test_names_that_adjust_alike_agree(days):
    bars = _raw(days, split_on=days[30])
    _land("AAA", bars, splits=[adjust.Split(days[30], 2, 1)], dividends=[adjust.Dividend(days[50], 0.8)])
    result = adjust_check.check(names=["AAA"])
    assert result["agree"] == 1 and result["disagree"] == 0 and not result["stale"]


def test_an_unmodelled_two_for_one_split_is_flagged_on_its_date(days):
    """The guard shown to fail: the store lacks a split Yahoo applied."""
    split_day = days[40]
    bars = _raw(days, split_on=split_day)
    truth = _yahoo_truth(bars, [adjust.Split(split_day, 2, 1)])
    _land("AAA", bars, yahoo_closes=truth, yahoo_splits=[(split_day, 2.0, 1.0)])
    result = adjust_check.check(names=["AAA"])
    assert result["disagree"] == 1
    (step,) = result["by_symbol"]["AAA"]["steps"]
    assert step["date"] == split_day
    assert step["size"] == pytest.approx(2.0, rel=1e-6)  # our earlier bars are twice Yahoo's
    assert step["cause"] == "split: Yahoo's only"
    assert step["yahoo"]["splits"] == [[split_day, 2.0, 1.0]]


def test_once_the_split_is_in_the_store_the_same_name_agrees(days):
    split_day = days[40]
    bars = _raw(days, split_on=split_day)
    _land("AAA", bars, splits=[adjust.Split(split_day, 2, 1)])
    assert adjust_check.check(names=["AAA"])["disagree"] == 0


def test_a_split_neither_side_lists_is_still_named_by_its_size(days):
    split_day = days[40]
    bars = _raw(days, split_on=split_day, ratio=1.5)
    _land("AAA", bars, yahoo_closes=_yahoo_truth(bars, [adjust.Split(split_day, 3, 2)]))
    (step,) = adjust_check.check(names=["AAA"])["by_symbol"]["AAA"]["steps"]
    assert step["date"] == split_day and step["cause"] == "split-sized: neither lists a split"


@pytest.mark.parametrize("split_at", [40, 79])
def test_a_missed_split_beyond_3x_is_not_hidden_by_the_series_restarting(days, split_at):
    """A 10-for-1 move makes `series_break` start our series over on the split, so the overlap
    holds no step; the restart is read from the raw closes instead -- also when the split is the
    newest session and the overlap is a single bar."""
    split_day = days[split_at]
    bars = _raw(days, split_on=split_day, ratio=10)
    _land("AAA", bars, yahoo_closes=_yahoo_truth(bars, [adjust.Split(split_day, 10, 1)]))
    result = adjust_check.check(names=["AAA"])
    (step,) = result["by_symbol"]["AAA"]["steps"]
    assert step["date"] == split_day and step["series_restart"]
    assert step["size"] == pytest.approx(10, rel=1e-6)
    assert step["cause"] == "split-sized: neither lists a split"


def test_a_split_on_the_newest_session_is_seen_the_morning_after(days):
    """A split Dolt has not caught up with: one session after it, on the shrunken edge window."""
    split_day = days[-1]
    bars = _raw(days, split_on=split_day)
    _land("AAA", bars, yahoo_closes=_yahoo_truth(bars, [adjust.Split(split_day, 2, 1)]))
    (step,) = adjust_check.check(names=["AAA"])["by_symbol"]["AAA"]["steps"]
    assert step["date"] == split_day and step["window"] == 1


@pytest.mark.parametrize("at", [2, 3, 4, 40, 76, 77, 78])
@pytest.mark.parametrize("ratio", [1.067, 1 / 1.067])
def test_a_small_step_near_either_end_is_dated_where_the_ratio_moved(days, at, ratio):
    """Two sessions from an end the step itself is unreadable, and shows one session further in."""
    theirs = [b.close for b in _raw(days)]
    ours = [c * ratio if i < at else c for i, c in enumerate(theirs)]
    (step,) = adjust_check.steps(days, ours, theirs, adjust_check.TOLERANCE)
    assert step["date"] == days[at]
    assert step["size"] == pytest.approx(ratio, rel=1e-6)


def test_a_known_step_stays_known_as_it_reaches_the_start_of_yahoos_year(days, monkeypatch):
    """CMCSA's 2026-01-05 spin-off read as an undeclared step on 01-06, the day it was third in the
    overlap. Declared for one date, it excuses no other."""
    spin = days[2]
    bars = _raw(days)
    truth = {b.date: b.close / 1.067 if b.date < spin else b.close for b in bars}
    _land("AAA", bars, yahoo_closes=truth, yahoo_splits=[(spin, 1067.0, 1000.0)])
    monkeypatch.setattr(adjust_check, "KNOWN_STEPS", {("AAA", spin): "a spin-off"})
    result = adjust_check.check(names=["AAA"])
    assert result["disagree"] == 0 and result["known"]["AAA"][0]["date"] == spin
    monkeypatch.setattr(adjust_check, "KNOWN_STEPS", {("AAA", days[3]): "a spin-off"})
    assert adjust_check.check(names=["AAA"])["disagree"] == 1


def test_a_dividend_we_lack_fails_and_one_only_we_apply_is_yahoos_gap(days):
    bars = _raw(days)
    div = adjust.Dividend(days[45], 1.0)
    _land("AAA", bars, yahoo_closes=_yahoo_truth(bars, dividends=[div]), yahoo_divs=[(div.ex_date, 1.0)])
    _land("BBB", bars, dividends=[div], yahoo_closes=_yahoo_truth(bars))
    result = adjust_check.check(names=["AAA", "BBB"])
    (step,) = result["by_symbol"]["AAA"]["steps"]
    assert step["date"] == div.ex_date and step["cause"] == "dividend: Yahoo's only"
    assert "BBB" not in result["by_symbol"]
    (gap,) = result["yahoo_gaps"]["BBB"]
    assert gap["date"] == div.ex_date and gap["cause"] == "dividend: ours only"


def test_dividend_amounts_that_differ_beyond_the_tolerance_fail(days):
    bars = _raw(days)
    ours, theirs = adjust.Dividend(days[45], 1.0), adjust.Dividend(days[45], 1.5)
    _land(
        "AAA",
        bars,
        dividends=[ours],
        yahoo_closes=_yahoo_truth(bars, dividends=[theirs]),
        yahoo_divs=[(theirs.ex_date, 1.5)],
    )
    (step,) = adjust_check.check(names=["AAA"])["by_symbol"]["AAA"]["steps"]
    assert step["cause"] == "dividend: amounts differ"


def test_one_bad_print_and_a_short_stretch_of_different_closes_are_not_steps(days):
    bars = _raw(days)
    truth = _yahoo_truth(bars)
    truth[days[30]] *= 1.05  # one session's close differs
    for d in days[50:54]:  # four sessions in a row differ, then agree again
        truth[d] *= 0.97
    _land("AAA", bars, yahoo_closes=truth)
    result = adjust_check.check(names=["AAA"])
    assert "AAA" not in result["by_symbol"]
    assert [s["cause"] for s in result["excursions"]["AAA"]] == [
        "excursion: raw closes differ for a stretch"
    ] * 2


def _dollar_name(days, split_on=None):
    """A name wandering around $1 to four decimals, as the store holds PLUG."""
    bars = []
    for i, d in enumerate(days):
        p = round(1.0 + 0.08 * math.sin(i / 3) + 0.03 * math.sin(i * 1.7), 4)
        if split_on and d >= split_on:
            p = round(p / 2, 4)
        bars.append(adjust.Bar(d, p, p, p, p, 1000))
    return bars


def _cents(closes):
    return {d: round(c, 2) for d, c in closes.items()}


def test_yahoo_s_closes_rounded_to_the_cent_are_not_steps_on_a_dollar_name(days):
    # Yahoo states closes to the cent, so near $1 its ratio to ours wanders by up to 0.5% (PLUG,
    # 2026-12-01), past TOLERANCE, with no event on either side.
    bars = _dollar_name(days)
    _land("PLUG", bars, yahoo_closes=_cents(_yahoo_truth(bars)))
    result = adjust_check.check(names=["PLUG"])
    assert result["disagree"] == 0 and "PLUG" not in result["by_symbol"]


def test_a_split_on_a_dollar_name_is_still_flagged(days):
    bars = _dollar_name(days, split_on=days[40])
    _land("PLUG", bars, yahoo_closes=_cents(_yahoo_truth(bars, [adjust.Split(days[40], 2, 1)])))
    [step] = adjust_check.check(names=["PLUG"])["by_symbol"]["PLUG"]["steps"]
    assert step["date"] == days[40] and abs(step["size"] - 2.0) < 0.05


def test_a_split_on_a_dollar_name_s_newest_session_is_seen_the_morning_after(days):
    # The edge windows' wider bar and the cent floor together still leave a split far above both.
    bars = _dollar_name(days, split_on=days[-1])
    _land("PLUG", bars, yahoo_closes=_cents(_yahoo_truth(bars, [adjust.Split(days[-1], 2, 1)])))
    [step] = adjust_check.check(names=["PLUG"])["by_symbol"]["PLUG"]["steps"]
    assert step["date"] == days[-1] and abs(step["size"] - 2.0) < 0.05


def test_a_tolerance_passed_in_is_floored_at_the_cent_too(days):
    bars = _dollar_name(days)
    _land("PLUG", bars, yahoo_closes=_cents(_yahoo_truth(bars)))
    assert adjust_check.check(tolerance=0.0005, names=["PLUG"])["disagree"] == 0


def test_a_stretch_of_different_closes_on_a_dollar_name_is_an_excursion(days):
    # Two steps that undo each other within the bar they were read at: on a dollar name the cent can
    # leave more than TOLERANCE between them, and the pair is still a stretch, not two failures.
    bars = _dollar_name(days)
    truth = _yahoo_truth(bars)
    for d in days[40:46]:
        truth[d] *= 0.96
    # Back 1% off where it was: the two steps then differ by about 1.0%, outside TOLERANCE and
    # inside this series' cent floor (about 1.09%), as measured after Yahoo's rounding.
    for d in days[46:]:
        truth[d] *= 0.99
    _land("PLUG", bars, yahoo_closes=_cents(truth))
    result = adjust_check.check(names=["PLUG"])
    assert result["disagree"] == 0
    assert [s["cause"] for s in result["excursions"]["PLUG"]] == [
        "excursion: raw closes differ for a stretch"
    ] * 2


def test_a_declared_step_is_reported_and_does_not_fail(days, monkeypatch):
    split_day = days[40]
    bars = _raw(days, split_on=split_day)
    _land("AAA", bars, yahoo_closes=_yahoo_truth(bars, [adjust.Split(split_day, 2, 1)]))
    monkeypatch.setitem(adjust_check.KNOWN_STEPS, ("AAA", split_day), "a reason, written down")
    result = adjust_check.check(names=["AAA"])
    assert result["disagree"] == 0
    assert result["known"]["AAA"][0]["known"] == "a reason, written down"


def test_a_known_dividend_name_excuses_its_amounts_but_never_a_split(days, monkeypatch):
    monkeypatch.setitem(adjust_check.KNOWN_DIVIDEND_NAMES, "AAA", "amounts in another currency")
    split_day, ex = days[30], days[55]
    bars = _raw(days, split_on=split_day)
    ours, theirs = adjust.Dividend(ex, 1.0), adjust.Dividend(ex, 0.7)
    truth = _yahoo_truth(bars, [adjust.Split(split_day, 2, 1)], [theirs])
    _land(
        "AAA",
        bars,
        dividends=[ours],
        yahoo_closes=truth,
        yahoo_divs=[(ex, 0.7)],
        yahoo_splits=[(split_day, 2.0, 1.0)],
    )
    result = adjust_check.check(names=["AAA"])
    assert [s["date"] for s in result["known"]["AAA"]] == [ex]
    assert [s["date"] for s in result["by_symbol"]["AAA"]["steps"]] == [split_day]


def test_a_scrip_sized_split_only_we_apply_does_not_fail_and_a_real_one_does(days):
    """Yahoo does not adjust for a scrip dividend (NGG, PHG, FER on the first run)."""
    bars = _raw(days)
    _land("AAA", bars, splits=[adjust.Split(days[45], 1.02, 1)], yahoo_closes=_yahoo_truth(bars))
    split = _raw(days, split_on=days[45])
    _land("BBB", split, splits=[adjust.Split(days[45], 2, 1)], yahoo_closes=_yahoo_truth(split))
    result = adjust_check.check(names=["AAA", "BBB"])
    assert result["small_splits"]["AAA"][0]["cause"] == "small split: ours only"
    assert "AAA" not in result["by_symbol"]
    assert result["by_symbol"]["BBB"]["steps"][0]["cause"] == "split: ours only"


def test_a_split_dolt_states_but_the_prices_never_made_is_not_applied(days):
    """SKYD's 2-for-1 and ENVX's 5-for-4 (2026-10-14, 2026-11-13): no gap on the day, so our
    series is left whole and agrees with Yahoo's."""
    bars = _raw(days)
    _land("AAA", bars, splits=[adjust.Split(days[45], 2, 1)], yahoo_closes=_yahoo_truth(bars))
    _land("BBB", bars, splits=[adjust.Split(days[45], 5, 4)], yahoo_closes=_yahoo_truth(bars))
    result = adjust_check.check(names=["AAA", "BBB"])
    assert result["disagree"] == 0 and result["agree"] == 2


def test_a_stock_dividend_yahoo_rounds_plus_a_cash_dividend_it_lacks_is_its_gap(days):
    """SCCO on 2026-11-03: ours 1.0106 and 1.30 cash, Yahoo's 101:100 and no cash yet."""
    ex = days[45]
    bars = _raw(days, split_on=ex, ratio=1.0106)
    ours_split, cash = adjust.Split(ex, 1.0106, 1), adjust.Dividend(ex, 1.3)
    truth = _yahoo_truth(bars, [adjust.Split(ex, 1.01, 1)])
    _land(
        "AAA",
        bars,
        splits=[ours_split],
        dividends=[cash],
        yahoo_closes=truth,
        yahoo_splits=[(ex, 101.0, 100.0)],
    )
    _land(
        "BBB",
        bars,
        splits=[ours_split],
        dividends=[cash],
        yahoo_closes=truth,
        yahoo_splits=[(ex, 102.0, 100.0)],
    )
    result = adjust_check.check(names=["AAA", "BBB"])
    assert "AAA" not in result["by_symbol"]
    assert result["yahoo_gaps"]["AAA"][0]["cause"] == "dividend: ours only"
    assert result["by_symbol"]["BBB"]["steps"][0]["cause"] == "split: both list one, ratio or date differs"


def test_a_yahoo_file_that_stopped_updating_is_stale(days):
    bars = _raw(days)
    _land("AAA", bars, yahoo_closes={d: c for d, c in _yahoo_truth(bars).items() if d <= days[-10]})
    result = adjust_check.check(names=["AAA"])
    assert result["stale"] and result["disagree"] == 0


def test_no_yahoo_file_at_all_is_stale_not_clean(days):
    conn = store.connect()
    store.upsert_bars(conn, [("AAA", b.date, b.open, b.high, b.low, b.close, b.volume) for b in _raw(days)])
    conn.commit()
    conn.close()
    assert not paths.yahoo_adjusted().exists()
    result = adjust_check.check(names=["AAA"])
    assert result["stale"] and result["not_fetched"] == ["AAA"]


def test_the_cli_exits_65_on_a_disagreement_and_names_it(days, capsys):
    from cherrypick.technicals.__main__ import main

    split_day = days[40]
    bars = _raw(days, split_on=split_day)
    _land("AAA", bars, yahoo_closes=_yahoo_truth(bars, [adjust.Split(split_day, 2, 1)]))
    assert main(["check-adjust", "--symbols", "AAA"]) == 65
    outcome = exitcodes.parse_outcome(capsys.readouterr().err)
    assert outcome["parts"]["adjusted closes"]["said"] == "AAA"
    _land("AAA", bars, splits=[adjust.Split(split_day, 2, 1)])
    assert main(["check-adjust", "--symbols", "AAA"]) == 0
    assert exitcodes.parse_outcome(capsys.readouterr().err) is None


def test_the_cli_exits_1_when_it_could_not_check(days, capsys):
    """A stale file or no names is a plain failure even beside a disagreement: a rerun may mend it."""
    from cherrypick.technicals.__main__ import main

    split_day = days[40]
    bars = _raw(days, split_on=split_day)
    truth = _yahoo_truth(bars, [adjust.Split(split_day, 2, 1)])
    _land("AAA", bars, yahoo_closes={d: c for d, c in truth.items() if d <= days[-10]})
    assert adjust_check.check(names=["AAA"])["disagree"] == 1
    assert main(["check-adjust", "--symbols", "AAA"]) == 1
    assert main(["check-adjust", "--symbols", "NOTHELD"]) == 1
    capsys.readouterr()


# --- the fetch script -------------------------------------------------------------------------


def _script():
    spec = importlib.util.spec_from_file_location("fetch_yahoo_adjusted", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _chart(stamps, closes, adjs, divs=None, splits=None):
    events = {}
    if divs:
        events["dividends"] = {str(t): {"amount": a, "date": t} for t, a in divs}
    if splits:
        events["splits"] = {str(t): {"date": t, "numerator": n, "denominator": d} for t, n, d in splits}
    return {
        "chart": {
            "result": [
                {
                    "meta": {"currency": "USD", "gmtoffset": -14400},
                    "timestamp": stamps,
                    "events": events,
                    "indicators": {"quote": [{"close": closes}], "adjclose": [{"adjclose": adjs}]},
                }
            ]
        }
    }


def test_the_script_parses_a_chart_into_exchange_dates_and_events():
    fy = _script()
    # 2026-10-23 and 10-26 at 09:30 ET (13:30 UTC), the shape Yahoo sent on 2026-10-27.
    body = _chart(
        [1792762200, 1793021400, 1793107800],
        [268.81, None, 270.0],
        [267.82, 268.0, 270.0],
        divs=[(1793021400, 0.26)],
        splits=[(1792762200, 4, 1)],
    )
    parsed = fy.parse(body)
    assert parsed["rows"] == [("2026-10-23", 268.81, 267.82), ("2026-10-27", 270.0, 270.0)]
    assert parsed["dividends"] == [("2026-10-26", 0.26)]
    assert parsed["splits"] == [("2026-10-23", 4.0, 1.0)]
    assert fy.parse({"chart": {"result": None, "error": {"code": "Not Found"}}}) is None
    assert fy.yahoo_symbol("BRK.B") == "BRK-B"


def test_the_script_replaces_a_name_whole_and_skips_names_fetched_today():
    from datetime import UTC, datetime

    fy = _script()
    conn = adjust_check.connect_yahoo(paths.yahoo_adjusted())
    now = datetime(2026, 10, 27, 23, 0, tzinfo=UTC)
    fy.save(
        conn,
        "AAA",
        {
            "currency": "USD",
            "rows": [("2026-10-23", 10, 9), ("2026-10-26", 11, 10)],
            "dividends": [],
            "splits": [],
        },
        now,
    )
    fy.save(
        conn,
        "AAA",
        {
            "currency": "USD",
            "rows": [("2026-10-26", 11, 10.5)],
            "dividends": [["2026-10-26", 0.5]],
            "splits": [],
        },
        now,
    )
    rows = conn.execute("SELECT date, adjclose FROM closes WHERE symbol = 'AAA'").fetchall()
    assert [tuple(r) for r in rows] == [("2026-10-26", 10.5)]
    today = now.astimezone().date()
    assert fy.due(["AAA", "BBB"], conn, today) == ["BBB"]
    assert fy.due(["AAA", "BBB"], conn, today, force=True) == ["AAA", "BBB"]
    loaded = adjust_check.load(conn)
    assert loaded["AAA"]["dividends"] == [["2026-10-26", 0.5]] and loaded["AAA"]["last_date"] == "2026-10-26"


def _run_script(monkeypatch, capsys, answers, names):
    """The fetch over `names`, each answered by `answers[name]` (an exception to raise, or nothing for a
    chart): (exit code, outcome line, names asked for)."""
    fy = _script()
    asked = []

    def fetch(symbol):
        asked.append(symbol)
        if exc := answers.get(symbol):
            raise exc
        return _chart([1792762200], [10.0], [9.0])

    monkeypatch.setattr(fy, "fetch", fetch)
    monkeypatch.setattr(fy, "PAUSE_S", 0)
    monkeypatch.setattr(fy, "RETRY_PAUSE_S", 0)
    monkeypatch.setattr(fy.adjust_check, "default_symbols", lambda: list(names))
    code = fy.main([])
    return code, exitcodes.parse_outcome(capsys.readouterr().err), asked


def _http(code):
    return urllib.error.HTTPError("https://x", code, "said", {}, None)


def test_some_names_failing_is_partial_and_a_rerun_asks_only_for_them(monkeypatch, capsys):
    names = ["AAA", "BBB", "CCC"]
    code, outcome, _ = _run_script(monkeypatch, capsys, {"BBB": _http(400), "CCC": _http(404)}, names)
    assert code == 80 and outcome["missing"] == ["BBB"]  # a name Yahoo does not know is not missing
    code, outcome, asked = _run_script(monkeypatch, capsys, {"BBB": _http(400), "CCC": _http(404)}, names)
    assert asked == ["BBB", "CCC"] and code == 80  # the names saved earlier today landed
    assert _run_script(monkeypatch, capsys, {"CCC": _http(404)}, names)[0] == 0


def test_every_name_failing_is_a_plain_failure(monkeypatch, capsys):
    assert (
        _run_script(monkeypatch, capsys, {"AAA": _http(400), "BBB": ValueError("x")}, ["AAA", "BBB"])[0] == 1
    )


@pytest.mark.parametrize("refusal", [403, 429])
def test_a_refusal_stops_the_run_and_says_the_source_is_down(monkeypatch, capsys, refusal):
    code, outcome, asked = _run_script(monkeypatch, capsys, {"BBB": _http(refusal)}, ["AAA", "BBB", "CCC"])
    assert code == 75 and asked == ["AAA", "BBB"]


def test_names_that_cannot_be_reached_in_a_row_stop_the_run(monkeypatch, capsys):
    """With the network down the run asked for all 760 names, three tries each: over three hours."""
    names = [f"N{i:02d}" for i in range(20)]
    down = dict.fromkeys(names, urllib.error.URLError(TimeoutError()))
    code, _, asked = _run_script(monkeypatch, capsys, down, names)
    assert code == 75 and len(set(asked)) == 5
    # One that answers between them starts the count again: these are names failing on their own.
    some = {n: e for n, e in down.items() if n not in ("N03", "N07", "N11", "N15")}
    code, _, asked = _run_script(monkeypatch, capsys, some, names)
    assert code == 80 and len(set(asked)) == 20
