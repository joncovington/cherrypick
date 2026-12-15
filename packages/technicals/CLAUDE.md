# cherrypick-technicals — Operational Instructions

> Operating contract for the market report's **end-of-day store and technical engines**. What
> the report runs (pack readings, universe, sectors, scripts) is in
> [docs/reference.md](docs/reference.md), "The market report: what runs"; suite-wide context is the root
> [documentation index](../../docs/README.md).

One question: **what did every name in the universe do, session by session, on prices adjusted the
way the vendor adjusts them.** The store and the stage, rotation and chart engines are pure
functions over it.

**Credential-free and network-free.** Reads the LOCAL `dolt sql-server` (the `stocks` and `options`
clones, pulled at 05:30 by `scripts/refresh_dolt_data.py`, outside every package) and, read-only,
the market-report store the scripts write (universe candidates, vendor chart captures, analyst
revision events, Yahoo's adjusted closes). Writes only
`~/.cherrypick/data/technicals/`: `eod.db` and its report/chart files, and the historical study's
`history.db` and `study/` results.

## The store holds raw; adjusted is computed

- **Raw in, adjusted on read.** `bars`, `splits`, `dividends` and `iv` hold what Dolt states, upserted
  wholesale; `adjust.adjust` rebuilds adjusted prices on every read, matched to the vendor's method
  (proportional dividends, splits), **unrounded** — rounding is a display decision.
- **The live tripwire is `check-adjust`** against Yahoo's adjusted closes; `check-vendor` is
  historical (captures stopped 2026-10-23). An exception passes only by a declared rule or a named,
  reasoned entry (`KNOWN_DIVIDEND_NAMES`, `KNOWN_STEPS`); a stale Yahoo file fails.
- **Compare with a capture as of the capture's last session** (`store.adjusted_bars(..., as_of=)`).
- **Dolt's split defects are corrected before adjustment**, a missed split is fetched once by hand
  (`scripts/fetch_split_history.py`) and a contradicted row is never applied. Dividends are Dolt and
  tastytrade reconciled, with Yahoo breaking large ties.
Full text: [docs/reference.md](docs/reference.md), same heading.

## Reading Dolt: the query shape is the whole cost

- Read `ohlcv` and `volatility_history` in **month-wide date windows with no symbol filter**; a symbol
  filter walks the table.
- A symbol Dolt does not list is reported (`not_in_dolt`), never planned. Every read is incremental.
- What lands is `symbols.all_symbols()`. Dolt carries no SPX (SPY stands in); **the cash indexes are
  charted, never measured**.
Full text: [docs/reference.md](docs/reference.md), same heading.

## Engines, outputs and commands

Each engine's fitted rule, every output, the skate bands and the full command reference are in
[docs/reference.md](docs/reference.md). **The solved rules keep their numbers: re-score, do not
re-litigate.** A rule there was fitted against the vendor and scored out of sample. Read its entry
before changing it, and change it only with a re-score.

## Unsolved — measured, not approximated

- **IV rank does not match the vendor**; ours, with tastytrade as a coverage fallback naming its
  `source`, is not a claim to match.
- **Level selection cannot be reproduced and is not approximated.** What would settle it is a fixed
  panel re-captured every evening, not more fitting. Which levels the vendor's chart draws is solved
  ([docs/vendor-view.md](docs/vendor-view.md)).
- **Which gaps are drawn** is unsolved; no feature tried says which.
Full text: [docs/reference.md](docs/reference.md), same heading.

## Scheduling

Almost every job runs as a step of the orchestrator's `morning-data` or `evening-data` pipeline, each
no earlier than its `*_at` time, a failed landing stopping the steps that read it
(`docs/operations.md#pipelines`). The Dolt sql-server is kept by earnings' declared `dolt_service`
whether or not earnings is on. The job-by-job times are in [docs/reference.md](docs/reference.md).
