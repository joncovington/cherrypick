# 40. Legged flies without the strand tail: a fixed stop on an uncompleted vertical, and the whole fly bought at once

*Source: the user, 2026-10-31, asking for flies variations not yet tested. flies is retired
(2026-10-19); a pass is evidence for reinstating it, which stays the user's decision. **Look-alikes,
said out loud.** The 10-17 history sweep (18 rule arms and 5 entry-credit filters, entry windows among
them) found no arm positive per trade in either half, and found that completing more flies loses
slightly more at every step: completion is a symptom, and any edge must come from the price paid.
Item 21's resting entry limits failed. The closing agent's shadow closes (2026-10-06/07) were 8 tags,
too few to read; the funded debit hedge cost more on completed trades than it saved on strands. Late
entries are not retested here: the entry-window arms covered them. **Seen before declaring:** the
design-window control run (2026-10-17) and item 21's runs, in aggregate; no session has been split by
either rule below.*

- **Question:** does capping an uncompleted vertical's loss, or buying the whole butterfly in one order
  instead of legging into it, earn more per session than flies' `control`?
- **Where the edge would live:**
  - `strand-stop`: **payoff shaping**, removing the full-width losses on trend days that decide the
    result, at the cost of stopping verticals that would later have completed.
  - `whole-fly`: a test of **where the price paid comes from**. Legging sells the vertical first and
    buys the completing vertical later, hoping to finish at a net credit; a whole fly pays the fly's
    market price and carries no strand. If the whole fly does as well, legging buys nothing but risk.
- **The arms**, each beside `control` on the same sessions (`control` runs beside every arm, as the
  runner does):
  - `strand-stop`: `control`, plus: a vertical not yet completed is closed at the first tick its cost
    to buy back reaches the credit plus half the vertical's maximum loss (the width less the credit),
    that is, the first tick its loss is half its maximum, at the natural with the module's slippage and
    fees. One fraction, fixed here; no grid.
  - `whole-fly`: at each tick `control` would sell its vertical, buy instead the butterfly `control`
    would complete to (the same body and wings), in one order at mid less the module's entry
    concession, held to settlement. No legging, no completion step.
- **Measured,** per session: each arm's net (fees, slippage, settlement), and the paired difference
  against `control` on the same session.
- **Windows:** the backtest's own over the 60-second store: design 2022-05-16 to 2025-06-30, holdout
  2025-07-01 to 2026-10-12, read once after a design pass. **Provisional:** flies' replay cannot be
  validated (validation needs 10 sessions of paper's book; paper stopped at 5 when flies was retired),
  so both readings are provisional, as items 21 and 23 were, and the result says so.
- **Pass-or-fail rule,** per arm, in the design window:
  - the mean paired difference against `control` above zero with a stationary-bootstrap one-sided
    95% lower bound above zero (sessions, mean block 5, 20,000 resamples, seeded), Holm across the two;
  - the arm's own mean net per session above zero (beating a losing `control` is not enough);
  - both of the above in each half of the window, and at 1.5x fees and slippage;
  - then the holdout: the mean paired difference and the own mean net above zero.
  - Fewer than 300 sessions with an entry in an arm is no verdict.
- **Rival explanations, each with its check:**
  - *Fewer trades, not better ones* (`strand-stop` stops; `whole-fly` may refuse when the fly's quote is
    unusable): sessions and entries per arm reported beside every figure.
  - *One trend regime:* both halves; the result without the five worst `control` sessions reported.
  - *Costs read too kindly:* the 1.5x stress; the whole fly's four legs pay four legs of fees at once.
  - *The stop fires on noise:* the stop's fires and how many of the stopped verticals `control`
    completed later, reported.
- **Minimum detectable effect (B12):** from the design window's own spread of paired session
  differences, recorded locally before the holdout is read.
- **Declared limits (B11):** 60-second ticks; fills under the runner's fill model; a provisional replay;
  the whole fly's fill at mid less the concession, not a resting order's path.
- **Data and the run:** the 60-second store; the arms registered in flies' `engine.ARMS` (in no config,
  as item 21's), run by `python -m cherrypick.backtest run flies --arms strand-stop,whole-fly --window
  design --cadence 60 --provisional`, then the holdout with `--unvalidated-holdout`. Results stay under
  `~/.cherrypick/data/backtest/results/research/item40/`; this plan records the verdict without figures.
- **Decides:** a pass is evidence for reinstating flies with that arm, paper first, the user's decision;
  a fail closes these two levers, and with the 10-17 sweep leaves no tested way round the strand.
- **Settled with the build, before the first read (2026-10-31, `packages/backtest/scripts/flies_item40.py`, flies
  `engine.strand_stop_*` and `evaluate_whole_fly`).** Nothing below has read an outcome.
  - **The stop's rule was corrected on 2026-10-31, before any read.** The declaration first said three
    times the credit received. That is a buy-back cost above the 5-point width for any credit over a
    third of the width (about 1.67), and `control` enters at 1.00 to 3.00, so it could not fire on most
    entries. It is now half the maximum loss (`strand_stop: {"max_loss_fraction": 0.5}`), reachable at
    every credit. The number of fires is reported beside the verdict; an arm whose stop never fired
    equals `control` on every session and says nothing, which the runner's `no_exposure` flag shows.
  - **The stop's price** is the natural (the short's ask less the long's bid, `close_tags.natural_close`),
    which already concedes the whole spread, so no slippage fraction is added on top; mid to natural is
    recorded as the slippage measure. Fees are the vertical's close (two legs, one sold) on top of its
    open. It is checked after the completion step on the same tick, so a vertical that completes on the
    tick its loss is over the stop is a fly, not a stop. The closed row is written settled, with
    `close_tag_source = 'stop'`, nothing to settle and no exercise fee.
  - **A stop frees its position slot but not its centre.** `max_positions` counts open positions, so a
    stopped vertical lets the arm enter again where `control` could not; the duplicate-structure rule
    still sees its centre. This is part of the arm, and is why the stopped verticals' later effect on
    entries is reported as entries per arm.
  - **The whole fly's price** is flies' own `fly_debit`: the fly's mid plus the slippage fraction on all
    four leg-spreads, the entry concession paid on a debit (what "mid less the concession" means as a net
    credit), with `fly_open_fee`, four legs at once. It books on the ticks `control`'s entry gates admit
    (window, caps, centre, side, credit floor and ceiling, cadence, duplicate and sign rules), and it is
    refused, without spending the cadence slot, when any of the three strikes has no quote or the
    price is not positive. Its ledger rows are `entry_mode = 'whole_fly'`, kind fly, never completed;
    the backtest's outcome label for a fly reads "completed" for them.
  - **The sessions** are every replayed session for both arms and `control`; a session with no entry
    nets zero. The paired difference, the own mean net and the bootstrap run over all of them. "With an
    entry" (the 300 floor) counts sessions where the arm held at least one trade.
  - **Holm and the bootstrap.** The p-value is the add-one share of stationary-bootstrap resample means at
    or below zero, and Holm at 0.05 across the two arms is applied once, to the whole design window. The
    halves and the 1.5x stress each require the paired difference's 95% lower bound and the own mean above
    zero, without a second Holm. The stress charges half again on fees (settlement included) and on the
    slippage the fills conceded, read from each session's ledger; a session whose ledger is missing is
    counted and reads zero slippage.
  - **The holdout** is read once, only for an arm that passed the design window, and then needs the mean
    paired difference and the own mean above zero. An arm that passed the design waits as "no verdict"
    until its holdout is read. A design rerun starts `results.json` over.
  - **The minimum detectable effect** is written in `results.json` from the design window's spread of
    paired differences, at the design window's sessions and at 320 for the holdout, before the holdout
    is read.
