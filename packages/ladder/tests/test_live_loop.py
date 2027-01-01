"""The arm, disarm, status and once commands, and the fence that keeps orders out of this path."""

import ast
import datetime as _dt
import json
import pathlib
from zoneinfo import ZoneInfo

import pytest
from cherrypick.core import home as _home
from cherrypick.core import live as _live

from cherrypick.ladder import live_loop

SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "cherrypick" / "ladder"
EXAMPLE = pathlib.Path(__file__).resolve().parents[1] / "config.example.json"
ACCOUNT = "12345670000"


def live_config(**live) -> dict:
    cfg = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    cfg["live"].update({"enabled": True, "gate0_confirmed": "owner 2026-11-20"})
    cfg["live"].update(live)
    return cfg


@pytest.fixture
def write_config(tmp_path):
    def write(cfg) -> str:
        path = tmp_path / "ladder.json"
        path.write_text(json.dumps(cfg), encoding="utf-8")
        return str(path)

    return write


@pytest.fixture
def suite(managed_home):
    """The suite config under the managed home, with the module switched on or off."""

    def set_module(enabled: bool) -> None:
        managed_home.mkdir(parents=True, exist_ok=True)
        (managed_home / "config.json").write_text(
            json.dumps({"modules": {"ladder": {"enabled": enabled}}}), encoding="utf-8"
        )

    set_module(True)
    return set_module


@pytest.fixture(autouse=True)
def seams(monkeypatch):
    """A supervisor heartbeat, a designated account, and no real keyring."""
    monkeypatch.setattr(_live, "supervisor_heartbeat_fresh", lambda max_age_seconds=90: True)
    monkeypatch.setattr(live_loop, "_designated", lambda: ACCOUNT)
    # Not the real today: on an NYSE early close the half-day gate would be unmet and the status
    # assertions below would read it (the lesson of 2026-11-27's red CI).
    ordinary = _dt.datetime(2026, 11, 20, 10, 0, tzinfo=ZoneInfo("America/New_York"))
    monkeypatch.setattr(live_loop, "now_et", lambda: ordinary)


def armed_file() -> pathlib.Path:
    return _live.arm_record_path("ladder")


def run(capsys, *argv) -> tuple[int, str]:
    code = live_loop.main(list(argv))
    return code, capsys.readouterr().out


def parse(out: str) -> dict:
    """The JSON object a command prints last (the disclaimer, when shown, comes before it)."""
    return json.loads(out[out.rindex("\n{") + 1 :] if "\n{" in out else out)


# --------------------------------------------------------------------------- arm
def test_arm_with_exact_yes_prints_the_disclaimer_and_writes_the_record(capsys, suite, write_config):
    code, out = run(capsys, "--config", write_config(live_config()), "--arm", "--confirm", "YES")
    assert code == 0
    assert _live.disclaimer_text().strip().splitlines()[0] in out
    assert armed_file().exists()
    result = parse(out)
    assert result["ok"] and result["order_path"] is True and result["dry_run"] is True
    assert "dry-run" in result["note"]


@pytest.mark.parametrize("confirm", [None, "yes", "Yes", "YES ", "Y", "no", ""])
def test_arm_refuses_without_the_exact_yes(capsys, suite, write_config, confirm):
    argv = ["--config", write_config(live_config()), "--arm"]
    if confirm is not None:
        argv += ["--confirm", confirm]
    code, out = run(capsys, *argv)
    assert code == 1 and not armed_file().exists()
    assert "Nothing was armed" in out


@pytest.mark.parametrize("gate", ["enabled", "gate0_confirmed"])
def test_arm_refuses_when_a_config_gate_is_off(capsys, suite, write_config, gate):
    cfg = live_config()
    cfg["live"][gate] = False if gate == "enabled" else ""
    code, out = run(capsys, "--config", write_config(cfg), "--arm", "--confirm", "YES")
    assert code == 1 and not armed_file().exists()
    assert f"live.{gate}" in out


def test_arm_refuses_while_the_module_is_off(capsys, suite, write_config):
    suite(False)
    code, out = run(capsys, "--config", write_config(live_config()), "--arm", "--confirm", "YES")
    assert code == 1 and not armed_file().exists()
    assert "switched off" in out


def test_arm_refuses_with_no_suite_config_at_all(capsys, write_config):
    code, _ = run(capsys, "--config", write_config(live_config()), "--arm", "--confirm", "YES")
    assert code == 1 and not armed_file().exists()


def test_arm_refuses_without_a_supervisor(capsys, suite, write_config, monkeypatch):
    monkeypatch.setattr(_live, "supervisor_heartbeat_fresh", lambda max_age_seconds=90: False)
    code, out = run(capsys, "--config", write_config(live_config()), "--arm", "--confirm", "YES")
    assert code == 1 and not armed_file().exists() and "no supervisor" in out


def test_install_task_arms_without_a_prompt_but_with_the_same_refusals(capsys, suite, write_config):
    path = write_config(live_config())
    code, out = run(capsys, "--config", path, "--install-task")
    assert code == 0 and armed_file().exists()
    assert "DISCLAIMER" not in out
    run(capsys, "--disarm")
    suite(False)
    code, _ = run(capsys, "--config", path, "--install-task")
    assert code == 1 and not armed_file().exists()
    suite(True)
    code, _ = run(capsys, "--config", write_config(live_config(enabled=False)), "--install-task")
    assert code == 1 and not armed_file().exists()


def test_the_record_arms_today_only(capsys, suite, write_config):
    run(capsys, "--config", write_config(live_config()), "--install-task")
    record = json.loads(armed_file().read_text(encoding="utf-8"))
    assert record["date"] == live_loop.now_et().date().isoformat()


def test_disarm_removes_the_record(capsys, suite, write_config):
    run(capsys, "--config", write_config(live_config()), "--install-task")
    code, _ = run(capsys, "--disarm")
    assert code == 0 and not armed_file().exists()
    code, _ = run(capsys, "--disarm")
    assert code == 1  # nothing was armed


# --------------------------------------------------------------------------- status and once
def test_status_masks_the_account_and_makes_no_broker_call(capsys, suite, write_config):
    code, out = run(capsys, "--config", write_config(live_config()), "--status")
    assert code == 0
    assert "****0000" in out and "1234567" not in out
    status = json.loads(out)
    assert status["order_path"] is True and status["dry_run"] is True and status["account"] == "****0000"
    assert status["armed_today"] is False
    names = [g["name"] for g in status["gates"]]
    assert names == [
        "live.enabled",
        "live.gate0_confirmed",
        "modules.ladder.enabled",
        "arm.record",
        "arm.disarming",
        "account.designated",
        "halt.flag",
        "live.on_halt",
        "session.half_day",
        "live.arm",
        "live.symbols",
        "live.limits",
    ]
    assert status["unmet_gates"] == ["arm.record"]


def test_status_shows_armed_today_after_an_arm(capsys, suite, write_config):
    path = write_config(live_config())
    run(capsys, "--config", path, "--install-task")
    _, out = run(capsys, "--config", path, "--status")
    assert json.loads(out)["armed_today"] is True


def test_status_reports_the_halt_flag_as_blocking_new_buys_only(capsys, suite, write_config, managed_home):
    path = write_config(live_config())
    run(capsys, "--config", path, "--install-task")
    flag = _home.halt_flag_path()
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("", encoding="utf-8")
    _, out = run(capsys, "--config", path, "--status")
    status = json.loads(out)
    assert status["halt_flag"] is True and status["new_buys_allowed"] is False
    assert [g for g in status["gates"] if g["name"] == "halt.flag"][0]["blocks"] == "new_buys"


def test_status_with_the_example_as_shipped_is_not_ready(capsys, suite):
    code, out = run(capsys, "--status")
    status = json.loads(out)
    assert code == 0 and status["ready"] is False
    assert {"live.enabled", "live.gate0_confirmed"} <= set(status["unmet_gates"])


def _status_book(capsys, write_config) -> tuple:
    _, out = run(capsys, "--config", write_config(live_config()), "--status")
    status = json.loads(out)
    return status["open_lots"], status["working_orders"]


def test_status_counts_the_lots_and_working_orders_the_live_ledger_holds(capsys, suite, write_config):
    """The orchestrator refuses to change the designated account while this book is not empty."""
    from cherrypick.ladder import live_db

    assert _status_book(capsys, write_config) == (0, 0)  # no ledger yet: nothing held
    conn = live_db.connect()
    conn.execute(
        "INSERT INTO ladder_positions (position_id, arm, symbol, entry_rule, target_rule, quantity, "
        "buy_level, buy_price, buy_session, buy_time, status, entry_value) "
        "VALUES ('a:TQQQ:2026-11-20:1', 'a', 'TQQQ', 'once', 'fixed', 10, 50, 50, '2026-11-20', "
        "'2026-11-20T10:00:00-05:00', 'open', -500)"
    )
    conn.commit()
    assert _status_book(capsys, write_config) == (1, 0)
    live_db.save_order(
        conn,
        {"client_id": "ldr.s.1", "side": "sell", "symbol": "TQQQ", "shares": 10, "limit_price": 55.0},
    )
    conn.commit()
    conn.close()
    assert _status_book(capsys, write_config) == (1, 1)


def test_a_ledger_with_no_tables_yet_holds_nothing(capsys, suite, write_config):
    """An empty file or a schema-less one is a ledger that never held anything, not one that is unreadable:
    otherwise the account could never be changed."""
    import sqlite3

    path = pathlib.Path(live_loop.live_db.live_db_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    sqlite3.connect(path).close()  # a valid, empty database file
    assert _status_book(capsys, write_config) == (0, 0)


def test_status_says_unknown_when_the_live_ledger_cannot_be_read(capsys, suite, write_config):
    path = pathlib.Path(live_loop.live_db.live_db_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"this is not a database")
    assert _status_book(capsys, write_config) == (None, None)


def test_status_without_an_account_names_the_gate(capsys, suite, write_config, monkeypatch):
    monkeypatch.setattr(live_loop, "_designated", lambda: None)
    _, out = run(capsys, "--config", write_config(live_config()), "--status")
    status = json.loads(out)
    assert status["account"] is None and "account.designated" in status["unmet_gates"]


def test_once_with_the_gates_unmet_reads_nothing_and_builds_no_broker(
    capsys, suite, monkeypatch, no_broker_built
):
    from cherrypick.ladder import live_tick

    # A trading day, whatever day the test runs: on a weekend the tick stops at the calendar first.
    monkeypatch.setattr(live_tick._cal, "is_trading_day", lambda _day: True)
    code, out = run(capsys, "--once")  # the example as shipped: live.enabled is false
    result = json.loads(out)
    assert no_broker_built == []
    assert code == 0
    assert result["skipped"] == "gates_unmet" and "live.enabled" in result["unmet_gates"]
    assert result["order_path"] is True and result["dry_run"] is True


# --------------------------------------------------------------------------- the fence
# Trading imports (the broker seam, the execution adapter, the SDK, a session) live in `live_tick.py`
# and nowhere else in the ladder. `orders.py` holds the one pure id reader, held to it by its own test.
FORBIDDEN = ("broker", "execution", "live_orders", "tastytrade", "session", "order")
TRADING_MODULE = "live_tick.py"
ORDER_LAYER = "orders.py"
FENCED = tuple(sorted(p.name for p in SRC.glob("*.py") if p.name not in (TRADING_MODULE, ORDER_LAYER)))


def imported_names(source: str) -> list[str]:
    names = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            names += [base] + [f"{base}.{a.name}" for a in node.names]
    return names


def violations(source: str) -> list[str]:
    return [n for n in imported_names(source) if any(word in n.lower() for word in FORBIDDEN)]


@pytest.mark.parametrize("name", FENCED)
def test_the_live_path_imports_no_order_or_broker_trading_code(name):
    assert violations((SRC / name).read_text(encoding="utf-8")) == []


def test_the_fence_covers_paper_rules_gates_and_the_commands():
    assert {"paper_loop.py", "rules.py", "live_gates.py", "live_loop.py", "credentials.py", "db.py"} <= set(
        FENCED
    )
    assert TRADING_MODULE not in FENCED


def test_the_trading_module_is_where_the_trading_imports_are():
    """The scan is not vacuous: the one module allowed to trade does import the seam."""
    assert violations((SRC / TRADING_MODULE).read_text(encoding="utf-8"))


def test_there_is_no_order_module_beside_the_live_path():
    present = {p.name for p in SRC.glob("*.py")}
    assert not present & {"live_orders.py", "broker_cli.py"}


def test_the_fence_catches_an_order_import():
    """The scan has to be able to fail: each of these must be flagged."""
    for line in (
        "from cherrypick.core import execution",
        "from cherrypick.core.broker import cli",
        "from cherrypick.ladder import live_orders",
        "import tastytrade",
        "from cherrypick.core.auth import get_session",
    ):
        assert violations(line + "\n"), line


def test_once_names_no_order_call():
    """`--once` is `run_once`; it reads the gates and logs. Neither function mentions an order call."""
    tree = ast.parse((SRC / "live_loop.py").read_text(encoding="utf-8"))
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    for fn in ("run_once", "status", "gates_now"):
        called = {
            (n.id if isinstance(n, ast.Name) else n.attr)
            for n in ast.walk(funcs[fn])
            if isinstance(n, ast.Name | ast.Attribute)
        }
        for word in ("place", "submit", "cancel", "replace", "get_session", "broker"):
            assert not [c for c in called if word in c.lower()], (fn, word)


# --------------------------------------------------------------------------- the standing arm
@pytest.mark.parametrize("flags", [("--arm", "--confirm", "YES"), ("--install-task",)])
def test_arm_stamps_the_record_persists_only_while_arm_persists_is_true(capsys, suite, write_config, flags):
    run(capsys, "--config", write_config(live_config()), *flags)
    assert "persists" not in json.loads(armed_file().read_text(encoding="utf-8"))
    run(capsys, "--disarm")
    code, out = run(capsys, "--config", write_config(live_config(arm_persists=True)), *flags)
    record = json.loads(armed_file().read_text(encoding="utf-8"))
    assert code == 0 and record["persists"] is True and record["dry_run"] is True
    result = parse(out)
    assert result["standing"] is True and "until a person disarms" in result["note"]
    run(capsys, "--disarm")
    run(capsys, "--config", write_config(live_config(arm_persists=True, dry_run=False)), *flags)
    assert json.loads(armed_file().read_text(encoding="utf-8"))["dry_run"] is False
    [arm_row] = [r for r in _live.arm_events("ladder") if r["event"] == "arm"][-1:]
    assert arm_row["persists"] is True and arm_row["dry_run"] is False


def test_status_reports_the_arm_mode(capsys, suite, write_config):
    _live.write_arm_record(
        "ladder", date="2026-11-18", at="t", armed_by="test", stamp={"persists": True, "dry_run": True}
    )
    _, out = run(capsys, "--config", write_config(live_config(arm_persists=True)), "--status")
    status = json.loads(out)
    assert (status["arm_persists"], status["standing"], status["standing_reason"]) == (True, True, "standing")
    assert status["armed_since"] == "2026-11-18"
    assert status["armed_today"] is True and status["armed_for"] == "2026-11-20"
    assert "arm.record" not in status["unmet_gates"]
    _, out = run(capsys, "--config", write_config(live_config()), "--status")
    status = json.loads(out)
    assert (status["arm_persists"], status["standing"], status["standing_reason"]) == (
        False,
        False,
        "arm_persists_off",
    )
    assert status["armed_today"] is False and status["armed_for"] == "2026-11-18"


def test_disarm_removes_a_standing_arm(capsys, suite, write_config):
    _live.write_arm_record(
        "ladder", date="2026-11-18", at="t", armed_by="test", stamp={"persists": True, "dry_run": True}
    )
    code, _ = run(capsys, "--disarm")
    assert code == 0 and not armed_file().exists()
    [row] = [r for r in _live.arm_events("ladder") if r["event"] == "disarm"]
    assert (row["actor"], row["record_date"]) == ("live-loop-disarm", "2026-11-18")


def _arm_live(*, persists: bool = True, date: str = "2026-11-20") -> None:
    stamp = {"persists": True, "dry_run": False} if persists else None
    _live.write_arm_record("ladder", date=date, at="t", armed_by="test", stamp=stamp)


def test_a_live_disarm_marks_the_record_and_leaves_it_for_the_tick(capsys, suite, write_config):
    _arm_live(date="2026-11-18")
    path = write_config(live_config(arm_persists=True, dry_run=False))
    code, out = run(capsys, "--config", path, "--disarm")
    doc = parse(out)
    assert code == 0 and doc["disarming"] is True and doc["arm_record_removed"] is False
    assert armed_file().exists()
    status = parse(run(capsys, "--config", path, "--status")[1])
    assert status["disarming"]["resting_buys"] == 0 and status["new_buys_allowed"] is False
    assert status["unmet_gates"] == ["arm.disarming"]
    first = armed_file().read_bytes()
    assert run(capsys, "--config", path, "--disarm")[0] == 0 and armed_file().read_bytes() == first


def test_a_disarm_says_when_no_supervisor_will_finish_it(capsys, suite, write_config, monkeypatch):
    _arm_live()
    monkeypatch.setattr(_live, "supervisor_heartbeat_fresh", lambda max_age_seconds=90: False)
    path = write_config(live_config(arm_persists=True, dry_run=False))
    assert "supervisor is not running" in parse(run(capsys, "--config", path, "--disarm")[1])["detail"]


def test_a_config_that_does_not_read_still_disarms(capsys, suite, tmp_path):
    _arm_live()
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    code, out = run(capsys, "--config", str(bad), "--disarm")
    assert code == 0 and parse(out)["disarming"] is True


def test_an_unreadable_ledger_is_not_taken_as_no_buys(capsys, suite, write_config, monkeypatch):
    _arm_live()
    monkeypatch.setattr(live_loop, "resting_buys", lambda: None)
    evening = _dt.datetime(2026, 11, 20, 21, 0, tzinfo=ZoneInfo("America/New_York"))
    monkeypatch.setattr(live_loop, "now_et", lambda: evening)
    path = write_config(live_config(arm_persists=True, dry_run=False))
    assert parse(run(capsys, "--config", path, "--disarm")[1])["disarming"] is True


@pytest.mark.parametrize("case", ["evening", "module_off", "stale_per_day", "per_day_past_its_last_tick"])
def test_a_disarm_no_tick_would_finish_removes_the_record_at_once(
    capsys, suite, write_config, monkeypatch, case
):
    _arm_live(
        persists="per_day" not in case, date="2026-11-20" if case.startswith("per_day") else "2026-11-18"
    )
    if case in ("evening", "per_day_past_its_last_tick"):
        evening = _dt.datetime(2026, 11, 20, 21, 0, tzinfo=ZoneInfo("America/New_York"))
        monkeypatch.setattr(live_loop, "now_et", lambda: evening)
    if case == "module_off":
        suite(False)
    if case in ("module_off", "per_day_past_its_last_tick"):
        monkeypatch.setattr(live_loop, "resting_buys", lambda: 2)
    path = write_config(live_config(arm_persists=True, dry_run=False))
    code, out = run(capsys, "--config", path, "--disarm")
    assert code == 0 and not armed_file().exists()
    assert ("may still rest" in out) is (case in ("module_off", "per_day_past_its_last_tick"))


# --------------------------------------------------------------------------- arming while halted
def _raise_halt() -> pathlib.Path:
    flag = _home.halt_flag_path()
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("", encoding="utf-8")
    return flag


@pytest.mark.parametrize("persists", [False, True])
@pytest.mark.parametrize("flags", [("--arm", "--confirm", "YES"), ("--install-task",)])
def test_arm_refuses_while_halted_per_day_and_standing(capsys, suite, write_config, flags, persists):
    """Shown to fail before the change: the ladder's arm never looked at the flag."""
    flag = _raise_halt()
    code, out = run(capsys, "--config", write_config(live_config(arm_persists=persists)), *flags)
    assert code == 1 and parse(out)["ok"] is False and "RESUME LIVE" in out
    assert not armed_file().exists() and flag.exists()


def test_a_halt_raised_later_leaves_a_standing_arm_standing(capsys, suite, write_config):
    """The refusal is on the act of arming. A standing record is untouched by a second, refused
    attempt, and the status still reads it as standing with only new buys blocked."""
    path = write_config(live_config(arm_persists=True))
    assert run(capsys, "--config", path, "--install-task")[0] == 0
    before = armed_file().read_bytes()
    _raise_halt()
    assert run(capsys, "--config", path, "--install-task")[0] == 1
    assert armed_file().read_bytes() == before
    status = json.loads(run(capsys, "--config", path, "--status")[1])
    assert (status["standing"], status["armed_today"]) == (True, True)
    assert [g for g in status["gates"] if g["name"] == "halt.flag"][0]["blocks"] == "new_buys"


def test_disarm_works_while_halted_and_leaves_the_flag(capsys, suite, write_config):
    path = write_config(live_config())
    assert run(capsys, "--config", path, "--install-task")[0] == 0
    flag = _raise_halt()
    assert run(capsys, "--disarm")[0] == 0
    assert not armed_file().exists() and flag.exists()


@pytest.mark.parametrize("flags", [("--arm", "--confirm", "YES"), ("--install-task",)])
def test_arm_refuses_a_halt_setting_that_does_not_read(capsys, suite, write_config, flags):
    path = write_config(live_config(on_halt={"resting_entries": "kep"}))
    code, out = run(capsys, "--config", path, *flags)
    assert code == 1 and "live.on_halt" in out and not armed_file().exists()


def test_status_names_the_halt_rule_and_a_bad_one(capsys, suite, write_config):
    _, out = run(
        capsys, "--config", write_config(live_config(on_halt={"resting_entries": "keep"})), "--status"
    )
    assert parse(out)["on_halt"] == {"resting_entries": "keep", "problem": None}
    _, out = run(capsys, "--config", write_config(live_config(on_halt={"resting_entries": 1})), "--status")
    doc = parse(out)
    assert doc["on_halt"]["problem"] and "live.on_halt" in doc["unmet_gates"]
    assert doc["new_buys_allowed"] is False


# --------------------------------------------------------------------------- the symbols the arm covers
def _record() -> dict:
    return json.loads(armed_file().read_text(encoding="utf-8"))


@pytest.mark.parametrize("persists", [False, True])
@pytest.mark.parametrize("flags", [("--arm", "--confirm", "YES"), ("--install-task",)])
def test_arming_stamps_the_symbols_it_covers_and_says_which_are_new(
    capsys, suite, write_config, flags, persists
):
    one = write_config(live_config(arm_persists=persists, symbols=["SOXL"]))
    _, out = run(capsys, "--config", one, *flags)
    assert _record()["symbols"] == ["SOXL"]
    assert parse(out)["symbols"] == {"covered": [], "new": ["SOXL"], "off": []}
    two = write_config(live_config(arm_persists=persists, symbols=["soxl", "TQQQ"]))
    _, out = run(capsys, "--config", two, "--status")
    assert json.loads(out)["arm_symbols"] == {"covered": ["SOXL"], "new": ["TQQQ"], "off": []}
    code, out = run(capsys, "--config", two, *flags)
    assert code == 0 and parse(out)["symbols"] == {"covered": ["SOXL"], "new": ["TQQQ"], "off": []}
    assert _record()["symbols"] == ["SOXL", "TQQQ"]
    _, out = run(capsys, "--config", two, "--status")
    assert json.loads(out)["arm_symbols"] == {"covered": ["SOXL", "TQQQ"], "new": [], "off": []}


def test_arming_does_not_cover_a_ladder_that_is_off(capsys, suite, write_config):
    off = write_config(live_config(symbols=["SOXL", "TQQQ"], ladders={"TQQQ": {"enabled": False}}))
    _, out = run(capsys, "--config", off, "--install-task")
    assert _record()["symbols"] == ["SOXL"] and parse(out)["symbols"]["off"] == ["TQQQ"]
    _, out = run(capsys, "--config", write_config(live_config(symbols=["SOXL", "TQQQ"])), "--status")
    assert json.loads(out)["arm_symbols"] == {"covered": ["SOXL"], "new": ["TQQQ"], "off": []}


def test_arming_again_leaves_another_account_s_record_alone(capsys, suite, write_config):
    other = _live.write_arm_record("ladder.margin", date="2026-11-20", at="t", armed_by="test")
    before = other.read_bytes()
    run(capsys, "--config", write_config(live_config()), "--install-task")
    assert other.read_bytes() == before


def test_status_names_no_symbols_while_nothing_is_armed(capsys, suite, write_config):
    _, out = run(capsys, "--config", write_config(live_config()), "--status")
    assert json.loads(out)["arm_symbols"] is None
