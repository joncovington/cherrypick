# 143. Exits for debit calendars, diagonals and butterflies: closed at 21 days or stopped at a loss of the target, against holding to expiry

*Source: the owner's 2026 review of the real account's trade records (manage `trades`, 2026-12-13).
Trades held past 30 days and trades left to expire lost most of the year's hand P&L; calendars,
diagonals and butterflies were most of them. The proposed rule: close or roll by 21 days to expiry,
and close any trade that has lost about what it was expected to make. The owner's calls of the same
day: three shapes (calendars, diagonals and butterflies); the target a quarter of the debit, so the
stop is a loss of a quarter of the debit; four exits on the same trades; the options-tradable names;
one read from 2020, no split. Declared before any price is read for it.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` finds no rejected look-alike. The
time-spread scanner has no tested edge, and no study compared exits on single-name time spreads.

- **Question:** on liquid names, does closing a debit calendar, diagonal or butterfly at 21 days, or
  stopping it at a loss of a quarter of its debit, or both, beat holding it to the front expiry on the
  same trades, after costs and beyond the bill on the debit?
- **Where the edge would live:** the last three weeks of a front option's life carry most of its gamma;
  a long-premium-at-risk position held into them loses more on a move than its remaining theta pays.
  **What would falsify it:** holding to expiry earns as much or more on the same trades (the paired
  difference fails the capital bar), or the stop cuts trades that would have recovered.
- **The entry:** for each name and each standard monthly from 2020, the first trading session 45
  calendar days or fewer before it, at its close. The back month is the next standard monthly.
  - **Calendar:** sell the front's call at the strike nearest the forward and buy the back's call at
    the same strike, both two-sided.
  - **Diagonal:** sell the front's call nearest 30 delta (out of the money) and buy the back's call at
    the strike nearest the forward, below the short.
  - **Butterfly:** on the front, buy one call at body less the width, sell two at the strike nearest the
    forward (the body), buy one at body plus the width; the width the listed equal width nearest 5% of
    the forward whose strikes are both listed and quoted (a zero bid allowed on the upper wing).
  - A shape the chain cannot make is unpriced for that shape; a shape that is not a debit at mid is a
    rule skip.
- **The exits, on the same trades:** marked at each close's mid (a leg unquoted keeps its last mid).
  Every exit takes a gain of a quarter of the debit at the first close it is reached.
  - **`hold`:** otherwise held to the front expiry's session, closed there at its close.
  - **`t21`:** otherwise closed at the first session 21 calendar days or fewer before the front expiry.
  - **`stop`:** otherwise closed at the first close the position has lost a quarter of its debit, else
    held to the front expiry.
  - **`both`:** the stop or the 21-day close, whichever comes first.
  - A position open at the last stored session is marked there and pays no close.
- **The arms judged:** for each shape, each of `t21`, `stop` and `both` against `hold`, nine arms
  (`calendar:t21` and so on). Each arm's trade is the rule's net less hold's net on the same entry, on
  the debit as its capital, with no delta (the two hold one position until one of them leaves).
- **Costs:** the broker's fees from `core.fees` (open and close, by contract) and the suite's slippage
  model on each leg; 1.5 and 2 times the costs reported beside.
- **Window:** one run from 2020-01-02 to the last stored session, about 12,000 name-months by the
  calendar. One read, `RULE` splits `[]`.
- **Pass-or-fail rule** (`RULE` in the script), per arm on its paired rows: the kit's capital and tail
  bars, t bar 2, at least 100 trades, the tail at the sample's own trades a year with 10,000
  resamples, seed 143; the delta bar does not apply. More than 10% of eligible entries unpriced is no
  verdict. A pass must also hold in both name halves. Nine arms; no Holm, since each shape's rule
  answers its own question and none is chosen among the others.
- **Coverage floor:** an entry whose front or back chain is below `storequality.meets`' floor (60% of
  quotes two-sided, 15 strikes a side) is not entered and counts as unpriced for every shape.
- **Minimum detectable effect:** no past study compared these exits, so there is no spread of
  comparable results to plan from. The smallest mean paired difference the sample detects at t 2 is
  reported beside each verdict.
- **Name split (B9):** applies, about 150 names.
- **Reported beside, never judged:** every shape and exit on its own trades (the kit's bars at 2,000
  resamples, `absolute`); each arm under the cost stresses; how trades closed; why entries were skipped;
  each name half's verdict; each arm's trades by entry IV (the at-the-money call's IV on the long leg's
  expiry, the front for the butterfly, in the lower, middle or upper third of that name's entries) and
  by whether that IV rose or fell to the exit, with trades, net and return on risk in each (`iv`).
- **Declared limits (B11):** the names are today's options-tradable list (hindsight); the IV thirds are
  cut over the whole sample's entries, which no trader had at entry, so they describe the regimes and
  are no entry filter; daily closes only, so a stop or a target within a day is not seen and is taken at
  that day's close; the expiry session's front mid stands in for its settlement; American options and
  early assignment of the short front call are not modelled; the forward and deltas come from each chain
  at r = 0.
- **Forward check:** none at declaration. A pass changes the manage ruleset (below), and its forward
  check is declared in that change.
- **Data:** the names' end-of-day chains, two requests per entry (front and back) from the entry
  through the front expiry (`plan` writes them; a 20-path sample and its smoke, the fetch of the paths
  not stored, the study). The register, the Result and every result file stay under the home's data
  directory.
- **Decides:**
  - **A passing rule for a shape:** manage's ruleset gets that exit for that shape (a time or loss exit
    with `tested` evidence), at a declared boundary.
  - **A fail or no verdict:** the exit stays a hand judgment, said so in the review; no rule changes.

```register-row
{
  "title": "Exits for debit calendars, diagonals and butterflies: closed at 21 days or stopped at a loss of the target, against holding to expiry",
  "legacy": false,
  "setup": "exit-rule",
  "side": "neutral",
  "structure": "time-spread",
  "window": "monthly",
  "measure": "per name and standard monthly, a call calendar at the money, a call diagonal short the front's 30-delta call over the next monthly's at-the-money call, and a long call butterfly at the money with wings about 5% out, each entered 45 days before the front expiry and taken at a gain of a quarter of its debit; the exits closed at 21 days, at a loss of a quarter of the debit, or both, each read as its net less holding to the front expiry on the same trade, net of core's fees and the suite's slippage model",
  "expected": "the front option's last three weeks carry more gamma than the theta left pays for, so leaving at 21 days or at a loss of the target loses less than holding to expiry",
  "sample": "one run from 2020-01-02 to the last stored session, no split, judged once; about 12,000 name-months over the options-tradable names, three shapes each; < 100 paired trades = no verdict; > 10% of eligible entries unpriced = no verdict; a pass must hold in both name halves",
  "rule": "RULE: splits [], the kit's capital and tail bars on each rule's paired difference from hold (delta not applicable), t bar 2, min 100 trades, tail a year at the sample's rate, 10,000 resamples, seed 143; coverage max skipped share 0.10; B9 name halves on a pass",
  "mechanism": "a debit time spread or butterfly is short the front's gamma near expiry; a time exit leaves before the gamma peaks, and a loss exit cuts a trade the move has already gone against",
  "card": {
    "purpose": "Find out whether closing calendars, diagonals and butterflies at 21 days, or at a loss of what they aimed to make, beats holding them to expiry, the habit that cost the most in the 2026 review.",
    "hypothesis": "On the same trades, a 21-day close, a stop at a loss of a quarter of the debit, or both, nets more than holding to the front expiry after costs.",
    "hope": "A simple exit rule turns the year's long-held and expired losers into small losses without giving up the winners.",
    "if_pass": "Manage's ruleset gets the passing exit for that shape, with tested evidence, at a declared boundary.",
    "if_fail": "The exit stays a hand judgment and no manage rule changes."
  },
  "rivals": [
    {"explanation": "the exit only avoids costs or adds them", "check": "every net after core's fees and slippage, the exit's closing cost included; 1.5 and 2 times the costs reported"},
    {"explanation": "the stop cuts trades that would have recovered", "check": "the stop arm is judged on its net against hold on the same trades, so a recovered trade counts against it"},
    {"explanation": "a few names or one year carry the difference", "check": "a pass must hold in both name halves; each shape and exit is also reported on its own trades"},
    {"explanation": "the target taken early hides the exit's effect", "check": "every exit takes the same target, so the paired difference is the exit alone"},
    {"explanation": "survivors: today's tradable list", "check": "declared as hindsight; each entry still needs chains that clear the coverage floor"}
  ],
  "scripts": [
    "packages/backtest/scripts/time_spread_exits_item143.py"
  ],
  "tests": [
    "packages/backtest/tests/test_time_spread_exits_item143_script.py"
  ],
  "results": []
}
```
