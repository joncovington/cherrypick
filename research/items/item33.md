# 33. MEIC on Fed decision days: does entering at the 14:00 statement cost more than other days?

*Source: the user, 2026-10-30, asking whether gates could make the studies perform better, then for
outside sources. The published pre-FOMC drift (Lucca and Moench, 2015) largely disappeared after 2015,
so it is not used as a direction signal. This item takes a different mechanism: the Fed's statement
is released at 14:00 ET, the minute MEIC's live rule starts entering, and the press conference
follows at 14:30. **Look-alikes, said out loud.** Item 24 tested the entry slot and closed it; the
MEIC VIX-expiry gate (2026-10-21) found no edge; items 23 and 24 found no lever larger than the
sample could see. **Seen before declaring:** `pm-200`'s replay over both windows, in aggregate only.
Its sessions have never been split by Fed day.*

- **Question:** on scheduled FOMC decision days, does `pm-200` (the live rule: SPX, 10 wide, 16 delta,
  entering from 14:00) net less than on other days, enough that skipping those days raises its net?
- **Where the edge would live:** **avoiding a scheduled volatility release** at the moment of entry. A
  short condor opened as the statement lands takes the jump at once and the press conference's moves
  after. The premium may already price it (implied volatility rises into the release), which is what
  the test asks. **What would falsify it:** Fed-day nets no lower than other days', after costs.
- **The days:** the Fed's published calendar of scheduled FOMC decisions (unscheduled meetings are
  not counted), fetched by a script into `~/.cherrypick` as public data. **Reported, not judged:**
  CPI release days (08:30, before entry) and the days with an unscheduled Fed action.
- **Measured,** per session: `pm-200`'s net (its replay, the live rule's own engine and fills). The
  gate's effect is the mean net of Fed days against the mean of the other sessions, and the gated
  rule's whole-window net (Fed days removed) against the ungated rule's.
- **Windows:** the backtest's own over the 60-second store: **design** 2022-05-16 to 2025-06-30 (about
  25 decision days), **holdout** 2025-07-01 to 2026-10-12 (about 10). **The untouched check:** every
  scheduled decision day from 2026-11-01 on, in the paper and live ledgers.
- **Pass-or-fail rule,** in the design window:
  - the mean Fed-day net below zero, and below the other sessions' mean, with a one-sided
    permutation p under 0.05 (the Fed-day label redrawn at random over the window's sessions,
    10,000 draws, seeded);
  - below the other sessions' mean in each half of the window;
  - then, in the holdout, the Fed-day mean below the other sessions' mean.
  - Fewer than 20 Fed days in the design window is no verdict.
- **Minimum detectable effect (B12):** with about 25 Fed days against a session spread of several
  hundred dollars, only a Fed-day loss of roughly the size of a typical losing session is
  detectable. A fail reads "no Fed-day cost that large", not "Fed days are safe".
- **Rival explanations, each with its check:**
  - *Fed days fall in volatile months anyway:* the permutation draws from the same window; the result
    is also reported against the five sessions either side of each Fed day.
  - *One meeting or one year:* both halves; the result without the worst Fed day reported.
  - *Replay not yet trusted:* MEIC's replay is provisional until validation unlocks (row 46, not
    before 2026-11-09). This item runs after that unlock, or is recorded as provisional.
- **Declared limits (B11):** 60-second ticks; entries and stops by the replay's fill model; about 35 Fed
  days in all, so the holdout alone cannot confirm a small effect.
- **Data:** the 60-second store, MEIC's replay, the Fed's calendar (public). Results stay under
  `~/.cherrypick/data/backtest/results/research/item33/`; this plan records the verdict without
  figures. The study is `packages/backtest/scripts/meic_fomc_item33.py`, run as `item33/study`.
- **Settled with the build, before the first read (2026-10-30, `packages/backtest/scripts/meic_fomc_item33.py`):**
  - **The arm is the live rule's single 14:00 entry,** item 23's `live-1400`, read from its stored
    design and holdout runs; the registry's `pm-200` enters every 30 minutes from 12:00 and is not
    the live rule. No replay is run and no holdout is spent by this item.
  - The Fed's scheduled decision day is the second day of each meeting, from the Fed's published
    calendar (25 in the design window, 10 in the holdout). Unscheduled actions are reported only.
    CPI dates are read from a saved list of the BLS schedule (the page refuses scripted requests);
    without it, CPI days are reported as not read.
  - The permutation redraws as many sessions as there are Fed days; the observed labelling counts as
    a draw. The halves split at the window's date midpoint; a half with no Fed day cannot pass. The
    holdout is read whatever the design shows, and a design fail stays a fail.
  - The study refuses while MEIC's history is locked unless run as provisional, which the result then
    states.
- **Decides:**
  - **A pass:** a Fed-day skip is proposed for MEIC paper at a declared boundary; live follows only on
    the user's word.
  - **A fail or no verdict:** no gate. A hand-set Fed-day skip remains the user's risk choice, labelled
    untested.
