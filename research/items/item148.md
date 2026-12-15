# 148. Item 144's out-of-the-money call diagonals, entered once both monthlies are listed and judged one month at a time

*Source: the owner's review of item 144's result, 2026-12-14. Item 144 skipped a large share of its OTM
diagonal cycles as unpriced. Reading the chain store showed why: a name on a quarterly option cycle does
not list the next monthly until the monthly before the front expires, so on item 144's fixed entry day
the long leg often did not exist yet. Its bars also read each name-month as an independent trade,
though names entered the same month move together. The owner's calls of the same day, before any
price is read for this item: wait for the listing, and judge one row per month. Later the same day,
also before any read: a name with no options on its path and a chain below the liquidity floor are
rule skips, not unpriced, and the tail bar is not judged.*

**What was seen first, said out loud.** Item 144 is recorded failed. Its two OTM arms each missed one
bar there (`otm_35_15` the tail bar, `otm_40_10` the delta bar), on trades that this item re-reads in
the same window. So this is a retest on read data, not a fresh sample: a pass here is a pass on
history already read once, and the paper arm it leads to carries the forward check (below).
`otm_35_15` failed item 144 on the tail bar alone, and this item does not judge the tail bar, on
nearly the same trades: its pass would say nothing about the tail that failed it there. Item 144 also
counted names with no options and illiquid chains as unpriced, which put both arms over its coverage
floor; here they are rule skips, so this item judges a narrower, tradable sample. What changes is declared below and nothing else: the entry day, the unit
judged, which skips count against coverage, and the bars judged.

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names item 144 itself, a failed
look-alike. This item retests its two OTM arms; the PMCC-style diagonal and the condor are not retested.

- **Question:** on liquid names, does a monthly out-of-the-money call diagonal, long the next monthly's
  call and short the front's, earn over the bill on its debit, after costs and beyond its delta, once
  each trade opens on a day both its monthlies are listed and the
  months, not the name-months, are the evidence?
- **Where the edge would live:** the front month's faster time decay on the short call against a long
  call one month further out, at strikes above the money. **What would falsify it:** the month rows
  earn only their delta in a rising market (the delta bar fails), or the long call's decay outruns the
  short's (the capital bar fails).
- **The cycle:** for each name and each standard monthly (the front) from 2020, and the monthly after
  it (the next).
  - **Entry:** the declared entry is the first trading session 30 calendar days or fewer before the
    front. From it, the trade opens on the first session, of the declared entry and the 5 after it and
    before the close, on which the vendor's answer for the name lists both the front and the next
    monthly. Whether a missing chain is "not listed" is read from the declared path's own record:
    a path the vendor answered whole without a chain that session had not listed the expiry yet. Not
    listed within those sessions is a rule skip, and so is a path the vendor answered with no chain at
    all (the name had no such options); both are counted. A path refused or never fetched is unpriced
    at once (no waiting past it).
  - **`otm_35_15` and `otm_40_10`:** at the entry session's close, buy the next monthly's call nearest
    35 (or 40) delta and sell the front's call nearest 15 (or 10) delta, out of the money, two-sided.
    The long's delta must land in 30-40 and the short's in 10-20, the short strike above the long, a
    debit at mid, at most 75% of the strikes' width; otherwise a rule skip, counted. No roll: both legs
    close at the session before the front expiry. At risk: the debit.
  - Marks at each needed close's mid; a leg unquoted keeps its last mid.
- **The unit judged:** every name's trade in a cycle sums into one month row: net, debit and financed
  delta add, the days are weighted by debit and the rate by debit and days, so the bill charged the
  month equals the sum of its trades' bills. About 80 months.
- **Costs:** the broker's fees from `core.fees` and the suite's slippage model on both legs, opened and
  closed; 1.5 and 2 times the costs reported beside.
- **Window:** one run from 2020-01-02 to the last stored session. One read, `RULE` splits `[]`.
- **Pass-or-fail rule** (`RULE` in the script), per arm: the kit's capital and delta bars on the month
  rows, t bar 2, at least 60 months; the arm's word from those two as the kit makes it. The tail bar is
  not judged: the kit's bootstrap needs 100 rows and the window holds fewer months, and read on the
  trades it would be item 144's test again. `RULE` keeps the kit's tail entry (seed 148, at two years
  of mean net, the bar for declarations from item 147 on) because the kit requires it; its reading on
  the months is set aside, and the per-trade tail reported beside reads at two years where item 144's
  read at one. More than 10% of eligible cycles unpriced is
  no verdict, unless a bar fails (the kit's order). A pass must also hold in both name halves. Two
  arms, each answering its own question; no Holm.
- **Sizing:** one contract per name and cycle, read on its debit; the account's $350 limit is not a
  skip.
- **Coverage floor:** a chain below `storequality.meets`' floor (60% of quotes two-sided, 15 strikes a
  side) at entry is not entered and is a rule skip: an illiquid chain is not traded. Unpriced is only a
  path refused or never fetched, or a chain with no usable forward or legs.
- **Minimum detectable effect:** each arm's smallest month mean detectable at t 2 is reported beside
  its verdict (`mde`). With about 80 months it is far larger than item 144's per-trade figure: a month
  test is weaker, and that is the point of it.
- **Name split (B9):** applies; each half judged the same way, months from its own names.
- **Reported beside, never judged:** each arm under the cost stresses (month rows); item 144's per-
  trade bars on this item's trades, its tail bar included (`per_trade`); how many sessions each entry
  waited for the listing; why cycles were skipped; each name half's verdict.
- **Names:** item 144's 149 names, as its plan took them on 2026-12-13 (that day's options-tradable list,
  leveraged, inverse and volatility funds left out), fixed in the script as `NAMES`, so the retest reads
  the same names and not a list that has moved since.
- **Declared limits (B11):** the names are one day's options-tradable list (hindsight); the window is the
  one item 144 read; no tail bar is judged, so a pass says nothing about whether a bad year is earned
  back (the per-trade tail is reported); the rule skips for illiquid chains and names without options
  narrow the sample to what was tradable, said in the skip counts;
  daily closes only; early assignment of the short call is not modelled; no earnings filter; the
  forward and deltas come from each chain at r = 0.
- **Forward check:** none at declaration. A pass changes a paper surface (below), and its forward check
  is declared in that change before it trades.
- **Data:** the names' end-of-day chains, the front and the next monthly each from the declared entry
  to the close. Item 144 fetched these windows already, so the fetch is the paths it did not hold: its refused
  paths, asked again, and the cycles closed since it planned. A
  20-path sample and its smoke, the fetch, the study. The register, the Result and every result file
  stay under the home's data directory.
- **Decides:**
  - **An arm passing:** that OTM diagonal becomes a core hand shape at the account's size, with a
    paper arm at a declared boundary and its forward check.
  - **A fail or no verdict:** the OTM diagonal is not made a core rule; item 144's reading stands.

```register-row
{
  "title": "Item 144's out-of-the-money call diagonals, entered once both monthlies are listed and judged one month at a time",
  "legacy": false,
  "setup": "time-decay",
  "side": "bullish",
  "structure": "call-diagonal",
  "window": "monthly",
  "measure": "per name and standard monthly, long the next monthly's call nearest 35 or 40 delta and short the front's nearest 15 or 10 delta, opened on the first session from 30 days out (and up to 5 after) on which both monthlies are listed, the debit at most 75% of the width, closed the session before the front expiry; every name's trade in a cycle summed into one month row; net of core's fees and the suite's slippage model",
  "expected": "the short call's faster decay pays for the long call's, so the month rows earn over the bill on their debit beyond their delta",
  "sample": "one run from 2020-01-02 to the last stored session, no split, judged once; item 144's window and names, read before; about 80 months; cycles not listed within the wait, with no options on the path, below the liquidity floor, outside the bands or over 75% of the width are rule skips; < 60 months = no verdict; > 10% of eligible cycles unpriced = no verdict unless a bar fails; a pass must hold in both name halves",
  "rule": "RULE: splits [], capital and delta bars on month rows, t bar 2, min 60 months; tail bar not judged (reported beside on the trades); coverage max skipped share 0.10, unpriced = path refused or never fetched; B9 name halves on a pass",
  "mechanism": "a short front-month call decays faster than a long next-month call above it, so the spread earns time decay while holding a small long delta",
  "card": {
    "purpose": "Retest item 144's two out-of-the-money diagonals without its two flaws: trades skipped because the long month was not listed yet, and name-months counted as independent.",
    "hypothesis": "An out-of-the-money call diagonal opened once both monthlies are listed earns over the bill on its debit, month by month, after costs and beyond its delta; its tail is read but not judged.",
    "hope": "One of the two diagonals passes on the honest month count, so it can become a hand trade with a paper arm.",
    "if_pass": "That diagonal becomes a core hand shape at the account's size and gets a paper arm at a declared boundary with its forward check.",
    "if_fail": "The out-of-the-money diagonal is not made a core rule, and item 144's reading stands."
  },
  "rivals": [
    {"explanation": "the diagonal is long the stock in a rising market", "check": "the delta bar on the month rows: each month's net less its entry delta financed on the same capital"},
    {"explanation": "thousands of name-months make a weak edge look strong", "check": "the capital and delta bars read one row per month, about 80, not one per trade"},
    {"explanation": "waiting for the listing picks better days", "check": "the wait is a fixed rule of at most 5 sessions; each entry's wait is reported"},
    {"explanation": "a few names or one rally carry the result", "check": "a pass must hold in both name halves; the long run shows each year, and the per-trade tail is reported"},
    {"explanation": "costs: two legs opened and closed", "check": "every net after core's fees and slippage; 1.5 and 2 times the costs reported"}
  ],
  "scripts": [
    "packages/backtest/scripts/otm_call_diagonal_item148.py"
  ],
  "tests": [
    "packages/backtest/tests/test_otm_call_diagonal_item148_script.py"
  ],
  "results": []
}
```
