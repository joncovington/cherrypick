# cherrypick-streamer — Operational Instructions

> The suite's standalone market-data daemon. Suite context: the root
> [documentation index](../../docs/README.md).

## What this is

A long-lived infrastructure daemon that runs the shared `cherrypick.core.streamer.ChainStreamer`
engine and keeps the **canonical shared stream cache** (`~/.cherrypick/data/marketdata/stream_cache.db`)
fresh, so any consumer can price off live quotes without MEIC. It places no orders and never touches
live trading.

It owns the daemon **lifecycle** (PID guard, `--status`/`--stop`, logging), the subscription registry
and opening-range capture — and **no trading policy**: no open-position leg subscriptions of its own,
no account REST poller, no HTTP API; a module declares its needs in `state/stream_requests/`.
Opening-range capture
(`orb.py`) is not an exception: it writes a generic `orb_ranges` table any consumer reads, and it
belongs to the always-on producer because a consumer's cadence is not guaranteed to land inside
09:30–09:35.

## Commands

Commands to run the package, its tests and its lint are in [README.md](README.md#commands).

Config: copy `config.example.json` → `config.json` (git-ignored, machine-local), or place
`~/.cherrypick/config/streamer.json`.

## Architecture

- **Consumers declare, the streamer streams the union.** Each module writes only its own
  `state/stream_requests/<module>.json`; `leg_sources` are `{db, query}` specs the streamer runs
  **read-only** every poll. The coupling is data plus the module's own SQL, never code. The union is
  `cherrypick.core.streamrequests`, shared with the orchestrator; never write a second one.
- **Windows only grow per side** (`window_hint` is `(below, above)`); a window narrows its events or
  nearest window only when every declarer opts down. `TimeAndSale` is opt-in, nearest window only.
- **A confirmed session value is never erased** by a later event that omits it, and a Summary row is
  keyed by the session it describes, never by arrival.
- **Quote and Greeks follow what a symbol can publish**, from a declared list, never a ticker pattern.
- `daemon.py` is the one place this package talks to the broker. `credentials.py` writes only the
  keyring and stores no account number. The orchestrator drives `cli.py`/`run.py` with the same
  start/status/stop argv as every daemon.
Full text: [docs/reference.md](docs/reference.md), same heading.

## Subscription budget and guard rails

DXLink kills a socket that subscribes too much too fast. **Every subscribe and unsubscribe goes through
the one paced choke point** (`core.streamer._send_subs`, chunked plus a token bucket); that is the
guard that removes the failure mode. The others: windows carry only what their readers read; a
declared budget (`streamrequests.estimate_subscriptions`, default 12,000, priced with
`streamrequests.fits` before a module writes); and the watchdog's reconnect-churn finding.
`window_strike_count` is the base window per side: change it only outside market hours, watching the
reconnect count, and never below the deepest strike a reader needs. Every resident paper loop touches
its heartbeat each tick.
Full text: [docs/reference.md](docs/reference.md), same heading.

## Invariants (do not violate)

- **One writer per cache file.** `--instance <name>` runs a further producer for another broker login
  (`streamer.instances`), and every file it touches is derived from its name: its cache
  (`core.streamcache.instance_cache_path`), the pid and stop files beside it, its log, its config
  (`config/streamer.<name>.json`, else main's tuning with no symbols, source or logging), its request
  folder (`state/stream_requests/<name>/`, the active instance in `core.streamrequests`) and its
  login's own keyring store. It never writes the shared cache, never authenticates as main, and has no
  default underlyings. `tests/test_instances.py` was shown to fail by pointing an instance at main's
  cache. The rest of this section is about the shared cache, which main's producer alone writes.
- **Exactly one producer writes the cache: this daemon.** No other writer exists. A second writer means two DXLink connections into one account;
  the PID guard, the orchestrator knowing only this producer, and the engine itself enforce it — do
  not add one. `ChainStreamer` refuses the shared cache path unless constructed with
  `producer=True`, which only this daemon passes.
  `orchestrator/tests/test_single_cache_writer.py` pins the example config and this machine's to one
  producer, and `doctor` warns on an enabled `modules.<m>.streamer` block. (gex's standalone
  `run.py stream` is development-only and must never run beside this daemon.)
- **Only the daemon talks to the broker.** `--status`/`--stop` read files and the PID only;
  `--secrets-*` touch only the OS keyring. Each emits a single JSON object. What the producer writes
  must depend only on what the feed sent.
- **Credentials live in the OS keyring only** (never files, env vars or logs), under `meicagent`: only
  the two bearer secrets. Account selection is a trading module's concern.
- **`--status` prints one merged JSON object** — `running`/`pid` and the staleness/connection fields
  (`oldest_event_age_s`, `stale_age_s`, `connected_since`, `stale_chains`) together, plus
  `auth_dead` (the last copy exited on a refused login) and the failed-connection record
  (`consecutive_failures`, `failing_since`, `last_error_class`, `last_error`). The orchestrator's
  `util.first_json` parses the buffer, so a second JSON line is dropped. It must also keep answering on
  a cache the producer has not migrated yet: the watchdog reads status before it auto-starts the
  streamer.
- **A base window's "0DTE" chain is the first expiration on or after the ET session date, and it
  rolls with the date** — never the expiration nearest the local calendar date by distance, never
  fetched only at start/reconnect. A dead chain can serve all session while every aggregate stays
  fresh (flies would refuse every entry). Three things hold it: `_fetch_dte0_chain` selects by ET session
  date (none on or after it is a `chain_fetch_error`, never a silent stale load); `_symbol_refresher`
  refetches and rebuilds the window when the session date moves past the load date; and each health
  row records `chain_expiration`, from which `--status` reports `stale_chains` (base windows only) so
  the watchdog restarts on it. Only symbols the registry union still serves are judged: a symbol no
  module requests any more keeps its last row, and is not stale.
- **The streaming engine stays in `cherrypick.core`.** Do not fork `ChainStreamer` or the cache schema
  here (the GEX math drifted ~75× once when copied).
- **No trading policy here.** Open-position leg subscriptions of its own, REST polling and any HTTP API
  belong in a trading module, which declares its legs through `state/stream_requests/`. (ORB capture is the generic exception described above.)
