"""The command-line arm (2026-11-08): `--arm --confirm YES` for a person, `--install-task` for the
slash command. MEIC is live, so unlike flies and bwb it has no module-off refusal; the confirmation
and the disclaimer are the same.

Shown to fail: break `cherrypick.core.live.arm_from_cli` (skip the confirm test) and the tests
below go red.
"""

from __future__ import annotations

import json

import pytest
from cherrypick.core import home as _home
from cherrypick.core import live as _live
from test_live_arming import _config, _empty_live_ledger

from cherrypick.meic import live_loop, paper


@pytest.fixture
def armable(monkeypatch):
    """A ready ledger, supervisor and account: only the confirmation decides."""
    cfg = _config()
    monkeypatch.setattr(paper, "load_base_config", lambda: cfg)
    _empty_live_ledger()
    monkeypatch.setattr(live_loop, "_spawn_first_tick", lambda: None)
    monkeypatch.setattr(live_loop, "_designated_account", lambda: "1234")
    monkeypatch.setattr(live_loop, "readiness", lambda *a, **k: [])
    monkeypatch.setattr(live_loop, "kill_verdict", lambda *a, **k: {"state": "normal", "reasons": []})
    monkeypatch.setattr(_live, "supervisor_heartbeat_fresh", lambda *a, **k: True)
    yield
    live_loop.uninstall_task()


def test_arm_without_confirm_prints_the_disclaimer_and_writes_nothing(armable, capsys):
    assert live_loop.main(["--arm"]) == 1
    out = capsys.readouterr().out
    assert _live.disclaimer_text().strip() in out
    assert "--confirm YES" in out and "Nothing was armed" in out
    assert live_loop.arm_stamp_date() is None


@pytest.mark.parametrize("word", ["yes", "Y", "YES ", "NO", ""])
def test_arm_with_a_wrong_confirmation_writes_nothing(armable, capsys, word):
    assert live_loop.main(["--arm", "--confirm", word]) == 1
    assert "Nothing was armed" in capsys.readouterr().out
    assert live_loop.arm_stamp_date() is None


def test_arm_with_yes_writes_todays_record_and_disarm_removes_it(armable, capsys):
    assert live_loop.main(["--arm", "--confirm", "YES"]) == 0
    out = capsys.readouterr().out
    assert _live.disclaimer_text().strip() in out
    today = live_loop._pl._now_et().strftime("%Y-%m-%d")
    assert live_loop.arm_stamp_date() == today
    record = json.loads(_live.arm_record_path("meic").read_text(encoding="utf-8"))
    assert record["confirmation"] == "literal-YES"
    assert live_loop.main(["--disarm"]) == 0
    assert live_loop.arm_stamp_date() is None


def test_install_task_alias_arms_without_prompting(armable, capsys):
    assert live_loop.main(["--install-task"]) == 0
    assert _live.disclaimer_text().strip() not in capsys.readouterr().out
    assert live_loop.arm_stamp_date() is not None
    assert live_loop.main(["--uninstall-task"]) == 0
    assert live_loop.arm_stamp_date() is None


def test_a_blocked_arm_still_refuses_after_a_correct_confirmation(armable, monkeypatch, capsys):
    monkeypatch.setattr(_live, "supervisor_heartbeat_fresh", lambda *a, **k: False)
    assert live_loop.main(["--arm", "--confirm", "YES"]) == 1
    assert live_loop.arm_stamp_date() is None


# --------------------------------------------------------------------------- arming while halted
@pytest.fixture
def halted():
    flag = _home.halt_flag_path()
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("", encoding="utf-8")
    yield flag
    flag.unlink(missing_ok=True)


@pytest.mark.parametrize("flags", [("--arm", "--confirm", "YES"), ("--install-task",)])
def test_arm_refuses_while_halted_on_both_flags(armable, halted, capsys, flags):
    """Shown to fail before the change: both flags exited 0 and wrote the record."""
    assert live_loop.main(list(flags)) == 1
    out = capsys.readouterr().out
    assert '"ok": false' in out and "RESUME LIVE" in out
    assert live_loop.arm_stamp_date() is None
    assert halted.exists()


def test_the_shared_refusal_holds_with_the_verdict_patched_clear(armable, halted, monkeypatch):
    """MEIC's own verdict blocks a halted arm first; this pins `core.live.arm`'s check on its own."""
    monkeypatch.setattr(
        live_loop, "arm_verdict", lambda status: {"ready": True, "blockers": [], "warnings": []}
    )
    out = live_loop.install_task()
    assert out["ok"] is False and "RESUME LIVE" in out["error"]
    assert live_loop.arm_stamp_date() is None and halted.exists()


def test_disarm_works_while_halted_and_leaves_the_flag(armable, capsys):
    assert live_loop.main(["--install-task"]) == 0
    flag = _home.halt_flag_path()
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("", encoding="utf-8")
    try:
        assert live_loop.main(["--disarm"]) == 0
        assert live_loop.arm_stamp_date() is None and flag.exists()
    finally:
        flag.unlink(missing_ok=True)


@pytest.mark.parametrize("flags", [("--arm", "--confirm", "YES"), ("--install-task",)])
def test_arm_refuses_a_halt_setting_that_does_not_read(armable, monkeypatch, capsys, flags):
    bad = _config(on_halt={"resting_entries": "kep"})
    monkeypatch.setattr(paper, "load_base_config", lambda: bad)
    assert live_loop.main(list(flags)) == 1
    assert "live.on_halt" in capsys.readouterr().out and live_loop.arm_stamp_date() is None
