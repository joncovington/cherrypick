# cherrypick-ladder: the live path

The full text behind the condensed rules in CLAUDE.md. The rules there are the same; this adds the mechanics.

`live_gates.py` (pure: a list of named gates, each with a verdict and a reason), `live_loop.py` (the
commands), `credentials.py` (the designated account's presence), `orders.py` (the order planner and
executor), `live_db.py` (the live ledger) and `live_tick.py` (the broker adapter, the reconcile and the
tick). `live_tick.py` is the only module that imports the broker seam, and it builds the adapter inside
the tick, never at import; a source scan in the tests holds every other ladder file to no trading
import (`orders.py` may import the one pure id reader). The `live` block in the config ships off and
`live.dry_run` ships true.

- **Gates:** `live.enabled`; `live.gate0_confirmed` (a human attestation, who and when); the suite's
  `modules.ladder.enabled`; a valid arm record (today's, or a standing one); a designated account; `live.arm` naming an
  enabled paper arm; `live.symbols` non-empty and inside `names`; valid limits. The halt flag and an
  early-close session (`session.half_day`) are reported but block new buys only.
- **Limits** (validated by the `live.limits` gate, enforced by the order layer): `lot_dollars`,
  `max_open_lots` per fund, `max_open_lots_total`, `max_open_lots_per_group` over `correlated_groups` (the
  shipped group is `nasdaq-semis`), `max_open_dollars` (what the open lots cost), `drawdown_breaker_frac`
  (blocks new buys only) and `hospital_alert_days` (an alert, never an action). A `max_open_dollars` above
  what the lot caps can hold open passes the gate and is named in its reason.
- **One symbol's ladder:** `live.ladders.<SYMBOL>` may set `lot_dollars`, `max_open_lots` and `enabled`; all else is
  the account's. The gate fails on any other key and on a symbol not in `live.symbols`. `enabled: false` cancels
  the symbol's resting buys, places none and keeps its sells, missing ones included (`ladder_off`). An arm covers
  the symbols switched on when it is given: `--status` lists the rest as `off`, and one not covered needs a fresh
  YES once it is back on. A change is journaled as a `live_limits` row.
- **Arm:** `live_loop --arm --confirm YES` prints `DISCLAIMER.md` and writes the day's record only on
  exactly `YES` while the first three gates hold; `--install-task` is the same without the prompt
  (`/live-ladder-start`). Both need a running supervisor, as every module's arm does, and both refuse
  while the suite halt flag is up (`core.live.halt_refusal`): arming never clears a halt. A halt raised
  after an arm leaves the record, a standing one included, and blocks new buys only. `--disarm` works
  halted or not (see *Disarming*, below). Every arm and every disarm that removes a record is a row in
  `data/live/arm_events.jsonl` (`core.live.arm_events`), with the time and the actor:
  `live-ladder-start` for an arm, `live-loop-disarm` for `--disarm`, `ladder-tick` with a reason
  (`past_disarm_at`, `past_disarm_at_gates_unmet`, `record_not_today`, `gate_off`,
  `dry_run_went_live`) for the tick's own, and `watchdog` with `module_disabled` or, for a further real
  account, `account_disabled`.
- **No level of a fund's own.** An arm's `levels` (its own `drop` and `gain` for a fund) is paper's alone.
  `paper_loop.arm_params` drops it from every arm a live block names, before it is checked, so
  `orders.arm_rule` and the follower read that arm's flat values on every fund and a malformed entry cannot
  stop the live tick.
- **No fund list of an arm's own.** An arm's `symbols` (the funds it buys) is paper's alone. Live buys its
  account's `symbols`: `orders.arm_rule` and the follower read the arm without its list
  (`paper_loop.live_rule`), and a malformed one is not read on an arm a live block names.
- **The symbols an arm covers.** Every arm, per-day or standing, stamps `symbols`, the funds switched on at the
  YES (`live_gates.on_symbols`), into the record and the journal's arm row. A symbol listed since is not
  covered (`live_tick.uncovered`): it takes no buy, a resting one is cancelled, its lots keep and get their
  sells, and the tick journals `not_armed_symbol` as an alert, which is announced. Arming again covers it, over
  a standing arm too, with no disarm first. `--status` splits the list in `arm_symbols` (`covered`, `new`;
  null while nothing is armed) and arming answers with the same split as it stood before (`symbols`). A record
  with no stamp covers the symbols its ledger has ordered or held, and is never rewritten by a tick. A stamp
  that is not a list covers nothing. Taking a symbol off the list and putting it back needs no fresh YES while
  the stamp names it. A paper pair has no arm, so this does not apply. `live-shadow` follows the list, not the arm.
- **Per-day or standing (`live.arm_persists`, guarded, ships false; only a literal `true` counts).**
  - *Per-day:* the record is good for its date and `live.disarm_at` (20:00 ET) ends the day.
  - *Standing:* an arm given while the key is true writes `persists: true` and the `dry_run` it was
    given under into the record and the journal's arm row (`core.live.arm(..., stamp=...)`). The arm
    holds every trading day until a person disarms it (`--disarm`, `/live-ladder-start --stop`, the
    console's switch). It stands only while the stamp is there and the key is still true
    (`live_gates.standing_arm`, `standing_reason`); with either gone the record is per-day again, and a
    record from another day is removed as `record_not_today`.
  - *What ends a standing arm on its own:* the tick finds a switch a person turned off
    (`live_gates.switched_off`: `live.enabled` not true, the attestation emptied, or
    `modules.ladder.enabled` false in a suite config that read cleanly; `gate_off`; its resting buys are
    cancelled first, below). A read that fails (the keyring,
    a suite config caught mid-write, `core.live.suite_module_switch` None) or any other unmet gate only
    blocks that tick; it was given in dry-run and `live.dry_run` is now false (`dry_run_went_live`, whatever the
    record's date, and the `arm.record` gate refuses it too, so the adapter does); the module is
    switched off in the suite config, which no ladder tick sees, so the watchdog removes it
    (`module_disabled`). A further real account's arm ends the same way when the account is off with
    nothing held or resting, or is taken off the list (`account_disabled`): it has no tick left to see it.
    Going from live back to dry-run does not end it.
  - *Each session still ends:* at `disarm_at` the tick cancels the resting buys and places none, and
    every later tick until the job's cutoff does the same; the record stays.
- **Disarming.** The tick that cancels a resting buy, or records one that fills, runs only while the arm
  record is there, so `--disarm` does not remove it. It marks the record `disarming` and never reaches the
  broker. The mark fails the `arm.disarming` gate, which blocks new buys and nothing else, from the next
  placement on. The next tick cancels every resting buy, whatever `live.on_halt` says, and a second pass
  rests the sell of one that filled meanwhile. The record is removed, journaled as whoever asked, once the
  broker and the ledger both show no ladder buy and no order failed; until then each tick tries again, and
  after five minutes a `disarm_slow` alert is journaled. A mark outlives a supervisor that is down, so the
  ladder buys nothing when it returns. Arming again writes a fresh record and calls the disarm off.
  - *A fill found before `session_start`* has no sell until the session's first pass, so the arm stays until
    then. A per-day record whose day passed with no tick is removed unread, as ever: a buy that filled that
    day is recorded when the ladder is next armed.
  - *`live.dry_run` turned on before it finished:* a dry run sends nothing, so the arm ends, the buys stay and
    a `disarm_in_dry_run` alert says so.
  - *Removed at once instead:* in dry-run; outside the buying hours with no buy in the ledger; or when no
    tick will come (the module switched off, a per-day record of another day or past its last tick), with a `warning` when a buy
    may still rest.
  - *A live switch off* (`switched_off`), or `live.arm_persists` switched off under a standing arm: the tick
    records fills and cancels resting buys but places nothing, a sell included (`_cancel_only`). A buy that
    filled meanwhile is an open lot with no sell: a `lot_without_sell` alert. A standing arm then ends; a
    per-day record stays until `disarm_at`. Switching the whole module off stops the tick, so disarm first.
- **`--status`** is one JSON object: every gate, the masked account, whether it is armed today
  (`armed_today`; `armed_for` reads today while a standing arm holds and the record's date otherwise),
  `disarming` (null, or since when, why and how many buys still rest), `armed_since` (the record's date), `arm_symbols`, `arm_persists`, `standing` and `standing_reason`, `mode`
  (`dry-run` or `live`), `held` (what an uncertain submit is holding) and `checks` (the last tick's
  positions cross-check, declared splits and dry-run intents), plus `open_lots` and `working_orders`:
  how many lots and unended orders the live ledger holds, `null` when it cannot be read, and
  `orphaned_orders` (the last sweep's broker orders the ledger lacks); the orchestrator
  refuses to change the designated account while either is not zero or unknown). It makes no broker
  call and `ready` reflects the gates only. **`--once`** runs one tick (below).
- **The tick is a supervisor job.** The shipped suite config's `modules.ladder.live` has `task_name`,
  `tick_argv` (`live_loop --once`) and a 60-second interval, so the supervisor derives `ladder-live`:
  off until the arm record is valid, then one tick a minute; under a standing arm, every trading day
  from 08:00 (`jobspec.STANDING_WINDOW_START`) to the cutoff. Its `disarm_time` (20:00) must match
  the ladder's own `live.disarm_at`: the job stays valid until `disarm_time` plus `disarm_grace_minutes`,
  and the 17:00 default would drop it before the 20:00 pass that cancels the resting buys. Without
  `task_name` in a config, arming ticks nothing.
- **Dry-run (`live.dry_run`, guarded)** is true unless it is exactly `false`. The tick still reads the
  broker, but the executor logs the orders it would place or cancel into the decisions journal
  (`mode = dry_run`, the order's client id in the reason, the shares, limit and time in force in the
  detail), so a shadow week can be checked against paper's lots (`ladder shadow`). An intent is
  journaled when it is new or its terms changed since the last row for that client id; `--status`
  lists every standing intent. The adapter refuses a live placement while the flag is true, whatever
  the caller passed.
- **Validate-only (`live.validate_dry_run`, on unless exactly `false`).** In dry-run each new intent to
  place goes to the broker's own dry run (`Broker.place(spec, live=False)`, core's preflight): the
  broker checks the order type and terms and states the buying-power effect and fees, and places
  nothing. The answer is journaled with the intent (`detail.validation`: ok, problems, buying power,
  fees, warnings; account numbers in the broker's text masked, in the journal and the checks file).
  An answered intent is not asked again; one the broker could not be reached for is asked on the next
  tick, and its answer is written onto the same row. After the first unanswered call in a tick the
  rest wait for the next one, so a broker that is down costs one call deadline a tick, not one per
  intent. Cancels are not validated. With it off, dry-run makes no broker call for intents.
  - **The sell check.** A dry-run ledger holds no lot, so no sell is ever planned; each new buy intent
    is therefore followed by the broker's dry run of the sell it would lead to, so the `GTC Ext` order
    type and fee lines are checked before any live sell. The lot is hypothetical (`orders.hypothetical_sell`:
    built from the intent, cost the buy level, age 0, priced by the planner's own `sell_target` and
    `sell_action`) and is never saved: no lot, order or position is written. Its row is mode `sell_check`,
    reason `sell check <FUND> <sell client id>`, detail `buy`, `lot`, `hypothetical`, the terms and the
    `validation`. It shares the buy validation's no-repeat rule and its one-unanswered-call throttle, and
    every dry-run call goes through `live_tick.dry_run_place`. It is not in `--status`'s `intents`. An ok
    answer proves the broker's preflight accepted that order type and size and stated its fees; it does
    not prove the sell rests overnight, fills, or what fee is charged, and the target worked from the
    level is usually under the market at 08:15, so the checked order is often marketable. A refusal is an
    answer, journaled once; a refusal for a position the account does not hold says nothing of the order
    type. Off with `live.validate_dry_run`.
- **The tick (`live_loop --once`)**, in this order: the dead-man's switch (a standing arm given in
  dry-run with the loop now live is removed, and so is a per-day arm record dated another day, before
  any broker read); the gates that block everything (any unmet and nothing is
  read, no adapter built, but for the cancel pass under *Disarming*); the orphan sweep; the splits; the reconcile; then, only inside
  `session_start` to `disarm_at` and armed, the positions cross-check, settled cash, the plan inputs, `orders.plan`
  and the executor. Unarmed, or outside those hours, it stops after the reconcile.
  - **Splits** have no feed. The suite's split data is not fit for a live tick (Dolt's split table is
    refreshed by hand and holds splits the prices never made and misses real ones; the public history
    is fetched per symbol by a script; the broker has no split endpoint; a package may not import a
    script), so the source is the person's: `live.splits`, a list of
    `{"fund", "ex_date", "to", "for"}` (`to` new shares for `for` old ones). Before the reconcile, each
    open lot bought before an entry's ex-date is restated once: shares by the factor (rounded down),
    cost and levels by its inverse, money columns untouched. Each application is recorded with the lot
    in one transaction (`ladder_lot_splits`), so it never repeats, and journaled (`mode = split`). The
    planner then sees new terms: a resting sell at the old ones is cancelled and the new one placed on
    the next run. A reverse split that leaves less than one share is alerted. The reference close
    (the previous session's, which the cache may hold on either side of the split) is restated by the
    factor only when that lands nearer the fund's bid than the raw close does; with no bid it is
    unknown and the fund's buys wait. An entry the tick cannot read blocks every fund's new buys.
  - **Positions cross-check**, after the reconcile and before the plan, in dry-run too. The broker's
    equity shares in each fund are compared with the ledger's open live shares in it, those a working
    buy has filled so far included (up to that buy's full size, since it can fill on between the two reads), so only the ladder's own shares count and options and other instruments are ignored. Broker below ledger is a
    shortfall and stops that fund's new buys. Broker above ledger is the person's own shares: reported
    (`mode = positions`), never adopted, no reason to stop. A mismatch whose ratio is a whole-number
    split (2:1 through 20:1, or the reverse) is reported as a suspected split and stops the fund's new
    buys too, but nothing is restated: only a `live.splits` entry restates. An unreadable positions
    read (core's `Broker.positions` returns None, never an empty list) stops every fund's new buys.
    Stopped means the fund's resting buys are cancelled and none placed; resting sells are never
    touched. Each stop is an `alert` journal row, and `--status` shows the last tick's reason under
    `checks`, with the dry-run orders it would send. A fill or sell landing between the reconcile and
    the positions read shows as a one-tick mismatch.
  - **Settled cash**, after the positions cross-check, in dry-run too. In a cash account (an IRA is
    one), a buy paid with an unsettled sale's proceeds and sold before they settle is a good-faith
    violation, and the ladder often sells within a day. So in a cash account new buys may spend only
    what `cherrypick.core.live.cash.settled_cash` allows: the smaller of the broker's withdrawable cash
    and its equity buying power (the broker names no settled-cash figure, and its buying power is not
    settled cash), less the ledger's own sales in this session, which settle next business day
    (`live_db.unsettled_proceeds`, every arm). That may count a sale twice, on purpose. Buys kept
    resting count against the limit first; a new buy it cannot pay for is a `blocked` row
    (`settled_cash_short`) and waits. A margin account has no limit. An unreadable read, or an account
    neither margin nor cash, is an `alert` row and every fund stops as for an unreadable positions read
    (its resting buys cancelled). A short limit cancels nothing, and no sell is touched by either.
    `--status` shows the figures under `checks.cash`.
  - **Reconcile first.** It reads the broker's word on every order the ledger holds open and adopts any
    `ldr.` order the ledger lacks (a crash between a place and its ledger row), so a fill the ledger
    has not seen reaches the planner as a lot, not as a resting buy it would cancel or re-place. A
    filled buy becomes a lot at the broker's fill price; a filled sell closes it with realized money. A
    read that fails ends the tick before the plan (`reconcile_incomplete`). A lot whose sell order
    ended with only part of its shares sold stays open, is alerted, and is planned nothing until a
    person looks.
  - **Orphans** are working orders carrying one of our client ids (`ldr.`) that the ledger never
    recorded. Another module's order in the same account, or a hand order, is not ours and is never
    counted or touched. A sweep that cannot read the broker is unknown, not zero, and ends the tick.
  - **Disarm.** At `disarm_at` the tick runs once more while the arm still counts: the planner cancels
    every resting buy, a second reconcile-and-plan pass rests the sell of a buy that filled as it was
    cancelled, and only then the loop disarms itself; a standing arm runs the same pass and stays
    armed. A sell is never cancelled by the disarm, the halt flag or the breaker.
  - **The adapter (`BrokerAdapter`)** is `core.execution.Broker` with the ladder's credentials, the
    designated account and the gates injected, and a hold file (`live_held.json`) that outlives the
    process, so an uncertain submit blocks the next minute's tick too. It re-reads the gates on every
    placement: a gate that blocks everything stops any order, the halt flag or an early-close session
    stops one that opens a position, and a gate flipped mid-tick bites on the next order.
- **The live ledger (`live_trades.db`)** is a separate file from paper's and is never resolved from
  `LADDER_DB_PATH`. It has paper's tables, so every ladder reader reads it, plus `ladder_orders` (one
  row per order: client id, broker order id, side, fund, lot, shares, limit, state, fill, fees, whether
  adopted) and these columns on `ladder_positions`: the masked account, both order ids and client ids,
  each side's fees and where they came from. A lot is keyed `<arm>:<fund>:<session>:<n>`, the id paper
  uses, taken from the buy's client id so it is stable. Money is the layout above with the broker's
  fills: `entry_value` + `exit_value` = `gross_pnl`; `gross_pnl` − `fees` = `net_pnl`; settlement and
  slippage zero. Fees start as the model's (`core.fees.stock_trade_fee`, `fees_source = modeled`) and are
  replaced by the broker's own transaction rows for that order when they are readable
  (`fees_source = broker`). An account number is never stored.
- **Notices.** The ladder never talks to a channel. The orchestrator's trade notifier reads the live
  ledger (`modules.ladder.live.notify_trades`, on in the example, with `live_db` declared and no
  `task_name`, so it derives no job): each live lot's buy and sale, labelled LIVE with the desktop toast,
  the sale as net with fees in their own figure and where they came from; and the journal rows a person
  has to read, each once: `alert` rows, a `split` applied, a `positions` surplus, a `refused` live
  submission or cancel (with the gate, hold or broker error that stopped it), and the two `blocked`
  rows that stop every buy (the breaker, `drawdown_breaker` or `breaker_no_mark`, and invalid limits). `dry_run`, `order`, `sell_check` and every other
  `blocked` row are not announced; the orders themselves come from `live-fill-alerts`, which names
  an order `ladder` by its published ids or its `ldr.` client id. `record_decision` collapses a session
  day's identical rows into one with a count, so a breaker held for a hundred ticks is one row and one
  notice; a standing condition (a hospital lot) is announced again the next session day. The notifier
  matches on these rows' `mode`, `symbol` and `reason` and cannot import this package; the tests pin
  them (`test_live_splits.py`, "what the notifier reads"), so changing one means changing the notifier.
- **The console's Live mode** (the ladder page's Paper/Live selector, `?mode=live`) reads `--status` (the gate list, `mode`, `ready`, `held`,
  `checks`, the masked `account`) and `live_trades.db` (the lot, order and journal columns above), read
  only, and has no control. It reads the gates through this command and never re-derives them, so
  changing the `--status` document's keys means changing `ladderLiveBridge.ts`, whose test runs the real
  command. The suite-wide Live page lists the ladder from the same ledger and the arm record.
- **Paper's twin.** The follower arm (`follows_live: true`, `paper_loop.follower_params`) runs the
  planner's rule and limits in paper: `live.arm`'s rule, `live.symbols`, `lot_dollars`, the per-fund,
  total and group caps, `max_open_dollars` and `session_start`..`disarm_at`. It does not mirror settled
  cash, the drawdown breaker, broker fills, the halt flag, the arm state or resting-buy order across
  several funds (paper has no resting orders).
- **The planner (`orders.plan`)** is pure: it takes the live block, the arm's rule, each fund's
  reference close, the open lots, the broker's working orders, the day's fills per fund, the funds'
  marks and the time, and returns place, cancel and keep actions per fund. Unarmed it returns nothing.
  - Buys rest at `rules.buy_level`'s levels (the call paper makes) from `session_start`, whole shares
    sized at the level from `lot_dollars`, as extended-hours day limits (`Ext`). Every resting buy is
    cancelled at `disarm_at`. A buy the broker ended the same day is not re-placed that session;
    one the ladder cancelled itself (a moved level, the breaker) is placed again once it is wanted.
  - A buy part-filled and still working has its fills recorded on its `ladder_orders` row, with the tick
    that first saw them (`part_filled_at`). The first plan made 120 seconds or more after that
    (`live_tick.PART_FILL_WAIT_SECONDS`) cancels the rest, reason `part_filled`; once the broker ends the
    order, its shares are a smaller lot with their own sell, whatever `min_shares` says. The level is not
    bought again that session and the missing shares are not chased. The cancel goes out wherever a plan
    is made, also where resting buys are otherwise kept (a halt that keeps them, `breaker_no_mark`, no
    fresh quote, no reference close). A tick that makes no plan sends none. The rule's first tick records
    one `part_fill_cancel` row in `measurement_breaks`; results either side are not pooled.
  - An order whose cancel is pending at the broker (`cancel requested`) is not cancelled again. If it
    reads as working once more, the cancel is.
  - Each open lot has one `GTC Ext` limit sell at its target, placed as soon as the lot is known. A
    changed target (`decay`'s days 31 and 121) or a split changes the order's terms: the old order is
    cancelled and the new one placed on the next run, once the broker no longer lists the old one.
  - Each symbol rests buys up to its own `max_open_lots`, its open lots included. The account's caps count
    open lots only: with no room for one more lot under `max_open_dollars`, `max_open_lots_total` or the group
    cap, every resting buy is cancelled (`over_cap`, one alert) and none placed until a sale makes room, the same
    session too. One more lot is the largest `lot_dollars` among the ladders switched on; a group counts only
    while one of its symbols could still buy, and then stops the whole account. Nothing is stored, so only a fill
    or an edit changes the answer. This outranks a halt that keeps buys and `breaker_no_mark`.
  - Buys that fill together before the next tick can pass a cap, by at most every resting buy but one. The bound is
    each symbol's `max_open_lots` times its lot size, added up, or the settled cash.
  - The shares a part-filled buy has so far count as a lot at their cost. If only they leave no room, every other
    buy goes and it may still fill, as long as the whole of it fits; else its rest is cancelled at once.
  - New buys get the cash rung by rung: the next rung of each symbol in the order of `live.symbols`, then the one
    below. The first tick of these rules records one `cap_on_fills` row in `measurement_breaks`; results either
    side are not pooled.
  - A fund with no reference close places nothing and its resting buys are left alone. The tick latches a fund's
    reference close at the first tick inside `session_start` that has one and plans from it all session;
    a split restatement is applied on top each tick.
  - The drawdown breaker compares the open lots' unrealized result with `drawdown_breaker_frac` of the
    budget, which is `max_open_dollars`. A lot is marked at its fund's bid, or one up to 900 s old when none is
    fresher; a lot with no mark trips it, journalled as `breaker_no_mark` rather than `drawdown_breaker`.
    Either row's detail is what tripped it: the unrealized result and the limit, or the funds with no
    mark. The breaker on figures, the halt flag and `disarm_at` cancel resting buys and place none (the
    halt keeps them when `live.on_halt.resting_entries` is `keep`, except a fund the broker cross-check
    blocks; one that does not read places no buy and refuses the arm); a
    no-mark trip places none and keeps the resting buys, so a quote that comes and goes does not cancel
    and re-place them. None of them touches a sell.
  - A fund with no quote inside the same 900 s takes no new live buy, journalled as a `blocked` row with
    reason `no_fresh_quote`. A resting buy the plan still wants stays; one it no longer wants is
    cancelled as ever. Its sells and the reconcile run as ever. A
    fund with no reference close is reported as `no_reference_close` instead. The gate's first tick
    records one `stale_quote_gate` row in `measurement_breaks`; results either side are not pooled.
    Paper and `live-shadow` keep paper's own 120 s bound (`no_fresh_quote` there too), so live and its
    twin differ only for a quote aged 120-900 s.
  - A lot open past `hospital_alert_days` is an alert, as is a sell for no known lot or a split that
    leaves no whole share. Orders whose client id is not ours are never touched.
  - Splits come in as a factor per fund (new shares per old); the planner restates the lots it is
    given and the reference close and prices every order at the restated terms. The live tick restates
    the ledger itself and passes no factor for lots. A fund in `block_buys` (the positions
    cross-check) takes no new buy and loses its resting buys; its sells are planned as ever.
    `cash_limit` (settled cash, None in a margin account) caps what new buys spend, after the buys
    kept resting.
  - Client ids carry the order's terms, so the same state plans the same ids and the broker's working
    list alone says what is resting. A sell the broker ended unfilled is re-placed with a retry suffix,
    three times at most.
- **The executor (`orders.Executor`)** applies a plan through a broker object handed to it, cancels
  first. Dry-run logs what it would send and calls the broker for nothing. A place whose outcome is
  uncertain stops the remaining places that run. It refuses an unarmed plan.
- **Guard mutants.** The dry-run default, the adapter's refusals (gates that block everything, and a
  buy under the halt flag), the tick's gate check, the arm gate, half days, the drawdown breaker, the
  caps, the part-fill cancel and the orphan sweep each have a `ladder-*` mutant in `scripts/guard_mutants_plugin.py`, run by
  the `guards` CI job when ladder changes and by the pre-bell `guard-mutants` job. The tick's own
  `armed_for == day` check is a second arm guard that the arm gate's mutant does not reach; the unarmed
  tick tests pin it. `ladder-sell-check-dry` holds the dry-run validation calls (the buy's and the sell check's) to the
  broker's dry run. A new live guard adds its own mutant.

## A further real account

`live_accounts.<login>` is a second real account, on another broker login of the suite config's
`broker.logins`. None ships. `live_loop --login <login>` runs every command for it but `--check`, on its own
block, and `/live-ladder-start --login <login>` arms it. Its tick is the main account's, with the differences
below.

- **Its block** is a full live block with its own `enabled`, `gate0_confirmed`, `dry_run`, `arm_persists`, arm,
  funds and limits. Only `SHARED_KEYS` come from `live` when it leaves them out; a limit it leaves out is
  refused, never filled in. `stage` is refused, and so is a `tastytrade.*` key.
- **Its credentials** are the login's own keyring service, with no fallback to the main login's. Its account is
  the ladder's entry there: `run.py account --module ladder --login <login> --set <last4>`. An account another
  real ladder account is designated to blocks everything (the `account.own` gate).
- **Its files** are in `data/ladder/<login>/`, its log is `ladder_live.<login>.log`, its arm record
  `ladder.<login>-live-arm.json` and its key `ladder.<login>`. Neither account's tick reads, marks or removes
  the other's arm.
- **Its reads** are the `cli` reads that take `--live`, with `--login <login>` beside it: its ledger, block and arm
  events. A paper pair's name is refused there. Its paper twin is the paper arm its own `arm` names; the
  live-shadow follower stays the main account's.
- **Its own symbols and caps.** It may list, hold and buy any symbol another account does, and its caps count its
  own lots and buys only. No cap spans accounts, and no account's tick reads another's ledger.
- **What accounts share is said, and stops nothing** (`other_accounts.shared`): each symbol, and each correlated
  group of several, that two real accounts trade, with what their open lots cost together (unknown when a ledger
  does not read). An account counts while it is switched on or holds a lot. A rule that can sell under cost (any
  target but `fixed`) adds a wash-sale line: a loss sold in one account and the symbol bought in another within 30
  days. Shown by `cli check` (`notes`), `--status` (`overlap`) and the arming answer (`overlap`).
- **Its own cash.** On margin it may spend `core.live.cash.own_cash`: the least of its cash balance, its
  withdrawable cash and its equity buying power, less its resting buys. A buy past it waits (`own_cash_short`).
  `borrow: true` stops every buy (`borrow_not_built`). A resting buy is not cancelled when the cash falls later.
- **No short sale.** Unless the broker says the account is a cash one, a fund with fewer shares at the broker than
  in the ledger gets no new sell, nor does any fund while the positions cannot be read (`sell_held_back`, an
  alert). A resting sell stays.
- **`cli check`** names a bad entry, and says once that a `live_total` left in the config is no longer read.
- **The rest of the suite** reads such an account by its key. The watchdog and the upgrade treat its
  standing arm as they do the main one; its job lasts while it is enabled, or off with an open lot or a working
  order; its lots, sales and alerts are announced as `LIVE (<login>)`; an `ldr.` order on its login is
  `ladder.<login>`'s; and manage shows its lots in its own account. The weekly execution report covers no
  ladder account.

## Paper pairs

`live_accounts."alpaca.paper"` runs `live_tick.run_once` on an Alpaca paper account. What it does that the
real account does not is in `paper_pair.py` and behind `live_account.on_paper()`; the real account passes none
of the planner's four pair inputs and plans as if they did not exist.

- **Stages** (`stage`): `dry_run` (default) builds each order and sends none; `trial` sends, and no comparison
  reads it; `on` counts from `start_date`, without which it buys nothing. Each has its own ledger, orphans,
  checks and `ticks.jsonl`; the hold, the tick lock, the log and the published order ids
  (`ladder.alpaca.paper`) are the account's. A stage left behind with a lot or a working order still ticks,
  before the one in force: its buys are cancelled, its sells kept, moved and placed. `on` does not wait for
  `trial` to be empty.
- **No arm.** `live_account.arm_exempt` follows from the account the process was started for, never from a
  config key. The hours `session_start`..`disarm_at` stand in for the arm. `--arm`, `--install-task` and
  `--disarm` refuse.
- **Gates.** `enabled`, `gate0_confirmed`, the module switch, the halt flag, a half day, `start_date`, a stage
  left behind and an unreadable fee rate stop buys only: resting buys are cancelled, and a lot with no sell
  still gets one. No designated account, a bad `arm`, bad limits and two ladder pairs on one account stop
  everything.
- **Order ids are used once.** Alpaca documents a client id as unique, so an order placed again takes the next
  `.rN` over every id the ledger has recorded (`used_ids`). `trial` ids end in `.t`, and a ledger adopts only
  ids of its own stage (`live_tick.own_order`). An order no ledger knows is named by `--check`.
- **Part fills.** An order Alpaca ended part-filled is read by its fills: a buy is a smaller lot, a sale waits
  for a person (`partial_sell_review`). A part-filled buy still working is cancelled as on the real account
  (the planner, above); a part-filled sell still working is left to fill. Alpaca's adapter confirms a cancel
  only of an order that never filled, so its answer to this one is an `order` row and not a `refused` one.
- **Never short.** No new sell goes out for a fund whose shares at Alpaca are fewer than every stage's lots
  together, or could not be read (`live_tick.short_funds`, alert `sell_held_back`). Resting sells stay.
- **A price Alpaca changed** on a resting order (its rule for dividends) is alerted
  (`limit_changed_by_broker`) and nothing is sent.
- **Fees** are Alpaca's published ones (`core.alpaca.fees`, with `broker.alpaca_fees` over them), source
  `modeled_alpaca`. Alpaca rounds a day's sums, so a day's fills are charged in fill order and add up to its
  total. A lot sold has no net until its fee is known. The account pays no dividends.
- **Settled cash** limits nothing on a margin account; one that reads as cash buys nothing.
- **The job** `ladder-live.alpaca.paper` ticks each minute from 08:00 on trading days while the pair is
  enabled or a stage holds a lot or a working order, with `modules.ladder.enabled` on.
- **`--check`** reads the latest session back and passes or names what failed: `window_not_over`,
  `window_not_covered`, `unknown_order`, `positions_unreadable`, `positions_differ`, `no_reference_close`; in
  `dry_run` `nothing_planned`, `not_built`, `order_sent`; when sending `rejected`, `no_sell_resting`,
  `partial_sell`, `buy_left_resting`, `before_start_date`.
- **`cli pair-compare`** reads the `on` ledger, one row per buy level. The real ladder and `live-shadow` follow
  `live` and not the pair's block, so the settings that differ come first. The totals cover sessions the pair
  and paper both ran and are never added together. The pair starts empty, so a side already holding lots
  reaches its cap sooner: its row says `cap`.
