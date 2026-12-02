"""The one query layer every read surface goes through. Read-only.

MEIC grew three call sites that disagreed about what "net" means; flies fixed that with one layer
and a test asserting the headline equals what this layer returns. Same rule here: the CLI, the
review's health/expected readers, and any future console page all read THROUGH these functions.

`None` never means zero — a position not yet closed reports `net_pnl: None`, and an average over
an empty bucket is `None`, because "not recorded" and "was zero" are different facts.
"""

from __future__ import annotations

from cherrypick.calendars import db


def headline(conn) -> dict:
    """Per-arm, per-structure results over CLOSED positions, plus what is still open. Net is
    `gross_pnl - fees`, the same subtraction the suite's ledger reader performs — one convention,
    stated once."""
    arms = db._store.closed_results(conn, group="structure", lead=(("weeks", "COUNT(DISTINCT week_of)"),))
    open_rows = conn.execute(
        "SELECT COUNT(*) AS n, COUNT(DISTINCT week_of) AS weeks FROM dc_positions WHERE status != 'closed'"
    ).fetchone()
    return {"arms": arms, "open_positions": open_rows["n"], "open_weeks": open_rows["weeks"]}


def week_detail(conn, week_of: str) -> dict:
    """Everything on file for one week: positions with their legs, and the management trail."""
    positions = []
    for p in conn.execute("SELECT * FROM dc_positions WHERE week_of = ? ORDER BY arm, side", (week_of,)):
        p = dict(p)
        p["legs"] = [
            dict(leg)
            for leg in conn.execute(
                "SELECT * FROM dc_legs WHERE position_id = ? ORDER BY leg_role", (p["position_id"],)
            )
        ]
        p["events"] = [
            dict(e)
            for e in conn.execute(
                "SELECT * FROM dc_management_events WHERE position_id = ? ORDER BY occurred_at",
                (p["position_id"],),
            )
        ]
        positions.append(p)
    return {"week_of": week_of, "positions": positions}


def em_vs_realized(conn) -> list[dict]:
    """Per settled week: the expected move measured at entry against the move actually realized to
    the front expiration (|settlement spot − entry spot|). The strategy's premise, measured — one
    row per week, floats not verdicts."""
    out = []
    for row in conn.execute(
        "SELECT week_of, structure, MIN(entry_spot) AS entry_spot, MIN(entry_em) AS em, "
        "MIN(settlement_spot) AS settle_spot FROM dc_positions WHERE arm = 'path' "
        "AND settlement_spot IS NOT NULL GROUP BY week_of ORDER BY week_of"
    ):
        realized = (
            round(abs(row["settle_spot"] - row["entry_spot"]), 4)
            if row["settle_spot"] is not None and row["entry_spot"] is not None
            else None
        )
        out.append(
            {
                "week_of": row["week_of"],
                "structure": row["structure"],
                "expected_move": row["em"],
                "realized_move": realized,
                "ratio": (round(realized / row["em"], 4) if realized is not None and row["em"] else None),
            }
        )
    return out


# How good the day's mark substrate is (marks, refusal share, per-refusal counts) -- the ledger
# store's reader, which calendars, pmcc and curve had each copied over their own prefix.
mark_coverage = db._store.mark_coverage
