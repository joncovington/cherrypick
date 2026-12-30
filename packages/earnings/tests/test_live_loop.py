"""The live loop's commands: arm on a typed YES, disarm, and a status that asks no broker."""

import ast
import json
from datetime import datetime
from pathlib import Path

import pytest
from cherrypick.core import home, live
from cherrypick.core.clock import ET
from test_live_gates import ACCOUNT, EXAMPLE, config

from cherrypick.earnings import credentials, live_db, live_gates, live_loop, live_tick

SRC = Path(live_loop.__file__).parent
NOW = datetime(2027, 1, 14, 15, 0, tzinfo=ET)
TODAY = "2027-01-14"
TRADING = ("broker", "execution", "tastytrade", "earnings.tt", "auth", "session", "subprocess")
JOB = {"task_name": "x"}


@pytest.fixture(autouse=True)
def world(tmp_path, monkeypatch):
    """A throwaway home, a fixed clock, a running supervisor and no real keyring."""
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(live, "supervisor_heartbeat_fresh", lambda max_age_seconds=90: True)
    monkeypatch.setattr(credentials, "live_account", lambda: ACCOUNT)
    monkeypatch.setattr(live_loop, "now_et", lambda: NOW)
    suite()


def suite(enabled=True, job=JOB):
    home.home().mkdir(parents=True, exist_ok=True)
    module = {"enabled": enabled, **({"live": job} if job else {})}
    home.config_path().write_text(json.dumps({"modules": {"earnings": module}}), encoding="utf-8")


def run(capsys, tmp_path, *argv, cfg=None):
    path = tmp_path / "earnings.json"
    path.write_text(json.dumps(cfg or config()), encoding="utf-8")
    code = live_loop.main(["--config", str(path), *argv])
    out = capsys.readouterr().out
    return code, json.loads(out[out.rindex("\n{") + 1 :] if "\n{" in out else out), out


# --------------------------------------------------------------------------- arm
def test_an_exact_yes_shows_the_disclaimer_and_arms_today(capsys, tmp_path):
    code, _, out = run(capsys, tmp_path, "--arm", "--confirm", "YES")
    assert code == 0 and live_loop.arm_date() == TODAY
    assert live.disclaimer_text().strip().splitlines()[0] in out


@pytest.mark.parametrize("word", ["yes", "Y", "YES ", None])
def test_anything_but_yes_arms_nothing(capsys, tmp_path, word):
    code, _, _ = run(capsys, tmp_path, "--arm", *(["--confirm", word] if word is not None else []))
    assert code == 1 and live_loop.arm_date() is None


@pytest.mark.parametrize(
    ("cfg", "on", "gate"),
    [
        (config(enabled=False), True, "live.enabled"),
        (config(gate0_confirmed=""), True, "live.gate0_confirmed"),
        (config(), False, "modules.earnings.enabled"),
        (config(), "false", "modules.earnings.enabled"),
    ],
)
def test_each_config_gate_refuses_the_arm(capsys, tmp_path, cfg, on, gate):
    suite(enabled=on)
    _, doc, _ = run(capsys, tmp_path, "--arm", "--confirm", "YES", cfg=cfg)
    assert live_loop.arm_date() is None and doc.get("unmet_gates") == [gate]


def test_a_switch_written_as_text_leaves_the_module_gate_unmet():
    suite(enabled="false")
    assert "modules.earnings.enabled" in [g.name for g in live_gates.blockers(live_loop.gates_now(config()))]


def test_the_supervisors_default_flags_parse(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(live_tick, "run_once", lambda cfg: {"ok": True})
    assert run(capsys, tmp_path, "--once", "--live")[0] == 0


def test_arm_refuses_when_no_supervisor_job_would_tick_the_loop(capsys, tmp_path):
    suite(job=None)
    code, doc, _ = run(capsys, tmp_path, "--arm", "--confirm", "YES")
    assert code == 1 and "nothing would tick" in doc["error"] and live_loop.arm_date() is None


def test_arm_refuses_while_halted(capsys, tmp_path):
    flag = home.halt_flag_path()
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.touch()
    code, _, _ = run(capsys, tmp_path, "--arm", "--confirm", "YES")
    assert code == 1 and live_loop.arm_date() is None and flag.exists()


def test_arm_refuses_with_no_supervisor(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(live, "supervisor_heartbeat_fresh", lambda max_age_seconds=90: False)
    code, _, _ = run(capsys, tmp_path, "--arm", "--confirm", "YES")
    assert code == 1 and live_loop.arm_date() is None


def test_the_arm_stands_only_while_arm_persists_is_true(capsys, tmp_path):
    _, doc, _ = run(capsys, tmp_path, "--arm", "--confirm", "YES")
    assert doc["standing"] is False and "tomorrow needs a fresh arm" in doc["note"]
    assert "persists" not in live_loop.arm_record()
    _, doc, _ = run(capsys, tmp_path, "--arm", "--confirm", "YES", cfg=config(arm_persists=True))
    record = live_loop.arm_record()
    assert doc["standing"] is True and "until a person disarms" in doc["note"]
    assert (record["persists"], record["dry_run"], record["date"]) == (True, True, TODAY)


def test_with_dry_run_already_false_the_arm_is_for_today(capsys, tmp_path):
    """This version's YES covers a dry run only, so it never becomes a standing arm for real orders."""
    cfg = config(arm_persists=True, dry_run=False)
    _, doc, _ = run(capsys, tmp_path, "--arm", "--confirm", "YES", cfg=cfg)
    assert doc["standing"] is False and "persists" not in live_loop.arm_record()


def test_status_reads_a_standing_arm_as_armed_today():
    stamp = {"persists": True, "dry_run": True}
    live.write_arm_record("earnings", date="2027-01-11", at="x", armed_by="test", stamp=stamp)
    doc = live_loop.status(config(arm_persists=True), when=NOW)
    assert (doc["standing"], doc["armed_today"], doc["armed_for"]) == (True, True, TODAY)
    assert doc["armed_since"] == "2027-01-11" and "arm.record" not in doc["unmet_gates"]
    doc = live_loop.status(config(), when=NOW)
    assert (doc["standing"], doc["armed_today"], doc["armed_for"]) == (False, False, "2027-01-11")
    assert doc["standing_reason"] == "arm_persists_off" and "arm.record" in doc["unmet_gates"]


def test_disarm_removes_the_record(capsys, tmp_path):
    run(capsys, tmp_path, "--arm", "--confirm", "YES")
    code, _, _ = run(capsys, tmp_path, "--disarm")
    assert code == 0 and live_loop.arm_date() is None


# --------------------------------------------------------------------------- status
def test_status_on_the_example_is_not_ready_and_writes_nothing(capsys, tmp_path):
    example = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    _, doc, _ = run(capsys, tmp_path, "--status", cfg=example)
    assert doc["ready"] is False
    assert {"live.enabled", "live.gate0_confirmed", "live.limits", "live.kill"} <= set(doc["unmet_gates"])
    assert not Path(live_db.ledger_path()).exists()


def test_status_masks_the_account_and_reports_a_flat_book(capsys, tmp_path):
    _, doc, out = run(capsys, tmp_path, "--status")
    assert ACCOUNT not in out and doc["account"] == "****1234"
    assert (doc["open_positions"], doc["working_orders"], doc["session_settled"]) == (0, 0, True)
    assert doc["dry_run"] is True


def test_an_open_position_is_not_settled_and_is_overdue_only_after_it_expires():
    conn = live_db.connect()
    base = {"strategy": "iron_condor", "opened_at": 1.0, "entry_credit": 3.0}
    live_db.save_trade(conn, {**base, "order_id": "A", "symbol": "AAA", "expiration": "2027-01-15"})
    doc = live_loop.status(config(), when=NOW)
    assert (doc["open_positions"], doc["session_settled"], doc["overdue_settlement"]) == (1, False, [])
    live_db.save_trade(conn, {"order_id": "A", "expiration": "2027-01-13"})
    assert [o["symbol"] for o in live_loop.status(config(), when=NOW)["overdue_settlement"]] == ["AAA"]


def test_status_tells_the_watchdog_which_gates_leave_a_position_unmanaged():
    """Unarmed is every ordinary day, so it is no blocker; the live switch off is."""
    doc = live_loop.status(config(), when=NOW)
    assert "arm.record" in doc["unmet_gates"] and doc["manage_blockers"] == []
    assert doc["holds_overnight"] is True
    off = config()
    off["live"]["enabled"] = False
    assert live_loop.status(off, when=NOW)["manage_blockers"] == ["live.enabled"]


def test_an_unreadable_ledger_is_unknown_never_flat():
    path = Path(live_db.ledger_path())
    path.parent.mkdir(parents=True)
    path.write_text("not a database", encoding="utf-8")
    doc = live_loop.status(config(), when=NOW)
    assert doc["ledger_unreadable"] and doc["open_positions"] is None and doc["session_settled"] is False


def test_the_live_account_is_the_suites_never_an_old_earnings_one(monkeypatch):
    monkeypatch.undo()
    read = []

    class Store:
        def __init__(self, service, **kw):
            read.append((service, kw))

        def designated_account(self):
            return "1"

    monkeypatch.setattr(credentials, "CredentialStore", Store)
    assert credentials.live_account() == "1" and read == [(credentials.SHARED_SERVICE, {})]


# --------------------------------------------------------------------------- the fence
def trading_imports(source: str) -> list[str]:
    names = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names += [f"{node.module}.{a.name}" for a in node.names]
    return [n for n in names if any(word in n for word in TRADING)]


@pytest.mark.parametrize("name", ["live_loop.py", "live_gates.py"])
def test_only_the_tick_can_reach_a_broker(name):
    assert trading_imports((SRC / name).read_text(encoding="utf-8")) == []


def test_the_fence_catches_an_import():
    assert trading_imports("from cherrypick.core import execution\n") == ["cherrypick.core.execution"]


def test_status_says_whether_an_arm_given_now_would_stand(capsys, tmp_path):
    """The console tells the person this before the YES, so it is the arm's own rule."""
    for over in ({}, {"arm_persists": True}, {"arm_persists": True, "dry_run": False}):
        said = live_loop.status(config(**over), when=NOW)["next_arm_stands"]
        _, doc, _ = run(capsys, tmp_path, "--arm", "--confirm", "YES", cfg=config(**over))
        assert doc["standing"] is said is (over == {"arm_persists": True})
        live_loop.disarm()


def test_a_halt_setting_that_does_not_read_refuses_the_arm_and_blocks_entries(capsys, tmp_path):
    cfg = config(on_halt={"resting_entries": "kep"})
    code, doc, _ = run(capsys, tmp_path, "--arm", "--confirm", "YES", cfg=cfg)
    assert code == 1 and doc["unmet_gates"] == ["live.on_halt"] and live_loop.arm_date() is None
    gates = live_loop.gates_now(cfg)
    assert "live.on_halt" in [g.name for g in live_gates.entry_blockers(gates)]
    assert "live.on_halt" not in [g.name for g in live_gates.blockers(gates)]
