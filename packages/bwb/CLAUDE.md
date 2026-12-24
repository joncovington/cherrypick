# cherrypick-bwb

**Retired 2026-11-08; off by default.** The owner switched its entries off; the code, ledgers and docs are
kept so it can be reinstated. To reinstate: set `modules.bwb.enabled` to true in the suite config and
`enabled` to true on the `control` arm (and on `bounce` or `flip` if wanted) in `bwb.json`; the supervisor
derives the bwb jobs from the module switch. Live trading stays behind its own gate and per-day arm
(`/live-bwb-start` and `--arm` refuse while the module is off, and while the suite halt flag is up).

The module's `books` config key is the root's `arm`; the ledger column is `bwb_positions.arm`.

A daily-laddered SPX put broken-wing butterfly; the root file gives the posture. Every book enters
the IDENTICAL BWB from the same plan on the same tick and differs only in whether/when the add-on
fires. Ledger schema: **`bwb_132`**. The narrow live path is one arm, armed per day, writing its own
ledger. The add-on keeps the 1-3-2 shape of an earlier put-condor idea: a plain matched vertical, which keeps
the combined position defined-risk by construction, entered on a reversal rather than a falling knife.
Suite-wide context: the root [documentation index](../../docs/README.md).

## Measurement boundaries (never pool across one)

A row before a boundary was produced under a rule that no longer holds; it is derivable but never
rewritten.

| Date | What changed |
|---|---|
| 2026-08-24..27 | the trigger-tick substrate recorded nothing usable (every row `measured = 0`, journaled as `trigger_ticks_unmeasured`) |
| 2026-09-18 | `entry_max_loss` and the body's settlement fee corrected: earlier rows overstate the worst case by the narrow width and charge the $5 event fee twice on the doubled body |
| 2026-09-26 | add-on bracket quotes recorded from here; anything priced off tick quotes starts 2026-09-28 |
| 2026-10-08 | a power outage (10:35-16:00 ET): triggers not reconstructed, affected positions stamped `addon_missed` |
| 2026-10-09 | implied variance and the vol term structure recorded at entry; earlier rows carry none |
| 2026-10-15 | `delta` and `wall` arms retired (`enabled` false, never a deleted block: an absent built-in arm runs by default); their open rows are managed and settled from the ledger |
| 2026-10-24 | live kill criteria (`live.kill`) |

The ledger column is `arm`.

## The base structure (every book, identical)

One BWB per enabled book every session at `entry_time` (10:00 ET): body (short x2) at the strike
nearest `spot - expected_move`, near wing one increment above, far wing two below, entered only at a
net credit (`credit_floor` a declared zero), on the next PM-settled weekly Friday strictly after
today (SPXW root, never nearest-matched from the chain). A missing straddle refuses
`no_expected_move`. Position identity is `(symbol, book, entry_session)`. Full text: [docs/reference.md](docs/reference.md), same heading.

## The experiment design — four books, one variable each

- Four arms, one variable each: `control` (never adds), `delta` (retired 2026-10-15), `bounce`,
  `flip`. The add-on is a put credit spread bracketing the far wing that must price as a credit;
  **one add-on per position**, then hold everything to expiry on every book.
- **A missed add-on is skipped for good** (`bwb addon-missed`), never reconstructed.
- **The 60 s trigger cadence is part of the instrument**: changing it is a journaled measurement break.
- Latches persist on the position row; `gamma_flip` is recomputed from the stream cache each tick (no
  OI refuses `insufficient_gex_data`).
- Past `advised:` rows are history and never pool. The retired `wall` book is outside the paired
  design, not in `engine.ARMS`, and never pools with the base books.
Full text: [docs/reference.md](docs/reference.md), same heading.

## Pairing, samples and the trigger tick path

- An arm-vs-control comparison's effective sample is its **fire count**, not its trade count, and
  ladder rows are correlated: read fires by distinct episode.
- `bwb_trigger_ticks` records every open cohort each tick; check `trigger_coverage()`'s
  `total_failure` flag, not just its ratio.
- Add-on bracket quotes exist only from 2026-09-26 (tick-priced views from 2026-09-28). The add-on
  replay counts by settlement Friday, never by fire; a paper arm from it waits for a declared boundary.
Full text: [docs/reference.md](docs/reference.md), same heading.

## Honesty rules

1. **Net of the full fee and slippage stack.** Entry 4 legs/2 sells, add-on 2 legs/1 sell, and the
   $5 cash-settlement event fee per DISTINCT ITM symbol (the doubled body is one).
2. **Settlement fidelity is a stated caveat**: paper settles at intrinsic against the last cached
   tick, not the official print — uniform across arms. The live ledger settles on the official
   print only (hand-supplied `--price` or the broker chain's posted close) and waits rather than guess.
3. **A hole in the mark path is refused, never zero** (`usable = 0` with the refusal).
4. **A trigger fires only on a measured tick.** Missing/stale near-wing greeks or GEX inputs mean no
   evaluation that tick — never guessed, never carried forward; peak delta advances only on
   measured ticks.
5. **Correlated ladder rows** are surfaced, not buried.
6. **Zero credit floors are declared** in config `_note`s.
7. **No fallback paths in v1** — triggers refuse on missing data rather than degrade.
8. **Measurement breaks are journaled rows** (`measurement_breaks`).
9. **`bounce_pullback` must stay above zero** — config-lint guards it; at zero bounce equals delta.
10. **Never pool across a journaled break.** The dates are in the measurement-boundaries table above; a
    row before a boundary was produced under a rule that no longer holds, and is derivable but never
    rewritten.
11. **Implied variance at entry is recorded, never acted on** (2026-10-09). `entry_iv_vol` with
    `entry_iv_complete = 0` is a lower bound (the cache's strike window cut the wings); rows before
    2026-10-09 carry none.
12. **The vol term structure at entry is recorded, and never gates a paper entry** (2026-10-09).
    VIX9D, VIX and VIX3M prints with their ages; a stale or missing print is no number plus its
    reason. The VIX9D/VIX gate (`bwb regime-split`) is a hypothesis from a modelled two-year
    backtest that chose the best of six gates. It is measured on paper; live may gate on it
    (`live.vix9d_vix_max`, below). The modelled out-of-sample
    test (2011-2024, `scripts/bwb_regime_gate_history.py`, root `research/history-studies-2026-10.md`)
    found that skipped entries lose about twice as much per trade, and that kept entries still lose. A row with no reading,
    including every row before 2026-10-09, is `unmeasured` and is never assigned to a side.

SPX is cash-settled and European: an expiring leg books intrinsic against the settlement print; no
shares, no assignment, no dividend calendar. The event fee lands the next business day.

## Live — one arm, per-day armed, every fill the broker's word

The live path refuses to arm while `modules.bwb.enabled` is false. Mechanics are in
[docs/reference.md](docs/reference.md); read the entry before changing the live path.

- **Gating:** `live.enabled`, `live.gate0_confirmed`, a per-day arm record (`/live-bwb-start`, a
  literal YES each day), a designated account and `live.arm` naming a base book, re-checked on every
  tick and submission and guarded from the settings surface. Never run `--install-task` outside
  `/live-bwb-start`; a person arms with `--arm --confirm YES`. The halt flag stops new risk only.
- **The structure is the paper structure.** Live-only rules refuse, never reshape: the cost floor,
  `max_structures_per_day` (1), worst-case margin caps reserving an unfired add-on, the settled-net
  breaker and the mark-drawdown breaker (blocks the next entry only, never an exit).
- **Kill criteria (`live.kill`)** through `core.killcriteria.gate`: past the 95th percentile an entry
  is halved, past the 99th refused and latched until a person clears it. A missing block refuses
  every entry. Entries only.
- **Missing data blocks an entry and never allows one** (the `live.vix9d_vix_max` gate; changing it
  is a live measurement break). No new live risk on a quarter-end session (an armed add-on is
  deferred). No leg opposite another live loop's (`cross_module_sign_conflict`).
- **Every fill is the broker's word**: rows are born `pending`, add-on legs written only on
  confirmation, one add-on order per tick across the ladder.
- **A resting order walks down, bounded**, never under the row's live floor; a refused cancel waits —
  never a second order over one that could not be cancelled.
- **No closing orders.** Settlement on an official print or not at all; `fee_reconcile.py` replaces
  estimated costs with the broker's.
- **Identity travels with the order** (external identifier); an unreadable outcome holds the adapter.
- **The paper books are untouched** (the `fire` seam, pinned by a test). Switching `live.arm` is a
  live measurement break: journal it.

## Layout

Pure modules: `clock.py`, `engine.py`, `triggers.py` (the three trigger conditions), `management.py`,
`live_orders.py`. The live tick is `live_loop.py`; the one query layer is `analytics.py`; serializer,
tick rounding, settlement price and arm record come from `cherrypick.core`, not copies. The file-by-file
table is in [docs/reference.md](docs/reference.md).

## Commands

Commands to run the package, its tests and its lint are in [README.md](README.md#commands).

`--once --live` is the real tick. `--install-task` is the agent path `/live-bwb-start` calls after its own
YES, and `--disarm` (alias `--uninstall-task`) disarms; a person arms with `--arm --confirm YES`, which
prints `DISCLAIMER.md` first. All arm paths refuse while `modules.bwb.enabled` is false. `--readiness`
lists the unmet account gates. Config: `config.example.json` -> `config.json` (git-ignored) or `~/.cherrypick/config/bwb.json`;
the example is the design document — read its `_note` keys first.

## Data source and guardrails

- **The paper loop holds no credentials**; only the live loop reads `bwbagent`, and nothing else
  imports `credentials.py`. Held expirations come from the `expirations` request field.
  **`window_hints` is load-bearing**: the body sits a full expected move below spot and the window
  must also cover the add-on bracket two increments below the far wing — escalated on recorded
  `no_strikes_in_window` refusals.
- **The decision path is deterministic**: `clock.py`, `engine.py`, `triggers.py`, `management.py`
  are pure over pre-fetched data.
- Settlement is always `cash`; the module trades exactly one underlying.
- Scratch work in `.tmp/`. Tests isolate by an **autouse** temp-home fixture (`tests/conftest.py`),
  never opt-in.
