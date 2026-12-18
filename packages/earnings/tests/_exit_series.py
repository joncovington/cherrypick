"""A fixed recorded series for the exit arm's tests: condor trades and their marks, built with
`test_exit_replay`'s helpers, never real ledger rows."""

from test_exit_replay import _mark, _trade

# (order id, closed (day, hhmm), recorded reason, marks [(day, hhmm, exit_debit, usable)]), credit 4.0.
SERIES = [
    # Arms at 10:00 (share 0.3 >= 0.25), falls to breakeven at 11:00: breakeven closes there.
    (
        "ARMS",
        ("2026-11-04", "10:00"),
        "stop_loss",
        [
            ("2026-11-03", "10:00", 2.8, 1),
            ("2026-11-03", "10:30", 2.5, 1),
            ("2026-11-03", "11:00", 4.0, 1),
            ("2026-11-03", "12:00", 3.2, 1),
            ("2026-11-04", "10:00", 6.5, 1),
        ],
    ),
    # Its only arming marks are in the entry session, before the window, or unusable: never armed.
    (
        "NEVER",
        ("2026-11-04", "10:00"),
        "stop_loss",
        [
            ("2026-11-02", "15:55", 1.0, 1),
            ("2026-11-03", "09:35", 1.0, 1),
            ("2026-11-03", "10:00", 1.0, 0),
            ("2026-11-03", "10:30", 4.5, 1),
            ("2026-11-04", "10:00", 6.5, 1),
        ],
    ),
    # Arms high (share 0.6), slips to 0.25: protect-half closes, breakeven holds to the target.
    (
        "HALF",
        ("2026-11-04", "11:00"),
        "profit_target",
        [
            ("2026-11-03", "10:00", 1.6, 1),
            ("2026-11-03", "10:30", 3.0, 1),
            ("2026-11-04", "10:00", 2.6, 1),
            ("2026-11-04", "11:00", 1.9, 1),
        ],
    ),
]


def build(conn):
    for oid, closed, reason, marks in SERIES:
        _trade(conn, oid, closed=closed, reason=reason)
        for day, hhmm, debit, usable in marks:
            _mark(conn, oid, day, hhmm, debit, usable=usable)
