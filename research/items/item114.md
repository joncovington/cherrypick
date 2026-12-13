# 114. MEIC's condor centred below spot: does a 16-delta condor whose put sits further out than its call earn more than one centred at spot, entered in the same hour?

*Source: the user, 2026-12-02, reading MEIC's paper regime cuts for patterns. Declared here before
any replay reads the question.*

**What was seen first, said out loud.** Everything below is paper's own ledger, read in chat on
2026-12-02. No vendor history has been split by centre offset, so both windows are unseen for this
question.
- **The read that raised it.** Era from 2026-11-03 (20 sessions): in `bp-10k` and `bp-25k`, entries
  whose condor sat below spot did better per trade than entries at spot on the same day, in 12 of 13
  and 13 of 14 sessions (sign test p 0.003 and 0.002). `control` leaned the same way (12 of 16), and
  so did `bp-5k` (8 of 10). These arms trade the same sessions, so it is one observation, not four. It
  was one of 43 paired tests in that artifact, 5 of them below 0.10 against 4.3 expected by chance,
  and was picked as the cleanest after reading them.
- **The era before.** From 2026-08-21 to 10-16, `control`'s below-spot entries beat its at-spot ones
  in 20 of 29 sessions (p 0.06). Paper then chose strikes by the feed's delta, so the two eras do not
  pick strikes the same way. The trend and GEX splits read at the same time reversed between these
  eras. This one did not.
- **When it happens.** In `bp-25k` this era, 61 of its 93 below-spot entries came in the 10:00 hour,
  and almost none after 13:00. Live's 14:00 rule entered at spot in every session but one, which sat
  above. So this is a morning shape, and a filter on live's afternoon condor would have nothing to
  act on. That is why no rule on live is judged here.
- **How near the line.** 454 of 663 below-spot entries across `control`, `bp-10k` and `bp-25k` sat
  within one strike step (2.5 points) of the threshold, where the five-point grid alone can decide
  the class.

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names items 41 and 44, both failed
(the stabilization entry gate, which waits for flat five-minute bars). Their mechanism was the bars'
motion; this one is the condor's shape at the entry tick. Item 111 (open) also reads the shorts'
distance from spot, but per side against a fixed share of spot, on live's afternoon rule; this
reads the two sides against each other, on a morning-heavy sample. The two share no arm.

**How the centre comes about.** MEIC picks each short by delta on its own side, so where the
condor's centre lands is not chosen: it follows from the smile at that tick, and from the strike
grid. The offset is `((short put + short call) / 2 - spot) / spot`, recorded on every entry as
`entry_center_offset_value` (`regime._classify_center_offset`). **Below** means under -0.10%
(paper's `regime_center_offset_pct`, never tuned); **at** means within 0.10% either way. Below spot
means the 16-delta put sits further from spot than the 16-delta call: more room on the put side,
less on the call side.

- **Question:** when the 16-delta condor's centre sits below spot at the entry tick, does it earn
  more than one centred at spot, entered in the same session and hour?
- **Where the edge would live:** the **skew**. The 16-delta put lands far from spot when downside
  protection is priced steeply against upside, so per point of room the put side collects more
  premium than it pays out intraday. A condor built then collects it from further away.
- **The arm, `sampler`:** MEIC's own engine over the 60 s vendor store, with `pm-200`'s strikes,
  credit floor, call-delta ceilings and 2x per-side stop. Between 10:00 and 14:30 it enters a
  condor whenever those gates allow and at least ten minutes have passed since its last entry (a
  refused tick waits for the next), with no overlap or buying-power cap. It samples
  entries: no one would trade it as a rule. It records the offset itself, so MEIC gains no code.
- **The observation:** one session-hour cell holding at least one `below` and one `at` entry. Its
  value is the cell's mean net per trade of `below` less that of `at`. A session's cells are averaged
  into one value. Pairing within the hour, not the day, takes out the time of day (rival 2).
- **The rule, all must hold:**
  - the mean of the session values has t at least 2.0;
  - it is positive in each time-half of the design window;
  - it is positive among sessions that closed above their open and among sessions that closed below
    it, each read on its own (rival 1). The open is the session's first spot sample in the store, the
    close its settlement close there; a session that closed exactly at its open is in neither;
  - it is positive when `below` keeps only entries whose midpoint sits more than 2.5 points (half a
    strike step) further below spot than the threshold, compared in points as offset x entry spot,
    against the same cells' `at` entries (rival 4);
  - it stays positive with fees and slippage at 1.5x;
  - at least 100 sessions hold a cell, and at least 30 in each of the three subsets (up-closing,
    down-closing, beyond the step), or no verdict.
- **Windows, two runs:** design 2022-05-16 to 2025-06-30, holdout 2025-07-01 to 2026-10-12 (the
  backtest's declared windows), over `SPX-60s.db`; no fetch. The holdout is replayed only after a
  design pass, judged on the same checks without the halves, with at least 50 sessions holding a cell
  and 15 in each subset, or no verdict. A pass needs both.
- **Two runs, not one cut at a split, said out loud.** The one-run rule (2026-11-14) cannot hold on
  MEIC's runner: a run reaching the holdout's dates spends them for its spec before any design
  verdict exists, and the spend guard (`tests/test_holdout_spend_guard.py`) refuses a script that
  spends without a design pass on record. So the holdout run is its own, queued by hand after a
  design pass, and spends `sampler`'s holdout alone.
- **Reported, never judged:**
  - `above` against `at`, and thresholds 0.05% and 0.20% (the neighbours);
  - by VIX tercile at the prior close, by year and by entry hour;
  - the share of `below` entries within one strike step of the threshold;
  - the kit's three bars on `sampler` as a whole, for context only.
- **Rival explanations, each with its check:**
  1. *Down days:* a condor with more put room loses less in a selloff, so a sample whose losses came
     on down days favours it, which is the paper era's character. **Check:** the effect must hold
     among up-closing and down-closing sessions apart.
  2. *Time of day:* below-spot entries cluster in the morning, and strike distance and the smile
     both change through the day. **Check:** cells are session-hours.
  3. *Volatility level:* a wider smile in points comes with higher implied vol. **Check:** reported
     by VIX tercile; a pass carried by one tercile is said so in the verdict.
  4. *Strike rounding:* most below-spot entries sit within a strike step of the line. **Check:** the
     effect must hold on entries more than one step past it.
  5. *Picked from many:* one cell of a 43-test read. **Check:** an unseen design window, then the
     holdout.
- **Declared limits:**
  - MEIC history has not passed validation, so a pass is provisional.
  - The replay ticks once a minute; an offset that crosses between minutes is missed.
  - The centre reads the shorts only; wings are fixed width.
  - Delta is computed from mids (`core.chaindelta`) on every history session.
- **Minimum detectable effect:** computed from the design run's spread of session values and
  stated beside the verdict, so a no verdict reads "no effect larger than X".
- **Data and results:** `packages/backtest/scripts/meic_center_offset_item114.py`, queued with
  `run.py queue-chain` after its smoke; the holdout queued by hand after a design pass. Replayed through `runner.run`, so an interrupted run resumes.
  Licensed: results stay under `~/.cherrypick/data/backtest/results/research/item114/`, and this plan
  records the verdict without figures.
- **Decides:**
  - **A fail or no verdict:** the paper split was the era's down days, rounding or noise. Centre
    offset stays a descriptive cut, and nothing is built on it.
  - **A pass in both parts:** the shape carries information. Next is a new item declaring an entry
    rule that uses it, judged on item 111's efficiency bar. That rule cannot be live's 14:00 condor,
    which is almost never below spot. Nothing changes in paper or live by itself.

```register-row
{
  "title": "MEIC's condor centred below spot: does a 16-delta condor whose put sits further out than its call earn more than one centred at spot, entered in the same hour?",
  "legacy": false,
  "setup": "entry-filter",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "0dte",
  "measure": "per session-hour cell, mean net per trade of entries whose 16-delta condor centre sits more than 0.10% below spot less that of entries centred within 0.10% of spot, in a sampler arm entering 10:00-14:30 whenever its gates allow, at least ten minutes apart on pm-200's strikes, gates and 2x per-side stop; a session's cells averaged into one value",
  "expected": "below-centred entries earn more than at-spot entries of the same session-hour, in up and down sessions alike and beyond strike rounding",
  "sample": "design 2022-05-16..2025-06-30 over the 60 s vendor store, unseen for this question; holdout 2025-07-01..2026-10-12, a second run only after a design pass (the runner spends a holdout before any verdict, so one run cut at a split cannot hold); the question came from paper's regime cuts (2026-11-03..12-02, leaning the same way 08-21..10-16), not part of either window; MEIC history unvalidated; design < 100 sessions holding a cell or < 30 in a subset = no verdict; holdout < 50 or < 15",
  "rule": "All must hold: mean of session values t >= 2.0; positive in each design half; positive among up-closing and among down-closing sessions apart (open = first stored spot sample, close = settlement close, unchanged sessions in neither); positive with below restricted to midpoints more than 2.5 points further below spot than the threshold (offset x entry spot); positive at 1.5x fees and slippage; >= 100 sessions holding a cell and >= 30 in each subset. Holdout: the same checks without the halves, >= 50 sessions and >= 15 a subset. Reported, never judged: above against at, thresholds 0.05% and 0.20%, VIX terciles, years, entry hours, the share within one strike step, the kit's three bars on sampler",
  "mechanism": "MEIC picks each short by delta, so a centre below spot means the 16-delta put sits further out than the 16-delta call: downside is priced steeply against upside, and the put side collects more premium per point of room than it pays out intraday",
  "rivals": [
    {
      "explanation": "down days: more put room loses less in a selloff",
      "check": "must hold among up-closing and down-closing sessions apart"
    },
    {
      "explanation": "time of day: below-spot entries cluster in the morning",
      "check": "cells are session-hours, never whole sessions"
    },
    {
      "explanation": "volatility level",
      "check": "reported by VIX tercile; a pass carried by one tercile is said so"
    },
    {
      "explanation": "strike rounding on the five-point grid",
      "check": "must hold on entries more than one strike step past the threshold"
    },
    {
      "explanation": "picked from many paired tests",
      "check": "an unseen design window, then the holdout"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/meic_center_offset_item114.py"
  ],
  "tests": [
    "packages/backtest/tests/test_meic_center_offset_item114_script.py"
  ],
  "retest": null,
  "retest_note": "A pass declares no forward check: it leads to a new item declaring an entry rule, which carries its own."
}
```
