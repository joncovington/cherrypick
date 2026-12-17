# 163. MEIC's live window on XSP with no stop and 3-point wings, held to the close, from 2020

*Source: the owner, 2026-12-16, looking for a live MEIC trade inside the per-trade loss cap for a
credit spread. Item 72 failed live's rule on XSP (1 point, 2× stop) after XSP's fees; of its
challengers only no-stop arms at 2 to 4 points passed its design window, and only 4 points its
holdout, on too few holdout trades to act on. Three points is the widest whose whole wing stays
inside the cap. Declared here before any of it is run.*

**A retest, said out loud.** Item 72 read `none-w3` over its design window (2022-05-16 to
2025-06-30) and its holdout (2025-07-01 to 2026-10-12), judged against live's rule with Holm across
fifteen challengers. This study judges `none-w3` on its own merit under the kit's bars, one read over
every XSP session stored from 2020, sessions after 2026-10-12 included.

**Look-alikes.** Item 72 (failed: the rule on XSP across stops and widths); item 73 (passed,
provisional: two and three condors a session on SPX); item 23 (the rule on SPX); items 122 and 123
(failed: a 0DTE put spread at 14:00, a different structure); item 160 (the floor and width on SPX).

- **Question:** does one XSP condor a session, entered 14:00–14:30 on live's rule with 3-point wings
  and no stop, held to the close, earn on the buying power it holds, after XSP's fees, with a tail
  the kit accepts?
- **Where the edge would live:** **premium**, item 72's claim on a tenth of SPX: a 16-delta 0DTE
  condor is paid more than the moves that reach its shorts. XSP pays the same fee per contract on a
  tenth of the premium, so a wider wing earns more credit per fee; with no stop, nothing is paid to
  close early, and the loss on a bad day is the wing less the credit.
- **The arms**, all on one run of MEIC's own engine over the full set's 60 s XSP store (`XSP-60s-full.db`, kept current):
  - **`none-w3`, judged:** the registry's `pm-200` (16 delta, its credit floor and call-delta
    ceilings) entering 14:00–14:30, one condor a session, `symbols` XSP, `wing_width_points` 3,
    `per_side_stop_management` off, held to the close.
  - **`none-w4`, reported:** the same at 4 points.
  - **`s20-w1`, reported:** item 72's reference, live's rule on XSP (1 point, a 2× stop resting at the
    broker's model).
  - `control`, which the runner requires, pointed at XSP and never read.
  - The script refuses to run if `pm-200` no longer stops at 2× a side or has no credit floor, or if
    the judged width's whole wing is over the owner's per-trade cap.
- **The observation:** one session the arm entered. Its return is the session's net over the buying
  power its condor held, less the 3-month bill on that buying power for one day.
- **Window, one read:** every session the full set's XSP store holds from 2020-01-03 to the last one stored
  when the study runs, `splits: []`, settled at the store's close. XSP's same-day expiries begin after
  2020, so the store's first session starts the window in practice.
- **The bars** (`RULE` in the script), all must hold:
  - **capital:** the mean return above zero with a one-sided t of 2 or more. One judged arm, so no
    Holm step.
  - **tail:** the 99th-percentile one-year drawdown of a bootstrap of the sessions (10,000 resamples,
    seed 163, a year being the sample's own sessions a year) under two years of mean return.
  - **delta:** not applicable: a condor is entered near delta-neutral.
  - Fewer than 100 sessions entered is no verdict.
- **Coverage floor:** more than 5% of the store's sessions refused by the replay is no verdict.
- **Minimum detectable effect:** the run's own spread decides the smallest effect; it is reported
  beside the verdict.
- **Name split:** does not apply. One underlying.
- **Costs:** MEIC paper's own model: fees from `core.fees` for XSP, the module's slippage share, the
  rest settled at the store's close.
- **Reported, never judged:** per arm the sessions, net, worst session, median and largest buying
  power, net over buying power and fees; the refused sessions; the kit's own lines beside the
  verdict.
- **Rival explanations, each with its check:**
  - *The costs on a tenth of the premium:* every figure is after XSP's own fees and the module's
    slippage; the capital bar reads net.
  - *Paying more by risking more:* the capital bar is on the buying power the condor held, so the
    wider wing must earn its larger buying power.
  - *A calm stretch:* the tail bar's bootstrap drawdown; the kit's long-run lines beside the verdict.
  - *A width picked after a look:* item 72's grid is where 3 points came from, said out loud above;
    3 is fixed by the cap, not by the best of item 72's figures.
  - *The store's strike window:* refused sessions reported; more than 5% refused is no verdict.
- **Declared limits:**
  - The replay ticks once a minute and fills at the minute's quotes.
  - One contract a condor; a larger live quantity is not modelled.
  - With no stop, a session's loss is bounded by the wing; the settlement print is the store's close.
  - Item 72 read these sessions through 2026-10-12. A pass is read with that in mind.
- **Data and results:** `packages/backtest/scripts/meic_xsp_nostop_w3_item163.py study`, queued after
  its smoke. No fetch. Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item163/`, and the register records the verdict
  without figures.
- **Forward check:** a pass proposes a `none-w3` paper arm on XSP with its `forward` block, on the
  MEIC paper ledger, before anything changes live.
- **Decides:**
  - **A pass:** a proposal to run `none-w3` as a paper arm on XSP, read forward, then as the XSP live
    arm, still unarmed until the owner arms it.
  - **A fail:** the no-stop XSP condor is closed at 3 points; XSP stays off for MEIC live.

```register-row
{
  "title": "MEIC's live window on XSP with no stop and 3-point wings, held to the close, from 2020",
  "legacy": false,
  "setup": "stop-rule",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "0dte",
  "measure": "per session entered, the session's net over the buying power its condor held, less the 3-month bill on it for a day: pm-200 on XSP entering 14:00-14:30, one condor a session, 3-point wings, no stop, held to the close",
  "expected": "the no-stop 3-point XSP condor earns on its buying power after XSP's fees, with a tail the kit accepts",
  "sample": "one run over every session the full set's XSP store holds from 2020-01-03, no split; item 72 read these sessions through 2026-10-12; < 100 sessions = no verdict; > 5% of the stored sessions refused = no verdict",
  "rule": "RULE: splits [], the kit's capital bar at t bar 2 (one judged arm, no Holm), the tail bar (seed 163, 10,000 resamples) at two years of mean return, no delta bar; min 100 sessions; coverage 5%",
  "mechanism": "XSP pays the same fee per contract on a tenth of SPX's premium, so a wider wing earns more credit per fee; with no stop nothing is paid to close early, and a bad day loses the wing less the credit",
  "card": {
    "purpose": "Find out whether MEIC's afternoon condor on XSP, wider and with no stop, earns after fees with a loss that stays inside the per-trade cap.",
    "hypothesis": "One XSP condor a session at three points, held to the close, earns on the buying power it holds and has a tail the bars accept.",
    "hope": "A live MEIC trade on XSP whose worst loss fits the cap and whose edge survives the fees.",
    "if_pass": "A paper arm on XSP is proposed and read forward; after that it becomes MEIC's XSP live arm, unarmed until the owner arms it.",
    "if_fail": "The no-stop XSP condor at three points is closed, and XSP stays off for MEIC live."
  },
  "rivals": [
    {"explanation": "the costs on a tenth of the premium", "check": "every figure after XSP's fees and the module's slippage; the capital bar reads net"},
    {"explanation": "paying more by risking more", "check": "the capital bar is on the buying power the condor held"},
    {"explanation": "a calm stretch", "check": "the tail bar's bootstrap drawdown and the kit's long-run lines"},
    {"explanation": "a width picked after a look", "check": "the width is fixed by the per-trade cap, said out loud with item 72 as its source"},
    {"explanation": "the store's strike window", "check": "refused sessions reported; > 5% refused = no verdict"}
  ],
  "scripts": [
    "packages/backtest/scripts/meic_xsp_nostop_w3_item163.py"
  ],
  "tests": [
    "packages/backtest/tests/test_meic_xsp_nostop_w3_item163_script.py"
  ],
  "results": [],
  "retest": null,
  "retest_note": "Item 72 judged none-w3 against live's rule with Holm over its design and holdout windows to 2026-10-12; this judges it alone under the kit's bars from 2020, later sessions included."
}
```
