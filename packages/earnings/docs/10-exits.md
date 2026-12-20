# Exit Strategy Guide

> _Part of the **cherrypick-earnings** package — [suite](../../../README.md) · [package README](../README.md) · [docs index](./README.md)._

How positions get closed. Positions are **managed**: marked once a minute, exited when a rule says so,
and carried across sessions when carrying them is the better bet.

> **Measurement boundary, 2026-08-12.** The managed lifecycle and its per-strategy thresholds began on
> this date, so win rate, expectancy and hold time on earlier rows are not comparable. Never pool across
> it. See [measurement boundaries](./measurement-boundaries.md); the dates are also journalled
> (`python -m cherrypick.earnings.db_paper get_measurement_breaks`).

---

## The loop, and its phases

`cherrypick.earnings.paper_loop` runs one short-lived tick every 60 seconds, spawned by the
orchestrator's supervisor. It derives what to do from the clock and the database, never from memory,
so a tick can be reasoned about without knowing anything about the tick before it.

| Phase | ET | What it does |
|---|---|---|
| `off_hours` | outside the below | nothing, and records no row — an out-of-session tick is not a measurement |
| `forward_scan` | ~06:30, once daily | the slow, stable half of screening, pre-market (see below) |
| `pre_open` | 09:00–09:30 | refreshes the producer's subscription request — the **only** phase allowed to GROW it (see below) |
| `open_window` | 09:30–09:40 | **marks, never acts** |
| `management` | 09:40–15:40 | marks, decides, acts |
| `entry` | 15:35, once daily | the forced-sampling entry scan |
| `eod` | 16:00–16:30 | bounds the session and records an iteration; writes nothing; `packages/review` builds the reports |

The times above are for a normal 16:00 close. On an early-close day (13:00)
every clock is the same offset from that day's close, from one pure function of the date
(`session_clock.for_date`): the expiry close at close − 30 minutes (12:30), the pin guard window
ending at the close, `management` ending at close − 20 minutes (12:40), and `eod` from the close
for 30 minutes (13:00–13:30). No `entry` phase runs: the tick that reaches `eod` records
`half_day_no_entries` in the entry heartbeat and the run trail instead, so a quiet night is
distinguishable from a scan that never ran.

The open window is a phase of its own because the first ten minutes of an earnings name's options are
not reliably priceable — spreads can be wider than the edge being managed, so a target computed off
that mid is arithmetic rather than a price. Marks are still recorded through it, and a decision
reached there is recorded with the gate that held it and taken on the first tick that clears.

**Screening is split across the day.** The slow half — the earnings calendar and every
Dolt-derived metric (winrate, IV/RV, market cap, average volume, historical move stats) — is computed
pre-market by `forward_scan` for the next ten trading days. The fast, perishable half — live price,
expected move, term structure, spread, open interest — is fetched at entry, where it has to be fresh.

That split exists because the entry scan costs roughly **35s of fixed overhead plus 8s per symbol**,
so a heavy night (dozens of symbols) takes many minutes and must start early enough to finish inside the
15:55 entry window. The scan starts at **15:35** (`entry_scan_at`, deliberately its own key rather than
`entry_window_start`, which means "when may entries be placed at all") and reads the morning snapshot
to **pre-filter** its candidate list. A scan that fails before opening anything is retried on the next
tick until `entry_window_end`; one that opened something is never run twice. Each symbol opens as soon
as its own scan finishes, so which names get in on a heavy night is bounded by the window, not by the
slowest name.

The pre-filter drops a name only on criteria that cannot move intraday — **winrate, average volume,
market cap** — and only against the *near-miss* floor, the loosest bar any `symbol_screen` setting can
ask for. So it can only ever drop a name that could not have passed under any configuration, and every
survivor is re-screened entirely on live data. `iv_rv_ratio` is deliberately excluded even though it is
cheap and Dolt-derived: implied vol *rises* into an announcement, so a name below the floor in the
morning can legitimately clear it by the afternoon. A snapshot whose pass did not complete **today** is
ignored outright rather than partially trusted. Dropped names are recorded in `scan_log` under strategy
`_prefilter`, so a symbol missing from the evening's candidates is explained rather than simply absent.

**Why only `pre_open` grows the stream request.** A producer binds its underlyings when it
starts, so the watchdog recycles it when the union grows — and a recycle costs a settling window in
which nothing streams for anyone. Growing the set at 15:45 would blind the 0DTE modules trading into
their own close, to make symbols available fourteen hours before this module marks anything. Shrinking
(a position closing) is always safe and happens whenever it needs to: an over-subscribed producer
serves every consumer correctly and never triggers a recycle.

**Known gap:** the entry scan holds the loop's single-writer lock for up to ~25 minutes, so positions
go unmarked roughly 15:35–16:00. Accepted deliberately — the morning is where management matters, and
the alternative (a second writer against the same SQLite book) trades a documented gap for a much
harder class of bug.

## What closes a position

Checked in this order. Settlement comes before everything because it is the one case with no market
to consult; the expiry close is next because holding a physically settled position through its
expiration is not an outcome any other rule may trade against; the pin guard follows because it is
about an outcome nothing else prices; the entry-session hold follows, so that nothing below it acts
before the report; the strategy's own verdict follows because it owns every threshold; the last two
only ever turn a *hold* into a *close*, never the reverse.

0. **Settlement** — any leg whose last trading day has passed. There is nothing to trade out of, so
   the position is resolved at **intrinsic against the expiration day's own settlement close**,
   read from the local `stocks.ohlcv` history rather than a quote. Reason `expired` when every leg
   has gone, `front_expiry` when only a calendar's front month has and the back is closed at its own
   real market. See *Settlement* below. Reaching this step is a **failed exit** (the settle event
   carries `failed_exit`): step 1 should have traded the position out.
1. **Expiry close** — from `expiry_close_time` (15:20 ET, 40 minutes before the close; 12:20 on an early-close day) on the expiration day of **any** leg,
   every position closes, whatever its P&L and whatever else is true. These are physically settled
   single names: an ITM leg that expires is an exercise or an assignment — shares, an overnight gap
   and fees — so the house rule is to trade out, never to settle. Read off each leg's own symbol, so
   a calendar whose front month expires today closes too. Neither the spread gate nor the per-tick
   execution cap holds it back (see below). Reason `expiry_close`. Without it a position whose exit
   the gates keep refusing rides to expiry until the quotes are gone.
2. **Pin guard** — any **short** strike within `pin_guard_dollars` (1.00) of spot inside the last
   `pin_guard_window_minutes` (60) of its expiration day. Fires on *proximity*, not on being in the
   money: assignment is decided by the settlement print, which has not happened yet. Reason `pin_risk`.
2b. **Entry session** — on the session a position was opened (`sessions_held == 0`), nothing below
   acts. The report has not happened, and a fresh mark is only the spread. Reason `entry_session`
   (a hold). Without it, the tick after the 15:35 scan marks a new position at its round-trip spread and
   closes it as a loser within minutes.
2c. **Assignment-risk guard** — any **short** leg in the money that its holder has reason to exercise
   early closes the whole position (reason `assignment_risk`). Two rules, per share, on the leg's mid:
   (a) a **call** whose time value (mid less intrinsic) is below the next cash dividend going ex after
   today and on or before that leg's expiry; (b) a short that is **deep** in the money with nothing
   left to sell, meaning all of: intrinsic at least `assignment_deep_itm_pct` (0.03) of the strike,
   time value below `assignment_extrinsic_floor` (0.05), and it is **not** the leg's own expiration
   day (the expiry close owns that day). A slightly-in-the-money short a day or two out routinely
   has under a nickel of time value after the IV crush and is not closed by this rule. Equity and ETF options only: a cash-settled index root is
   never assigned and is skipped. It sits ahead of the strategy because the strategy's thresholds do
   not price this risk and a `close_side` would leave the short open; it sits behind the entry
   session, so a fresh position is not closed on its opening spread. The event records the leg,
   spot, mid, intrinsic, time value, the rule, and for a call the dividend, ex-date and its source.
   The dividend comes from the local Dolt `stocks.dividend` table, never the network: a declared
   future ex-date if the table has one, otherwise the last ex-date plus the median gap between the
   recent ones, with the last amount (`projected`). That table is a history, so projection is the
   usual case. A name with fewer than two dividends, an irregular cadence, a payer that has stopped,
   or a failed lookup is recorded as `dividend_known: false` and only rule (b) applies. Subject to
   the spread gate and its 30-minute patience like any discretionary exit, **except** when the ex-date
   is the next trading day: the exercise decision is made that evening, so that close is `urgent`
   and is not held by `spread_too_wide` or the per-tick cap (it still waits for `exec_window_start`).
   Switch off with `assignment_guard: false`.
3. **The strategy's own `evaluate_position`** — profit target, stop, leg-delta stops, and (for the
   calendars) the front-expiration time stop. Thresholds live in `strategies.<name>` and are listed
   below. The management layer never restates them.
4. **Session cap** — an overnight structure closes after `hold_winners_max_days` (3) sessions
   whatever the verdict. Counted in **trading** sessions, so a Friday entry still open on Monday has
   been held one session, not three, and a weekend cannot spend the budget. Reason `max_hold`.
5. **PEAD gate** — on the first check of the first session after entry, a position at or below breakeven closes. Holding a
   winner past the first morning is worth roughly +1.4pp on average as the residual crush drains over
   three to five sessions; holding a **loser** fights post-earnings drift, which continues rather than
   reverting. Reason `pead_loser`; disable per strategy with `close_losers_first_morning: false`.

   **"First check" means the first check that could act.** The loop marks every position from the
   09:30 open, but nothing executes before `exec_window_start` (09:40), so "no mark yet this session"
   would never be true when the gate could act. A position is owed its first check of a session until
   an evaluation at or after the exec window start comes back with no gate on it (`management.first_check_pending`, read from the session's
   `management_events`, so a restart does not change it). A `pead_loser` verdict held by
   `spread_too_wide`, `tick_execution_cap`, `close_failed` or an unusable mark has not been acted
   on, so the next tick is owed the same check; the spread-gate patience then settles it. A winner
   is judged once and carried. The gate acts on that first morning only (`sessions_held == 1`): a
   winner that turns loser on its second morning is not closed as `pead_loser`; it runs to its stop,
   target or the session cap.
6. **Protect-breakeven, the exit arm only** (`exit:protect-breakeven:iron_condor`, `exit_arm.py`) —
   once an executable mark (usable, after the entry session, at or after `exec_window_start`) has
   captured half the condor's `profit_target_pct` as a share of credit, a later executable mark at or
   below breakeven closes it. Reason `protect_breakeven`. Applied last, so any rule above wins the tick;
   the arming is derived from the position's recorded marks every tick, never held in memory, and a
   verdict the gates hold is decided again on the next tick's mark, as a profit target is. Read it
   against its control with `python -m cherrypick.earnings.exit_arm`.
7. **Hold-3, the exit arm only** (`exit:hold-3:expected_move_butterfly`, `exit_arm.py`) — the first
   tick at or after `exec_window_start` once three sessions have passed since entry
   (`sessions_held >= 3`) closes the fly, whatever its P&L. Reason `hold_3`. Applied last, so the
   take-profit and the expiry close win the tick; a third session the loop missed closes at the next
   executable tick. The rule is `exit_arm.hold_closes`, which `exit_replay`'s hold policies call too.
   Read it with `python -m cherrypick.earnings.exit_arm --strategy expected_move_butterfly`.

### Execution gates

A close decided by the rules above is not necessarily taken on that tick. Each of these records the
verdict with `executed = 0` and the gate that held it, and the next tick reconsiders:

| Gate | Meaning |
|---|---|
| `before_exec_window` | earlier than `exec_window_start` (09:40) |
| `open_window` | the tick's phase never acts |
| `spread_too_wide` | a leg wide in percent (`max_leg_spread_pct`, 0.35 of mid) **and** in money (`max_leg_spread_abs`, $0.05), judged per leg. Percent alone refuses the win case — a near-worthless short quotes 0.00/0.01, a one-cent buyback that reads as a 200% spread. A leg quoting a 0.00 bid uses the looser `max_leg_spread_abs_zero_bid` ($0.20) |
| `unusable_mark` | the position could not be priced at all this tick |
| `tick_execution_cap` | more than `max_executions_per_tick` (3) closes already taken; deferred a minute |
| `close_failed` | the close itself failed; `close_attempts` is bumped and it becomes `stranded` at 2 |

**The expiry close is not held back by `spread_too_wide` or `tick_execution_cap`.** A market too
wide to take a profit at is still one to pay on the way out of an expiration; the wider fill is
recorded as slippage, because the alternative is an exercise or an assignment. An `assignment_risk`
close whose dividend goes ex the next trading day is treated the same way (step 2c); the other
assignment-risk closes wait on the gate and its patience.

**Settlement is not gated by any of these**, and that is the point of it being step 0. An expired
contract quotes a zero bid against a stale ask, which is a 200% spread against a 0.35 policy, so a
settlement routed through `spread_too_wide` would be refused on every tick forever.

**A trade's `max_unrealized_pnl` is not an exit it could have taken.** It moves on every usable
mark, the entry session's and those before the execution window included, and usable means priced,
not executable. `python -m cherrypick.earnings.exit_replay missed-targets --strategy <name>` lists
the strat_test trades that crossed their profit target and closed some other way, gives each first
crossing one class (`entry_session`, `before_exec_window`, the gate on its `profit_target` event,
`outranked` or `no_event`), and bands every loser's highest executable mark against half the target
and the target, grouped by measurement-break interval.

Any close decided on **cached** quotes is re-priced through the broker before it is recorded. The
decision is the cache's; the price on the ledger should be one we could actually have traded.

### Replaying an exit rule

`python -m cherrypick.earnings.exit_replay derive --strategy <name> --policy <policy>` replays a
named exit policy over a strat_test book's recorded marks and compares it with what the book did. It takes the
credit books: `iron_condor`, `iron_fly` and `directional_credit_spread`.
The policies are a table in `exit_replay.POLICIES`: `control`; `protect-breakeven` and
`protect-half`, which arm once an executable mark reaches half the strategy's profit target and then
close at breakeven, or at half the best share of credit seen since arming; and `hold-1`,
`hold-2` and `hold-3`, which close at the first executable mark of the first, second or third session after entry,
whatever its P&L. The trailing policies call `exit_arm.trail_closes`, the function the exit arm runs
forward, so `protect-breakeven` on the condor is replayed and run live by one definition; the hold
policies call `exit_arm.hold_closes`, as `hold-3` on the expected move butterfly does live.

- **What is replayed:** executable marks only (usable, after the entry session, at or after
  `exec_window_start`). The first mark where the policy triggers before the recorded close closes the
  trade there; otherwise the recorded exit stands.
- **Tick cadence:** a trigger between two loop ticks lands on the next one, as it would have live.
- **Cost basis of `derived_net`:** the mark's `exit_debit` at mid, less the trade's recorded
  `entry_cost` and `exit_cost`. Exit slippage is not recomputed (no per-leg quotes on a mark), so
  `derived_net` is its own figure, shown beside `recorded_net` and on no console surface.
- **Not derivable:** a trade entered before `scanner.MID_EXIT_FROM` (natural exit basis), or with a
  session the policy must read and no executable mark in it. Both are excluded and counted.
- **Validation:** every result re-derives the control's own profit target and stop from the same
  marks and lists, by order id, the trades whose recorded exit it cannot reproduce (most are exits
  the execution gate held, or exits other rules took first).

Totals are grouped by measurement-break interval, with a clustered interval on the per-trade
difference. The replay writes nothing, and a policy that does well here is a proposal for its own
declared boundary, not a change.

### The exit_reason taxonomy

Every close records one, on the trade itself (`trades.exit_reason`), since a position held across
several sessions cannot be identified from (date, symbol, strategy) alone.

`profit_target` · `stop_loss` · `pead_loser` · `protect_breakeven` · `hold_3` · `max_hold` · `expiry_close` · `pin_risk` · `assignment_risk` · `leg_stop_delta` ·
`time_exit` · `iv_crush_backstop` · `close_window` · `expired` · `front_expiry` ·
`legacy_next_morning` (every exit before the managed lifecycle).

### The same-session backstop

`exit_after_announcement_minutes` (240) closes a position unconditionally that many minutes after
entry. Eighteen hours pass between a 15:45 entry and the first morning mark, so left in force it
would fire on **every** position before any management rule was reached, and multi-day holds would be
unreachable while appearing to work. The management layer therefore injects a value past any hold it
could preempt. The top-level key applies only to a manual `/paper-start` cycle, which has no session
cap of its own.

## Settlement

> **Measurement boundary, 2026-08-31.** Positions that expire record a result instead of hanging open
> (an `expiry_settlement` row in `measurement_breaks`).

Every rule above assumes a market: read a mark, compare it to a threshold, close by trading out. That
assumption fails the morning after expiration.

An expired contract does not stop quoting. The feed keeps answering with a zero bid against a stale
ask, which prices out as a usable-looking mark with a plausible mid and a 200% spread. So the
position marked fine, the engine decided to close it, and `spread_too_wide` refused the close — every
tick, on a spread that could never narrow, because there was nothing left to trade. `close_attempts`
never reached 1. Positions did not fail to close; they never got as far as trying.

Nothing else resolves an expiry in the managed lifecycle, so settlement does. (`front_expiry` is the
reason for a calendar whose front month has expired.)

**What an expired option is worth is not a quote.** It is intrinsic against the settlement print — a
number with no bid-ask width, no slippage, and no dependence on anyone still making a market. That
comes from the same local `stocks.ohlcv` history the scanner already reads for winrate work, so
settlement is a deterministic local lookup rather than a network call: the same answer next week as
today, which is the only kind worth putting in a ledger. It must be the expiration day's **own**
close; `_nearest_close` will walk back up to ten days, and a close from three days earlier is a
fabricated print, so a non-exact match refuses rather than guesses.

Two shapes arrive, and they are different trades:

| Shape | Reason | How it resolves |
|---|---|---|
| Every leg expired — the credit structures | `expired` | All legs share one expiration, so the whole position settles at intrinsic. |
| Only the front expired — the calendars | `front_expiry` | Front at intrinsic; the back month, which outlives it by weeks, is closed at its own real market. |

**No share delivery is modelled, and does not need to be.** These are defined-risk verticals in one
expiration: an assigned short and an exercised long net to the cash difference between the strikes,
which is what intrinsic already says. The calendars avoid it by ending at front expiry rather than carrying a naked back
leg — which is what the structure's own thesis does anyway.

Settlement reaches the ledger through `scanner.compute_generic_exit_debit`, the same function every
other close uses. A settlement priced by a better formula would be a second measurement wearing the
same column name. The zero-width quotes also make the cost model come out right on their own: no
spread means no slippage haircut, and the fee stack reduces to the clearing and regulatory
pass-throughs an expiring contract really does incur.

The loop settles at expiry by itself. For a backlog:

```bash
python -m cherrypick.earnings.paper_loop settle-expired          # dry run, prints what it would do
python -m cherrypick.earnings.paper_loop settle-expired --apply  # write the closes
```

Deliberately a human-run verb rather than something a tick does silently: it resolves trades that
have been open for days, and every one of them lands in the measurement.

## Thresholds, per strategy

The values that ship, and where each comes from. **Research-backed** means a published study or a
widely-documented convention specific to *earnings*; **house rule** means no such source was found
and the number is a reasoned starting point. Say which, always — the two invite different confidence.

| Strategy | Target | Stop | Time rule | Basis |
|---|---|---|---|---|
| `iron_fly` | 25% of credit | 1.5× credit | 3 sessions | **Research-backed.** A fly's max-profit zone is a *point*, not a band, so the convention manages it at 25% where a condor's band supports 50%. |
| `iron_condor` | 50% of credit | 1.5× credit | 3 sessions | **Research-backed.** Practitioner guidance puts the earnings capture at 50–75% by mid-morning. A breached short side closes the whole position; no rolling. |
| `directional_credit_spread` | 50% of credit | 2.0× credit | 3 sessions | **House rule.** No published backtest of stop multiples for an *overnight earnings* vertical was found; this is the generic credit-spread convention carried over. |
| `broken_wing_butterfly` | 25% of credit | 2.0× credit, plus `leg_stop_delta_abs` 0.60 | 3 sessions | **House rule.** No management study was found. Exits through the *credit*-spread path despite pricing as a net debit. |
| `double_calendar` | 15% of debit | 50% of debit | front-leg 5 DTE; leg-delta 0.45 | **Research-backed.** A 30-name backtest puts the target at 15% of debit, usually hit within minutes of the open, at an 87% win rate. Stop and time exit from the same source. |
| `expected_move_butterfly` | fly worth 50% of its width (far touch) | none (the debit is the max loss) | the 15:20 expiry close; not in `OVERNIGHT` | **House rule, from history.** `scripts/emfly_history.py`: holding to expiry or to this take-profit lost least of six rules on 4,950 events; closing on the reaction day lost most. |
| `atm_calendar` | 15% of debit | 50% of debit | front-leg 5 DTE | **Thin.** No earnings-specific backtest as clean as the double calendar's; aligned with it deliberately rather than guessed at separately. |

The credit strategies all run through `scanner.evaluate_credit_spread_exit()`:

```
profit = credit_received - exit_debit
if profit >= credit_received * profit_target_pct:      close_all (profit_target)
if exit_debit >= credit_received * stop_loss_credit_multiple:  close_all (stop_loss)
```

**Worked example — iron_fly, $5.00 of credit, under the current 25% target:**

```
09:33  exit_debit 3.50 → profit 1.50 ≥ 1.25 (25% of 5.00)  → close_all/profit_target
                                                              GATED: before_exec_window
09:41  re-evaluated, still at target, broker confirms 3.55  → closed, exit_reason=profit_target
```

Both rows are recorded. The gated one is what makes the 09:41 exit read as deliberate rather than as
a late reaction to a 09:33 signal.

**And when it does not hit:**

```
09:41  exit_debit 4.50 → profit 0.50, short of target; position is a WINNER → hold
day 2  still working, still a winner                        → hold
day 3  session cap reached                                  → closed, exit_reason=max_hold
```

## `double_calendar` and `atm_calendar`: Multi-Day Management

These two are the only strategies that might still be open during regular market hours on a
day other than the entry/exit day, since they're held across multiple expirations rather than
closed the next morning by default.

**`atm_calendar`** (intraday): a single 2-leg position (short front-month ATM call, long
back-month same strike). Each check during session hours calls `atm_calendar.evaluate_position()`
with live greeks — `action: hold` does nothing, `action: close_all` closes both legs together
and calls `save_close`.

**`double_calendar`** (intraday): the only strategy where each side (call side, put side) can
close independently, tracked leg-by-leg in the `trade_legs` table instead of `legs_json`.
`double_calendar.evaluate_position()` returns `action: hold`, `action: close_side` (closes just
the threatened side's 2 legs via `save_leg_close`, keeps the other side open), or
`action: close_all` (closes everything, then `save_close`). A side crossing
`leg_stop_delta_abs` (default `0.45`) is what typically triggers a `close_side` decision — the
side that's moved too far ITM gets taken off while the other side, still likely profitable,
stays open.

Both still hit `exit_days_before_front_expiration` (default 5) as a hard time-stop — once the
front leg is within 5 days of expiring, gamma risk on a short ATM option overwhelms whatever
theta benefit is left, so the position exits regardless of where profit-target/stop-loss
otherwise stand.

---

## Troubleshooting

**"Position didn't close, but I expected it to"**
Check the actual `exit_debit` computed from live quotes against the specific formula above —
the position may simply not have hit either threshold yet. The paper loop carries it under the session
cap and PEAD gate; only a manual `/paper-start` cycle closes it at the close-window backstop.

**"`double_calendar` closed one side but left the other open"**
That's `action: close_side` working as intended — one side crossed `leg_stop_delta_abs` while
the other hadn't. Check `trade_legs` for that position's per-leg `status` to confirm.

**"Exit debit computation returned nothing / position didn't close on schedule"**
`scanner.compute_generic_exit_debit()` returns `None` if any leg's live quote is missing —
by design, the system retries next tick rather than closing on incomplete data. Check that
every leg's option symbol still has a live quote available.

---

## Navigation

**← Previous:** [Trading Workflow](./08-trading-workflow.md)
**Next →** [Examples & Case Studies](./11-examples.md)

---

## Watching it run

The loop's own observability, and what each surface answers.

| Surface | Question it answers |
|---|---|
| `position_marks` | what was each position worth, each minute, and were the quotes good enough to act on |
| `management_events` | every verdict, including the ones a gate held back |
| `loop_iterations` | is the loop alive — one row per in-session tick, `status` `ok` or the refusal |
| `measurement_breaks` | which dates results must not be pooled across |
| `~/.cherrypick/state/earnings_entry.last.json` / `_exit.last.json` | the SLA heartbeats the watchdog and the console read |
| console → Earnings → **positions** | positions, marks, loop health, management log |
| `~/.cherrypick/data/review/eod-<day>.md` | What each module did, the arms, and the trend (suite review) |

```bash
python -m cherrypick.earnings.paper_loop status        # phase, last tick, open positions, lock
python -m cherrypick.earnings.paper_loop once          # run one tick by hand
python -m cherrypick.earnings.db_paper get_iterations --session_date YYYY-MM-DD
python -m cherrypick.earnings.db_paper get_management_events --order_id <id>
python -m cherrypick.earnings.db_paper get_measurement_breaks
```

**Reading the failure modes.** A stretch of `loop_iterations` rows with `status` other than `ok` is a
feed problem; a stretch with *no rows at all* during the session is the loop not running. That table exists
because those two would otherwise be indistinguishable. A position whose
marks are mostly `usable = 0` is unpriceable rather than unmanaged — it is being looked at every
minute and refused, and the refusal reason says why.

**Stranded positions.** Two failed closes and a position's `status` becomes `stranded`. The
count outlives the run that noticed it. It stays `status = 'stranded'` on the
ledger and still carries real risk.

## Troubleshooting

**"A position closed later than the target was reached."** Expected, and recorded: look for a
`management_events` row with `executed = 0` and a `gate`. The exit was seen and held — most often by
`before_exec_window` (opening spreads) or `spread_too_wide`.

**"A winner was not closed at the target."** Check `profit_target_pct` for that strategy — the fly
manages at 25% and the condor at 50%, deliberately. If the mark is `unpriced`, the position could not
be quoted; see the refusal on its latest `position_marks` row.

**"A position is still open after three sessions."** The session cap counts *trading* sessions. Check
`hold_days` on close, or `session_span` from `opened_at`. A calendar is exempt: it runs its own
front-expiration time stop instead.

**"Nothing is being marked."** Check the phase — `paper_loop status`. Outside 09:30–15:40 ET the loop
deliberately does nothing, and between 15:35 and roughly 16:00 the entry scan holds the lock.
