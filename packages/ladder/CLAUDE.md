# cherrypick-ladder

⚠️ **EXPERIMENTAL.** The share dip ladder in paper, on leveraged index funds (TQQQ first): buy a lot
7% down, sell each lot on its own at +4% of its cost, no stop, no time limit. **Paper-only
in practice: the live path is gates, an arm and an order path that ships in dry-run and off** (see Live;
posture: root file). Ledgers: `~/.cherrypick/data/ladder/paper_trades.db` and, for live,
`live_trades.db` beside it.
Off by default: the orchestrator runs `--once` every 60 s on trading days as the `ladder-paper` job once
`modules.ladder.enabled` is set (trade schema `ladder_lot`); the loop gates its own hours.

## Why it exists

A Discord group trades this rule by hand on 3x funds. Item 26 (`research/edge-hypotheses-plan.md`)
judged it on daily bars and it **failed**: a small edge over random entry, lots held for years in a
long fall, and buy-and-hold beating it on index funds. Item 27's `decay` target **passed** as a fix
for the long holds. The user chose to run it in paper regardless, to watch it trade at real quotes.
Nothing here says the rule has an edge.

## The rule (`rules.py`, pure)

- **Reference close:** the previous session's posted close from `stream_summary` (that session's
  `day_close`, or today's `prev_day_close`), never a last trade. No posted close, no buy. Paper reads it
  each tick; the live tick latches it per fund and session at the first tick inside `session_start` that
  has one (`live_db.ladder_reference_latches`, the first latch stands), so a figure the cache changes
  mid-session never moves a resting buy.
  `close_reset` alone reads the latest regular close instead (`paper_loop.close_window`): the
  session's own `day_close`, never `prev_day_close`, latched in `ladder_close_latches` at the first tick
  at or after the close (16:00 ET, 13:00 on a half day) and held until the next close is latched. On its
  own day that field is a running figure, so the latch holds what it read, and a later session records
  the settled close beside it (`posted_close`). While the next close has not posted, the old one stands.
- **Entry rules** (item 26's):
  - `once`: at most one lot a session, at 93% of the reference close.
  - `chain`: with no lot open, the first lot at 93% of the reference close; then each further lot at
    93% of the last lot bought, the same session or later. A sold lot does not move the anchor; an
    empty book resets it.
  - `session`: every session starts again from the reference close, whatever older lots the arm
    holds: its first lot at 93% of the close, its n-th at 93%^n. Each level buys once a session,
    even after its lot sells. The group's posted SOXL fills are this rule.
  - `close_reset` (paper only; the live planner does not implement it): `session`'s steps from the
    latched close, its window running from one close to the next. A level bought before the close can
    buy again after it, and a lot bought after the close and one the next morning are steps of one
    window. Its `position_id` carries the window (the close's session), its `buy_session` the trading
    date. The example ships the arm `close-reset` off: switching it on journals one `arms` break.
- **Target rules:** `fixed` 104% of cost; `decay` (item 27) 104% to day 30, breakeven after the sale's
  fees from day 31, 95% of cost from day 121, in calendar days from the buy session.
- **Rounding:** a buy level rounds down to the cent and a target up, so a rounded limit never fills
  on worse terms than the rule's own number.
- **Size:** whole shares, never more than `lot_dollars`; a lot under `min_shares` is refused.
- **Caps:** `max_open_lots` per arm per fund, `max_open_lots_total` per arm across funds. Each arm
  keeps its own book.
- **A fund's own levels (`levels`, paper only).** An arm may hold its own `drop` and `gain` for a fund
  (`paper_loop.fund_levels`): `levels[fund]`, then the arm's own, then `defaults`. `name_params` lays them
  over the arm with the fund's own sizes, so read an arm on a fund through it. `names.<fund>` takes no
  level. An arm a live block names (`live.arm`, any `live_accounts` entry's) takes none: its `levels` is
  dropped before it is checked and logged, so live, its twin and the shadow read never see one. A value
  outside 0 to 1, or another shape, skips that arm, its held lots unsold until it is mended. No size has
  shown an edge: items 26 and 175 failed every one they tried.
- **An arm's own funds (`symbols`, paper only).** An arm may list the funds it buys (`paper_loop.arm_symbols`);
  with none it buys every one in `names`. `paper_loop.buys_fund` is the one answer to "does this arm buy it",
  for the loop and every reader. A list that is empty or names a fund outside `names` skips that arm, its held lots unsold until it is mended
  (`cli check` names every skipped arm): take a fund out of the lists before `names`. Live
  reads its rule without the list (`paper_loop.live_rule`), and on an arm a live block names a bad one is
  logged and not read, so it can never stop the live tick. A `levels` entry for a fund the list leaves out is
  not read, and `cli check` says so.
- **A lot is always sold.** A fund switched off (`names.<fund>.enabled: false`), taken out of `names` or left
  off an arm's `symbols` takes no new lot, and what a running arm holds of it is still marked and sold.
- **The follower (`live-shadow`, `follows_live: true`).** An arm block holding only the marker is
  paper's twin of live (`paper_loop.follower_params`): each tick it takes the rule of the arm `live.arm`
  names and the live block's funds, lot size, caps and buy window (`session_start`..`disarm_at`), each
  symbol's own where `live.ladders` sets one and never `names`', and also refuses at live's group cap (`group_cap_full`) and dollar ceiling
  (`dollar_ceiling`, open cost plus the new lot at its level). It follows the live block as it reads now,
  unpinned, and trades every session, armed or not; it cannot mirror settled cash, the drawdown breaker,
  broker fills or the halt flag. It is skipped, with why, when it cannot resolve (no valid live block, a
  `live.arm` that is not a rule arm, live funds outside `names`, or a value of its own in its block); a
  lot on a fund live left still sells. `live.arm` can never name it. Its first session journals one
  `arms` measurement break, and so does its first with a symbol's own settings. Ships off in the example.

## What paper adds, and says

1. **Fills are resting limits read off one quote a minute.** A buy fills when the ask
   is at or under its level, a sell when the bid is at or over its target. The fill is the limit
   when the price crossed it since the previous tick (the order was resting as the market moved
   through it), and the market (ask or bid) when the market was already through it: a gap into the
   session, or an order placed under water. A lot is sized at its level and costs its fill; its target is worked from the fill.
   Slippage is zero by construction, and a touch shorter than a tick is missed.
2. **A lot can be bought and sold in the same session, and a sold lot frees its slot at once**, as a
   live account's would. Item 26's daily replay allowed neither; the group's own fills do both.
3. **Hours are tastytrade's equity day, 08:15 to 20:00 ET**, but the stream cache only holds quotes
   while the streamer runs: 08:45 to about 20:00, and overnight too for the funds in the streamer's
   `overnight_symbols`. Nothing fills overnight, even on a fund the broker trades overnight. Outside the
   loop's hours `summary` marks a held lot at its fund's overnight bid when the cache has a fresh one
   (`analytics.overlay_mark`, 900 s), for display only: the loop and the recorded marks never read it. The
   live breaker alone marks a held lot at a cache bid up to that old when none is fresher
   (`live_tick.plan_inputs`); with none, it trips as `breaker_no_mark`: no new buy, and the resting buys stay. A fund of
   `live.symbols` with no quote inside the same 900 s takes no new live buy (`no_fresh_quote`); a resting
   buy still wanted stays, one no longer wanted is cancelled, and its sells are planned as ever. **On an NYSE early close (13:00 ET) the ladder takes no new lot, all day,
   extended hours included**: paper records `half_day_no_entries` for each arm and fund, and the live
   planner places no buy and cancels the resting ones (a `new_buys` gate, `session.half_day`). Held lots
   are still marked and sold, and their resting sells stay. `force` trades a half day for testing.
4. **The group's 18-day "trade hospital"** is counted, never acted on: `summary` reports lots sold
   within 18 days and open lots older than 18. The group writes covered calls on those; at lot sizes
   under 100 shares that is not possible, and nothing here does it.
5. **The group's first lot comes from a chart signal** bought at the next open; that signal is
   unknown, so paper uses item 26's rule for every lot.

## The money layout

A position is one lot. Signed cash flow, whole-position dollars: `entry_value` (the purchase, −) +
`exit_value` (the sale, +) = `gross_pnl`; `gross_pnl` − `fees` − `settlement` − `slippage` =
`net_pnl`. Fees are `core.fees.stock_trade_fee`: the clearing fee on the buy and the sale, the SEC fee and FINRA TAF on the sale.
Settlement and slippage are zero. `exit_reason` is `target_gain`, `target_breakeven` or
`target_floor`.

## Stream needs (`stream_request.py`)

Each fund as an underlying (Trade and Summary) and as a leg (Quote), `nearest_window` false: no option
chain is read. A fund removed from the config stays requested until its last lot sells.

## Layout

`rules.py` (levels, targets, size, money, the loss limit, pure), `provider.py` (read-only cache views), `db.py`
(ledger), `paper_loop.py` (the tick), `stream_request.py`, `analytics.py` (the forward read,
`summary` and `live_summary`: each held
lot's mark (`open_lots`, `source`) and its arm's figures as their sums; the live ledger's held lots are
marked at paper's latest recorded bid, unmarked where none, as the live loop stores no bid; off the
loop's hours either may be the fund's overnight bid, `overlay_mark`), `armwords.py` (each
arm's settings in words for the console's Compare › settings, a fund's own lot size after the arm's),
`cli.py` (status, lots, summary, performance, costs, changes, shadow, day, held, sold, sold-lot, arms, decisions, arm-settings, guide, backfill), `guide.py` (the console's help tab: the settings as the loops resolve them, paper's and live's apart, a part that does not read None with why, and one made-up week worked by `rules`; config only, no ledger), `day.py` (one session as what happened, for the console's today tab:
fills folded across the arms that shared them, each arm's money and its marks at the close, never summed
across arms; the skips at a cap, the quote gaps, the next levels at the close and, once its close posts, the next session's; each arm's worth at the close, on the performance tab's basis, and its next two buys with the limit that holds each back; with `--live` the live
ledger's session, its arm and disarm from the arm journal and paper's twin arm, the follower while one runs, with live's lots and each live fund's day marked from the paper loop's snapshots; read only), `sold.py` (every sold lot, each arm's sold and open sums and the bids while a lot was held, for the console's history tab; read only), `arms.py` (how the arms differ, for the console's arms tab: each rule's whole ladder of levels with what the price reached, the nearest buy and sale, its open lots, and live beside its twin from the later of their starts; built on `day`, `held` and `sold`, read only), `decisions.py` (one session's log, whether the loop saw every minute, and every buy skipped since the start, for the console's decisions tab: paper's from its journal, live's worked out from its steps, its orders and the paper loop's snapshots; read only), `performance.py` (each arm's path to its total by session, how far below its best it fell and what it tied up, for the console's performance tab: the last point is `sold`'s own total, a held lot is marked at the paper loop's last bid of each session, on the terms it had before any later split, and `since` counts as `arms` counts live beside its twin; `--live` is the live ledger as one book, beside its twin; read only), `costs.py` (what fees took, for the console's costs tab: `sold`'s sums with the fees as a share of gross, live's fees by source and side, and live's fills beside its twin's, matched as `pair_compare` matches them; read only), `changes.py` (whether an arm is ahead of the one it changes a rule of, for the console's changes tab: pairs come from the arms' rules, both sides count only lots bought since the later start or a rule change that restarts the count, open lots at `performance`'s marks, read by the suite's rule in `core.changes`; the lots behind each gap, one buy where both arms bought on the same tick; what a falling target has done; and the rule changes on record, live's too; read only), `held.py` (what is held now, for the console's open lots tab: each arm's lots at
`summary`'s marks by fund, how far each is from its target, its lowest recorded bid and next lower target, and the room its limits leave; with `--live` the live lots with their working sells, resting buys and the loss limit; read only), `shadow.py` (the shadow report: each armed day's live buys, dry-run intents or placed orders,
paired by level with paper's twin, the follower while one runs and else `live.arm`'s arm, in `live.symbols`, read-only over both ledgers and outside
the order layer; its docstring has the verdicts), `live_account.py` (which live account the process trades), `live_gates.py`, `live_loop.py` and `credentials.py` (the live gates,
the arm and the commands; none imports anything that trades), `orders.py` (the pure order planner and
the executor over an injected broker), `live_db.py` (the live ledger), `live_tick.py` (the broker
adapter, the reconcile and the tick: the only module that imports the broker seam), `live_checks.py` (pure: the
split entries and the positions comparison).

## Commands

Commands to run the package, its tests and its lint are in [README.md](README.md#commands).

`paper_loop --force` acts outside the hours, for testing only.

`backfill --arm A --date D [--replace] [--dry-run]` is the one command that writes the paper ledger
(`paper_loop.replay_session`). It replays the latest session for a follower that joined late through
paper's own recorded ticks, as `run_once` would have, and touches only that arm's rows of that session.
It holds the paper loop's lock, makes a backup beside the ledger first (`.bak-backfill-<stamp>`) and
journals one `backfill` decision. It refuses a rule arm, an arm that has not joined (no `arms` break),
an earlier session, a day with no ticks, and a session in which the arm sold a lot from before it. Run
it after hours: while it holds the lock, a minute tick is skipped for every arm.

## Live (gates, arm, order layer, tick and ledger; ships in dry-run and off; #1337)

`live_gates.py` (pure: a list of named gates, each with a verdict and a reason), `live_loop.py` (the
commands), `credentials.py` (the designated account's presence), `orders.py` (the order planner and
executor), `live_db.py` (the live ledger) and `live_tick.py` (the broker adapter, the reconcile and the
tick). `live_tick.py` is the only module that imports the broker seam, and it builds the adapter inside
the tick, never at import; a source scan in the tests holds every other ladder file to no trading
import (`orders.py` may import the one pure id reader). The `live` block in the config ships off and
`live.dry_run` ships true. The mechanics of every rule below are in
[docs/reference.md](docs/reference.md); read the entry before changing the live path.

- **Gates:** `live.enabled`; `live.gate0_confirmed` (a human attestation, who and when); the suite's
  `modules.ladder.enabled`; a valid arm record (today's, or a standing one); a designated account; `live.arm` naming an
  enabled paper arm; `live.symbols` non-empty and inside `names`; valid limits. The halt flag and an
  early-close session (`session.half_day`) are reported but block new buys only.
- **Limits** (validated by the `live.limits` gate, enforced by the order layer): `lot_dollars`,
  `max_open_lots` per fund (its resting buys count), `max_open_lots_total`, `max_open_lots_per_group` over
  `correlated_groups`, `max_open_dollars`, `drawdown_breaker_frac` (blocks new buys only) and
  `hospital_alert_days` (an alert, never an action). The gate stays ok when `max_open_dollars` is more
  than the lot caps can ever hold open, and says so in its reason (`live_gates.unreachable_ceiling`).
- **The account's caps are checked on fills.** Each symbol rests its own buys, and they take no room under
  `max_open_dollars`, `max_open_lots_total` or the group cap. Once the open lots leave no room for one more lot,
  the largest `lot_dollars` among the ladders switched on, every resting buy in the account is cancelled
  (`over_cap`) and none placed until a sale makes room (`live_gates.over_cap`; worked out each tick, never
  stored). Buys that fill together before a tick can pass a cap. Never make a resting buy reserve room again:
  the first symbol's would starve the next. Only cash is reserved, rung by rung across symbols.
- **One symbol's ladder** (`live.ladders.<SYMBOL>`) sets `lot_dollars`, `max_open_lots` and `enabled` only. Off, its
  resting buys are cancelled and its sells kept (`ladder_off`), and an arm given meanwhile does not cover it.
- **Arm:** `live_loop --arm --confirm YES` prints `DISCLAIMER.md` and writes the day's record only on
  exactly `YES` while the first three gates hold; `--install-task` is the same without the prompt
  (`/live-ladder-start`). Both need a running supervisor and refuse while the suite halt flag is up
  (arming never clears a halt; one raised later leaves a standing arm and blocks new buys only). `live.disarm_at` (20:00 ET) ends each
  session's buys, and the supervisor job's `disarm_time` must match it. Every arm and disarm is a row in
  `data/live/arm_events.jsonl`.
- **An arm covers the symbols it was given for.** Every arm stamps `symbols`. One listed later takes no buy
  (`not_armed_symbol`, an alert) until the account is armed again, which needs no disarm first; its sells
  rest as before. A record with no stamp covers the symbols its ledger has traded. Never widen a record
  without a YES.
- **Per-day or standing (`live.arm_persists`, guarded, ships false).** Per-day: the record is good for
  its date and `disarm_at` disarms. Standing: an arm given while the key is a literal true is stamped
  `persists` and the `dry_run` it was given under, and holds every trading day until a person disarms
  it; the supervisor runs the job from 08:00 to the cutoff on trading days (`jobspec.ARM_PERSISTS`). It
  stands only while the stamp and the key both hold (`live_gates.standing_arm`). The tick ends it when a
  person switched off `live.enabled`, the attestation or `modules.ladder.enabled` in a suite config that
  read cleanly (`live_gates.switched_off`, `gate_off`; its resting buys are cancelled first; a failed read or
  any other unmet gate only blocks the tick) or when it was
  given in dry-run and `dry_run` is now false (`dry_run_went_live`); the watchdog ends it when
  `modules.ladder.enabled` goes false (`module_disabled`). `--status` reports `arm_persists`,
  `standing`, `standing_reason` and `armed_since`; `armed_for` reads today while the arm stands.
- **Dry-run (`live.dry_run`)** is true unless it is exactly `false`: the executor journals what it would
  send, and the adapter refuses a live placement while the flag is true, whatever the caller passed.
  With `live.validate_dry_run` on, intents (and the sell each buy would lead to) go only to the broker's
  own dry run through `live_tick.dry_run_place`; the sell check never saves a lot, order or position.
- **The tick, in order:** the dead-man's switch (a stale arm record is removed before any broker read);
  the gates that block everything; the orphan sweep; declared splits; the reconcile; then, only armed
  and inside `session_start`..`disarm_at`, the positions cross-check, settled cash, the plan and the
  executor. A broker read that fails is unknown, never zero: it ends the tick or stops new buys.
- **Sells are never cancelled** by the disarm, the halt flag or the breaker. The session-end disarm, the
  breaker and, unless `live.on_halt` says `keep`, the halt cancel resting buys and place none. A disarm by hand
  marks the record `disarming` (`core.live.mark_disarming`), which blocks new buys at once; the tick cancels
  the resting buys whatever `live.on_halt` says and removes the record when none is left. With a live switch
  off (`live_gates.switched_off`) it cancels buys and places nothing, so a late fill is alerted. Switching
  the whole module off in the suite config stops the tick, so that cancels nothing: disarm first. A buy
  part-filled and still working has its rest cancelled after `PART_FILL_WAIT_SECONDS`, so its shares become a
  smaller lot with a sell; its level is not bought again that session. A partly sold lot is alerted and
  planned nothing until a person looks.
- **Nothing is adopted silently.** Splits come only from `live.splits`; broker shares above the ledger
  are the person's and never adopted; a shortfall or suspected split stops that fund's buys. In a cash
  account new buys spend only settled cash (`core.live.cash.settled_cash`). Orders without an `ldr.`
  client id are never counted or touched.
- **The live ledger (`live_trades.db`)** is its own file, never resolved from `LADDER_DB_PATH`, uses the
  money layout with broker fills and fees (`fees_source`), and never stores an account number.
- **Readers are pinned.** The orchestrator's notifier matches journal rows' `mode`, `symbol` and `reason`
  (pinned in `test_live_splits.py`), and the console reads `--status` through `ladderLiveBridge.ts`:
  changing either shape means changing the reader in the same PR.
- **The planner (`orders.plan`) is pure; the executor cancels first**, stops after an uncertain place and
  refuses an unarmed plan. Client ids carry the order's terms; an unfilled sell is re-placed three
  times at most.
- **Paper pairs (`live_accounts`, none ships).** An entry keyed by an Alpaca account name is a full live
  block of its own (`live_account.config_view`); only `session_start`, `disarm_at` and `splits` come from
  `live` when it leaves them out. `live_account.activate`
  names the process's account, and its files and adapter (`live_tick.make_broker`) follow; the `live` block
  is always tastytrade's. `paper_pair.py` wraps the same `run_once`: stages with a ledger each, no arm (the
  real arm record is never read, written or removed), and gates that stop buys only. What may be sent follows
  the ledger being worked on (`live_account.sends`), never the config's stage. Rules in
  [docs/reference.md](docs/reference.md#paper-pairs); `pair_compare.py` sets it beside live and `live-shadow`.
- **A further real account (`live_accounts.<login>`, none ships) runs the same `run_once`**, keyed by broker
  login, with its own credentials, designation, arm record (`live_account.arm_key`, never the module's name) and
  files; only `SHARED_KEYS` come from `live`. **Each account has its own symbols and its own caps**: no cap spans
  accounts, and no tick reads another account's ledger. Two accounts on one symbol are allowed and advised against
  (`other_accounts.py`, words only); two on one broker account are blocked (`account.own`). It spends its own cash
  only, and on margin places no new sell for a fund the broker holds fewer shares of than the ledger. Rules in [docs/reference.md](docs/reference.md#a-further-real-account).
- **Guard mutants.** Every live guard has a `ladder-*` mutant in `scripts/guard_mutants_plugin.py`, run
  by the `guards` CI job and the pre-bell `guard-mutants` job. A new live guard adds its own.

## Boundaries

Measurement-affecting changes (the drop, the gain, the hours, the fill test, the caps, the arms) go
to a declared boundary with a `measurement_breaks` row. The live tick journals a sizing edit itself, one
`live_limits` row in the live ledger dated the session it first sees it (`live_tick.note_limits_break`);
a second edit the same day is recorded the next day, one row per date and key.
Paper journals an edit to an arm's `levels` the same way, one `levels:<arm>` row (`paper_loop._note_levels`).
It re-prices the lots that arm holds on the fund, and starts that arm's count again and no other's.
An edit to an arm's `symbols` is one `symbols:<arm>` row the same way (`paper_loop._note_symbols`), with the
funds before and after. An arm's first list writes one too; where it lists the funds the arm bought already,
both sides are the same and no count starts again. So list the running arms' funds before `names` gets a new
one, or every arm buys it.
Its first tick with the stale-quote gate journals one `stale_quote_gate` row the same way
(`live_tick.note_stale_gate_break`), and its first with the part-fill cancel one `part_fill_cancel` row.
