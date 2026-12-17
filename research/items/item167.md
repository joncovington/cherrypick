# 167. A defense butterfly on MEIC's live condor: a put or call fly bought when price is halfway to a short, held to the close

*Source: a 2026-12-16 review of a public weekly options show (notes kept local). The trader of item 8's
live-stream series sells one same-day SPX iron condor a day with no stop. Once a side is threatened, he
buys a butterfly on that side with its near wing 5 points toward the money from the short and 30
points each side, so it pays most a full width beyond the short, where the condor loses most. He pays
less for it than the condor took in, and holds it to the close. His 12-10 trade: a 7100/7080 put spread
sold for $5, a 50-wide put fly with its near wing at 7100 bought for $3.75, the close at 7047. The
owner asked for the study on 2026-12-16, chose to judge it on MEIC's live rule with the trader's own
condor beside, and took the calls below. Declared before any of it is run.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names no rejected row with these
tags. Item 8 reconstructed this trader's routine (`research/box-edge-0dte-routine.md`) and left the
defense out until the condor showed an edge on its own; the item closed at its touch-and-revert step,
so the defense was never priced. flies' two hedge overlays, both paper reads and not research items,
bought a hedge on every trade and lost: a single cheap long (`research/edge-hypotheses-plan.md`, "Not
worth revisiting") and a debit spread funded from the credit (`research/items/item40.md`). This study
buys the fly only when a side is threatened. **A retest of `live`, said out loud:** items 149 and 154
read MEIC's `live` on this store and window, and items 122-124 and 141 read these sessions for other
structures, so a pass here is provisional until a forward check.

- **Question:** on every session the full set's store holds from 2020, does MEIC's live condor with
  a defense butterfly, bought at the first minute price is halfway from the entry to a short strike and
  held to the close, earn more than the bill on its buying power, earn back a bad year within two, and
  beat the same condor alone session by session?
- **Where the edge would live:** **payoff shaping on the losing tail.** A same-day condor's losses
  come from the sessions that run through a short. A fly bought on the way there pays most a width
  beyond the short, where the condor loses its whole width, so it can turn a full loss into a small one
  or a gain. It costs its debit on every threatened session that turns back. **What would falsify it:**
  the overlay's paired net over `live` is not above zero at t of 2, or is not above zero in each half;
  or the overlay fails the capital or tail bar.
- **The arms** (MEIC's own engine over the full set's 60 s SPX store, one run):
  - **`live`** (the base, reported, never judged here): item 149's, the registry's `pm-200` (16 delta,
    10 wide, its credit floor and call-delta ceilings, a per-side stop at 2x the whole credit resting at
    the broker's model) entering 14:00-14:30, one condor a session. The script refuses to run if
    `pm-200` no longer stops at 2x a side.
  - **`hold`** (reported, never judged): `live` with its per-side stops off (item 163's switch), held to
    the close.
  - **The walk.** Each entry is walked minute by minute through the store's quotes by MEIC's own
    `paper.evaluate_open_trade`, as the runner walks it. A session whose walked net differs from the
    runner's by more than a cent is a mismatch; one mismatch leaves the judged arm with no verdict.
  - **The trigger.** The entry spot is the last sample at or before the fill. The trigger is the first
    minute after the fill at which, after that minute's stop decision, a side is still open and spot is
    at or past halfway from the entry spot to that side's short strike. A side that stops in that
    minute is not defended. One defense a session, on the first side threatened.
  - **The fly.** On the threatened side's right, priced from the trigger minute's quotes at mid plus
    core's slippage (`fees.slippage_dollars`), with core's fee for four contracts, two sold. Every leg
    must be two-sided, or the fly is unpriced and counted. It is held to the close, through any later
    stop of the condor, and settles at intrinsic on the stored SPX close, $5 a strike in the money.
  - **`chris` (judged):** the near wing 5 points toward the money from the short, 30 wide each side
    (a put short at K: +1 K+5, -2 K-25, +1 K-55), bought only if its fill is under the condor's whole
    credit; a fly over that is refused and counted, and the session is `live`'s alone.
  - **Beside, never judged,** on the same triggers: `chris` uncapped, and four other placements each
    capped and uncapped: `wing-at-short` (near wing at the short, 30 wide), `wide50` (near wing 5 toward
    the money, 50 wide), `body-inside` (body 5 past the short, 30 wide), `body-toward` (body 5 toward
    the money, 30 wide). `hold` with the `chris` fly, capped.
  - **`box`, reported, never judged:** the trader's own condor. The expected move is
    `core.structures.expected_move` on the at-the-money straddle at the first sample at or after 09:30
    (within ten minutes); the box is the prior close plus and minus 1.4 times it (the merged box of the
    2026-11-29 review, so the order rests beyond the market rather than filling at the open); the shorts are the first strikes
    at or beyond each edge, 20 wide; the order rests until 15:00 and fills at $4.00 (20% of the width)
    the first minute its natural credit reaches that. No stop, held to the close. Reported with and
    without the `chris` fly, capped at $4.00, its trigger halfway from the fill's spot to a short.
- **The observation:** one session `live` entered. The overlay's net is `live`'s session net plus the
  fly's net (zero on a session not defended), and its buying power is the condor's (width less credit,
  times 100) plus the fly's debit. Its return is that net over that buying power less the 3-month bill
  for a day. A session with no entry holds no capital and is not an observation.
- **Window, one read:** every complete session the full set's SPX store holds from 2020-01-03 to the
  last one stored when the study runs, `splits: []`.
- **The bars** (`RULE` in the script), on `chris`, every one must hold:
  - **capital:** the mean return above zero with a one-sided t of 2 or more. One judged arm, so no Holm.
  - **tail:** the 99th-percentile one-year drawdown of a bootstrap of the sessions (10,000 resamples,
    seed 167, a year being the sample's own sessions a year) under two years of mean return
    (`tail.max_ratio` 2.0).
  - **delta:** not applicable. The condor is entered near delta-neutral and the fly is held a few hours.
  - Fewer than 100 sessions is no verdict.
- **The paired rule** (`PAIRED_RULE`): `chris`'s session net less `live`'s, on every session both
  entered (an undefended session counts as zero), above zero at t of 2 or more over the window and above
  zero in each half either side of 2023-07-01, with at least 100 paired sessions. A pass needs the bars
  and the paired rule.
- **Too few flies:** fewer than 100 sessions defended under `chris` is no verdict: the cap may refuse
  most flies on a 10-wide condor, and then the overlay was not tested.
- **Coverage floor:** more than 5% of the store's complete sessions refused by the replay or with no
  stored close is no verdict. More than 10% of triggered sessions with a fly that could not be priced is
  no verdict.
- **Minimum detectable effect:** about 1,500 sessions are stored. The smallest paired mean the rule
  detects depends on the spread of the differences, a licensed figure, so it is reported beside the
  verdict (`planned_mde`), not here.
- **Name split (B9):** does not apply. One underlying.
- **Costs:** the condor's are MEIC's own, as the runner books them. The fly pays core's fee to open,
  core's slippage on its four contracts, and $5 a strike settled in the money.
- **Reported beside, never judged:**
  - every beside arm on the kit's bars, and each overlay's paired net over its own base (`live` for the
    placements, `hold` for `hold`'s fly, `box` for the box's fly);
  - for every overlay, sessions defended, not threatened, unpriced, and over the cap;
  - the walk's mismatches, sessions with no stored close, and why box sessions were not entered;
  - the kit's own lines: the same tail ratio for holding SPY over the window, and each arm by MEIC's
    VIX band.
- **Rivals:** see the register row.
- **Declared limits (B11):**
  - One-minute samples: the trigger and the fly's price are read at the minute, not the tick.
  - The fly is filled at mid plus the slippage model, one order, at the trigger minute only; a fly over
    the cap is not tried again later.
  - The trader's discretion is not modeled: his choice of width and spacing on the day, a broken-wing
    form, waiting for a better fill, and the morning butterflies at gamma levels.
  - MEIC enters at 14:00-14:30, so the fly has under two hours; the trader's condor is often filled in
    the morning. `box` reads his timing, beside.
  - The box reads the prior close and the opening straddle only, not his gap-adjusted box.
- **Forward check:** none at declaration. A pass proposes a paper arm with its forward block; nothing
  changes live by itself.
- **Data:** the full set's 60 s SPX store (`SPX-60s-full.db`), read by the runner and by
  `core.quotehistory`; nothing fetched. The register, the Result and every result file stay under the
  home's data directory.
- **Decides:**
  - **A pass:** a paper arm in MEIC with the defense fly, at a declared boundary with its forward check.
  - **A fail or no verdict:** the defense butterfly is closed as a rule for MEIC, and the placements
    reported beside are noted for any later study of it.

```register-row
{
  "title": "A defense butterfly on MEIC's live condor: a put or call fly bought when price is halfway to a short, held to the close",
  "legacy": false,
  "setup": "leg-management",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "0dte",
  "measure": "every complete session the full set's 60 s SPX store holds from 2020-01-03, MEIC's live rule (pm-200, 14:00-14:30, one condor, 2x per-side stop resting) replayed by its own engine; at the first minute a side is still open and spot is halfway from the entry spot to its short, a fly on that side with its near wing 5 points toward the money and 30 points each side, bought at mid plus core's slippage only if it costs less than the condor's credit, held to the close and settled at intrinsic; read on the session net of condor plus fly over the condor's buying power plus the fly's debit, and paired against live alone",
  "expected": "the fly pays most where the condor loses its whole width, so on the sessions that run through a short it turns a full loss into a small one, more than its debit costs on the sessions that turn back",
  "sample": "one run from 2020-01-03 to the last stored session, no split, judged once; < 100 sessions = no verdict; < 100 sessions defended = no verdict; a session the walk does not reproduce to the cent = no verdict; other placements, the uncapped fly, the no-stop condor and the trader's box condor reported beside, never judged",
  "rule": "RULE: splits [], the kit's capital and tail bars on chris, no delta bar, t bar 2, min 100 sessions, tail a year at the sample's rate, 10,000 resamples, seed 167, tail.max_ratio 2.0 (drawdown under two years of mean net); coverage max skipped share 0.05; PAIRED_RULE: chris less live above zero at t 2 over the window and above zero in each half either side of 2023-07-01, min 100 paired sessions; at least 100 sessions defended",
  "mechanism": "a butterfly bought on the threatened side pays most a width beyond the short, where the condor's loss is greatest, so it shapes the losing tail for the price of its debit on the sessions that recover",
  "card": {
    "purpose": "Test a defense shown on a weekly options show: when MEIC's same-day condor is threatened, buy a butterfly on that side and hold it to the close.",
    "hypothesis": "MEIC's live condor with the defense butterfly earns more than the bill on its buying power, survives its worst year, and beats the condor alone session by session, after costs.",
    "hope": "It passes, so MEIC gets a mechanical defense that cuts its worst sessions for less than it costs.",
    "if_pass": "MEIC gets a paper arm with the defense butterfly, at a declared boundary with its forward check.",
    "if_fail": "The defense butterfly is closed as a rule for MEIC, and the placements reported beside are kept for any later study of it."
  },
  "rivals": [
    {"explanation": "the fly costs more on the sessions that turn back than it saves on the ones that run through", "check": "the paired rule: chris less live, every session both entered, undefended sessions as zero"},
    {"explanation": "the gain is one regime only", "check": "the paired rule needs a gain in each half either side of 2023-07-01; each arm reported by VIX band"},
    {"explanation": "the cap refuses most flies, so the overlay was barely tested", "check": "fewer than 100 sessions defended is no verdict; the uncapped fly reported beside"},
    {"explanation": "a different placement would have worked and this one did not", "check": "four other placements reported beside on the same triggers, never judged; a good one is a new declared item"},
    {"explanation": "the defense only helps because MEIC's stop already cut the loss, or only without it", "check": "hold, the no-stop condor, with and without the fly reported beside"},
    {"explanation": "costs: four more contracts and settlement fees", "check": "every fly net after core's fee, core's slippage and $5 a strike in the money"}
  ],
  "scripts": [
    "packages/backtest/scripts/meic_defense_fly_item167.py"
  ],
  "tests": [
    "packages/backtest/tests/test_meic_defense_fly_item167_script.py"
  ],
  "results": []
}
```
