"""The broker status check: asks tastytrade's status page only when an outage is suspected."""

from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone

import pytest
from cherrypick.core.broker import statuspage

from cherrypick.orchestrator import brokerstatus, watchdog

T0 = datetime(2026, 12, 28, 7, 0, tzinfo=timezone.utc)
CFG = {"streamer": {"enabled": True}}
UP = {
    "status": {"description": "All Systems Operational"},
    "components": [{"name": "Quotes", "status": "operational"}],
    "incidents": [],
}


def page(
    update="The platform has been brought for maintenance.  We apologize.", uid="u1", status="investigating"
):
    """The page as it read on 2026-12-28, cut to the fields used."""
    return {
        "status": {"description": "Major System Outage", "indicator": "critical"},
        "components": [
            {"name": "Options", "status": "full_outage"},
            {"name": "Quotes", "status": "full_outage"},
        ],
        "incidents": [
            {
                "id": "i1",
                "name": "tastytrade is down for maintenance",
                "status": status,
                "created_at": "2026-12-27T23:26:24Z",
                "incident_updates": [{"id": uid, "body": update, "created_at": "2026-12-27T23:26:24Z"}],
            }
        ],
    }


class Site:
    """Stands in for urlopen: serves `doc` (or raises it) and counts the requests."""

    def __init__(self, doc):
        self.doc, self.requests = doc, []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        if isinstance(self.doc, Exception):
            raise self.doc
        return io.BytesIO(json.dumps(self.doc).encode())


@pytest.fixture
def box(tmp_path, monkeypatch):
    """A temp home: state files under it, no live ledger."""
    (tmp_path / "state").mkdir()
    (tmp_path / "data").mkdir()
    monkeypatch.setattr(brokerstatus.cfgmod, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(brokerstatus.cfgmod, "state_file", lambda name: tmp_path / "state" / name)
    monkeypatch.setattr(brokerstatus.core_home, "data_dir", lambda: tmp_path / "data")
    return tmp_path


def suspect(box, on=True):
    doc = {"streamer": {"status": "WARN"}} if on else {}
    (box / "state" / "watchdog_state.json").write_text(json.dumps(doc), encoding="utf-8")


def go(site, notifier, minutes=0, cfg=CFG):
    out = brokerstatus.run(cfg, opener=site, now=T0 + timedelta(minutes=minutes), notifier=notifier)
    return out if "skipped" in out else out["brokers"]["tastytrade"]


def test_no_request_is_made_while_nothing_is_suspected(box, fake_notifier):
    site = Site(page())
    assert go(site, fake_notifier)["asked"] is False
    assert site.requests == [] and fake_notifier.sent == []


def test_a_streamer_alert_asks_the_page_and_the_outage_is_announced_once(box, fake_notifier):
    suspect(box)
    site = Site(page())
    go(site, fake_notifier)
    go(site, fake_notifier, 6)
    assert len(site.requests) == 2
    (sent,) = fake_notifier.sent
    assert (sent["level"], sent["title"]) == ("WARN", "tastytrade reports an outage")
    assert "since 12-27 18:26 ET affecting Options, Quotes" in sent["message"]
    assert "streamer is alerting" in sent["message"]


def test_the_page_is_asked_at_most_every_poll_minutes(box, fake_notifier):
    suspect(box)
    site = Site(page())
    for minute in range(5):
        go(site, fake_notifier, minute)
    assert len(site.requests) == 1
    go(site, fake_notifier, 5)
    assert len(site.requests) == 2


def test_an_announced_outage_is_followed_to_its_end_after_our_own_alert_clears(box, fake_notifier):
    suspect(box)
    site = Site(page())
    go(site, fake_notifier)
    suspect(box, on=False)
    site.doc = page(update="Back shortly.", uid="u2")
    go(site, fake_notifier, 5)
    site.doc = UP
    go(site, fake_notifier, 10)
    go(site, fake_notifier, 15)
    assert [s["title"] for s in fake_notifier.sent] == [
        "tastytrade reports an outage",
        "tastytrade outage: update",
        "tastytrade's status page is clear",
    ]
    assert len(site.requests) == 3, "nothing suspected and nothing open: no fourth request"


@pytest.mark.parametrize("answer", [OSError("no route"), {"unexpected": True}, []])
def test_a_page_that_cannot_be_read_never_reads_as_all_clear(box, fake_notifier, answer):
    suspect(box)
    site = Site(page())
    go(site, fake_notifier)
    site.doc = answer
    out = go(site, fake_notifier, 5)
    assert out["error"] and len(fake_notifier.sent) == 1
    state = json.loads((box / "state" / "broker_status.json").read_text(encoding="utf-8"))["tastytrade"]
    assert state["outage"] and state["checked_at"] == T0.isoformat()


def test_an_undelivered_announcement_is_tried_again(box):
    class Dead:
        tries = 0

        def notify(self, *a):
            self.tries += 1
            return {"log": {"ok": True}, "discord": {"ok": False, "error": "HTTP 500"}}

    suspect(box)
    dead = Dead()
    go(Site(page()), dead)
    go(Site(page()), dead, 5)
    assert dead.tries == 2


def test_a_live_ledger_counts_only_while_its_errors_are_recent(box, fake_notifier):
    folder = box / "data" / "ladder"
    folder.mkdir()

    def record(age):
        at = (T0 - timedelta(minutes=age)).isoformat()
        doc = {"failing_since": "2026-12-27T23:30:00+00:00", "last_error_at": at}
        (folder / "live_broker_health.json").write_text(json.dumps(doc), encoding="utf-8")

    record(age=600)
    assert go(Site(UP), fake_notifier)["suspected"] == [], "a loop that stopped is not an outage"
    record(age=1)
    assert go(Site(UP), fake_notifier)["suspected"] == ["ladder live cannot reach the broker"]


def test_a_named_logins_ledger_is_read_too(box, fake_notifier):
    folder = box / "data" / "meic" / "margin"
    folder.mkdir(parents=True)
    doc = {"failing_since": T0.isoformat(), "last_error_at": T0.isoformat()}
    (folder / "live_broker_health.json").write_text(json.dumps(doc), encoding="utf-8")
    assert go(Site(UP), fake_notifier)["suspected"] == ["meic.margin live cannot reach the broker"]


def test_the_request_says_nothing_about_the_suite(box, fake_notifier):
    suspect(box)
    site = Site(UP)
    go(site, fake_notifier)
    (req,) = site.requests
    assert req.full_url == statuspage.PAGES["tastytrade"] and req.data is None
    assert "cherrypick" not in str(req.header_items()).lower()


def test_each_configured_broker_is_judged_on_its_own_evidence(box, fake_notifier):
    """A failing Alpaca account asks Alpaca's page alone, and only when it is configured."""
    folder = box / "data" / "meic" / "alpaca"
    folder.mkdir(parents=True)
    doc = {"broker": "alpaca", "failing_since": T0.isoformat(), "last_error_at": T0.isoformat()}
    (folder / "live_broker_health.json").write_text(json.dumps(doc), encoding="utf-8")
    site = Site(page())
    assert go(site, fake_notifier)["suspected"] == [] and site.requests == []
    cfg = {**CFG, "broker_status": {"brokers": ["tastytrade", "alpaca"]}}
    out = brokerstatus.run(cfg, opener=site, now=T0, notifier=fake_notifier)["brokers"]
    assert [r.full_url for r in site.requests] == [statuspage.PAGES["alpaca"]]
    assert out["tastytrade"]["asked"] is False
    assert [s["title"] for s in fake_notifier.sent] == ["alpaca reports an outage"]
    finding = watchdog.Finding("meic.alpaca.live_broker", "CRITICAL", "t", "m.")
    streamer = watchdog.Finding("streamer", "WARN", "t", "m.")
    watchdog._add_broker_status(cfg, [finding, streamer], T0)
    assert "alpaca's status page reports" in finding.message and streamer.message == "m."


def test_a_broker_can_bring_its_own_page_and_one_without_is_named():
    own = {"name": "Other", "url": "https://status.example.com/api/v2/summary.json"}
    cfg = {"broker_status": {"brokers": ["tastytrade", own, "nobody", {"name": "x", "url": "http://x"}]}}
    known, bad = brokerstatus.pages(cfg)
    assert known == {"tastytrade": statuspage.PAGES["tastytrade"], "other": own["url"]}
    assert bad == ["nobody", "x"]
    assert list(brokerstatus.pages({})[0]) == ["tastytrade"]


def test_a_resolved_incident_with_everything_up_is_no_outage():
    assert statuspage.parse({**page(status="resolved"), "components": UP["components"]}) is None
    assert statuspage.parse(UP) is None


def test_the_pages_words_go_out_as_one_short_plain_line():
    out = statuspage.parse(page(update="@everyone\nlook " + "x" * 900))
    assert "@" not in out["update"] and "\n" not in out["update"] and len(out["update"]) <= 240


def test_it_can_be_switched_off(box, fake_notifier):
    suspect(box)
    site = Site(page())
    assert "skipped" in go(site, fake_notifier, cfg={**CFG, "broker_status": {"enabled": False}})
    assert site.requests == []


def _annotated(box, state, key, status="WARN", now=T0):
    (box / "state" / "broker_status.json").write_text(json.dumps({"tastytrade": state}), encoding="utf-8")
    finding = watchdog.Finding(key, status, "t", "m.")
    watchdog._add_broker_status(CFG, [finding], now)
    return finding.message


def test_the_watchdog_quotes_the_last_reading_in_its_broker_alerts(box):
    out = {"checked_at": T0.isoformat(), "outage": statuspage.parse(page())}
    for key in ("streamer", "streamer.reconnects", "ladder.live_broker"):
        assert "status page reports" in _annotated(box, out, key), key
    assert _annotated(box, out, "meic.fresh") == "m."
    assert _annotated(box, out, "streamer", status="OK") == "m."
    assert _annotated(box, out, "streamer", now=T0 + timedelta(minutes=31)) == "m.", "too old to quote"


def test_a_clear_page_is_said_only_where_no_broker_call_succeeds(box):
    clear = {"checked_at": T0.isoformat(), "outage": None}
    assert "suspect the login or the network" in _annotated(box, clear, "meic.live_broker")
    assert _annotated(box, clear, "streamer") == "m."


def test_the_watchdog_module_never_asks_the_page_itself():
    src = open(watchdog.__file__, encoding="utf-8").read()
    assert "_brokerstatus.run" not in src and "statuspage" not in src
