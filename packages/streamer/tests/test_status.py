"""Lifecycle tests that need no broker: symbol/path resolution and the --status / --stop contract.

They exercise the daemon's status shape (a single merged object with the keys the orchestrator watchdog
reads) and the not-running paths, against a temp $CHERRYPICK_HOME so nothing touches a real cache.
"""

import json

import pytest

from cherrypick.streamer import config as _config
from cherrypick.streamer import daemon as _daemon


@pytest.fixture()
def home(tmp_path, monkeypatch):
    """Point the whole cherrypick tree at a tmp dir so cache/log/pid paths resolve under it."""
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path))
    return tmp_path


def test_symbols_precedence():
    assert _config.symbols({}) == ["SPX"]
    assert _config.symbols({"symbols": ["spx", " xsp "]}) == ["SPX", "XSP"]
    assert _config.symbols({"symbols": ["SPX"]}, cli_override=["qqq"]) == ["QQQ"]


def test_cache_path_default_and_override(home):
    default = _config.cache_path({})
    assert default == home / "data" / "marketdata" / "stream_cache.db"
    override = _config.cache_path({"source": {"stream_cache_db": str(home / "elsewhere.db")}})
    assert override == home / "elsewhere.db"


def test_pid_colocated_with_cache(home):
    assert _config.pid_path({}) == _config.cache_path({}).parent / "streamer.pid"


def test_status_no_cache_reports_not_running(home):
    st = _daemon.status({})
    assert st["running"] is False
    assert st["pid"] is None
    assert st["oldest_event_age_s"] is None
    assert st["stale_age_s"] is None
    # Not running -> not flagged stale (a stopped daemon isn't a silent stall).
    assert st["stale_warning"] is False


def test_status_empty_cache_reports_not_running(home):
    """An initialized-but-empty cache (schema present, no events) still reports not-running/no-age —
    proves status() reads the cache without a live daemon and the merge keeps a single JSON object
    (util.first_json needs exactly one top-level object on stdout — a plain json.loads handles
    nested dict VALUES like symbol_health/chain_fetch_errors fine; the old, stricter "every value is
    flat" assertion here was incidental, not load-bearing)."""
    from cherrypick.core import streamcache

    cache = _config.cache_path({})
    cache.parent.mkdir(parents=True, exist_ok=True)
    conn = streamcache.connect(cache)  # creates the DDL
    conn.close()

    st = _daemon.status({})
    assert st["running"] is False
    assert st["oldest_event_age_s"] is None
    assert st["symbol_health"] == {}
    assert st["chain_fetch_errors"] == {}
    assert json.loads(json.dumps(st)) == st  # still exactly one JSON-serializable object


def test_status_tracks_underlying_spot_freshness_separately(home):
    """The 2026-07-22 stall: underlying spot froze while option quotes streamed on, so the global
    'freshest anything' age stayed fresh and masked the dead spot feed. status() must report the
    subscribed underlyings' spot age separately so the watchdog can catch it."""
    import time as _time

    from cherrypick.core import streamcache

    cache = _config.cache_path({})
    cache.parent.mkdir(parents=True, exist_ok=True)
    conn = streamcache.connect(cache)
    now = _time.time()
    # SPX (a default-seeded underlying) frozen an hour ago; an option quote 5s ago keeps global fresh.
    conn.execute(
        "INSERT INTO stream_trades(symbol, last, change, volume, updated_at) VALUES (?,?,?,?,?)",
        ("SPX", 7517.0, 0.0, 0.0, now - 3600),
    )
    conn.execute(
        "INSERT INTO stream_quotes(symbol, bid, ask, mid, bid_size, ask_size, updated_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (".SPXW260722C7500", 1.0, 1.2, 1.1, 1, 1, now - 5),
    )
    conn.commit()
    conn.close()

    st = _daemon.status({})
    assert st["oldest_event_age_s"] < 60, "global age is kept fresh by the option quote"
    assert st["underlyings_stale_age_s"] >= 3500, "underlying spot age reflects the frozen SPX feed"


def test_status_flags_individually_dead_underlyings_in_rth(home, monkeypatch):
    """The 2026-08-17..21 fault: ONE underlying's trade subscription died mid-flight while others
    kept every aggregate age fresh (TQQQ dead four sessions behind a live SPX). status() must name
    the individually-dead symbols so the watchdog can restart on a fault no aggregate can see."""
    import time as _time

    from cherrypick.core import streamcache

    cache = _config.cache_path({})
    cache.parent.mkdir(parents=True, exist_ok=True)
    conn = streamcache.connect(cache)
    now = _time.time()
    rows = [
        ("SPX", 7517.0, now - 5),  # ticking fine, keeps every aggregate fresh
        ("TQQQ", 92.0, now - 3600),  # dead an hour -- far past the 900s limit
    ]
    for sym, last, ts in rows:
        conn.execute(
            "INSERT INTO stream_trades(symbol, last, change, volume, updated_at) VALUES (?,?,?,?,?)",
            (sym, last, 0.0, 0.0, ts),
        )
    conn.commit()
    conn.close()

    monkeypatch.setattr(_daemon, "_in_rth_clock", lambda now_utc: True)
    # UPRO is in the union but has NO row at all: that is the recycle-on-union-growth path's case,
    # and flagging it here would loop the watchdog's restart against a symbol a restart can't fix.
    st = _daemon.status({"symbols": ["SPX", "TQQQ", "UPRO"]})
    assert set(st["dead_underlyings"]) == {"TQQQ"}
    assert st["dead_underlyings"]["TQQQ"] >= 3500
    assert st["underlyings_stale_age_s"] < 60, "the aggregate stays fresh -- exactly why this field exists"


def test_status_dead_underlyings_empty_outside_rth(home, monkeypatch):
    """Outside regular hours a quiet underlying is legitimate (the SPX index is frozen overnight by
    design), so the field must go silent rather than teach the watchdog to restart all night."""
    import time as _time

    from cherrypick.core import streamcache

    cache = _config.cache_path({})
    cache.parent.mkdir(parents=True, exist_ok=True)
    conn = streamcache.connect(cache)
    conn.execute(
        "INSERT INTO stream_trades(symbol, last, change, volume, updated_at) VALUES (?,?,?,?,?)",
        ("SPX", 7517.0, 0.0, 0.0, _time.time() - 7200),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(_daemon, "_in_rth_clock", lambda now_utc: False)
    st = _daemon.status({})
    assert st["dead_underlyings"] == {}


def test_status_surfaces_chain_fetch_errors(home):
    """A symbol whose chain fetch is currently failing (stream_symbol_health.chain_fetch_error set)
    must show up in chain_fetch_errors even while every other symbol's aggregate ages look healthy
    — this is the per-symbol signal the 2026-07-31 XSP incident needed and didn't have."""
    from cherrypick.core import streamcache

    cache = _config.cache_path({})
    cache.parent.mkdir(parents=True, exist_ok=True)
    conn = streamcache.connect(cache)
    streamcache.upsert_symbol_health(conn, "XSP", chain_fetch_error="Couldn't parse response: <html>")
    streamcache.upsert_symbol_health(
        conn, "QQQ", chain_loaded_at="2026-07-31T12:00:00+00:00", chain_fetch_error=None
    )
    conn.close()

    st = _daemon.status({})
    assert st["chain_fetch_errors"] == {"XSP": "Couldn't parse response: <html>"}
    assert st["symbol_health"]["QQQ"]["chain_fetch_error"] is None
    assert st["symbol_health"]["XSP"]["chain_fetch_error"] == "Couldn't parse response: <html>"


def test_status_echoes_extra_expirations_and_their_health_rows(home):
    """The registry's extra-expiration requests surface in --status two ways: the union itself
    (what is currently being asked for) and the per-date `SYMBOL@date` symbol_health rows (how the
    serving is going), so a calendars-shaped module's missing chain is diagnosable from one JSON."""
    from cherrypick.core import streamcache

    from cherrypick.streamer import registry as _registry

    _registry.write_request("calendars", ["SPX"], expirations={"SPX": ["2099-01-15"]})
    cache = _config.cache_path({})
    cache.parent.mkdir(parents=True, exist_ok=True)
    conn = streamcache.connect(cache)
    streamcache.upsert_symbol_health(conn, "SPX@2099-01-15", chain_fetch_error="expiration not listed")
    conn.close()

    st = _daemon.status({})
    assert st["extra_expirations"] == {"SPX": ["2099-01-15"]}
    assert st["chain_fetch_errors"]["SPX@2099-01-15"] == "expiration not listed"
    assert json.loads(json.dumps(st)) == st  # still exactly one JSON-serializable object


def test_stop_when_not_running(home):
    result = _daemon.stop({})
    assert result == {"ok": False, "error": "Streamer not running"}


@pytest.fixture()
def fake_keyring(monkeypatch):
    """Back cherrypick.core.auth's keyring with an in-memory dict so credential tests never touch the
    real OS keyring (the dev box has real suite creds — reading them would make assertions flaky)."""
    import keyring

    store: dict = {}
    monkeypatch.setattr(keyring, "get_password", lambda service, key: store.get((service, key)))
    monkeypatch.setattr(
        keyring, "set_password", lambda service, key, value: store.__setitem__((service, key), value)
    )
    return store


def test_secrets_status_and_set(fake_keyring):
    from cherrypick.streamer import credentials as _credentials

    assert _credentials.status() == {"client_secret": False, "refresh_token": False}
    written = _credentials.set_secrets(prompt_fn=lambda p: "value-for-" + p)
    assert written == ["client_secret", "refresh_token"]
    assert _credentials.status() == {"client_secret": True, "refresh_token": True}
    # Stored under the shared service + production: prefix, so MEIC/earnings/gex read the same entry.
    # Asserted on the KEY the prompt named rather than the whole prompt string: the wording is
    # cherrypick.core.auth's now, shared with flies' onboarding tool, and a test that pins operator
    # copy fails on an improvement to it.
    stored = fake_keyring[("meicagent", "production:client_secret")]
    assert stored.startswith("value-for-client_secret")


def test_secrets_set_empty_input_skips(fake_keyring):
    from cherrypick.streamer import credentials as _credentials

    assert _credentials.set_secrets(prompt_fn=lambda p: "") == []
    assert _credentials.status() == {"client_secret": False, "refresh_token": False}


def test_status_names_a_base_window_whose_chain_is_dated_before_the_session(home, monkeypatch):
    """2026-09-10: the base SPX window served the 9th's chain all session and nothing said so. The
    per-symbol health row now carries the loaded chain's expiration, and status() lists every BASE
    window (not the SYMBOL@date extra windows, which are dated by construction) whose chain is
    dated before the ET session date."""
    from cherrypick.core import streamcache

    cache = _config.cache_path({})
    cache.parent.mkdir(parents=True, exist_ok=True)
    conn = streamcache.connect(cache)
    streamcache.upsert_symbol_health(
        conn, "SPX", chain_loaded_at="x", chain_fetch_error=None, chain_expiration="2026-09-09"
    )
    streamcache.upsert_symbol_health(
        conn, "XSP", chain_loaded_at="x", chain_fetch_error=None, chain_expiration="2026-09-10"
    )
    streamcache.upsert_symbol_health(
        conn, "SPX@2026-09-11", chain_loaded_at="x", chain_fetch_error=None, chain_expiration="2026-09-11"
    )
    conn.close()

    monkeypatch.setattr(_daemon, "_session_date", lambda: "2026-09-10")
    st = _daemon.status({"symbols": ["SPX", "XSP"]})
    assert st["stale_chains"] == {"SPX": "2026-09-09"}
    assert st["symbol_health"]["SPX"]["chain_expiration"] == "2026-09-09"


def test_status_ignores_a_stale_chain_for_a_symbol_the_union_no_longer_serves(home, monkeypatch):
    """2026-10-13: pmcc stopped requesting TQQQ, so nothing reloaded its chain and its health row
    kept the 10-12 expiration it last loaded. The 09:00 ET pass read that orphan as a base window
    serving yesterday's chain and restarted a healthy streamer. A symbol outside the union is not
    being served, so its old row can't be a stall; one still in the union with an old chain is."""
    from cherrypick.core import streamcache

    cache = _config.cache_path({})
    cache.parent.mkdir(parents=True, exist_ok=True)
    conn = streamcache.connect(cache)
    streamcache.upsert_symbol_health(
        conn, "TQQQ", chain_loaded_at="x", chain_fetch_error=None, chain_expiration="2026-10-12"
    )
    streamcache.upsert_symbol_health(
        conn, "SPX", chain_loaded_at="x", chain_fetch_error=None, chain_expiration="2026-10-12"
    )
    conn.close()

    monkeypatch.setattr(_daemon, "_session_date", lambda: "2026-10-13")
    st = _daemon.status({"symbols": ["SPX"]})
    assert st["stale_chains"] == {"SPX": "2026-10-12"}
    assert st["symbol_health"]["TQQQ"]["chain_expiration"] == "2026-10-12"


def test_status_reads_a_cache_the_producer_has_not_migrated_yet(home):
    """status() opens the cache read-only and must not depend on the producer's additive migration
    having run: the watchdog reads status BEFORE it auto-starts the streamer at 09:00 ET, so a
    reader that crashed on a pre-migration cache would skip that start. Simulated by dropping the
    2026-09-12 column from a fresh cache."""
    from cherrypick.core import streamcache

    cache = _config.cache_path({})
    cache.parent.mkdir(parents=True, exist_ok=True)
    conn = streamcache.connect(cache)
    streamcache.upsert_symbol_health(conn, "SPX", chain_loaded_at="x", chain_fetch_error=None)
    conn.execute("ALTER TABLE stream_symbol_health DROP COLUMN chain_expiration")
    conn.commit()
    conn.close()

    st = _daemon.status({"symbols": ["SPX"]})
    assert st["symbol_health"]["SPX"]["chain_expiration"] is None
    assert st["stale_chains"] == {}


def test_status_reports_each_underlyings_quote_age(home):
    """Overnight only the quote moves: a Trade print stays the regular close while SOXL's bid/ask
    follow the overnight venue, and a reconnect's snapshot refreshes `stream_trades.updated_at`
    without a new price. The watchdog's overnight silence check reads these quote ages, so each
    served underlying with a quote row must carry its own; one without a row is simply absent."""
    import time as _time

    from cherrypick.core import streamcache

    cache = _config.cache_path({})
    cache.parent.mkdir(parents=True, exist_ok=True)
    conn = streamcache.connect(cache)
    now = _time.time()
    for sym, ts in (("SOXL", now - 5), ("TQQQ", now - 1800), ("NOTSERVED", now - 1)):
        conn.execute(
            "INSERT INTO stream_quotes(symbol, bid, ask, mid, updated_at) VALUES (?,?,?,?,?)",
            (sym, 1.0, 1.1, 1.05, ts),
        )
    conn.commit()
    conn.close()

    st = _daemon.status({"symbols": ["SOXL", "TQQQ", "UPRO"]})
    ages = st["underlying_quote_ages_s"]
    assert set(ages) == {"SOXL", "TQQQ"}
    assert ages["SOXL"] < 60 and ages["TQQQ"] >= 1700


def test_status_quote_ages_empty_without_a_cache(home):
    assert _daemon.status({})["underlying_quote_ages_s"] == {}


def test_status_carries_the_failed_connection_record(home):
    from cherrypick.core import streamcache

    conn = streamcache.connect(_config.cache_path({}))
    streamcache.upsert_status(
        conn,
        consecutive_failures=6,
        failing_since="2026-12-23T14:00:00+00:00",
        last_error_class="outage",
        last_error="Couldn't parse response: <HTML>",
    )
    conn.close()
    st = _daemon.status({})
    assert st["consecutive_failures"] == 6
    assert st["failing_since"] == "2026-12-23T14:00:00+00:00"
    assert st["last_error_class"] == "outage"
    assert st["last_error"].startswith("Couldn't parse")
