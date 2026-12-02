"""`tt execute_trade --deploy_limit_pct`: the dry-run smoke's governor limit, refused on a live submit.

On a dry run the flag stands in for the configured `account_deploy_limit_pct`; with `--live` it
refuses before any broker call, since there it could only loosen the configured cap."""

import asyncio
import json

import pytest

from cherrypick.meic import tt

_ORDER = json.dumps(
    {
        "price": 1.0,
        "price_effect": "credit",
        "legs": [
            {
                "instrument_type": "Equity Option",
                "symbol": "SPXW  261027P05800000",
                "action": "Sell to Open",
                "quantity": 1,
            }
        ],
    }
)


@pytest.fixture
def broker(monkeypatch):
    """Live enabled, config limit 20%, and a broker that records what reached it."""
    seen = {"account": [], "place": []}
    monkeypatch.setattr(tt, "_live_trading_enabled", lambda: True)
    monkeypatch.setattr(
        tt, "_load_config", lambda: {"enable_live_trading": True, "account_deploy_limit_pct": 20, "live": {}}
    )
    monkeypatch.setattr(tt, "_manual_open_refusal", lambda config, spec: None)
    monkeypatch.setattr(tt, "_quarter_end_today", lambda: False)
    monkeypatch.setattr(tt, "get_session", lambda: object())
    monkeypatch.setattr(tt, "_build_order", lambda spec: spec)

    async def _account(account_number=None):
        seen["account"].append(account_number)
        return object()

    async def _place(account, session, order, *, live, serialize, deploy_limit_pct):
        seen["place"].append({"live": live, "deploy_limit_pct": deploy_limit_pct})
        return {"ok": True, "dry_run": not live}

    monkeypatch.setattr(tt, "_trading_account", _account)
    monkeypatch.setattr(tt._broker, "place_order", _place)

    def run(*, dry_run=True, deploy_limit_pct=None):
        args = type(
            "Args",
            (),
            {
                "dry_run": dry_run,
                "order": _ORDER,
                "account_number": None,
                "deploy_limit_pct": deploy_limit_pct,
            },
        )()
        return asyncio.run(tt.cmd_execute_trade(args))

    return run, seen


def test_a_dry_run_uses_the_override_in_place_of_config(broker):
    run, seen = broker
    out = run(deploy_limit_pct=50.0)
    assert out["ok"] is True
    assert seen["place"] == [{"live": False, "deploy_limit_pct": 50.0}]


def test_without_the_flag_a_dry_run_uses_the_configured_limit(broker):
    run, seen = broker
    run()
    assert seen["place"] == [{"live": False, "deploy_limit_pct": 20}]


def test_live_with_the_override_refuses_before_any_broker_call(broker):
    run, seen = broker
    out = run(dry_run=False, deploy_limit_pct=90.0)
    assert out["ok"] is False and out["reason"] == "deploy_limit_override_live"
    assert seen == {"account": [], "place": []}


def test_a_live_submit_without_the_flag_keeps_the_configured_limit(broker):
    run, seen = broker
    run(dry_run=False)
    assert seen["place"] == [{"live": True, "deploy_limit_pct": 20}]


@pytest.mark.parametrize("pct", [0.0, -5.0, 101.0])
def test_an_out_of_range_override_refuses(broker, pct):
    run, seen = broker
    out = run(deploy_limit_pct=pct)
    assert out["ok"] is False and out["reason"] == "deploy_limit_out_of_range"
    assert seen["place"] == []
