# cherrypick-streamer

**The suite's single market-data producer.** One long-lived daemon holds the DXLink connection and
writes the shared stream cache that every other package reads. Nothing else in the suite writes it.

That makes this the smallest package with the largest blast radius: if it stops, every module keeps
running and quietly stops seeing the market. A 34-hour silent stall from an external data dependency
is the incident half the suite's invariants cite as their reason, and it is why the orchestrator
watches this daemon more closely than anything else it runs.

## What it produces

`~/.cherrypick/data/marketdata/stream_cache.db` — quotes, greeks, open interest, per-symbol summary
(day open/high/low, previous close), and the opening range. Consumers open it **read-only**. The path
is deliberately a neutral scope owned by no trading module; override it with `source.stream_cache_db`.

Two things worth knowing about what lands there:

- **Open interest, and therefore GEX, exists only because this daemon subscribes DXLink Summary** for
  each underlying's ATM window. No streamer, no GEX.
- **The opening range is captured here, not by a consumer** (`orb.py`): each underlying's 9:30–9:35 ET
  high/low is accumulated from live Trade ticks and written to `orb_ranges` when the window closes. It
  lives here because a consumer's tick cadence is not guaranteed to land inside a five-minute window —
  the streamer sees every tick. This is a generic hook, not MEIC policy; any consumer reads the table.

## Who gets streamed: the subscription registry

The daemon does **not** hold a hardcoded symbol list. Each consumer writes one file,
`~/.cherrypick/state/stream_requests/<module>.json`, and the streamer streams the **union**:

- `symbols` — underlyings, each bringing a spot subscription, an ATM window, GEX, and the opening range.
- `leg_sources` — `{db, query}` specs. The streamer opens each DB read-only and re-runs the module's
  `SELECT` every poll, keeping each returned symbol subscribed beyond the ATM window. This is how MEIC
  keeps the legs of an open iron condor fresh. (`legs` is a static list for a module that would rather
  name symbols than query for them.)
- Optional per-symbol fields: `expirations` (extra expiries to serve, which is how calendars and pmcc
  get their chains), `window_hints` (a wider ATM window), `window_events`, `nearest_window` and
  `history_days`. Each is documented in `cherrypick.core.streamrequests`, which owns the write side.

The coupling surface is **data plus the module's own SQL — never code**, so no package imports another.
A consumer writes only its own file; the streamer only ever reads them.

## Running it

```bash
python run.py                             # foreground daemon (Ctrl-C / SIGTERM to stop)
python run.py --status                    # one JSON health object, then exit
python run.py --stop                      # SIGTERM a running daemon
python run.py --symbol SPX --symbol XSP   # override configured symbols for this run
python run.py --secrets-set               # store the shared tastytrade OAuth bearer secrets (hidden input)
python run.py --secrets-status            # which of those secrets are present
python run.py --prune                     # report dead chain rows in the cache; add --apply to delete them
```

Config: `~/.cherrypick/config/streamer.json`, or copy `config.example.json` → `config.json` in this
package. Credentials live in the OS keyring only, and the daemon needs just the two bearer secrets — it
never makes an account-scoped call. It reads them from the `meicagent` service first, then the
pre-rename `tastytrade-mcp`, then the suite's shared broker login, `cherrypick-broker` (where the
installer's broker login stores them), so a machine onboarded once needs no re-entry. **On a normal
install, connect the broker once with `python run.py connect` from `packages/orchestrator` (or
`cherrypick connect`)**: it stores the one shared `cherrypick-broker` login every package reads, and the
streamer needs nothing more. `--secrets-set` writes the `meicagent` service, which the read order above finds.

The package declares `tastytrade` as a dependency of its own: the daemon opens its broker session and
DXLink stream through `cherrypick.core`, which imports `tastytrade` lazily and so does not declare it.

Normally you do not install or start this by hand: the suite's installer at the repo root installs it,
`cherrypick install` starts it, and the orchestrator keeps it alive.

## How the orchestrator supervises it

The streamer gets its own supervisor job, `streamer-health`, separate from the 10-minute watchdog tick
and running every 60 s from 09:00 to 16:00 ET on trading days (`watchdog.streamer_health` in the
orchestrator's config). That is deliberate — the failure window here is
unrecoverable in a way nothing else's is:

- **The 09:30 deadline is hard.** A producer that is down through 09:30–09:35 loses that day's opening
  range permanently; there is no backfill.
- **A restart is not instant.** After a restart the daemon needs a settling window (~240 s) before its
  data is trustworthy, so "restart it at 09:29" is already too late. Aim to be alive by ~09:20. The
  watchdog starts a down producer from `streamer.session_start` in the orchestrator's config
  (default 09:15 ET, a check that moves alone) on a trading day, up to one watchdog tick later.
- **Death is not the only failure.** The 34-hour stall was a live-but-silent socket: the process was up
  and the connection was open, and no data was moving. So supervision restarts on **silence**, not just
  on a dead PID.

**Overnight, for named symbols.** An ETF's quote keeps moving outside the session (the overnight
venues trade from Sunday 20:00 ET to Friday 20:00 ET, and post-market ends at 17:00 after an early
close); its Trade print stays the regular close. With
`streamer.overnight_symbols` set (for example `["SOXL", "TQQQ"]`), the 10-minute watchdog tick starts a
down producer in those hours and restarts it only when every listed symbol's quote has been silent past
`streamer.overnight_stale_seconds` (default 900). `--status` reports each served underlying's quote age
as `underlying_quote_ages_s` for that check. The setting is main's alone; an instance never inherits
it. A listed symbol must also be requested by some module, or
it has no quote to keep fresh; the watchdog names it and restarts nothing. A machine that is asleep or
off runs no watchdog, so this needs the host awake.

If the streamer needs tighter watching, the answer is a shorter cadence on this job — a config value —
never a faster full watchdog tick.

## Boundaries

- **Exactly one producer writes the cache: this one.**
  Two producers would mean two DXLink connections into one account; a lock on the pid file (a
  second copy on the same cache refuses to start) plus the orchestrator knowing only this producer
  is what enforces it.
- **A refused login ends the producer.** On `invalid_grant` it stops reconnecting, exits 78 and
  leaves `streamer.last_exit.json`; the watchdog holds it until the login is re-entered and
  `cherrypick restart` brings it back.
- **No trading policy lives here.** No account REST poller, no HTTP API, no order path. A module
  declares what it needs in `state/stream_requests/` and reads the cache.
- **The engine itself is in `cherrypick.core`** (`core.streamer`, `core.streamcache`). Do not fork it
  into this package — the GEX math once drifted ~75× when it was copied.

Development guidance and the full invariant list: [CLAUDE.md](CLAUDE.md).

## Commands

```bash
python run.py               # run the daemon in the foreground (Ctrl-C / SIGTERM to stop)
python run.py --status      # print one JSON health object (running, pid, oldest_event_age_s, consecutive_failures, ...) and exit
python run.py --stop        # SIGTERM a running daemon
python run.py --instance <name>   # a further producer for another broker login (streamer.instances); its own cache, requests and config
python run.py --symbol SPX --symbol XSP   # override the configured symbols for this run
python run.py --secrets-set    # store the shared tastytrade OAuth bearer secrets (hidden input) in the keyring
python run.py --secrets-status # print which shared OAuth secrets are present (JSON)
python run.py --prune       # report dead chain rows in the cache; add --apply to delete them
python -m pytest            # lifecycle tests; no broker/streamer required (temp $CHERRYPICK_HOME)
ruff check . && ruff format .             # line-length 110
```
