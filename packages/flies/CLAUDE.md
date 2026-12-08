# cherrypick-flies

**Retired 2026-10-19; off by default.** The code, ledgers and docs are kept so the module can be reinstated. To
reinstate: set `modules.flies.enabled` to true in the suite config and `enabled` to true on the `control`
arm in `flies.json`; the supervisor derives the flies jobs from the module switch. The extras
`flies_payoff_post.enabled`, `flies_payoff_post.intraday.enabled` and `intraday_agent.enabled` are separate
and stay off until chosen, and live trading stays behind its own gate and per-day arm (`/live-flies-start`
and `--arm` refuse while the module is off).

With the module off no paper or live session runs and the supervisor schedules none of flies' jobs.
Backtest research still reads the ledgers. The honesty rules and guardrails below govern any read of its
numbers and any change to its live path.

The file layout, read side, data source, arms and band placement are in
[docs/reference.md](docs/reference.md); the live path is [docs/live.md](docs/live.md); the intraday agent is
[docs/intraday-agent.md](docs/intraday-agent.md). Each rule below keeps the number that set it (the 20-point
trend band, the stale-GEX limits, `min_floor_dollars`). Before changing a parameter, remember the number is
only as good as the measurement behind it.

0DTE net-credit butterflies on SPX, the "profit forest" (earlier XSP and SPX books remain in the ledger
under their own symbol and widths; never pool them). A **paper module** with a narrow live pilot: it
measures whether the strategy makes money net of costs, and it is built so that a negative answer is a
usable result rather than something to tune away.

**Why SPX.** Credit scales with the structure and the flat $5-per-ITM-strike settlement fee does not, so
5-wide SPX (the tightest structure SPX offers, since 0DTE strikes are 5 points apart) carries a far smaller
fee drag than 1-wide XSP (about 10.9% against 41.4% of the median credit). Per-contract risk is 5x larger
($100 to $500), unavoidably. Per dollar of risk the two were within noise, so the fee case is solid and the
risk-adjusted case is not established.

## What the strategy actually is

A long symmetric butterfly pays `max(0, W - |S - K|)` at expiry: bounded to `[0, W]`, never negative. So a
fly **held for a net credit** cannot lose at expiry; its worst case is the credit itself. Several at
different strikes give a risk graph green across a band, a peak at each centre: a forest of profit zones on
a positive floor.

You cannot simply buy such a fly (a negative debit for a non-negative payoff would be arbitrage). The
credit has to be manufactured, and there are exactly two ways, both implemented:

**`legged`**: sell a defined-risk credit spread for `C`, then buy the spread that completes it into a
symmetric fly for `D < C`. You hold a butterfly for `C - D` net credit: a genuine, unconditional,
**per-position** floor.

**`outright`**: buy a cheap fly for a debit, paid for out of premium the book already took in. This
manufactures nothing; it spends an existing floor. The result is a **book-level** floor that only holds
inside the funding spreads' wings. Off (`entry_modes` is `["legged"]`).

Keeping those two straight is the module's main job. See "The honesty rules" below.

## The honesty rules

These are the constraints the module exists to enforce. Breaking one makes the numbers worthless.

1. **Every result is net of the modelled fee and slippage stack.** Gross credit is not a result.
2. **"Risk-free" is a measurement, never an assumption** (`position_floor` after fees).
3. **A per-position floor and a book-level floor are different claims** (`book_floor` reports
   `unbounded_below` and a `band`).
4. **The uncompleted branch is reported separately**; `completion_rate` decides whether the strategy is real.
5. **No adjustments after establishment**: hold to cash settlement. The pre-close ITM exit was tried and
   removed; keep the negative result. **Exclude paper rows with `closed_before_expiry = 1` when reading
   paper P&L** (they are deliberately not voided).
6. **A floor is judged against the alternative, and "negative after fees" is still the finding.** It
   governs completing a position already open, never an entry, and is re-derived per symbol, never
   inherited. Never loosen `fee_buffer` to make numbers look better: it bounds the worst passing floor
   (about -$11.89 on 5-wide SPX).
Full text: [docs/reference.md](docs/reference.md), same heading.

## Liveness is published, not inferred

The resident loop touches `state/flies.heartbeat` (`paper_loop._beat`, via
`cherrypick.core.home.heartbeat_path`) at the **top of every tick**, before any gate, and the supervisor
measures this job's silence against that file, never against the log. A quieter log must never be able to
trigger restarts. The log is free to be as talkative as a human reader needs.

## Guardrails

- **Live is a narrow, per-day-armed pilot**: one arm, one symbol, sized by the local cap
  `live.max_open_margin_dollars` (never a balance call), an uncompleted vertical at its worst case. See
  [docs/live.md](docs/live.md).
- **Refusals:** a leg opposite another live loop's (`cross_module_sign_conflict`); any entry on an
  early-close session; new entries after 12:30 ET on triple witching; new LIVE entries on a quarter-end
  session (fills, completions and settlement still run).
- **SPX/XSP only.** The $5 per-ITM-strike settlement fee is modelled, reserved in every floor and paid,
  never dodged; `fee_reconcile` compares per settlement symbol.
- **The decision path is deterministic**: pure functions over a snapshot, no model, no network.
- **The streamer comes before API calls**: cached quotes gate every broker call; the broker is only for
  acting and confirming a fill. The narrow exceptions (the fresh re-price before a live entry,
  `live.entry_pricing`, the order-alert stream or daemon) never decide what to enter; switching
  `live.entry_pricing` is a live measurement break.
- Package-specific: scratch work in `.tmp/`.
Full text: [docs/reference.md](docs/reference.md), same heading.

## Measurement boundaries

- **Never pool completion rates across 2026-08-09.** The tick cadence went 60s to 15s, and a faster poll
  catches completing-debit dips a slower one missed. The break is a `mode='cadence'` row in the decision
  journal (`_note_cadence_change`).
- Never pool paper completion P&L across 2026-10-05 (paper began paying the live limit), `entry_/completion_gex_*`
  across 2026-10-06 (the GEX inputs became the recorder's), entry counts across 2026-08-11 (the same-strike
  sign rule), or XSP-era and SPX-era books. Details in [docs/reference.md](docs/reference.md).

## Status

Complete and tested; runs in CI.

- **Settlement is marked in the database, not on disk**, writable only by settlement; tests are
  isolated by an autouse fixture.
- **Paper settlement is approximate**: pass `--price` with the official print for any book whose result matters.
- **A live book never settles on an unasked fill status**: an unknown answer refuses the whole book
  (`pending_fill_unconfirmed`).
Full text: [docs/reference.md](docs/reference.md), same heading.
