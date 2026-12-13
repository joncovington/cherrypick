# 65. The intraday premium map: implied against realised odds of SPX closing near its price, by time of day

*Source: the 2026-11-07 review of third-party research (kept local). It publishes how often SPX
closes within ±0.1-0.5% of its price at each half hour, realised only. The user approved this test
on 2026-11-07. Declared here before any of it is run. No new fetch.*

- **Question:** at each time of day, does the 0DTE chain price the move to the close at the rate it
  happens? Where is the gap largest?
- **What it is:** a **measurement**, not a strategy, so there is no pass test. It maps where any
  intraday premium sits, so that a later declared structure test can be aimed at a time and width
  chosen from it. Items 9, 24, 58, 60 and 61 each tested one afternoon structure; this measures the
  premium under all of them at once.
- **The reading:**
  - Times 10:00 to 15:30 on the half hour, and 15:55. Bands ±0.1%, ±0.2%, ±0.3% and ±0.5% of the
    spot at that minute.
  - The chain's probability of closing above each listed strike comes from out-of-the-money mids
    (the call or put spread over neighbouring strikes, divided by their gap). It is interpolated to
    the band's edges, and the implied probability of closing inside is the difference.
  - Realised is 1 when the close lands inside.
  - The gap is realised minus implied, in percentage points, with its t (one session, one
    observation).
- **Reported:** the full table for 2022-05-16 to 2024-12-31, for 2025-01-01 to 2026-11-06, for the
  whole span, and by year. A gap that keeps its sign in both windows and in most years is the only
  kind a later item may build on.
- **Declared limits:**
  - mids, not fills: a gap is the most a structure could harvest before costs;
  - settlement at `daily_closes` (the official close from 2024-05-13, the vendor's last print before);
  - strike steps of five points make the narrowest band coarse at high index levels; the
    interpolation is linear.
- **Data:** `packages/backtest/scripts/intraday_premium_map_item65.py`, `SPX-60s.db`. Results stay local.
- **Decides:** nothing by itself. A consistent positive gap at one time and width is the input to a
  declared structure test (a fly or condor at that time, at working fills, with a holdout). No
  consistent gap closes the "time of day" lever for 0DTE premium.
- **Read (2026-11-07):**
  - **Everywhere:** the gap is positive at nearly every time and band. The chain overprices the move
    to the close.
  - **13:30 to 14:00:** the only region with one sign in both windows and in every year, 2022 to 2026
    (2023 weakest). That is MEIC's live entry window.
  - **14:30 to 15:30:** strong in 2022-24, mostly faded in 2025-26.
  - **15:55:** the largest gap in both windows, the move item 58 sold; it did not survive real fills.
  - **What it means:** the gaps are at mids. Items 9, 24, 58 and 61 priced structures in these windows
    at working fills and found the premium consumed by costs. So the map adds no new structure test.
    It confirms MEIC's entry time and points at fill quality, not timing, as the lever.
  - The full table (by window and year) is in the local result:
    `~/.cherrypick/data/backtest/results/research/item65/map-2022-05-16-2026-11-06.json`.
