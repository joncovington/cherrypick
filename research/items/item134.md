# 134. The skate wheel against owning the same shares: the 14-day skate put, then 14-day skate calls on the shares it is put

*Source: the user, 2026-12-12, after reading item 128's result: "in the context of the put skate as a
beginning of the wheel... analyze for benefits", then "yes" to a study of it. The owner's calls of the
same day: each name on its own $100,000 account; the judged row is the wheel less owning the same
shares (item 101's way); the hold side owns the wheel's own share count, the rest in bills on both
sides; a leg that cannot be priced leaves the wheel waiting (cash earns the bill, shares sit
uncovered) and counts as skipped. The universe is the skate list's stocks. Declared before any option
price is read for it.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names **item 101** (the wheel as a
webinar teaches it, against owning the same shares: fail) and **item 126** (the 14-day skate against
the screener's cycle, on the put and the covered call: fail). Item 25 (the skate put's expiry: no
verdict), item 125 (fail) and item 128 (the 14-day call's haircut: declared, read weekly) trade the
same legs. This item is item 101's question on the skate's own legs: item 101 sold delta-picked
monthly puts and calls struck at the cost basis; here both legs are the skate screener's 14-day band
strikes, and the call follows the band, not the cost.

- **Question:** does running the skate as a wheel (a cash-secured 14-day skate put; on assignment the
  shares, with a 14-day skate call sold on them until they are called away; then puts again) earn
  more than owning the same shares, after costs and beyond its delta, per name on a $100,000 account?
- **Where the edge would live:** the wheel sells the shares' upside in two-week pieces and buys them
  back below the market. If two-week puts and calls at the band are priced for more movement than
  the shares make, the premiums outrun the rebounds the call gives up and the rises the put misses.
  **What would falsify it:** the weekly difference, wheel less hold, is zero or negative after costs,
  or it is only the wheel's lower delta (the delta bar), or one stretch carries it (the tail bar and
  each year's row).
- **What was seen before declaring, said out loud:** the window is spent for these legs. Item 126
  judged the 14-day put and call from 2021 and reported each program's rows; item 128 reported the
  14-day put and call each on their own over 2020's weeks. This session read item 128's per-program
  weekly results (the 14-day put alone about flat, the call alone, measured without its shares,
  losing in a rising year) and item 101's arm results before proposing this study. The wheel's
  path (which leg is open each week, and on how many shares) was not computed by either and has not
  been seen. Nothing here is chosen from those figures: the legs are the screener's own rules,
  unchanged.
- **The names:** the skate universe's stocks on the day `plan` runs (`technicals.liquidity`'s tradable
  list, the options-tradable universe, leveraged, inverse, volatility and other funds left out and
  named): hindsight, reported as such. The bars are put on the post-split basis by `study.splits`'
  calendar. A name with under 300 daily bars, or whose post-split closes still move more than 1.8
  times in a day within five days of a split the history store records (a split the calendar
  lacks), is dropped and named.
- **The structure, per name:** at each expiry session's close from 2020-01-02 (a Friday, or the
  Thursday before a Friday holiday; not a half day), when no leg is open, the wheel sells the expiry
  two weeks out (13 to 15 days) that `technicals.skate.expiries` lists and that falls before the next
  report, at the screener's `by_expiry` haircut (0.65 at 14 days) of the band's range
  (`technicals.skate`'s range, smoothing 10, on post-split daily bars), snapped to the first listed
  strike at or past the level (`skate.snap`):
  - **In cash:** a put, on as many lots as $100,000 secures at its strike (a name whose one lot does
    not fit is skipped and counted).
  - **On shares:** a call on the shares' whole lots.
  - Held to expiry and settled on the expiry close: a put in the money buys its shares at the strike,
    a call in the money sells them at its strike. Dividends are paid while the shares are held.
  - **Waiting:** a session that is not a candidate (a report before the 14-day expiry, a split before
    it, no known report date) or whose chain the store answered empty sells nothing; a leg the chain
    cannot price (no strike, one-sided, no forward or delta, never fetched) is skipped and counted.
    While it waits, cash earns the bill and shares sit uncovered.
- **The hold side and the judged row (`wheel-hold`):** the hold side owns the share count of the
  wheel's current cycle: the put's lots in shares while the wheel is in cash (the last put's while it
  waits), and the wheel's own shares while it holds them, re-sized at no cost when a new put sets a
  new count. Every day's difference falls in the week it ends in:
  - **in cash:** the put's change in value, plus the bill on the hold's shares' value, less the
    shares' move and their dividends;
  - **on shares:** the call's change in value alone, since the shares and their dividends are on both
    sides;
  - the opening fee and slippage in the entry week, the settlement fee on an in-the-money expiry.
  An open leg is marked at each close by Black-76 at its entry implied volatility on a forward kept at
  its entry's forward-to-close ratio, and settles at intrinsic, so its pieces add up to its settled
  net. Each week's row sums every name: `net` is the difference, `rate` 0 (the bill is in it), `bp`
  the hold's shares' value held, `financed` the difference in delta (the leg's entry delta, less the
  hold's shares while in cash) times the post-split close's move. A quiet week is a row at zero.
- **Costs:** the broker's fees from `core.fees` (open and settlement) and the suite's slippage model
  as the verdict fill (an eighth of each leg's bid-ask from mid); 1.5 and 2 times the costs and the
  quarter-spread fill reported beside.
- **Window:** one run from 2020-01-02 to the last stored close. The chains start in 2020, so there is
  no design part: `RULE` splits `[]`, every week judged once, as holdout. No leg is sold whose expiry
  is past the last bar.
- **Pass-or-fail rule** (`RULE` in the script): the kit's capital, tail and delta bars on the weekly
  rows, t bar 2, sample floor 100 weeks, the tail a year at the sample's own rate over 10,000
  resamples, seed 134; more than 10% of the eligible legs unpriced is no verdict. One judged arm, so
  no Holm. One part, so there are no time-halves; each year is reported beside (`long_run`).
- **Coverage floor:** a name-year whose chains miss `storequality.meets`' floor (60% two-sided, 15
  strikes a chain) is not entered; in a year the quality report had not read when `plan` ran, each
  chain is held to the same floor and one below it counts as not listed.
- **Minimum detectable effect:** from the read weeks' own spread (`core.robustness.planned_mde`),
  reported beside the verdict under the results directory (a licensed figure, so not here). A no
  verdict then reads "no difference larger than" it.
- **Name split (B9):** not judged: the unit is the week summed across names. Each name's sum and the
  count of names ahead and behind are reported beside.
- **Robustness (B13), reported beside and never used to re-choose:** costs at 1.5 and 2 times, the
  quarter-spread fill, the legs inside `core.legbars`' spread bar alone, each year (`long_run`). The
  haircut and expiry are the screener's own and have no neighbors here; `max_size` does not apply,
  since the account is fixed.
- **Declared limits (B11):** daily closes only; early assignment, including before an ex-dividend
  date, not modelled; the call follows the band, so it can be struck below the cost of the shares and
  sell them at a loss, which is the screener's rule as written; the hold side re-sizes at no cost;
  shares still held at the last close are marked there with no sale cost, and the names holding them
  are listed; the weekly mark is a model at a fixed volatility; the universe is today's list
  (hindsight); the report dates are Yahoo's joined with Dolt's; dividends are the technicals store's
  reconciled series.
- **Forward check:** none at declaration. A pass changes a read surface (below), and its forward check
  is declared in that change before it ships.
- **Data:** each candidate session's chain on its 14-day expiry, one request per session whether the
  wheel reaches it in cash or on shares (`plan`, a 20-path sample and its smoke, the fetch, the
  study); the bars, dividends and report dates are frozen into the plan. The register, the Result and
  every result file stay under the home's data directory.
- **Decides:**
  - **A pass:** the Skate tab shows a name's call side as the second half of a wheel once its put is
    assigned, at a declared boundary, with its forward check.
  - **A fail or no verdict:** the skate stays two separate legs, and the wheel on the skate's strikes
    is closed, as item 101 closed it on its own.

```register-row
{
  "title": "The skate wheel against owning the same shares: the 14-day skate put, then 14-day skate calls on the shares it is put",
  "legacy": false,
  "setup": "wheel-cycle",
  "side": "bullish",
  "structure": "wheel",
  "window": "weekly",
  "measure": "per week, the sum across names of the skate wheel on each name's own $100,000 (a 14-day skate put at the screener's by_expiry haircut; on assignment the shares with a 14-day skate call; called away, puts again) less owning the wheel's own share count over the same days, each open leg marked at each close by Black-76 at its entry implied vol and settled at expiry, net of core's fees and the suite's slippage model, the bill on the hold's shares credited to the wheel while in cash, against the difference in delta",
  "expected": "the band-struck two-week premiums outrun the rises the put misses and the rebounds the call gives up, beyond the wheel's lower delta",
  "sample": "one run from 2020-01-02 to the last stored close, all holdout under the suite's 2020-01-01 split (no design part), judged once; the window is spent for these legs (items 126 and 128 read them), the wheel's path is not; < 100 weeks = no verdict; > 10% of eligible legs unpriced = no verdict",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars on the weekly wheel-hold rows, t bar 2, min 100 weeks, tail a year at the sample's rate, 10,000 resamples, seed 134; coverage max skipped share 0.10",
  "mechanism": "short-dated options at the band may be priced for more movement than the shares make; the wheel sells that movement on both sides of a share position it only holds after a fall",
  "card": {
    "purpose": "Find out whether running the skate as a wheel, the put first and then calls on the shares it is put, beats simply owning the same shares.",
    "hypothesis": "The skate wheel on each name's own account earns more than holding the same shares, after costs and beyond its lower delta.",
    "hope": "The wheel's premiums outrun the rises and rebounds it gives up, so taking assignment on a skate put and skating calls on the shares is worth running.",
    "if_pass": "The Skate tab shows a name's call side as the second half of a wheel once its put is assigned, at a declared boundary with a forward check.",
    "if_fail": "The skate stays two separate legs and the wheel on the skate's strikes is closed."
  },
  "rivals": [
    {"explanation": "less delta, not an edge: the wheel holds fewer shares on average than the hold side", "check": "the delta bar: the difference in delta financed on the same capital"},
    {"explanation": "costs: two legs a month on every name", "check": "every net after core's fees and slippage; 1.5 and 2 times the costs, the quarter fill and the spread-bar legs reported"},
    {"explanation": "one stretch decides it: 2020's crash and rally", "check": "the tail bar; each year reported beside"},
    {"explanation": "a few names decide it", "check": "each name's sum and the count of names ahead and behind reported beside"},
    {"explanation": "the window was read before: items 126 and 128 judged and reported these legs, and their figures were read in this session", "check": "said in the declaration; the legs are the screener's rules unchanged, and the wheel's path, which neither computed, is what is judged"},
    {"explanation": "shares stuck at a loss at the end flatter or hurt the result", "check": "shares held at the last close marked there; the names holding them listed"}
  ],
  "scripts": [
    "packages/backtest/scripts/skate_wheel_item134.py"
  ],
  "tests": [
    "packages/backtest/tests/test_skate_wheel_item134_script.py"
  ],
  "results": []
}
```
