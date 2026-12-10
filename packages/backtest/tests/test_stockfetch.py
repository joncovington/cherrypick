"""The stock minute fetch against a fake vendor: what a symbol-day becomes in `stock_minutes.db`, that a
day is whole or absent, that re-runs resume, that a refusal of the account's stops the pass, and the
verb and its status read. Synthetic rows only: no vendor figure is in this file."""

from __future__ import annotations

import json
from datetime import datetime

import pytest
from cherrypick.core.clock import ET

from cherrypick.backtest import __main__ as cli
from cherrypick.backtest import paths, settings, stockfetch, stores
from cherrypick.backtest.vendor import VendorRefusal

DAY = "2026-11-23"  # a Monday
NEXT = "2026-11-24"
HALF = "2026-11-27"  # the day after Thanksgiving: an early close


def _settings(tmp_path=None):
    raw = {"enabled": True, "datasets": [{"symbol": "SPX", "root": "SPXW", "dte": 0, "from": "2022-05-16"}]}
    if tmp_path is not None:
        raw["store"] = {"dir": str(tmp_path / "vendor")}
    return settings.resolve(raw)


def _minutes(day: str, n: int = 3) -> list[dict]:
    base = datetime.fromisoformat(day).replace(hour=4, tzinfo=ET).timestamp()
    return [
        {"ts": base + 60 * i, "bid": 10.0 + i, "ask": 10.1 + i, "bid_size": 5, "ask_size": 7}
        for i in range(n)
    ]


class FakeClient:
    """`stock_quotes` and `stock_closes` over synthetic rows."""

    def __init__(self, *, refuse=(), fatal_at=(), denied_at=(), no_close=(), empty=(), rows=None):
        self.refuse, self.fatal_at, self.denied_at = set(refuse), set(fatal_at), set(denied_at)
        self.no_close, self.empty, self.rows = set(no_close), set(empty), dict(rows or {})
        self.calls: list[tuple] = []

    def stock_quotes(self, symbol, day):
        self.calls.append(("quotes", symbol, day))
        if (symbol, day) in self.fatal_at:
            raise VendorRefusal("unauthenticated", "another login")
        if (symbol, day) in self.denied_at:
            raise VendorRefusal("permission_denied", "requiring a STANDARD subscription")
        if (symbol, day) in self.refuse:
            raise VendorRefusal("no_data", "nothing")
        if (symbol, day) in self.empty:
            return []
        return _minutes(day, self.rows.get((symbol, day), 3))

    def stock_closes(self, symbol, start, end):
        self.calls.append(("closes", symbol, start, end))
        return {d: 20.0 for d in stockfetch.sessions(start, end) if (symbol, d) not in self.no_close}


def _plan(*days, symbols=("TQQQ",)):
    return [(d, s) for d in days for s in symbols]


def _day(s, symbol, session):
    conn = stockfetch.connect(s)
    try:
        row = conn.execute(
            "SELECT * FROM stock_days WHERE symbol = ? AND session = ?", (symbol, session)
        ).fetchone()
        quotes = conn.execute(
            "SELECT COUNT(*) FROM stock_quotes WHERE symbol = ? AND session = ?", (symbol, session)
        ).fetchone()[0]
    finally:
        conn.close()
    return (dict(row) if row else None), quotes


def quiet(_m):
    return None


# --------------------------------------------------------------------------- the store
def test_the_store_sits_in_the_marked_licensed_directory_with_its_two_tables():
    s = _settings()
    conn = stockfetch.connect(s)
    cols = {
        t: [r[1] for r in conn.execute(f"PRAGMA table_info({t})")] for t in ("stock_days", "stock_quotes")
    }
    conn.close()
    assert stockfetch.db_path(s).name == "stock_minutes.db"
    assert stockfetch.db_path(s).parent == paths.vendor_dir(s)
    assert (paths.vendor_dir(s) / paths.LICENSED_MARKER).exists()
    assert cols["stock_days"] == [
        "symbol", "session", "status", "reason", "rows", "close", "vendor_seconds", "fetched_at",
    ]  # fmt: skip
    assert cols["stock_quotes"] == ["symbol", "session", "ts", "bid", "ask", "bid_size", "ask_size"]


# --------------------------------------------------------------------------- a day is whole or absent
def test_a_complete_day_holds_its_minutes_and_its_own_close_as_served():
    s = _settings()
    out = stockfetch.fetch_plan(s, FakeClient(), _plan(DAY), log=quiet)
    assert out["complete"] == 1
    row, quotes = _day(s, "TQQQ", DAY)
    assert (row["status"], row["rows"], row["close"], quotes) == ("complete", 3, 20.0, 3)
    conn = stockfetch.connect(s)
    first = dict(conn.execute("SELECT * FROM stock_quotes ORDER BY ts LIMIT 1").fetchone())
    conn.close()
    assert (first["bid"], first["ask"], first["bid_size"], first["ask_size"]) == (10.0, 10.1, 5, 7)


def test_a_day_with_no_minutes_is_empty_and_holds_no_quote():
    s = _settings()
    stockfetch.fetch_plan(s, FakeClient(empty={("TQQQ", DAY)}), _plan(DAY), log=quiet)
    row, quotes = _day(s, "TQQQ", DAY)
    assert (row["status"], quotes) == ("empty", 0)


def test_a_refused_day_is_recorded_with_its_reason_and_the_fetch_goes_on():
    s = _settings()
    out = stockfetch.fetch_plan(
        s, FakeClient(refuse={("TQQQ", DAY)}), _plan(DAY, symbols=("TQQQ", "SOXL")), log=quiet
    )
    assert (out["refused"], out["complete"]) == (1, 1)
    row, quotes = _day(s, "TQQQ", DAY)
    assert row["status"] == "refused" and row["reason"].startswith("no_data") and quotes == 0


def test_a_day_whose_close_has_not_posted_is_refused_no_close_and_holds_no_quote():
    s = _settings()
    stockfetch.fetch_plan(s, FakeClient(no_close={("TQQQ", DAY)}), _plan(DAY), log=quiet)
    row, quotes = _day(s, "TQQQ", DAY)
    assert row["status"] == "refused" and row["reason"].startswith("no_close") and quotes == 0


# --------------------------------------------------------------------------- resumable
def test_a_complete_day_is_skipped_unless_refetched_and_a_refetch_replaces_it():
    s = _settings()
    stockfetch.fetch_plan(s, FakeClient(), _plan(DAY), log=quiet)
    again = FakeClient()
    assert stockfetch.fetch_plan(s, again, _plan(DAY), log=quiet)["skipped"] == 1
    assert [c for c in again.calls if c[0] == "quotes"] == []
    stockfetch.fetch_plan(s, again, _plan(DAY), refetch=True, log=quiet)
    assert _day(s, "TQQQ", DAY)[1] == 3  # replaced, not doubled


def test_an_empty_or_refused_day_is_asked_again():
    s = _settings()
    stockfetch.fetch_plan(
        s, FakeClient(empty={("TQQQ", DAY)}, refuse={("TQQQ", NEXT)}), _plan(DAY, NEXT), log=quiet
    )
    again = FakeClient()
    stockfetch.fetch_plan(s, again, _plan(DAY, NEXT), log=quiet)
    assert [c[2] for c in again.calls if c[0] == "quotes"] == [DAY, NEXT]
    assert _day(s, "TQQQ", DAY)[0]["status"] == _day(s, "TQQQ", NEXT)[0]["status"] == "complete"


# --------------------------------------------------------------------------- trading days, half days
def test_the_plan_asks_trading_days_only_and_a_half_day_is_complete_whatever_its_rows():
    assert stockfetch.sessions("2026-11-25", "2026-11-30") == ["2026-11-25", HALF, "2026-11-30"]
    s = _settings()
    client = FakeClient(rows={("TQQQ", HALF): 1})
    plan = stockfetch.plan(["TQQQ"], "2026-11-25", "2026-11-30")
    stockfetch.fetch_plan(s, client, plan, log=quiet)
    assert [c[2] for c in client.calls if c[0] == "quotes"] == ["2026-11-25", HALF, "2026-11-30"]
    row, quotes = _day(s, "TQQQ", HALF)
    assert (row["status"], quotes) == ("complete", 1)


def test_the_closes_are_asked_once_per_symbol_over_the_planned_span():
    client = FakeClient()
    stockfetch.fetch_plan(_settings(), client, _plan(DAY, NEXT, symbols=("TQQQ", "SOXL")), log=quiet)
    closes = sorted(c for c in client.calls if c[0] == "closes")
    assert closes == [("closes", "SOXL", DAY, NEXT), ("closes", "TQQQ", DAY, NEXT)]


# --------------------------------------------------------------------------- the account's refusals
def test_a_lost_session_stops_the_pass():
    s = _settings()
    with pytest.raises(VendorRefusal):
        stockfetch.fetch_plan(s, FakeClient(fatal_at={("TQQQ", NEXT)}), _plan(DAY, NEXT), log=quiet)
    assert _day(s, "TQQQ", NEXT)[0] is None  # left unrecorded


def test_a_permission_refusal_before_any_day_is_written_stops_the_pass():
    s = _settings()
    with pytest.raises(VendorRefusal):
        stockfetch.fetch_plan(s, FakeClient(denied_at={("TQQQ", DAY)}), _plan(DAY, NEXT), log=quiet)
    assert _day(s, "TQQQ", DAY)[0] is None


def test_a_permission_refusal_after_a_written_day_is_that_days_refusal():
    s = _settings()
    out = stockfetch.fetch_plan(s, FakeClient(denied_at={("TQQQ", NEXT)}), _plan(DAY, NEXT), log=quiet)
    assert (out["complete"], out["refused"]) == (1, 1)
    assert _day(s, "TQQQ", NEXT)[0]["reason"].startswith("permission_denied")


def test_a_stop_starts_no_new_request():
    client = FakeClient()
    out = stockfetch.fetch_plan(_settings(), client, _plan(DAY), stop=lambda: True, log=quiet)
    assert out["stopped"] and [c for c in client.calls if c[0] == "quotes"] == []


def test_the_progress_ends_failed_on_a_lost_session_and_skips_the_held_days(progress_docs):
    s = _settings()
    stockfetch.fetch_plan(s, FakeClient(), _plan(DAY), log=quiet)
    with pytest.raises(VendorRefusal):
        stockfetch.fetch_plan(
            s, FakeClient(fatal_at={("SOXL", DAY)}), _plan(DAY, symbols=("TQQQ", "SOXL")), log=quiet
        )
    docs = progress_docs("backtest-fetch-stock-minutes")
    doc = max(docs, key=lambda d: d["phases"][0]["total"])
    (phase,) = doc["phases"]
    assert doc["state"] == "failed"
    assert (phase["name"], phase["unit"], phase["total"], phase["skipped"]) == ("days", "symbol-days", 2, 1)


# --------------------------------------------------------------------------- the verb
def _cli(monkeypatch, tmp_path, client=None):
    s = _settings(tmp_path)
    monkeypatch.setattr(settings, "load", lambda path=None: s)

    def built(_s, **_kw):
        if client is None:
            raise AssertionError("no client may be built")
        return client

    monkeypatch.setattr("cherrypick.backtest.vendor.client_for", built)
    return s


def test_the_verb_fetches_the_symbols_over_the_span(monkeypatch, tmp_path, capsys):
    client = FakeClient()
    _cli(monkeypatch, tmp_path, client)
    code = cli.main(["fetch-stock-minutes", "--symbols", "tqqq,SOXL", "--from", DAY, "--to", NEXT])
    assert code == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["complete"], report["planned"]) == (4, 4)


def test_the_verb_refuses_a_start_before_the_tiers_first_session(monkeypatch, tmp_path, capsys):
    assert stockfetch.HISTORY_FROM == "2021-01-04"
    _cli(monkeypatch, tmp_path)
    code = cli.main(["fetch-stock-minutes", "--symbols", "TQQQ", "--from", "2020-12-31", "--to", DAY])
    assert code == 2 and "2021-01-04" in capsys.readouterr().err


def test_the_verb_is_refused_while_the_config_is_disabled(monkeypatch, tmp_path, capsys):
    s = _cli(monkeypatch, tmp_path)
    s["enabled"] = False
    assert cli.main(["fetch-stock-minutes", "--symbols", "TQQQ", "--from", DAY, "--to", DAY]) == 2
    assert "disabled" in capsys.readouterr().err


def test_the_verb_reports_an_aborted_pass(monkeypatch, tmp_path, capsys):
    _cli(monkeypatch, tmp_path, FakeClient(fatal_at={("TQQQ", DAY)}))
    assert cli.main(["fetch-stock-minutes", "--symbols", "TQQQ", "--from", DAY, "--to", DAY]) == 1
    assert "aborted" in json.loads(capsys.readouterr().out)


def test_a_stop_by_in_the_past_makes_no_call(monkeypatch, tmp_path, capsys):
    client = FakeClient()
    _cli(monkeypatch, tmp_path, client)
    args = [
        "fetch-stock-minutes",
        "--symbols",
        "TQQQ",
        "--from",
        DAY,
        "--to",
        DAY,
        "--stop-by",
        "2000-01-01T00:00",
    ]
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out)["stopped"]
    assert [c for c in client.calls if c[0] == "quotes"] == []


# --------------------------------------------------------------------------- the status read
def test_the_status_read_counts_days_and_short_sessions_and_prints_no_price(monkeypatch, tmp_path, capsys):
    s = _cli(monkeypatch, tmp_path)
    assert cli.main(["stock-minutes-status"]) == 0
    assert json.loads(capsys.readouterr().out) == {"store": None}
    stockfetch.fetch_plan(s, FakeClient(refuse={("TQQQ", NEXT)}), _plan(DAY, NEXT, HALF), log=quiet)
    assert cli.main(["stock-minutes-status"]) == 0
    out = json.loads(capsys.readouterr().out)
    tqqq = out["symbols"]["TQQQ"]
    assert tqqq["days"] == {"complete": 2, "refused": 1}
    assert (tqqq["first_complete"], tqqq["last_complete"]) == (DAY, HALF)
    assert tqqq["short_full_sessions"] == 1  # DAY's three rows; the half day is not counted
    assert "close" not in json.dumps(out) and "20.0" not in json.dumps(out)


def test_the_status_read_answers_from_the_ledger_alone(monkeypatch, tmp_path, capsys):
    s = _cli(monkeypatch, tmp_path)
    stockfetch.fetch_plan(s, FakeClient(), _plan(DAY), log=quiet)
    conn = stockfetch.connect(s)
    conn.execute("DROP TABLE stock_quotes")
    conn.commit()
    conn.close()
    assert cli.main(["stock-minutes-status"]) == 0
    assert json.loads(capsys.readouterr().out)["symbols"]["TQQQ"]["days"] == {"complete": 1}


def test_the_store_is_declared_and_not_kept_current():
    (entry,) = [e for e in stores.STORES if e["file"] == "stock_minutes.db"]
    assert "fetch-stock-minutes" in entry["built_by"] and "stock_minutes.db" not in stores.REFRESHED
