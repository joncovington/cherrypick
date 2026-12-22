"""Corrections to the MEIC package that move a recorded study's result, oldest first.

The same form as a study script's own log (`cherrypick.orchestrator.studyversion`): one entry per
change, with the day it landed, the change, the reading that prompted it, who decided and whether it
came before any arm was read. Nothing imports it: the reproduce step (`reproduce_studies.py`) reads
it by parsing, and a study whose stamp depends on this package and was stamped before an entry's day
reads `expected` when that is all that moved. Add an entry only for a change whose moves were read
and put down to it.
"""

REPLAY_CORRECTIONS = (
    {
        "on": "2026-12-17",
        "what": "A condor whose two sides stop in the same tick is closed with its exit time and the "
        "per-side-stop reason (#2140). Before, it was left without an exit time, so every closed-trade "
        "reader dropped it and its loss read as zero. Only sessions where both sides stop in one "
        "minute move; they now count, and their loss is booked.",
        "why": "Item 167's walk failed to reproduce the runner on two such sessions. Its rerun on the "
        "fix paired those sessions and the other same-minute double stops, and the live baseline and "
        "every arm built on it fell by the same booked losses. The same rerun also read VIX from the "
        "new source on most sessions; that move is not this change's.",
        "decided": "user",
        "before_read": False,
    },
    {
        "on": "2026-12-22",
        "what": "A side's stop is held for one tick when one of its legs' quote spread blows out "
        "against the last tick's (#2170, `stop_blowout_multiple`). Before, a one-minute quote "
        "blowout could trigger a stop at a cost the market never offered; now the side is checked "
        "again on the next tick.",
        "why": "Item 72's rerun showed a condor stopped on both sides in one minute on a quote "
        "blowout, and a count over the stores found such stops on SPX as well as XSP. Item 42's and "
        "item 50's reruns on the change moved their results and changed no verdict.",
        "decided": "user",
        "before_read": False,
    },
)
