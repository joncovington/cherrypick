# 174. METF: six afternoon SPX 0DTE credit spreads on the side a one-minute EMA pair picks, against no view

*Source: the owner, 2026-12-26, from a public article on "multiple entries trend following" and the
public video reviewed earlier for item 4, which gives the concrete rules: six afternoon entries, the
one-minute 20/40 EMA choosing the side, 25 to 35 points wide for a credit of 1.25 to 2.50, a stop at
twice the credit, held to expiry, Fed decision and Fed minutes days skipped. Declared here before any
of it is computed. No new fetch.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names one rejected row:
- **Item 4** (failed) tested this signal alone, the 20/40 EMA side at these same six times against the
  sign of the move to the close, and found no direction in it. That is strong evidence against this
  item, not an answer to it: a spread sold out of the money can pay when the index drifts a little the
  wrong way, and a stop makes the path matter, not only the close.
- Also near: **items 122, 123 and 124** (failed) sold a 0DTE put spread at the expected move with no
  view, held, at targets and with stops; **items 97, 130 and 153** (failed) sold a 0DTE call spread on a
  breakdown; **item 157** (failed) picked credit spreads by chart setup, trend among them; **item 154**
  (failed) varied the stop on MEIC's condor, which is both of these sides at once.

**What was seen before declaring.** Item 4's result, and the store's coverage: its session dates,
strike span at a few minutes and unlisted days. No spread price or outcome was read for this rule.
Earlier studies judged other 0DTE structures on these sessions, so **any pass is provisional**.

- **Question:** do 0DTE credit spreads sold on the side the EMA pair picks earn on their buying power
  after costs, beyond their own delta, and does the choice of side earn more than selling both sides of
  the same slots with no view?
- **Where the edge would live:** a **direction signal** laid over the afternoon variance premium. The
  premium alone has failed at every 0DTE form tried here, so the gate must supply the edge.
- **What would falsify it:** the gated spreads earn no more than the mean of both sides at the same
  minute and exit.
- **The entries:** every regular full session of the window with a same-day expiry, at 12:30, 13:00,
  13:30, 14:00, 14:30 and 14:45 ET. Left out: early closes, Fed decision days, and Fed minutes days
  (core's rule, three weeks after each decision).
- **The gate:** at each entry minute, the fast EMA of the session's one-minute spots, from 09:30 through
  that minute, against the slow one (`core.indicators.ema`). Fast over slow sells a put spread, under it
  a call spread. It is a state, not a cross. Equal is no entry.
- **The structure:** one SPXW spread **30** points wide, out of the money, both legs two-sided: of all
  such spreads the one whose mid credit is nearest **2.00** within **1.25 to 2.50**, the further out on
  a tie. None in the band is no entry, the source's premium floor.
- **Four judged arms, Holm-adjusted together:**
  - `ema20-40-stop` and `ema20-40-hold`: the source's pair, stopped or held to settlement.
  - `ema5-40-stop` and `ema5-40-hold`: the article's faster pair, the one alternative tried.
  - **The stop** triggers on the first later minute whose spread mid is at least twice the credit, a loss
    of one credit before costs, and **fills at the next minute that quotes both legs**, at that
    minute's price. With no such minute left it settles. No profit target.
- **The observation:** one session, its entries' nets added up. Entries on one afternoon share its move,
  so they are never counted as separate evidence. Buying power is every entry's width less credit, added
  up and held for the day.
- **Costs and fills:** the verdict fill, mid less core's slippage (`fees.slippage_dollars`) on every
  fill, the stop's buy-back included; core's fee schedule, $5 per in-the-money leg at settlement. The
  script states its costs config, so the home config cannot move a verdict.
- **Window, one read:** 2020-01-02 to 2026-12-23, `splits: []`. Until 2022-05 the vendor lists same-day
  expiries on some weekdays only; a day it lists none for is not a session here.
- **The rule, both literals needed for a pass:**
  - **`RULE`:** the kit's capital, tail and delta bars per arm, t bar 2, at least 150 sessions; the tail
    is the 99th-percentile drawdown of a year at the sample's rate under two years of mean net, 10,000
    resamples, seed 174; Holm at 0.05 across the four arms on each arm's larger of capital and delta p.
  - **`CONTROL_RULE`, the gate against no view:** per session, the gated entries' nets less the mean of
    both sides' nets over the slots where both could be sold, the same minute and exit. Its mean must be
    above zero at t 2 or more, and above zero in each half cut at 2023-07-01; at least 150 sessions.
  - A failure of either fails the arm.
- **Coverage floor:** an arm with more than 10% of its sessions holding a slot that could not be priced
  (no sample, no two-sided spread, no stored delta, no close, or a wanted strike past the ones stored) is
  no verdict. A slot with too little credit is the rule's own refusal and does not count.
- **Minimum detectable effect:** computed by the run from its own sessions' spread over the financed
  delta (`planned_mde`), beside the verdict.
- **Name split:** does not apply, one index.
- **Reported, never judged:**
  - **XSP, the version that fits the owner's per-trade cap:** the same arms on XSP's own quotes and fees,
    3 points wide, credit nearest 0.20 within 0.125 to 0.25, with its own control and its mean over the
    bill;
  - 25 and 35 points wide on SPX;
  - per arm the entries, win share, credit and largest buying power, results by entry time and by side,
    how each entry ended (a stop whose fill minute was back under its trigger is named apart), the worst
    five sessions, costs at 1.5 and 2 times, the mid fill, and the kit's years and VIX bands.
- **Rival explanations, each with its check:**
  - *The premium, not the gate:* **Check:** the no-view control.
  - *The drift:* the gate sells puts more often in a rising index. **Check:** the delta bar, and results
    by side.
  - *One afternoon counted six times:* **Check:** the session is the observation.
  - *Stops filled where they trigger:* **Check:** the fill is the next minute's quote.
  - *A quote blowout read as a stop:* **Check:** those stops are counted apart, and fill at the next
    minute's price.
  - *A calm span:* **Check:** the window holds 2020, 2022 and April 2025; both halves must hold.
  - *A chosen setting:* **Check:** the times, width, credit and stop are the source's; two pairs and two
    exits under Holm, other widths reported only.
- **Declared limits:**
  - The replay ticks once a minute; nothing between minutes is seen.
  - The delta bar takes out what the gate's direction would earn in the index itself. An arm that fails
    only that bar says the signal is better traded without options.
  - Adding up every entry's buying power for the day overstates it when a stop frees some early, against
    the trade.
  - A year whose Fed calendar core does not hold stops the run rather than reading as quiet.
  - The article's own figures average a whole grid of settings on modeled fills; none set a value here.
- **Data and results:** `packages/backtest/scripts/metf_gate_item174.py study`, queued after its smoke
  over the first 30 sessions. It reads `SPX-60s-full.db`, `XSP-60s-full.db` and the Treasury curve.
  Licensed: results stay under `~/.cherrypick/data/backtest/results/research/item174/`, and the register
  records the verdict without figures.
- **Forward check:** a pass is provisional and proposes paper only, with a `forward` block before its
  first trade.
- **Decides:**
  - **A pass:** a proposal for a paper group in `automations` on XSP at 3 points wide, only if the XSP
    version of the passing arm also earned over the bill here. No new package and no live path.
  - **A fail or no verdict:** METF is closed on SPX same-day options at these times, nothing is built,
    and MEIC does not change. A return needs a different signal, not another EMA pair.

```register-row
{
  "title": "METF: six afternoon SPX 0DTE credit spreads on the side a one-minute EMA pair picks, against no view",
  "legacy": false,
  "setup": "trend-vs-reversion",
  "side": "directional",
  "structure": "credit-spread",
  "window": "0dte",
  "measure": "per session, the net of up to six SPXW same-day credit spreads, 30 wide at the mid credit nearest 2.00 within 1.25 to 2.50, sold at 12:30, 13:00, 13:30, 14:00, 14:30 and 14:45 ET on the put side with the fast one-minute EMA over the slow and the call side under it (20/40 and 5/40), held to settlement or bought back the minute after the mid reaches twice the credit; after core's fees and slippage, on the buying power of every entry, and against the mean of both sides at the same slots",
  "expected": "the gated spreads earn on their buying power and beyond their delta, and more than selling both sides with no view",
  "sample": "one run 2020-01-02 to 2026-12-23, no split, sessions with a same-day expiry, Fed decision and minutes days left out; < 150 sessions = no verdict; > 10% of sessions with an unpriced slot = no verdict for that arm; any pass provisional (earlier 0DTE studies read these sessions)",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars per arm, t bar 2, tail at two years of mean net, 10,000 resamples, seed 174, Holm at 0.05 across four arms; and CONTROL_RULE: the gated net less the mean of both sides per session above zero at t 2 and in each half cut at 2023-07-01",
  "mechanism": "an afternoon trend that persists keeps price away from a spread sold behind it, so the side the trend picks collects the same premium with fewer stops",
  "card": {
    "purpose": "Find out whether a short-term trend reading picks the better side for same-day SPX credit spreads sold through the afternoon.",
    "hypothesis": "Selling puts while the fast average is over the slow one, and calls while it is under, beats selling both sides at the same times after costs.",
    "hope": "One arm earns on its buying power, beyond its own index exposure, and clearly more than the seller with no view.",
    "if_pass": "A paper group in automations on XSP, sized to the per-trade cap, is proposed with a forward check, if the XSP version also earned over the bill. No new package and nothing live.",
    "if_fail": "Multiple-entry trend following is closed on SPX same-day options, nothing is built and MEIC does not change."
  },
  "rivals": [
    {"explanation": "the premium pays, not the gate", "check": "the no-view control: both sides at the same slots and exits"},
    {"explanation": "the drift: the gate sells puts more often in a rising index", "check": "the delta bar, and results by side"},
    {"explanation": "one afternoon counted six times", "check": "the session is the observation"},
    {"explanation": "stops filled where they trigger, or triggered by a one-minute quote blowout", "check": "the fill is the next minute's quote; a stop whose fill was back under its trigger is counted apart"},
    {"explanation": "a calm span", "check": "the window holds 2020, 2022 and April 2025; the control must hold in both halves"},
    {"explanation": "a chosen setting", "check": "times, width, credit and stop are the source's; two pairs and two exits under Holm; other widths reported only"}
  ],
  "scripts": [
    "packages/backtest/scripts/metf_gate_item174.py"
  ],
  "tests": [
    "packages/backtest/tests/test_metf_gate_item174_script.py"
  ],
  "results": []
}
```
