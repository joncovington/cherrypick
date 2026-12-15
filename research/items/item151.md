# 151. Item 58's 15:55 SPX condor, read once from 2020 and settled at the official close

Declared 2026-12-15, before any outcome of it is computed. A retest of item 58's `condor` arm only
(the fly is not re-read). Item 58 passed its design part and failed its holdout, and its design
sessions before 2024-05-13 were settled at the vendor's last underlying print, which is not the
settlement price: a five-minute trade a point from spot can be decided by that gap. This item reads
the same condor once over every session the full set's same-day store holds from 2020-01-03, with
every session settled at the official SPX close. `research/items/item58.md` holds the source and
the structure's reasoning.

- **Question:** does a one-point-out SPX condor sold from the 15:55 quote and held to that day's
  settlement earn after costs, on the capital it ties up, once it is settled at the real close?
- **Where the edge would live:** the premium of the last five minutes, including the closing
  auction. Not a signal.
- **Look-alikes:** item 58 (the same structure; design pass, holdout fail) is the row this retests.
  Items 9, 10 and 24 sold the same day's premium hours earlier and failed.
- **The structure (`condor`, item 58's, nothing tuned):** SPXW expiring the same day, from the
  15:55 ET one-minute quote, spot from the same minute. Short the highest put at or below spot − 1
  and the lowest call at or above spot + 1; each long 10 points further out; one contract. Sold at
  the working price, halfway from the mid to the natural fill. No stop, nothing closed: it settles
  at that day's SPX close. The script's test holds the legs, the fill and the settlement arithmetic
  equal to item 58's.
- **Settlement:** the official SPX close for every session: the public daily SPX file where it
  holds the day, else the store's own close when its source is the index's end-of-day print. Over
  the sessions that have both, the public file and the index print agree. The store's
  last-underlying-print closes are never used. A session with no official close is skipped and
  counted against coverage.
- **Costs:** the suite's tastytrade schedule (`cherrypick.core.fees`): the four-leg open fee and the
  settlement fee per in-the-money leg.
- **Data:** `SPX-60s-full.db`, every stored session from 2020-01-03. No fetch. Only sessions with a
  same-day SPXW expiry are stored, so the early years hold fewer sessions than the later ones.
- **Windows:** one run, one read, no split (`splits: []`). Item 58 read 2022-05-16 to 2026-11-06 of
  these sessions for this arm, so **a pass is provisional by declaration**; the part it read and
  the part it did not are reported apart.
- **The rule (`RULE`), the three bars on the condor's sessions:**
  - capital: the net less the 3-month bill on its buying power (the 10-point wing less the credit)
    over one day, one-sided t at 2.0 or more;
  - tail: 10,000 draws, seed 151, the sample's own sessions a year, at two years of mean net;
  - delta: the net less the structure's entry delta (the store's leg deltas at 15:55) financed on
    the same capital to the settlement price, t at 2.0 or more;
  - fewer than 100 sessions is no verdict;
  - coverage: a session with a 15:55 quote that could not be traded (a leg not two-sided, a delta
    not stored, no official close) is skipped and counted; more than 5% of those sessions is no
    verdict. A session with no 15:55 quote (an early close) is not an entry and is only counted.
- **Minimum detectable effect:** from the run's own spread of session nets, recorded in the local
  result; no past result prices a five-minute hold settled at the official close.
- **Reported, never judged:** the same sessions at the mid; costs and the mean at 1.5 times costs;
  the five worst sessions; sessions by the close's direction from the entry spot; legs finishing in
  the money; the part item 58 read apart from the rest; each skip's reason; and the long run's VIX
  band split and tail beside SPY's.
- **Rival explanations, each with its check:**
  - *The settlement print:* every session settles at the official close; none at the vendor's last
    print.
  - *Fills:* the verdict is at the working price; the mid is reported beside it. Quotes at 15:55
    were wide in the early years, which the working price charges for.
  - *Fees:* the mean at 1.5 times costs is reported.
  - *Drift:* the delta bar, and sessions split by the close's direction.
  - *The years item 58 read carry it:* the unread part reported apart; a pass is provisional.
  - *The tail:* the tail bar and the five worst sessions.
- **Declared limits:** one-minute samples, so the entry is the 15:55 sample's quote and nothing
  inside the minute; the working price is a model of a fill, not a fill; the capital bar counts one
  day of the bill for a five-minute hold; one session is one observation.
- **Expected, recorded before the run:** a fail. Item 58's holdout, settled at the official close,
  failed; the design pass rested on sessions settled at the other print.
- **Data and results:** `packages/backtest/scripts/close_condor_item151.py`. Results stay under
  `~/.cherrypick/data/backtest/results/research/item151/`, and the register records the verdict
  without figures.
- **Decides:**
  - **A pass:** a 15:55 paper arm in automations as its forward check, about 60 sessions, with a
    `forward` block declared before it trades. Nothing live.
  - **A fail or no verdict:** the closing condor is closed; item 65's premium map is then re-read
    without it.

```register-row
{
  "title": "Item 58's 15:55 SPX condor, read once from 2020 and settled at the official close",
  "legacy": false,
  "setup": "entry-time",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "0dte",
  "measure": "per session, the net over the condor's buying power less the 3-month bill on it for a day: from the 15:55 ET quote of the same-day SPXW, short the highest put at or below spot less 1 and the lowest call at or above spot plus 1, each long 10 points further out, one contract at the working price, held to the official SPX close",
  "expected": "a fail: item 58's holdout, settled at the official close, failed, and its design pass rested on sessions settled at the vendor's last print",
  "sample": "one run over every session of the full set's SPX same-day store from 2020-01-03, no split; item 58 read 2022-05-16 to 2026-11-06 of it, so a pass is provisional; under 100 sessions is no verdict; more than 5% of the sessions with a 15:55 quote skipped is no verdict",
  "rule": "RULE: splits [], the kit's capital and delta bars at t bar 2, the tail bar (seed 151, 10,000 resamples) at two years of mean net, min 100 sessions, coverage 5%; reported, never judged: the mid fill, costs at 1.5 times, the worst sessions, the close's direction, the part item 58 read apart, the VIX band split and the SPY reference",
  "mechanism": "the 15:55 price of a strike a point from spot carries more variance than the last five minutes and the closing auction deliver",
  "card": {
    "purpose": "Read item 58's closing condor again on a longer window, settled at the real close on every session.",
    "hypothesis": "A condor a point either side of spot, sold five minutes before the close, earns more than the bill on the capital it holds.",
    "hope": "A clean answer on whether the first read's passing part was the settlement print or the premium.",
    "if_pass": "A paper arm at that minute is added to automations as a forward check of about sixty sessions; nothing live changes.",
    "if_fail": "The closing condor is closed, and the premium map of item 65 is re-read without it."
  },
  "rivals": [
    {"explanation": "the settlement print decides a five-minute trade", "check": "every session settles at the official close"},
    {"explanation": "fills at wide quotes", "check": "the verdict at the working price, the mid reported beside it"},
    {"explanation": "fees eat a five-minute premium", "check": "the mean at one and a half times costs reported"},
    {"explanation": "drift into the close", "check": "the delta bar and the split by the close's direction"},
    {"explanation": "the years item 58 read carry it", "check": "the unread part reported apart; a pass is provisional"}
  ],
  "scripts": [
    "packages/backtest/scripts/close_condor_item151.py"
  ],
  "tests": [
    "packages/backtest/tests/test_close_condor_item151_script.py"
  ],
  "results": [],
  "retest": null,
  "retest_note": "A retest of item 58's condor arm on the full set's store from 2020, one read on the three bars, every session settled at the official close; item 58 read the later part of the window with its early sessions settled at the vendor's last print."
}
```
