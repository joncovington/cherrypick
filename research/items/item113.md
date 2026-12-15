# 113. manage's short-leg buy-back on a SPY condor: less drawdown for what it gives up?

*Source: the user, 2026-12-02, reading the evaluation's `CLOSE_LEGS` lines on three condors and asking
whether the rule beats leaving the leg in place. `legs.short_take_profit` buys back a short leg that has
given up 80% of its premium, with the wing that only protected it, while the rest of the trade stays
open. Its evidence grade is `mechanics` ("nothing left to earn"): no test stands behind it. The user
chose efficiency as the bar (2026-12-02), as for item 111: the rule removes risk, so the question is
whether it removes more drawdown than it costs, not whether it makes more dollars. Declared here before
this replay is run.*

**What was seen first, said out loud.**
- **This store's dates, for other exits.** The 2026-10-20 strangle-management test read 45-day SPY
  strangles over 2017-2026 here (its untested-side roll included), and item 53 read 7- to 28-day
  strangles and condors over both windows. No study has closed one leg of a condor and kept the rest.
- **A crash check of this script over 2017's expiries** printed counts only (condors built, drops,
  entry days), no net.
- **The trades that prompted it:** three condors the evaluation flagged, all losing when the rule
  fired. They are not in this store and are not used here.

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names items 59 and 63 (failed): a
45-day IWM condor closed at half its credit or 21 days, and a 7-day time stop on it. Both asked whether
a whole-trade exit earns; neither closed one side. Item 53 (failed) found no exit beating manage's for
short premium opened inside 30 days.

- **Question:** on the same SPY condors, does buying back a short leg at 80% captured, with its wing,
  earn more per unit of drawdown, with a smaller drawdown, than leaving it in place?
- **Where the edge would live:** **the reversal**. When one side is 80% captured while the whole trade is
  under its 50% target, the other side is under pressure, and the market can come back through the
  captured side. Buying it back for the last fifth of its premium removes that risk. If the reversal costs
  more than the buy-backs together, the drawdown falls by more than the net.
- **The trades:** on each standard SPY monthly in the licensed `SPY-monthly-1545.db`, one iron condor
  opened at the 15:45 ET mark of the stored session 45 to 48 days before the expiry, the nearest 45: the
  out-of-the-money call and put whose |delta| is nearest 0.16, two-sided only; long wings at the listed
  strike nearest 1% of the entry spot beyond each short. One contract.
- **The arms**, on the same condors:
  - **`leave`**: manage's whole-trade credit rules as shipped (`rules.DEFAULT_RULES`): the stop at a loss
    of 1x the credit, or half the max loss where that is smaller; the 50% take profit; the 21-DTE time
    exit, closed (a roll is not modelled). `credit.breached` is not modelled (see the limits).
  - **`buyback`**: `leave` plus `legs.short_take_profit` at 80%: a short whose mid has fallen to a fifth
    of its entry mid is bought back with the wing beyond it, while another leg stays open.
  - **`buyback-70`** and **`buyback-90`**: the same at 70% and 90%. Design only, reported, never judged
    (the neighbors).
- **The replay, as manage judges a chain:** on each stored 15:45 mark after the entry, in manage's order
  (a whole-trade close outranks a leg close): the time exit, the stop, the take profit, then the leg rule.
  After a buy-back, the whole-trade rules read the chain's net cash: the credit is the entry's less the
  buy-back, at mid, and the max loss is the open side's width less it. A leg without a two-sided quote
  keeps its last mid, and no trigger but the time exit is read that session. At a forced close it is
  priced adversely: a short at intrinsic plus its entry spread, a long at intrinsic less it, never below
  zero. A leg close that leaves nothing open (both shorts captured on one mark, or the last side's)
  ends the condor that session. Fills at mid with core's fees (`fees.ic_open_fee`, `fees.ic_close_fee`
  by the legs closed) and the suite's slippage (`fees.slippage_dollars`).
- **The observation:** one session. Each arm is marked at every stored session: a session's net is the
  change in the open legs' mid value less the fees and slippage paid that session. A session with
  nothing open counts zero. A condor belongs to the window it was entered in. A half day (a 13:00 ET
  close, before the 15:45 mark) is not a session: nothing enters, marks or exits on one, and it is not
  counted as missing.
- **The rule (`EFFICIENCY`, judged), `buyback` against `leave`, all must hold:**
  - **efficiency:** `buyback`'s mean session net over its 99th-percentile drawdown of a 252-session path
    is at least `leave`'s. The drawdown comes from a stationary bootstrap of whole sessions with a mean
    block of 21 sessions, about one condor's life (10,000 resamples, seed 113). Only an arm whose mean is
    above zero can win this check, and one that earns beats one that does not.
  - **less drawdown:** `buyback`'s 99th-percentile drawdown is below `leave`'s.
  - **paired bootstrap:** in at least 95% of 2,000 paired draws, `buyback`'s path efficiency (mean over
    the path's worst fall) strictly beats `leave`'s by the same ordering. Each draw is one path of the
    window's length, on the same session indices for both arms (mean block 21, seed 113).
  - **each time-half** (design only): the efficiency check holds in each half of the window's sessions.
  - **its own net:** `buyback`'s mean session net is above zero, and still above zero with its fees at
    1.5x and a quarter of each quote's spread as slippage.
  - **No verdict:** fewer than 40 condors or fewer than 10 buy-backs in the window; more than 5% of its
    trading days missing from the store; a compared figure that is not a number; and **neither arm
    earning**. Efficiency cannot order two arms that lose, so that window is no verdict, not a fail, and
    the paired difference and the tails below answer it instead.
- **Windows, one run cut at a split:** condors entered 2017-01-01 to 2021-12-31 are the design, from
  2022-01-01 through the store's last session the holdout. The holdout is read (judged and reported) only
  after a design pass; it is judged on the same checks without the halves. A pass needs both.
- **Net over buying power is reported, not judged** (item 111 judged it). A buy-back lowers the credit
  the remaining side holds, which raises that side's max loss, so `buyback` holds at least `leave`'s
  buying power on every session. The ratio could then pass only by out-earning `leave` in dollars,
  the bar the user declined.
- **Reported, never judged:**
  - per arm: its own mean, drawdown and stress, and its summed net over its summed buying power (each
    session's open max loss, `(wider width - credit) x 100`); per condor its mean net, worst, worst-5%
    mean, win share, exits by reason (the time exit, the stop, the take profit, the legs closing it),
    forced legs;
  - against `leave`, on the same condors: the mean paired difference and its t, and on the condors where
    the leg rule fired (the only ones it changes) the count, the mean difference, how many came out ahead
    or behind, how many `leave` lost, and how many ended by another exit;
  - the two neighbors' efficiency, design only;
  - the kit's three bars (`RULE`: capital against the 3-month bill, tail, no delta bar) on `leave` and
    `buyback`, on the parts the verdict read.
- **Rival explanations, each with its check:**
  - *The rule is a size cut:* closing a side early holds less risk for fewer days. **Check:** efficiency
    is net over drawdown, so a plain cut, which scales both, leaves it level and fails (the efficiency
    check needs at least `leave`'s, and the drawdown check strictly less with it).
  - *Luck in a few reversals:* **Check:** the paired bootstrap, each design half, and the holdout.
  - *Costs:* the buy-back pays two more legs' fees and slippage. **Check:** its own net at 1.5x fees and
    a quarter of the spread.
  - *A chosen threshold:* **Check:** 80% is manage's shipped value, never tuned; the neighbors are
    reported, never used to choose.
- **Declared limits:**
  - SPY only, standard monthlies only (the store holds no weeklies): it says nothing name by name about
    the single stocks and other ETFs manage also judges.
  - One mark a session at 15:45, so a trigger between marks fills at the next one; every arm reads the
    same marks.
  - Early assignment and ex-dividend exercise are not modelled. The 21-day exit keeps most condors clear
    of SPY's quarterly ex-dates.
  - A closed side is never re-opened or rolled toward the money (manage's `roll.untested_side` is off by
    default and is not this rule).
  - In a cash account the buying power of a condor is its wider side, so closing the captured side
    frees none.
  - **`leave` is manage's credit rules less one:** `credit.breached` (on by default) closes a trade whose
    short is in the money once what is left to win falls under half of what is left to lose, judged on a
    Black-Scholes profile. It is not modelled in either arm, and it fires on tested condors, the ones this
    rule touches. Both arms lack it alike, so the paired reading stands, but neither arm is manage
    exactly.
- **Data and results:** `packages/backtest/scripts/short_leg_buyback_item113.py study`, queued with
  `run.py queue-chain` after its smoke (2017's expiries, never a verdict). No fetch: the store is on disk.
  Licensed: results stay under `~/.cherrypick/data/backtest/results/research/item113/`, and this plan
  records the verdict without figures.
- **Decides:**
  - **A pass:** `legs.short_take_profit` keeps its 80% and its grade moves from `mechanics` to `tested`,
    citing this study.
  - **A fail:** a proposal to turn the rule off by default (an override turns it back on), its grade
    `contested`.
  - **No verdict** (too few buy-backs, or neither arm earning): the rule stays as it is, graded
    `mechanics`, and the README's evidence column cites this study's reported paired difference by
    direction only.

```register-row
{
  "title": "manage's short-leg buy-back on a SPY condor: less drawdown for what it gives up?",
  "legacy": false,
  "setup": "leg-management",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "monthly",
  "measure": "session net in $ at one contract (a session with nothing open at zero), buyback against leave on the same SPY monthly condors opened about 45 DTE at 16 delta with wings 1% of spot beyond: manage's whole-trade credit rules (1x-credit stop, 50% take profit, 21-DTE exit) without and with legs.short_take_profit at 80%; judged on the mean over the 99th-percentile 252-session drawdown, the drawdown itself and a paired bootstrap of the two",
  "expected": "buying back a short at 80% captured removes the reversal through the captured side for a fifth of its premium and two legs' costs, cutting the drawdown more than the net: efficiency at least leave's, drawdown below it",
  "sample": "condors entered 2017-01-01..2021-12-31 (design) then 2022-01-01 to the store's last session (holdout, read only after a design pass), from the licensed SPY-monthly-1545 store; this store's dates were read before for other exits (the 2026-10-20 strangle test, item 53); < 40 condors or < 10 buy-backs in a window = no verdict",
  "rule": "EFFICIENCY, all must hold, buyback against leave: mean session net over the 99th-percentile 252-session drawdown (stationary session bootstrap, mean block 21, 10,000 resamples, seed 113) at least leave's, an arm that does not earn never passing; the drawdown below leave's; buyback's path efficiency strictly ahead in at least 95% of 2,000 paired draws; the efficiency check in each time-half (design); its own mean net above zero at 1.5x fees and a quarter of the spread; neither arm earning, more than 5% of trading days missing, or a NaN = no verdict. Holdout: the same checks without the halves, read only after a design pass. Reported, never judged: net over buying power (a buy-back raises the remaining side's, so as a bar it would read dollars), the paired difference on the condors where the rule fired, the tails, the neighbors at 70% and 90%, the kit's three bars; credit.breached is not modelled in either arm",
  "mechanism": "one side 80% captured while the condor is under its 50% target means the other side is under pressure; a reversal through the captured side costs more than the fifth of its premium the buy-back pays, so closing it trims the drawdown more than the net",
  "rivals": [
    {
      "explanation": "a size cut",
      "check": "efficiency is net over drawdown, so a plain cut scales both and leaves it level; the drawdown check then still needs strictly less"
    },
    {
      "explanation": "luck in a few reversals",
      "check": "the paired bootstrap, each design half, and the holdout"
    },
    {
      "explanation": "costs",
      "check": "its own net at 1.5x fees and a quarter of the spread"
    },
    {
      "explanation": "a chosen threshold",
      "check": "80% is manage's shipped value; neighbors at 70% and 90% reported, never used to choose"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/short_leg_buyback_item113.py"
  ],
  "tests": [
    "packages/backtest/tests/test_short_leg_buyback_item113_script.py"
  ],
  "results": []
}
```
