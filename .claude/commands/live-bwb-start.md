---
description: Arm (or disarm) the bwb LIVE trading loop for TODAY, gated behind a required literal YES confirmation
argument-hint: [--stop]
---

Arm the bwb live loop for today — real money, real SPX orders, against the real designated
account. Arming writes the **arm record** (`~/.cherrypick/state/bwb-live-arm.json`), which the
orchestrator's supervisor daemon reads to enable its `bwb-live` job (one
`cherrypick.bwb.live_loop --once --live` tick per minute). There is no scheduled-task fallback:
without a running supervisor, arming is refused. The loop **self-disarms at `live.disarm_time`
(default 17:00 ET)** — disarming deletes the arm record, and any tick that finds a record that is
not today's disarms immediately — arming is per-day by design, and the orchestrator watchdog
backstops with the suite halt flag. This command exists so nothing live ever starts without a
fresh, explicit confirmation, a current status readout, and a visible way to stop.

What the loop does once armed, in one paragraph, so the YES is informed: at the entry time
(default 10:00 ET) it places ONE broken-wing butterfly for the configured arm (`live.arm`), the
same structure the paper books enter, as a three-leg limit at mid minus the concession, walking
the limit down one tick every couple of minutes and never under the live floor (fees plus the
declared minimum net) until the cutoff (default 11:00) cancels it. `max_structures_per_day`
(default 1) caps entries; with `live.vix9d_vix_max` set, an entry is refused unless VIX9D/VIX at the
entry tick is below it, and a missing or stale print refuses.
If the arm is not `control`, its add-on fires live on the same trigger the paper book uses, one
order per tick, recorded only when the broker confirms. Nothing is ever closed with an order: SPX
cash-settles on Friday and the ledger settles on the official print or waits. The daily ladder
means several live positions ride at once under `max_open_margin_dollars`.

`--stop`: disarm — see "Stop" below. Anything else: the arm flow.

## Arm (default)

0. **Is bwb switched on?** Run the status readout (step 2) first and read `module_enabled`
   (the suite's `modules.bwb.enabled`). If it is false, stop here and say: "bwb is retired and
   switched off; reinstate it first (see packages/bwb/README.md)". Arm nothing and ask nothing.
   (`--install-task` repeats the check and refuses while the module is off, so this is the early
   warning, not the only guard.)

1. **Never reuse an old confirmation.** Ask fresh every time this command runs — a prior
   session's "YES" (in this conversation or any past one) covers nothing.

2. **Pre-flight status readout** — gather and show all of this before asking, so the YES is
   informed, not reflexive.
   ```bash
   python -m cherrypick.bwb.live_loop --status
   ```
   and present, in plain language:
   - **Unmet readiness gates** — additionally run the readiness check, which prints
     `unmet_gates` and exits non-zero if any gate is unmet:
     ```bash
     python -m cherrypick.bwb.live_loop --readiness
     ```
     If any gate is unmet, **stop here** and report — there is nothing to arm if every tick would
     refuse. (The halt flag is not a readiness gate; it stops new entries and add-ons only.)
   - **Halt flag**: `halt_flag: true` in `--status` **stops here**. Report it and why it may be up
     (the watchdog backstop sets it after a failed self-disarm), ask nothing and arm nothing.
     Arming never clears a halt and the module refuses to arm under one. The person clears it
     themselves, with the typed `RESUME LIVE` on the console's Config page or in the settings
     tool, and runs this command again. Never delete the file, and never send the clearing phrase
     on their behalf.
   - **The arm, the caps and the floor** from the module config's `live` block: `arm`,
     `max_structures_per_day`, `max_open_margin_dollars` (and the per-expiration cap if set),
     `min_net_credit_dollars`, `mark_drawdown_halt_dollars`, `vix9d_vix_max`. Say them out loud.
   - **Open live positions / pending orders / breaker state / open marked loss** from the
     `--status` JSON, plus whether today's session is already settled.
   - **Orphaned orders**: if `--status` shows any `orphaned_orders`, **stop here** — the last
     tick's broker-truth sweep found working orders the ledger has never heard of. That must be
     resolved in the broker UI before arming anything.
   - **Broker held**: if `--status` shows a non-empty `broker_held`, **stop here** — a prior
     submission's outcome is unknown or an order was placed that no row records; the adapter
     refuses every live submission until a human acknowledges it.
   - **Overdue settlement**: if `--status` lists a past expiry in `overdue_settlement`, **stop
     here** — a past ladder position is still open in the ledger and must be reconciled first.
   - **Market state**: whether it's currently a trading day inside RTH. Off-hours arming is
     allowed (the ticks no-op until the open) but say so plainly.
   - **Supervisor liveness**: check `~/.cherrypick/state/supervisor.last.json` is fresh (< ~90s
     old). If it's stale or absent, say so PROMINENTLY — **nothing will tick, and arming will be
     refused**; run `python packages/orchestrator/run.py ensure-supervisor` (or check the
     `cherrypick-supervisor` anchor task) before arming.
   - **The per-day contract**: state that this arms TODAY only — the loop self-disarms at the
     configured `disarm_time` and tomorrow needs a fresh `/live-bwb-start`.

3. **Show the disclaimer, verbatim, every time** (from `DISCLAIMER.md` at the repo root; never
   paraphrase it, shorten it or skip it because it was shown before):

   > ⚠️ **EXPERIMENTAL PROTOTYPE — EDUCATIONAL USE ONLY — NOT FINANCIAL ADVICE.** This places
   > **REAL, irreversible orders with real money** in your brokerage account. Options trading carries
   > substantial risk of loss and is not suitable for all investors. The software can fail (bugs,
   > stale data, outages); its limits reduce accidents but do not make trading safe. **You alone are
   > responsible for every order and every loss.** Full text: `DISCLAIMER.md`.

   Then **ask for explicit confirmation** using the AskUserQuestion tool (never free-text parsing)
   with a question naming the masked account, the arm, `max_structures_per_day`, the margin cap,
   and the self-disarm time — exactly two options: **"YES — I accept the disclaimer; arm live trading for today"** and
   **"No, cancel"**. Anything but the literal YES option stops here with no action taken.

4. **Arm.** Once YES is confirmed:
   - ```bash
     python -m cherrypick.bwb.live_loop --install-task
     ```
     This is the agent path: it prompts for nothing, because the YES above is the confirmation.
     (A person without Claude Code arms with `--arm --confirm YES`, which prints the disclaimer
     itself; never pass that flag on a YES you did not get this run.) Both refuse, writing
     nothing, while `modules.bwb.enabled` is false.
     It writes today's arm record (the supervisor enables its `bwb-live` job within one pass)
     and fires the first tick immediately. A refusal (`ok: false`, no supervisor) is final: report
     it, do not work around it.

   **If the JSON carries a `warning`, report it first and prominently.** Today it means a
   quarter-end session: arming succeeded, but the loop places no new entry and fires no add-on all
   day (fills, resting orders and settlement still run), and the watchdog posts the same warning
   to Discord.

5. **Verify + report**: confirm `--status` now shows `armed_for` = today, and that
   `python packages/orchestrator/run.py status` shows the `bwb-live` job enabled with a future
   `next_run`. Then report: the armed-for date, the arm, the self-disarm time, the log to watch
   (`tail -f ~/.cherrypick/logs/bwb/bwb_live.log`), the live ledger
   (`~/.cherrypick/data/bwb/live_trades.db`, read by `python packages/orchestrator/run.py report
   --live`), and how to stop early: `/live-bwb-start --stop`, or create the halt flag
   (`~/.cherrypick/state/halt-live.flag` — stops new entries and add-ons within one tick; open
   positions still ride to settlement), or `python -m cherrypick.bwb.live_loop --disarm`
   directly. Also mention settlement: on an expiration Friday the loop settles after 16:20 ONLY
   on an official print it fetches itself (tastytrade's posted close, else Yahoo/Barchart); if
   none arrives before self-disarm, settle by hand that evening or the next morning with
   `python -m cherrypick.bwb.live_loop --settle --price <official SET> --date <YYYY-MM-DD>`.

## Stop / disarm (`--stop`)

1. Show current state first: `python -m cherrypick.bwb.live_loop --status` (armed? open positions?
   pending orders?).
2. Confirm the disarm (a plain question is fine — disarming only stops NEW ticks; it places
   no order and touches no open position).
3. ```bash
   python -m cherrypick.bwb.live_loop --disarm
   ```
   This deletes the arm record; the supervisor's `bwb-live` job disables within one pass.
4. Report what was disarmed and remind: open live positions are unaffected — they ride to
   settlement, and a resting entry or add-on order left working at the broker is NOT cancelled by
   disarming (it dies at the day's close as a Day order, or cancel it in the broker UI). Any
   pending fill confirmation needs re-arming or manual `--once --live` ticks; a Friday the loop did
   not settle is settled by the hourly `settle-overdue-live` job at that day's official close, or by
   hand with `--settle --price <official SET> --date <YYYY-MM-DD>`. If the intent is a harder stop that also blocks manual ticks, mention
   the halt flag.

## Escape hatch

A single manual live tick is `python -m cherrypick.bwb.live_loop --once --live`.
The rung-0 dry-run smoke (preflights against the real account, places nothing, records nothing
but the journal line) remains `python -m cherrypick.bwb.live_loop --once`.
