"""MEIC's trade-analysis report: `cherrypick.meic.trade_report` over the paper and live ledgers."""

from __future__ import annotations

import json
import sqlite3

import pytest

from cherrypick.meic import analytics, db, trade_report

_DAYS = ("2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06")


def _insert(conn, i, **over):
    day = over.pop("trade_date", _DAYS[i % len(_DAYS)])
    row = {
        "trade_date": day,
        "entry_time": f"{day} 10:{(i * 7) % 60:02d}:00",
        "exit_time": f"{day} 16:00:00",
        "symbol": "XSP",
        "status": "expired",
        "arm": "bp-10k",
        "era": analytics.CURRENT_ERA,
        "put_credit": 0.3,
        "call_credit": 0.3,
        "net_credit": 0.6,
        "wing_width": 5,
        "put_delta_at_entry": -0.08,
        "call_delta_at_entry": 0.11,
        "gex_positive_at_entry": 1,
        "iv_pct_at_entry": 0.4321,
        "put_settle_value": 0.0,
        "call_settle_value": 0.0,
        "pnl": 60.0,
        "fees": 4.0,
        "quantity": 1,
        "ic_order_id": f"IC-{i}",
        "created_at": "x",
        "updated_at": "x",
    }
    row.update(over)
    conn.execute(
        f"INSERT INTO ic_trades ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values())
    )


def _ledger(tmp_path, monkeypatch, name, rows):
    path = str(tmp_path / name)
    monkeypatch.setattr(db, "_DB_PATH", path)
    db.cmd_init_db(None)
    conn = sqlite3.connect(path)
    for i, over in enumerate(rows):
        _insert(conn, i, **over)
    conn.commit()
    conn.close()
    return path


def _ro(path):
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


_VIX = {"2026-10-30": 16.0, "2026-11-02": 19.0, "2026-11-03": 27.0, "2026-11-04": 40.0, "2026-11-05": 15.0}


@pytest.fixture
def paper(tmp_path, monkeypatch):
    rows = [
        {"arm": "bp-10k"},
        {"arm": "bp-25k", "pnl": -120.0, "status": "stopped", "put_stop_cost": 1.5},
        {"arm": "control"},
        {"arm": "advised:x"},
        {"arm": "control"},
    ]
    return _ledger(tmp_path, monkeypatch, "paper_trades.db", rows)


@pytest.fixture
def live(tmp_path, monkeypatch):
    rows = [
        {"arm": "live", "live_arm": "bp-10k"},
        {"arm": "live", "live_arm": "bp-10k", "symbol": "SPX"},
        {"arm": "live", "live_arm": "pm-200", "symbol": "SPX"},
    ]
    return _ledger(tmp_path, monkeypatch, "meic_trades.db", rows)


def test_paper_and_live_are_separate_files(paper, live, tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("MEIC_DATA_DIR", str(home))
    assert trade_report.main(["--db", paper, "--write"]) == 0
    assert trade_report.main(["--db", live, "--live", "--write"]) == 0
    p = json.loads((home / trade_report.PAPER_FILE).read_text(encoding="utf-8"))
    lv = json.loads((home / trade_report.LIVE_FILE).read_text(encoding="utf-8"))
    assert p["mode"] == "paper" and lv["mode"] == "live"
    assert {s["scope"]["mode"] for s in p["scopes"]} == {"paper"}
    assert {s["scope"]["mode"] for s in lv["scopes"]} == {"live"}
    paper_ids = {h["label"] for s in p["scopes"] for h in s["history"]}
    assert paper_ids and all("SPX" not in label for label in paper_ids)


def test_paper_pooled_scope_leaves_out_set_apart(paper):
    doc = trade_report.build(_ro(paper), live=False, vix=_VIX)
    pooled = doc["scopes"][0]
    assert pooled["scope"]["name"] == trade_report.POOLED
    assert pooled["footnote"]["trades"] == 2
    assert pooled["scope"]["set_apart"] == ["advised:x", "control"]
    names = [s["scope"]["name"] for s in doc["scopes"][1:]]
    assert names == ["advised:x", "bp-10k", "bp-25k", "control"]


def test_live_has_no_pooled_scope(live):
    doc = trade_report.build(_ro(live), live=True, vix=_VIX)
    names = [s["scope"]["name"] for s in doc["scopes"]]
    assert names == ["bp-10k · SPX", "bp-10k · XSP", "pm-200 · SPX"]
    assert all(s["footnote"]["trades"] == 1 for s in doc["scopes"])


def test_live_scope_is_the_registry_arm(live):
    doc = trade_report.build(_ro(live), live=True, vix=_VIX)
    assert "live" not in {s["scope"]["arm"] for s in doc["scopes"]}
    conn = _ro(live)
    assert {r[0] for r in conn.execute("SELECT arm FROM ic_trades")} == {"live"}


def test_meic_features_from_ledger_rows(paper):
    conn = _ro(paper)
    conn.row_factory = sqlite3.Row
    recs = {r["position_id"]: r for r in trade_report.records(conn, _VIX)}
    f0 = recs["IC-0"]["features"]
    assert f0 == {
        "entry_slot": "10:00",
        "vix_band": "low",  # 2026-11-02 reads the 10-30 close, 16.0
        "net_credit": 60.0,
        "wing_width": 5,
        "credit_over_width": 0.12,
        "side_stopped": "none",
        "ending": "expired_otm",
        "short_delta": 0.11,
        "gex_sign": "positive",
        "iv_pct": 0.4321,
    }
    f1 = recs["IC-1"]["features"]
    assert (f1["vix_band"], f1["side_stopped"], f1["ending"], f1["entry_slot"]) == (
        "elevated",
        "put",
        "stopped",
        "10:00",
    )
    assert recs["IC-3"]["features"]["vix_band"] == "crisis"  # 11-05 reads 11-04's 40.0
    assert trade_report.features({"trade_date": "2026-11-02"}, None)["vix_band"] == "no prior close"
    assert trade_report.features({"trade_date": "2026-11-02"}, None)["iv_pct"] is None


def test_iv_percentile_band_is_in_the_spec():
    band = next(b for b in trade_report.SPEC["bands"] if b["feature"] == "iv_pct")
    assert band["edges"] == [0.25, 0.5, 0.75, 0.9]


def test_set_apart_matches_review():
    facts = pytest.importorskip("cherrypick.review.facts")
    for arm in (
        "control",
        "Control",
        "advised:x",
        "advised:",
        "bp-10k",
        "unassigned",
        "controlled",
        "x-advised:",
    ):
        assert trade_report.set_apart_group(arm) == facts.meic_set_apart_group(arm), arm


def test_both_writes_paper_and_skips_a_missing_live_ledger(paper, tmp_path, monkeypatch):
    """The nightly job's own argv on a paper-only install: paper written, live skipped, exit 0."""
    from pathlib import Path

    from cherrypick.meic import paths

    home = tmp_path / "home2"
    monkeypatch.setenv("MEIC_DATA_DIR", str(home))
    monkeypatch.setattr(paths, "paper_db_path", lambda: Path(paper))
    monkeypatch.setattr(paths, "live_db_path", lambda: home / "absent" / "meic_trades.db")
    assert trade_report.main(["--write", "--both"]) == 0
    assert (home / trade_report.PAPER_FILE).exists()
    assert not (home / trade_report.LIVE_FILE).exists()


def test_live_reads_the_current_era_and_its_own_fill_text(live):
    conn = sqlite3.connect(live)
    _insert(conn, 9, arm="live", live_arm="bp-10k", era="sample")
    conn.commit()
    conn.close()
    doc = trade_report.build(_ro(live), live=True, vix=_VIX)
    assert sum(s["footnote"]["trades"] for s in doc["scopes"]) == 3
    assert all(s["fill_and_cost"] == trade_report.FILL_AND_COST["live"] for s in doc["scopes"])


def test_live_close_with_no_recorded_arm_reads_as_such(live):
    conn = sqlite3.connect(live)
    _insert(conn, 9, arm="live", live_arm=None)
    conn.commit()
    conn.close()
    names = [s["scope"]["name"] for s in trade_report.build(_ro(live), live=True, vix=_VIX)["scopes"]]
    assert f"{trade_report.NO_ARM} · XSP" in names
    assert not [n for n in names if n.startswith("live ")]
