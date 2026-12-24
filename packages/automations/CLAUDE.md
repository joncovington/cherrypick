# cherrypick-automations

⚠️ **EXPERIMENTAL.** A rules engine for short-dated option arms, declared as research item 75 (eight SPX
and GLD arms from a third-party portfolio, read over all history in one pass). **Paper-only,
credential-free, no live path** (posture: root file). The package is the engine and its paper loop: a
position is a ledger row (`~/.cherrypick/data/automations/paper_trades.db`), never an order. Off by default.

**One name.** The package, its config file, data folder, suite config block, ledger tables
(`automations_*`) and trade schema (`automations_trade`) are all `automations`; nothing reads the
module's old name, `ensemble`. A home from before the rename is moved by the upgrade's migration
(`v0.14.0-01-automations-rename`); `db.connect` refuses a ledger that still has `ensemble_` tables
(`PreRenameLedger`), so new code never writes beside an unmigrated one. The finished research scripts
keep their file names (`ensemble_item75.py`, `ensemble_bars_item85.py`): they are declared studies.

## What it is

An **arm** is configuration (`arms.py`): the underlying, the expiry rule, the legs and how each strike is
placed, the entry trigger, the weekdays, the event skips, the filter gates, the exits and the size. A new
arm is a new entry (or a machine override read by `arms.load_arms`); an unknown key is refused with its
path. A new kind of filter is one function in `gates.REGISTRY`, a new strike rule one branch in
`strikes.pick`.

The rest of this section is in [docs/reference.md](docs/reference.md): groups, enrollment, the recording request and nightly replay, the Builder (form, legs, named expiries, strategy selector, entry presets, words), backtest references, entries and the pre-flight, the sessions views, retirement, group budgets and switching on, the config and Builder checks, sizing and limits, the rule that safeguards are stated and never defaulted, gates through `core.entrychecks`, triggers, signals and exits, the driver and the three kinds of history. Read the entry for a topic before changing it.


## The rules and their resolutions

The arms are item 75's in our own words; the declaration is the authority. Where the source's text left a
reading open, the engine fixes one and says so here, because each is a measurement choice:

- **Standard-deviation move** is the move from the previous close over one day's sigma, taken from the
  previous close's VIX (`indicators.daily_sigma`).
- **GEX ratio** is `(call + put) / min(call, |put|)` over the window of strikes (`gates` docstring); the
  source does not define it.
- **Intraday RSI(14) and Stoch(14,3,3)** read completed five-minute bars of the spot trail. The slow
  stochastic's smoothed %K is the line compared with a level.
- **Gap** is the open against the previous close; **change** is spot against the previous close; **open
  change** is spot against today's open (the first spot at or after 09:30 on a replay, as paper takes it).
- **A source read bars back** (`ago: n`) counts from the last bar the trigger reads: on completed daily
  bars yesterday's, so `ago: 1` is the day before; on a developing bar today's, so `ago: 1` is
  yesterday's completed bar and never the spot now.
- **Today's developing daily bar on end-of-day chains** takes the session's own high and low from its
  daily bar (`Snapshot.day_range`), since that source keeps no trail; the bar is then the day's whole
  bar at the 15:59 tick.
- **Opening range width** is the high less the low of the session's first `minutes`, in percent of the
  low (the width `core.signals`' consolidation break measures), read from the spot trail up to the
  snapshot's minute. It fails until the range is done.
- **IV gates** read the underlying's Cboe vol index (`core.volindex`: VIX for SPX, GVZ for GLD), its close
  before the session, as the signal study's expected move does: `vol_index_rank` and
  `vol_index_percentile` against its `lookback` closes before that (252 by default), `vol_index_minus_rv`
  against the underlying's realized vol over `n` returns. An underlying with no index, or a history
  shorter than the lookback, fails the gate. Core's `iv_rank` conditions rank a chain's live ATM IV
  against a history of the same reading, which no module keeps yet.
- **Reward/risk** is maximum profit over maximum loss at the structure's mid; **bid/ask** is the whole
  structure's width (the sum of the legs' spreads).
- **"Up to $X"** sizes to the largest whole count whose maximum loss at the mid fits, never fewer than one
  (`size.minimum`); a fixed count is taken as stated. "X% of the allocation" is the same with the budget
  at X% of it.
- **A strike "$0.01 above the previous close"** is the listed strike nearest that price. "Or lower" is the
  highest strike at or below. A target that is not listed is no trade, except where the rule says nearest.
- **Match modes.** Every strike rule that aims at a price or an option value says how it meets the listed
  strikes (`match`: exact, nearest, above, below; `strikes` docstring). The rules that predate it keep
  their defaults; a newer rule must state one. The GEX picks and `same_as` place the strike itself.
- **Expected move and standard deviation** come from the at-the-money straddle's mid on the arm's expiry,
  one standard deviation being that straddle over sqrt(2/pi). They need quotes only, no model greeks,
  so they read alike on every source.
- **The entry's level** is the spot at the minute the entry fired (the breakout minute, the trigger's
  firing, a time entry's tick), from the trail; a daily trigger has no such minute and is refused.
- **"Exactly N market days"** is the next N trading days; **~20 days** is the listed expiry within three
  calendar days of the target, the nearest first. **At least N** is the nearest listed expiry N or more
  calendar days out; **between N and M** the nearest in that window (or the farthest, `prefer: last`).
- **The weekly cycle** (`{"kind": "weekly", "days": N}`, `weekly.py`) is item 57's: the week's expiry (its
  Friday, or Thursday when the Friday is a holiday), never a standard monthly nor a weekly whose trade
  shares a session with a monthly's, entered on the first session on or after the expiry less N days. A
  session that enters no cycle is not due: `engine.decide` refuses it `off_cycle` (the trigger's step, so
  `entries.by_rule` counts it as the automation's own rule), and the stream request and the day's register
  leave it out (`engine.on_cycle`). Weeklyput's `clock` holds the same rule; the two agree on every session
  since 2016-03.
- **A bracketed delta** (`"bracketed": true` on a `delta` strike rule) places no leg unless a quoted option
  of that right sits at or below the target delta and another at or above it, so a stream window that
  stops short of the target refuses (`strike:<leg>`) rather than take its edge. The delta is the stream
  cache's greeks, not item 57's Black delta on the parity forward.
- **Opening-range entry** evaluates once, at the first minute after the range whose spot is above its high
  (`single_shot`), as the bot's tree tags the breakout and does not look again.
- **Touch exits** read the spot against the entry spot: a negative `pct` or `points` is a fall.
- **A holding period** (`hold_sessions: n`) counts trading sessions after the entry session on
  `core.calendar` (a half day is a session, and the close falls in its own last five minutes), not the
  sessions a store or the ledger happens to hold, and closes in the last five minutes of the nth.
- **Event labels** with a calendar rule are computed (`events.py`); the rest are data. A date a label has
  no data for passes its gate and is recorded `unknown`, never read as quiet.
- **Sold legs need a bid.** A structure whose sold leg has none is `unpriced` and skipped, as everywhere
  in the suite (`core.legbars`).
- **A mid the structure cannot be worth is no price.** A structure's value lies within its payoff at
  expiry (`pricing.value_bounds`: 0 to the width on a $10 fly, within half a cent). An entry priced
  outside it reads `unrealistic_price`; an open position's mark outside it is no reading, so no exit
  fires on it and the trailing stop's best holds; a close outside it is held and tried again on the
  next tick, settling at expiry if none comes.
- **A far wing beyond the recorded band is a range, not a gap.** A store holds a band of strikes
  around the spot, so on a day the market runs an open position's far wing can leave it
  (`engine._beyond_band`: a leg with no quote further out than the farthest strike held on its side).
  Such a leg is worth from 0 to that farthest strike's ask. `manage` reads the position at both ends
  and an exit is due only when it is due on both (the trailing stop's best moves on the lower); the
  close fills at the costly end, a sold far leg bought back at the cap and a bought one sold for 0,
  and the trade carries `bounded`: its close is modeled, not read. A leg missing inside the band is
  still no reading.

## Money

`pricing.py`, following `docs/conventions/money-layout.md`: gross is mid to mid (or mid to the settlement
intrinsic), fees (`core.fees`), settlement and slippage are separate columns, and net is reported at three
fills: **verdict** (the suite's slippage model, `fees.slippage_dollars`), **stress** (halfway from mid to the
natural fill) and **mid** (context). A fill is the order placed, so a close buys back what was sold.
Per-share prices are signed so a credit is `+`.

## Dependencies

`cherrypick-core` only, its indicators (`core.indicators`) and entry checks (`core.entrychecks`) included. No
broker, no network, no streamer: the loop reads the stream cache and never writes it.

## The paper loop

`python -m cherrypick.automations.paper_loop --once` (the orchestrator ticks it every 60 s while
`modules.automations.enabled`). It takes any arm `arms.load_arms` returns: nothing in the loop is written for
an arm, only for what an arm reads (`feed.reads`).

- **Config** (`config.example.json`, copied to `~/.cherrypick/config/automations.json`): `automations` (its old
  name `arms` resolves) laid over the shipped arms (a new name is a new arm), `groups` (each group's switch), `symbols` (the OCC root and the stream window per underlying),
  `defaults` (quote and spot age, mark interval, stream lead, trail grace), `events.path`. A misspelt arm
  key stops the loop with its path. A resident loop reads the file at start; the orchestrator's `--once`
  reads it each tick.
- **Snapshot** (`feed.py`, `provider.py`): quote rows, spot, daily bars and the posted close come from the
  stream cache only (read-only), in the shape the backtest's store rows have, and go through
  `snapshot.build`. A quote older than `max_quote_age_seconds`, a crossed one or a chain the cache does not
  hold is a refusal named on the arm, never a guess. Greeks and open interest are read only for an arm that
  places a strike by delta or reads GEX; the VIX only for an arm that reads it.
- **The spot trail.** The cache keeps only the last print, so the loop records one sample a minute per
  symbol (`automations_trail`) and builds the opening range and the five-minute bars from that. A trail that
  began more than `trail_grace_minutes` after the open (a loop started at noon) refuses every arm that reads
  it for the day (`trail_incomplete`) rather than feed it a partial morning. The opening-range entry is
  single-shot on the first minute above the range, so a tick that misses that minute does not trade it.
- **Decisions.** `paper.decide_all` over the arms of the day whose entry is due, stacked in arm-name order
  so a later arm sees an earlier arm's entry (`no_position_today`), as the backtest stacks them. Each
  decision is a journal row (`automations_decisions`, the engine's first failing check and the value it read)
  and each arm-day a register row (`automations_entries`: entered, pending, or missed with the last reason).
  **Nothing fills after the entry window.** **A half day is not traded** (an NYSE early close, by rule):
  `engine.decide` refuses every arm whose entry is due with `half_day_no_entries`, in paper and in the
  backtest driver alike (so a backtest skips every historical half day too). The resident loop stops at the
  close, so every tick of a half day marks a pending arm whose window is not over by the loop's last tick
  (the minute before the close) `missed` (`record_misses`' `day_over`); an arm whose window ends sooner is
  refused in it and missed at its end, the half-day reason first: no arm-day is left `pending`.
  On any day the loop's last tick closes every window still open (after its own entry attempt), with the
  reason it gave. A `pending` row of a finished session reads as `missed` (`entries.final`, applied by the
  day view and the entries and groups reads); the ledger's own row is not rewritten.
  The refusal is a declared boundary (key `half_day_no_entries` in `measurement_breaks`): a
  replay of a journal from before it, or a backtest, treats a half day's entry differently from
  before, so results are not pooled across it.
- **A change to the engine that moves a recorded study** is logged in `corrections.py`
  (`REPLAY_CORRECTIONS`, a study script's log form) once the moves are read and put down to it, so the
  reproduce step reads each study it moved as `expected` (backtest CLAUDE.md).
- **The replay record.** Every decision tick writes one line to
  `~/.cherrypick/data/automations/replay/<session>.jsonl`: the compact snapshot, the arms as they stood and the
  decisions. `python run.py replay <file>` runs them again through `paper.replay` and lists where the
  decisions differ, which is how paper is compared with the backtest's path. Event labels are read from the
  current event file on replay.
- **Fills.** Entries and closes at the mid with the suite's slippage model (`core.fees`) as its own cost,
  fees from `core.fees`, per `docs/conventions/money-layout.md`. `net_pnl` is the verdict fill; `net_stress`
  and `net_mid` are kept beside it.
- **Exits** are the arm's, read from the rules the position was entered under (`exit_json`): every exit
  above is checked every tick and closes at the legs' quotes (a close whose
  legs do not price is retried). A position a person asked to close (`cli close`, the only command that
  writes) closes whole on the next priced tick in the session as `manual`, before any exit of its own,
  and never rolls (`docs/reference.md`, a close by hand); otherwise the position is held to the expiry's **posted close**
  (`stream_summary`, usually the next morning), never a last trade, and settled at intrinsic. A GLD position
  held to settlement is settled at intrinsic with the engine's cash-settlement charge, as the backtest does;
  a physically delivered ETF leg is not modelled.
- **Roll** (`exit.roll`, `{"on": ["dte", "time"], "far_min_dte": N}`, an arm with a far leg and
  `max_open` 1, near legs placed by `arms.ROLL_STRIKES`): when an exit named in `on` is due, `engine.exit_step` keeps every far leg and buys back
  every near leg at the mid, re-placing each by its own strike rule on the expiry rule resolved that
  session (`roll_expiry`: after the old near expiry, before the far one, not already due). The cycle's row
  closes with `exit_reason` `roll`, the far leg valued at its mid with no fee or slippage, and a successor
  row `<arm>:<roll session>` opens with `rolled_from` naming it: its own capital, stop and targets, and the
  far leg's fill charged only at its real open and close. Any other exit, or a far leg `far_min_dte` or
  fewer days out, closes the whole position. A roll that cannot be made (`half_day`, `entry_session`,
  `no_expiry`, `strike:<leg>`, `unpriced`) waits a tick, recorded once a session as a `roll` decision,
  and on the near expiry's last `HOLD_CLOSE_MIN` minutes closes the whole position as `time`. The rules it
  rolls by are the ones it was entered under (`engine.held_rules`, kept in `exit_json`). A rolling
  position counts as open on its near expiry's session; the first entry under the rule journals
  `short_leg_roll:<arm>` in `measurement_breaks`.
- **Stream request** (`stream_request.py`): the arms' symbols with `history_days` for the longest moving
  average, VIX when an arm reads it, `expirations` and a `window_hints` strike window for an arm only from
  `stream_lead_minutes` before its entry window to two minutes after it, the expiry a held position's
  roll moves to while it can fire (`rolls_due`), and every open position's legs through a ledger
  `leg_source`.
- **Events** (`events.load_calendar`): the file `packages/backtest/scripts/event_history_item75.py` writes,
  rebuilt daily at 08:40 ET by the orchestrator's `automations-events` job. CPI is covered up to the later of
  the build day and 21 days past the last listed release, Sentiment up to the build day. Without coverage for a date a data label passes its gate and is recorded `unknown`.

`automations_positions` holds the whole money layout on the row: `entry_value` + `exit_value` = `gross_pnl`;
`gross_pnl` - `fees` (open plus close) - `settlement` - `slippage` = `net_pnl`. `exit_reason` is `touch`,
`event`, `stop`, `trailing_stop`, `profit_target`, `delta`, `signal`, `dte`, `time`, `hold`, `roll`, `manual`
or `settlement`.
`assignment_exposed_at` is the first usable mark at which a sold put on a symbol that does not settle in
cash (never an index in `core.fees`) was in the money with under 0.05 a share of time value at its mid
(`paper_loop.assignment_exposed`): early assignment measured, never booked; the net is unchanged.

**The weekly-put group** (`config.example.json`, shipped off): weeklyput's experiment as seven automations,
`weekly-put-spx`, `-spy`, `-qqq`, `-iwm` (one put sold at a bracketed 0.10 delta) and
`weekly-put-spread-spy`, `-qqq`, `-iwm` (the same put and one bought at a bracketed 0.03 delta, a zero credit
refused by `mid_price`'s `min`), each on the weekly cycle of 7 days, entered 15:45 to 15:55, held to the
posted close, one contract, at most two open (the last cycle's put waits for its close as the next enters).
Their record is new, never pooled with weeklyput's, and switching the group on is a declared boundary: research
item 121 names the automations, their start (2027-01-04, the group's `start` when it is switched on), and
where they differ from weeklyput (the delta source, an in-the-money ETF put's cash-settlement charge, the
naked put's capital at its maximum loss), with a forward check per automation. Weeklyput runs beside them until item 69 has its 40 cycles.

Entries are measured against item 75's replay, as weeklyput's are against item 57's. Measurement-affecting
changes (a window, a gate, an arm's rule, the fill) go to a declared boundary with a `measurement_breaks`
row.

## Tests

`python -m pytest` from this directory. `tests/market.py` invents Black-Scholes quotes and
`tests/cachebuilder.py` writes them into a stream cache built through the real DDL; each gate is shown
firing and failing; a new gate or loop guard is shown to fail by breaking its invariant on purpose
(working-rules).
