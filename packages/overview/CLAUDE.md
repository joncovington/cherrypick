# cherrypick-overview — Operational Instructions

> Operating contract for the suite's **pre-open morning market overview**. Suite-wide context: the root
> [documentation index](../../docs/README.md).

One question before each open: **what does the market look like this morning, measured by data this
suite already produces.** The morning sibling of `packages/review` — one versioned fact pack per
session, a mechanical render, a narrative written outside every package — with every number
auditable because every number is ours.

**Read-only over everything it touches** (posture: root file): the stream cache, the GEX engine's
regime history, the daily market files in `~/.cherrypick/data/market-files/` (fetched by
`scripts/fetch_market_files.py`), and MEIC's `market_context` as a VIX fallback only. Writes only
`~/.cherrypick/data/overview`. Breadth is declared through `state/stream_requests/overview.json`.

## The artifact is the product

```
~/.cherrypick/data/overview/morning-<date>.json     the fact pack — the only thing any surface reads
~/.cherrypick/data/overview/morning-<date>.md       mechanical render of that pack
~/.cherrypick/data/overview/morning-<date>.note.md  the narrative, beside the facts, never inside them
```

The render, the console's Reports page (Morning tab) and the narrative all read the same JSON.
**Nothing downstream re-derives**: phase, gate verdicts and strongest/weakest sectors are computed
once, here.

## Rules the fact pack enforces

- **`null` is not zero; pre-open honesty is provenance.** Every reading carries a `basis` — `live`
  (fresh within two hours) or `prior` (the last completed session's confirmed value, naming the
  session) — and every surface renders prior as prior. At 08:30 the gamma levels are the prior
  session's last recording and say so.
- **The phase is mechanical.** GREEN/YELLOW/RED comes from five declared gates in `gates.py`
  (vol-curve contango, VVIX under its stress line, spot vs. our gamma flip, inside the wall band,
  calm prior tape), each Met/Not-met/Unknown with its measured value printed. **Missing data can
  never produce RED and always blocks GREEN.** Thresholds are constants in git, on purpose — a
  config threshold is a knob turned mid-experiment; one in code has a commit explaining it. The
  "risk monitor" macro theme belongs to the narrative, labelled interpretation, and never feeds the phase.
- **A declared gate that can never be measured is worse than four gates.** Verify each gate can
  actually reach Met/Not-met pre-open (`calm_tape` would sit "not measured" on every pack if it looked up today's
  not-yet-existing row; its base falls back to the newest completed session's row, and an overnight
  print is dated to the session it belongs to).
- **Proxies are labelled proxies.** Gold on GLD, the Russell 2000's cash read on IWM (no RUT index
  in the stream), crude's deployment-score read on USO (real /CL, /BZ futures ride the pre-market
  tape), HYG/TLT for credit and the eleven sector ETFs for breadth. No surface
  prints a proxy as the index or spot.

## The daily market files

Cboe, Treasury, release-calendar and OCC files fetched each evening, parsed by `files.py` so a file is
validated on arrival by the code that reads it; a download that parses to less than the file on disk
is refused. **Every reader takes values strictly before the session.**

- A missing or stale file is named (`no_cboe_file`, `stale_occ_file`, `no_listings_file`), never a
  number. SKEW's percentile comes from Cboe's file, and the risk reversal is never shown as SKEW.
- OCC states both sides of every trade: the store keeps the sides and halving is on read. Stock or
  fund is Nasdaq Trader's `ETF` flag, never guessed.
- The earnings implied move is the earnings module's rule, copied and pinned equal by a test.
Full text: [docs/reference.md](docs/reference.md), same heading.

## The pre-market tape

- Futures contracts come from `state/futures_contracts.json`, never assembled here; a map older than
  five days means no futures legs.
- **The change is measured against a settle, never a trade**, and the base is only the print's own
  session row or the one exactly before it. No settle means unmeasured, never 0.00%.
- None of the files or tape readings feed a gate or the deployment score.
Full text: [docs/reference.md](docs/reference.md), same heading.

## The market profile block

`profile` for SPX, NDX, /ES and /NQ, built by `cherrypick.core.marketprofile` from
`market-files/profile_bars.db`, only bars dated before the session, so its levels are the Profile
tab's. Untested POCs are untested through the prior close only. Missing data is named
(`no_profile_bars`, `no_session_recorded`). Record-only: no gate, phase or score reads it.
Full text: [docs/reference.md](docs/reference.md), same heading.

## The deployment score is a measurement, not a gate

`score.py` blends five signals into a 0–100 `deployment` block: VIX percentile over its trailing
year, VIX/VIX3M, sector breadth against 200-day SMAs, an HYG/TLT z-score, and VIX's 20-session rate
of change. **Record-only, and the block says so**: no gate, phase or sizing reads it. The five-gate
phase remains the operative verdict; weeks of scores are held against outcomes before anyone may act
on one, and disagreement between the two is data.

- **An unmeasured signal is UNKNOWN, never a default.** The blend renormalises over what it measured
  and records that it did; under four measured signals it refuses to score.
- **Declared weights sum to 0.90 on purpose.** The missing tenth is the deferred factor-crowding
  signal's seat (needs ~100 single-name histories), kept visible so adding it later does not
  silently reweight the others.
- **The credit signal reads a ratio, which moves opposite a spread**: stress pushes HYG/TLT *down*,
  so the stressed end of that z-score is negative. The constants name which end is which.

## What this package may ask the producer for

- **Quote-only breadth means `legs`, not `symbols`.** A `symbols` entry is an UNDERLYING (spot, ATM
  window, GEX, a chain fetch every poll). Declaring breadth there pushes the producer to ~20,000
  subscriptions and crash-loops it, staling every module's quotes in market hours. Only SPX belongs
  in `symbols` here, because half the suite already streams it.
- **A history request is a load decision.** `history_days` is 270 — enough for everything the live
  score reads (a 252-session year, 200-day SMAs). 1000 never finishes (each reconnect restarts the
  backfill). Raise it only deliberately, outside market hours, watching the producer. The read-side
  backtest reads whatever rows the cache holds, independent of the request.
- **Each event type a leg is denied removes a specific capability**, and the loss shows up far from
  the subscription that caused it: index readings need Trade (they never publish Quote); `day_close`
  needs Summary. Losing either silently starves this package.
- **The history trap** (`facts._close_history`): in `stream_summary`, `day_close` belongs to its own
  row's session and `prev_day_close` to the session *before*; today's row is read for its
  `prev_day_close` (the freshest settle) but never appears in the series.

## The narrative lives outside every package

`scripts/morning_narrative.py` writes `morning-<day>.note.md` — the `scripts/eod_narrative.py` fence:
no loop can import it, no package gains an API key or network dependency, and deleting it costs a
note. **One documented deviation: WebSearch/WebFetch stay allowed**, because why a stock moved is not
in the headline file (titles only); the calendar needs no lookup and the prompt forbids it. The fence
holds where it matters — no Bash, Edit or Write, so the agent can only return prose, and market
numbers come from its inputs alone.

Inputs are three deterministic artifacts: the pack; the technicals report for the last session
BEFORE the pack's (the console's pairing rule, pinned by a test that fails at `<=`); and the
morning's headlines from `scripts/fetch_headlines.py` (title, source, time from Fed, CNBC,
MarketWatch and WSJ RSS; no bodies). A missing input reaches the prompt as null and never stops the
note. A mover's number comes from the report, its reason only as reported; an unexplained mover is
named as unexplained.

## Scheduling

Supervisor jobs (`cfgmod.morning_settings`; config block `morning`): `morning-factpack` (08:30 ET, on
by default) runs `python run.py morning` → `python -m cherrypick.overview build`; `fetch-headlines`
(08:45 ET, on, `morning.headlines`); `morning-narrative` (09:00 ET, off by default, tag `ai`). All
trading-days-only with a deliberately tight 90-minute catch-up — a pack caught up at 11:00 describes
a market that already opened.

The fact pack is deterministic; the narrative is not, and is fenced accordingly (above).

## Tool Reference

`python -m cherrypick.overview build | render | score-history | request` (each with `--session`), and
`scripts/morning_narrative.py` from the repo root. `score-history` is read-only research: a zone comes
from the session before (no look-ahead) and is not suite P&L. Details:
[docs/reference.md](docs/reference.md).

## Where the shared rules live

Paths: `cherrypick.core.home`; trading calendar: `cherrypick.core.calendar`; stream cache contract:
`cherrypick.core.streamcache`; request contract: `cherrypick.core.streamrequests`. GEX numbers are
computed by `packages/gex` (math in `cherrypick.core.gex`); this package reads the recorded history
and computes none of it.
