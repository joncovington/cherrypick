# 111. MEIC's live rule with its OTM floors put back: less drawdown for what it earns?

*Source: the user, 2026-11-30, reading the `live-plus-otmfloor` paper arm against `live-shadow` while
sizing MEIC to the account. Live dropped its OTM floors on 2026-10-15. Before that, a short call had to
sit at least 0.35% above spot and a short put at least 0.30% below it. The paper arm has carried the
floors since 2026-10-16. The user's aim is efficiency, not more dollars a session: the same rule at
less drawdown for what it earns, sized to the account. Declared here before this replay is run.*

**What was seen first, said out loud.** Before this rule was written, on 2026-11-30, two reads were
made in chat, and the holdout dates have been read before:
- **The design window, split by this floor.** `live-1400`'s stored design trades from item 43's run
  were split by whether these floors would have passed each one at its entry tick. That split ignores
  later entries, which this replay makes, but it shows which way the trades the floor refuses went.
  **So a design pass here is provisional:** its window was seen for this question.
- **The paper sessions through 2026-11-30** of `live-plus-otmfloor` and `live-shadow`. The forward
  read below therefore starts on 2026-12-01.
- **The holdout dates.** `pm-200`'s runs have read them for other questions (items 23, 43, 50, 56).
  This floor's split was not made on them. Today's `n1` spec has not spent its holdout. A holdout run
  spends it for good, with `floor`'s: `n1` is item 73's build of live's rule, so after it no later
  study can replay that spec on these dates.

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names items 41 and 44, both failed:
the stabilization entry gate on this rule, which waits for flat five-minute bars. This item's
mechanism is not theirs: a floor on the short strikes' distance from spot, which binds on calm
afternoons, where their gate read the bars' motion. No row has tested an OTM floor. The floors were
live's from before the backtest existed and were dropped by the user's call on 2026-10-15, not by a
study.

- **Question:** does refusing a short within live's old OTM floors make MEIC's live rule earn more per
  unit of drawdown, with a smaller drawdown, on less buying power?
- **Where the edge would live:** the **days**. The floor binds when a 16-delta short sits close to
  spot, which is a calm, low-implied-volatility afternoon. If those days' condors are stopped more and
  earn less, skipping or delaying them cuts the drawdown more than the net.
- **The arms** (MEIC's own engine over the 60 s vendor store, one run per window):
  - **`n1`**: live's rule as item 73 built it. The registry's `pm-200` (16 delta, 10 wide, its credit
    floor and call-delta ceilings, a per-side stop at 2x the whole credit) entering 14:00-14:30, one
    condor a session, its stop resting at the broker's model (a limit a tenth of the trigger above).
    `pm-200`'s own floors are 0.01% each side, off in all but name. The script refuses to run if they
    are not.
  - **`floor`**: `n1` with the two floors at 0.35% (call) and 0.30% (put) of spot. Nothing else
    differs. A tick that fails the floor waits for the next, so the floor skips some sessions and
    delays others.
  - **`floor-half`** and **`floor-1.5x`**: both floors scaled by a half and by one and a half. Design
    window only, reported, never judged (the neighbors).
- **The observation:** one session. A session with no entry counts at zero, net and buying power
  alike.
- **The rule (`EFFICIENCY`, judged), `floor` against `n1`, all must hold:**
  - **efficiency:** `floor`'s mean session net over its 99th-percentile drawdown of a 100-session path
    is at least `n1`'s. The drawdown comes from a stationary bootstrap of whole sessions (mean block
    five sessions, 10,000 resamples, seed 111). A ratio only orders arms that earn: an arm whose mean
    is at or below zero never passes this check, and one that earns beats one that does not.
  - **less drawdown:** `floor`'s 99th-percentile drawdown is below `n1`'s.
  - **paired bootstrap:** in at least 95% of 2,000 paired draws, `floor`'s path efficiency (mean over
    the path's worst fall) strictly beats `n1`'s, by the same ordering. Each draw is one path of the
    run's length on the same session indices for both arms (a stationary bootstrap, mean block five
    sessions, seed 111).
  - **each time-half** (design only): the efficiency check holds in each half of the window.
  - **net over buying power:** `floor`'s summed net over its summed buying power (`(width - credit) x
    100` a condor) is at least `n1`'s.
  - **its own net:** `floor`'s mean session net is above zero, and still above zero at 1.5x its fees.
  - At least 100 sessions, or no verdict.
  - **Coverage:** a window missing a result on more than 5% of its trading days (refused by the replay
    or absent from the store alike), or holding a finished session's ledger that cannot be read, is no
    verdict, since the sessions judged are then no longer the declared window. Sessions whose VIX fell
    back to the Cboe daily open are counted and reported. A window where `n1` or `floor` never entered,
    or where a figure the checks read is not a number, is no verdict too: a broken replay, not a result.
- **The holdout** (2025-07-01 to 2026-10-12) is replayed only if `floor` passes the design, with `n1`
  beside it as the paired base. The script reads its own design result through
  `study.holdout_arms.passed` and replays nothing otherwise. It is judged on the same checks without
  the halves. A pass needs both windows.
- **Reported, never judged:**
  - the kit's three bars (`RULE`: capital against the 3-month bill on the buying power held for a day,
    tail, no delta bar) on every arm. Item 84 already failed `n1` on them;
  - per arm: its own mean, t and halves, the fee stress, the stopped share, and the floor refusals MEIC
    recorded, by side: the first floor a tick's last candidate failed (the call's is checked first, so a
    tick failing both counts as a call refusal);
  - how the floor changed the entries against `n1`: the same condor, skipped, moved to a later tick or
    other strikes, or entered where `n1` did not;
  - the two neighbors' efficiency;
  - a sizing read against a capital passed on the local command line only (never in the repo): the
    most whole condors whose 99th-percentile drawdown stays within 30% of it.
- **Rival explanations, each with its check:**
  - *Fewer trades, the same rule:* a cut in size lowers the drawdown and the net together. **Check:**
    efficiency is net over drawdown, so a plain size cut leaves it level and fails the bar.
  - *Luck in the skipped days:* **Check:** the paired bootstrap, each half of the design, and the
    holdout.
  - *Fees:* fewer trades pay fewer fees. **Check:** the floor's own net at 1.5x fees.
  - *A chosen setting:* **Check:** the floors are live's old values, never tuned; the neighbors are
    reported, not used to choose.
- **Declared limits:**
  - Provisional twice: the design window was seen for this question, and MEIC history has not passed
    validation.
  - The replay ticks once a minute, so a floor that clears between minutes is missed.
  - On a quarterly expiry MEIC takes the larger of an arm's call floor and live's own quarterly call
    floor, so while that is the larger the two arms share it there. The value in force is recorded in
    the result.
  - Paper's `live-shadow` follows live's buying-power cap and does not model the resting stop; `n1`
    models the stop and has no cap that binds at one condor.
- **Two runs, not one cut at a split, said out loud.** The one-run rule (2026-11-14) is set aside here
  by the user's choice (2026-11-30). The runner's whole-history run reads and spends the holdout's dates
  before any design verdict exists. Run apart, the holdout is replayed only after a design pass, so
  nothing about it is computed otherwise.
- **Data and results:** `packages/backtest/scripts/meic_otm_floor_item111.py study --window design`,
  queued with `run.py queue-chain` after its smoke. The holdout is queued by hand after a design pass. Licensed: results
  stay under `~/.cherrypick/data/backtest/results/research/item111/`, and this plan records the verdict
  without figures.
- **Forward check:** if both windows pass, `live-plus-otmfloor`'s paper net per session from
  2026-12-01 is read against this study's holdout `floor` mean by `run.py forward-checks`, with
  `live-shadow` beside it: collecting until 60 sessions, then kill at z of -2 or below, drift at -1 or
  below or a paper mean at or under zero, confirm otherwise.
- **Decides:**
  - **A pass:** a proposal to put the floors back on live at a declared boundary, with the kill
    criteria and the buying-power cap re-derived from `floor`'s replay. Nothing changes live by itself.
  - **A fail or no verdict:** live stays without the floors. Whether the `live-plus-otmfloor` paper
    arm keeps running is the user's call.

```register-row
{
  "title": "MEIC's live rule with its OTM floors put back: less drawdown for what it earns?",
  "legacy": false,
  "setup": "entry-filter",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "0dte",
  "measure": "session net in $ at one contract a condor (a session with no entry at zero), floor against n1: pm-200 entering 14:00-14:30, one condor a session, its 2.0x per-side stop resting at the broker's model (n1), and the same with the short call at least 0.35% above spot and the short put at least 0.30% below at the entry tick (floor); judged on the mean over the 99th-percentile 100-session drawdown, the drawdown itself and net over buying power",
  "expected": "the floor skips or delays calm afternoons whose condors are stopped more, cutting the drawdown more than the net: efficiency and net over buying power at least n1's, drawdown below it",
  "sample": "design 2022-05-16..2025-06-30 over the 60 s vendor store, then the holdout 2025-07-01..2026-10-12 only after a design pass; the design window was split by this floor in chat on 2026-11-30 before the rule was fixed, so a pass is provisional; MEIC history unvalidated; < 100 sessions = no verdict",
  "rule": "EFFICIENCY, all must hold, floor against n1: mean session net over the 99th-percentile 100-session drawdown (stationary session bootstrap, mean block 5, 10,000 resamples, seed 111) at least n1's, an arm that does not earn never passing; the drawdown below n1's; the floor's path efficiency strictly ahead of n1's in at least 95% of 2,000 paired draws; the efficiency check in each time-half (design); summed net over summed buying power at least n1's; its own mean net above zero and at 1.5x its fees; more than 5% of the window's trading days without a result, or an unreadable ledger = no verdict. Holdout: the same checks without the halves, read only after a design pass. Reported, never judged: the kit's three bars, the neighbors at half and one and a half the floors, the entry changes, a sizing read against a local capital",
  "mechanism": "a 16-delta short close to spot marks a calm, low-implied-volatility afternoon whose condor is stopped more often for its credit, so refusing it removes more drawdown than net",
  "rivals": [
    {
      "explanation": "fewer trades, the same rule",
      "check": "efficiency is net over drawdown, so a plain size cut leaves it level and fails"
    },
    {
      "explanation": "luck in the skipped days",
      "check": "the paired bootstrap, each design half, and the holdout"
    },
    {
      "explanation": "fees",
      "check": "the floor's own net at 1.5x fees"
    },
    {
      "explanation": "a chosen setting",
      "check": "the floors are live's old values; neighbors reported, never used to choose"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/meic_otm_floor_item111.py"
  ],
  "tests": [
    "packages/backtest/tests/test_meic_otm_floor_item111_script.py"
  ],
  "retest": null,
  "retest_note": "A pass adds its forward block (live-plus-otmfloor from 2026-12-01 against the holdout floor mean, live-shadow beside it, 60 sessions), as the plan section declares; none is set while the study is open."
}
```
