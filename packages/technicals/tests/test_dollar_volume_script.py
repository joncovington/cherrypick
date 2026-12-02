"""The dollar-volume fetch (scripts/fetch_dollar_volume.py): what it asks the feed for, and the file.

The extended-hours flag is the whole correctness of the figure: the regular-hours candle (the SDK's
default) carries a median 0.40 of the consolidated volume, which halved the security list's
rank-1-or-2 set when it slipped through on 2026-10-19.

Here, not in the orchestrator's tests, because the script imports `cherrypick.technicals`, which
only this package's CI job installs. The SDK is never imported: the fake streamer is passed in.
"""

from __future__ import annotations

import asyncio
import importlib.util
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "fetch_dollar_volume.py"


def _module():
    spec = importlib.util.spec_from_file_location("fetch_dollar_volume", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fdv = _module()


def _ms(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp() * 1000)


class FakeStreamer:
    calls: list[dict] = []

    def __init__(self, session):
        self.events = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def subscribe_candle(self, symbols, **kwargs):
        FakeStreamer.calls.append({"symbols": list(symbols), **kwargs})
        for sym in symbols:
            self.events += [
                SimpleNamespace(
                    event_symbol=f"{sym}{{=d}}", event_flags=0, time=_ms("2026-10-15"), close=10, volume=5
                ),
                SimpleNamespace(
                    event_symbol=f"{sym}{{=d}}", event_flags=0, time=_ms("2026-10-16"), close=10, volume=7
                ),
                SimpleNamespace(
                    event_symbol=f"{sym}{{=d}}", event_flags=0x0A, time=0, close=None, volume=None
                ),
            ]

    async def get_event(self, _kind):
        if not self.events:
            await asyncio.sleep(3600)
        return self.events.pop(0)


FAKE_SDK = (FakeStreamer, object)


def test_the_fetch_asks_for_extended_hours_and_reads_the_broker_spelling():
    FakeStreamer.calls = []
    bars, ended = asyncio.run(fdv.fetch_batch(None, ["BRK.B", "AAPL"], datetime.now(UTC), FAKE_SDK))
    (call,) = FakeStreamer.calls
    assert call["extended_trading_hours"] is True and call["interval"] == "1d"
    assert call["symbols"] == ["BRK/B", "AAPL"]
    assert ended == {"BRK.B", "AAPL"}
    assert bars["BRK.B"] == [("2026-10-15", 10.0, 5.0), ("2026-10-16", 10.0, 7.0)]


def test_batches_stay_under_the_feeds_candle_subscription_limit():
    FakeStreamer.calls = []
    names = [f"S{i:03d}" for i in range(250)]
    asyncio.run(fdv.fetch(None, names, datetime.now(UTC), FAKE_SDK))
    assert [len(c["symbols"]) for c in FakeStreamer.calls] == [100, 100, 50]


def test_the_file_reaches_the_previous_session_and_skips_names_with_nothing():
    bars = {"A": [("2026-10-16", 10.0, 5.0), ("2026-10-19", 10.0, 1e9)], "EMPTY": []}
    doc = fdv.build_doc(bars, {"A", "EMPTY"}, today="2026-10-19")
    assert doc["through"] == "2026-10-16" and doc["requested"] == 2
    assert doc["names"] == {"A": {"median": 50, "sessions": 1}}


def test_a_broker_outage_ends_stderr_with_the_reason_and_writes_no_file(monkeypatch, capsys, tmp_path):
    # A scheduled run's stdout is discarded and its failure notice quotes stderr's last line: on
    # 2026-12-01 the notice said only "exit 1" while every batch had been refused.
    import contextlib

    class Store:
        def __init__(self, _service):
            pass

        def missing_secrets(self):
            return []

    class Sessions:
        def __init__(self, _store):
            pass

        def get_session(self):
            return None

    async def refused(_session, names, _start, rep=None):
        return {}, set(), [f"{names[0]}..{names[-1]}: WebSocketUpgradeError: <Response [502 Bad Gateway]>"]

    monkeypatch.setattr(fdv, "CredentialStore", Store)
    monkeypatch.setattr(fdv, "SessionManager", Sessions)
    monkeypatch.setattr(fdv, "wanted_names", lambda today: ["AAPL", "MSFT"])
    monkeypatch.setattr(fdv, "fetch", refused)
    monkeypatch.setattr(fdv.progress, "Reporter", lambda *_a, **_k: contextlib.nullcontext(None))
    monkeypatch.setattr(fdv.paths, "dollar_volume_dir", lambda: tmp_path)
    assert fdv.main([]) == 1
    last = capsys.readouterr().err.strip().splitlines()[-1]
    assert last.startswith("dollar volume: coverage 0% under")
    assert "1 batch(es) failed" in last and "502 Bad Gateway" in last
    assert list(tmp_path.iterdir()) == []
