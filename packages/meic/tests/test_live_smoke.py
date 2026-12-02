"""The dry-run smoke harness's pure parts and CLI arguments (live_smoke).

No broker, no subprocess — the harness's only live behavior is the supervised run itself.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from cherrypick.meic import live_smoke

STRATEGY = {
    "ok": True,
    "symbol": "XSP",
    "net_credit": 0.47,
    "estimated_pop": 0.72,
    "legs": {
        "short_put": {"symbol": "XSP 260729P00745000", "instrument_type": "Equity Option"},
        "long_put": {"symbol": "XSP 260729P00740000", "instrument-type": "Equity Option"},
        "short_call": {"symbol": "XSP 260729C00760000"},
        "long_call": {"symbol": "XSP 260729C00765000"},
    },
}


def test_spec_builds_the_four_legs_with_correct_actions():
    spec = live_smoke.spec_from_strategy(STRATEGY, quantity=1)
    actions = {leg["symbol"]: leg["action"] for leg in spec["legs"]}
    assert actions["XSP 260729P00745000"] == "sell to open"
    assert actions["XSP 260729P00740000"] == "buy to open"
    assert actions["XSP 260729C00760000"] == "sell to open"
    assert actions["XSP 260729C00765000"] == "buy to open"
    # instrument_type survives either serialization key, with a safe default.
    assert all(leg["instrument_type"] == "Equity Option" for leg in spec["legs"])
    assert spec["price_effect"] == "credit" and spec["time_in_force"] == "Day"


def test_spec_price_floors_to_a_nickel():
    # 0.47 -> 0.45: asking for LESS credit is the conservative direction, and index
    # options tick in 0.05s so the preflight can't reject the increment.
    spec = live_smoke.spec_from_strategy(STRATEGY)
    assert spec["price"] == 0.45


def test_spec_refuses_missing_or_nonpositive_credit():
    with pytest.raises(ValueError):
        live_smoke.spec_from_strategy({**STRATEGY, "net_credit": None})
    with pytest.raises(ValueError):
        live_smoke.spec_from_strategy({**STRATEGY, "net_credit": 0.02})  # floors to 0


def _result(**over):
    base = {
        "ok": True,
        "dry_run": True,
        "account_number": "5WT00001",
        "buying_power": {"change": -500.0, "isolated": None},
        "governor": {"deploy_governor": "enforced", "allowed": True},
    }
    base.update(over)
    return base


def _by_check(checks):
    return {c["check"]: c for c in checks}


def test_evaluate_passes_a_clean_dry_run():
    checks = live_smoke.evaluate(_result(), "5WT00001")
    assert all(c["ok"] for c in checks)


def test_evaluate_fails_if_the_submission_was_not_a_dry_run():
    # The check that matters most: dry_run must be literally True in the response.
    checks = _by_check(live_smoke.evaluate(_result(dry_run=False), "5WT00001"))
    assert checks["submission stayed a DRY RUN"]["ok"] is False


def test_evaluate_fails_on_wrong_account_or_no_designation():
    wrong = _by_check(live_smoke.evaluate(_result(account_number="5WT99993"), "5WT00001"))
    assert wrong["ran against the designated account"]["ok"] is False
    none = _by_check(live_smoke.evaluate(_result(), None))
    assert none["account designated"]["ok"] is False


def test_evaluate_governor_off_is_a_note_not_a_failure():
    checks = _by_check(live_smoke.evaluate(_result(governor=None), "5WT00001"))
    c = checks["deploy governor verdict (informational)"]
    assert c["ok"] is True and "OFF" in c["detail"]


def test_evaluate_a_refused_preflight_never_says_the_governor_is_off():
    # The broker refused, so the governor was never reached: OFF there would point the wrong way.
    refused = _result(ok=False, dry_run=None, governor=None, error="instruments_stopped_trading")
    c = _by_check(live_smoke.evaluate(refused, "5WT00001"))["deploy governor verdict (informational)"]
    assert "OFF" not in c["detail"] and "not reached" in c["detail"]


def test_evaluate_fails_without_buying_power_effect():
    checks = _by_check(live_smoke.evaluate(_result(buying_power={}), "5WT00001"))
    assert checks["preflight priced a buying-power effect"]["ok"] is False


def test_evaluate_fails_when_a_requested_governor_returns_no_verdict():
    # Asked for with --deploy_limit_pct, a missing verdict means the flag did nothing: not a pass.
    name = "deploy governor verdict at 50%"
    checks = _by_check(live_smoke.evaluate(_result(governor=None), "5WT00001", 50.0))
    assert checks[name]["ok"] is False
    # `unverified` (balances unreadable) is not an exercised governor either.
    unverified = {"deploy_governor": "unverified", "reason": "balances unavailable"}
    checks = _by_check(live_smoke.evaluate(_result(governor=unverified), "5WT00001", 50.0))
    assert checks[name]["ok"] is False
    asked = _by_check(live_smoke.evaluate(_result(), "5WT00001", 50.0))
    assert asked[name]["ok"] is True


def _run_main(monkeypatch, capsys, *argv, execute_result=None):
    """Run the smoke's CLI against a fake tt; returns ({command: argv}, exit code)."""
    called = {}

    def fake_run_tt(args, timeout=90):
        called[args[0]] = args
        if args[0] == "get_connection_status":
            return {"ok": True}
        if args[0] == "get_strategies":
            return {**STRATEGY, "dte": 0, "quotes_complete": True}
        if args[0] == "execute_trade":
            return execute_result or _result()
        raise AssertionError(f"unexpected tt command: {args[0]}")

    monkeypatch.setattr(sys, "argv", ["live_smoke", *argv, "--yes"])
    monkeypatch.setattr(live_smoke, "_designated_account", lambda: "5WT00001")
    monkeypatch.setattr(live_smoke, "_run_tt", fake_run_tt)
    code = live_smoke.main()
    return called, code


def test_a_failed_run_ends_stderr_with_its_reason(monkeypatch, capsys):
    # A scheduled run's stdout is discarded; the failure notice quotes stderr's last line.
    refused = _result(ok=False, dry_run=None, error="instruments_stopped_trading")
    _, code = _run_main(monkeypatch, capsys, execute_result=refused)
    assert code == 1
    last = capsys.readouterr().err.strip().splitlines()[-1]
    assert last.startswith("live smoke FAILED (") and "instruments_stopped_trading" in last


def test_a_passing_run_writes_nothing_to_stderr(monkeypatch, capsys):
    _, code = _run_main(monkeypatch, capsys)
    assert code == 0 and capsys.readouterr().err == ""


def test_the_governor_hint_appears_once_and_only_when_it_applies(monkeypatch, capsys):
    hint = "pass --deploy_limit_pct"
    # Off, not asked for: the governor check line carries the hint, and nothing repeats it.
    _run_main(monkeypatch, capsys, execute_result=_result(governor=None))
    assert capsys.readouterr().out.count(hint) == 1
    # Asked for: its own check reports the verdict, so no hint, whatever came back.
    _run_main(monkeypatch, capsys, "--deploy_limit_pct", "50", execute_result=_result(governor=None))
    assert hint not in capsys.readouterr().out
    # Not asked for, but configured on: the governor gave a verdict, so no hint.
    _run_main(monkeypatch, capsys)
    assert hint not in capsys.readouterr().out
    # A refused preflight never reached the governor.
    refused = _result(ok=False, dry_run=None, governor=None, error="instruments_stopped_trading")
    _run_main(monkeypatch, capsys, execute_result=refused)
    assert hint not in capsys.readouterr().out


def test_cli_passes_the_deploy_limit_to_the_dry_run_preflight(monkeypatch, capsys):
    called, code = _run_main(monkeypatch, capsys, "--deploy_limit_pct", "50")
    assert code == 0
    exec_args = called["execute_trade"]
    assert exec_args[exec_args.index("--deploy_limit_pct") + 1] == "50.0"
    assert "--live" not in exec_args


def test_cli_without_a_deploy_limit_sends_none(monkeypatch, capsys):
    called, _ = _run_main(monkeypatch, capsys)
    assert "--deploy_limit_pct" not in called["execute_trade"]


@pytest.mark.parametrize("pct", ["0", "-5", "101"])
def test_cli_refuses_a_deploy_limit_out_of_range(monkeypatch, capsys, pct):
    with pytest.raises(SystemExit):
        _run_main(monkeypatch, capsys, "--deploy_limit_pct", pct)


def test_cli_passes_wing_width_as_an_int(monkeypatch, capsys):
    # tt get_strategies takes an int width: a float like 10.0 is an argparse error, so the
    # smoke cannot get as far as the dry-run preflight on the documented 10-wide example.
    called, code = _run_main(monkeypatch, capsys, "--symbol", "SPX", "--wing_width", "10")
    assert code == 0
    assert called["get_strategies"] == [
        "get_strategies",
        "--symbol",
        "SPX",
        "--target_dte",
        "0",
        "--wing_width",
        "10",
    ]
