# 140. A video's jade lizard on SLV every week: as shown, with a put wing, and with its repair roll

*Source: a video's trade of the day, reviewed by the user 2026-12-13. A short put near 25 delta on SLV
with a $1 call spread sold above it, the whole credit above the call spread's width so a rise cannot
lose, about 39 days out, half the credit taken or the trade managed at 21 days; a second guest used
the same shape to repair a losing short put, rolling it down and out at 21 days and paying for the
roll with a call spread. The owner's calls of the same day: SLV alone, from 2020 to the latest stored
session; a new lizard every week; three arms, the trade as shown, the same with a put wing that fits
the account's loss limit, and the repair roll as a pinned rule. The user's calls after the first draft
(2026-12-13): the call spread is one listed strike step wide rather than a fixed $1, so the rule keeps
its meaning at SLV's lower prices, and the repair rolls down and out as written below (approved as
built). Declared before any price is read
for it; only the store's session ledger was read (SLV's end-of-day chains are stored from
2022-05-19).*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` finds no rejected look-alike. No
study has read a jade lizard or SLV options. The nearest are the single-name short-put studies (the
skate puts, items 25, 126, 134 and 136), which sold puts on stocks at two weeks; none sold a call
spread above the put or read a metals fund.

- **Question:** does a weekly SLV jade lizard, held to half its credit or 21 days, earn over the bill
  on the buying power it holds, after costs, beyond its delta, and without a tail a year cannot earn
  back? Does the put wing or the repair roll change that?
- **Where the edge would live:** the variance premium: SLV's implied volatility above what the fund
  then moves, sold on both sides with the call side's loss capped by the credit. **What would
  falsify it:** the short put's losses on falls outrun the premiums (the capital or tail bar fails),
  or the net is only the fund's drift on a long delta (the delta bar fails).
- **The entry:** the first trading session of each week from 2020-01-02, at its close, on the
  standard monthly nearest 39 days out among those whose 21-day session is still ahead (the earlier
  on a tie). Lizards overlap: a new one opens each week whatever is still open.
  - Sell one put at the listed strike whose delta is nearest -0.25 (deltas from the kit's `Chain`,
    Black-76 off the parity forward), quoted with a bid.
  - Sell a call spread above the forward, as wide as the narrowest step between the call strikes
    listed above the forward on that chain (often $0.50 at low prices, $1 higher up): of those
    spreads whose credit, with the put's, is above that width at mid, the farthest out. A credit
    above the width means no upside risk. The short call is quoted with a bid and the long call
    quoted (a zero bid allowed).
  - **No such spread:** the week is not entered, counted as a rule skip, not as unpriced.
- **The exits:** marked at each trading day's close mid; a leg unquoted that day keeps its last
  mid. Closed at the close of the first session the position costs half its credit or less to buy
  back, before the 21-day session; else closed at the close of the first session 21 calendar days or
  fewer before the expiry. A position still open at the last stored session is marked there and pays
  no close.
- **The arms, on the same entries, each judged on its own:**
  - **`lizard`:** as shown. At risk: the put's strike value less the credit (cash-secured, as the
    account holds it).
  - **`winged`:** the same with one long put at the listed strike nearest $3 under the short put (the
    lower on a tie), bought at entry and closed with the rest; its take-profit reads its own credit.
    At risk: the larger of the put spread's width and the call spread's width, less the credit.
  - **`repair`:** the lizard, except at its 21-day close when the forward is under the short put's
    strike. There the whole lizard is bought back and, at the same close, the next monthly is sold:
    the lowest listed put at or under the old strike (quoted with a bid) that, with the farthest
    call spread one step wide (the same width rule, on that chain), takes in at least the buy-back
    at mid and more than the width, so the roll nets zero or a credit and the new lizard has no
    upside risk. The new
    lizard follows the same exits to its own 21-day close. Once only. No such pair, or no chain: the
    lizard closes as shown (`roll refused`, counted). At risk: the larger strike value less the
    smaller credit. The trade is dated by its first entry.
- **Costs:** the broker's fees from `core.fees` (open and close) and the suite's slippage model on
  each leg; 1.5 and 2 times the costs and the quarter-spread fill reported beside.
- **Window:** one run from 2020-01-02 to the last stored session, about 360 weekly entries counted
  from the calendar. One read, `RULE` splits `[]`.
- **Pass-or-fail rule** (`RULE` in the script), per arm: the kit's capital, tail and delta bars on
  its trades, t bar 2, at least 100 trades, the tail at the sample's own trades a year with 10,000
  resamples, seed 140. More than 10% of eligible entries unpriced (no chain, below the floor, no
  forward, no put; for `winged`, no wing) is no verdict for the arm. Rule skips are not unpriced:
  when they leave fewer than 100 trades, the arm is no verdict. Three arms judged on their own; no
  Holm, since each answers its own question and none is chosen among the others.
- **Coverage floor:** an entry chain below `storequality.meets`' floor (60% of quotes two-sided, 15
  strikes a side) is not entered and counts as unpriced.
- **Minimum detectable effect:** no past study read SLV options, so there is no spread of comparable
  results to plan from. The smallest mean trade the read sample detects at t 2 is reported beside
  each verdict, and for the repair against the lizard on the same entries (`repair_less_lizard`).
- **Name split (B9):** not applicable, one underlying.
- **Reported beside, never judged:** each arm under the stresses on the same bars; how trades closed
  (take profit, 21 days, rolled, roll refused, last stored session); why entries were skipped, the
  rule skips apart; the repair less the lizard on the same entries; each year; the sessions a leg
  kept its last mid.
- **Declared limits (B11):** daily closes only, so a take-profit or a fall within a day is not seen;
  SLV's options are American and early assignment is not modelled (every arm closes at 21 days or
  sooner); the call spread's long leg is far out and may bid nothing, priced at its mid; deltas and
  the forward come from each chain at r = 0; the repair rolls once and reads the next monthly's chain
  at the close it rolls on.
- **Forward check:** none at declaration. A pass changes a paper surface (below), and its forward
  check is declared in that change before it trades.
- **Data:** SLV's end-of-day chains, one request per monthly from its first entry or roll through its
  21-day session (`plan` writes them; a 20-path sample and its smoke, the fetch of the paths not
  stored, the study). The store holds SLV from 2022-05-19, so merging fetches 2020-01 to 2022-05. The
  register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **A pass:** a paper arm for the passing lizard on SLV in automations, at a declared boundary,
    with its forward check.
  - **A fail or no verdict:** no lizard arm on SLV; the repair stays a manual choice, not a rule.

```register-row
{
  "title": "A video's jade lizard on SLV every week: as shown, with a put wing, and with its repair roll",
  "legacy": false,
  "setup": "variance-premium",
  "side": "bullish",
  "structure": "jade-lizard",
  "window": "weekly",
  "measure": "per weekly entry, SLV's short put nearest -0.25 delta with the farthest call spread one listed strike step wide whose credit lifts the whole above that width, on the monthly nearest 39 days out, closed at half its credit before 21 days or at 21 days, marked at each close's mid, net of core's fees and the suite's slippage model; arms: as shown, with a long put about $3 under, and with one down-and-out roll at 21 days paid by a new call spread",
  "expected": "SLV's implied volatility is priced above what it then moves, and the credit above the call width leaves the rises costless, so the lizard earns over the bill on its buying power beyond its delta",
  "sample": "one run from 2020-01-02 to the last stored session, no split, judged once; about 360 weekly entries by the calendar; weeks with no spread lifting the credit above its width are rule skips; < 100 trades = no verdict; > 10% of eligible entries unpriced = no verdict",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars per arm, t bar 2, min 100 trades, tail a year at the sample's rate, 10,000 resamples, seed 140; coverage max skipped share 0.10",
  "mechanism": "a short put and a short call spread sell SLV's implied volatility on both sides; a credit above the call spread's width means a rise past it still keeps some credit, so only a fall below the put loses",
  "card": {
    "purpose": "Find out whether the jade lizard shown in a video earns on SLV when opened every week, and whether a put wing or the repair roll it was paired with helps.",
    "hypothesis": "A weekly SLV jade lizard closed at half its credit or at 21 days earns over the bill on the buying power it holds, after costs and beyond its delta.",
    "hope": "SLV's option premiums pay for the falls the short put takes, so a small lizard each week is worth running on paper.",
    "if_pass": "A paper arm for the passing lizard on SLV runs in automations, at a declared boundary with a forward check.",
    "if_fail": "No lizard arm on SLV, and the repair roll stays a manual choice rather than a rule."
  },
  "rivals": [
    {"explanation": "a long delta in a rising fund, not premium", "check": "the delta bar: each trade's net less its entry delta financed on the same capital"},
    {"explanation": "the short put's tail, paid in a few sharp falls", "check": "the tail bar on each arm's own trades; the winged arm caps it, and each year is reported"},
    {"explanation": "a cheap fund leaves few weeks where the credit clears the call spread's width, so the sample is the expensive weeks only", "check": "rule skips are counted and reported by year; fewer than 100 trades is no verdict"},
    {"explanation": "costs: three or four legs opened and closed each week", "check": "every net after core's fees and slippage; 1.5 and 2 times the costs and the quarter fill reported"},
    {"explanation": "the repair only moves a loss into the next month", "check": "the repair arm's trade runs to its final close, so a rolled loss that grows counts against it; it is reported against the lizard on the same entries"}
  ],
  "scripts": [
    "packages/backtest/scripts/slv_jade_lizard_item140.py"
  ],
  "tests": [
    "packages/backtest/tests/test_slv_jade_lizard_item140_script.py"
  ],
  "results": []
}
```
