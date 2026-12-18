# 168. A late defense butterfly on MEIC's live condor: bought from 15:00 at three quarters of the way to a short, priced by its own width

*Source: item 167's result (local), read by the owner on 2026-12-17. Item 167 bought the fly at halfway
to a short and capped it under the condor's credit. The trigger then fired on most sessions, so the
uncapped fly was a standing hedge, and the cap refused almost every fly, so the capped one was barely
tested; its verdict was no verdict for a recording fault in the replay (two sessions, below). The owner
asked for the design loosened and took the calls below on 2026-12-17. Declared before any of it is run.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names no rejected row. **A retest of
item 167, said out loud:** the same base, store, window, walk, fly pricing and settlement, read again
with a new trigger, a new cap and two judged placements. Item 167 is open (no verdict); its own
uncapped and beside arms were read before this was declared, and those reads chose this design. So a
pass here is provisional until a forward check. Items 149, 154 and 163 read MEIC's `live` on these
sessions too.

- **Question:** on every session the full set's store holds from 2020, does MEIC's live condor with a
  defense butterfly, bought at the first minute from 15:00 that spot is three quarters of the way from
  the entry to a short and only for under a tenth of the fly's wing width, earn more than the bill on
  its buying power, earn back a bad year within two, and beat the same condor alone session by session?
- **Where the edge would live:** **payoff shaping on the losing tail**, as item 167's, bought only when
  the threat is late and close, so the fly is cheap (little time left) and is bought on the sessions
  most likely to run through the short. **What would falsify it:** the overlay's paired net over
  `live` is not above zero at t of 2, or not above zero in each half; or it fails the capital or tail
  bar.
- **The arms** (MEIC's own engine over the full set's 60 s SPX store, one run):
  - **`live`** and **`hold`** (the bases, reported, never judged): item 167's, built on `pm-200` by
    item 167's own code. The script refuses to run if `pm-200` no longer stops at 2x a side.
  - **The walk:** item 167's, by MEIC's own `paper.evaluate_open_trade`. A session whose walked net
    differs from the runner's by more than a cent is a mismatch; one mismatch leaves both judged arms
    with no verdict.
  - **The trigger (`late75`):** the first minute at or after 15:00 at which, after that minute's stop
    decision, a side is still open and spot is at or past three quarters of the way from the entry spot
    to that side's short. A side that stops in that minute is not defended. One defense a session.
  - **The fly:** item 167's pricing (mid plus core's slippage, core's fee for four contracts, every leg
    two-sided or the fly is unpriced and counted), held to the close through any later stop, settled at
    intrinsic on the stored close, $5 a strike in the money.
  - **The cap:** bought only if its fill per share is under 10% of its wing width (a 30-wide fly under
    $3.00); a fly over it is refused, counted, and the session is `live`'s alone.
  - **`chris` (judged):** near wing 5 points toward the money from the short, 30 wide each side.
  - **`body-toward` (judged):** body 5 points toward the money from the short, 30 wide each side.
  - **Beside, never judged:** each judged placement at caps of 5%, 7.5% and 15% of its width and with
    no cap; each judged placement on `late100` (at or through the short, from 15:00) and `any75`
    (three quarters, any minute after the fill), at the 10% cap; `wide50` and `body-inside` on the
    judged trigger and cap; `hold` with the `chris` fly.
  - **`box`, reported, never judged:** item 167's box condor centred on the spot at the first sample at
    or after 09:30 (within ten minutes), not the prior close: item 167's box sat at the prior close, so
    on a gap one short was already at the money and the order filled at once against it. 1.4 expected
    moves each side, 20 wide, resting until 15:00 at $4.00, no stop; with and without the `chris` fly
    on the judged trigger and cap.
- **The observation:** one session `live` entered. The overlay's net is `live`'s session net plus the
  fly's net (zero on a session not defended); its buying power is the condor's plus the fly's debit;
  its return is that net over that buying power less the 3-month bill for a day.
- **Window, one read:** every complete session the full set's SPX store holds from 2020-01-03 to the
  last one stored when the study runs, `splits: []`.
- **The bars** (`RULE` in the script), on each judged arm, every one must hold:
  - **capital:** the mean return above zero with a one-sided t of 2 or more, and Holm across the two
    judged arms on its p (`holm.bars: ["capital"]`, alpha 0.05).
  - **tail:** the 99th-percentile one-year drawdown of a bootstrap of the sessions (10,000 resamples,
    seed 168) under two years of mean return (`tail.max_ratio` 2.0).
  - **delta:** not applicable, as item 167's.
  - Fewer than 100 sessions is no verdict.
- **The paired rule** (`PAIRED_RULE`): each judged arm's session net less `live`'s, every session both
  entered (undefended as zero), above zero at t of 2 or more over the window and above zero in each half
  either side of 2023-07-01, at least 100 paired sessions. A pass needs the bars and the paired rule.
- **Too few flies:** fewer than 100 sessions defended under a judged arm is no verdict for that arm.
- **Coverage floor:** more than 5% of the store's complete sessions refused by the replay or with no
  stored close is no verdict; more than 10% of triggered sessions with an unpriced fly is no verdict.
- **The replay fault item 167 met:** on two sessions both sides of the condor stopped in one minute,
  MEIC's paper ledger left the trade with no exit time, and the core reader (which counts trades with
  one) booked the session at zero. The fix is MEIC's and lands before this study runs; until it does,
  the walk's check makes this study no verdict, as it made item 167's.
- **Minimum detectable effect:** reported beside the verdict (`planned_mde`), as item 167's.
- **Name split (B9):** does not apply. One underlying.
- **Costs:** as item 167's.
- **Reported beside, never judged:** every beside arm on the kit's bars and paired with its own base
  (`live` for the overlays, `hold` for `hold`'s fly, `box` for the box's fly); for every overlay,
  sessions defended, not threatened, unpriced, and over the cap; the walk's mismatches, sessions with no
  stored close, why box sessions were not entered; the kit's own lines (SPY's tail, each arm by MEIC's
  VIX band).
- **Rivals:** see the register row.
- **Declared limits (B11):**
  - One-minute samples; the fly filled at mid plus the slippage model at the trigger minute only, never
    tried again.
  - The fly has an hour at most; a threat before 15:00 that turns back is not defended (`any75` reads
    it beside).
  - The trader's discretion is not modeled, as item 167's.
- **Forward check:** none at declaration. A pass proposes a paper arm with its forward block; nothing
  changes live by itself.
- **Data:** the full set's 60 s SPX store (`SPX-60s-full.db`), nothing fetched. The register, the
  Result and every result file stay under the home's data directory.
- **Decides:**
  - **A pass:** a paper arm in MEIC with the passing defense, at a declared boundary with its forward
    check.
  - **A fail or no verdict for both:** the defense butterfly is closed as a rule for MEIC.

```register-row
{
  "title": "A late defense butterfly on MEIC's live condor: bought from 15:00 at three quarters of the way to a short, priced by its own width",
  "legacy": false,
  "setup": "leg-management",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "0dte",
  "measure": "every complete session the full set's 60 s SPX store holds from 2020-01-03, MEIC's live rule (pm-200, 14:00-14:30, one condor, 2x per-side stop resting) replayed by its own engine; at the first minute from 15:00 a side is still open and spot is three quarters of the way from the entry spot to its short, a fly on that side (chris: near wing 5 toward the money, 30 wide; body-toward: body 5 toward the money, 30 wide) bought at mid plus core's slippage only if it costs under a tenth of its wing width, held to the close and settled at intrinsic; read on the session net of condor plus fly over the condor's buying power plus the fly's debit, and paired against live alone",
  "expected": "bought late and close, the fly is cheap and lands on the sessions most likely to run through the short, so it turns more full losses into small ones than its debit costs on the sessions that turn back",
  "sample": "one run from 2020-01-03 to the last stored session, no split, judged once; < 100 sessions = no verdict; < 100 sessions defended per judged arm = no verdict; a session the walk does not reproduce to the cent = no verdict; other caps, triggers and placements, the no-stop condor and the box condor centred on the open reported beside, never judged",
  "rule": "RULE: splits [], the kit's capital and tail bars on chris and body-toward, Holm across the two on capital (alpha 0.05), no delta bar, t bar 2, min 100 sessions, tail a year at the sample's rate, 10,000 resamples, seed 168, tail.max_ratio 2.0; coverage max skipped share 0.05; PAIRED_RULE: each judged arm less live above zero at t 2 over the window and above zero in each half either side of 2023-07-01, min 100 paired sessions; at least 100 sessions defended per judged arm",
  "mechanism": "a butterfly bought late on the threatened side costs little with an hour left and pays most a width beyond the short, where the condor's loss is greatest, so it shapes the losing tail for the price of its debit on the sessions that recover",
  "card": {
    "purpose": "Retest item 167's defense butterfly bought later and closer to the short, with a price cap set by the fly's own width instead of the condor's credit.",
    "hypothesis": "MEIC's live condor with a late, cheap defense butterfly earns more than the bill on its buying power, survives its worst year, and beats the condor alone session by session, after costs.",
    "hope": "One of the two placements passes, so MEIC gets a mechanical defense that cuts its worst sessions for less than it costs.",
    "if_pass": "MEIC gets a paper arm with the passing defense, at a declared boundary with its forward check.",
    "if_fail": "The defense butterfly is closed as a rule for MEIC; the caps, triggers and placements read beside stay in the result for any later study."
  },
  "rivals": [
    {"explanation": "the fly costs more on the sessions that turn back than it saves on the ones that run through", "check": "the paired rule: each judged arm less live, every session both entered, undefended sessions as zero"},
    {"explanation": "the gain is one regime only", "check": "the paired rule needs a gain in each half either side of 2023-07-01; each arm reported by VIX band"},
    {"explanation": "the design was chosen after reading item 167's beside arms, so a pass is partly the look", "check": "said out loud as a retest; a pass is provisional until a forward check on paper"},
    {"explanation": "the cap or the trigger leaves too few flies to test", "check": "fewer than 100 sessions defended per judged arm is no verdict; other caps and triggers reported beside"},
    {"explanation": "two placements give two chances to pass", "check": "Holm across the two on the capital bar"},
    {"explanation": "the defense only helps because MEIC's stop already cut the loss", "check": "hold, the no-stop condor, with the chris fly reported beside"},
    {"explanation": "costs: four more contracts and settlement fees", "check": "every fly net after core's fee, core's slippage and $5 a strike in the money"}
  ],
  "scripts": [
    "packages/backtest/scripts/meic_defense_fly_late_item168.py"
  ],
  "tests": [
    "packages/backtest/tests/test_meic_defense_fly_late_item168_script.py"
  ],
  "results": []
}
```
