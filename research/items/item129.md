# 129. The ladder's paper rules at real stock quotes, against holding the fund: a retest of items 26, 27, 95 and 96

*Source: the user, 2026-12-09: with the stock data tier live, "backtest each ladder strategy", each
retest "following the new backtest rules", the ladder judged against holding its own shares. The
owner's calls of the same day: the reference close is the vendor's end-of-day close, the stream
cache's posted close a declared limit; one row per arm per session on the whole budget, with a `hold`
arm as the yearly baseline and the delta bar judging each arm against it. Declared 2026-12-09, before
any stock minute is read for it.*

- **Question:** do the paper ladder's rules, filled at the stored bid and ask each minute, earn more
  on their budget than bills and than the same budget held in the fund's own shares, year by year?
- **Where the edge would live:** **buying a leveraged fund's sharp falls in steps and selling each
  lot on a small rebound.** If a fund's one-day falls of 7% or more mean-revert within days often
  enough, a ladder that buys them and sells at 4% up harvests the rebound while holding cash between.
  Against it: a leveraged fund's drift is strong in rising years, and money waiting in cash or in lots
  bought on the way down can trail simply owning the fund.
- **A retest, said out loud:** this re-reads the ladder under the new bars, and names each item it
  retests with its verdict: item 26 (the dip-buying share ladder on daily bars: fail; holding the fund
  was reported, never judged), item 27 (its exit changes: `decay` passed), item 95 (the four paper
  arms at one-minute resolution on public trade bars: fail, every arm), and item 96 (the ladder's
  hours: provisional pass). Items 28 (no verdict) and 120 (declared, forward on paper) are named
  beside them. `hypotheses --similar`, 2026-12-09: items 26 and 95 as rejected look-alikes.
- **What was seen before declaring:** the four items' Result paragraphs; the stock tier's coverage
  probe (its first session, its hours, its minutes a day and that its prices are not split-adjusted,
  checked across one split on 2026-12-09). No stock minute of the funds' history has been read into
  any study.
- **What changed from items 95 and 96:** the data (the vendor's stored bid and ask each minute, where
  95 built quotes from trade bars at a fixed half-spread); the arms (paper's six rule arms as they run
  now, `session-decay` and `close-reset` among them); paper's half-day refusal and its arm-wide cap;
  the measure (session rows on the whole budget judged against bills year by year and against holding,
  where 95 judged one row per entry session against random entries); and the window (2021 on, read
  whole under the yearly rule).
- **Rival explanations, each with its check:**
  - *Leverage and a rising market:* a fund that rose most years carries any long rule. **Check:** the
    delta bar against `hold`, the same budget in the same funds.
  - *One era:* **Check:** the year bar, a majority of counted years against bills and at least half
    of the years `hold` lost.
  - *Six arms, one lucky:* **Check:** Holm at 0.05 across the arms on each arm's larger capital and
    delta p.
  - *Thin extended-hours quotes:* fills before 09:30 and after the close meet wide quotes. **Check:**
    every fill is at the stored ask or bid; lots by the hour bought and a regular-hours-only replay
    reported beside.
  - *A few lots carry it:* **Check:** lots, closed lots and the share sold the session bought,
    reported per fund and arm.
  - *Items 26 to 96 were seen:* **Check:** said here; the arms, drop, gain, caps, sizes and hours
    are paper's own, unchosen.
- **The structure:** `cherrypick.ladder.rules`, imported, driven in `paper_loop.run_once`'s order,
  one stored quote a minute standing for one tick. Each minute from 08:15 to 20:00 ET, fund by fund
  (TQQQ, then SOXL), each arm sells every lot whose bid reaches its target, then buys while the next
  level is through and a slot is free; a lot bought on a quote cannot sell on it. A crossing between
  two quotes fills at the limit, a gap at the quote. A minute with a missing, zero or crossed quote is
  no quote. A half day takes no new lot all day; held lots still sell. Paper's defaults: lots of
  $1,000, at least 3 shares, 3 open lots a fund and 6 an arm, drop 7%, gain 4%. `close-reset` prices
  from the previous session's close until the first quote at or after the session's close (16:00,
  13:00 on a half day), then from that session's stored close, its count of levels running from close
  to close. Splits go through `cherrypick.backtest.study.splits`: the reference close, a held lot's
  target (rounded up to the cent) and `chain`'s anchor are restated across an ex-date, and a lot's
  money is in its buy terms.
- **Arms:** **judged:** `once`, `chain`, `session`, `decay` (`once` with the decaying target),
  `session-decay` (`session` with it) and `close-reset`, both funds pooled. **The baseline:** `hold`,
  the same budget in each fund's shares at constant dollars, marked at the same bids, at no cost; it
  names the hard years, cannot pass the delta bar, and its word decides nothing.
- **Rows:** one per arm per session, a quiet session a row at zero. `net` is the change in the arm's
  book that session: sold lots at `rules.money`'s net, open lots marked at the session's last usable
  in-hours bid. `bp` is the whole budget (funds times 3 lots times the lot size), idle days included;
  `days` the calendar days since the previous session; `rate` the 3-month bill (`core.treasury`, else
  FRED's DGS3MO); `financed` the `hold` arm's net that session.
- **Window:** one run over every stored session from 2021-01-05 (the first with a reference close),
  the history ending the day before this declaration, read whole under the yearly rule: each year a
  part, the history judged once. The sessions from 2026-12-09 on are the forward window.
- **Pass-or-fail rule** (`RULE` in the script): the kit's capital, tail and delta bars on the history
  rows, t bar 2, at least 100 rows; the tail a year at the sample's own rate over 10,000 resamples,
  seed 129; Holm at 0.05 across the arms on capital and delta; the yearly rule with `hold` as the
  baseline, a year counted at 100 rows; a pass needs the history and the year bar, and stays
  provisional until its forward window of 120 stored sessions is read (kill z -2, drift z -1). More
  than 10% of the fund-sessions skipped is no verdict. One part per year, so there are no time-halves;
  `long_run` reports each year beside.
- **Coverage floor:** a fund-session is skipped, counted by reason, when its day or the day before is
  not `complete` in the store, or fewer than 90% of its regular-hours minutes hold a usable quote;
  its lots wait and nothing fills. `storequality.meets` is the chain stores' and does not apply.
- **Minimum detectable effect:** computed from the read rows' own spread
  (`core.robustness.planned_mde`) and reported beside the verdict under the results directory (a
  licensed figure, so not here). A no verdict then reads "no edge larger than" it.
- **Name split (B9):** not applied: two funds. Each fund is reported apart.
- **Reported, never judged:** per fund and arm, lots, closed, open at the end, the longest hold, the
  share sold the session bought, and lots by the hour bought (before 09:30, regular, after the close);
  the closed lots' net with fees at 1.5 and 2 times (the fills unchanged); a regular-hours-only
  replay's net; skipped fund-sessions by reason; `long_run`.
- **Robustness (B13):** the drop, gain, caps and sizes are paper's and have no neighbors judged here;
  costs at 1.5 and 2 times are reported; `max_size` does not apply (the size is paper's).
- **Declared limits (B11):**
  - The reference is the vendor's end-of-day close; paper reads the stream cache's posted close.
  - `close-reset` takes the session's stored close at its close; paper latches a running figure at
    its first tick after it.
  - One standing quote a minute: a touch inside a minute is missed, and a quote's age is not served,
    so paper's 120-second freshness test is not replayed.
  - Paper's cache has held no quote from 08:15 to about 08:45; the replay trades those minutes.
  - Quote sizes are not read: every fill is the whole lot.
  - Two funds, both survivors; dividends are ignored; `hold` pays no costs.
  - A lot open at the last session is marked at its last bid. A skipped session's change lands on the
    next priced one.
  - `live-shadow` is not a rule arm and is not replayed. Item 96's overnight session is not covered.
  - From 2021 on only: nothing before 2020 is judged, and none of these years is unseen by items 26
    to 96 except through this read's finer data.
- **Expected:** a fail on the delta bar: items 26 and 95 both reported holding ahead on these funds.
- **Forward check:** the yearly rule's own: a history pass is provisional and its forward window is
  read by the monthly forward retest (`retest_forward`), against the history's reference. A confirmed
  pass is proposed at a declared boundary, with paper's own forward check.
- **Data:** the stock minute store (`stock_minutes.db`, refreshed nightly for TQQQ and SOXL), fetched
  through the chain (the sample and its smoke, the history, the study) and again by each forward
  retest. The register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **A confirmed pass on an arm:** that arm is proposed as the ladder's default and as the arm live
    trades, at a declared boundary.
  - **A fail or no verdict:** the ladder stays an experiment on paper and its console tab keeps saying
    the rule is not a tested edge; the live arm's size stays the user's call with that on record.

```register-row
{
  "title": "The ladder's paper rules at real stock quotes, against holding the fund: a retest of items 26, 27, 95 and 96",
  "legacy": false,
  "setup": "dip-buy",
  "side": "bullish",
  "structure": "shares",
  "window": "multi-day",
  "measure": "per arm per session, both funds pooled, the change in the arm's book (sold lots at the ladder's net, open lots marked at the session's last in-hours bid) on the whole budget, less the bill on it, and less the same budget held in the funds",
  "expected": "a fail on the delta bar: holding the funds ahead of every ladder arm",
  "sample": "every stored session from 2021-01-05 to the day before the declaration, read whole under the yearly rule; < 100 rows = no verdict; > 10% of fund-sessions skipped = no verdict",
  "rule": "RULE: splits yearly, baseline hold, a year counted at 100 rows; capital, tail and delta bars on the history, t bar 2, tail a year at the sample's rate, 10,000 resamples, seed 129; Holm at 0.05 on capital and delta; forward window 120 sessions, kill z -2, drift z -1; coverage max skipped share 0.10",
  "mechanism": "a leveraged fund's sharp one-day falls revert within days often enough that buying them in steps and selling each lot on a small rebound earns more on the budget than holding the fund",
  "card": {
    "purpose": "Find out whether any rule the paper ladder runs is worth more than simply owning the fund, now that every fill can be read off real bid and ask quotes.",
    "hypothesis": "Buying a leveraged fund in steps after a sharp fall and selling each lot on a small rebound earns more on its budget than bills and than the same budget held in the fund, in most years and in the years the fund fell.",
    "hope": "At least one paper arm beats holding the fund after costs, in the falling years as well as the rising ones.",
    "if_pass": "Once its forward window confirms it, the passing arm is proposed as the ladder's default and as the arm live trades, at a declared boundary.",
    "if_fail": "The ladder stays an experiment on paper and its console tab keeps saying the rule is not a tested edge; the live arm's size stays the user's call with that on record."
  },
  "rivals": [
    {"explanation": "leverage and a rising market carry any long rule", "check": "the delta bar against the same budget held in the same funds"},
    {"explanation": "one era decides it", "check": "the year bar: a majority of counted years against bills and half the years holding lost"},
    {"explanation": "six arms, one lucky", "check": "Holm at 0.05 across the arms"},
    {"explanation": "thin extended-hours quotes", "check": "fills at the stored ask and bid; lots by hour and a regular-hours replay reported"},
    {"explanation": "a few lots carry it", "check": "lot counts and the same-session share reported per fund and arm"},
    {"explanation": "items 26 to 96 were seen first", "check": "said in the declaration; the arms and settings are paper's own, unchosen"}
  ],
  "retest_forward": {
    "script": "packages/backtest/scripts/share_ladder_quotes_item129.py",
    "steps": [
      {"step": "fetch-minutes", "kind": "fetch-stock-minutes", "task_args": {"symbols": ["TQQQ", "SOXL"], "from": "2026-12-09", "to": "{last_session}", "workers": 2}},
      {"step": "study", "kind": "script", "args": ["study", "--out", "{results}/forward-{stamp}.json"], "output": "{results}/forward-{stamp}.json"}
    ]
  },
  "scripts": [
    "packages/backtest/scripts/share_ladder_quotes_item129.py"
  ],
  "tests": [
    "packages/backtest/tests/test_share_ladder_quotes_item129_script.py"
  ],
  "results": []
}
```
