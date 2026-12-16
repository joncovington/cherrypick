# 160. MEIC's live rule with no credit floor at 10, 15, 20, 25 and 30 wide, by VIX band and by premium band, against live, from 2020

*Source: the owner, 2026-12-15, after reading items 43 and 50: "I don't think a floor is needed, but we
need to get an idea of what performs best in premium bands, volatility bands." The owner took the
calls: the call-delta ceiling stays on, the cells are judged, and the bands are MEIC's VIX bands and
terciles of premium, one-way cuts only. Declared here before any of it is run.*

**A retest, said out loud.** Item 43 judged 15 to 30 wide against 10 with no floor and no ceiling
(15 and 20 passed). Item 50 judged 15 and 20 wide with live's floor and ceiling against live, and
both failed. Item 56 composed the two widths tick by tick and failed in its holdout. Item 149 judged
`live` and `f15`/`f20` from 2020 on the full set's store, and all failed the bars. Items 23, 43, 50,
56, 73, 84 and 111 read 2022-05-16 to 2026-10-12 for neighboring arms. The arms here, live's rule
with only the floor removed, have never been read, and no study has judged a width by band.

**Look-alikes.** Item 43 (passed, ungated); item 50 (failed, gated); item 56 (failed); item 149
(failed); item 44 (the stabilization gate across widths).

- **Question:** with live's credit floor off and everything else as live trades it, which wing width
  earns more per session than live, overall, within each MEIC VIX band, and within each third of
  premium?
- **Where the edge would live:** **premium**, with width as payoff shaping, as item 43. The floor is a
  share of the width, so it refuses more of the wider condors; item 50 read the width with the floor
  on and failed. Here the width is read without it.
- **The arms**, all on one run of MEIC's own engine over the full set's 60 s SPX store:
  - **`live`:** item 149's: the registry's `pm-200` (16 delta, 10 wide, its credit floor and call-delta
    ceilings) entering 14:00-14:30, one condor a session, its 2x per-side stop resting at the
    broker's model. The base every cell is judged against. Reported, never judged here.
  - **`nf10`, `nf15`, `nf20`, `nf25`, `nf30`:** `live` with `min_credit_pct_of_width` and
    `low_iv_min_credit_pct_of_width` at zero and `wing_width_points` at 10, 15, 20, 25 and 30. The
    call-delta ceilings stay on.
  - The script refuses to run if `pm-200` no longer stops at 2x a side, is no longer 10 wide, has no
    credit floor, or has no call-delta ceiling.
- **The cells.** Each width is judged in eight cells, forty in all:
  - **`all`:** every session.
  - **Four VIX bands:** MEIC's own (`core.volindex.MEIC_BANDS`, read through `study.bands`), a session
    tagged by the last VIX close before it. A session before the series' first close is in none.
  - **Three premium bands:** the session's `nf10` entry credit as a share of its width, cut at the
    terciles of `nf10`'s own entries over the window. `nf10` is the key because no floor refuses it.
    A session `nf10` did not enter is in no premium band.
  - A session is in the same band for every width, so the pairs read like with like. VIX band ×
    premium band cells are not judged: they would be too thin.
- **The observation:** one session in which the arm entered within the cell. Its return is the
  session's net over the buying power its condor held, less the 3-month bill on that buying power for
  one day, item 149's measure.
- **Window, one read:** every complete session the full set's SPX store holds from 2020-01-03 to the
  last one stored when the study runs, `splits: []`, settled at the official close.
- **The bars** (`RULE` in the script), per cell, every one must hold:
  - **capital:** the mean return above zero with a one-sided t of 2 or more, Holm at 0.05 across the
    forty cells.
  - **tail:** the 99th-percentile one-year drawdown of a bootstrap of the sessions (10,000 resamples,
    seed 160, a year being the sample's own sessions a year) under two years of mean return.
  - **delta:** not applicable, as in item 149.
  - Fewer than 100 sessions entered in a cell is no verdict.
- **Against live** (`PAIRED_RULE`), also needed for a pass: over the cell's sessions either arm
  entered, a session with no entry counting at zero, the mean of the arm's net less `live`'s above
  zero at a one-sided t of 2 or more, and above zero in each half either side of 2023-07-01. Fewer
  than 100 paired sessions is no verdict. Counting no-entry sessions at zero is what makes this a
  test of the floor: a session the floor refused is live's zero against the arm's trade.
- **Coverage floor:** an arm with more than 5% of the store's complete sessions refused by the replay
  is no verdict.
- **Minimum detectable effect:** about 1,500 sessions are stored, fewer in each band; the run's own
  spread decides the smallest effect, reported with the paired lines.
- **Name split:** does not apply. One underlying.
- **Reported, never judged:**
  - `live`'s own line (sessions, net, median buying power, net over buying power);
  - per cut, the width with the most net over buying power;
  - the premium cut points, and the sessions the replay refused;
  - the kit's own lines beside every verdict: the SPY tail reference and each arm by VIX band.
- **Rival explanations, each with its check:**
  - *Paying more by risking more:* the capital bar is on the buying power the condor held, so a wider
    wing must earn its larger buying power.
  - *Entering more, not entering better:* the paired rule counts a session live skipped at zero, so
    extra entries count only if they earn.
  - *A calm stretch:* the paired difference must be above zero in both halves.
  - *Forty cells tried, one passes by chance:* Holm across the forty on the capital bar.
  - *Bands chosen after a look:* the VIX bands are MEIC's own, and the premium cuts are terciles of
    the key arm, both fixed here.
  - *The store's strike window, not the width:* the full set's store holds about 100 points either
    side of spot. The replay refuses an entry it cannot quote, and refusals are reported per arm.
- **Declared limits:**
  - The replay ticks once a minute: a stop that touches between minutes is missed, and a fill is
    priced at the minute's quotes.
  - The premium band is `nf10`'s credit share, not each width's own, so a wider arm is banded by
    what the 10-wide condor was paying that session.
  - Items 43 and 50 read 15 to 30 wide, with and without the gates, over 2022-05-16 to 2026-10-12. A
    pass is read with that in mind.
  - `live` itself failed the bars in item 149, so a cell can beat live and still fail the bars.
- **Data and results:** `packages/backtest/scripts/meic_wing_width_bands_item160.py study`, queued
  after its smoke. No fetch. Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item160/`, and the register records the verdict
  without figures.
- **Forward check:** a passing cell has no paper arm; a pass proposes one, with its `forward` block,
  on the MEIC paper ledger before anything changes live.
- **Decides:**
  - **A width passes in `all`:** a proposal to the owner to drop live's credit floor and move its
    width, at a declared boundary, after its paper forward check.
  - **A width passes only in some bands:** a proposal for a band-keyed width (wider in the bands it
    passed, live's 10 elsewhere), declared as its own item and read forward on paper first.
  - **`nf10` passes and no wider width does:** a proposal to drop the floor at 10 wide.
  - **Every cell fails:** live keeps its floor and width, and the floor-and-width question is closed
    on this store.

```register-row
{
  "title": "MEIC's live rule with no credit floor at 10, 15, 20, 25 and 30 wide, by VIX band and by premium band, against live, from 2020",
  "legacy": false,
  "setup": "wing-width",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "0dte",
  "measure": "per session entered, the session's net over the buying power its condor held, less the 3-month bill on it for a day: pm-200 entering 14:00-14:30 with its call-delta ceilings and no credit floor, at 10, 15, 20, 25 and 30 wide (nf10..nf30), each in eight cells (every session, MEIC's four VIX bands by the prior close, and terciles of nf10's credit share), and each against live session by session with a no-entry session at zero",
  "expected": "with no floor, a wider wing earns more per session than live in some or all bands and clears the bars there",
  "sample": "one run over every complete session the full set's SPX store holds from 2020-01-03, no split; items 43 and 50 read these widths over 2022-05-16 to 2026-10-12; < 100 sessions in a cell = no verdict; > 5% of the stored sessions refused = no verdict",
  "rule": "RULE: splits [], the kit's capital bar at t bar 2 with Holm at 0.05 across the forty cells, the tail bar (seed 160, 10,000 resamples) at two years of mean return, no delta bar; min 100 sessions; coverage 5%; AND PAIRED_RULE: over the cell's sessions either entered, no entry at zero, the arm's net less live's above zero at t >= 2 over the window and above zero in each half either side of 2023-07-01, min 100 paired sessions",
  "mechanism": "a wider wing collects more credit for the same short, so fees take a smaller share and the stop sits further away in dollars; live's floor, a share of the width, refuses more wide condors, so with it off the width is read alone, and the band says where it pays",
  "card": {
    "purpose": "Read which wing width works best on MEIC's live rule with the credit floor off, overall and within each volatility band and each third of premium.",
    "hypothesis": "With no floor, a wider wing beats live's ten-wide condor in some bands, or in all of them, and clears the bars there.",
    "hope": "A width, or a width per band, that beats live; or a clear answer that live's floor and width are as good as these.",
    "if_pass": "A passing width becomes a proposal to drop MEIC's floor and change its width, overall or by band, after a paper forward check.",
    "if_fail": "Live keeps its floor and ten-wide wing, and the floor-and-width question is closed on this store."
  },
  "rivals": [
    {"explanation": "paying more by risking more", "check": "the capital bar is on the buying power the condor held"},
    {"explanation": "entering more, not entering better", "check": "the paired rule counts a session live skipped at zero"},
    {"explanation": "a calm stretch", "check": "the paired difference above zero in both halves"},
    {"explanation": "forty cells tried, one passes by chance", "check": "Holm across the forty on the capital bar"},
    {"explanation": "bands chosen after a look", "check": "MEIC's own VIX bands and terciles of the key arm, fixed in the declaration"},
    {"explanation": "the store's strike window, not the width", "check": "refused sessions reported per arm; > 5% refused = no verdict"}
  ],
  "scripts": [
    "packages/backtest/scripts/meic_wing_width_bands_item160.py"
  ],
  "tests": [
    "packages/backtest/tests/test_meic_wing_width_bands_item160_script.py"
  ],
  "results": [],
  "retest": null,
  "retest_note": "Items 43 and 50 judged 15 to 30 wide ungated and gated over 2022-05-16 to 2026-10-12; this reads live's rule with only the floor off, from 2020, by band."
}
```
