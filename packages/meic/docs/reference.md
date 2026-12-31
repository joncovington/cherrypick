# MEIC module reference

The meic CLAUDE.md keeps how the module runs, the live rules (condensed) and the database rules, including
the live block (`live.arm` and live-only sizing). This file holds the read-side CLI, the arms, the declared
boundaries, the config keys and the full text of the broker and live-loop rules.

## Declared boundaries

Rows on either side of these dates were produced under a different rule. **Never pool across one.**
`analytics` and the console read the current era by default (`CURRENT_ERA = "advisor"`, from the
`ic_trades.era` column), and a boundary that changes a measurement is journaled in `measurement_breaks` as
a break on the arms it touches. A boundary date is a fact about the data.

| Date | What changed in the numbers |
|---|---|
| 2026-08-01 | Every arm became an uncapped independent-sampling stream. Earlier rows have book semantics (capped concurrency, spacing) and are not comparable. |
| 2026-08-21 | Advisor era. `control` became the permissive sampling substrate (study gates off, no per-side stop, `overlap_scope: "none"`), the old gated `control` and the `sign`, `control-drift`, `width-5` and `width-10` arms retired; day-one rows re-stamped to the new names (`meic_control_redefinition`). `analytics.CURRENT_ERA` starts here. |
| 2026-09-24 | The ledger column `risk_profile` became `arm`. Derived stop pricing changed: a fired derived side is priced at its trigger, not its running maximum (see "Deriving stop policies"). Paper charges the $5 per ITM strike settlement fee; history was re-settled for it, so both sides of the date mean the same thing. |
| 2026-09-28 | `live-shadow` and `bp-5k` / `bp-10k` / `bp-25k` added (`arm_added` break 2026-09-29). The gex regime tag re-derives every row with a sign flag, a label correction, not a measurement break. |
| 2026-10-14 | The `live` block: live-only sizing leaves the top level (breaks on `live-shadow` and its followers). |
| 2026-10-15 | Live settles on the official print only. Live fees are reconciled against the broker (`fee_reconcile`). `regime_gex_block_mode` available. |
| 2026-10-19 | `pm-200` is the arm `live.arm` names (the registry arm live trades; stops back on for live and its followers). Followers that would run as `live-shadow` under another name retired. |
| 2026-10-24 | Live kill criteria (`live.kill`) gate new ICs. |
| 2026-10-25 | A closed live IC with no net (`pnl` or `fees` NULL) refuses new ICs. |
| 2026-10-27 | A manual (agent-path) opening order obeys the loop's entry rules. |
| 2026-11-02 | The arm gates new ICs only (management runs unarmed); settlement asks the broker first; entries are written ahead of their order; the manage-only snapshot; `MAX_LIVE_QUANTITY` of one. `live.resting_stop` is available, off by default: **switching it on is a measurement boundary against `live-shadow`.** |
| 2026-11-16 | `pm1400-n1` and `pm1400-n3` added (`arm_added` breaks): `pm-200` at 14:00-14:30, entries at least 10 minutes apart, the resting stop modelled, one and three condors a session, research item 73's arms read forward. No other arm changes. |
| 2026-12-22 | A blown-out quote holds the loop's own per-side stop for one tick (`stop_blowout_multiple`, 3 by default), paper, replay and live; resting stops are not held. Journaled as a break on every arm. |
| 2026-11-27 | No new entries on a half day (an NYSE 13:00 close), paper and live. The current era from 2026-11-03 held no half day, so no session on either side was traded under the other rule and no break was journaled. |
| 2026-12-28 | An iron condor with both sides stopped takes no slot, buying power or strike at entry checks, paper, replay and live. Before, one whose sides stopped at different ticks counted until the close. With one side stopped it counts in full. It reaches the arms that both stop per side and have a limit (`live`, `live-shadow`, `live-plus-otmfloor`); no row of an enabled arm or the live ledger was written after such a condor, so no break is journaled. |

Other facts about the data:

- Rows from 2026-07-13 to 2026-07-27 in the retired ladder era were scored with a `None` underlying as
  zero intrinsic (full credit). `CURRENT_ERA` excludes them; settlement without a price is refused now.
- Max favourable excursion is not stored, and the quote-history recorder only holds SPX chain quotes from
  2026-10-13 (every leg MEIC has traded since 2026-09-01); nothing before is recoverable.
- A modelled close (the loop's stop, a resting stop the market ran through, a force-close) is held to the
  side's wing, the most the spread can be worth (`paper._at_most_wing`); the stop's trigger reads the
  cost as quoted, except on a blown-out quote (`stop_blowout_multiple`): a side whose stop would fire
  with one of its legs' spread at least that many times its spread on the last priced tick, and wider
  by at least a tenth of the net credit, is held for that tick, and the next tick always checks. A held
  side writes no `*_max_cost`; `stop_skips` and `last_stop_skip_at` count the held stops, and
  `stop_quote_ref` holds the reference. A resting stop, a force-close and settlement are never held. A
  physically settled side's force-close friction and pin penalty are added on top.
  A stored replay made before the cap can hold a stop charged above its wing, a recording error that
  overstates that session's loss; replaying it again holds the stop to the wing.
- Live fill improvement: a live row's stop and expiry P&L read the per-side credits split from the fill,
  so the sides add up to the row's net (`entry_fill_credits`, from 2026-10-12). Earlier live rows used the
  quote-time modelled sides.

## Read-side CLI

`python run.py <verb>` (or `python -m cherrypick.meic.cli`). Every verb is a READ and emits one JSON
object.

```bash
python run.py headline                       # per-arm results + what is still open
python run.py arms --era ALL                 # the per-stream comparison, cross-era
python run.py regime gex                     # outcomes by the regime an entry was tagged with
python run.py coverage                       # how much of the book is regime-tagged at all
python run.py exits                          # resolved outcomes, expiries split OTM/ITM
python run.py stops [--sessions]             # the stop_trigger_ratio curve, or per-session
python run.py gate-blocks --date 2026-08-25  # per-stream block reasons for one session
python run.py pair-compare --login alpaca.paper  # a paper pair beside paper's and the live account's condors
python run.py settlement-audit               # does the ledger reproduce its own convention?
python run.py gex-gate                       # what the negative-GEX gate refused
python run.py ahead --arm control            # the next sessions: what its dated gates do there
python run.py changes [--scope all]          # each arm against the one it is read against
python run.py arm-guide                      # what each arm sets, asks and is read against
```

- `run.py headline` is what the console's `server/test/meic-mirror.test.ts` checks `readers/meic.ts`
  against — keep its shape.
- **Deliberately NOT here: anything that runs or writes** (`tests/test_cli.py` pins it). The paper loop,
  streamer, ledger writer and broker client keep their own argv: `paper_loop` shells out to `python -m
  cherrypick.meic.db` and `...meic.tt` every tick, and the orchestrator's jobspec, onboarding and the
  suite's skills name those module paths.
- **`changes`** (`changes.py`, the console's changes tab) reads an arm against the one its registry entry
  names, `_against`, else `control`. Like every `_` key it is a note no loop reads. It counts a pair from
  the last break that touched either arm: a break scoped to an arm touches that arm; a book-wide one
  touches every arm, except a `stop_rule_changed`, which touches only arms with
  `per_side_stop_management` on (`ONLY_ARMS_WITH`). An arm's settings now stand for its settings then,
  since the journal does not record which arms a book-wide break reached. `core.changes`, which the
  scorecard and the arm pages read, keeps its own rule: control, from the latest break scoped to the whole book or to the arm.
  An arm trading now that names one no longer trading is read against `control`, and the tab says so.
- **`arm-guide`** (`guide.py`, the console's help tab) lists every arm trading now with its settings, which of them
  differ from the arm `changes` reads it against, and its question; then the arms that stopped, with their dates and
  why. It reads two notes no loop does: `_asks`, the question up to its first question mark and then how the arm
  answers it, and `_retired_note` (else `_disabled_note`).
- **Regime-cuts artifact:** `python -m cherrypick.meic.regime_cuts --write` (its own entry point because
  it writes a file) — every arm with resolved rows in the era, cut by every regime dimension and the
  declared gex × trend cross-tab, in the `cherrypick.core.regimecuts` shape, to
  `data/meic/regime_cuts-<session>.json` plus a latest copy. Ledger opened read-only via `cli._connect`;
  built by `analytics.regime_cuts`; era from BOTH `db.measurement_breaks` and the `era` column, so the
  two can be seen to agree. Completion fields are null (a condor resolves, it does not complete).
  Nightly at `paper.regime_cuts_at`; the console slide reads it without recomputing. It carries the core robustness stamps (`fragile`, `paired`, `history`, `multiplicity`)
  via `by_regime(..., with_sessions=True)`; per-session totals are **net of fees**, and
  `test_regime_cuts.py` pins that they add up to each cell's net. It also stamps the session's
  conditions (`core.regimecuts.stamp_today`): the last `iteration_regime` tick of the session per
  symbol (`analytics.regime_reading`, market dimensions only, gex re-derived from its sign flag as
  an entry's is), and each arm's cell in those buckets.
- **Trade-analysis report:** `python -m cherrypick.meic.trade_report [--live] [--write [--both]]` (its
  own entry point because it writes a file) builds `cherrypick.core.tradereport` for one mode and
  writes `data/meic/trade_report-paper.json` or `trade_report-live.json`. Paper and live are never
  in one file. Paper scopes are `arms` (the current era without `control` and `advised:*`, named in
  the footnote) and one scope per arm from its own window. Live scopes are one per arm that took the
  trade (`live_arm`) and symbol, with no pooled scope; a close with no `live_arm` reads under `arm not recorded`. The stored `arm` is never relabelled. Bands:
  entry half-hour (ET), VIX band (`volindex.MEIC_BANDS` on the prior session's Cboe close), net
  credit, wing width, credit ÷ width, short delta at entry, GEX sign, and two outcome bands
  (side stopped, ending via `analytics.expired_detail`) that are shown and never candidates. Losses
  are floored at 1.0× credit in the counterfactual. Nightly at `paper.trade_report_at` with `--both`;
  the console's `report` tab reads it.
- **Quote-history replay:** `python -m cherrypick.meic.replay run --date D --out LEDGER --arms a,b
  [--history-db H] [--settle-price P]` (its own entry point because it writes a scratch ledger) runs
  `paper.process_symbol` tick by tick over a recorded SPX session, the recorder's or any file in its
  schema (backtest's vendor stores), under `paper.pinned_clock`, at paper's 60 s cadence whatever the
  history's (`--tick-seconds`): on the recorder's 15 s file control would otherwise enter four times
  as often as paper can. Strikes come from `paper_loop.candidates_from_chain`, the builder the loop
  runs after its fetch. What the recorder schema lacks is rebuilt by a declared rule, never guessed
  (the module docstring): VIX at or before each tick from the history file's own
  `market_regime_history` (the recorder's readings; the vendor store's from VIX options, `backtest
  fetch-vix`), with the session's Cboe open as the declared, counted fallback, because paper moves its
  delta band the moment VIX crosses 18/25/35 and one session in five straddles one; VIX1D from Cboe's
  daily file at the open; IV rank as the tick's VIX in the prior 252 Cboe closes (`iv_rank_source =
  "vix_proxy"`); ATR from prior sessions' trails; GEX from the recorded profile. It cannot see XSP (nothing recorded), strikes
  beyond the recorder's ~20 each side, or an arm not in the registry (a past `advised:*` book among them), and refuses each. A known limit: volume
  GEX (`net_gex_vol`) is not rebuilt, so an arm with `regime_gex_block_mode: "both"` replays as
  `"oi"`. A scratch ledger is
  written under `db.scratch_writes()` (no fsync, no WAL checkpoint), which cut a tick from ~0.34 s
  to ~0.04 s; the real ledgers never take that path.
- **`... replay check --dates D1,D2 --arms ...`** validates it against paper on recorded sessions:
  entries on paper's own book as of each entry (flies' method), replay-only entry episodes, credit
  differences, and each side's worst cost on a full-day replay. No SPX arm ran a per-side stop in the
  recorder era, so the worst-cost path stands in for the plan's stops-matched check. The pass test
  was declared before any number was read; `packages/backtest`'s validation reads its summary. Each session replays on the delta it ran with
  (`delta_source_since`); `--delta-source` replays every session on one source instead, which is how
  backtest's validation compares a vendor's history with the recording.

## Arms

**Live presets (not shipped).** `/set-risk-profile <name>` applies a named preset from the machine's own
arm registry (`paths.risk_profiles_path`) to `~/.cherrypick/config/meic.json`, live on the next
iteration; it refuses while only the shipped control-only example exists. The four-tier ladder below is an
**example ladder, not shipped**: it exists only in a registry a machine has built, as **live-only**
presets, all `enabled: false` for paper:

- **conservative**: IV rank ≥30%, credit ≥15%, wide OTM buffers, latest entry 12:00. ~1–2 trades/day.
- **moderate**: IV rank ≥22%, credit ≥12%, entry from 11:00, stop 0.93. Use after 2–4 weeks on
  conservative.
- **aggressive**: moderate + delta 0.22, calls 0.30% OTM; offset by max_concurrent_ics=3,
  stop_trigger_ratio=0.90. Use after 2+ weeks at moderate with 60%+ win rate.
- **very-aggressive**: aggressive + VIX ≤30 and 5-day ATR ≤2.0%; offset by max_concurrent_ics=2,
  stop_trigger_ratio=0.85. **Deliberate short experiments only** (1-week windows).

Full rationale and progression: [risk-profiles.md](risk-profiles.md).

**Paper arms (the arm registry).** The registry is `$MEIC_RISK_CONFIG`, else the machine's own
`~/.cherrypick/config/meic.risk.json`, else the shipped control-only `config.risk.example.json`
(`paths.risk_profiles_path`). A working registry is `control` plus a few arm-scoped additions.
`control` IS the permissive
sampling substrate (study gates off, no per-side stop, `overlap_scope: "none"`, full per-side path
recording). Every row carries its era (`ic_trades.era`, from `analytics.CURRENT_ERA` via `cmd_save_trade`),
journaled in `measurement_breaks`. How arms are designed and read is in
[paper-experiments.md](paper-experiments.md).

- **`live-shadow`** carries no overrides, only `follows_live: true`: it resolves to exactly the dict
  `live_loop.run_once` trades (`paper.live_params`) and keeps doing so as the config changes;
  `test_risk_profiles.py` pins it override-free and equal to the live params. Control's result
  describes a configuration live does not run, so this arm is live's paper measurement. Other arms
  with `follows_live: true` resolve to `paper.live_params` plus their one override, so each is live
  with one thing changed; a follower whose override equals live's own value would be `live-shadow`
  under another name, and `test_risk_profiles.py` refuses it. Which followers exist is the machine
  registry's business. `live-shadow` differs from `control` on many settings (IV-rank floor, the
  negative-GEX block, OTM floors, the VIX / VIX1D-ratio / ATR pauses, per-side stops, an earlier entry
  end, `overlap_scope: shorts`, late-entry bias), so its attempts show which of those gates keeps live
  dark; gates are checked in order (`paper.evaluate_entry`), so an earlier gate masks a later one.
- **A per-arm twin** (`shadow_of: "<arm>"`) is live's paper measurement for ONE arm. `follows_live`
  resolves to whatever `live.arm` names today, so switching `live.arm` moves `live-shadow` and every
  follower with it and pools two arms' paper results under one name. A twin resolves to
  `paper.live_params` computed as if `live.arm` named its arm (`paper._live_resolution(..., arm=)`), so
  it is that arm plus the live block's own overrides (the pinned symbol, caps, widths, window) and does
  not move when `live.arm` does. The convention is the name `live-shadow-<arm>`, but code finds a twin
  by the field, never by the name (`paper.twin_for`). A plain twin carries no override and is the arm
  live would run; a twin with one override is that arm with one change. Only the arm is pinned: the live
  block still moves every twin, as it moves live. The symbol is not part of a twin's identity (the twin
  trades the live block's pinned symbol, and rows carry `symbol`), so results read by arm and symbol.
  `paper.shadow_problems` names a twin that shadows an unknown arm, a follower or another twin, also
  follows live, or shares its arm with a second plain twin, and `live_config_warnings` repeats it every
  live tick; once any twin exists it also says when `live.arm` has none. `live.arm` cannot name a twin.
  `tests/test_shadow_of.py` pins that a twin equals what live trades on its arm and does not move when
  `live.arm` changes (shown to fail by dropping the pin). Which twins exist is the machine registry's
  business; `scripts/boundary_2026_11_24.py` adds them and retires the unpinned `live-shadow`.
- **`bp-5k` / `bp-10k` / `bp-25k`** — control's gates and hold-to-expiry exits under live-account limits:
  `max_open_bp_dollars` (open ICs' (width − credit) × 100 plus the candidate's must fit, checked per
  candidate so a too-wide candidate falls to a narrower one — `paper.ic_buying_power`, over the condors
  `paper.holds_a_leg` keeps),
  `overlap_scope: sign`, entries 10:00–14:30, and spacing that **scales with the cap** (20/10/3 min),
  or the larger caps never bind and two arms become one — `test_every_bp_arm_can_reach_its_own_cap`
  pins it. They differ from control only in those five sizing keys, which a test pins.
- **New arms are arm-scoped** (`arm_added` break at first session), so no other arm's clock moves.
- **Retired arms stay in the machine's registry, `enabled: false`, with a written `_disabled_note` verdict —
  never silently deleted** (per `docs/paper-experiments.md`'s kill rule): a defined-but-forgotten arm is
  worse than a documented-and-off one. `/set-risk-profile` reads the machine's registry through
  `paths.risk_profiles_path`; **paper study streams must never be applied to live config.**

**Deriving stop policies read-side (`analytics.stop_grid`, `stop_policies.score_grid`).** The whole
`stop_trigger_ratio` curve comes from recorded rows: `*_max_cost` says whether a threshold would have
fired, `*_settle_value` what the side was worth unstopped — **recorded for stopped sides too**.
`analytics.stop_session_rollup` gives realised-vs-shadow per session (a session is one market event).

- **Censoring:** `*_max_cost` stops being observed when a side really stops, so a looser ratio scored
  against it would read "never fired" when the truth is "recording cut off".
  `stop_policies.censored_above` returns the ratio past which a stopped row says nothing; censored
  points are reported `censored` and excluded from totals. Score over an arm with
  `per_side_stop_management: false` (control), whose paths run to settlement.
- **Pricing:** a side whose real stop crossed first fills at its real stop cost; any other fired side is
  priced **at its trigger** (optimistic by the gap-through real stops pay — reported as
  `fill_over_trigger`), never at its running maximum. Every derived trade is charged the four fees the
  real book pays (open, each close, $5 per ITM strike at settlement — `stop_policies.Fees` via
  `paper.stop_fees()`). A force-closed trade is valued at its real force-close fill (`ic_spread_legs`)
  on every side the policy did not stop. Costs compare at their recorded 4-decimal precision.
- **Validate before trusting a range:** `analytics.validate_stop_derivation` re-derives every arm that
  REALLY stopped (never a hard-coded `control`, which does not stop) at each row's ratio and must
  reproduce its recorded P&L to the cent. The advisor era has no stopping arm, so use `era="ALL"`.
- **Max favourable excursion reads `None`, deliberately** — only the adverse maximum is stored and the
  cache keeps no quote history; a `0.0` would be misleadingly precise. It needs write-path
  instrumentation, not a read-side fix. **That instrumentation exists from 2026-10-13:** the gex
  recorder keeps SPX's chain quotes every ~15 s (`core.quotehistory`), covering every leg MEIC has
  traded since 09-01. The MEIC replay on it (`meic.replay`, above) prices a fired stop at the first
  recorded cost past its trigger, the gap-through `stop_policies` cannot see. Nothing before 10-13 is
  recoverable.

**A width (or any arm) comparison must be bucketed on whether the reference arm fired that session**
(`analytics.control_fired`). A stricter-gated arm can go dark on a session its looser siblings trade,
leaving no same-session baseline. Bucket on the tag; **never drop the dark sessions** — choosing the
sample to get an answer is the same error as reading a structural identity as a finding.

**Per-arm portfolio rules.**

- **`min_seconds_between_entries`** — minimum seconds between an arm's entry FILLS, applied to every
  arm; absent or 0 is off. Separate from `min_minutes_between_entries`, which binds only for arms opting
  into `stagger_entries` — which also turns `daily_ic_trade_target` into a hard cap — so an arm can take
  pacing without the throttle. Clocked on the last fill (`_profile_day_stats` reads the ledger), so an
  entry that evaluated green and did not fill never spent the slot.
- **`overlap_scope: "sign"`** — refuses a candidate leg only when it would sit OPPOSITE an open leg on
  the same contract (a pair that nets out, so the recorded risk is not the risk on); same-sign stacking
  is fine. Strictly between `all` (any strike touch) and `none`. It reads the LONG strikes, which are
  stored only inside `long_put_symbol`/`long_call_symbol`: `paper.ic_legs` derives them from
  `wing_width` in ONE place. Option type is part of leg identity (a short put and long call at one
  strike never net).
- **Adopting either on an existing arm is an experiment-design decision, not a config tidy-up.**
  `control` is the permissive sampling arm, not a copy of the live defaults;
  changing its overlap rule changes what it measures.

**`entry_attempts` records what the gates refused, and why**: one uncollapsed row per evaluated
opportunity per (arm × symbol) per tick — outcome, binding gate, regime state. `no_fill` is its own
outcome. Written best-effort with every exception swallowed, after the decision and fill are persisted,
so a failure costs a telemetry row, never a tick.

**A live row records the arm live ran.** A live `ic_trades` row's `arm` is the constant `live` (the
account). Its `live_arm` column holds the registry arm `live.arm` named (`pm-200`) when the entry was
drafted, before the order goes out, so an entry recovered from the write-ahead intent carries it too; it is
NULL when `live.arm` was unset. It is bookkeeping: a failure to read the arm records NULL and never blocks an
entry. A row from before the column has no `live_arm`; readers then fall back to the trade's filled entry
attempt (`entry_attempts.ic_order_id`, outcome `filled`). `python -m cherrypick.meic.live_arm_backfill
[--db PATH]` shows which old rows that join would fill, and `--apply` fills them (the ledger is backed up
beside itself first, only NULL rows are written, a row with no filled attempt stays NULL, a second run
changes nothing). Run it with the live loop stopped.

**A closed row with no recorded fee reads the fee schedule's.** `core.ledgers.meic_fee_fill` prices a closed row that has a gross and no `fees`, and `python -m cherrypick.core.feefill --db <ledger>` prints each one as `{fee, estimated}` (read-only). On a live row the fee is marked `est. fee` (`fee_estimated`) until `fee_reconcile --apply` writes the broker's figure; a paper fee is modeled either way. A row the schedule cannot price stays n/r. The kill criteria score only the broker's figures. Readers date a condor's session by `trade_date`, falling back to the exit day, so a settlement written after midnight counts in the session it traded.

**Paper portfolio model**: one portfolio per **(arm × symbol)**, each with its own
`max_concurrent_ics` and daily budget (a shared budget starved whichever symbol ran last — IWM once
went 1,313 iterations without a fill). `daily_ic_trade_target` is soft: past it the credit floor scales
by `over_target_credit_multiple`. Ladder thresholds are derived per arm from its own `min_iv_rank` /
credit floor (`low_iv_credit_floor_iv_rank_offset`, `low_iv_credit_relief_multiple`,
`late_entry_bias_iv_rank_offset`) — a shared absolute flattens the ladder. Invariants any change must
preserve: [risk-profiles.md](risk-profiles.md#design-rationale).

## Config Options

| Option | Current Value | What it controls |
|---|---|---|
| `symbols` | `["SPX"]` | Underlyings traded concurrently; each gets its own option window and GEX profile (no separate `gex_symbol`). `symbol` is a deprecated alias when `symbols` is absent. **SPX alone, for fee drag:** settlement and commission fees are near-constant in dollars while credit scales with the underlying — the bar any symbol added back must clear. |
| `delta_target` | `0.18` | Fallback target delta only if VIX is unavailable; kept below the 0.19 late/open-volatile ceilings |
| `delta_target_vix_low` / `_vix_elevated` / `_vix_high` / `_vix_crisis` | `0.16` / `0.14` / `0.12` / `0.10` | Target delta by VIX band `≤18` / `≤25` / `≤35` / `>35`. A documented convention, not backtested for this strategy |
| `vix_band_low_max` / `_elevated_max` / `_high_max` | `18` / `25` / `35` | VIX band boundaries. Unset, a band's top is core's `volindex.MEIC_BANDS` |
| `delta_source` / `delta_source_since` | `"stream"` / unset | Which delta picks the short strikes (and the call-delta ceiling): `"stream"`, the data feed's (it lags its quotes by about a minute), or `"computed"`, `core.chaindelta` from the chain's own mids at that instant. Loop-level, read from the top level by the paper loop and through the merged params by live, so every arm's menu shares one source. `delta_source_since` is the declared boundary: a validation replay uses `"stream"` for sessions before it, so it reproduces what they did, while a history run evaluates the rule as configured now. |
| `max_wing_width` | `10` | Upper bound (points); the agent picks the width per entry |
| `wing_widths_by_symbol` | per-symbol lists | Candidate widths per instrument, scanned widest-first (10 points is ~0.13% of SPX but ~3.4% of IWM). `DEFAULT` covers unlisted symbols |
| `wing_selection_by_symbol` | `SPY`/`XSP`/`IWM` `narrowest`, `DEFAULT` `widest` | How to pick among clearing wing widths, per symbol: `widest`, `narrowest` or `fixed`. Outranks the arm-wide `wing_selection` for that symbol |
| `stabilization_bars` | `2` | Completed 5-minute bars the stabilization gate reads, `2` or `3`, when `stabilization_entry` is on |
| `equalize_credit` | `false` | Opt-in (per arm): also build put-wing/call-wing width-pair candidates and enter the most credit-balanced one that clears every gate, instead of widest-first. Hidden from every arm without the key, so existing books are untouched. `wing_width` records the wider wing; `put_wing`/`call_wing` on the row hold each side's own |
| `quantity` | `1` | Contracts per IC |
| `daily_ic_trade_target` | `200` | Guidance, never a cap — a never-binding backstop under independent sampling. `0` disables IC entries (ORB-only) |
| `overlap_scope` | `"shorts"` | Check against this arm's open positions on the same symbol: `"all"` (any shared strike), `"shorts"` (exact repeat of the short pair), `"none"`, `"sign"` (see above). Default `"all"`. **Live sees only the arm `live.arm` names** (none: the top level); no other arm's value reaches it |
| `entry_window_start` | `10:00` | Earliest entry (ET); skips the volatile first 30 min |
| `entry_window_end` | `14:30` | Latest new IC entry (ET) — gamma risk after |
| `force_close_time` | `15:45` | Backstop force-close (ET) for non-cash-settled symbols, after `physical_settlement_force_close_time`; cash-settled positions are left to expire |
| `max_credit` | `null` | Credit ceiling; `null` = agent decides |
| `separate_spread_entry` | `false` | `false` = 4-leg combo; `true` = two 2-leg spreads; `"auto"` = agent chooses |
| `entry_price_strategy` | `auto` | `mid` / `natural_bid` / `ioc_step` / `day_improve` / `auto` (picks by session/spread width/IV rank). Read only by the agent-driven live path |
| `mid_improve_wait_seconds` | `45` | Wait for a mid Day limit before falling back to natural bid |
| `mid_spread_gate` | `0.10` | Skip mid if average per-leg spread exceeds this |
| `ioc_step_increments` | `[0.02, 0.01]` | IOC price-improvement steps above natural bid |
| `ioc_step_wait_seconds` | `10` | Wait per IOC attempt |
| `day_improve_amount` | `0.03` | Amount above natural bid for a Day limit |
| `day_improve_wait_seconds` | `60` | Wait before cancelling the Day improve order |
| `stop_type` | `spread` | Software stop only (tastytrade auto-cancels exchange multi-leg stops) |
| `stop_trigger_ratio` | `0.95` | Per-side stop fires when that side's cost reaches this fraction of `net_credit` |
| `stop_blowout_multiple` | `3` (in code) | A side's stop is held for one tick when one of its legs' spread is at least this many times its spread on the last priced tick (within 90 s) and wider by at least a tenth of `net_credit`; never two ticks running. `null` or `0` turns it off. Hand-edit only |
| `stop_limit_ratio` | `1.02` | Cushion on the marketable closing debit, `(short_ask − long_bid) × ratio`, so the Day limit stays marketable if the quote ticks against you |
| `per_side_stop_management` | `true` | Independent call/put stops. The trigger basis is always the whole IC's `net_credit` (the published MEIC convention, `docs/strategy.md`) — fixed in code. **`per_side_stop_trigger` does not exist and was never read — do not reintroduce it**; the per-side-own-credit question is the derived `stop-2.0-side` policy ([docs/paper-experiments.md](paper-experiments.md)) |
| `max_stop_adjustments_per_ic` | `3` | Max stop tightenings per IC |
| `cash_settled_symbols` | `[SPX, XSP, NDX, RUT]` | Decides the **end-of-day path**: listed symbols are **left to expire** and cash-settled at `expiration_settlement_time` (OTM short keeps full credit; ITM settles at intrinsic capped at width); unlisted (QQQ/IWM/equities) are **force-closed** by `physical_settlement_force_close_time`. Also drives the missed-force-close escalation (Step 2) and paper's assignment/pin friction. Per-side stops and event force-closes apply to every symbol. Never list physically settled ETFs |
| `expiration_settlement_time` | `16:00` | Cash settlement time (ET). Paper settles at the close; live settles only on the official print (`core.settlement.official_index_close`), leaving the IC open until one is posted, and a missed session is settled by `live_loop --settle-overdue` (the hourly `settle-overdue-live` job) |
| `physical_settlement_force_close_time` | `15:30` | Force-close (ET) for non-cash-settled symbols (backstop `force_close_time`) |
| `physical_settlement_exit_friction` | `0.05` | **Paper only.** Per-spread friction added when force-closing a physically settled position |
| `pin_risk_threshold_pct` | `0.002` | **Paper only.** A short within 0.2% of spot at force-close is "pinned" |
| `pin_risk_penalty_pct_of_width` | `0.25` | **Paper only.** Extra cost (fraction of width) on a pinned physically settled short |
| `loop_interval_minutes` | `5` | Default cadence (overridden by self-pacing) |
| _(no profit target)_ | — | **MEIC has no profit-target close.** An IC exits only by per-side stop, time/event force-close, or cash settlement. Do not add a `profit_target_pct` (ORB keeps its own `orb_profit_target_pct`) |
| `min_credit_pct_of_width` | `0.15` | Credit floor as a fraction of width (2-wide ≥ $0.30) |
| `low_iv_credit_floor_iv_rank_max` | `0.35` | Legacy absolute low-IV relief threshold, honoured only if an arm sets it (see Credit floor) |
| `low_iv_min_credit_pct_of_width` | `0.1` | Legacy absolute relaxed floor, honoured only if set explicitly; default relief is relative |
| `fee_estimate_lookback_trades` | `20` | Recent closed trades per symbol for `db get_fee_estimate` |
| `fee_estimate_min_sample_size` | `5` | Minimum sample before trusting the DB average; else the computed fallback |
| _(fee fallback — computed)_ | via `get_fee_estimate` | `fallback_per_contract` (SPX 6.89, XSP/DEFAULT 4.49, NDX 5.49, RUT 5.21) from `cherrypick.core.fees.ic_open_fee`: open-only commission ($1.00/contract, $10/leg cap) + clearing $0.10 + ORF $0.02 + FINRA TAF on sells + the per-symbol index exchange fee (SPX $0.60, XSP $0, NDX $0.25, RUT $0.18); non-index symbols use the equity/ETF schedule. Extend `INDEX_EXCHANGE_FEE_PER_CONTRACT` to add one |
| `max_concurrent_ics` | `99` | Max simultaneously open ICs; structurally never binds under independent sampling (kept for a deliberate lower-cap experiment) |
| `min_iv_rank` | `0.30` | IV rank floor |
| `max_call_delta_entry` | `0.20` | Hard ceiling on actual short call delta at entry |
| `max_call_delta_entry_open_volatile` | `0.19` | Ceiling in open_volatile sessions |
| `max_call_delta_entry_late` | `0.19` | Ceiling in late sessions |
| `min_call_otm_pct` | `0.0035` | Short call minimum OTM distance, fraction of spot |
| `min_put_otm_pct` | `0.003` | Short put minimum OTM distance, fraction of spot |
| `pre_submit_requote_threshold` | `0.03` | Abort live submit if `ic_natural_bid` dropped more than this since the dry run |
| _(market-calendar dates)_ | via `get_calendar` | Holidays, FOMC and quarterly/triple-witching dates are computed by `cherrypick.core.calendar`, never hand-kept lists; the thresholds below stay config |
| `quarterly_expiry_skip_open_volatile` | `true` | No entries in open_volatile on quarterly expiry |
| `quarterly_expiry_min_call_otm_pct` | `0.0067` | Call OTM floor on quarterly expiry (overrides `min_call_otm_pct`) |
| `quarterly_expiry_max_intraday_range_pct` | `0.005` | Halt entries on quarterly expiry once intraday range exceeds 0.5% of spot |
| `fomc_blackout_start` | `13:30` | No new entries at/after this on FOMC days; close open positions before it |
| `fomc_blackout_end` | `14:30` | Entries may resume after this if IV rank ≥ `fomc_post_blackout_min_iv_rank` (0.40) and range ≤ `fomc_post_blackout_max_intraday_range_pct` (0.005) |
| `regime_vix_pause_threshold` | `25` | Pause IC entries above this VIX |
| `regime_atr_lookback_days` | `5` | Days in each symbol's own ATR |
| `regime_atr_pause_threshold_pct` | `0.015` | Pause IC entries when 5-day ATR exceeds 1.5% of spot (ORB stays eligible). Percentage thresholds scale across price levels; fixed-point ones mis-fired |
| `regime_gex_block_mode` | _(unset: `"oi"`)_ | With `regime_gex_block_negative`: `"oi"` blocks on open-interest GEX alone; `"both"` blocks only when volume GEX (`net_gex_vol`) is negative too, falling back to the OI rule when no volume reading exists (2026-10-15) |
| `orb_enabled` | `true` | ORB debit spread alongside IC entries |
| `orb_range_minutes` | `5` | Opening range 9:30–9:35 |
| `orb_breakout_threshold_pct` | `0.005` | Break beyond the range needed to enter (0.5% of spot) |
| `orb_wing_width_by_symbol` | per-symbol values | ORB width per instrument; `DEFAULT` for unlisted |
| `orb_entry_window_end` | `12:00` | No new ORB entries after this |
| `orb_profit_target_pct` | `1.00` | Close ORB at 100% profit on debit |
| `orb_stop_loss_pct` | `0.50` | Close ORB at 50% loss on debit |
| `orb_close_time` | `15:30` | Force-close ORB positions |
| `late_entry_bias_enabled` | `true` | Prefer post-noon IC entries when IV rank is borderline |
| `late_entry_bias_iv_rank_max` | `0.45` | Bias applies at IV rank ≤ this |
| `late_entry_bias_start_time` | `12:00` | No IC entries before this when the bias applies |
| `slippage_frac_of_spread` | `0.125` | Paper fills are priced at mid less this fraction of the leg spreads, on entry and every priced exit (a live row's entry slippage is measured instead; see above) |
| `slippage_frac_of_spread_by_symbol` | unset | Per-symbol fractions, e.g. `{"NDX": 0.08}`; outranks the flat key for that symbol. Unset, a symbol takes the flat key; without that, core's per-symbol entry, then core's 0.125 (`fees.slippage_frac`) |
| `live` | see the example | Live-only: `dry_run` (true, the shipped value and what a missing key means, preflights every new entry and sends none; only a literal false sends; a held book is managed either way; guarded, hand-edited), the pinned `symbol`, the `gate0_confirmed` attestation, `arm`, the narrowing overrides, `max_structures_per_day`, `daily_loss_halt_dollars`, `disarm_time`, `use_order_alert_daemon`, `on_halt.resting_entries` (`keep`, also what a missing key means, or `cancel`: what the halt does to a resting entry; guarded) — see the live block above |

## Broker auth and the live loop

The full text behind the condensed rules in CLAUDE.md. The rules there are the same; this adds the mechanics.

- **OAuth2** via the official [`tastytrade`](https://github.com/tastyware/tastytrade) SDK (session tokens
  auto-refresh; refresh tokens are long-lived). **Credentials live in the OS keyring only** — never
  files, env vars or logs.
- All broker operations are `python -m cherrypick.meic.tt <command>`, JSON to stdout. Secrets: `tt
  secrets_set` / `tt secrets_status`.
- **`enable_live_trading: true` in `config.json` is the master switch.** There is no environment
  fallback: an env var is outside the orchestrator's guarded config table and carries no attestation.
- **`live.dry_run` ships true and gates new entries only.** `live_dry_run(config)` is true unless the key
  is the literal `false`, so a missing, null or mistyped value is a dry run. An armed tick then builds and
  preflights each entry (`broker.place(spec, live=False)`) and sends none, with the live ledger untouched;
  fill confirmation, resting stops, stops, force-closes and settlement of a held book run live regardless,
  since a close must always get through. A further login reads its own entry's key. `--status` reports
  `dry_run` and `arm_ready` warns while it is true. The key is in `configedit.GUARDED`.
- **The live loop is armed one day at a time (the flies/bwb posture).** `/live-meic-start`
  writes the arm record (`--install-task`, the agent path that prompts for nothing because the
  slash command already asked; a person arms with `--arm --confirm YES`, which prints `DISCLAIMER.md`
  and refuses on any other word; `--disarm` (alias `--uninstall-task`) disarms now; all in
  `cherrypick.core.live`), and each `--live` tick deletes
  it once stale or past `live.disarm_time`, before any broker read. **The arm gates new ICs only.** Unarmed, a tick whose book holds nothing today ends there without a broker call;
  one that holds an IC or a pending entry runs management only (fill confirmation, resting stops,
  stops, force-close, settlement), with entries blocked as `not_armed`. The supervisor therefore
  runs `meic-live` every trading day from the open to the disarm cutoff, armed or not. Unarmed
  with a live gate unmet (the master switch off), the tick touches nothing and says `unmanaged`;
  the watchdog's `live_unmanaged` is the CRITICAL. `--status` is the arming
  command's and the watchdog's read (no broker). Its `arm_ready` (`arm_verdict`) is the
  one answer to "may live arm": `blockers` are the arming command's stop-here states (an unmet
  gate, orphans, a held submission, an overdue session, an unreadable ledger, no supervisor, kill
  criteria blocked, read with `killcriteria.peek` so a readout never latches, and the halt flag:
  arming never clears a halt) and `warnings` what
  a YES may pass (a tripped or unset breaker, positions held). `--install-task` and
  `--arm` refuse while a blocker stands, and `core.live.arm` refuses a halted arm on its own. `live.max_structures_per_day` (default 1) caps new
  ICs a session (`null` lifts the count cap, so buying power alone sizes); a one-tick lock keeps a
  slow tick from overlapping the next. `live.daily_loss_halt_dollars` and the halt flag block NEW ICs
  only: fills are still confirmed and open ICs still stopped and force-closed. The flag is read again
  before an entry goes to the broker; one raised during the broker's own preflight can still miss it. The breaker sums
  today's `ic_trades.pnl`, which is gross (before fees), so it trips on gross, not net.
  `live.kill` is the arm's frozen kill criteria, read over the live ledger's net
  through `core.killcriteria.gate`: reduced halves the order's quantity (at least one), blocked
  refuses new ICs and latches (`state/kill/meic.json`, a watchdog CRITICAL) until a person clears it;
  missing or malformed criteria refuse. A closed live IC since the criteria's `written` date with
  **no net** (`pnl` or `fees` NULL), or a net that stands on the fee schedule's estimate (`fee_estimated`), also refuses new ICs: the verdict
  reads only the broker's figures and skips such a row, so its loss would pass the drawdown and streak
  check. The refusal names the ICs, does not latch (recording their `pnl` and the broker's `fees` is the fix) and,
  like every kill verdict, never holds back a fill confirmation, stop or force-close; earnings
  refuses on the same rows. Derived from the arm's replay with
  `python -m cherrypick.core.killcriteria derive --db <run dir> --schema meic_ic --arm <arm>`.
  `live.use_order_alert_daemon` makes the supervisor keep `cherrypick.meic.alert_daemon` up until
  `disarm_time`; it records order alerts in `live_alerts.db` and starts a tick when an order the
  ledger knows stops working, so a fill is confirmed in seconds rather than at the next minute.
- **Live settles on the official print only.** A held side settles at
  `core.settlement.official_index_close` (the posted close, else Yahoo/Barchart); until one is posted
  the IC stays open and the next tick asks again. A past session left open is settled at that day's
  close by `live_loop --settle-overdue` (the hourly `settle-overdue-live` job), or by hand with
  `--settle --date --price`. **Either asks the broker first** (a close that filled unseen would
  otherwise be read as cancelled and its side settled at expiry) when the session has an
  order in doubt (a pending entry or close, a resting stop last seen working): the tick's own
  `_poll_resting_stops` and `_confirm_fills`, through `_SettleBroker`, which reads statuses and
  refuses to place, replace or cancel. A fill is booked at the broker's legs and a dead order
  cleared; anything unresolved, or no broker to ask, leaves the session open (`left`).
- **The orphan sweep is suite-wide.** flies, bwb and MEIC trade SPX in one account, so each loop
  publishes its ledger's order ids (`core.execution.publish_known_orders`) and counts the others' as
  known; an order none of them records blocks new entries, and a sweep that cannot look does too.
  An entry with a leg opposite one another live loop holds is refused (`core.livepositions`).
- **Twenty-three guard mutants cover the live path.** The master switch, readiness, the arm record, the
  halt, the daily-loss breaker, the kill criteria, the orphan sweep, the per-day cap, the dry-run
  default, the manual door's refusal of an open and its pass for a close, `execute_trade`'s refusal of
  the smoke's `--deploy_limit_pct` with `--live`, the designated account, the
  quarter-end refusal, the manual door's size cap, the one-contract limit, the account restriction and
  PDT blockers, the resting stops (placed, polled, cancelled before the loop's own close, the cancel
  confirmed) and the manage-only tick on a failed snapshot (it manages, and a leg it cannot price fails
  the tick) each have a `meic-*` mutant in `scripts/guard_mutants_plugin.py`, run by the `guards` CI
  job when meic changes and by the pre-bell `guard-mutants` job when the checkout changed. A new live
  guard adds its own in the same PR; an orchestrator test fails a live-capable package with none. A
  mutant on an attribute a test or an autouse fixture also stubs is masked, so the quarter-end and
  manual-door tests opt out of conftest's pins (`real_quarter_end`, `real_manual_gate`).
  `test_a_halt_blocks_new_ics_and_still_force_closes_an_open_one` is the structural check of
  `run_once`'s call order, which no attribute swap can break.
- **Every live submit goes through `cherrypick.core.execution.Broker` (`make_broker`)**, which re-checks
  `readiness` on every submit and applies the deploy governor. `adjust_order` goes through
  `cherrypick.core.broker.replace_order` (same preflight and governor as `execute_trade`), and refuses a live replacement that opens a position or names no legs
  while the halt flag is up; a core test
  scans every package for a `dry_run=False` outside the seam.
- **`tt`'s order commands act on the designated account or refuse.** `execute_trade` (dry run
  included), `adjust_order` and `close_position` resolve through `_trading_account`: no designation
  (unset or unreadable) is `AccountNotDesignated`, never the login's first account, and an explicit
  `--account_number` must be the designated one. Read-only commands keep `resolve_account`'s fallback.
- **`tt --login NAME` reads an extra broker login, and only reads.** The account reads in
  `LOGIN_READ_VERBS` run on that login's own keyring store (`cherrypick.core.auth.logins`, no
  fallback to this module's service or the shared one); every other verb, orders and market data
  included, refuses before any broker call (`reason: login_read_only`). An extra login has no
  designated account. No flag, or `--login main`, is the main login as before.
- **A paper pair's tick** (`paper_pair.tick`, job `meic-live.alpaca.paper`) runs, in order: each other
  stage whose ledger holds anything, entries blocked; then the stage in force. Each pass first settles
  past sessions at their own official close, asking Alpaca how an old pending entry ended. A stage
  opens nothing while another holds anything (`trial_not_flat`), nor `on` before `start_date`.
  - **Cancels are confirmed.** `AlpacaBroker.cancel` answers ok only once the order is over and unfilled;
    Alpaca's own answer means only that the request was taken.
  - **Fees** (`paper_pair.record_fees`) come from `core.alpaca.fees`, with the suite config's
    `broker.alpaca_fees` laid over it, on each order's own fills. Alpaca rounds a day's sums, so a day's
    condors are charged in entry order and add up to the day's total. `settlement_fees` is NULL: Alpaca
    publishes no charge at expiry. `ic_trades.fees_source` is NULL on every other ledger.
  - **`--check`** judges the stage's latest session from its ledger and `ticks.jsonl`, one line a tick,
    which also holds what Alpaca listed. Exit 0 with `pass` and named `fails`: `no_session`, `window_not_over`,
    `window_not_covered`, `tick_failed`, `account_unread`, `unrecorded_order`, `partial_fill`, `critical`;
    in `dry_run` also `not_translated`, `order_sent`; otherwise `rejected`, `no_entry`, `no_fill`,
    `credit_not_shown`, `no_fee`, `positions_differ`, `orphaned_order`, `still_held`, `before_start_date`.
  - `account_deploy_limit_pct` is not applied (Alpaca has no preflight); `max_open_bp_dollars` caps it.
- **An entry is written ahead of its order.** The row it will need goes into
  `entry_intents.json` beside the live ledger under a minted `meic-<uuid>`, sent as the order's
  `external_identifier`; an intent that cannot be written sends no order. The saved row clears it.
  A leftover intent (the process died between submit and save, or the submit was uncertain) is
  resolved first thing in the next live tick against one read of today's orders: found, its row
  is saved pending; absent, it is dropped; unreadable, or from a past session, it blocks entries.
  It also keeps an unarmed tick running (`holds_today`) and blocks arming (`entry_intents`).
- **The live loop records fills only on broker confirmation.** An entry is saved `status='pending'`;
  `_confirm_fills` at the top of each tick flips it to `open` at the ACTUAL net credit
  (`fill_confirmed_at`), or to `cancelled` with zero P&L if it dies unfilled (freeing its slot).
  `put_credit`/`call_credit` follow the fill (`entry_fill_credits`): each side from the
  broker's per-leg fills when all four legs are reported and sum to no less than the limit, else the
  booked fill split in the quote-time modelled ratio; `side_credit_source` says which. Stop and
  expiry P&L are charged per side, so the sides add up to the row's net. A
  pending row holds its slot but is not managed for exits. A close stashes its decision on the row
  (`pending_exit_json`, `{side}_stop_fill_status='pending'`), and the shared exit accounting
  (`paper._apply_exit_decision`) runs only on confirmation, at the actual price: the side's two leg
  fills when both are reported on the expected action and the debit is within the limit, else the
  booked price (`exit_fill_price`; `{side}_exit_fill_source` says which). A close still working
  next tick is cancelled and re-priced under the same stop rule off fresh quotes, and a stop held on
  a blown-out quote sends no close that tick (`stop_blowout_multiple`, the paper rule); one that dies clears
  its marker and the side is re-evaluated (nothing is reopened). An unfilled end-of-day close on a
  cash-settled side is cancelled at settlement and falls through to expiry. Resubmit-not-escalate,
  re-price-every-tick and settle-not-chase keep live's rule byte-identical to paper's, so the paper↔live
  gap is the measurement.
- **A failed entry snapshot never skips management.** A feed outage must not leave a stop unmanaged:
  a side left alone through an outage can be stopped late and far past its trigger. The full snapshot is
  the entry menu. When it fails (no spot, no chain) and the live ledger holds an IC, `_tick` builds a
  manage-only snapshot from the held legs alone (`_manage_snapshot`): the stream cache within 10 s,
  else one broker REST read (`core.broker.rest_quotes`, no DXLink). Entries are blocked
  (`manage_only (...)`) and fill confirmation, stops and force-close run as usual. A held leg neither
  source prices fails the tick (exit 1, `held legs unpriced`) and is never priced off an older quote.
  Every failed tick writes its reason to `meic_live.log` and stderr (`_fail`), and a placed entry
  whose row will not save raises the suite halt flag.
- **What the loop tells a person.** `--status` names each of today's held ICs in words
  (`open_ics`, `describe_ic`: id, strikes, sides still held, credit, stop), and the watchdog's live
  findings quote them. Every `CRITICAL` line a tick logs (and `_quiet`'s, and an unpriced-legs exit)
  is appended to `live_criticals.jsonl` beside the ledger; `--status` carries today's
  (`criticals_today`) and the watchdog's `meic.live_critical` announces each once. The module
  still never talks to a notification channel.
- **Resting stops (`live.resting_stop`, off by default).** Once an entry's fill is
  confirmed, each held side gets a Day stop-limit at the broker (`live_orders.resting_stop_spec`):
  trigger = the row's stop ratio x the whole net credit, limit `limit_offset_frac` of it above,
  capped at the wing. Each tick polls them first (`_poll_resting_stops`): a fill becomes the side's
  close and `_confirm_fills` books it at the broker's legs; a dead one is re-placed after management
  (`_place_resting_stops`). The loop's own stop stays the backup and chaser. Before it closes,
  force-closes or settles a side it cancels that side's resting stop and needs the cancel confirmed
  (`_clear_resting_stop`); a refused cancel means nothing is sent and settlement waits a tick, so a
  side never has two closes. Their ids are in `_ORDER_ID_COLUMNS`, so the orphan sweep knows them.
  The broker triggers off the spread's NBBO ask, above the loop's mid-plus-haircut, so switching it
  on is a measurement boundary against live-shadow. The replay models it per arm with `stop_resting`
  (`paper._resting_stop_fill`: the ask trigger, filled at the tick's ask or, with
  `stop_resting_fill: "trigger"`, at the trigger); an arm without it is priced as before.
- **Order legs are OCC; ledger legs are streamer symbols.** `live_orders.order_symbol` converts at the
  order boundary (`core.streamcache.streamer_to_occ_symbol`) and refuses a symbol with no OCC form;
  the test `FakeBroker` rejects any non-OCC leg. The agent path's `tt execute_trade` and
  `adjust_order` run every leg through the same function before anything reaches the broker
  (`reason: leg_symbol_not_orderable` on a refusal). A live row records the quantity its order carried
  (`synthetic_entry_fill(quantity=)`), and the exit accounting scales P&L, close fees and slippage
  by the row's quantity -- a no-op on paper, where every row is quantity 1. **Live entries are one
  contract (`MAX_LIVE_QUANTITY`)** until partial fills are modelled: no order path reads
  a filled quantity, so a close cancelled after a partial fill would be re-sent at full size. A
  larger configured quantity refuses entries (`quantity_over_1`) and blocks arming; what is held
  is still managed.
- **Each loop declares its own open legs to the streamer.** `stream_request.py` writes `meic.json` from
  the paper loop and `meic-live.json` from the live loop's preamble (`register_live`, best-effort,
  dry-run included), each with the open-IC leg query against that loop's OWN ledger. Leg columns hold
  DXLink streamer symbols, subscribed verbatim.
- `get_quote`, `get_option_chain` and `get_strategies` read the shared stream cache
  (`~/.cherrypick/data/marketdata/stream_cache.db`) first when data is < 10s old, before opening a
  DXLink connection; run the streamer during active trading.
