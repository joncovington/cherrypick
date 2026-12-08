"""The read-side CLI's verbs: each listed in the module docstring, and `arm-settings` prints JSON."""

import json
from pathlib import Path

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
