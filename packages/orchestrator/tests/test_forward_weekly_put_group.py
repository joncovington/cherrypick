"""Item 121's forward blocks, read as `forward-checks` reads them: the plan's own row over an
automations ledger built from the module's DDL, so the declared arms, field, divisor and `beside`
name what the ledger holds before the register imports the row and freezes it."""

from __future__ import annotations

import sqlite3

from cherrypick.core import ledgers

from cherrypick.orchestrator import forwardcheck as fc
from cherrypick.orchestrator import hypotheses as hy

DDL = hy.repo_root() / "packages/console/server/test/fixtures/automations-ledger-schema.sql"
NAKED, SPREAD = "weekly-put-spy", "weekly-put-spread-spy"


def _row() -> dict:
    rows, _ = hy.plan_rows((hy.repo_root() / hy.PLAN).read_text(encoding="utf-8"))
    return next(r for r in rows if r["id"] == 121)


def _ledger(tmp_path, closed: list[tuple]) -> list[dict]:
    path = tmp_path / "paper_trades.db"
    conn = sqlite3.connect(path)
    conn.executescript(DDL.read_text(encoding="utf-8"))
    for i, (arm, entered, expiry, capital, net) in enumerate(closed):
        conn.execute(
            "INSERT INTO automations_positions (position_id, arm, symbol, entry_session, expiration, "
            "entry_value, entry_json, status, capital, gross_pnl, fees, settlement, slippage, net_pnl, "
            "exit_reason, exit_session) VALUES (?, ?, 'SPY', ?, ?, 0.3, '{}', 'closed', ?, ?, 0, 0, 0, ?, "
            "'settlement', ?)",
            (f"p{i}", arm, entered, expiry, capital, net, net, expiry),
        )
    conn.commit()
    conn.close()
    ro = ledgers.connect_ro(path)
    try:
        return ledgers.READERS["automations_trade"](ro)
    finally:
        ro.close()


def test_each_block_reads_its_automation_per_cycle_from_the_start(tmp_path):
    trades = _ledger(
        tmp_path,
        [
            (NAKED, "2026-12-24", "2026-12-31", 66970.0, 30.0),  # before the start: not counted
            (NAKED, "2027-01-04", "2027-01-08", 67970.0, 30.0),
            (SPREAD, "2027-01-04", "2027-01-08", 1470.0, 20.0),
        ],
    )
    row = _row()

    def trades_for(module: str, schema: str) -> list[dict]:
        return trades if (module, schema) == ("automations", "automations_trade") else []

    out = fc.run({"hypotheses": [row]}, trades_for, lambda p: None, today="2027-01-11")
    by_arm = {r["arm"]: r for r in out}
    assert set(by_arm) == {b["arm"] for b in row["forward"]}
    assert by_arm[NAKED]["n"] == 1 and by_arm[SPREAD]["n"] == 1
    assert by_arm[SPREAD]["beside_obs"] == {NAKED: 1}
    assert fc.observations(trades, fc.specs(row["forward"])[1]) == {"2027-01-08": 30.0 / 67970.0}
    assert all(r["state"] == fc.COLLECTING for r in out)
