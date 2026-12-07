# cherrypick-pmcc

**Retired 2026-11-08; off by default.** To reinstate: set `modules.pmcc.enabled` to true in the suite config,
`enabled` to true on the `shield`, `shield_hold` and `shield_guard` arms in `pmcc.json`, and
`defaults.wind_down` (which stops entries and closes what is open) to false or remove it.

The arm column is `pmcc_positions.arm`; a `books` spelling in a config still resolves.

PMCC — a deep-ITM call with a short call sold against it, on XSP, QQQ, GLD, IWM, SLV and SMH and the
stocks AMZN, TSLA, AMD, NVDA and PLTR (posture: root file). The base trade is the held-long set:
`shield` and `shield_hold` hold a ~1-year long while a weekly short rolls against it; `shield_guard` is
`shield_hold` that also rolls an in-the-money short once it is assignment-exposed. `control`, which
re-bought a ~21-DTE long every cycle, is off. The evidence behind the held-long arms and the five ETF
symbols is [research/pmcc-shield-study.md](../../research/pmcc-shield-study.md).

Ledger schema: **`pmcc`** (a config still naming `pmcc_99` resolves through
`core.ledgers.SCHEMA_ALIASES`). Suite-wide context: the root [documentation index](../../docs/README.md).

## Measurement breaks

Several rule changes began on a date, and the rows either side are not comparable. **Never pool across
them.** Each was journaled in `measurement_breaks`.

- **Always read `pmcc` grouped by `symbol`, never pooled**: each symbol is its own population.
- **2026-10-05, the shield era** (`paper_loop.SHIELD_FROM`; if a deploy slips past the date, move it
  with it). The held-long arms join, the symbols become XSP/QQQ/GLD/IWM/SLV, `max_positions` rises and
  first entries are paced (`entry_symbols_per_session`). Rows before it are the `redesign` era
  (2026-08-23 to 10-04) and are history, not comparable measurement.
- **2026-10-06:** the held-long delta band becomes 0.88-0.92, nearest 0.90 (it was 0.90-0.95, nearest
  0.925; journaled as `long_delta`), because the broker's deep-call delta on American-style ETFs runs
  below parity and the live loop selects by the broker's. The earnings refusal began the same day.
- **2026-10-12 to 10-19:** SMH and the stocks join, one a market day (`symbol_from`). Additive.
- **2026-10-26:** `shield_guard` joins (additive; it enters fresh, so its longs are not the pair's:
  compare weekly marked change per symbol).
- A new arm or symbol is additive: no running arm's rules change, and its first tick journals an
  `arms` or `symbols` row.

## The experiment design

- Arms: `control` (off; weekly re-bought long), `shield_hold`, `shield` (adds early rolls) and
  `shield_guard` (adds the assignment roll). The held-long arms buy a ~360 DTE 0.90-delta long and
  sell 0.70-delta weekly shorts.
- **An arm's rules are code** (`engine.ARM_RULES`, merged by `engine.merged_params`); an open position
  keeps its arm's rules. An undeclared arm other than control is off; control is ON unless its block
  says `enabled: false` (never retire it by deleting the block).
- The shield arms leave out the source's entry setup, profit target and adding lots, by declaration.
- Past `advised:` rows are history and never pool into control.
Full text: [docs/reference.md](docs/reference.md), same heading.

## The held-long lifecycle

- `management.evaluate_held_long` decides in a fixed order: stop, long roll, sell a short, deadline
  buyback, expiry roll, then the per-arm early rolls, then hold. Times are measured from the session's
  own close (13:00 on an early close); an early roll at most once a session.
- A new short is refused across a declared ex-date or earnings date; once the `earnings` key exists
  every symbol must be covered (`earnings_calendar_lapsed`). The long comes only from the producer's
  own listing (`no_leap_listed`, `no_listing`); a symbol before `symbol_from` is neither entered nor
  subscribed.
- `account_policy` (`ira` default): every expiring short is bought back before the bell.
Full text: [docs/reference.md](docs/reference.md), same heading.

## Evidence era

- `analytics.headline` scopes to `CURRENT_ERA` (`shield`); `--era ALL` pools explicitly. The console's
  copy of `CURRENT_ERA` must match (`test/pmcc-era.test.ts`).
- Closed-only readers see a held-long arm about ten months late; its evidence is marked to market
  through `tracker.value_at`. Identities: entry + exit = gross; gross − costs = net; the last weekly
  row equals the header.
Full text: [docs/reference.md](docs/reference.md), same heading.

## The honesty rules

1. **Net of the modelled fee and slippage stack**:
   - commissions, clearing, ORF and TAF;
   - the $5-per-ITM-symbol settlement/assignment event;
   - SEC and FINRA pass-throughs on the share side of an assignment;
   - the suite's slippage model.

   Each leg carries its own share of its ticket's cost (`engine.allocate`; the remainder goes on the
   last leg, so the legs sum to the ticket). ETFs carry no index exchange fee; XSP is looked up on
   `cherrypick.core.fees.INDEX_EXCHANGE_FEE_PER_CONTRACT`.
2. **Early assignment is unmodelled but MEASURED, so every physical symbol's paper result is an
   UPPER BOUND.**
   - Both designs sell ITM calls.
   - Every mark where the short's extrinsic is under `assignment_exposure_tv` is flagged
     `assignment_exposed` (`pmcc_marks`, `analytics.exposure`).
   - **XSP is exempt**: it is European and cannot be exercised early.
3. **Ex-dividend spans are refused, not modelled — physical symbols only.**
   - A short spanning a declared ex-date refuses `ex_dividend_span`; a span the calendar cannot
     answer for refuses `dividend_calendar_lapsed`.
   - Dates are hand-declared from the issuer's schedule and hand-refreshed; QQQ's runs only to
     2026-12-31.
   - GLD and SLV, which pay nothing, are declared with empty lists, so "no dividend" and "no table"
     never look alike. XSP needs no entry.
4. **Rules are declared up front, never tuned mid-experiment.** A removed rule keeps its negative
   result on the record.
5. **A hole in the mark path is refused, never zero** (`pmcc_marks.usable = 0` with the refusal).
6. **Changing tick cadence is a journaled measurement break.**
7. **A degraded long selection stays excludable** (`long_selected_by = 'extrinsic'`). The held-long
   arms never take that fallback.
8. **A full arm is recorded, not silent** (`slot_held`, collapsed per day, arm and symbol).
9. **Settlement after the bell is a backstop.** It reads an ETF's last trade at 16:20, which can be
   an after-hours print. Under the `ira` policy every expiring short is already bought back before
   the bell, so this touches only a buyback that failed.

## Data source and the deep window

- The deep window has a width per arm (`deep_window_pct_by_symbol`); re-derive a symbol's bound from
  the live chain, never inherit a number, since one cut too narrow refuses entries for good.
- The widened window is gated on whether ANY arm can still enter; a paced arm asks only for the
  symbols it will reach; the hint is declared downward only.
- A held-long arm asks for the weekly short even with no plan, or a new symbol never gets a listing.
- The skew sampler is telemetry: nothing reads it to trade.
- **The provider refuses rather than guesses.** A split mid-position is unmodelled: a manual
  `--settle` plus a measurement break.
Full text: [docs/reference.md](docs/reference.md), same heading.

## Physical settlement (every symbol but XSP)

The calendars decomposition, verbatim: an ITM short at expiry books its intrinsic value AND delivers
**100 short shares per contract at the settlement spot** (`pmcc_assignments`).

For control (retired; nothing open since its run-off):
- the next session's combined disposal covers the shares and sells the long;
- a position does not close while shares are outstanding;
- the Friday-to-Monday gap stays visible, because it IS the weekend exposure.

For a held-long position: the long stays open, delivered shares block a new short until they are
covered, and under `ira` a delivery means a buyback already failed.

XSP (`cash`) books intrinsic and finalizes: no shares, and no weekend carry.

## Live-trading prerequisites (none built)

**No live path exists** — no order code, no keyring.

**Before any live rung**, these are prerequisites, not enhancements (a live design would also need a
persistent arm, standing position authority over open positions, per-symbol and account-wide caps, an
`account_policy` check against the broker's own account type, and gate 0 per symbol):
- **post-assignment management**, including reconciliation against the broker;
- a **calculated ex-div decision**;
- the exposure telemetry (rule 2), read as the paper-to-live gap.

The config has no live gate; the suite's surfaces show pmcc as "no live path" (`config.LIVE_PATH_MODULES`).

## Layout

Pure modules: `clock.py`, `engine.py`, `management.py`, `skew.py`. `analytics.py` is the one read-only
query layer; `tracker.py` holds `value_at`; `db.py` holds the schema and the stale-writer guard. The
file-by-file table is in [docs/reference.md](docs/reference.md).

## Commands

Commands to run the package, its tests and its lint are in [README.md](README.md#commands).

Config: `config.example.json` → `config.json` (git-ignored) or `~/.cherrypick/config/pmcc.json`; the
example is the design document — read its `_note` keys first. It ships the full roster; a
symbol added later joins on its `symbol_from` date.

## Guardrails and couplings

- **Paper only; no live path** (see prerequisites).
- **Deterministic decision path**: `engine.py` and `management.py` are pure over pre-fetched data.
- Declared settlement only (`settlement_style`); a symbol declared as neither is refused.
- **Orchestrator coupling — don't change silently:**
  - the paper DB path (`~/.cherrypick/data/pmcc/paper_trades.db`, also load-bearing for review) and
    its `pmcc` schema, read through `cherrypick.core.ledgers`;
  - the trade notifier, which pings entries, notable short trades (early rolls, buybacks; never the
    routine Friday roll), each settled short leg, and closes.
- **The console's `/pmcc` page mirrors `analytics.py` in TypeScript.** `test/pmcc-mirror.test.ts`
  checks the arm comparison in both era scopes and the open mark-to-market, to the cent, against
  `python run.py headline`. The tracker, the index and the weekly A/B are bridged from the module's
  CLI rather than re-derived.
- Tests isolate by an **autouse** temp-home fixture (`tests/conftest.py`), never opt-in.
