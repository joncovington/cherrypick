# Going live safely

Everything in the suite is paper unless you deliberately turn live trading on. This page explains what
"live" means here, the locks that stand in front of it, how to arm for a day and how to stop. Read it
all before you arm anything.

Only MEIC has a live loop that ships on. Flies and bwb have live code too, but both are retired and
switched off, and their live loops refuse to arm while the module is off. The ladder has a live path
too; it ships in dry-run and off, and its arm can stand every trading day until you disarm it when the
guarded `live.arm_persists` is true. Earnings has a live path that ships off and sends no order yet; its
arm can stand the same way. Every other module is paper-only or read-only. The rest of this
page is about MEIC.

## What live means here

Live means **real orders, to your real brokerage account, with real money, that cannot be undone**. When
MEIC's live loop is armed it places four-leg iron condors on one index symbol for you, and it manages
their stops and settlement. Software fails: a stale quote, a broker outage or a bug can cost money in
ways no limit prevents. The caps, the breaker, the halt flag and the YES prompt reduce accidents. They
do not make trading safe.

[DISCLAIMER.md](../../DISCLAIMER.md) at the top of the repository is the full text. It is printed in
full every time you arm, and by arming you accept it. Read it once now, in particular the sections
"Live trading places real, irreversible orders" and "Paper and simulated results are not actual
trading". You alone are responsible for every order and every loss.

## The locks, in the order they stand

Live trading is behind several separate locks. All of them must be open at once.

1. **The module's master switch.** `enable_live_trading` in `~/.cherrypick/config/meic.json` is `false`
   until you set it to `true`.
2. **The module's live gate.** In the same file, the `live` block needs `live.symbol` (the one symbol it
   trades) and `live.gate0_confirmed`. The second is a sentence you write yourself, naming who attested
   and when, for example `"owner 2026-01-15"`. It records that you looked at the paper results first.
   It is empty until you fill it, and an empty one stops everything.
3. **Written kill criteria.** `live.kill` holds the arm's drawdown and losing-streak limits, written
   down and dated before it trades. With none, or with limits that have been crossed, new entries are
   refused. Crossing them never closes anything; it shrinks and then stops new entries.
4. **A designated account.** The suite trades only in the account you have designated, and refuses if
   none is. See [the account designation](#the-account-designation).
5. **The per-day arm.** Even with every lock above open, nothing opens a new condor until you arm for
   **today**. The arm lasts one trading day.
6. **The halt flag.** While it is up, no new live entry is placed, whatever else is open.

**`live.dry_run` is a lock of its own, and it ships closed.** With it `true`, which is also what a
missing key means, an armed day builds each new condor and preflights it against your real account, and
sends none: nothing is placed and the live ledger is untouched. Only the literal `false` sends entries.
It governs new entries alone. A book the loop already holds is still confirmed, stopped, force-closed
and settled live, because a close must always get through. Each further login has its own key.
The arming readout says when it is `true`.

The settings editor and the console's Config page cannot change the guarded live fields (the master
switch, `live.symbol`, `live.gate0_confirmed`, the caps and the breakers). You edit them by
hand in the file, on purpose: they should not move by accident.

The one exception is `live.arm`, the arm MEIC's live loop runs. The general editor still refuses it. It
has its own guarded operation (`set_live_arm`, MEIC's main login only), which changes that one key and
nothing else, and only when you type `CHANGE ARM`, the arm is in the registry and has a paper twin, and
the loop is flat and settled: not armed today, no open condor, no working order, nothing unsettled.
The change is journaled in the arm journal and takes effect at the next arming; it arms nothing. The
console offers it on Config's `live` tab; the ladder's arm and another login's are still edited by hand.

Other limits sit inside the live block. `live.max_structures_per_day` caps new condors a day (1 if you
set nothing). `live.max_open_bp_dollars` caps the buying power the open condors may use.
`live.daily_loss_halt_dollars` stops new entries once the day's gross loss reaches that amount. The
shipped example sets it to 200; with it unset, the arming readout warns you. Live quantity is capped at
one contract per condor, and the loop refuses to arm if the config asks for more.

## Confirm the credential can trade

The suite holds one OAuth grant. A grant created with the `read` scope alone can read the account and
cannot place an order: the broker refuses every order, a dry run included, with `403 Token has
insufficient scopes`. When you create the grant at my.tastytrade.com (Manage → My Profile → API →
OAuth Applications → Manage → Create Grant), it must include **`trade`** as well as `read`.

Sessions ask the token endpoint for `read trade`. A grant without `trade` is detected and falls back
to a read-only token, so nothing places. The console reports the detected scope when it starts: a
read-only grant shows a warning in its top bar.

The order path the live loop actually uses is exercised by MEIC's dry-run smoke, during regular
trading hours. It prints a real 0DTE condor, asks for `DRY-RUN`, and places nothing:

```bash
python -m cherrypick.meic.live_smoke --symbol SPX --wing_width 10
```

Add `--deploy_limit_pct 50` to see the account deploy governor's verdict at 50% of capacity. It
applies to that dry run only and leaves `account_deploy_limit_pct` in the config as it is.

To have it run by itself each trading morning, copy the `live_smoke` block from
`packages/orchestrator/config.example.json` into `modules.meic.paper` in `~/.cherrypick/config.json`
and set `enabled` to true (it ships false), then restart the supervisor. The supervisor then runs the
same smoke at 09:45 ET with `--yes`. A failure reaches you as a scheduled-job notice with the reason.
Nobody looks at the broker after an unattended run, so the manual checks it prints are yours to do
when you want them.

A pass means the grant can trade and the order construction is accepted. On `403 Token has insufficient
scopes` the stored grant is read-only: create one with `trade` and store it again with
`python -m cherrypick.core.auth setup` (blank keeps the client secret).

## What the per-day arm does

Arming writes an **arm record** for today, `~/.cherrypick/state/meic-live-arm.json`. The orchestrator's
supervisor runs the `meic-live` job once a minute, and the record is what lets that job open new
condors. Three things follow.

- **It lasts one day.** The loop disarms itself at `live.disarm_time` (17:00 ET by default). A record
  that is not today's is deleted at once. Tomorrow you arm again.
- **It needs the supervisor.** Without a running supervisor, nothing would tick, so arming is refused.
- **It opens no other lock.** Arming does not flip the master switch or write the live gate. It only says
  "today, yes".

Once armed, inside the entry window the loop looks for a condor that clears the live gates (IV rank,
GEX, distance from the money, VIX and ATR pauses). If one fits under the buying-power cap with
what is already open, it places a four-leg limit order on `live.symbol` (with `live.dry_run` true it
preflights that order and sends nothing). A fill is recorded only when the broker confirms it.

### What runs when you are not armed

Not armed does not mean not running. On every trading day, from the open to the disarm cutoff, the
`meic-live` job still ticks. If the book holds a condor or a pending order, the unarmed tick
**manages it**: it confirms fills, polls and sends stops, force-closes where the rules say to, and settles
on the official closing print. What it will not do is open anything new; entries are refused as
`not_armed`. If the book holds nothing, the tick ends without calling the broker.

This is why disarming mid-day is safe. It stops new condors and leaves the ones you hold under their stops.

Turning `enable_live_trading` off is different and dangerous: it stops management too, and nothing at
the broker is touched. While positions are held the watchdog calls that CRITICAL. To stop new trades and
keep managing, use the halt flag or disarm. Never use the master switch.

## The account designation

The suite trades live only in the account you designate, never "the first account on the login". With
none designated, the live loop and the broker command refuse.

Run the wizard once (it asks for your tastytrade login, then the account, then optional webhooks):

```bash
python packages/orchestrator/run.py connect
```

To list, set or clear the designation yourself:

```bash
python packages/orchestrator/run.py account
python packages/orchestrator/run.py account --module meic --set 0000
python packages/orchestrator/run.py account --module meic --clear
```

`--set` takes the last four digits of the account or its index in the list. The suite shows accounts
masked, as `****0000`, everywhere. `account` changes configuration only; it places nothing.

`--set` and `--clear` refuse while a live loop that account reaches is armed for today or holds a
position or a working order. MEIC's main account manages its book even when it is not armed, so a
disarmed loop with an open position still refuses. There is no override: change the account once the
loop is disarmed and the book is flat. The suite-wide account is checked against every module that
inherits it, and a second login's account against that login alone. If a loop's status cannot be read,
the change is refused too, and the message says why. The console's account step gets the same refusal.

## A second tastytrade login

The main live account of each module stays on the login you connected first. Another tastytrade
login (one holding a margin account, say) can be added so the suite reads its accounts too: positions,
balances, reconcile, manage's evaluation, the console's Live pages and the order alerts. Nothing
trades it until you give MEIC or the ladder an account there, below.

```bash
python packages/orchestrator/run.py connect --login margin
python packages/orchestrator/run.py account --login margin
python packages/orchestrator/run.py supervise --restart
```

`connect --login` asks for that login's OAuth client secret and refresh token (hidden; stored in its own
keyring entry, `cherrypick-broker.margin`), checks the connection, then asks for a label and whether
manage should evaluate its accounts. Say yes for an account you trade by hand: its positions are then
expected, not reported as drift. It adds the login to `broker.logins` in `config.json`, backing the file
up first. Pick a generic name (`margin`, `ira2`), never your tastytrade username or account digits: it
appears in file names, job names and notifications. An account on that login is shown as
`margin ****0000`.

Restart the supervisor so the login's order-alert service (`account-alerts.margin`) starts. If the
login holds more than one account, add `"alerts_account": "<last 4>"` to its `broker.logins` entry to
say which one the service watches. `account --login` on its own lists the login's accounts. A login
whose token stops working shows as that login's REST read failing in the watchdog, and its accounts as
unread; the main login carries on. To remove it, delete its entry from `broker.logins` and run
`python -m cherrypick.core.auth remove --login margin`.

### Trading MEIC in the second login

MEIC can trade a live account on that login too, beside the main one. Add an entry for the login under
`live_accounts` in `~/.cherrypick/config/meic.json`, by hand: it is a full live block of its own
(symbol, arm, `gate0_confirmed`, `max_open_bp_dollars`, `wing_widths_by_symbol`,
`max_structures_per_day`, `daily_loss_halt_dollars`, `kill`, `resting_stop`). Nothing that sizes or
permits a trade is copied from the main `live` block; only `disarm_time`, the entry window and `on_halt` are.
The Config page cannot add, change or remove one.

It trades only when all of these hold: `enable_live_trading`, the entry's own `enabled`, its gate-0
line, kill criteria derived for its arm on its symbol, a designated account on that login, and that
day's arm:

```bash
python packages/orchestrator/run.py account --module meic --login margin --set 7777
python -m cherrypick.meic.live_loop --status --login margin
python -m cherrypick.meic.live_loop --arm --confirm YES --login margin
```

(or `/live-meic-start --login margin`). Its loop runs as the supervisor job `meic-live.margin`, with its
own ledger (`data/meic/margin/meic_trades.db`), kill latch, arm record, fee reconcile and catch-up
settlement; a fill there wakes that job only. The job exists while the entry is `enabled` or its ledger
holds a trade, so an account switched off before it ever traded has no job at all. A margin account under $25,000 opens no new IC while
fewer than `pdt_reserve_day_trades` (default 2) day trades remain, since stopping both sides of one
IC can take two; a frozen, closing-only or margin-call account opens nothing. Arming warns when the
main account trades the same index (SPX beside XSP is one directional bet in two accounts).

### Trading the ladder in the second login

The ladder can trade a second real account the same way, with its own symbols and its own caps. In
`~/.cherrypick/config/ladder.json`, by hand, add an entry for the login under `live_accounts`. It is a full live block
of its own: `enabled`, `gate0_confirmed`, `dry_run`, `arm_persists`, `arm`, `symbols` and every limit. A limit you
leave out is refused, never copied from `live`.

Then choose its account, check it and arm it. It needs its own `YES`; the main account's arm does not cover it:

```bash
python packages/orchestrator/run.py account --module ladder --login margin --set 7777
python -m cherrypick.ladder.cli check
python -m cherrypick.ladder.live_loop --status --login margin
python -m cherrypick.ladder.live_loop --arm --confirm YES --login margin
```

(or `/live-ladder-start --login margin`). Leave its `dry_run` true for the first sessions: it then records the
orders it would send and sends none.

An arm, here or on the main account, covers the symbols listed when you gave it. If you add one later, the ladder
buys none of it and alerts you until you arm again. You don't need to disarm first. `--status` lists the added
ones under `arm_symbols`, as `new`.

**Several funds in one account.** Each fund in `symbols` rests its own buys, up to `max_open_lots` of them, and the
account's caps are checked as they fill. Once one more lot would not fit, the ladder cancels every resting buy in
that account and alerts you; they return when a sale makes room. Several buys can fill at once, in a gap down for
example, and pass the cap: at worst every fund fills all its lots. With $300 lots and a $1,200 cap, two funds at 2
lots each can't pass it; at 4 each they could reach $2,400. Give one fund its own size under `ladders`, as in
`{"SOXL": {"lot_dollars": 150, "max_open_lots": 2}}`, or stop it with `"enabled": false`: its buys are cancelled and
its sells stay.

The accounts trade apart: each buys its own symbols up to its own caps, and nothing caps the two together. They may
trade the same symbol, but one fall then hits both. `cli check`, `--status` and arming name what they share and what
it costs in all. If you pick a rule that can sell at a loss, they also warn of wash sales: a loss sold in one account
is disallowed when the other buys that symbol within 30 days, and for good when the buyer is an IRA.

The second account spends only its own cash, never borrowed money. If you trade in it by hand too, a ladder buy
already resting there is not cancelled when your cash falls. The halt flag stops new buys in both.

In the console the second account has its own card on the Live page, named `ladder.margin`, with its masked
account and its own arm switch. On the ladder's pages in live mode, pick the login beside paper and live; every
live tab then reads that account. The Live page's `Net today, all loops` counts every real account, so it takes in both. In the terminal,
`python -m cherrypick.ladder.cli summary --live --login margin` reads it.

### Practising on an Alpaca paper account

A **paper pair** runs MEIC's live loop against an Alpaca paper account: the live gates, order handling
and settlement, with simulated fills and no money. Quotes and settlement prints still come from your main
tastytrade login. It is off until you do all of this:

1. Store the key and choose the account:

   ```bash
   python -m cherrypick.core.alpaca key set
   python -m cherrypick.core.alpaca designate
   ```

2. Name the account in `~/.cherrypick/config.json`, under `broker.accounts`: `"alpaca.paper": {}`.
3. Add `"alpaca.paper"` under `live_accounts` in `~/.cherrypick/config/meic.json`, by hand. It is a full
   live block, as for a second login, with `stage` in place of `dry_run`.
4. Set the entry's `enabled` to true.

**It then runs every trading day without being armed**, whatever `enable_live_trading` says. Its own
limits, kill criteria and entry window hold, and the halt flag stops its new entries. Setting `enabled`
to false stops them too; what it holds is still closed and settled.

Move through the stages one at a time, reading the check after a session of each:

| `stage` | What it does |
|---|---|
| `dry_run` (the default) | builds each order and sends none |
| `trial` | sends orders to Alpaca paper; its trades count for nothing |
| `on` | the same, and trades count from `start_date`, which it needs |

```bash
python -m cherrypick.meic.live_loop --status --login alpaca.paper
python -m cherrypick.meic.live_loop --check --login alpaca.paper
python -m cherrypick.meic.cli pair-compare --login alpaca.paper
```

`--check` says what went wrong in the latest session. `pair-compare` sets the pair's trades beside
paper's `live-shadow` and the main live account's.

If an order fills only in part, the pair opens nothing more and sends nothing to fix it. Close what is
left at Alpaca, then tell it what the trade made or lost before fees:
`live_loop --acknowledge <condor id> --pnl <dollars> --login alpaca.paper`. No notification is sent for a
paper pair, so look at `--check`.

Alpaca's paper account charges nothing, so the pair records Alpaca's
[published fees](https://files.alpaca.markets/disclosures/library/BrokFeeSched.pdf). If Alpaca changes a
rate before the suite does, put the new one under `broker.alpaca_fees` in `~/.cherrypick/config.json`.

**The ladder can run a pair too**, on the same paper account. Do steps 1 and 2 once, then put the entry under
`live_accounts` in `~/.cherrypick/config/ladder.json`. The stages are the same, and so are the commands:

```bash
python -m cherrypick.ladder.live_loop --status --login alpaca.paper
python -m cherrypick.ladder.live_loop --check --login alpaca.paper
python -m cherrypick.ladder.cli pair-compare --login alpaca.paper
```

It differs from MEIC's in three ways. Switching it off, or the halt flag, cancels its resting buys and leaves
its sells working, since a lot has no stop and no time limit. Moving to the next stage does not wait for the
last one to be empty: old lots keep their sells and never count. A buy that fills only in part becomes a
smaller lot, while a sale that ends part-filled waits for you, as on the real account. It touches nothing of
the real ladder's, its arm included.

## Ways to arm

All of them write the same arm record and run the same checks. None is easier to get wrong than another.
Each starts by asking the loop whether it is ready.

### With Claude Code: `/live-meic-start`

From the repository root, in Claude Code, on a trading day:

```
/live-meic-start
```

The command reads the loop's status, then **tells you in plain words** what it is about to do before it
asks you anything. It reports:

- whether it is ready to arm, and each blocker if not (in which case it stops and asks nothing);
- the symbol, the arm it trades, the entry window, the buying-power cap, the condor count cap, whether
  per-side stops are on, the stop ratio and the daily-loss breaker;
- open positions, pending orders, today's entries and whether the breaker has tripped;
- whether the halt flag is up, and whether the supervisor is running.

It then prints the disclaimer and asks for a fresh, explicit **YES**. An earlier YES, in this
conversation or any other, covers nothing. Anything but YES cancels with nothing done. If the halt flag
is up, the command stops before asking: arming never clears a halt, so you clear it yourself first (see
[the halt flag](#the-halt-flag)) and run the command again. After a YES it arms, checks the result and tells
you the armed-for date, the entry window, the self-disarm time and where to watch the log
(`~/.cherrypick/logs/meic/meic_live.log`).

To disarm early: `/live-meic-start --stop`.

### Without Claude Code: the command line

Each live module's loop arms from a terminal. Activate the suite's virtual environment first (see
[QUICKSTART.md](../../QUICKSTART.md)), then look at the status:

```bash
python -m cherrypick.meic.live_loop --status
```

It prints JSON and makes no broker call. Read `arm_ready` first. If `ready` is `false`, the `blockers`
say exactly why, and arming will refuse until you fix each one. The `warnings` are things you may
proceed past but should understand. Then arm:

```bash
python -m cherrypick.meic.live_loop --arm --confirm YES
```

This prints `DISCLAIMER.md` in full. It arms nothing unless the confirmation is exactly `YES`, in
capitals. Without `--confirm YES` it prints the disclaimer, says it armed nothing, and exits. To disarm:

```bash
python -m cherrypick.meic.live_loop --disarm
```

While the halt flag is up the command line refuses to arm, as the slash command and the console do:
it prints the refusal, exits 1 and writes no record. Clear the halt first (see
[the halt flag](#the-halt-flag)), then arm. `--disarm` works whether or not the halt is up.

One thing differs from the slash command: `--install-task`, the flag the slash command uses after its
own YES, prompts for nothing. Never type it yourself to skip the disclaimer.

The flies, bwb and ladder loops have the same `--arm` and `--disarm` flags. While those modules are off, which
is how they ship, `--arm` refuses and writes nothing.

## The halt flag

The halt flag is the suite-wide stop for new live entries. It is a file, `~/.cherrypick/state/halt-live.flag`.
Its presence is the signal; its contents are ignored. Every live loop checks it each tick.

- **Raise it** with the **Halt live entries** button at the top of the console's Config page (one
  click), or by creating the file yourself.
- **It stops new entries only.** A condor already open keeps its stops and is force-closed and settled
  by the usual rules. Halting closes nothing.
- **MEIC checks it again before it hands an entry to the broker**, so a halt raised earlier in a tick stops that
  entry too. One raised in the last moment, while the broker is checking the order, can still miss it.
- **An entry order already resting at the broker** follows the module's `live.on_halt.resting_entries`,
  read on the loop's next tick:

  | Module | Shipped | What a halt does to a resting entry |
  | --- | --- | --- |
  | MEIC | `keep` | It stays until it fills or the day ends. A fill is managed as usual. Cancel it in your broker if you don't want it. |
  | Ladder | `cancel` | Its resting buys are cancelled. |
  | Earnings | `cancel` | It sends no real order yet, so there is nothing to cancel. |

  Set it by hand in the module's config: `cancel` or `keep`. No value makes a halt touch a stop, a sell or
  a close, or lets a new entry through. A value that doesn't read blocks arming and new entries. The retired
  flies and bwb don't read it, and a halt cancels nothing of theirs.
- **It acts only through a running loop.** With the supervisor down, the loop disarmed or the broker
  unreadable, the flag cancels nothing, so check your broker.
- **Clear it** with "Resume live entries..." on the Config page: type `RESUME LIVE` exactly. That
  typed step is the only way to clear it: arming refuses while it is up. Clearing it does not arm
  anything; the locks above still decide whether the loop trades.
- The orchestrator's watchdog can raise it too, as a backstop after a failed self-disarm. If it is up
  when you did not raise it, find out why before clearing it.

When in doubt, halt first. Halting is free and reversible.

### From the console: the Live page's switches

A third way to the same record, **off by default**. Set `"live_arming": true` in
`~/.cherrypick/config/console.json` and restart the console. Each live loop's card on the Live page's
`today` tab then has an "Armed for today / Not armed today" strip with a switch: MEIC's, each further MEIC
login's, the ladder's and earnings'. A standing arm (the ladder's or earnings') reads "Armed until switched
off", with the time its buys or entries end each session, and stays armed past that time; switching it off
says it ends the standing arm. A loop whose module or live switch is off, or a login that is not enabled,
shows a locked switch with the reason; flies and bwb are retired and show none. With the setting off or absent, the cards are
exactly as they were and the console cannot arm anything.

This is the one place the Live page writes. It does not arm by itself: it runs the same
`python -m cherrypick.meic.live_loop --arm --confirm YES` (or the ladder's, or earnings', or with `--login <name>` for a further login) that you would type, so the
module's own checks and refusals apply unchanged.

1. **Switch on.** The switch does not move on a click. A dialog opens and first asks the loop's own
   readiness, the way `--status` does. If it is not ready you see only its blockers, in its own words,
   and nothing to confirm. If it is ready you see what the loop will trade (the account, `****1234`, the
   symbol and arm, the entry window, the condor cap, the buying-power cap, whether per-side stops are on,
   when it self-disarms, the daily-loss breaker, today's open and pending counts, whether the supervisor
   is running), then `DISCLAIMER.md` in full, read by the server and never shortened, then a box for the
   word `YES` in capitals. The box starts empty every time, and the server checks the word again. For the
   ladder and earnings the dialog says whether it is in dry-run (it places nothing) or live, and, when the
   arm would stand (`live.arm_persists`), that the arm stands every trading day until you switch it off rather
   than for today only.
2. **It runs on the server.** After the YES the console answers at once and finishes the arm in the
   background: the arm record is written, the supervisor gets up to a minute to enable the job, and the
   loop is checked the way the slash command checks it (armed for today, and for MEIC its own job,
   `meic-live` or the login's, enabled with a future next run). You can leave the page. An amber dot stays on Live in the rail until it finishes,
   and a notice appears on whichever page you are on. A failure says what the loop reports. If the record
   was written but the supervisor never started the job, it says the loop **is armed** and nothing is
   ticking yet; switch it off, or fix the supervisor.
3. **Switch off.** A plain confirmation, then `--disarm`. It stops new entries and places no order; what
   the loop holds stays managed. A standing arm ends for good: the next one needs a fresh YES.

As on every arm route, **the console never clears the halt flag.** While
it is up the switches are locked ("Clear the halt first. Arming never undoes a halt.") and the server
refuses an arm, but an armed loop can still be switched off. If anything the dialog showed changes
before you confirm (a new open order, the halt raised, readiness lost), the server refuses and shows the
fresh readout. Every confirmation is used once and expires after ten minutes. The arm journal records the
module's own actors (`live-meic-start` for an arm, `live-loop-disarm` for a disarm), because neither
command takes an actor argument.

## How to check you are armed

- **Live page, `meic` tab.** The header chip reads `meic · ARMED · <symbol>` when today's record is valid
  and `meic · not armed · <symbol>` when it is not. It reads `HALTED` in place of those when the halt
  flag is up, and `stale arm` for a record that is not today's. The Live `today` tab shows the same
  state as a count, such as `1 armed`. See [live.md](live.md).
- **The loop's own status.** `python -m cherrypick.meic.live_loop --status` shows `armed_for` (today's
  date when armed), `halt_flag`, open positions, pending orders and `entries_today`.
- **The scheduler.** `python packages/orchestrator/run.py status` should list the `meic-live` job as
  enabled with a future `next_run`.

## How to stop

| You want to | Do this | What happens to what you hold |
| --- | --- | --- |
| Stop new condors for today | `/live-meic-start --stop`, or `python -m cherrypick.meic.live_loop --disarm` | Open condors are still managed until the disarm cutoff. A resting entry order at the broker is **not** cancelled; a fill on it is still confirmed and managed, or you can cancel it in your broker. |
| Stop the ladder | `/live-ladder-start --stop`, or `python -m cherrypick.ladder.live_loop --disarm` | It buys nothing new at once. The next tick, within about a minute, cancels its resting buys, whatever `live.on_halt` says, places the sell of one that filled meanwhile, and then ends the arm. You get an alert if a buy still rests after five minutes. Open lots keep their sells at the broker, but a sale is not recorded until you arm again. |
| Switch the ladder's live trading off (`live.enabled`) | Set it to false in the ladder's config | The next tick cancels its resting buys and places nothing. If one filled meanwhile you get an alert, because its lot has no sell. |
| Stop new condors everywhere | The halt flag | The same: open condors keep their stops. A resting entry is left too, unless `live.on_halt` says `cancel`. |
| Stop every module and service | `uninstall.cmd` or `./uninstall.sh` | The suite stops managing. Anything open at the broker stays open, so close it yourself first. |

A condor still held after the cutoff is settled by the hourly `settle-overdue-live` job at that day's
official close. You can also settle a session by hand:

```bash
python -m cherrypick.meic.live_loop --settle --date 2026-01-15 --price 5000.00
```

Use the official closing print for `--price`, not an estimate.

## Start small, and watch the first days

- **Start with the smallest size.** Live quantity is one contract, and `live.max_structures_per_day`
  defaults to 1. Keep `live.max_open_bp_dollars` and the daily-loss breaker low. Do not lift the count cap
  to `null` or raise the buying-power cap until you have watched many sessions.
- **Arm on a day you can watch.** Be at the screen for the first entries. Check the `meic` tab on Live and
  your broker's own platform against each other.
- **Compare live with the paper `live-shadow` arm.** MEIC runs a paper arm named `live-shadow` that
  follows the live settings exactly, so it is live's paper twin. Open `/meic` and look at `arms`. A live
  condor should look like what `live-shadow` did that day. If live takes trades `live-shadow` would not, or
  the reverse, find out why before you do anything else. Remember that paper is an upper bound: live fills
  are usually a little worse. See [reading-results.md](reading-results.md).
- **Check that fees reconcile.** Each morning the `meic-fee-reconcile` job writes the broker's actual
  fees onto settled live condors. To see what it would change, without writing anything:

  ```bash
  python -m cherrypick.meic.fee_reconcile
  ```

  Add `--apply` to write. If the recorded fees and your broker's statement disagree, stop and sort it
  out. Live net is only as honest as its fees.
- **Don't change settings mid-session.** Changing a gate, a stop or the entry window starts a new
  measurement. Make the change, then give it a fresh run before comparing with the old one.

## When something looks wrong

- Raise the halt flag first. Then open the Live `meic` tab and the broker's own platform.
- A condor open at the broker but unknown to the suite, or the reverse, shows up as a mismatch in the
  watchdog's `live-positions` check. The loop refuses new entries while it sees an order it cannot match.
  Resolve it in your broker, then run `--status`.
- `python packages/orchestrator/run.py doctor` lists what is not ready, in plain words.
