# 149. MEIC's live rule from 2020 on the three bars: one condor, three, the wide wing when its floor allows, and the OTM floors put back

*Source: the study review of 2026-12-14. Items 23, 43, 56, 73, 84 and 111 each read a part of MEIC's
live rule on the 2022-05-16 store, each by its own rule and its own windows, and none read it on the
full set's store, which starts in 2020. This item reads the rule and its four open variants once, on
one window and one rule. Declared here before any of it is run.*

**A retest, said out loud.** Every judged arm has been read before on part of this window:

- **`live` and `n3`** are item 73's `n1` and `n3`, which item 84 failed on the capital and tail bars
  over 2022-05-16 to 2025-06-30.
- **`f15` and `f20`** are item 56's, judged there as a paired difference against live's rule on the
  same window and on the 2025-07-01 to 2026-10-12 holdout.
- **`floor`** is item 111's, judged there on its own efficiency rule over 2022-05-16 to 2025-06-30.
- Items 23, 43 and 50 replayed live's rule over both of those windows for other questions.
- On 2026-12-14 the owner read, in chat, item 84's capital and tail figures for `n1`, `n2` and `n3`,
  and chose the arms below after it.

**So a pass here is provisional by declaration.** What no study has read for these arms is the part
from 2020-01-03 to 2022-05-13 and the sessions after 2026-10-12. That part is reported apart, beside
the verdict, and never judged by itself.

**Look-alikes.** Items 41 and 44 (a stabilization entry gate on this rule, both failed) and item 24
(entry slots, failed). Neither mechanism is an arm here: no entry gate and no slot is added.

- **Question:** on every session the full set's store holds from 2020, does MEIC's live rule earn more
  than the bill on the buying power its condors hold and earn back a bad year within two, and does any
  of its four open variants?
- **Where the edge would live:** the premium of a same-day SPX iron condor entered in the last two
  hours, net of its stops, on the capital it ties up.
- **The arms** (MEIC's own engine over the full set's 60 s SPX store, one run). Each is the registry's
  `pm-200` (16 delta, 10 wide, its credit floor and call-delta ceilings, a per-side stop at 2x the
  whole credit) entering 14:00-14:30, entries at least ten minutes apart, its stop resting at the
  broker's model (a limit a tenth of the trigger above). The script refuses to run if `pm-200` no
  longer stops at 2x per side, blocks overlap, or carries OTM floors above 0.01%.
  - **`live`:** one condor a session. Live's rule.
  - **`n3`:** three condors a session.
  - **`f15`, `f20`:** one condor a session, 15 (or 20) points wide at the first tick that width's
    gates all pass, and 10 wide at the first tick 10's gates pass if that comes first, the wide one
    on a tie. Composed, as item 56 composed it, from the replayed entries of `live` and of live's rule
    at each width (`g15`, `g20`): a session's choice reads only the two entry times, which the loop
    would know at the tick it entered.
  - **`floor`:** `live` with the short call at least 0.35% above spot and the short put at least
    0.30% below, at the tick it would enter. A tick that fails waits for the next.
- **The observation:** one session in which the arm entered. Its return is the session's net over the
  buying power its condors held (each condor's width less its credit, times 100 and its quantity,
  summed), less the 3-month bill on that buying power for one day. A session with no entry holds no
  capital and is not an observation. This is item 84's measure.
- **Window, one read:** every complete session the full set's SPX store holds from 2020-01-03 to the
  last one stored when the study runs, `splits: []`. Before daily expiries were listed the store
  holds only sessions with a same-day SPXW expiry, so the rule trades fewer days a week in 2020 and
  2021 than after.
- **The bars** (`RULE` in the script), per judged arm, every one must hold:
  - **capital:** the mean return above zero with a one-sided t of 2 or more, and Holm at 0.05 across
    the five arms on this bar.
  - **tail:** the 99th-percentile one-year drawdown of a bootstrap of the sessions (10,000 resamples,
    seed 149, a year being the sample's own sessions a year) under two years of mean return. This is
    the threshold the owner set for new declarations on 2026-12-14; declarations before it keep one
    year.
  - **delta:** not applicable. A condor is entered near delta-neutral, so financing its entry delta
    is the bill the capital bar already charges.
  - Fewer than 100 sessions entered is no verdict.
- **Coverage floor:** an arm with more than 5% of the store's complete sessions in the window refused
  by the replay is no verdict. Sessions whose VIX fell back to the Cboe daily open are counted and
  reported.
- **Minimum detectable effect:** about 1,500 sessions are stored, twice any earlier read of this rule;
  an arm is judged on those it entered. The smallest mean return the capital bar detects at that count is computed from the
  run's own spread and written into the result (`planned_mde`), so a fail reads "no edge larger than
  that". No comparison here is paired: each arm is judged on its own capital, which is the question.
- **Name split:** does not apply. One underlying.
- **Reported, never judged:**
  - `live` with its short delta at 12 and at 20 (`d12`, `d20`), nothing else changed: the neighbors;
  - each arm over the part no study has read (2020-01-03 to 2022-05-13, and after 2026-10-12) and
    over the part already read;
  - how many of `live`'s twenty worst sessions fall on scheduled FOMC decision days, beside the share
    of all its sessions that do;
  - how `f15` and `f20` split: sessions taken wide, taken at 10, and with no entry;
  - each arm's sessions entered and its median and largest session buying power;
  - the kit's own lines beside every verdict: the same tail ratio for holding SPY over the window, and
    each arm split by MEIC's VIX band at the prior session's close.
- **Rival explanations, each with its check:**
  - *The premium does not pay for the buying power:* the capital bar.
  - *One bad stretch decides it:* the tail bar on whole sessions, so `n3`'s condors, which win and
    lose together, are resampled together.
  - *The years already read carry the result:* the unread part reported apart.
  - *Five arms tried, one passes by chance:* Holm across the five.
  - *A chosen setting:* every arm's setting was fixed by an earlier declaration (16 delta, 15 and 20
    wide, live's old floors, three condors); the delta neighbors are reported, never used to choose.
  - *Fed days decide it:* the worst-session count on decision days.
- **Declared limits:**
  - Provisional by declaration, as above.
  - The replay ticks once a minute, so a stop or a floor that clears between minutes is missed.
  - `f15` and `f20` are composed from replayed entries, never replayed as one loop. The script
    refuses a session in which an arm it composes entered twice.
  - On a quarterly expiry MEIC takes the larger of an arm's call floor and live's own quarterly call
    floor, so `live` and `floor` share it there while it is the larger.
  - A session the store does not hold is not in the window, and nothing is assumed about it.
  - The FOMC count reads only the years whose decision days the suite's calendar holds; sessions in
    other years are left out of that line, and the result says how many it read.
- **Data and results:** `packages/backtest/scripts/meic_live_rule_reread_item149.py study`, queued
  after its smoke. No fetch. Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item149/`, and the register records the verdict
  without figures.
- **Forward check:** a passing arm that already has a paper arm (`n3`, `floor`) gets its `forward`
  block added to this row on the pass, against this study's reference, before it is read. `f15` and
  `f20` have no paper arm; a pass proposes one, with its block.
- **Decides:**
  - **`live` passes:** recorded as the rule's first pass on the three bars. Sizing stays the owner's
    call.
  - **`n3`, `floor`, `f15` or `f20` passes:** a proposal to the owner to change live's rule that way
    at a declared boundary, after the arm's forward check. Nothing changes live by itself.
  - **`live` fails:** live's own rule does not earn its capital or its tail from 2020. A finding for
    the owner, and nothing changes live by itself.
  - **A variant fails:** it is closed. Whether its paper arm keeps running is the owner's call.

```register-row
{
  "title": "MEIC's live rule from 2020 on the three bars: one condor, three, the wide wing when its floor allows, and the OTM floors put back",
  "legacy": false,
  "setup": "live-rule-reread",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "0dte",
  "measure": "per session entered, the session's net over the buying power its condors held, less the 3-month bill on it for a day: pm-200 entering 14:00-14:30 with its 2.0x per-side stop resting at the broker's model, at one condor (live), three (n3), the wide wing at 15 or 20 when its gates pass first and 10 otherwise (f15, f20), and with the short call at least 0.35% above spot and the short put at least 0.30% below (floor)",
  "expected": "the last two hours' condor premium, net of its stops, earns over the bill on its buying power and earns a bad year back within two",
  "sample": "one run over every complete session the full set's SPX store holds from 2020-01-03, no split; 2022-05-16 to 2026-10-12 was read for these arms by items 23, 43, 50, 56, 73, 84 and 111, so a pass is provisional; < 100 sessions entered = no verdict; > 5% of the stored sessions refused = no verdict",
  "rule": "RULE: splits [], the kit's capital bar at t bar 2 with Holm at 0.05 across live, n3, f15, f20 and floor, the tail bar (seed 149, 10,000 resamples) at two years of mean return, no delta bar; min 100 sessions; coverage 5%; reported, never judged: the 12 and 20 delta neighbors, the unread part apart, the FOMC count on live's worst sessions, the wing split, the SPY reference and the VIX band split",
  "mechanism": "a same-day SPX condor entered after 14:00 collects premium over a short remaining life, and its per-side stop caps what a late move costs",
  "card": {
    "purpose": "Read MEIC's live rule and its four open variants once, on every session held since 2020, on the bars every new study is judged by.",
    "hypothesis": "Live's afternoon condor earns more than the bill on the buying power it holds and earns a bad year back within two, and so may three condors, the wide wing when its floor allows, or the old OTM floors.",
    "hope": "At least the live rule clears the bars on a window twice as long as any it was read on, so its size rests on evidence.",
    "if_pass": "A live pass is recorded and sizing stays the owner's call; a passing variant becomes a proposal to change MEIC's live rule at a declared boundary, after its forward check on paper.",
    "if_fail": "A failing variant is closed and its paper arm is the owner's call; a live fail is a finding for the owner, and nothing in MEIC changes by itself."
  },
  "rivals": [
    {"explanation": "the premium does not pay for the buying power", "check": "the capital bar charges the bill on each session's buying power"},
    {"explanation": "one bad stretch decides it", "check": "the tail bar on whole sessions, stacked condors resampled together"},
    {"explanation": "the years already read carry the result", "check": "the unread part reported apart from the part earlier items read"},
    {"explanation": "five arms tried, one passes by chance", "check": "Holm across the five on the capital bar"},
    {"explanation": "a chosen setting", "check": "every setting fixed by an earlier declaration; the delta neighbors reported, never used to choose"},
    {"explanation": "Fed days decide it", "check": "live's worst sessions counted on scheduled decision days"}
  ],
  "scripts": [
    "packages/backtest/scripts/meic_live_rule_reread_item149.py"
  ],
  "tests": [
    "packages/backtest/tests/test_meic_live_rule_reread_item149_script.py"
  ],
  "results": [],
  "retest": null,
  "retest_note": "A retest of item 84 on the full set's store from 2020, with item 56's two wing arms and item 111's floor arm judged beside live and n3; items 23, 43, 50, 73 and 111 read parts of the same window."
}
```
