# Guardrails & modes

> **⚠️ Experimental, educational software — not financial advice.** cherrypick is a prototype for
> learning about and researching options strategies. Its live-trading paths place **real,
> irreversible orders** at your own risk; options trading involves substantial risk of loss and is
> not suitable for all investors. Paper results are simulated and do not represent actual trading.
> Provided "as is", without warranty. **Read [DISCLAIMER.md](../DISCLAIMER.md) before use.**

The safety model. These are not style preferences — several are **load-bearing invariants** with
incident history behind them. If you extend the suite, preserve them.

## Paper vs. live

- **Paper (the default — and what the automation runs).** The scheduler, the watchdog/self-healing, the
  reporting, and all variance testing operate on paper: live market data in, simulated fills out, **none
  of your money**. With every live gate closed, the orchestrator only invokes paper engines and paper
  DBs, and it **never places, cancels, closes, or adjusts a live order** itself — by design it can't
  sit on a trading decision. The one way it ever launches a live process is the armed live-loop job
  described [below](#the-four-live-order-paths-and-what-actually-gates-each).
- **Live (your account, connected — but you drive it).** You link a real tastytrade account so the engines
  use *your* live market data and can be **reconciled** against your real positions. Trading for real is
  a **deliberate, manual** action you take per module — the automation never does it for you, and if you
  go there you do so **entirely at your own risk**.

Paper and live books are strictly separated: separate SQLite files. Even a paper "dry-run" never calls
`execute_trade` (a dry-run performs a real margin check).

### The four live-order paths, and what actually gates each

Know all four before opening any of them. **They do not share one gate**, and "gated behind
`enable_live_trading`" is true of only one (MEIC). Earnings has a live path that sends no order yet; it is described under the table:

| Path | Code | What gates it |
|---|---|---|
| **MEIC** | `meic/live_loop.py`, `live_orders.py` | `enable_live_trading` in MEIC's config **and** `live.symbol` **and** `live.gate0_confirmed` **and** a per-day arm record written by `/live-meic-start` or `live_loop --arm --confirm YES` **and** a designated account **and** the halt flag. Sized from the config's `live` block (which may name one arm via `live.arm`) under `max_open_bp_dollars` and `live.max_structures_per_day`, plus its daily-loss breaker. `live.dry_run` ships true (a missing key means true, guarded): an armed tick preflights each new entry and sends none, while a held book is still managed. Self-disarms at 17:00 ET. The interactive agent session (`/meic-start`) remains a second, unscheduled path behind `enable_live_trading`. |
| **Flies** | `flies/live_loop.py`, `live_orders.py` | **Not** `enable_live_trading`. A separate `live.enabled` **and** `live.gate0_confirmed` attestation, **and** a per-day arm record written by `/live-flies-start` or `live_loop --arm --confirm YES`, **and** `modules.flies.enabled` (the module is retired and off by default), **and** a designated account, **and** the halt flag. Self-disarms every evening. |
| **BWB** | `bwb/live_loop.py`, `live_orders.py` | The flies posture: `live.enabled` **and** `live.gate0_confirmed` **and** a per-day arm record written by `/live-bwb-start` or `live_loop --arm --confirm YES` **and** `modules.bwb.enabled` (the module is retired and off by default) **and** a designated account **and** the halt flag, plus `live.arm` naming one of the four base books. Self-disarms every evening. Trades the full daily ladder under a worst-case margin cap (with a firing arm's future add-on reserved), one structure per day, a cost-derived credit floor, and a mark-drawdown breaker that blocks entries only. No closing orders: SPX cash-settles, on an official print or not at all. |
| **Ladder** | `ladder/live_gates.py`, `live_loop.py`, `live_tick.py`, `orders.py` | **An order path that ships in dry-run and off** (#1337): `live_loop --once` runs one tick (gates, orphan sweep, reconcile against the broker into `live_trades.db`, then the planner and executor while armed). With `live.dry_run` true, the shipped value and a guarded pointer, it journals the orders it would send and sends none; real orders need `live.dry_run: false` and every gate, which the broker adapter re-checks on each placement. Unarmed, it reconciles and nothing else. At `live.disarm_at` it cancels the resting buys while the arm is valid, then disarms itself; under a standing arm (`live.arm_persists` true, guarded, shipped false) it cancels them and stays armed for the next trading day, until a person disarms it, switches off `live.enabled`, the attestation or `modules.ladder.enabled`, or `dry_run` goes false on an arm given in dry-run; a read that fails or another unmet gate only blocks the tick. Sells are never cancelled by disarm, the halt flag or the breaker. An order the broker already shows as `Cancel Requested` is kept, never cancelled again, until the broker ends it. Only `ldr.` client ids are its own. The gates, in `live_loop --status`: `live.enabled`, `live.gate0_confirmed` (a human attestation), `modules.ladder.enabled`, a valid arm record (today's, or a standing one) written by `/live-ladder-start` or `live_loop --arm --confirm YES`, a designated account, `live.arm` naming an enabled paper arm, `live.symbols` inside the fund list, and valid limits (lot, per-fund and total caps, group cap, dollar ceiling, drawdown breaker, hours). The halt flag and an early-close session block new buys only. The block ships off and in dry-run; the suite config's `modules.ladder.live.task_name` makes the supervisor derive a `ladder-live` job, off until the arm record is valid and then one tick a minute. A per-day arm self-disarms at `live.disarm_at` (20:00 ET). A second real account (`live_accounts.<login>`, none ships) runs the same tick behind its own copy of these gates and its own arm, with its own symbols and its own caps, and spends only its own cash; no cap spans accounts, and what two of them share is shown and stops nothing. |

MEIC, flies and BWB are **loops**: once the gate is open they act on their own schedule without asking
again. The ladder's `ladder-live` job ticks the same way once armed; while `live.dry_run` is true, its
shipped value, it places nothing.

**Earnings** (`earnings/live_gates.py`, `live_loop.py`, `live_tick.py`) takes iron condors from the
paper arm `filtered:iron_condor`, one contract each. It is not a fifth way to place an order: every
order it builds goes to the broker's dry run and into the journal, whatever `live.dry_run` says. Its
gates are in place. `live.enabled`, a `live.gate0_confirmed` attestation, `modules.earnings.enabled`
and a designated account block everything. The arm record (per-day, or standing until
disarmed when the guarded `live.arm_persists` is true), the four limits, the kill block,
the halt flag and a half day block new entries only, so an open position is managed without them.
The `earnings-live` job ticks it every minute while armed, and unarmed on trading days from the open to
the cutoff; `--arm` refuses while the suite config has no `live` block for it.

**Arming from a terminal.** The live loops arm the same way, with or without Claude Code. A person runs
`python -m cherrypick.<meic|flies|bwb|ladder>.live_loop --arm --confirm YES`: it prints `DISCLAIMER.md` verbatim and
arms nothing, writing no record, unless the confirmation is exactly `YES`. Flies and bwb also refuse while
`modules.<m>.enabled` is false in the suite config (both are retired and ship off), and the ladder refuses
while that or `live.enabled` or `live.gate0_confirmed` is off. `--disarm` removes the
record. The slash commands call `--install-task` after their own fresh YES: the same arm without a prompt
(the agent path), with the same module-off refusal. Both flags refuse while the suite halt flag is up, in
every module: arming never clears a halt, and a person clears it as its own step, the typed `RESUME LIVE`.
`--disarm` works under a halt. Neither flag opens any other gate; readiness and the supervisor check
still apply.

**What "the orchestrator never places an order" does and doesn't mean.** The orchestrator process
genuinely never calls a place-order path. But its supervisor derives a `<module>-live` job for *any*
module that declares `live.task_name`, and spawns that module's live loop on an interval while it is
armed — so it is the thing that launches the process that trades. Flies, bwb and MEIC configure that key;
the mechanism is not module-specific, and what the arm record means lives in `cherrypick.core.live`
(the filename, the two disarm reasons, the rule that under a supervisor arming is a record write).

**The flies pilot is the most tightly bounded of the three loops** — one arm, one symbol, re-armed by
hand each trading day. Note the precise concurrency rule: at most one *incomplete* position at a time.
An open short vertical always blocks a new entry; a **completed** fly blocks only while its floor is
negative, so several completed flies can be open at once. See
[`packages/flies/docs/live.md`](../packages/flies/docs/live.md) for the
complete rulebook.

Every other guardrail on this page — masked accounts, keyring-only credentials, no AI/network on a
decision path — applies to all four paths in full.

## The one live-config boundary: `connect` / `account`

The **only** live-adjacent action the orchestrator performs is onboarding *configuration*:

- `connect --module <m>` runs the module's **own** hidden-input credential tool for the OAuth bearer
  secrets — the orchestrator never sees or stores `client_secret` / `refresh_token`.
- `account --module <m>` selects **which account** a module trades in when live (meic, flies, bwb; earnings uses the shared account and takes no designation of its own), writing that account's
  `ACCOUNT_NUMBER` into the module's keyring (service = its `keyring_service`), checked against the
  broker's own list. The settings editor shows that account masked but refuses to set or delete it.
  `account` refuses to set or clear it while that module's live loop is armed today or its live book
  holds a position or working order, with no override.

The boundary is strict: it still **never** places/cancels/closes/adjusts an order, never flips
`enable_live_trading`, never writes an arm record, and never edits a module's code/config files. (It
does *run* an armed module's live loop as a supervisor job — see
[above](#the-four-live-order-paths-and-what-actually-gates-each) — but only because a human wrote that
day's arm record through the module's own command.)
Account writes are human-confirmed. `reconcile` honours the designation — a designated live account is
*expected* to hold positions (not flagged as drift).

## The second live-config boundary: `settings`

`cherrypick settings` (loopback `:8804`) is the suite's second narrow live-config exception, and its
only mutating HTTP surface — every dashboard here is GET-only. Two things make it safe to run:

- **Guarded live-trading fields are read-only, both ways.** `enable_live_trading`, flies' and bwb's
  `live.enabled`/`live.gate0_confirmed`, bwb's `live.arm` and its live floor, caps and breakers, MEIC's
  `live.symbol`, `live.gate0_confirmed`, `live.arm`, caps and breakers, earnings' whole `live` block, and every live
  loss/deploy-limit field are locked in the UI and refused server-side on both write paths (a
  field-level edit and a raw-text save). This surface can arm nothing and disarm nothing — the
  deliberate paths above (`/live-meic-start`, `/live-flies-start`, `/live-bwb-start`, hand-editing a gate with the plan
  doc open) stay the only way to touch them. The guard is checked against every package's own
  `config.example.json`, discovered rather than listed, so a module that declares a live gate is
  covered the moment it declares it.
- **A secret transits the process once, then is gone.** Unlike `connect`, which never lets the
  orchestrator see a bearer secret at all, a settings POST body necessarily does pass through this
  process — the trade-off for a browser-based secrets UI. It goes straight to
  `CredentialStore.set_secret` / the webhook store and is dropped: never logged, never written to a
  file, never echoed back. Every GET response carries only `secrets_status()` booleans, webhook
  set/not-set strings, and masked account numbers — the same values-never-cross-the-wire contract as
  `connect`/`account`, just enforced per-request instead of by keeping the orchestrator out of the loop.
  A further broker login (`cherrypick-broker.<name>`) shows here read-only: its secrets set or not,
  and each module's masked designation there. Its secrets go in only from a terminal (`connect
  --login`), never through this page.

Because it's a mutating local server, loopback binding alone isn't the whole story: every route checks
the `Host` header (defeats DNS rebinding from a page open in your browser), and every POST additionally
requires the per-session CSRF token baked into the page — the server sends no CORS headers, so a
cross-origin fetch can't reach it regardless. See
[configuration-and-storage.md](configuration-and-storage.md#the-settings-surface) for the config-write
mechanics (byte-offset splicing, backups, `--organize`).

## Load-bearing invariants

**No network / service / AI dependency on the reliability path.** The watchdog → notify path uses only
the stdlib + the OS shell — no MCP, no HTTP client, no AI tooling — so it has no new failure mode. A
**34-hour silent stall** (from an external streamer dependency) is why this rule exists. The
modules' loop decisions depend only on their local tools + their instructions, for the same reason.

- **No AI runs inside any suite package.**
  The AI touchpoints are all scripts, outside every package: `scripts/eod_narrative.py` and
  `scripts/morning_narrative.py` (the narratives, over review's fact set and overview's fact pack),
  `scripts/advisor_variants.py` (the advisor's variants of one saved automation, run on demand from
  the Builder) and `scripts/flies_intraday_agent.py` (flies' intraday agent arm). No package
  holds an AI key; `packages/backtest`'s vendor fetch is the one package-level network path. A failed
  AI call can only ever cost a note, a batch of variants or one arm's decision. The deterministic
  artifacts — the fact set, the fact pack, the variant brief — are the guaranteed ones.
- **`packages/advisor` is 100% deterministic.** It builds what the model reads and validates what it
  replies; it never invokes AI, holds no API key, and opens no socket. A source scan
  (`packages/advisor/tests/test_guardrails.py`) enforces that rather than trusting the prose.
- **A variant is a hypothesis, tested by replay, never a change.** The model sees one saved
  automation's rules, its schema and what was tried, never a figure from any run, and proposes up to
  five config changes. The backtest replays each over the design part of a run only, counts every
  variant tried on that run against chance, and reads the later part once per declared variant. A
  pass is at most a reason to save the variant as an automation, switched off, and paper-test it.
- **The advisor cannot act.** It reads no live database and no live config key, and has no output
  toward any loop: nothing it writes is read by a module, a paper arm or a live loop.
- **The one sanctioned network exception is gone with it.** The retired `eod_insight` granted its
  agent `WebSearch` by default; nothing in the suite does that now — every script denies the acting
  tools and hand the model its facts on stdin.

**Read surfaces read files, never the broker.** `report`/`calibrate`/the review and the console read
ledgers (SQLite read-only), watchdog state, logs and report files. The few broker-touching reads
(`reconcile`, `positions`, `live-positions`, manage's snapshot) are orchestrator commands or jobs,
never a read surface.

**The watchdog's only trading-adjacent action is benign, non-trading remediation** — restart a dead
streamer or a dead managed service. It never places, cancels, or closes an order.

**Account numbers are masked** to the last 4 digits (`****1234`) anywhere they surface in logs or output;
only the write to the keyring uses the full number.

**Credentials in the OS keyring only** — broker OAuth tokens (in the modules) and the notification
secrets (in the orchestrator: Slack/Discord webhook URLs, and Telegram's bot token and chat ID as two
entries) live in the OS keyring, never in files, env vars, or logs.

**The shared-credential model** (see [onboarding-redesign.md](https://github.com/joncovington/cherrypick/blob/archive/docs-2026-11/docs/history/onboarding-redesign.md)): the tastytrade
login lives once in the shared `cherrypick-broker` keyring service, which every module's store reads
*through* as a fallback; a module's own service, when set, always wins — that's the override and
per-module rotation layer, and it's what `connect --module` writes. The suite-wide account designation
follows the same shape (shared default, per-module override). A further tastytrade login is a name in
`broker.logins` with its tokens in its own `cherrypick-broker.<name>` service and no fallback either
way; it is read (accounts, positions, history, order events) and never traded: nothing is designated
on it, and a broker tool's order verbs refuse `--login`. Secrets are still only ever typed into
module/core child processes with the tty inherited — the orchestrator process never sees a bearer
secret; the status surfaces (doctor's onboarding line, the Live Ops card) show presence and *source*
(own/shared/missing), never values.

**Portable paths, disciplined layout.** Never hardcode absolute paths, usernames, hostnames (except
`127.0.0.1`/`localhost`), or drive letters — derive from `Path(__file__)`, an env var, or config. Runtime
files live under `~/.cherrypick`, not the checkout; scratch work goes in a gitignored `.tmp/`.

**Best-effort side calls never break the reliability path.** The watchdog tick fires `trade_notifier.run`
inside `try/except`; a push hiccup must not fail the health check. Preserve
this pattern for any tick-time work.

## Strategy-level risk rules

- **Earnings is defined-risk only.** Naked/undefined-risk strategies were removed — an unmonitored
  overnight naked short can blow out arbitrarily. Max loss is known at entry for every strategy.
- **MEIC has no profit target.** A condor exits only by a per-side stop, a time/event force-close, or
  cash-settled expiration. Don't add a `profit_target_pct` (ORB keeps its own, separately).
- **Correlation risk is not guarded at run time.** Trading correlated underlyings (MEIC: SPX + XSP move
  together; Earnings: same-sector/same-date names) can silently multiply exposure. The orchestrator's
  `test_symbol_correlation_lint.py` checks a machine's declared stream requests for one index traded
  through two vehicles, but that is a check you run, not a refusal at entry. Do not configure correlated
  combinations.

## Disclaimer

For **educational and research purposes only** — **not financial, investment, or trading advice.** Options
trading involves substantial risk of loss; paper-trading results do not reflect real-world performance.
The project defaults to paper and places no live order until you open a module's live gate yourself;
any live-trading use is entirely at your own risk. The full text is [DISCLAIMER.md](../DISCLAIMER.md);
see also the [LICENSE](../LICENSE).
