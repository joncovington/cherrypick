"""The VIX minute series: written in the recorder's own form so `core.regime` reads a vendor session as
it reads a recorded one; resumable; never an empty series; one session's failure is that session's."""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pytest
from cherrypick.core import regime
from cherrypick.core.clock import ET
from test_fetch import DAY, _rows
from test_fetch import _ts as _ts_at

from cherrypick.backtest import fetch, settings, store, vixfetch


def _ts(hhmm: str) -> float:
    return datetime.fromisoformat(f"{DAY}T{hhmm}").replace(tzinfo=ET).timestamp()


def _store(tmp_path, days=(DAY,)):
    s = settings.resolve({"store": {"dir": str(tmp_path / "vendor")}})
    conn = store.connect(s, "SPX")
    for day in days:
        built = fetch.build_session(
            _rows(day),
            {(r, k): 100 for k in range(5000, 7000, 5) for r in ("CALL", "PUT")},
            day=day,
            each_side=20,
        )
        fetch.write_session(conn, built, symbol="SPX", day=day, vendor="fake", root="SPXW", cadence=15)
    conn.commit()
    conn.close()
    return s


class FakeVix:
    def __init__(self, minutes=None, expirations=("2026-10-21", "2026-11-18"), fail=False):
        self.minutes = minutes if minutes is not None else [(_ts("09:30"), 16.0), (_ts("09:31"), 16.2)]
        self._expirations = list(expirations)
        self.fail = fail
        self.calls = []

    def expirations(self, root):
        assert root == "VIX"
        return self._expirations

    def vix_minutes(self, day, expiration):
        self.calls.append((day, expiration))
        if self.fail:
            raise RuntimeError("vendor said no")
        return self.minutes


def test_a_session_gets_the_recorders_form_and_core_reads_it(tmp_path):
    s = _store(tmp_path)
    client = FakeVix()
    out = vixfetch.fetch_vix(s, client, "SPX", DAY, DAY, log=lambda _m: None)
    assert out["written"] == {DAY: 2} and client.calls == [(DAY, "2026-10-21")]  # the nearest expiry after
    block = regime.markets_at([_ts("09:31") + 20], history_db=store.db_path(s, "SPX"))[0]
    assert block["status"] == "measured"
    assert block["readings"]["vix"] == {"value": 16.2, "symbol": "VIX", "usable": True, "reason": None}


def test_it_resumes_and_replaces_only_when_asked(tmp_path):
    s = _store(tmp_path)
    vixfetch.fetch_vix(s, FakeVix(), "SPX", DAY, DAY, log=lambda _m: None)
    again = FakeVix(minutes=[(_ts("09:30"), 30.0)])
    assert vixfetch.fetch_vix(s, again, "SPX", DAY, DAY, log=lambda _m: None)["sessions"] == 0
    assert again.calls == []
    out = vixfetch.fetch_vix(s, again, "SPX", DAY, DAY, refetch=True, log=lambda _m: None)
    assert out["written"] == {DAY: 1}
    block = regime.markets_at([_ts("09:30")], history_db=store.db_path(s, "SPX"))[0]
    assert block["readings"]["vix"]["value"] == 30.0


def test_a_thin_nearest_expiry_falls_through_to_the_next(tmp_path):
    """The vendor holds nothing for some weeklies (2022-12-01); every expiry reports the same index."""
    s = _store(tmp_path)

    class ThinWeekly(FakeVix):
        def vix_minutes(self, day, expiration):
            self.calls.append((day, expiration))
            if expiration == "2026-10-21":
                raise RuntimeError("no_data: No data found")
            return self.minutes

    client = ThinWeekly()
    out = vixfetch.fetch_vix(s, client, "SPX", DAY, DAY, log=lambda _m: None)
    assert out["written"] == {DAY: 2} and out["refused"] == {}
    assert client.calls == [(DAY, "2026-10-21"), (DAY, "2026-11-18")]


def test_a_refused_expiry_listing_is_reported_not_raised(tmp_path):
    """The listing is the first vendor call; a refusal there is every session's, and the fetch report
    still comes back (before, it raised past `fetch`'s report with the SPX sessions already written)."""
    s = _store(tmp_path)

    class NoListing(FakeVix):
        def expirations(self, root):
            raise RuntimeError("permission denied")

    out = vixfetch.fetch_vix(s, NoListing(), "SPX", DAY, DAY, log=lambda _m: None)
    assert out["written"] == {} and "permission denied" in out["aborted"]
    assert list(out["refused"]) == [DAY]
    assert "aborted" in vixfetch.shortfall(out)


def test_fetch_vix_exits_non_zero_when_a_session_is_left_without_a_series(tmp_path, monkeypatch, capsys):
    from cherrypick.backtest import __main__ as cli
    from cherrypick.backtest import vendor

    s = _store(tmp_path)
    s = {**s, "enabled": True}
    monkeypatch.setattr(cli.settings, "load", lambda _path=None: s)
    argv = ["fetch-vix", "--from", DAY, "--to", DAY]
    monkeypatch.setattr(vendor, "client_for", lambda _s: FakeVix(minutes=[]))
    assert cli.main(argv) == 1
    assert "1 session(s) came back empty" in capsys.readouterr().err
    monkeypatch.setattr(vendor, "client_for", lambda _s: FakeVix(fail=True))
    assert cli.main(argv) == 1
    assert "1 session(s) refused" in capsys.readouterr().err
    monkeypatch.setattr(vendor, "client_for", lambda _s: FakeVix())
    assert cli.main(argv) == 0
    assert vixfetch.shortfall({"sessions": 0, "written": {}, "empty": [], "refused": {}}) is None


@pytest.mark.parametrize("reason", ["not_on_tier", "unauthenticated"])
def test_an_account_refusal_stops_the_pass_at_the_first_request(tmp_path, reason):
    """`not_on_tier` is the account's, not the session's: on the Value tier every VIX request was
    refused, three expiries a session, every session since 2020, each night. The first one stops it."""
    from cherrypick.backtest.vendor import VendorRefusal

    earlier = "2026-10-15"
    s = _store(tmp_path, days=(earlier, DAY))

    class Value(FakeVix):
        def vix_minutes(self, day, expiration):
            self.calls.append((day, expiration))
            raise VendorRefusal(reason, "the account's refusal")

    client = Value()
    out = vixfetch.fetch_vix(s, client, "SPX", earlier, DAY, log=lambda _m: None)
    assert client.calls == [(earlier, "2026-10-21")]
    assert out["written"] == {} and reason in out["aborted"]
    assert sorted(out["refused"]) == [earlier, DAY]
    assert "aborted" in vixfetch.shortfall(out)


@pytest.mark.parametrize("reason", ["not_on_tier", "unauthenticated"])
def test_after_a_written_session_only_a_fatal_refusal_stops_the_pass(tmp_path, reason):
    """Once a session is written the tier serves VIX, so a later `not_on_tier` is that session's own
    gap: recorded and passed over. A lost login still stops the pass, the written session kept."""
    from cherrypick.backtest.vendor import VendorRefusal

    first, second = "2026-10-14", "2026-10-15"
    s = _store(tmp_path, days=(first, second, DAY))

    class LaterRefused(FakeVix):
        def vix_minutes(self, day, expiration):
            self.calls.append((day, expiration))
            if day == first:
                return self.minutes
            raise VendorRefusal(reason, "refused")

    client = LaterRefused()
    out = vixfetch.fetch_vix(s, client, "SPX", first, DAY, log=lambda _m: None)
    assert out["written"] == {first: 2}
    assert sorted(out["refused"]) == [second, DAY]
    if reason == "unauthenticated":
        assert "unauthenticated" in out["aborted"]
        assert client.calls == [(first, "2026-10-21"), (second, "2026-10-21")]
    else:
        assert "aborted" not in out
        assert [d for d, _e in client.calls] == [first, second, second, DAY, DAY]


def test_an_empty_or_failed_session_writes_nothing(tmp_path):
    s = _store(tmp_path)
    assert vixfetch.fetch_vix(s, FakeVix(minutes=[]), "SPX", DAY, DAY, log=lambda _m: None)["empty"] == [DAY]
    failed = vixfetch.fetch_vix(s, FakeVix(fail=True), "SPX", DAY, DAY, log=lambda _m: None)
    assert DAY in failed["refused"] and "vendor said no" in failed["refused"][DAY]
    late = vixfetch.fetch_vix(s, FakeVix(expirations=("2026-09-16",)), "SPX", DAY, DAY, log=lambda _m: None)
    assert late["refused"] == {DAY: "no_vix_expiry_after_session"}
    assert regime.markets_at([_ts("09:31")], history_db=store.db_path(s, "SPX"))[0]["status"] != "measured"


def test_the_fetch_verb_s_bar_stays_open_until_the_vix_pass_is_done(tmp_path, monkeypatch):
    """The queue's meter reads one file for the fetch verb: the sessions, then their VIX series. The
    bar reads done only after the VIX pass, and while it runs the file says so."""
    import json

    from test_fetch import FakeClient, _settings

    target = tmp_path / "q7.json"
    monkeypatch.setenv("CHERRYPICK_PROGRESS_FILE", str(target))
    seen = []

    class Both(FakeClient):
        def expirations(self, root):
            return ["2026-10-21"] if root == "VIX" else super().expirations(root)

        def vix_minutes(self, day, expiration):
            seen.append(json.loads(target.read_text(encoding="utf-8")))
            return [(_ts("09:30"), 16.0)]

    report = fetch.fetch_with_vix(_settings(), Both({DAY: _rows(DAY)}), "SPX", DAY, DAY, log=lambda _m: None)
    assert report["fetched"] == 1 and report["vix"]["written"] == {DAY: 1}
    (during,) = seen
    assert during["state"] == "running", "the bar must not read done while the VIX pass runs"
    steps, vix = during["phases"]
    assert (steps["name"], steps["done"], steps["total"], steps["current"]) == ("steps", 1, 2, "vix")
    assert (vix["name"], vix["total"]) == ("vix", 1)
    after = json.loads(target.read_text(encoding="utf-8"))
    assert after["state"] == "done"
    assert [(p["name"], p["done"], p["total"]) for p in after["phases"]] == [("steps", 2, 2)]


def test_the_fetch_verb_s_file_shows_the_sessions_step_while_it_runs_counting_what_is_held(
    tmp_path, monkeypatch
):
    """The nightly fetch's file, read while the sessions are being pulled: the outer step still at the
    first of two, and the `sessions` phase over the whole span with the held ones counted done."""
    import json

    from test_fetch import FakeClient, _settings

    held = "2026-10-15"
    s = _settings()
    fetch.fetch(s, FakeClient({held: _rows(held)}), "SPX", held, held, log=lambda _m: None)
    target = tmp_path / "q8.json"
    monkeypatch.setenv("CHERRYPICK_PROGRESS_FILE", str(target))
    seen = []

    class Watching(FakeClient):
        def greeks(self, root, day, **kw):
            seen.append(json.loads(target.read_text(encoding="utf-8")))
            return super().greeks(root, day, **kw)

    client = Watching({held: _rows(held), DAY: _rows(DAY)})
    fetch.fetch_with_vix(s, client, "SPX", held, DAY, log=lambda _m: None)
    (during,) = seen
    assert during["state"] == "running"
    steps, sessions = during["phases"]
    assert (steps["name"], steps["done"], steps["total"], steps["current"]) == ("steps", 0, 2, "sessions")
    assert (sessions["name"], sessions["done"], sessions["total"]) == ("sessions", 1, 2)
    assert sessions["by"] == {"SPX": {"done": 1, "total": 2}}


def test_the_fetch_verb_s_file_ends_failed_when_the_vix_pass_leaves_a_session_without_a_series(
    tmp_path, monkeypatch
):
    import json

    from test_fetch import FakeClient, _settings

    target = tmp_path / "q9.json"
    monkeypatch.setenv("CHERRYPICK_PROGRESS_FILE", str(target))

    class Refusing(FakeClient):
        def expirations(self, root):
            return ["2026-10-21"] if root == "VIX" else super().expirations(root)

        def vix_minutes(self, day, expiration):
            raise RuntimeError("vendor said no")

    client = Refusing({DAY: _rows(DAY)})
    report = fetch.fetch_with_vix(_settings(), client, "SPX", DAY, DAY, log=lambda _m: None)
    assert vixfetch.shortfall(report["vix"])
    assert json.loads(target.read_text(encoding="utf-8"))["state"] == "failed"


def _vix_phase(rep):
    return next(p for p in rep.doc["phases"] if p["name"] == "vix")


def test_a_session_counts_once_it_is_done_not_when_it_starts(tmp_path):
    from cherrypick.core import progress

    s = _store(tmp_path)
    rep = progress.Reporter("a-vix-run")
    seen = []

    class Watching(FakeVix):
        def vix_minutes(self, day, expiration):
            seen.append(_vix_phase(rep)["done"])
            return super().vix_minutes(day, expiration)

    vixfetch.fetch_vix(s, Watching(), "SPX", DAY, DAY, log=lambda _m: None, progress=rep)
    assert seen == [0], "the session is not counted while its request is out"
    assert _vix_phase(rep)["done"] == _vix_phase(rep)["total"] == 1


def test_a_refused_session_is_counted_and_a_run_without_a_reporter_finishes_its_own_file(tmp_path):
    import json

    from cherrypick.core import progress

    s = _store(tmp_path)
    out = vixfetch.fetch_vix(s, FakeVix(fail=True), "SPX", DAY, DAY, log=lambda _m: None)
    assert list(out["refused"]) == [DAY]
    [file] = list(progress.progress_dir().glob(f"{vixfetch.JOB}-*.json"))
    doc = json.loads(file.read_text(encoding="utf-8"))
    assert doc["state"] == "failed", "a refused session leaves a shortfall, as the verb's exit code says"
    vix = next(p for p in doc["phases"] if p["name"] == "vix")
    assert (vix["done"], vix["total"]) == (1, 1) and list(vix["by"]) == ["SPX"]


def _own_file(progress):
    import json

    [file] = list(progress.progress_dir().glob(f"{vixfetch.JOB}-*.json"))
    return json.loads(file.read_text(encoding="utf-8"))


def test_a_resumed_run_counts_the_sessions_it_already_holds_as_skipped(tmp_path):
    from cherrypick.core import progress

    s = _store(tmp_path)
    vixfetch.fetch_vix(
        s, FakeVix(), "SPX", DAY, DAY, log=lambda _m: None, progress=progress.Reporter("first")
    )
    rep = progress.Reporter("again")
    again = FakeVix()
    vixfetch.fetch_vix(s, again, "SPX", DAY, DAY, log=lambda _m: None, progress=rep)
    vix = _vix_phase(rep)
    assert again.calls == [] and (vix["done"], vix["total"]) == (1, 1), "held sessions are done, not absent"


def test_a_standalone_run_that_leaves_a_session_without_a_series_is_not_done(tmp_path):
    from cherrypick.core import progress

    class NoListing(FakeVix):
        def expirations(self, root):
            raise RuntimeError("permission denied")

    vixfetch.fetch_vix(_store(tmp_path), NoListing(), "spx", DAY, DAY, log=lambda _m: None)
    doc = _own_file(progress)
    assert doc["state"] == "failed"
    assert [p["name"] for p in doc["phases"]] == ["vix"] and list(doc["phases"][0]["by"]) == ["SPX"]


# --- The recorder's own VIX: what the live loop read, copied where the vendor leaves a session without one.

EARLIER = "2026-10-15"
VIX_COLS = "trade_date, ts, reading, symbol, value, basis_ts, usable, reason"


def _at(day: str, minute: int) -> float:
    """09:30 ET on `day` plus `minute` minutes."""
    return _ts_at(day, 9, 30) + 60 * minute


def _recorder(days=(DAY,), *, minutes=390, value=17.0, table=True):
    """The gex recorder's file under the test home, holding `minutes` usable VIX minutes from the open
    for each of `days`, one unusable row, and a vix9d reading the copy must leave behind."""
    path = regime.default_history_db()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    if table:
        for ddl in store.RECORDER_DDL:
            conn.execute(ddl)
        for day in days:
            rows = [
                (day, _at(day, m), "vix", "VIX", value + m / 1000, _at(day, m), 1, None)
                for m in range(minutes)
            ]
            rows.append((day, _at(day, 0) + 5, "vix", "VIX", None, None, 0, "stale"))
            rows.append((day, _at(day, 0), "vix9d", "VIX9D", 15.0, _at(day, 0), 1, None))
            conn.executemany(f"INSERT INTO market_regime_history ({VIX_COLS}) VALUES (?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()
    return path


def _rows_of(path, day: str, reading: str = "vix") -> list[tuple]:
    conn = sqlite3.connect(path)
    try:
        return conn.execute(
            f"SELECT {VIX_COLS} FROM market_regime_history WHERE trade_date = ? AND reading = ? "
            "ORDER BY ts, usable",
            (day, reading),
        ).fetchall()
    finally:
        conn.close()


class OnValue(FakeVix):
    """The Value tier: every VIX request refused for the account."""

    def vix_minutes(self, day, expiration):
        self.calls.append((day, expiration))
        from cherrypick.backtest.vendor import VendorRefusal

        raise VendorRefusal("not_on_tier", "this tier's quotes carry no underlying price")


def test_a_session_the_vendor_refuses_is_copied_from_the_recorder_as_it_stands(tmp_path):
    s = _store(tmp_path)
    rec = _recorder()
    out = vixfetch.fetch_vix(s, OnValue(), "SPX", DAY, DAY, log=lambda _m: None)
    held = _rows_of(store.db_path(s, "SPX"), DAY)
    assert held == _rows_of(rec, DAY) and len(held) == 391, "every column, the unusable row too"
    assert _rows_of(store.db_path(s, "SPX"), DAY, "vix9d") == []
    assert out["recorded"] == {DAY: 391} and out["written"] == {}
    assert out["refused"] == {} and out["empty"] == []
    assert vixfetch.shortfall(out) is None, "a pass the recorder completes is a success"
    block = regime.markets_at([_at(DAY, 61) + 20], history_db=store.db_path(s, "SPX"))[0]
    assert block["status"] == "measured" and block["readings"]["vix"]["value"] == pytest.approx(17.061)


def test_the_vendor_still_stops_at_its_first_tier_refusal_when_the_recorder_fills_the_rest(tmp_path):
    s = _store(tmp_path, days=(EARLIER, DAY))
    _recorder(days=(EARLIER, DAY))
    client = OnValue()
    out = vixfetch.fetch_vix(s, client, "SPX", EARLIER, DAY, log=lambda _m: None)
    assert client.calls == [(EARLIER, "2026-10-21")]
    assert "not_on_tier" in out["aborted"]
    assert sorted(out["recorded"]) == [EARLIER, DAY] and out["refused"] == {}
    assert vixfetch.shortfall(out) is None


def test_the_vendor_goes_first_and_the_recorder_fills_only_what_it_left(tmp_path):
    """On a tier that serves VIX the vendor's series stands; the recorder fills only a session it
    refused."""
    s = _store(tmp_path, days=(EARLIER, DAY))
    _recorder(days=(EARLIER, DAY), value=30.0)

    class OneRefused(FakeVix):
        def vix_minutes(self, day, expiration):
            self.calls.append((day, expiration))
            if day == EARLIER:
                raise RuntimeError("no_data: No data found")
            return self.minutes

    out = vixfetch.fetch_vix(s, OneRefused(), "SPX", EARLIER, DAY, log=lambda _m: None)
    assert out["written"] == {DAY: 2} and out["recorded"] == {EARLIER: 391}
    assert {v for _d, _t, _r, _s, v, *_ in _rows_of(store.db_path(s, "SPX"), DAY)} == {16.0, 16.2}


def test_a_session_already_holding_vix_is_never_replaced_by_the_recorder(tmp_path):
    s = _store(tmp_path)
    vixfetch.fetch_vix(s, FakeVix(), "SPX", DAY, DAY, log=lambda _m: None)
    before = _rows_of(store.db_path(s, "SPX"), DAY)
    _recorder(value=40.0)
    again = vixfetch.fetch_vix(s, OnValue(), "SPX", DAY, DAY, log=lambda _m: None)
    assert again["recorded"] == {}
    refetched = vixfetch.fetch_vix(s, OnValue(), "SPX", DAY, DAY, refetch=True, log=lambda _m: None)
    assert refetched["recorded"] == {}, "a refetch the vendor refuses never lets the recorder overwrite"
    assert _rows_of(store.db_path(s, "SPX"), DAY) == before


def test_a_thin_recorded_session_is_not_copied(tmp_path):
    """A session is copied only when its usable VIX minutes cover RECORDED_MIN_COVERAGE of the session:
    a thinner one stays without VIX, so the readers keep their fallback for it."""
    s = _store(tmp_path, days=(EARLIER, DAY))
    _recorder(days=(EARLIER,), minutes=312)  # 80% of 390
    _recorder(days=(DAY,), minutes=311)
    out = vixfetch.fetch_vix(s, OnValue(), "SPX", EARLIER, DAY, log=lambda _m: None)
    assert list(out["recorded"]) == [EARLIER]
    assert list(out["refused"]) == [DAY] and _rows_of(store.db_path(s, "SPX"), DAY) == []
    assert "1 session(s)" in vixfetch.shortfall(out) and "not_on_tier" in vixfetch.shortfall(out)


def test_an_early_close_session_is_measured_against_its_own_length(tmp_path):
    early = "2026-11-27"  # the day after Thanksgiving closes at 13:00: 210 minutes
    s = _store(tmp_path, days=(early,))
    _recorder(days=(early,), minutes=200)
    out = vixfetch.fetch_vix(s, OnValue(), "SPX", early, early, log=lambda _m: None)
    assert list(out["recorded"]) == [early]


@pytest.mark.parametrize("table", [False, True])
def test_without_a_recorder_the_pass_is_as_it_was_and_creates_nothing(tmp_path, table):
    s = _store(tmp_path)
    path = regime.default_history_db()
    if table:
        _recorder(table=False)  # the file, without the table
    out = vixfetch.fetch_vix(s, OnValue(), "SPX", DAY, DAY, log=lambda _m: None)
    assert out["recorded"] == {} and list(out["refused"]) == [DAY]
    assert path.exists() is table


def test_the_recorder_is_only_ever_read(tmp_path):
    s = _store(tmp_path)
    rec = _recorder()
    before = rec.read_bytes()
    vixfetch.fetch_vix(s, OnValue(), "SPX", DAY, DAY, log=lambda _m: None)
    assert rec.read_bytes() == before


def test_each_session_counts_once_whoever_fills_it(tmp_path):
    from cherrypick.core import progress

    s = _store(tmp_path, days=("2026-10-14", EARLIER, DAY))
    _recorder(days=(EARLIER,))
    rep = progress.Reporter("vix-once")
    vixfetch.fetch_vix(s, OnValue(), "SPX", "2026-10-14", DAY, log=lambda _m: None, progress=rep)
    vix = _vix_phase(rep)
    assert (vix["done"], vix["total"]) == (3, 3)
    again = progress.Reporter("vix-again")
    vixfetch.fetch_vix(
        s, None, "SPX", "2026-10-14", DAY, recorded_only=True, log=lambda _m: None, progress=again
    )
    vix = _vix_phase(again)
    assert (vix["done"], vix["total"]) == (3, 3)


def test_fetch_vix_recorded_only_copies_without_a_vendor_login(tmp_path, monkeypatch, capsys):
    import json

    from cherrypick.backtest import __main__ as cli
    from cherrypick.backtest import vendor

    s = {**_store(tmp_path, days=(EARLIER, DAY)), "enabled": True}
    _recorder(days=(DAY,))
    monkeypatch.setattr(cli.settings, "load", lambda _path=None: s)

    def no_login(_s):
        raise AssertionError("--recorded-only must not log in")

    monkeypatch.setattr(vendor, "client_for", no_login)
    assert cli.main(["fetch-vix", "--recorded-only", "--from", EARLIER, "--to", DAY]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["recorded"] == {DAY: 391} and report["not_recorded"] == [EARLIER]
    assert report["refused"] == {}
    assert cli.main(["fetch-vix", "--recorded-only", "--refetch", "--from", DAY, "--to", DAY]) == 2
    assert "--refetch" in capsys.readouterr().err
    monkeypatch.setattr(cli.settings, "load", lambda _path=None: {**s, "enabled": False})
    assert cli.main(["fetch-vix", "--recorded-only", "--from", DAY, "--to", DAY]) == 2


def test_coverage_counts_only_usable_minutes_inside_regular_hours(tmp_path):
    """200 usable minutes inside the session, 200 usable rows after the close and 150 unusable rows
    inside it: 200 of 390 counts, so the session is not copied."""
    s = _store(tmp_path)
    rec = _recorder(minutes=200)
    conn = sqlite3.connect(rec)
    conn.executemany(
        f"INSERT INTO market_regime_history ({VIX_COLS}) VALUES (?,?,?,?,?,?,?,?)",
        [(DAY, _at(DAY, m), "vix", "VIX", 17.0, _at(DAY, m), 1, None) for m in range(400, 600)]
        + [(DAY, _at(DAY, m), "vix", "VIX", None, None, 0, "stale") for m in range(200, 350)],
    )
    conn.commit()
    conn.close()
    out = vixfetch.fetch_vix(s, OnValue(), "SPX", DAY, DAY, log=lambda _m: None)
    assert out["recorded"] == {} and list(out["refused"]) == [DAY]


def test_a_session_the_vendor_returns_empty_is_filled_from_the_recorder(tmp_path):
    s = _store(tmp_path)
    _recorder()
    out = vixfetch.fetch_vix(s, FakeVix(minutes=[]), "SPX", DAY, DAY, log=lambda _m: None)
    assert out["recorded"] == {DAY: 391} and out["empty"] == []
    assert vixfetch.shortfall(out) is None


def test_the_recorder_is_opened_read_only(tmp_path):
    _recorder()
    conn = vixfetch._recorder()
    try:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            conn.execute("DELETE FROM market_regime_history")
    finally:
        conn.close()
