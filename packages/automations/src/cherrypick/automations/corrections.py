"""Corrections to the automations engine that move a recorded study's result, oldest first.

The same form as a study script's own log (`cherrypick.orchestrator.studyversion`): one entry per
change, with the day it landed, the change, the reading that prompted it, who decided and whether it
came before any arm was read. Nothing imports it: the reproduce step (`reproduce_studies.py`) reads
it by parsing, and a study whose stamp depends on this package and was stamped before an entry's day
reads `expected` when that is all that moved. Add an entry only for a change whose moves were read
and put down to it.
"""

REPLAY_CORRECTIONS = (
    {
        "on": "2026-11-27",
        "what": "No automation enters on a half day (a 13:00 close); a window that cannot run on one is "
        "closed with the half-day reason, so the skip counts carry `half_day_no_entries` and a "
        "control sample drawn from every session leaves the half days out.",
        "why": "The suite's rule that a half day is not traded; a reproduce run then read the moved skip "
        "counts (item 98) and control samples smaller by exactly the half days in each span (item 97).",
        "decided": "user",
        "before_read": False,
    },
)
