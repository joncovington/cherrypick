# CLAUDE.md

Guidance for Claude Code when working in the gex package.

## What this is

cherrypick-gex is the GEX (gamma-exposure) engine and market recorder: it computes GEX through the shared `cherrypick.core.gex` engine and records the spot trail, and the console renders it. What the recorder samples, how readings are stamped and refused, the regime and chain readings, what the feed does not carry and the coverage check are in [docs/reference.md](docs/reference.md). Read it before changing a reading; the invariants below outrank it.

## Commands

Commands to run the package, its tests and its lint are in [README.md](README.md#commands).

Config: the machine's copy is `~/.cherrypick/config/gex.json` (see README Config); with none, the module
reads `config.example.json`. Paths resolve relative to the config file's directory.

## Architecture

- **`src/cherrypick/gex/streamer.py`** — thin standalone wrapper over `cherrypick.core.streamer.ChainStreamer`
  with this module's own keyring session (no open-position policy, ORB or HTTP API: ORB is the
  standalone producer's, and modules declare their legs through `state/stream_requests/`). The one
  place this module talks to the broker.
- **`src/cherrypick/gex/provider.py`** — data source → `GexSnapshot`. Reads a stream cache `?mode=ro` and
  owns that read shape; add a source by adding a provider, not by editing the schema-aware reader.
- **`src/cherrypick/gex/service.py`** — `build_gex(cfg, symbol)`: provider → `compute_gex_profile` → chart
  payload (spot trail read-only); the pure, HTTP-free seam. `record_spots(cfg)` samples **every**
  offered symbol into this module's own `history_db` so a trail has no gap on a symbol switch;
  `run_recorder(cfg)` is the always-on loop.
- **`src/cherrypick/gex/cli.py` + `run.py`** — the CLI. Not an integration point: the console reads this
  module's **data**, not its commands.
- **`src/cherrypick/gex/pin_study.py`** — read-only study of which recorded level (call wall / zero gamma /
  put wall) each close settled nearest, per regime, for the session's first RTH reading and the prior
  session's final one. RTH-gated by calendar-date equality (not hours alone); expired-chain rows
  excluded by `core.regime`'s forward-only rule; reports skipped sessions with reasons and n
  everywhere; draws no conclusion itself. Answer level-pinning claims here before any module grows an
  entry rule on one.

## Invariants (do not violate)

- **Only the streamer talks to the broker.** `provider`/`service` read files and never open a broker
  session or outward connection. The computation is a pure function over a chain snapshot, which is
  what lets a profile be recomputed from history.
- **Never write a cache you don't own.** In piggyback mode the provider opens the shared cache
  `?mode=ro`, and the spot trail goes to `history_db`. `run.py stream` writes whatever
  `source.stream_cache_db` resolves to, which by default is the SHARED cache: repoint it at a private
  file first (the engine refuses the shared path otherwise). The shared cache has one writer.
- **GEX math and the streaming engine stay in `cherrypick.core`.** Never fork dollar-gamma / walls /
  zero-gamma or the streamer into this package (a copied GEX calculation drifted ~75×).
- **The GEX horizon is forward-only.** `provider.snapshot_from_stream_cache` picks the nearest
  expiration **at or after today** that has live greeks, never a passed one — `stream_greeks` is never
  pruned, so an expired chain keeps its last gammas and would win a nearest-by-distance pick, freezing the reading.
  Historical expired-chain rows are **filtered on read, not deleted**: `core.regime` requires
  `expiration >= trade_date`. This series (`gex_regime_history`) is not MEIC's gate input — the gate
  reads its own same-tick 0DTE snapshot — so it affects the advisor's pack, the console's GEX page and
  `core.regime.regime_at`, not `meic.analytics.gex_gate_counterfactual`. It **is** a gate input for
  flies' `wall-clear` arm, which reads the walls through `core.regime.gex_at` each
  tick and fails open past 600 s: a recorder stall turns that arm into control, silently except in
  the join. Keep the 5-minute cadence and the column meanings stable, or journal the change there.
- **GEX regime rows are RTH only** (`core.clock.in_rth`). Off-hours the session's chain has no greeks
  yet, so the horizon falls forward to whatever chain is still streaming — another expiry — and filing
  that under today would feed the overview's pre-open levels and the advisor's "open" walls the wrong
  chain. `record_regimes` writes nothing off-hours, and every reader (`core.regime`, overview's levels,
  the advisor's snapshot and walls) filters on read as well, the expired-chain rule's posture. `repair-history --apply`
  removes rows recorded off-hours; the command alone only reports, and copies the DB first when it applies.
- **Leftover strikes are not summed.** A strike the producer's window re-centred away from keeps its
  last greeks forever; `core.gex.LEFTOVER_ROW_SECONDS` (re-exported by `provider`) drops rows that far
  behind their chain's newest. Flies' snapshot uses the same constant (snapshots before 2026-10-06 did not) and the
  console's `gexProfile.ts` the same cut, so change it in core or not at all. Negligible on a 0DTE chain; on a multi-day extra
  window it moved zero-gamma 545 points.
- **One gamma per strike** (readings before 2026-10-12 netted each side with its own gamma; don't
  pool across that date). `core.gex.strike_gamma` gives a strike's call and put
  the out-of-the-money side's gamma, so net GEX is gamma x (call OI - put OI). Netting each side
  with its own feed gamma let 0DTE quote noise pick a balanced at-the-money strike's sign, and with
  it the put wall and the nearest zero gamma. Over 215 recorded snapshots the one-gamma rule cut
  zero-gamma jumps of more than 15 points from 6 to 2 and left the flip unchanged in 180 of 191. It does NOT steady the put wall (37 jumps before, 43
  after): that is the arg-min over many similar far-OTM put strikes, a different cause. The
  recorded `call_gamma`/`put_gamma` are still the feed's own. The console's `analytics/gex.ts` mirrors
  it (`strikeGamma`); change both or neither. Journaled in flies (`gex_surface`) and bwb (its flip).
- **A wall needs a strike on its own side of zero** (`core.gex.net_walls`): with no
  negative strike there is no put wall, and with no positive one no call wall (a 0-against-0 tie on an expired chain's
  first row named a nonsense put wall). The console's `netWalls`
  mirrors it; change both or neither. The console also shows a near-tied wall's runner-up
  (`contestedWalls`, above 80% of the wall's net); that is display only and measures nothing
  differently.
- **Scratch work lives in a git-ignored `.tmp/`.**
