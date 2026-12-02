"""`meic-live-smoke`: MEIC's dry-run broker smoke each morning, off unless its block says so.

The job reaches the broker (a dry-run preflight that places nothing), so it ships off, its command is
built here from four values and never read from config, and it always passes `--yes`."""

from __future__ import annotations

import pytest
from test_jobspec import derive, suite_cfg

from cherrypick.orchestrator import jobspec


def _cfg(**block):
    cfg = suite_cfg()
    if block:
        cfg["modules"]["meic"]["paper"]["live_smoke"] = block
    return cfg


def _jobs(cfg):
    jobs, errors = derive(cfg)
    return {j.id: j for j in jobs}, errors


def test_no_block_no_job():
    by_id, errors = _jobs(_cfg())
    assert "meic-live-smoke" not in by_id and errors == {}


def test_the_shipped_block_is_listed_off():
    by_id, errors = _jobs(_cfg(enabled=False, at="09:45", symbol="SPX", wing_width=10, deploy_limit_pct=None))
    assert errors == {}
    job = by_id["meic-live-smoke"]
    assert job.enabled is False and "live_smoke.enabled" in job.enabled_reason


def test_enabled_it_runs_the_smoke_each_trading_morning_with_yes():
    by_id, errors = _jobs(_cfg(enabled=True, symbol="SPX", wing_width=10, deploy_limit_pct=50))
    assert errors == {}
    job = by_id["meic-live-smoke"]
    assert job.enabled is True
    assert job.argv == (
        "pythonw",
        "-m",
        "cherrypick.meic.live_smoke",
        "--symbol",
        "SPX",
        "--wing_width",
        "10",
        "--deploy_limit_pct",
        "50.0",
        "--yes",
    )
    assert "--live" not in job.argv
    assert job.kind == jobspec.KIND_DAILY and job.at_et == jobspec.LIVE_SMOKE_DEFAULT_AT
    assert job.trading_days_only and job.retries == 1 and job.cwd.endswith("meic")


def test_a_float_width_from_json_is_passed_as_a_whole_number():
    # tt get_strategies parses the width as an int: "10.0" is an argparse error there (#1607).
    by_id, _ = _jobs(_cfg(enabled=True, wing_width=10.0))
    argv = by_id["meic-live-smoke"].argv
    assert argv[argv.index("--wing_width") + 1] == "10"


def test_catch_up_ends_before_a_half_day_close_whatever_the_start():
    by_id, _ = _jobs(_cfg(enabled=True, at="10:15"))
    job = by_id["meic-live-smoke"]
    assert job.catchup_minutes == (12 * 60 + 45) - (10 * 60 + 15)


@pytest.mark.parametrize(
    "block",
    [
        {"enabled": True, "at": "09:00"},  # before the open's quotes settle
        {"enabled": True, "at": "13:00"},  # past a half day's close
        {"enabled": True, "at": "soon"},
        {"enabled": True, "symbol": "--live"},
        {"enabled": True, "symbol": "spx"},
        {"enabled": True, "wing_width": 7.5},
        {"enabled": True, "wing_width": True},
        {"enabled": True, "deploy_limit_pct": 0},
        {"enabled": True, "deploy_limit_pct": 150},
        {"enabled": True, "symbol": ""},
        {"enabled": True, "at": ""},
        {"enabled": "true"},  # a string is not a yes: say so rather than stay off quietly
        {"enabled": 1},
    ],
)
def test_a_bad_block_is_a_derivation_error_not_a_job(block):
    by_id, errors = _jobs(_cfg(**block))
    assert "meic-live-smoke" not in by_id or not by_id["meic-live-smoke"].enabled
    assert "meic-live-smoke" in errors


def test_a_block_switched_off_is_listed_off_whatever_else_it_holds():
    by_id, errors = _jobs(_cfg(enabled=False, at="13:30", symbol="--live"))
    assert errors == {} and by_id["meic-live-smoke"].enabled is False


def test_the_start_is_stored_zero_padded():
    by_id, _ = _jobs(_cfg(enabled=True, at="9:50"))
    assert by_id["meic-live-smoke"].at_et == "09:50"


def test_only_meic_gets_the_job():
    cfg = suite_cfg()
    cfg["modules"]["flies"]["paper"]["live_smoke"] = {"enabled": True}
    by_id, errors = _jobs(cfg)
    assert not any("live-smoke" in j for j in by_id) and errors == {}
