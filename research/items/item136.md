# 136. The 14-day skate put stopped at break-even, held through a gap into calls at cost

*Source: the user, 2026-12-12, after item 134 failed: "put skate closed at break even", then the
rule: stop at the break-even price, "unless a huge gap down, then we hold shares, selling calls
against until recovery", re-run as a new study from 2020 to now. The owner's calls of the same day:
a huge gap is an open 5% or more below break-even; the calls are struck at the band or the cost,
whichever is higher, until called away; the study is judged on its own net on each name's $100,000.
Declared before any option price is read for it.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names no rejected look-alike for
this setup. The same put is in **item 25** (the skate put's expiry and management: no verdict),
**item 126** (fail), **item 128** (its put reported beside, 2020) and **item 134** (the same put and
calls as a wheel against holding the shares: fail). **The window is spent** for this put: item 128
reported it over 2020 and item 126 judged it from 2021, and this session read item 128's put rows and
item 134's result before the rule was proposed. The stop, the gap hold and the calls at cost are new;
nothing in them is chosen from those figures.

- **Question:** does the 14-day skate put, bought back at the first close through its break-even
  unless the session gapped 5% under it, and otherwise taking the shares and selling calls at or
  above their cost until they are called away, earn on each name's $100,000 after costs, beyond the
  bill and its delta?
- **Where the edge would live:** the put collects premium while the stop cuts the slow slides
  that cost the held put most; a gap too far through the stop is not sold into, and calls at cost
  never lock in a loss while waiting for the rebound. **What would falsify it:** the weekly net,
  less the bill on the accounts, is zero or negative after costs, or it is only the put's delta (the
  delta bar), or one stretch carries it (the tail bar and each year's row).
- **The names:** the skate universe's stocks on the day `plan` runs (`technicals.liquidity`'s tradable
  list, the options-tradable universe, leveraged, inverse, volatility and other funds left out and
  named): hindsight, reported as such. The bars are put on the post-split basis by `study.splits`'
  calendar. A name with under 300 daily bars, or whose post-split closes still move more than 1.8
  times in a day within five days of a split the history store records, is dropped and named.
- **The structure, per name, on its own $100,000:** at each expiry session's close from 2020-01-02 (a
  Friday, or the Thursday before a Friday holiday; not a half day), with nothing open, the name
  sells the expiry two weeks out (13 to 15 days) that `technicals.skate.expiries` lists and that falls
  before the next report, at the screener's `by_expiry` haircut (0.65 at 14 days) of the band's range
  (`technicals.skate`'s range, smoothing 10, on post-split daily bars), snapped to the first listed
  strike at or past the level (`skate.snap`):
  - **In cash:** a put on as many lots as $100,000 secures at its strike (a name whose one lot does
    not fit is skipped and counted). Its break-even is the strike less the credit per share.
  - **The stop:** each later session while the put is open, an open 5% or more below break-even
    marks it held; otherwise the first close at or below break-even buys it back at that close (on
    the expiry session, a close through break-even settles the same, so no stop is taken).
  - **Expiry:** a put not held settles in cash at intrinsic; a held put in the money is assigned and
    its shares bought at the strike, their cost the break-even.
  - **On shares:** at each later candidate session a 14-day call on the shares' whole lots, at the
    band (close plus the haircut of the range) or the cost, whichever is higher, snapped to the first
    listed strike at or above it, until one settles in the money and sells the shares at its strike;
    then puts again. Dividends are paid while the shares are held.
  - **Waiting:** a session that is not a candidate, or whose chain the store answered empty, sells
    nothing; a leg the chain cannot price (no strike, one-sided, no forward or delta, never fetched)
    is skipped and counted. Cash waits; shares sit uncovered.
- **What each week carries to the kit:** each name's daily change, summed by the week it ends in:
  the open leg's change in value (Black-76 at its entry implied volatility on a forward kept at its
  entry's forward-to-close ratio, intrinsic at expiry), the shares' move and dividends, and the costs.
  `bp` is the accounts held ($100,000 a name from its first candidate session), `rate` the 3-month
  bill they earned that week, `financed` the delta's move (the leg's entry delta plus the shares,
  times the post-split close's move) plus that bill. A quiet week is a row at zero.
- **Costs:** the broker's fees from `core.fees` (open, close, settlement and the share sale on a
  call-away) and the suite's slippage model as the verdict fill (an eighth of each leg's bid-ask from
  mid, charged again on a stop's buy-back); 1.5 and 2 times the costs, the quarter-spread fill, and
  the stop's buy-back at 1.5 times the entry implied volatility reported beside.
- **Window:** one run from 2020-01-02 to the last stored close. The chains start in 2020, so there is
  no design part: `RULE` splits `[]`, every week judged once, as holdout. No leg is sold whose expiry
  is past the last bar.
- **Pass-or-fail rule** (`RULE` in the script): the kit's capital, tail and delta bars on the weekly
  rows, t bar 2, sample floor 100 weeks, the tail a year at the sample's own rate over 10,000
  resamples, seed 136; more than 10% of the eligible legs unpriced is no verdict. One judged arm, so
  no Holm. One part, so there are no time-halves; each year is reported beside (`long_run`).
- **Coverage floor:** a name-year whose chains miss `storequality.meets`' floor (60% two-sided, 15
  strikes a chain) is not entered; in a year the quality report had not read when `plan` ran, each
  chain is held to the same floor and one below it counts as not listed.
- **Minimum detectable effect:** from the read weeks' own spread (`core.robustness.planned_mde`),
  reported beside the verdict under the results directory (a licensed figure, so not here).
- **Name split (B9):** not judged: the unit is the week summed across names. Each name's sum over the
  bill and the count of names ahead and behind are reported beside.
- **Reported beside, never judged:** the same puts held to expiry and settled in cash with no stop and
  no shares (item 128's put on this window), the rule less that held put, the shares held on each
  name's $100,000, the stresses above, the events (stops, gaps held, assignments, call-aways,
  uncovered share-weeks) and the names still holding shares at the end. `max_size` does not apply,
  since the account is fixed.
- **Declared limits (B11):** daily bars only, so the stop fills at a close, not where the price first
  crossed break-even, and a gap is read from the session's open; the buy-back is a model price at the
  entry implied volatility, which a falling market raises (the 1.5 times stress reports how much it
  matters); early assignment not modelled; shares still held at the last close are marked there with
  no sale cost, and the names holding them are listed; the universe is today's list (hindsight); the
  report dates are Yahoo's joined with Dolt's; dividends are the technicals store's reconciled series.
- **Forward check:** none at declaration. A pass changes a read surface (below), and its forward check
  is declared in that change before it ships.
- **Data:** each candidate session's chain on its 14-day expiry (`plan`, a 20-path sample and its
  smoke, the fetch, the study); item 134 requested the same paths, so the store holds most of them.
  The bars, dividends and report dates are frozen into the plan. The register, the Result and every
  result file stay under the home's data directory.
- **Decides:**
  - **A pass:** the Skate tab shows each put's break-even stop and gap rule, and the call at cost on
    shares it holds, at a declared boundary, with its forward check.
  - **A fail or no verdict:** the skate put keeps no stop, and the break-even stop with a gap hold is
    closed for it.

```register-row
{
  "title": "The 14-day skate put stopped at break-even, held through a gap into calls at cost",
  "legacy": false,
  "setup": "skate-expiry",
  "side": "bullish",
  "structure": "cash-secured-put",
  "window": "weekly",
  "measure": "per week, the sum across names of each name's own $100,000 running the 14-day skate put at the screener's by_expiry haircut, bought back at the first close at or below break-even unless the session opened 5% or more under it, a held put assigned in the money and its shares carrying 14-day calls at the band or the cost, whichever is higher, until called away; each open leg marked at each close by Black-76 at its entry implied vol, net of core's fees and the suite's slippage model, less the 3-month bill on the accounts, against the financed delta",
  "expected": "the stop cuts the slow slides that cost the held put most, and holding through a gap with calls at cost keeps the rebound, so the put's premium survives costs beyond the bill and its delta",
  "sample": "one run from 2020-01-02 to the last stored close, all holdout under the suite's 2020-01-01 split (no design part), judged once; the window is spent for this put (items 126 and 128 read it, item 134 ran it as a wheel), the stop and gap hold are not; < 100 weeks = no verdict; > 10% of eligible legs unpriced = no verdict",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars on the weekly rows, t bar 2, min 100 weeks, tail a year at the sample's rate, 10,000 resamples, seed 136; coverage max skipped share 0.10",
  "mechanism": "a short put loses most on a slide that keeps going; a stop at break-even keeps each loss near the credit, while a gap past it is not sold at the bottom but held, with calls struck at cost so the shares are only sold at or above what they cost",
  "card": {
    "purpose": "Find out whether the skate put earns its keep with a stop at break-even, holding the shares only when a gap jumps the stop and selling calls at cost until they are called away.",
    "hypothesis": "The 14-day skate put with a break-even stop, a gap hold and calls at cost earns on each name's account after costs, beyond the bill and its delta.",
    "hope": "The stop removes the put's worst losses without giving up its premium, and the gap hold recovers the rest.",
    "if_pass": "The Skate tab shows each put's break-even stop and gap rule, and the call at cost on shares it holds, at a declared boundary with a forward check.",
    "if_fail": "The skate put keeps no stop, and the break-even stop with a gap hold is closed for it."
  },
  "rivals": [
    {"explanation": "the put's delta, not the rule: a short put is long the stock in a rising window", "check": "the delta bar: the leg's and the shares' delta financed on the account"},
    {"explanation": "costs: a stop pays the spread twice", "check": "every net after core's fees and slippage; 1.5 and 2 times the costs and the quarter fill reported"},
    {"explanation": "the stop's fill: a buy-back at the entry vol is too cheap in a selloff", "check": "the stop at 1.5 times the entry implied volatility reported beside"},
    {"explanation": "the plain put does as well: the rule adds nothing", "check": "the same puts held to expiry, and the rule less them, reported beside under the same bars"},
    {"explanation": "one stretch decides it: 2020's crash and rally", "check": "the tail bar; each year reported beside"},
    {"explanation": "a few names decide it", "check": "each name's sum over the bill and the count of names ahead and behind reported beside"},
    {"explanation": "the window was read before: items 126, 128 and 134 read this put, and their figures were read in this session", "check": "said in the declaration; the put is the screener's rule unchanged, and the stop, gap and call rules were set by the owner before any of this study ran"}
  ],
  "scripts": [
    "packages/backtest/scripts/put_skate_stop_item136.py"
  ],
  "tests": [
    "packages/backtest/tests/test_put_skate_stop_item136_script.py"
  ],
  "results": []
}
```
