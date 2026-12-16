"""Corrections to core that move a recorded study's result, oldest first.

The same form as a study script's own log (`cherrypick.orchestrator.studyversion`): one entry per
change, with the day it landed, the change, the reading that prompted it, who decided and whether it
came before any arm was read. Nothing imports it: the reproduce step (`reproduce_studies.py`) reads
it by parsing, and a study whose stamp depends on core and was stamped before an entry's day reads
`expected` when that is all that moved. Add an entry only for a change whose moves were read and put
down to it.
"""

REPLAY_CORRECTIONS = (
    {
        "on": "2026-12-15",
        "what": "The calendar holds scheduled FOMC decision days from 2000 (the Fed's own meeting pages), "
        "so years 2000-2024 read as known: an FOMC gate or split that passed those years as unknown now "
        "reads their decision days.",
        "why": "A reproduce run of items 31, 67 and 149 moved only their FOMC readings and, for 149, "
        "the entries MEIC's FOMC blackout changes on pre-2025 decision days.",
        "decided": "user",
        "before_read": False,
    },
)
