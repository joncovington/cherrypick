"""The read-side CLI's verbs: each listed in the module docstring, and `arm-settings` prints JSON."""

import hashlib
import json
from datetime import datetime
from pathlib import Path

import pytest
from cherrypick.core.clock import ET

from cherrypick.ladder import cli

EXAMPLE = Path(__file__).resolve().parents[1] / "config.example.json"


def test_every_verb_is_listed_in_the_module_docstring():
    """Matched as the first token of a listed line, so a verb that is a prefix of another fails."""
    lines = cli.__doc__.splitlines()
    listed = {line.split()[0] for line in lines if line.startswith("    ") and line.strip()}
    for verb in cli.build_parser()._subparsers._group_actions[0].choices:  # noqa: SLF001
        assert verb in listed, f"{verb!r} is not listed in cli.py's docstring (found: {sorted(listed)})"


def test_arm_settings_prints_each_arm_of_the_config_it_is_given(capsys, tmp_path):
    config = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    config["arms"] = {"only-here": {"entry": "once", "target": "fixed"}}
    path = tmp_path / "ladder.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    assert cli.main(["--config", str(path), "arm-settings"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] is True and doc["module"] == "ladder"
    assert [a["name"] for a in doc["arms"]] == ["only-here"]


def test_summary_live_says_when_there_is_no_live_ledger(tmp_path, capsys):
    from cherrypick.ladder import cli, db

    db.connect(str(tmp_path / "paper_trades.db")).close()
    code = cli.main(
        [
            "--db",
            str(tmp_path / "paper_trades.db"),
            "summary",
            "--live",
            "--live-db",
            str(tmp_path / "none.db"),
        ]
    )
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["ok"] is False and "no live ledger" in out["error"]


def test_summary_live_reads_the_live_ledger_with_papers_marks(tmp_path, capsys):
    from cherrypick.ladder import cli, db, live_db

    db.connect(str(tmp_path / "paper_trades.db")).close()
    live_db.connect(str(tmp_path / "live_trades.db")).close()
    cfg = tmp_path / "ladder.json"
    cfg.write_text(json.dumps({"live": {"arm": "session"}}))
    code = cli.main(
        [
            "--config",
            str(cfg),
            "--db",
            str(tmp_path / "paper_trades.db"),
            "summary",
            "--live",
            "--live-db",
            str(tmp_path / "live_trades.db"),
        ]
    )
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["ok"] is True and out["mode"] == "live"
    assert out["arms"] == {} and out["marks"] == {} and out["open_lots"] == []
    assert out["live_arm"] == "session"


def test_equity_live_reads_the_live_ledger_marked_from_paper_and_refuses_without_one(tmp_path, capsys):
    from cherrypick.ladder import cli, db, live_db

    paper = str(tmp_path / "paper_trades.db")
    db.connect(paper).close()
    code = cli.main(["--db", paper, "equity", "--live", "--live-db", str(tmp_path / "none.db")])
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["ok"] is False and "no live ledger" in out["error"]
    live_db.connect(str(tmp_path / "live_trades.db")).close()
    code = cli.main(["--db", paper, "equity", "--live", "--live-db", str(tmp_path / "live_trades.db")])
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["ok"] is True and out["mode"] == "live" and out["arms"] == {}


# ------------------------------------------------------------------- summary off-session: the overnight bid

TUE = "2026-11-24"
NIGHT = datetime(2026, 11, 24, 23, 40, tzinfo=ET)  # after the loop's 20:00 session end
NOON = datetime(2026, 11, 24, 12, 0, tzinfo=ET)


def _ledgers(tmp_path, cache):
    """A paper ledger with a recorded SOXL bid and one open paper lot; a live ledger with one held lot;
    a config naming the test cache. Returns (cfg, paper, live)."""
    from cherrypick.ladder import db, live_db

    paper, live = str(tmp_path / "paper_trades.db"), str(tmp_path / "live_trades.db")
    rows = (
        "INSERT INTO ladder_positions (position_id, arm, symbol, entry_rule, target_rule, quantity, "
        "buy_level, buy_price, buy_session, buy_time, status, entry_value, last_bid, last_mark_time) "
        "VALUES (?, 'session', 'SOXL', 'session', 'fixed', 7, 33.03, 33.03, ?, ?, 'open', -231.21, ?, ?)"
    )
    p = db.connect(paper)
    p.execute(rows, ("session:SOXL:1", TUE, f"{TUE}T10:00:00-05:00", 33.19, f"{TUE}T19:59:00-05:00"))
    p.execute(
        "INSERT INTO ladder_snapshots (ts, trade_date, symbol, kind, status, bid, ask) "
        "VALUES (?, ?, 'SOXL', 'tick', 'ok', 33.19, 33.21)",
        (f"{TUE}T19:59:00-05:00", TUE),
    )
    p.commit()
    p.close()
    lv = live_db.connect(live)
    lv.execute(rows, ("session:SOXL:1", TUE, f"{TUE}T10:00:00-05:00", None, None))
    lv.commit()
    lv.close()
    cfg = tmp_path / "ladder.json"
    cfg.write_text(json.dumps({"source": {"stream_cache_db": cache.path}, "live": {"arm": "session"}}))
    return str(cfg), paper, live


def _summary(capsys, cfg, paper, live, *, mode_live):
    argv = ["--config", cfg, "--db", paper, "summary"] + (["--live", "--live-db", live] if mode_live else [])
    assert cli.main(argv) == 0
    return json.loads(capsys.readouterr().out)


@pytest.mark.parametrize("mode_live", [True, False])
def test_summary_off_session_marks_at_the_overnight_bid(tmp_path, cache, capsys, monkeypatch, mode_live):
    cfg, paper, live = _ledgers(tmp_path, cache)
    cache.quote("SOXL", 34.02, 34.06, age=5)
    monkeypatch.setattr(cli, "now_et", lambda: NIGHT)
    out = _summary(capsys, cfg, paper, live, mode_live=mode_live)
    (lot,) = out["open_lots"]
    assert lot["source"] == "overnight" and lot["bid"] == 34.02
    assert datetime.fromisoformat(lot["at"]) > datetime.fromisoformat(f"{TUE}T19:59:00-05:00")
    assert lot["value_at_bid"] == round(7 * 34.02, 2)
    assert out["marks"]["SOXL"]["source"] == "overnight"
    assert out["arms"]["session"]["unrealised_at_bid"] == lot["change_at_bid"]
    # In session the same quote changes nothing.
    monkeypatch.setattr(cli, "now_et", lambda: NOON)
    out = _summary(capsys, cfg, paper, live, mode_live=mode_live)
    assert out["open_lots"][0]["source"] == "session" and out["open_lots"][0]["bid"] == 33.19


def _digest(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


@pytest.mark.parametrize("bad", ["no-cache", "no-row", "zero-bid", "crossed", "no-ask", "stale"])
@pytest.mark.parametrize("mode_live", [True, False])
def test_a_bad_overnight_quote_falls_back_to_the_recorded_bid_and_writes_nothing(
    tmp_path, cache, capsys, monkeypatch, bad, mode_live
):
    cfg, paper, live = _ledgers(tmp_path, cache)
    quote = {
        "no-row": None,
        "zero-bid": (0.0, 34.06, 5),
        "crossed": (34.10, 34.02, 5),
        "no-ask": (34.02, 0.0, 5),
        "stale": (34.02, 34.06, 901),
    }.get(bad)
    if bad == "no-cache":
        cache.conn.close()
        Path(cache.path).unlink()
    elif quote is not None:
        cache.quote("SOXL", quote[0], quote[1], age=quote[2])
    if bad != "no-cache":
        cache.conn.close()
    files = [paper, live] + ([cache.path] if bad != "no-cache" else [])
    before = {f: _digest(f) for f in files}
    monkeypatch.setattr(cli, "now_et", lambda: NIGHT)
    out = _summary(capsys, cfg, paper, live, mode_live=mode_live)
    (lot,) = out["open_lots"]
    assert lot["source"] == "session" and lot["bid"] == 33.19 and lot["at"] == f"{TUE}T19:59:00-05:00"
    assert {f: _digest(f) for f in files} == before
