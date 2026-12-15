# 42. The break-even condor at its own wing widths, with and without the stabilization gate

*Source: the user, 2026-10-31, choosing "both, in order" over testing at 10 points alone. The
strategy's 25–40-point wings need strikes the vendor store does not hold. Declared here before the
store is fetched or any of it is run.*

- **Question:** does the break-even condor as he describes it (research/breakeven-condor.md, the
  `be-hourly-1x` arm) earn after costs, and does the stabilization gate improve it?
- **Where the edge would live:** **premium**, for the condor: hourly 12-delta condors whose
  per-side stop at the whole credit turns one tested side into a near-flat trade, so the edge is
  surviving trades outweighing double stops (his ~8%). **Timing**, for the gate, as item 41.
- **Look-alikes:** item 41 (the same gate at 10 points); items 23 and 24 (MEIC's live rule, which
  earns at 16 delta and 14:00); the 10-18 condor study; `be-hourly-1x`'s paper run from 2026-10-20,
  outside these windows.
- **Rival explanations, each with its check:** as item 41's (placebo `be-skip` at the gate's rate,
  both halves, 1.5× fees, Holm), plus *the wings decide, not the rule*: **Check:** `be` against item
  41's `be10` over the same sessions is reported.
- **The structure:** `be` is the `be-hourly-1x` profile exactly as the doc gives it (25, 30, 35, 40
  wing search with `equalize_credit`). **Judged:** `be` itself (own net against zero), `be-multi`
  and `be-perday` (each against `be`); if item 41's `be10` arms pass, the passing variant replaces
  the one it matches. **Reported:** `be-skip`, `control`.
- **Costs, measured, window and sample:** as item 41, over the wider store. The design window
  decides. The gate's holdout was spent by item 41, so item 42's holdout is a consistency check for
  the gated arms; for `be` alone it counts after a design pass.
- **Pass-or-fail rule:** `be`: own mean net above zero with a one-sided t above 2, positive in both
  halves, still positive at 1.5× fees. `be-multi`, `be-perday`: item 41's rule against `be`. Holm
  across the three.
- **Prerequisite, a new store:** `SPX-60s-wide`, the same 60 s SPX 0DTE fetch with
  `strikes_each_side` 40 (about 200 points either side), declared in `stores.STORES` with its
  fetch code committed, fetched over 2022-05-16..2026-10-12 as research-queue rows. The fetch is
  its own PR, and nothing is run until it lands and the store's coverage is reported (sessions,
  and the share of 12-delta shorts whose 40-point wing is inside it).
- **Settled with the build, before any read (2026-10-31):** the store is built (#744, #745) and
  fetched as research-queue row `item42/fetch-wide-store` over 2022-05-16..2026-10-30.
  `packages/backtest/scripts/meic_be_condor_item42.py --step coverage` reports that reach for the wide store and the
  plain one side by side, so what the wider fetch adds is on record; `--step study --window
  design|holdout` refuses until coverage has run and the wide store holds the window's sessions.
  `be-skip` uses item 41's measured refusal rate (the spot is the same in both stores), seed 42.
  `be10` runs beside `be` in the design window only: item 41 spent its holdout.
- **Declared limits (B11):** item 41's, less the wing limit; his 5-cent buy-back, hand-managed
  longs and dynamic stop tightening are not modelled (the doc's gaps 3, 4 and 7).
- **Decides:**
  - **`be` passes:** the break-even condor earns a place as a paper arm at a declared boundary,
    with the gate if a gated arm also passes.
  - **`be` fails:** the strategy as described does not earn after costs here, whatever the gate
    does. That is the evidence for closing it as a MEIC arm; closing it stays the user's decision.
