"""The VIX minute series: written in the recorder's own form so `core.regime` reads a vendor session as
it reads a recorded one; resumable; never an empty series; one session's failure is that session's."""

from __future__ import annotations

from datetime import datetime

import pytest
from cherrypick.core import regime
from cherrypick.core.clock import ET
from test_fetch import DAY, _rows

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
