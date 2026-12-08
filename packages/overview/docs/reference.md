# cherrypick-overview: reference

The full text behind the condensed sections in CLAUDE.md, under the same headings. The rules there are the same; this adds the mechanics.

## The daily market files

Readings with no good stream source come from files a script fetches each evening: Cboe's SKEW,
VIX, VVIX and VXN histories, Treasury's par yield curve, release calendars (BEA always; FRED's
CPI, jobs and PPI once a FRED key is stored; each FRED fetch is also folded into
`fred_history.json`, which never drops a date, seeded once with `fetch_market_files.py fred-history
--since`; Census's economic-indicators calendar likewise into `census.json`, and Michigan's next-release note into `umich.json`), and OCC's daily option volume by underlying with
Nasdaq Trader's symbol directory. `files.py` holds the parsers and the fetcher imports
them, so a file is validated on arrival by the code that reads it, and a download that parses to
less than the file on disk is refused. **Every reader takes values strictly before the session.**

- **SKEW's percentile comes from Cboe's file, not the stream** (the stream's backfill returns a few scattered rows). Without the file it says
  `no_cboe_file`, never "too few closes" (which promises a gap that fills itself). VXN is the file's
  latest close, labelled as such.
- **`moves`**: weekly expected move (VIX / √52, and in SPX points) beside SPX's 10-session realised
  vol, record-only. **`yields`**: the last curve before the session, 2s10s and 3m10y, and one-day
  changes in bp. **`calendar.releases`**: the next seven days with ET times where given; no
  consensus estimates (no free source). **`vol_regime.risk_reversal_25d_30d`**: the 30-day 25-delta
  risk reversal, one row a session — never shown as SKEW. The fetcher reads it from the broker's
  SPXW greeks (read-only, the one broker step in the script) between the close and 20:15 ET, when
  SPX options' overnight session opens; a broker error is tried again a minute later, three tries
  in all, while that window is still open (the pipeline's own retry comes after 20:15). The morning
  retry reports a missing row and never takes one. Each row's `source` says where it came from: rows to 2026-11-18 are Cboe's delayed chain,
  which now refuses scripts, and the two IV models were never read on the same session.
- **`calendar.earnings`**: the next seven days' announcements among the market report's stocks, each
  with its implied move (`scripts/fetch_earnings_moves.py`: 0.85 x the ATM straddle on the first
  expiration that can trade the print — the earnings module's rule, copied and pinned equal by a
  test). A file more than four days older than the session is refused.
- **`hot_options`** (`occ.py`): OCC's cleared option volume for the newest session before the pack,
  ranked the way the Hot Options Report ranks it — the five index products (VIX, SPY, SPX, IWM, QQQ),
  then the top ten single-name equities and top five funds, each with call/put split, the customer
  share of sides and volume against up to 20 prior sessions. Record-only.
  - **OCC states both sides of every trade**, so contracts are its quantities halved (VIX: 1,070,156 in the file,
    535,078 at Cboe on one day). The store keeps the sides; halving is on read.
  - **OCC publishes a session late that evening** (the file appears between 23:00 and 23:30
    ET), after the 18:45 fetch, so the 07:45 retry is what lands it before the pack. The block names
    its session and counts `lag_sessions` behind the pack's prior one; more than three behind is
    refused (`stale_occ_file`).
  - **Stock or fund is Nasdaq Trader's `ETF` flag**, never guessed: no directory leaves equities
    unranked (`no_listings_file`), and an unlisted name ranking in the top 25 (a cash index like
    XSP) is named in `unclassified`.

## The pre-market tape

`premarket` carries /ES /NQ /YM /RTY /CL /BZ /GC against their prior settle, plus NDX, DJX and IWM's
prior-session moves.

- **The contract comes from `state/futures_contracts.json`, never assembled here**; a map older than
  five days means no futures legs at all (the gex recorder's rule).
- **A leg only gets daily rows if it declares `history_days`** — a quote-only leg's rows come solely
  from the connect-time candle backfill.
- **The change is measured against a settle, never a trade.** No settle on file → unmeasured, never
  a confident 0.00% against the live print.
- **The prior-close base is only the print's own session row or the one exactly before it** — never
  "the newest row found" (a stale row once printed a +0.11% move as -1.83%).

None of the files or tape readings feed a gate or the deployment score. They are fact-pack v4
additions; a v3 pack still renders.

## The market profile block

`profile` (`profile.py`, fact version 6): for SPX, NDX, /ES and /NQ, the last regular session before the
pack's own, its POC, value area (outer edges), initial balance, high, low and close, poor or tailed
extremes, single prints, and the untested POCs of the 20 sessions before it. Read-only from
`market-files/profile_bars.db` (the `profile-bars` job's store), only bars dated before the session,
and built by `cherrypick.core.marketprofile` with each symbol's fixed `row_size_for`, so the levels are
the Profile tab's and the intraday chart's.

- **The store ends at the prior session's 17:00**: the recorder runs at 17:15, so an untested POC is
  untested *through the prior close* (`untested_through`) and an overnight touch is not seen here.
  The overnight itself is not in the pack for the same reason; the intraday chart draws it.
- A missing store is `no_profile_bars`, a symbol with nothing recorded `no_session_recorded`.
- Record-only: no gate, phase or score reads it.

## Tool Reference

| Command | Purpose |
|---|---|
| `python -m cherrypick.overview build [--session YYYY-MM-DD]` | Build and write one session's fact pack and render (default today's ET trading day). Also refreshes the stream request, best-effort. |
| `python -m cherrypick.overview render [--session YYYY-MM-DD]` | Re-render one session's markdown from its pack. |
| `python -m cherrypick.overview score-history [--session YYYY-MM-DD]` | Recompute the deployment score over stored history into `score-history.json`. Read-only research; schedules and decides nothing. A session's zone comes from the score the session BEFORE (no look-ahead); the forward return is SPX's next-session move — a benchmark for whether zones separate regimes, **not** suite P&L. Read `score_distribution` first: a score that puts nearly every session in one zone is a constant, not a signal. |
| `python -m cherrypick.overview request` | (Re)write `state/stream_requests/overview.json` without building anything. |
| `python scripts/morning_narrative.py [--session] [--force] [--dry-run]` | Write the narrative beside the pack (from the repo root; not part of this package). |
