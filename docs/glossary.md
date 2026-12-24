# Glossary

Suite-wide terms. For engine-specific vocabulary see
[`earnings/docs/14-glossary.md`](../packages/earnings/docs/14-glossary.md).

**0DTE** — Zero days to expiration. Options expiring the same trading day; MEIC trades these exclusively.

**Arm** — One configured variant of a strategy, run as its own portfolio (control and treatment, in the
clinical sense). Older modules call it a *risk profile*, *profile* or *book*; those spellings still
resolve.

**ATR** — Average True Range. A realised-volatility measure; MEIC uses each symbol's 5-day ATR as a
fraction of price for a regime (trending) gate.

**Calibration** — The advisory `calibrate` reading that indicates when an arm has met a
documented threshold (enough sessions, sustained win rate, sufficient sample) to justify a step up. Never
changes settings automatically.

**Cash-settled** — Index products (SPX, XSP, NDX, RUT) that settle in cash at expiration rather than by
physical assignment. MEIC leaves OTM cash-settled shorts to expire; physically-settled ETFs (QQQ, IWM)
are force-closed before the bell.

**Defined-risk** — A position whose maximum loss is known at entry (both wings present). Every Earnings
strategy is defined-risk; naked strategies were removed.

**DXLink** — tastytrade's streaming market-data feed. The streamer maintains a WebSocket to it and caches
Quote/Greeks/Trade/Summary events in `stream_cache.db`.

**Fact set** — `packages/review`'s daily artifact (`data/review/eod-<day>.json`): one versioned,
deterministic record of what every module did that session, and the only thing any read surface reads.

**Provisional / final** — A session's fact set is provisional at the close (the 0DTE modules are
complete, earnings is still carrying overnight) and final the next morning once earnings has settled.
The narrative is only ever written against a final set.

**Effective sample** — The independent-observation count beside the raw trade count. Trades sharing a
symbol and session share one market event, so a book with hundreds of trades on one name in one
session has one event, not hundreds.

**Expectancy** — Average net P&L per trade; a per-arm metric in the reports.

**GEX (gamma exposure)** — Dealer gamma positioning computed from open interest + greeks. Yields the
**gamma-flip / zero-gamma** level and the **call/put walls**. Used as a MEIC regime gate and shown on the
console's GEX page.

**Gross vs. net** — Gross P&L is before commissions/slippage (does the *entry* select good setups?); net
is after costs (does it survive?). The reports show both; the gap matters at small size.

**IC (iron condor)** — A four-leg options structure (short put spread + short call spread) collecting
credit with defined risk. MEIC's core structure.

**IV crush** — The drop in implied volatility after an earnings release (`entry_iv − exit_iv`); the edge
Earnings plays harvest.

**IV rank** — Where current implied volatility sits within its recent range (0–1). MEIC's `min_iv_rank`
gate rejects entries when premium is too thin.

**IV/RV ratio** — Implied vol vs. realised vol at entry; an Earnings edge signal (>1 means options price
more move than the stock has realised).

**Managed home** — `~/.cherrypick`, the single per-user directory holding all runtime config, data, logs,
and state (relocatable with `$CHERRYPICK_HOME`).

**MEIC** — Multiple Entry Iron Condor. The 0DTE index-condor engine (`packages/meic`).

**ORB (opening-range breakout)** — A directional debit spread MEIC trades as a complement to condors; it
*is* allowed in the trending regimes that pause condor entries.

**Paper mode** — Simulation: live market data in, modelled fills + costs out, no real orders. The default
and what all automation runs.

**Research item** — One numbered question in the suite's research queue (for example item 57, the weekly
index put). Each is declared with a pass test before it is run, then recorded as pass, fail or open, and
the verdicts decide which arms a module carries. They are tracked in
[research/items/](../research/items/) (each declaration, listed in
[edge-hypotheses-plan.md](../research/edge-hypotheses-plan.md)) and the register on your machine,
`data/research/hypotheses.json` under the home (each status and verdict).

**Shield arms** — PMCC's arms (`shield`, `shield_hold`, `shield_guard`): a deep-in-the-money long call held
for about a year against a weekly short call. PMCC is retired and off by default.

**Risk profile** — MEIC's older name for an arm; see **Arm**.

**Section 1256** — U.S. tax treatment for broad-based cash-settled **index** options (SPX/XSP/NDX/RUT):
60/40 long/short mark-to-market, wash-sale exempt. Equity/ETF options (QQQ/IWM/single names) get ordinary
treatment. Not tax advice.

**Slippage** — The modelled haircut off mid price applied to fills, on top of the real tastytrade fee
schedule, so reported "net" reflects realistic transaction costs.

**Streamer** — The standalone daemon (`packages/streamer`) that holds the DXLink WebSocket and is the
suite's single writer of the shared stream cache; every module reads it and none of them write it. A
stale streamer is the failure mode the watchdog guards against.

**VIX1D** — The 1-day volatility index; MEIC uses `vix1d / vix` as a same-day-specific event-day signal.

**Variance testing** — Running many one-parameter-apart arms in parallel against the same market
snapshots to measure which entry rules add edge. The suite's distinguishing capability.

**Variant** — A change to one saved automation that the AI advisor proposes from Backtest › library's Hand-built tab (Suggest
variants), replayed beside the automation and judged by the settings grid's rules. A hypothesis, never a
change: a pass is a reason to save it as an automation and paper-test it. Older books also hold
`advised:<name>` rows from the retired advisor loop, kept as history and read by nothing.

**Watchdog** — The scheduled reliability check that verifies data is flowing in-session, restarts a
stalled feed, and notifies on stalls — stdlib + OS shell only, no network/AI.
