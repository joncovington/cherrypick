# 173. Item 160's 25-wide arm in paper: MEIC's 14:00 rule at 25 wide with no credit floor, beside the same rule at 10 with it

*Source: the owner, 2026-12-26, after reading items 43 and 160 side by side: "draft the 25 wide paper
arm", then "declare the item with the 4 January start". Item 160 failed every cell on its own bars, and
its 25-wide arm passed the direct comparison with live. The owner chose to record that arm in paper,
as with item 78's spread (item 112). Nothing here says the trade has an edge. Declared here before the
arm's first entry.*

**A retest, said out loud.** Item 43 passed 25 wide against an ungated 10. Item 50 failed 15 and 20 with
live's gates on. Item 56 failed the wide wing taken only when its floor allows. Item 160 failed 10 to 30
wide with no credit floor.

- **Question:** does live's 14:00 rule at 25 wide with no credit floor earn above zero per session at
  real quotes, or does its paper record run clearly below it?
- **Can history answer it?** Items 43 and 160 already read every stored session for this width, and
  another read of the same sessions adds nothing. Only sessions not yet traded are unread.
- **Where the edge would live:** the condor's **risk premium**, with width as payoff shaping, as item
  43. A wider wing buys a cheaper long, so the same short collects more credit and fees take a smaller
  share. Against it, the maximum loss grows faster than the credit.
- **The arm:** `pm1400-nf25` in the machine's MEIC registry, paper only. It is `pm1400-n1` (item 73's
  one-condor twin: SPX, 16 delta, one condor entered 14:00-14:30, a 2x per-side stop resting at the
  broker's model) with three settings changed:
  - `wing_width_points` 10 to 25;
  - `min_credit_pct_of_width` to 0;
  - `low_iv_min_credit_pct_of_width` to 0.

  The call-delta ceilings stay on. It is item 160's `nf25`, bar the entry spacing, which cannot matter
  at one entry a session.
- **The twin:** `pm1400-n1`, already running, reported beside and never judged. It must stay on while
  this item collects, whatever item 73's own read decides.
- **Measured:** each session's summed net in dollars at one condor, over the sessions the arm traded.
- **Costs:** MEIC paper's own model: fees from `core.fees`, the resting stop's modeled fill, cash
  settlement at the official close.
- **Forward check, declared now** (the row's `forward` block, read by `run.py forward-checks`):
  - from 2027-01-04, collecting until 40 sessions;
  - then kill at a t of -2 or below, drift at a mean at or under zero, confirm otherwise;
  - judged on paper alone (`reference: null`): item 160's result holds no reference in the form the
    check reads.
- **Minimum detectable effect:** 40 sessions can show something badly wrong. They cannot show a lead
  over 10 wide: by the replay's own spread that takes several hundred sessions at least. The figures
  are licensed and stay local. A confirm is therefore not evidence that 25 beats 10.
- **Reported, never judged:** the paired difference against `pm1400-n1`; both arms' net over buying
  power; capture (net over the credit collected); each arm's worst session; stops fired on a stretched
  quote; refusals by reason.
- **Rival explanations, each with its check:**
  - *Paying more by risking more.* **Check:** net over buying power beside `pm1400-n1`'s.
  - *Entering more, not entering better.* With no floor the arm trades sessions `pm1400-n1` refuses.
    **Check:** the difference over every session, a refused one at zero, and over only the sessions
    both entered.
  - *A one-minute quote blowout.* A resting stop can fire on a stretched quote, and the paper loop's
    one-tick hold does not apply to it, by design. **Check:** such stops are counted for both arms.
  - *The long leg is not quoted.* **Check:** sessions `pm1400-n1` entered and this arm did not.
  - *A calm forward stretch.* **Check:** the check judges the sign and a clear shortfall only.
- **Declared limits:** one condor a session; paper fills are modeled; the stop is seen only at the
  paper loop's ticks.
- **Name split:** does not apply. One underlying.
- **Measurement boundary:** the arm is new and arm-scoped, with an `arm_added` break at its first
  session. No other arm's rule or allowed widths change. If the owner switches it on after
  2027-01-04, the record starts at its first session.
- **Data:** the module's paper ledger, read-only through `core.ledgers`. Nothing is fetched and no
  replay is run.
- **Decides:**
  - **A kill:** a recommendation to switch the arm off, the owner's call.
  - **A drift:** the arm keeps recording, and the reading says so.
  - **A confirm:** the arm keeps recording. No live change comes from this item: live stays at 10 wide
    unless a separate declared study passes.

```register-row
{
  "title": "Item 160's 25-wide arm in paper: MEIC's 14:00 rule at 25 wide with no credit floor, beside the same rule at 10 with it",
  "legacy": false,
  "setup": "wing-width",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "0dte",
  "measure": "summed net per session in $ at one condor of paper arm pm1400-nf25 (pm1400-n1, live's rule at 14:00-14:30 with its stop resting at the broker's model, with the wing at 25 points and both credit floors at zero), over the sessions it traded",
  "expected": "a positive mean per session; item 160 passed this width against live and failed it on its own bars, so the record is expected to be noisy",
  "sample": "every session the arm trades from 2027-01-04; the forward check collects until 40 sessions, enough to show something badly wrong and too few to show a lead over 10 wide",
  "rule": "the forward check on paper alone: from 40 sessions, kill at a t of -2 or below, drift at a mean at or under zero, confirm otherwise; a kill is a recommendation to switch the arm off, never a config change",
  "mechanism": "the condor's variance premium, with width as payoff shaping: a wider wing buys a cheaper long, so the same short collects more credit and fees take a smaller share, against a larger maximum loss",
  "card": {
    "purpose": "Record MEIC's afternoon condor at 25 wide with no credit floor in paper, beside the 10-wide arm already running.",
    "hypothesis": "The wider condor earns above zero per session in paper, as it did in the replay.",
    "hope": "The paper record runs like the replay, with the wider wing keeping more of its credit after fees.",
    "if_pass": "The MEIC arm keeps recording in paper; live stays at 10 wide, and any live change needs its own declared study.",
    "if_fail": "Switching the MEIC paper arm off is put to the owner; live is unchanged either way."
  },
  "rivals": [
    {
      "explanation": "paying more by risking more",
      "check": "net over buying power reported for this arm and pm1400-n1 over the same sessions"
    },
    {
      "explanation": "entering more, not entering better: with no floor the arm trades sessions pm1400-n1 refuses",
      "check": "the difference reported twice: over every session with a refused one at zero, and over only the sessions both entered"
    },
    {
      "explanation": "a one-minute quote blowout fires the resting stop",
      "check": "stops on a stretched quote counted for both arms; the resting stop is kept because live's works that way"
    },
    {
      "explanation": "the wide long leg is not quoted",
      "check": "sessions pm1400-n1 entered and this arm did not are reported"
    },
    {
      "explanation": "a calm forward stretch",
      "check": "the check judges only the sign and a clear shortfall; the worst session is reported beside"
    }
  ],
  "forward": {
    "module": "meic",
    "schema": "meic_ic",
    "arm": "pm1400-nf25",
    "measure": "session_sum",
    "field": "net_pnl",
    "since": "2027-01-04",
    "min_obs": 40,
    "reference": null,
    "kill_z": -2.0,
    "drift_z": -1.0,
    "beside": [
      "pm1400-n1"
    ]
  },
  "scripts": [],
  "tests": [
    "packages/meic/tests/test_resting_stop_model.py",
    "packages/orchestrator/tests/test_forwardcheck.py"
  ],
  "results": []
}
```
