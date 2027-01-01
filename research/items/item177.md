# 177. Rolling a time spread's short at 30 days, against closing the whole trade, on SPY, QQQ and IWM

*Source: the owner's question of 2027-01-01, whether there is evidence for rolling the short of a time
spread. None was found: no study here sets a roll beside a close, and a web search the same day found no
published one. Declared before any price is read for it.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names item 176, which failed. This is not
a retest of it: 176 asked whether a time spread earns and whether two exits beat holding; this asks what
to do with the short on the day the trade is due out. Other priors:

- **144 and 170:** diagonals whose short was rolled as part of the rule. Both failed on delta, and neither
  had a version that closed instead. That is why the delta bar is judged here.
- **The early-roll replay** of the pmcc module's own positions (modelled prices): rolling early lost to
  rolling at expiry on most names. It did not compare either with closing.
- **143:** closing a time spread at 21 days did not beat holding it.

**What was already read.** Item 176 read these ETFs' chains for the same front months at the same entry
day, and its result by shape, exit and ETF was seen before this was written. Its long was the next
monthly, which leaves no later month to roll into, so the trades here hold a different long, and no roll
was read. Before this was written the chain store was queried for which far expiries were listed on the
entry days, with no price read: the long's rule below comes from that.

- **Question:** on SPY, QQQ and IWM, when a monthly calendar or diagonal reaches 30 days held, does
  selling the next month against the long earn more than closing the trade there, over the bill, after
  costs and beyond its delta?
- **Where the edge would live:** the long is already owned, so a second month of decay costs one short
  leg's round trip instead of a whole new spread's. **What would falsify it:** what the roll adds is only
  the long's delta, or the long's own decay and the fall in its IV take the new short's premium.
- **The trade:** for each ETF and each standard monthly (the front), opened at the close of the first
  trading session 45 calendar days or fewer before it, one contract a leg.
  - **The long's month** is the first March, June, September or December monthly at least three monthlies
    past the front, about 135 to 200 days out at entry. It outlives the rolled short by the 45 days
    manage's roll rule asks for, and is listed by the entry day where a month between often is not.
  - **`calendar`:** sell the front's call at the strike nearest the forward and buy the long month's call
    at that strike.
  - **`call_diagonal`:** sell the front's out-of-the-money call nearest 30 delta and buy the long month's
    call nearest the forward, below the short. **`put_diagonal`:** the mirror with puts.
- **Before the decision:** closed at the first close with a loss of half the debit (the owner's stop). Such
  a trade is never rolled, so it has no row. No profit target: it would take out the winners a roll is
  meant for, and a trade's state at the decision is reported instead.
- **The decision:** the first session 30 calendar days or more after entry, at its close, when the front
  has about 15 days left.
  - **Close:** buy the short back and sell the long.
  - **Roll:** buy the short back and sell the next standard monthly at the same strike, keeping the long.
    Taken only on manage's own conditions (`roll.diagonal_short`): a credit of at least 0.10 a share, here
    at quoted mids, and on a diagonal the short beyond the long's breakeven with the credit counted. The
    next monthly is used even when a Good Friday expiry puts it 27 days on, not the rule's 28.
  - A roll refused is a close, known on the day: a counted rule skip with no row, as is a strike the next
    monthly does not quote.
- **After the roll:** closed at the first close with a loss of half the position's value at the decision,
  else at the first session 30 days or more after it. One roll only, so one month's row ends about where
  the next month's begins.
- **What is judged, per trade:** the roll less the close. The entry, and buying the old short back, are the
  same in both, so what is left is the long and the new short from the decision to the end.
  - **Net:** that position's change in value less the costs the roll pays beyond the close's: opening and
    closing the new short, and the long's close at the end less the one the close pays at the decision.
  - **Capital:** its value at the decision, which is what closing would have freed and the new credit
    did not.
  - **Delta:** its own at the decision, financed on that capital, on the long month's forward.
- **The unit judged:** the month. The three ETFs move together, so their rows in one cycle sum into one:
  net, capital and financed delta add, and the bill charged is the sum of the trades' bills.
- **The arms judged:** three, one per shape.
- **Costs:** the broker's fees from `core.fees` and the suite's slippage model on each leg.
- **Window:** one run, entries from 2016-01-04 to the last finished cycle, about 130 months. One read,
  splits `[]`.
- **Pass-or-fail rule** (`RULE` in the script), per shape: the kit's capital, tail and delta bars, t bar 2,
  at least 80 months, the tail at the sample's own rows a year with 10,000 resamples, seed 177, at most two
  years of mean net (`tail.max_ratio` 2.0), and Holm at 0.05 across the three shapes on capital and delta.
  The floor is 80 and not item 176's 100 because a month in which no ETF's trade was rolled has no row.
- **Coverage floor:** a chain below 60% of quotes two-sided or 15 strikes a side, at the entry or at the
  roll, counts as unpriced. More than 10% of an arm's eligible entries unpriced is no verdict.
- **Minimum detectable effect:** at most about 130 months, so only a large edge can pass. The smallest
  monthly mean it detects at t 2 is read from each arm's own spread beside its verdict, and a fail then
  means "no gain larger than that".
- **Name split (B9):** does not apply, three names. Each is reported alone.
- **Robustness (B13), reported beside and never judged:**
  - each shape's rolls by ETF, before and from 2020, and by whether the trade was up or down at the
    decision; the same at 1.5 and 2 times the costs;
  - **`restrike`:** a diagonal's new short at the strike nearest 30 delta that day instead of the old one;
  - **`fresh`:** the trade closed and a new one of the same shape opened that day, held to the same end: the
    other use of the money;
  - why trades had no roll, and each judged arm by year and by VIX band.
- **Declared limits (B11):** daily closes only, so a stop within a day is taken at that day's close, past
  its level; early assignment, which a dividend makes likelier on a short call, is not modelled; the
  forward and deltas come from each chain at r = 0; the three ETFs are today's most traded ones; marks are
  mids, with costs taken off. It speaks for a long three to five months past the short, not for a spread of
  two neighboring months, which has no month to roll into, nor for a deep long held for most of a year.
- **Forward check:** a pass declares its paper arm's forward block before that arm trades.
- **Data:** the ETFs' end-of-day chains, up to four requests per entry (`plan` writes them; a 20-path
  sample and its smoke, the fetch of the paths not stored, the study). The register, the Result and every
  result file stay under the home's data directory.
- **Decides:**
  - **A pass on a shape:** manage goes on suggesting the roll for that shape, graded `tested`, and a paper
    arm is proposed with its forward check.
  - **A fail or no verdict on a shape:** manage stops suggesting the roll for it and says close, unless the
    position is marked as a PMCC, where selling the next short is the trade itself.

```register-row
{
  "title": "Rolling a time spread's short at 30 days, against closing the whole trade, on SPY, QQQ and IWM",
  "legacy": false,
  "setup": "exit-rule",
  "side": "neutral",
  "structure": "time-spread",
  "window": "monthly",
  "measure": "per standard monthly, the summed SPY, QQQ and IWM rows of one shape (a call calendar at the money, or a diagonal short the front's 30-delta call or put, each over a quarterly monthly at least three monthlies later), opened 45 days before the front expiry and still open 30 days on: the net of rolling its short to the next monthly at the same strike less closing the trade that day, on the rolled position's value and delta at the decision, closed 30 days later or at a loss of half that value; net of core's fees and the suite's slippage model",
  "expected": "a fail: every earlier time spread failed, and the rolled diagonals failed on delta",
  "sample": "one run of entries from 2016-01-04 to the last finished cycle, no split, judged once; at most about 130 months of three ETFs; < 80 months = no verdict; > 10% of eligible entries unpriced = no verdict; item 176 read the same front months with another long",
  "rule": "RULE, per shape: splits [], capital, tail and delta bars, t bar 2, min 80 months, tail a year at the sample's rate, 10,000 resamples, seed 177, at most two years of mean net (max_ratio 2.0), Holm at 0.05 across the three shapes on capital and delta; coverage max skipped share 0.10",
  "mechanism": "the long is already owned, so a second month of short-dated decay costs one leg's round trip instead of a new spread's",
  "card": {
    "purpose": "Find out whether a calendar or diagonal that is due to come off is better rolled for another month or simply closed.",
    "hypothesis": "Selling the next month's option against a long already held earns more than closing the trade, after costs and beyond the market's own move.",
    "hope": "At least one shape clears every bar over about ten years, so the roll suggestion rests on evidence.",
    "if_pass": "Manage keeps suggesting the roll for that shape, marked as tested, and a paper arm of the automations module is proposed with a forward check.",
    "if_fail": "Manage stops suggesting the roll for that shape and says close, except on a position marked as a PMCC."
  },
  "rivals": [
    {"explanation": "the roll only earns the market's move through the long", "check": "the delta bar charges the rolled position its own delta at the decision, financed on the same capital; the put diagonal leans the other way"},
    {"explanation": "the whole trade did well, not the roll", "check": "the row starts at the decision: the entry and the old short's buy-back are the same in both ways"},
    {"explanation": "three ETFs that move together are counted as three results", "check": "their rows in a cycle sum into one month row before anything is judged"},
    {"explanation": "three shapes, one lucky", "check": "Holm at 0.05 across the shapes on capital and delta"},
    {"explanation": "any time spread opened that day would have done as well", "check": "a fresh spread of the same shape on the same entries is reported beside"},
    {"explanation": "costs", "check": "core's fees and the slippage model on every leg; the rolls at 1.5 and 2 times the costs are reported beside"}
  ],
  "scripts": [
    "packages/backtest/scripts/time_spread_roll_vs_close_item177.py"
  ],
  "tests": [
    "packages/backtest/tests/test_time_spread_roll_vs_close_item177_script.py"
  ],
  "results": []
}
```
