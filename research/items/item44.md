# 44. The stabilization gate across wing widths 10 to 40 on MEIC's live rule

*Source: the user, 2026-10-31, after item 43 was scoped: "I do want to backtest the stabilization
gate with the wing widths up to 40 if possible". Wings past 30 need strikes the 60 s store does not
hold; item 42 already declares the wider store. Declared here before the store is fetched or any of
it is run.*

- **Questions:**
  - **(a)** at each width from 10 to 40, does the stabilization gate raise the expected value per
    session of item 43's rule?
  - **(b)** do 35- and 40-point wings beat 10 on that rule, ungated, as item 43 asks of 15–30?
- **Where the edge would live:** **timing** for (a), as item 41: a condor sold after the move has
  spent itself faces less of the remaining range. A wider wing tolerates a larger move before the
  long pays, so the gate's value may change with width; that interaction is why widths are crossed
  with it. **Premium** for (b), as item 43.
- **Look-alikes:** item 41 (the gate at 10 wide, including `live-1400-multi`, the same rule with all
  its gates); item 42 (the gate on the break-even condor at 25–40); item 43 (width without the gate,
  up to 30).
- **Rival explanations, each with its check:** item 43's for (b), the buying-power bar included;
  item 41's for (a), and:
  - *Fewer, later entries, not better-timed ones:* **Check:** `w10-skip`, `w10` refusing ticks at
    random at the gate's own refusal rate over 14:00–14:30 (measured by a plan step before the study,
    seed 44), is reported beside every gated arm. The gate reads spot only, so one placebo serves
    every width.
  - *Item 43's store, not the wider one:* **Check:** `w10` through `w30` ungated are rerun on the
    wide store, and their result against item 43's is reported; a difference beyond noise is listed
    and the wide store's arms are read first.
- **The structure:** item 43's `w10` rule, widths 10, 15, 20, 25, 30, 35 and 40.
  - `wN` is item 43's arm at width N, ungated.
  - `wN-multi` is `wN` with `stabilization_entry` on, oracle `multi`, ATR threshold, 2 bars: item
    41's `live-1400-multi` gate exactly. A gated arm that sees no stable bar in its window does not
    enter that session, and the session counts at zero.
  - **Judged, (a):** each `wN-multi` against its own `wN`, seven tests. **Judged, (b):** `w35` and
    `w40` against `w10`, two tests.
  - **Reported, never judged:** `w10-skip`, `w15`–`w30` (the store check), `live-1400`, `control`.
  - If item 41's `live-1400-multi` is still to run when this does, both run unchanged; neither's
    verdict decides the other.
- **Costs and measured:** item 43's.
- **Window and sample:** the backtest's own windows, over `SPX-60s-wide`.
  - **Design:** 2022-05-16 to 2025-06-30; it decides.
  - **Holdout:** 2025-07-01 to 2026-10-12, run straight after. For (b) it counts after a design
    pass, as item 43's. For (a) it is a consistency check only: item 41 reads the gate on this rule
    over the same dates first, so they are no longer unseen for the gate.
  - **Provisional,** as item 43. Fewer than 100 sessions in a window is no verdict.
- **Pass-or-fail rule:**
  - **(a), per gated arm:** item 41's rule against its own `wN` (paired mean above zero with a
    one-sided t above 2, positive in both halves, own net above zero and at 1.5× fees), Holm across
    the seven; and the gated arm's paired difference must exceed `w10-skip`'s against `w10` by the
    same t bar. A gate no better than its placebo fails.
  - **(b), per arm:** item 43's rule against `w10`, net over buying power included, Holm across the
    two.
- **Prerequisite, the store:** item 42's `SPX-60s-wide` (the same 60 s SPX 0DTE fetch with
  `strikes_each_side` 40, about 200 points either side), declared in `stores.STORES` with its fetch
  code, fetched over 2022-05-16..2026-10-12 as research-queue rows, in its own PR. One fetch serves
  both items. Nothing here runs until it lands and its coverage is reported: sessions, and the share
  of 14:00 16-delta shorts whose 40-point wing is inside it.
- **Declared limits (B11):** item 43's, with ~200 points of strikes in place of ~100; item 41's for
  the gate (one spot print a minute, ATR threshold only, no IV mode).
- **Name split (B9):** does not apply; one symbol.
- **Data:** the script (`packages/backtest/scripts/meic_wing_width_item44.py --step plan|study --window design|holdout`)
  is written after the store lands, in its own PR, and implements exactly the arms above. Results go
  under the backtest data directory only; this plan records the verdict.
- **Settled with the build, before any read (2026-11-01):**
  - The store's code landed (#744, #745) and its fetch is research-queue row
    `item42/fetch-wide-store`; the script is built before that fetch ends and refuses until it has.
  - A third step, `--step coverage`, comes first. It reports each store's sessions per window and the
    share of 14:00 16-delta shorts whose 40-point wing is quoted, beside the plain store's. The plan and
    study steps refuse until it shows wide sessions in their window.
  - The plan step reads the gate's refusal share over 14:00-14:30 on the wide store, five-minute
    intervals as item 41's (one shared count).
  - (a)'s placebo bar: per session, the gated arm's net less its own width's, less `w10-skip`'s net
    less `w10`'s; mean above zero and one-sided t above 2. It applies in the holdout too.
  - **The holdout reads `w10`-`w30` from item 43.** The runner spends the holdout once per arm spec,
    and a spec does not name its store, so these five arms here are item 43's specs. The holdout
    refuses until item 43's holdout result exists. Each of those arms whose holdout is already spent is
    read from the run that spent it (plain store); one whose spec has changed since is replayed here.
    In the holdout, then, (a)'s pairs at 10-30 and (b)'s base are plain-store sessions against
    wide-store gated arms; the design window's store check is what says how far that matters. The
    store check runs in the design window only.
  - `w5` is not run; item 43 reports it.
- **Decides:**
  - **An (a) pass at some width:** with item 41's verdict, a proposal to add the gate to live's rule
    at that width at a declared boundary, after MEIC validation unlocks, fresh sessions after
    2026-10-12 read first.
  - **A (b) pass:** joins item 43's pass branch; the width proposal names the widest passing arm
    only if it also beats item 43's best on net over buying power.
  - **Fails:** the gate stays off the live rule at every width, and 35–40 wings are closed for it.
