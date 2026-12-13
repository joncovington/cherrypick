# 131. The earnings iron condor with its short strikes at a fixed delta, no stop and no PEAD gate, from 2020

*Source: the user, 2026-12-11. In the earnings paper ledger, `strat_test:iron_condor` showed a few large
losses that decided its result, and no figure recorded at entry told them apart from the rest. The user
asked whether condors whose short strikes sit further out would do better, and settled the design the
same day: a new backtest with no PEAD gate and no stop, from 2020 to now; a 50% take profit, otherwise
held to expiry; item 31's names plus the names the paper condor traded. Declared here before any of it is
computed.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names no rejected look-alike. **Item
31** (failed) replayed the earnings module's whole paper rule, the condor among its arms, on 2020-01-22 to
2023-12-31, with the module's stop and PEAD gate, and found the condor lost after costs. This item drops
both, moves the short strikes, and runs 2020 through 2026-12-04 on more names. It shares item 31's
events (its calendar reading, imported) and reads sessions item 31 read for the condor with other
exits. The delta question was raised after looking at the paper ledger's condor results from
2026-07-15 to 2026-12-09, and those sessions are inside this window.

- **Question:** sold the session before an earnings report and held to a 50% take profit or to expiry,
  does the iron condor earn on its capital after costs when its short strikes sit at 0.20, 0.15 or 0.10
  delta, or at the expected move as the module places them today?
- **Where the edge would live:** a **risk premium**. The options' implied move into a report exceeds the
  move that follows, and the seller is paid for carrying the event. Moving the shorts out is **payoff
  shaping**: it trades credit for distance. It earns more only if the tail beyond the expected move is
  priced richer than it pays out. **What would falsify it:** every arm's net on capital is zero or
  negative after costs, or a delta arm's pass rests on one half of the window or one half of the names.
- **The events:** Dolt's `earnings_calendar` rows with a stated timing ('After market close' or 'Before
  market open') from 2020-01-22 through 2026-12-04, read as item 31 reads them. An after-close report
  enters that day, a pre-market report the session before. An entry session that closes early is left
  out (half days are not traded). One event per name and date.
- **The universe (187 names):** item 31's 141 names, the liquidity verdict's `tradable` list of
  2026-10-30, and the 46 more that the earnings paper ledger's condor arm traded from 2026-07-15 to
  2026-12-09. Both lists are **hindsight**: the first is liquid today, and the second was picked by
  what paper happened to trade. Both are written into the script (`ITEM31_NAMES`, `PAPER_NAMES`), and
  results on each are reported apart.
- **The admission, the same for every arm:** the front weekly (the nearest on or after the reaction
  date, item 31's `front_expiry`) at most 9 calendar days from entry, and the expected move at least 4%
  of spot. An event that fails is skipped for every arm and counted by reason.
- **The structures, from the entry session's end-of-day chain:**
  - **Spot** is the chain's parity forward. **The expected move** is 0.85 times the at-the-money
    straddle's mid (the module's definition).
  - **`em`** (the control): shorts at the listed strikes nearest spot plus and minus the expected move.
  - **`d20`, `d15`, `d10`**: the OTM call and put whose delta is nearest 0.20, 0.15 or 0.10. Each
    strike's delta comes from its own implied volatility, so the skew is in it.
  - **Wings, as the module sizes them:** the strangle's mid credit times 2.5, 3.0 or 3.5 by the IV/RV
    band (under 1.25, under 1.75, above), or 3.0 without a ratio. The ratio is Dolt's
    `volatility_history` before the entry session, read as item 31 reads it. Each long is at the listed
    strike nearest its short plus or minus that width, strictly beyond it.
  - **Size:** one contract a leg; a structure risking more than $5,000 (5% of the module's paper
    capital) is skipped and counted.
- **The exit:** each later session's close marked at mid; the first at or under 50% of the credit
  closes there. Otherwise the condor settles at intrinsic against the expiry session's parity
  forward. No stop, no PEAD gate, no session cap, no pin guard.
- **Costs and fills:** mid less the suite's slippage (`fees.slippage_dollars`) on both sides, core's
  fees to open and close, and the settlement fee on legs that finish in the money. Columns that add up:
  gross, fees, slippage, net.
- **What each trade carries to the kit:** net in whole-position dollars; the wider wing less the credit
  as buying power; calendar days held; the Treasury 3-month yield as the bill; and the entry delta
  (the four legs' deltas) financed from the entry forward to the exit's.
- **Windows (the suite's split):** the earnings calendar starts in 2020, so this study has **no design
  part**. One run, judged once: `splits: []`.
- **The rule (`RULE` and `HALVES` in the script); a pass needs both:**
  - **`RULE`, the three bars** (`cherrypick.backtest.study.rule`) per arm: capital and delta at
    one-sided t of at least 2.0; tail, 10,000 resamples, seed 131, a year at the sample's own rate;
    Holm across the four arms at 0.05 on the capital and delta bars. Fewer than 150 trades in an arm is
    no verdict for it.
  - **`HALVES`:** the arm's mean net over buying power above zero in each time-half (split 2023-07-01)
    and in each name-half (`robustness.name_half`, B9). A pass the bars give that fails here is
    recorded as a fail, with the half named.
- **Paired by default:** every arm is built on the same admitted events, and each delta arm less `em`
  on the same events is reported.
- **Coverage floor:** an event whose entry chain is missing, or whose legs have no two-sided quote or
  no delta, is skipped and counted by reason, per arm and for the event. No share of them is declared
  as a no-verdict floor; the counts are reported beside the verdict.
- **Minimum detectable effect:** computed by the run from the spread of its own trades
  (`planned_mde`), stated beside the verdict, so a no verdict reads "no edge larger than X".
- **Reported, never judged:** per arm the net, gross, fees and slippage; win rate; mean net over
  buying power; the mean of the worst 5% of trades; the share of all losses taken by the worst 2% of
  trades; the mean short call and put deltas; exits by kind; the IV/RV bands; item 31's names apart
  from the paper names; every year; both halves; each delta arm less `em`; skips by reason; the long
  run (`study.longrun`). Added before any run (2026-12-11, the user's call):
  - **Two more exits on the same entries** (`EXITS`): `hold`, every condor held to expiry with no
    take profit; and `paper`, the module's paper rule as session closes can show it (the take profit,
    a stop when buying back costs 1.5 times the credit, a loser closed at the first session's close
    after entry, and the three-session cap). Each arm's net and exits under both.
  - **The 20 worst trades per arm,** by name and date, so the arms can be read event by event.
  - **Each arm by its average short delta** (under 0.20, 0.20-0.25, 0.25-0.30, 0.30 and up), the bands
    the paper condor's own deltas suggested.
  - **The `em` arm beside the paper ledger** (`strat_test:iron_condor`): on the events both traded
    (same name and entry session), the count matched, the share whose four strikes agree within one
    listed strike, both credits, both nets (and the backtest's `paper` exit beside them), and each
    side's exits, event by event. This reads the paper ledger's closed rows; it judges nothing.
- **Rival explanations, each with its check:**
  - *The premium is ordinary decay, not the report:* not checked here. Item 31's no-report control
    covers it for the module's own placement, and this item does not repeat it.
  - *A few large reports decide it:* the worst 2% share and the worst 5% mean are reported per arm,
    and a pass must hold in both halves of the window and of the names.
  - *The paper names were chosen after their results:* item 31's names and the paper names are
    reported apart, and a pass must hold in both name-halves, which mix the two lists.
  - *The delta question was raised after looking at paper results:* said out loud above. The four arms
    are fixed here; no other delta is tried.
- **Declared limits:**
  - End-of-day chains: entry at the entry session's close, not the module's 15:40 bar; the take
    profit is seen only at a session's close, so a touch inside a session is missed; no mark is read
    on the expiry session, which settles at intrinsic.
  - The module's other screens (term structure, at-the-money delta, open interest, the volume floors,
    the liquidity verdict at the time) are not applied; the expected-move floor and front-expiry cap
    are.
  - The expiry forward stands in for the stock's closing price at settlement.
  - Both name lists are hindsight (above).
- **Data and results:** `packages/backtest/scripts/earnings_condor_delta_item131.py`, on the study
  kit's end-of-day chain mode (`chainsource`), queued with `run.py queue-chain`: the plan, a
  20-path sample fetch and a smoke, the full fetch, then the study. It reads the end-of-day chain store,
  Dolt's `earnings`, `stocks` and `options` databases, and the Treasury curve. Licensed: results stay
  under `~/.cherrypick/data/backtest/results/research/item131/`, and this plan records the verdict
  without figures.
- **Decides:**
  - **A pass** for a delta arm: propose that delta as the paper condor's short-strike rule at a declared
    boundary, with a `forward` block declared before it trades. A pass for `em` alone: the module's
    placement earns without the stop and the gate, and dropping those is proposed instead.
  - **A fail or no verdict** for every arm: the earnings condor does not earn after costs wherever its
    shorts sit, and retiring `strat_test:iron_condor` is put to the user.

```register-row
{
  "title": "The earnings iron condor with its short strikes at a fixed delta, no stop and no PEAD gate, from 2020",
  "legacy": false,
  "setup": "earnings-premium",
  "side": "neutral",
  "structure": "options",
  "window": "weekly",
  "measure": "Dolt earnings_calendar stated-timing reports 2020-01-22 to 2026-12-04 on 187 names (item 31's 141 and the 46 more the paper condor traded); the front weekly at most 9 days out and an expected move (0.85 x the ATM straddle mid) at least 4% of spot; an iron condor sold at the entry session's end-of-day mid less the suite's slippage, shorts at the expected move (em) or the OTM strikes nearest 0.20, 0.15 or 0.10 delta, wings the strangle credit times 2.5/3.0/3.5 by IV/RV band; closed at the first session close at or under 50% of the credit, else settled at intrinsic; core's fees and settlement fees",
  "expected": "a delta arm's net clears the bill on its buying power and its own financed delta at t 2.0 after Holm across the four arms, with a tail a year's net covers, and stays above zero in both time-halves and both name-halves",
  "sample": "one run, all holdout under the suite's 2020-01-01 split (no design part), judged once; item 31 read 2020-2023 for the module's condor with its stop and gate; the paper condor's 2026-07-15..2026-12-09 results were seen before this was declared; < 150 trades in an arm = no verdict",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars per arm, t bar 2.0, tail a year at the sample's rate, 10,000 resamples, seed 131, Holm alpha 0.05 across the four arms on capital and delta; HALVES: mean net over buying power > 0 in each time-half (2023-07-01) and each name-half; a pass needs both",
  "mechanism": "the implied move into a report overstates the move that follows, and short strikes further out trade credit for distance, earning more only if the tail past the expected move is priced richer than it pays",
  "card": {
    "purpose": "Test whether the earnings iron condor earns once its short strikes sit further out, with no stop and no PEAD gate.",
    "hypothesis": "Shorts at a lower delta give up some credit but avoid most of the large losses that decide the condor's result.",
    "hope": "At least one delta arm clears the three bars and holds in both halves of the window and of the names.",
    "if_pass": "The passing delta is proposed as the paper condor's short-strike rule at a declared boundary, with a forward check declared before it trades.",
    "if_fail": "The earnings condor is closed wherever its shorts sit, and retiring the paper condor arm is put to the user."
  },
  "rivals": [
    {
      "explanation": "a few large reports decide the result",
      "check": "the worst 2% share and worst 5% mean reported per arm; a pass must hold in both time-halves and both name-halves"
    },
    {
      "explanation": "the paper names were chosen after their results",
      "check": "item 31's names and the paper names reported apart; a pass must hold in both name-halves, which mix the two lists"
    },
    {
      "explanation": "the delta question was raised after looking at paper results",
      "check": "said out loud in the declaration; the four arms are fixed and no other delta is tried"
    },
    {
      "explanation": "the premium is ordinary decay, not the report",
      "check": "not checked here; item 31's no-report control covers the module's own placement"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/earnings_condor_delta_item131.py"
  ],
  "tests": [
    "packages/backtest/tests/test_earnings_condor_delta_item131_script.py"
  ],
  "results": []
}
```
