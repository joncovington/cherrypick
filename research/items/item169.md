# 169. MEIC's bp-10k paper arm skipping sessions that open at a high IV percentile

*Source: the owner, 2026-12-22, reading MEIC's trade report by IV percentile at entry. Declared here
before any replay reads the question. The owner took the gate's form and the judged arm on
2026-12-22.*

**What was seen first, said out loud.** All of it is paper's own ledger, read in chat on 2026-12-22.
- **The read that raised it.** In the current era, pooled over the regular arms, every loss came from
  trades entered at an IV percentile of 0.75 or more. By arm, nearly all of it was `bp-5k`, `bp-10k` and
  `bp-25k`. Each made money below 0.75. The pm1400 arms, `live-shadow` and `live-plus-otmfloor` made
  money above it.
- **How thin it is.** Four sessions (2026-11-19, 11-20, 11-25 and 12-14) lost more than the whole
  high-IV total, and the other high-IV sessions together came out slightly ahead. The threshold 0.75 is
  one of the report's band edges, picked from the spread of paper's entries, and was chosen as the
  gate after the losses were seen.
- **The paper number is not this study's.** Paper records the broker's IV percentile. History has none,
  so this study reads VIX against its own past year (below). The two need not agree.

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` on an iron-condor entry filter names
items 41 and 44 (the stabilization gate, both failed), 111 (MEIC's live rule with its OTM floors) and
150 (item 98's published 10:30 condor). None gates on the level of implied volatility. Item 124 entered
a put spread only when the prior VIX close was above 18, the other way round, on another structure.

- **Question:** over every session the full set's store holds from 2020, does MEIC's `bp-10k` arm lose
  money on the sessions that open at a high IV percentile, and does the arm that skips them earn more
  than the bill on its buying power and survive its worst year?
- **Where the edge would live:** **regime avoidance.** A high IV percentile means the market is pricing
  more movement than it has over most of the past year. The bp arms sell many condors a session and
  hold them all to expiry with no stop. On a session that moves as much as it is priced to, or more,
  every condor sold that day loses together. **What would falsify it:** the skipped sessions' mean net
  is not below zero at t of 2, or is not below zero in each half; or the gated arm fails the capital or
  tail bar.
- **The arms** (MEIC's own engine over the full set's 60 s SPX store, one run): `bp-5k`, `bp-10k` and
  `bp-25k` as the machine's registry holds them: entries 10:00-14:30, the leg-sign rule, the credit
  floor, a buying-power cap of $5,000, $10,000 and $25,000 with spacing scaled to it, every condor held
  to expiry. The script refuses to run if any of them stops a side, changes its cap, trades a second
  symbol or moves its window.
- **The gate (the owner's call, 2026-12-22):** a session's IV percentile is the share of the 252 Cboe
  VIX closes before it that sit strictly below its Cboe VIX open (the close where the open is missing,
  as MEIC's replay reads it). A session at or above 0.75 is skipped whole. It is known at the open,
  half an hour before the window. It is a session gate, not a tick gate, because the full set's store
  holds intraday VIX only from 2026-08-24: a tick gate would read the open on most sessions and live VIX
  on the last few months. **Why it can be read from one replay:** each condor expires on the day it is
  entered, so nothing an arm does on one session reaches the next. The skipping arm is the replayed arm
  with the skipped sessions left out, exactly.
- **Judged: `skip-bp-10k` alone (the owner's call, 2026-12-22).** The three arms trade the same
  sessions, so they are one observation. `skip-bp-5k` and `skip-bp-25k`, and the three ungated arms,
  are reported beside it, never judged.
- **The observation:** one session the arm entered. Its return is the session's net over the buying
  power its condors held, less the 3-month bill for a day.
- **Window, one read:** every complete session the full set's SPX store holds from 2020-01-03 to the
  last one stored when the study runs, `splits: []`. **It includes the paper sessions that raised the
  question, said out loud (the owner's call, 2026-12-22):** the bp arms have traded paper since
  2026-09-29, and those sessions, 11-20 among them, are in the window. The same read over the sessions
  before 2026-09-29 alone is reported beside the verdict, never judged, so a pass that leans on them
  shows.
- **The bars** (`RULE` in the script), on `skip-bp-10k`, every one must hold:
  - **capital:** the mean return above zero with a one-sided t of 2 or more.
  - **tail:** the 99th-percentile one-year drawdown of a bootstrap of the sessions (10,000 resamples,
    seed 169) under two years of mean return (`tail.max_ratio` 2.0).
  - **delta:** not applicable; a condor centred on spot carries little net delta.
  - Fewer than 200 sessions is no verdict.
- **The gate's rule** (`GATE`): over the sessions `bp-10k` entered and the gate skips, the mean session
  net below zero with a one-sided t of 2 or more, and below zero in each half either side of
  2023-07-01, the date items 160 and 168 cut this store's halves at. Fewer than 100 skipped sessions,
  or fewer than 30 in either half, is no verdict. A pass needs the bars and the gate's rule.
- **Coverage floor:** more than 5% of the store's complete sessions refused by the replay is no verdict.
  A session with no VIX open or fewer than 252 closes before it has no percentile and is kept.
- **Minimum detectable effect:** reported beside the verdict (`planned_mde`, core's `robustness`) from
  the spread of the skipped sessions' nets, so a no verdict reads "no loss larger than X".
- **Paired:** the gated arm is the base on every session but the skipped ones, so the comparison is the
  base's own skipped sessions, the same trades.
- **Name split (B9):** does not apply. One underlying.
- **Costs:** the replay's own fees and the suite's slippage model, as every MEIC study from 2026-11-07.
- **Reported beside, never judged:** the three ungated arms and `skip-bp-5k` and `skip-bp-25k` on the
  kit's report; each base arm's skipped sessions; the gate at 0.65 and 0.85 (the neighbours); the
  skipped sessions by MEIC's VIX band at the prior close; the gate's read over the sessions before
  2026-09-29 alone; how many sessions were skipped and how many
  had no percentile; the kit's own lines (each arm year by year, by VIX band, SPY's tail).
- **Rivals:** see the register row.
- **Declared limits (B11):**
  - IV percentile here is VIX against its own past year, standing in for the broker's SPX IV
    percentile that paper records. A pass says VIX's percentile works as a gate, not the broker's.
  - The gate reads the open only. A session that turns volatile after the open is not skipped.
  - One-minute samples, as every 60 s study.
  - MEIC history has not passed validation, so a pass is provisional.
- **Forward check:** none at declaration. A pass proposes a paper arm with its forward block; nothing
  changes live by itself.
- **Data:** the full set's 60 s SPX store (`SPX-60s-full.db`) and Cboe's daily VIX file, nothing
  fetched. The register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **A pass:** a paper arm in MEIC, `bp-10k` with this gate, at a declared boundary with its forward
    check. The other bp arms stay as they are until it reads.
  - **A fail or no verdict:** IV percentile stays a report band for MEIC, and no gate is built on it.

```register-row
{
  "title": "MEIC's bp-10k paper arm skipping sessions that open at a high IV percentile",
  "legacy": false,
  "setup": "entry-filter",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "0dte",
  "measure": "every complete session the full set's 60 s SPX store holds from 2020-01-03, MEIC's bp-5k, bp-10k and bp-25k paper arms (10:00-14:30, leg-sign rule, credit floor, buying-power caps with scaled spacing, held to expiry) replayed by MEIC's own engine; a session whose Cboe VIX open is at or above the 0.75 share of the prior 252 VIX closes is skipped whole; skip-bp-10k judged on session net over buying power, and bp-10k's skipped sessions judged on their own net",
  "expected": "the sessions that open at a high IV percentile are the ones that move enough to sink every condor sold that day together, so skipping them raises what the arm keeps",
  "sample": "one run from 2020-01-03 to the last stored session, no split, judged once; the window holds the paper sessions from 2026-09-29 that raised the question, and the read before them is reported beside; < 200 sessions = no verdict; < 100 skipped sessions, or < 30 in either half, = no verdict; > 5% of sessions refused by the replay = no verdict; the threshold was chosen after paper's losses were seen; the other bp arms, the ungated arms and thresholds 0.65 and 0.85 reported beside, never judged",
  "rule": "RULE: splits [], the kit's capital and tail bars on skip-bp-10k, no delta bar, t bar 2, min 200 sessions, tail a year at the sample's rate, 10,000 resamples, seed 169, tail.max_ratio 2.0; coverage max skipped share 0.05; GATE: bp-10k's skipped sessions' mean net below zero at t of -2 or less over the window and below zero in each half either side of 2023-07-01, min 100 skipped sessions and 30 in each half; a pass needs both",
  "mechanism": "a high IV percentile prices more movement than most of the past year; arms that sell many condors a session and hold them to expiry lose on all of them together on a session that moves that much",
  "card": {
    "purpose": "Test whether MEIC's buying-power arms should stay out of sessions that open with volatility high against its past year, as paper's losses suggest.",
    "hypothesis": "The bp-10k arm loses money on sessions that open at a high IV percentile, and the same arm skipping them earns more than the bill on its buying power and survives its worst year.",
    "hope": "The skipped sessions lose in both halves of the window, so MEIC gets a simple open-of-day gate for its high-entry arms.",
    "if_pass": "MEIC gets a paper arm, bp-10k with the gate, at a declared boundary with its forward check; nothing changes live.",
    "if_fail": "IV percentile stays a report band for MEIC, and no gate is built on it."
  },
  "rivals": [
    {"explanation": "a few crash sessions carry it, as four carried paper's", "check": "the skipped sessions must lose in each half either side of 2023-07-01, with at least 100 of them and 30 in each half"},
    {"explanation": "it is the level of VIX, not where it stands against its past year", "check": "the skipped sessions reported by MEIC's VIX band at the prior close; a loss carried by one band is said so in the verdict"},
    {"explanation": "the threshold was picked after seeing paper's losses, and the window holds those sessions", "check": "said out loud; 0.65 and 0.85 reported beside; the read before 2026-09-29 alone reported beside; a pass is provisional until a forward check on paper"},
    {"explanation": "holding to expiry is the cause, not the volatility: the stopped pm1400 arms made money at high IV", "check": "the gate is judged on the bp arms as they stand; an exit change is a separate item"},
    {"explanation": "the gated arm only looks better because it trades less", "check": "the kit's capital bar reads return on the buying power actually held, and the tail bar the worst year"}
  ],
  "scripts": [
    "packages/backtest/scripts/meic_bp_ivpct_skip_item169.py"
  ],
  "tests": [
    "packages/backtest/tests/test_meic_bp_ivpct_skip_item169_script.py"
  ],
  "results": []
}
```
