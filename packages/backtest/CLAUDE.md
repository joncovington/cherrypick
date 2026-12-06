# cherrypick-backtest — Operational Instructions

> Operating contract for the suite's **backtests over licensed vendor history**. Suite-wide context is
> in the root [documentation index](../../docs/README.md). What the package contains is listed under
> "What the package holds" below.

This package replays the suite's **own rules** over years of vendor quotes (ThetaData), so a question about a strategy can be answered in weeks instead of waiting for paper arms
to accumulate sessions. It never trades, never touches a live loop, and never asks a model.

## The licence outranks everything here

ThetaData's subscriber agreement is personal use by one person. **The data and anything derived from
it may never be redistributed** (§1(b), §8(e)), and **everything obtained from the vendor must be
expunged within 30 days of termination** (§8(e)). Two consequences shape the whole package:

- **The repo is public.** No vendor data and no result computed from it ever goes into the repo, a
  PR, an issue, a commit message, a journal or a published artifact. Not a table, not a headline
  number. Results stay under `~/.cherrypick/data/backtest/`. This is stricter than the suite's other
  replays (flies' quote-history numbers are written into a plan doc; these never are). Tests use
  synthetic fixtures; a test over real sessions reads the local store and is skipped where it is
  absent, which is always the case in CI.
- **Every store is declared, with the code that rebuilds it.** A new file in the vendor
  directory is added to `stores.STORES` in the same change that adds its fetch code, and that code is
  committed (a package verb or a script in `stores.SCRIPT_DIRS`; a test fails on a script that is
  not). The backup skips licensed data and `purge` removes it, so a store survives only by being
  rebuildable. The Data tab lists every declared store and flags any undeclared file.
- **A script that imports this package lives in `packages/backtest/scripts/`**, not in
  the root `scripts/`: every item study on the engine and the fetchers that fill its stores. Other
  scripts stay at the root. The research queue and the study chain accept both folders, and a change
  here runs every CI job, because other packages' tests load these scripts by path.
- **A new study takes shared pieces from the study kit** (`cherrypick.backtest.study`: calendars,
  chains), never by loading another study's script. The kit is copied from recorded scripts and
  pinned to them by test; a finished study keeps its own copy until a logged correction moves it.
  Its constraints (no defaults for declared parameters, no trading rules, costs from core) are in
  the package docstring and #1068. **A new study reads the chain store only through `Inputs`**
  (the paths its own requests file names) and writes `Inputs.fingerprint` into its result as
  `inputs`, so another study's fetch cannot move its result and the reproduce step can tell a data
  change (`inputs_changed`) from a code change.
- **A new study reads only the stores kept current** (`stores.REFRESHED`: the nightly `SPX-60s.db`
  and everything the full set writes, its additions, end-of-day chains and open interest included).
  The other stores stay for reproducing finished results and take no new reader:
  `tests/test_store_freshness.py` reads every study script from the item the queue records by itself
  (`studyautoqueue.AUTO_FROM`) on and fails on one that names another store or store tag
  (`stores.unrefreshed_reads`).
- **A new study adjusts a share path across a split through `cherrypick.backtest.study.splits`**,
  from the committed calendar `study/splits.csv` (ticker, ex-date, ratio: public facts for the
  symbols the share studies read, ex-dates from 2010-01-01 where the source's history for the ticker reaches), never with its own split arithmetic. The
  ex-date bar is already post-split; bars before it take prices times `for / to` and volumes the
  other way, so a reverse split raises the old prices. An unknown ticker, and a split outside the
  path, change nothing; a ratio that is not positive is refused. It restates splits only
  (`cherrypick.technicals.adjust` also does dividends). A split the studies' symbols made and the
  calendar lacks is added as a row after a second public source agrees; the calendar's test checks
  its shape and the known splits. Finished studies keep their own handling until a logged
  correction moves them.
- **A new study declares its queue chain** as a module-level `CHAIN` literal (plan, fetches,
  study), and is queued with `run.py queue-chain --script <path>`, never row by row
  (`orchestrator/studychain.py`; item 76's script is the example).
- **A new study starts from the scaffold:** `python tools/study_new.py itemNN <name>` writes its
  script (the correction log, an unfilled `RULE`, the `CHAIN`, `plan` and `study` writing the kit's
  verdict block, its progress file, the cut of what it reports and its result file through
  `study/run.py`, so a smoke is always marked for the queue) and its test file, whose rule test fails
  until the declaration fills `RULE`. Its result is the kit's block with each arm's one-line `why`
  (`study_run.with_reasons`), the shape the queue records a verdict from
  (`cherrypick.core.studyresult`); the test file holds it there and the queue holds its smoke there. Its
  chain fetches a sample of 20 paths and runs `study --smoke` on it (`smoke.json`, never a verdict)
  before the full fetch, so a crash or an arm judging no trades shows in minutes (#1072). An arm
  whose gate reads more history than the sample holds is named in the smoke's `warmup_arms` with
  why; the queue excuses it only there and only on a smoke, and the smoke then refuses unless an
  ungated arm traded (item 104's script is the example).
- **A change to shared study code is reproduced before it merges.** From the PR's worktree (its
  packages first on `PYTHONPATH`), `python packages/backtest/scripts/reproduce_studies.py run`
  re-runs the standing sample (`SAMPLE`; `--studies` for others) by each study's last queue command
  and compares every result file with the recorded one, restoring the recorded folder whatever
  happens. Merge on `identical`, or on `expected` (the study's correction log grew, or a package it
  rests on logged one); a `differs` is read before anything merges, and so is a `window_grew` (it
  read its store to a later day, so nothing was compared). **A change to a package's shared replay
  that moves results** (the automations engine's half-day rule) gets an entry in that package's
  `corrections.py` once its moves are read and put down to it, so each study it moved reads
  `expected`, not `differs`. An entry explains every later move in that package's studies stamped
  before its day, so those studies are re-run once it lands, and their new stamps leave it nothing
  to explain. An `identical` study's stamps are brought to the code it ran on,
  so the studies board stops reading it as stale. After the merge, a `reproduce/run` queue row
  confirms the live checkout. Do not run it by hand while the queue runs one of the sample's studies.
  **It can be stopped anywhere.** The recorded folder waits under `results/research/reproduce/aside/`
  while its study re-runs, and the next run puts back any copy a stopped one left before it runs
  anything; each study's entry is saved as it finishes, so a retry over the same studies from the same
  checkout carries on from the study it was in, and runs the finished ones again only after a merge
  that touched code (`code_fingerprint`). One run at a time (`state/reproduce.lock`): a second is
  refused. A study killed partway, or one that failed, re-runs from its start. A copy of a study's
  folder in the temp folder (`reproduce-<study>-` and eight characters) that differs from it, or
  whose folder is gone, holds that study (`held`, exit 1) until a person compares the two and
  deletes it.
- **A study reports only what its verdict read.** Every figure a result file carries beside the
  kit's block (a breakdown by year or band, other fills, neighbours, a placebo, worst trades, a
  planned MDE, a trade dump) is computed from the rows `study.reported.only_read` keeps for that arm,
  so a holdout a failed design left unread never appears in a file the console or a person reads. A
  recorded study whose files break this is marked `holdout_seen` on its register row
  (`tools/mark_holdout_seen.py`): its holdout is spent, and the Report tab shows its design rows only.
- **Every new result carries the long run** (`study.longrun.long_run`, written by the scaffold as
  `long_run`): each arm year by year over the same read parts, with the sessions it traded, its net,
  its worst drawdown, the market that year in words (SPY's return beyond ±5% rising or falling, else
  flat; the year's mean VIX under 16 calm, over 22 volatile, both read only to the run's last trade)
  and a whole-run row. The sessions are stored as pieces (weekdays, the day coverage began, the run's
  last day) for the console to word. It is reported beside
  the verdict and never judged; `left_out` names the parts the verdict did not read. Under the yearly
  rule each year also carries `bills`, its own part of the verdict (held: its net beat bills; counted;
  hard), the whole-run row the arm's year counts and whether they are a majority, and the block the
  baseline arm and the floor. Both tail helpers read a yearly rule's word as the block's own cuts
  (`rule.cuts_for`), so a script passes `RULE["splits"]` under either kind of rule.
- **A run into the holdout needs a design pass on record** where the declaration reads the holdout
  only after one. A flag alone (`--allow-holdout`) is not enough: the script reads its own design
  result through `study.holdout.refusal`, which refuses a missing file, another window, or any arm
  that did not pass (the holdout run writes every arm, so one arm's pass would show the others').
  Items 59, 62, 63, 64 and 74 are gated this way; the others with the flag have
  read their holdout already, each at the user's recorded ask or by its declaration. A read the
  declaration does not allow is a reviewed change to the script, never a flag.
- **A study that spends the holdout through the runner hands it only the arms whose design passed.**
  The runner spends once per spec but holds no verdict, so the script reads its own design result
  and passes `study.holdout_arms.passed(...)` as the arms (item 40's script does it with its own
  copy), spending nothing when none passed. `tests/test_holdout_spend_guard.py` reads every script's
  source and fails on one that passes `spend_holdout` without it; the finished runner studies (21,
  23, 24, 41 to 44, 50, 68, 72) are listed there, every arm's holdout already spent, so the runner
  refuses any rerun. `run --spend-holdout` from the command line is a person's own spend and is not
  gated.
- **The stores have a committed contract** (`storecontract.py`, `store_contract.json`): each table's
  columns and the spellings its coded columns hold (the chain stores spell a right `CALL`/`PUT`,
  the open-interest store `C`/`P`). CI holds each store's DDL and the kit's readers to it; a study's
  fixtures take their spellings from `storecontract.rights`. After a store's schema or spellings
  change, `python packages/backtest/scripts/store_contract.py check` says so and `write` updates it.
- **Each chain store has a quality report** (`storequality.py`; `scripts/store_quality.py run`, a
  `quality/run` queue row after a fetch): per symbol and year the sessions, chains, strikes a
  chain, the two-sided, zero-bid and crossed shares, the intraday store's missing delta and iv,
  and each store's request outcomes, written to `results/quality/` (local: derived from licensed
  data). A declaration names the coverage it needs, and its study checks it with
  `storequality.meets` before judging anything. It also lists `off_calendar`, per symbol, any stored
  session that is not a trading day: the vendor answers such a day with a placeholder market (every
  option bid 0.05, ask 99.00), and a study that reads it as a session marks and exits on it at a
  ruinous loss. `Inputs.sessions` returns only trading days, so a study on the kit never reads one;
  a study that reads the store another way keeps only trading days itself, and reads this list before
  it trusts a store.
- **The data must stay purgeable.** It lives in one directory carrying a marker file
  (`paths.LICENSED_MARKER`); `purge` removes only marked directories (dry run by default), and the
  nightly backup skips any marked directory (`orchestrator/backup.py` spells the same name; a test
  here holds the two equal). The operator records the end of a subscription in
  `vendor.license.terminated_on`, and `licensing.status` turns it into a purge deadline.
- **At the end of a subscription the results are kept, reviewed once, then deleted** (the user's
  decision). `licensing.status` reports the phase: `keeping` from the termination, `final_review`
  for the last week before `purge_by` (read the results one last time, write up anything still
  worth knowing without figures, queue nothing new), then `purge_due`: `purge --derived --apply`
  removes the stores and every result together, inside the licence's 30 days. A recorded verdict
  stands without its data, read as not reproducible (the studies board marks it
  `not_reproducible`). From the termination the research queue refuses and cancels vendor fetches,
  the forward retests skip every study on the stores (studies on public data go on), and a forward
  check whose reference is purged judges its paper arm alone.

## The fence

- **The network is reached from `vendor/thetadata.py` only**, and only by the fetch. A run reads the
  local store and nothing else, so it is a pure function of data on disk and reproduces exactly.
- **The keyring is touched from `credential.py` only.** The key is never in a config file, an
  environment variable the suite reads, a log or a reply: `key status` and `status` report presence
  (`True`, `False`, or `None` for "the keyring could not be read", which is not "absent"). The key
  is passed to the vendor client explicitly, so the client never looks in the environment or a
  `.env` file on its own.
- **No AI, no broker, anywhere in the package.**

`tests/test_fence.py` enforces all three by reading the source, and shows itself failing on a planted
import.

## The config is strict

`~/.cherrypick/config/backtest.json`, through `cherrypick.core.home.load_module_config`, ending at the
shipped example (disabled). Unlike most module configs, **an unknown key or a bad value is refused
with its path**: a misspelt `windows` key defaulting silently would move the holdout without a word.
Keys starting with `_` are comments. `tests/test_settings.py` holds the example's keys equal to the
defaults, so a setting cannot exist that the example does not show.

**`windows` are declared once and never tuned.** The holdout is invisible to every search and spent
once per spec. They are never chosen by the advisor, which already knows how those years went.

## The store is the recorder's schema

`store.py` writes vendor sessions into **the gex recorder's own tables** (`gex_quote_samples`,
`gex_quotes`, `gex_spot_history`, `gex_profile_history`, `daily_closes`), one SQLite file per dataset
and cadence (`vendor/thetadata/SPX-15s.db`, `SPX-60s.db`). Everything that reads a recorded session takes a `history_db` path, so a
vendor session replays through the same readers as a recorded one, with no second reader to drift.
This package may not import gex, so it spells the DDL; `tests/test_store.py` (reading gex's source)
and `packages/gex/tests/test_backtest_schema_mirror.py` (reading this one's) hold the two equal, one
from each side, because CI runs only changed packages' tests.

One file per dataset, not per month: the replay's trailing-range input reads earlier sessions from the
same file, and a month boundary would leave each month's first sessions without one. One file per
cadence, too: the replay ticks once per stored sample, so a mixed file would replay some days at 15 s
and some at 60 s. And one file per strike count: a declared store tag (`store.TAGS`; `wide` keeps 40
strikes each side for items 42 and 44) is its own file (`SPX-60s-wide.db`), fetched by the research
queue's `fetch-sessions`, never by the nightly job. A tag may carry its own first session (`from`),
which overrides the dataset's: `full`, the full set's, starts at 2020-01-01. A study points the runner at it with
`store.tagged(settings, tag)`.

**History is 1-minute; the recorder era is 15 s.** The vendor drops every sub-minute
history request at 60 s before 2026 (15 s, 30 s and tick alike, even ten minutes of two strikes, by
the library and by the terminal's REST API). That is a vendor behaviour, not a finding from its data.
So history is fetched at `--cadence 60`, and a replay over it ticks once a minute: a completion that
touches between minutes is missed, a limit every 60 s study states.

**One vendor session per account.** A second login with the same key ends the first, and every later
request fails `UNAUTHENTICATED`. A fetch stops on that (`vendor.FATAL`) rather than recording every
remaining session as refused. **So the client takes a lock before it logs in**
(`<home>/state/thetadata-session.lock`, the holder's PID, `core.looplock`'s never-steal-from-the-
living semantics): a second client built here WAITS, asking again every minute and logging who holds
it, and gives up with `session_in_use` after six hours. Every fetch, the nightly job and any script
using `client_for` take it; the Theta Terminal and the library used by hand do not, so never run
those while a fetch runs.

**A check by hand while a fetch runs goes to STAGE**, the vendor's second environment:
`client_for(settings, env="STAGE")`. Its login leaves the PROD session alive and takes no lock
. It serves the same quotes, but computes greeks and IV slightly differently
from PROD, so a store is never built from it, and nothing in `src/` or `scripts/` asks for it
(`tests/test_fence.py`). The PROD client always names its environment, so a stray
`THETADATA_MDDS_TYPE` cannot move a fetch.

How each field is rebuilt from the vendor is declared in `fetch.py`'s docstring. The two that differ
from a recording in kind:

- **`age_s` is NULL.** An interval row is the quote standing at that instant; its age is not
  reported, and the replay treats NULL as fresh.
- **Gamma is computed** (`greeks.bs_gamma`) from the row's IV, because gamma is a Professional
  field. The recorder's gamma came from the live feed.
- **On a tier without greeks, delta, IV and spot are computed too.** `vendor.subscription` picks the
  path (`settings.TIERS`). Options Value serves quotes only, so the client asks the quote endpoint
  with the same arguments and fills each instant's chain from its own mids (`core.chaindelta`:
  the forward from put-call parity, zero rate, time to the 16:00 ET close). The underlying is the
  vendor's own price when a row carries one, the parity forward on an expiry's own day, and
  None on any other. VIX minutes need the vendor's own price (the forward of VIX options is the
  future, not the index) and are refused `not_on_tier` without it. So are option prints, before
  any request. Stores fetched on Standard keep the vendor's greeks.
- **Requests in flight never exceed the tier's** (`settings.concurrency`: the configured
  `max_concurrent_requests`, capped at Value 2, Standard 4), whatever `--workers` asks for.
  `licensing.status` carries the tier, so a read can say what the stores can still add.

A session is written whole or not at all; a refusal is a `vendor_sessions` row with its reason, never
an empty session. `fetch` is resumable (a complete session is skipped) and `--refetch` clears a
session before rewriting it.

**The VIX minute series (`vixfetch`).** MEIC's replay reads VIX at each tick, because MEIC
moves its delta band the moment VIX crosses 18, 25 or 35. The account's index subscription is the
free one, so the index endpoints are refused. On a tier with greeks every VIX option reports the VIX
index as its underlying price, so one narrow request a session (nearest expiry after it, one strike
each side, one-minute bars) gives the day's series. On Value the quotes carry no underlying price and
every request is refused `not_on_tier`: the pass stops at the first one (`_stops_the_pass`).
A session the vendor leaves without a series is then copied from the gex recorder's own history
(`core.regime.default_history_db()`, opened read-only), the rows as they stand, `reading = 'vix'`
only, and only when its usable minutes cover `RECORDED_MIN_COVERAGE` (80%) of the session's regular
hours; a thinner session stays without VIX. The vendor goes first, the recorder never replaces a series
a store holds (not under `--refetch` either), and without a recorder (another installer) the copy is
a no-op. The report lists the copied sessions under `recorded`.
It is written into `market_regime_history`, the recorder's table, in the recorder's own form
(`reading = 'vix'`, `symbol = 'VIX'`), so `core.regime` reads a vendor session as it reads a recorded
one; the mirror tests hold that table equal to gex's too. `fetch` fills it for the sessions it
writes; `fetch-vix --from --to` backfills stored sessions (resumable, `--refetch` replaces, never an
empty series), and exits 1 when any session is left without VIX, refused or empty, after the
recorder's copy. `fetch-vix --recorded-only` copies from the recorder alone, with no vendor login and
no session lock, so it runs while a fetch holds the session; a session the recorder cannot fill is
listed `not_recorded` and does not fail it, and it refuses `--refetch`. It reports a `vix` phase under the
job `backtest-fetch-vix`, counting each session once it is done and the ones it already holds as skipped;
the file ends `failed` on the same shortfall. A session without VIX
rows replays on the Cboe daily open, so a MEIC run records each session's VIX source and states
`vix_fallback_sessions`, and MEIC's data fingerprint covers the VIX rows and the Cboe files
(`runner._meic_inputs`): adding VIX to a session is new evidence under a new stamp.

The vendor library is an **extra** (`pip install -e "packages/backtest[thetadata]"`), not a
dependency: it pins its own pandas/polars/grpc, and nothing but a fetch needs it. It imports
python-dotenv without declaring it, so the extra lists both.

## Data is taken as recorded

A store recorded by our own recorders, or fetched from a subscribed vendor, is not checked against
another source before a run: nothing locks history. VIX in the stores comes from two sources, and the
rows carry no marker of which: `SPX-60s.db` holds the vendor's option-derived series through
2026-11-16 and the recorder's from 2026-11-17; the full set's same-day stores (`full` tag) hold the
recorder's from 2026-08-24 and none before. What a store cannot carry (a quote's age, the
feed's gamma, a sub-minute tick before 2026) is declared above and stated as a limit by each study.

**MEIC's delta source** is a measurement boundary: MEIC paper before 2026-10-27 chose strikes by the
data feed's delta, which lags its quotes by about a minute; from then on, and in every history run, it
is `core.chaindelta`'s delta from each source's own mids (`computed`). Do not pool MEIC paper or
recorded-era results across that date.

## Every long job reports its progress, overall and per symbol

Every fetch verb, the runner and every study script report through `core.progress`, and a phase over
several symbols opens with `Reporter.split` (one key per item) and counts each item with `advance(...,
key=symbol)`, so the queue and the console show the whole and each symbol. A resumed job counts what it
already holds as skipped, overall and per symbol. A new fetch or study is not done until it does both.
A study from the scaffold has it wired: its `study` (smoke included) opens the `Reporter` and hands it
to `trades`, whose docstring says what to count (`tools/tests/test_study_new.py` holds the wiring).
Its test file also carries a stall test that fails until the declaration writes its small invented store:
`trades` runs on it under the guard below. The Builder run's `load` counts each step's own items (the volume symbols, each
intraday store) in a phase of its own, so its card shows a rate and an ETA for the step under way.
Reporting is also held by a test: `tests/stall_guard.py` counts the SQLite instructions a job runs
between two of its reports, so a step that scans a large store in one call (a `SELECT DISTINCT` over
the whole symbol) fails by work done, not by seconds. `tests/test_stall_guard.py` runs it over the
Builder run's `load` and shows it failing on a scan of the store. `tests/test_fetch_stall_guard.py`
runs every fetch verb (fresh, then resumed, over a fake vendor) on a store whose big tables hold decoy
rows, and fails a verb that reads one by scan between reports; each case also has a scan injected to show
its guard live. A new fetch verb or long read of a vendor store gets a case there (a fixture with many rows
and few items), and the same guard. The guard runs in tests only; a job's stretch of quiet in production
is not detected, so a step that reads a store of unbounded size still needs its own count.
A keyed fetch opens its progress through `fetchprogress.track`: the whole list split by symbol, the
requests it holds skipped, one count per handled request, a stop note, and `failed` on an abort or an
exception. Every pooled fetch is on it (`intradayfetch`, `chainfetch`, `addonfetch`, `flowfetch`, `oifetch`);
`fetch` (sessions) and `vixfetch` are plain loops and open their own Reporter.

## The runner

`run flies --arms ... --window design|holdout|all` replays each session through flies itself
(`flies.cli replay --history-db`, a subprocess; this package imports no strategy module), settles at
the store's close for the day, and reads the scratch ledgers back through `core.ledgers`, so the net
is paper's arithmetic. Control always runs beside the named arms; every arm is paired with it
(`core.compare.pair_with_control`) and flagged `no_exposure` when it matched control to the cent.

- **`design`** always runs. **Every (spec, arm) is a
  trial** (`results.trials`), keyed by a hash of what decides its trades (flies' `defaults`, the arm's
  entry, `symbols`, cadence, fill model): re-running a spec adds nothing, changing a parameter adds
  one. DSR deflates by this count.
- **`holdout`** needs `--spend-holdout` and is spent once per spec, ever. `control` never spends it: it runs beside every arm unjudged, and spending it refused every later study's holdout.
- **`all`** is one run over the whole history, from the design window's start (or `--from`) through
  what the store holds (or `--to`), for a study declared with split dates: it cuts the sessions at
  them afterwards (`study.rule.cut`). A span that reaches the holdout's dates reads them, so it needs
  `--spend-holdout`, spends it per spec as a holdout run does, and is refused once spent; a forward
  run wholly after the holdout (a forward retest) spends nothing. It counts as a trial as a design
  run does.

Runs made while history waited on a check against the recorder recorded no trial and carry a
`provisional` mark in their stored report; the readout leaves that mark out (`readout.OLD_MARKS`),
and the trial count covers only the runs since. `--provisional` and `--unvalidated-holdout` are
still accepted, so older commands run, and do nothing.

Statistics (`stats.py`) are per session, never annualised: PSR, DSR at the trial count, minimum track
record, and a stationary-bootstrap interval. The fill model is flies paper's own (`FILL_MODEL`).

**MEIC is the second module (`run meic`).** What differs per module is one `Module` entry
in `runner.MODULES`: schema, fill model, config loader, the spec a trial is keyed on, the replay
command. MEIC replays through `python -m cherrypick.meic.replay run` (its own engine, tick by tick at
paper's 60 s cadence) from a snapshot of BOTH its files, `meic.json` and `meic.risk.json`
(`$MEIC_CONFIG` / `$MEIC_RISK_CONFIG` for the subprocess), and reads back through `core.ledgers`'
`meic_ic` reader. A MEIC trial is keyed on the arm's params merged over the base with comments
dropped, so an inherited base key that changes is a new trial for every arm, and a reworded note is
none. The fence
forbids importing any strategy module (`STRATEGY` in `test_fence.py`): everything is replayed by
subprocess, and MEIC's import would also pull the broker in where the AST scan cannot see it.

**Declared gaps:** the suite's events calendar does not reach the history (2022–2024 read unknown on
BEA, FRED and FOMC; 2025 on FRED), so an event-conditioned arm cannot be backtested until it is
backfilled; and the vendor store carries no volume, so the regime rows' flow columns are NULL.

## What the package holds

The config, the key verbs, the licence clock, purge, the backup skip, the fence, the store, the
fetch (SPXW 0DTE, any cadence the profile cadence divides), regime rows, the flies
and MEIC runners with their statistics, and the flow fetch (below). The flow test (item 32): the rules are
`flowstudy.py` (pure), the stores are read by `packages/backtest/scripts/flow_signal_item32.py`, which reads its grid
from the plan file (`packages/backtest/scripts/flow_fetch_plan.py`, never recounted from the calendar) and spends the
holdout once (a marker is written before the read).
**Where a history is cut** (`splitrule.py`, pure) is the one rule the package's tools read a split
by; an item's own script keeps its copy. A split date opens the part after it (`part`, `before`). Days
compare as `YYYY-MM-DD` text, a trade by its entry session (`session_of`; none counts as design). A split
falls a share of a span's calendar days in, by Python's `round` (`split_at`; the Builder and the library
take two thirds), and the design part ends the day before it (`day_before`). The runner's windows are
closed intervals (`overlaps`); a whole-history run ends at `OPEN_END`. `tests/test_window_rule.py` pins
every reader to it.

**The suite's trial ledger** (`ledger.py`, `ledger/trials.db` in the data home) is built and not yet read.
A trial is one trade, by its hash, on one window; the runner's design and whole-history runs, a library
plan, an idea search's menu, a settings grid and a variant batch each write theirs there beside their own
store, the batches before their result is written. It holds hashes, windows, the tool and a name, no
figure, so it sits outside `results/` and a purge leaves it. Every count a result shows (`trials_for_module`,
the library's trial count, `p_menu`) still comes from the old stores; `ledger.READ_FROM` names the day
that changes, none yet.
**The end-of-day chain fetch** (`chainfetch.py`, `fetch-chains`, `chains-status`):
- **Event-driven:** a study writes the (name, session, expiry) requests it needs, and this fetches
  exactly those, one session-chain a request, into `vendor/<name>/eod_chains.db` beside the marker.
- **Why event-driven:** the vendor serves single-stock end-of-day chains from 2016 at most, has
  no whole-market daily file, and answers about a request a second, so a full crawl would take weeks.
- **What each request becomes:** complete, empty or refused (with why). A re-run skips the first two
  and retries refusals; a fatal refusal stops the run. Workers share the one session, and every
  write is on the main thread. `fetch-chains` never sends a request for a day that is not a trading
  session (the report's `not_trading`); the path fetch asks trading days by construction
  (`path_days`), and the intraday fetch takes its sessions from its request file unchecked.
- Its first user is edge-hypotheses item 14.
- **Daily paths** (`fetch-chain-paths`): a request names an expiry and a date range, and
  every session's close in that range lands as its own complete session-chain, so a replay can mark
  a held contract each day. **It asks by session, not by expiry:** the vendor's end-of-day endpoint
  costs about the same per session whatever the expiries (one expiry 3-4 s a session, every expiry
  of a session 2-3 s), so one call per symbol and trading day answers every path that day covers,
  and only the expiries some path wants are kept. `eod_chain_days` records each day asked and the
  expiries it held, so a held session is not asked again. A day the vendor holds nothing for before
  a path's first answered session is the expiry not listed yet; one after it refuses the path
  (`path_gap`), so it is retried rather than stored with a hole. An expiry missing from a day that
  answered is that session's answer. A path has no length limit. A request refused again with the same fixed reason as before (`chainfetch.SETTLED`) is
  counted `settled`, so the research queue passes a repeat pass with nothing left to serve. Paths are recorded in `eod_chain_paths`, resumable the same way, and `--stop-by` bounds a
  run as it does `fetch-chains`, so the research queue can run one.
The console's Backtest page reads `python -m cherrypick.backtest read overview|run` (`readout.py`).
The page is always shown; **what shows this package's licensed results fails closed**: the runs and
data tabs, run figures, study reports and notes, queue logs and licensed signal studies are shown
only while the orchestrator's `features.backtest_results` is true (`orchestrator/backtestgate.py`:
the operator's config enabled, today before the licence's purge date, licensed data on this machine),
with the server routes refusing on their own. That runs past the licence's end through the keeping and
final-review weeks, so the results can be read once more before `purge --derived`. A file under
`results/` or `vendor/` counts as licensed. `features.backtest` (the licence active, the key in the
keyring) is the separate question of whether new work may use the vendor.
**`read overview` never counts a store.** Its inventory is the cache as last counted; a
store changed since then comes back marked `pending`. The `inventory` verb does the counting, run by
the supervisor's `backtest-inventory` job. A cold count of the largest stores takes over a minute and
the console's bridge gives a read 30 s, so a read that counted would be killed mid-count and the
page would show "unavailable". Its inventory also carries `freshness` (`read freshness` alone): each
refreshed store's last session answered, per symbol and whole, and how many sessions that is behind
the latest closed session (`stores.freshness`), computed when read from the cached counts and the
calendar. Two or more behind is `behind`; what it cannot tell is `unknown`, never fresh.

**The run cards** (`cards.py`): `read run` also returns each arm's path, drawdown
periods, month and year rows, session and trade anatomy, premium (fee drag, and capture rate from
`core.metrics`), exits (`core.ledgers`' `outcome`), an edge trend (first half against second,
block-bootstrap interval) and an account read. They come from `session_results` and the ledgers a run
keeps under `results/runs/<run_id>/`. They are views: no trial, nothing to the advisor. **The account
is a lens, not a replay**: fixed lots, never compounded, so a chosen capital (`--capital`) changes
percentages only, and is one account for every arm. Absent, each arm reads against its own peak
session risk (MEIC's condors' max losses summed, flies' book peak risk), never one shared peak, which
MEIC's control sampling stream would set for every arm; a schema with neither has no account.
**The health checks** (`health`) put the warnings first, each against a bar declared in
`cards.py`: the result rests on its best five sessions (`core.robustness.best_sessions`), session
win rate under 25%, a losing run of 10+ sessions, a drawdown of 60+ sessions, a decaying edge trend,
fees at 25%+ of premium. A check missing its numbers is left out, never passed. Description only.
**The settings strip** (`arm_settings`): each arm's cadence, fill model and the params
that differ from control's, so a grid arm reads as the setting it tests. A report stores each arm's
spec; a report written before 2026-11-01 reads it from `trials` by hash, and an older run with no trial
row reads `recorded: false`, never "no difference".
**The compounded lens** (`compounded`, `read run --risk-pct`) is the one exception to
"never compounded", and is labelled a lens wherever it is shown: the same sessions re-sized each
session to put a share of the equity at that point at risk (default 2%), one unit being the lots the
replay held that session at its own risk, known at entry: `--risk-unit max_loss` (default) reads the
positions' max loss; `stop` reads what MEIC's stops lose at the trigger with both sides stopped,
(2 x `stop_trigger_original` - 1) x credit, read from MEIC's own ledger (a gap loses more; a schema
without stops sizes nothing under it). Whole units floored as
the headline, fractional beside as the upper bound; a session that floors to none or has no recorded
risk is counted, not hidden. It assumes P&L, fills and fees scale with size, and it is never an input
to a verdict, a trial or the advisor.
**The sizing check** (`sizing`, `read run --capital --dd-pct`) answers how many units a
chosen account can carry: the most whole units whose 99th-percentile drawdown over 100 sessions
(`core.robustness.drawdown_range`, the B1 bootstrap) stays within `dd_pct` of the account (default
30%, the operator's choice), via `robustness.max_size`. It reports what that size
risks a session two ways: max loss, and for MEIC both sides stopped with fills at the 95th percentile
of how far its recorded stops landed past their trigger (cost / trigger, from MEIC's own ledger),
capped at max loss. Only against a chosen capital; a check, never a verdict, and it never writes live
config: a size change stays the operator's, through the module's `live` block.
`read trades --id --arm` lists one arm's trades from the same ledgers (`trade_log`):
each trade's times, its exit reason in the module's words and its money columns as `core.ledgers`
names them, a field the schema does not record as null. Its own read, so `read run` stays light.

`read summaries --ids A,B` gives each run's arms in brief for the console's studies
tiles: the mean net a session, sessions and trades as the run's report states them (never
recomputed), and the running net from `session_results` thinned to 48 points, for a line's shape
only. One read answers for a board's worth of runs (at most 80); an id with no report is listed in
`missing`.

**The trade path** (`tradepath.py`, `read path --id --arm --session --position`): one MEIC
condor through its session, re-read from the store the run read: each side's cost to close at mid at
every stored sample until its own exit, then its recorded exit price; the position's P&L at those
marks; spot and VIX at or before each sample. At mid and before any fill model, so it shows the market
the trade sat in, not a second replay. A leg outside the stored strike band is a gap, never a
neighbour's quote. MEIC only: other schemas name no strikes in their ledgers. A run report records
its store file as `store`; a report written before 2026-10-31 is read against the untagged file at
its cadence.

**The grid block** (`grid.py`): a study that tests one parameter at several values (items
23, 24, 43) writes `grid` into its result file: each setting's own mean net per session, and a label
for the live setting and each passing one (`core.robustness.neighbourhood`, with `not_positive` and
`neighbour_better` taken first because the core's two words misdescribe them). The studies board
draws it. Description only: it never re-chooses a setting or moves a verdict. A finished study gains
the block with its script's `--annotate FILE`, which reads the file and replays nothing, so no holdout
is spent twice.

**The gates-off oracle** (`gateoracle.py`, `packages/backtest/scripts/meic_gate_oracle.py --arm A`): what
each switchable entry gate a MEIC arm has on adds over the trigger it gates. One design run
replays the arm, `A-open` (every listed gate off) and `A-no-<gate>` (each gate off alone); the read
pairs each `-no-` arm with `A` per session (leave-one-out), and credits every `-open` trade to the
gate `A`'s `entry_attempts` refused on the same tick (first refusal only, so overlapping gates go to
the earlier; a spacing or capacity refusal is `path`). MEIC's reasons and keys are spelt here, since
the package may not import it; a test holds them to `paper.py`'s source. A read, never a verdict: the
holdout is refused, nothing is a trial, and no live gate moves.

**Signal studies** (`signalstudy.py`, pure; `packages/backtest/scripts/signal_study.py run --request
FILE` reads the bars; `read signals` / `read signal --name`): a `core.signals` spec's firings and what
the underlying did after each, per horizon and by year, against a control. The rules a change must keep:

- **The control knows only the past.** At each firing minute it takes the sessions that had not fired
  by then. A session that fires later that day is in it, because "never fired that day" would pick
  sessions by their own outcome. Its weights match the firings' minutes.
- **Intraday expected moves read only the vol index's closes from before the entry**
  (`EM_INDEX`, the Cboe files). An entry at 16:00 reads its own session's close.
- **Only exchange trading days are read**, and intraday only sessions whose bars reach the close. The
  recorder writes weekends at a flat price.
- **Event signals are refused**, because the events calendar does not reach the history.
- **Where a result lives depends on whether it is licensed** (`paths.signals_dir`): over the vendor's
  store under `results/`, else beside it.

Descriptive only: no trial, no verdict, nothing to the advisor. A vendor result records
`reads_holdout` when its sessions reach the configured holdout window.

**Automation backtests** (`packages/backtest/scripts/automation_backtest.py run --arms --symbol --from --to
--name [--source]`): the automations group's automations replayed by `cherrypick.automations.driver`, the engine paper runs. The
store is the source registry's best cover for the symbol's same-day chains over the dates (or the one
named); a vendor store only while `licensing.status` is active, so new work never reads the vendor's
data after its subscription ends. An arm that does not expire the session it enters reads end-of-day
chains instead (`dolt-chains`, or `vendor-eod-chains` while licensed, its delta computed from mids by
`core.chaindelta`) at one tick a session, 15:59, with daily bars from the stock history (raw);
A trade that settled with a far leg at its floor carries `floor_settled`, and `core.floortotals` is the one place that splits a total into the whole net (the headline, always) and the net without those trades, which sits beside it and never replaces it (leaving them out is not neutral: the ones held to expiry day skew toward losers). A run's summary counts them and gives `net_priced` and `mean_net_priced`; the run card's tiles, each year's row, the curve (`net_priced`), the drawdown (`max_dd_priced`) and the trade log carry the count and the priced figure; the reference's `floor_settled` and `mean_priced` sit beside its `mean`, whose percentiles, band and sample read the whole list. The grid blocks read the MEIC study documents, whose positions have no far leg, so none is floor-settled there; the Builder's settings grid and the advisor variants score on the whole net and do not show the count. `--min-density` accepts Dolt's thinner years knowingly. An arm that enters inside the session on a
later expiry, or holds a leg on one (`intraday`, `enrollment.run_chain`), reads the symbol's full-set intraday chain stores instead
(`history.IntradayChainHistory`: near at one minute, middle at five, the same-day store for spot where
it holds the session, else the nearest expiry's parity forward), only while the licence allows new
work. An arm that declares a volume symbol reads it
from the recorded one-minute bars (`profile-bars`, regular hours), and the run is refused where those
do not cover the dates. The result is an explore run (no trial, no
verdict; `signal_versions` names each library signal an arm read, by version) under `paths.automations_dir`: `results/automations/` when it read the vendor's store, beside
it otherwise. **A pre-flight runs before the sessions** (`cherrypick.automations.preflight`, its own
progress phase): sampled sessions read for whether the store can price each automation; a check failing
on most of them refuses the run (exit 2, the error the queue row's note) unless `--go-on`, and the
result keeps what it found (`preflight`: the reports, what refused, `went_on`). **`--one-contract`**
replays at one contract with the group's caps set aside, without saving a copy; the result records
`sizing` (`one_contract`, else `as_saved`) and keeps the saved automation, its size rule included.
A one-contract run is never chosen by `ideas plan` (so the grid and the variants never base on one),
never read by `read group-budget`, and never pinned as a reference (the orchestrator refuses it). **The
summary** carries, per automation, `entered` of `available` (the sessions open to it) and `entries`
(`passed_over`, `share`, `floor`, `lost`, `warning`: `automations.entries.entry_share`), the net at each fill
kind (`net_by_kind`), the closes by exit kind with how each was read (`closes`:
`automationcards.fill_model`) and the `exit_rules` it ran with. **A run cut short resumes** (`replayresume`): the replay's book is saved about once a
minute under `results/replays/pending/`, keyed on what it reads (arms, sessions, source and store, the
config, the VIX closes and volumes up to its last session) and the committed trees of its code, and a
retry with the same key carries on from it; uncommitted code never saves. The settings grid and the
advisor variants resume the same way (`exit_grid.replay`), each under its own job with its own script in
the code key; their placebo draws run again.

The Builder's runs (`builder-<name>-<stamp>.json`) are read back by `read automation-runs`
and `read automation-run` (`automationcards.py`, pure): the net is the verdict kind's, every year row is
gross - fees - settlement - slippage = P&L, with the run's own `net["mid"]` beside it as net at mid
(P&L before slippage, context only), trades fall in their exit year, the drawdown is the closed
trades', skips are the driver's own reasons without `entered`, and a change is a key of the automation
each run stored (its switch and notes ignored). The card also carries the run's `sizing`, its
`preflight`, the `saved_size` of a one-contract run (read from the automation it stored), its `entries` as the summary states them (none on an older run, never recomputed), the
`fill_model` (the net at mid, verdict and stress, and the closes by exit kind: read from quotes,
settled at the print, `estimated`, `floor_settled`; computed from the trades, so an older run has it)
and the `exit_rules` of the automation it stored, and that whole automation as `spec` (Compare → settings). The list's rows carry `sizing` and `entry_warning`. `robustness` holds the study kit's reads of the same
trades, in-sample and never a verdict: the 5 best exit sessions (`core.robustness.best_sessions`),
per-trade net with fees and slippage at 1.5x and 2x (settlement never scaled), the block bootstrap
drawdown over the run's own length (resamples cut as runs grow, floor 400, the count shown), and exit
quarters, a quarter counting only with 10 or more sessions traded. `read automation-reference --name
--id` reduces one Builder run to the automation's backtest reference (`automationref.py`, pure), which
the automation page sets paper against: the 10th to 90th percentile of a trade's net (the usual range
is the 10th to 90th), each last reason's count (`reasons`, a short run's too, which the automations
module's entry funnel cuts into steps), the entry rate and each missed reason's share of the sessions, each exit kind's
share, the 10th, 50th and 90th percentile of the running net over the next 20 trades (the stationary
block bootstrap at the kill criteria's mean block, seeded), and the sample a reading needs, computed
(`core.stats.sessions_needed`, the run's mean as the edge); under 30 trades it is `insufficient`.
`read automation-reading --name --id [--declared N]` sets the automation's paper record against that
run (`automationref.reading`, pure; the closed trades through `core.ledgers`' `automations_trade`
reader and the session register's entered and missed days, both read-only from the automations
ledger): each trade's place in the usual range and its percentile among the run's trades, the
running net's place in the band at its own count (the band drawn 20 trades past the record), the
sample (`--declared`, the forward rule's `min_obs`, else computed), both entry rates, paper's exits
by the engine's exit kind (trades, share, net) beside the run's share of each kind (`exits`), and
the road ahead (`ahead`): the run's band of the next 20 trades started from paper's running net now,
empty before the first trade. Its state
is `no_reference`, `no_trades`, `too_few` (under 5 trades) or the running net's place.
`read automation-readings --ids a=run[:declared],...` is every pinned automation's reading in one
read, each cut to a row (state, licensed, paper's trades, place counts, net, mean and entry rate, the
sample, the run's trades, mean and entry rate); a pair that cannot be read carries its own `error`.
`read group-budget --ids a=run,b=run` reads a group's budget from its members' pinned Builder runs
(`groupbudget.py`, pure): over the sessions every run covers, the most the members held at once
(each trade's `risk` from its entry session through its exit session) rounded up to $50 as a max
risk that would have refused nothing the runs entered; each member's own most at once as a percent
of it, scaled to fit 100 when their peaks fell on different sessions, with the sessions each would
have been cut; the worst fall of their net by exit session in dollars; and the runs and their
spans. One licensed run makes it licensed. A suggestion only: nothing applies it.
`read arm-reading --module meic --name ARM` sets a module arm's paper record against its backtest
(`armref.py`): the stored run arm whose spec matches the paper arm's current one in every key but the
arm's own name (a study names its arms for the study), the one with the most sessions where several
do, and none where no run has tried those settings, with no stand-in. Both sides are read per
session, since a module arm can enter many times a session: the run's from `session_results`,
paper's from `core.compare` over the module's current measurement era. Then `automationref.reading`.
MEIC only (flies is retired). Every module run read the vendor's store, so the reply is `licensed`.
`read declared [--name A]` lists every declared idea and setting (`declared.py`): its automation,
result, title and measure from its drafted row, and its one held-out read (verdict and interval) or
none yet, `licensed` as its result is. `core.changes` reads one waiting on its test as `waiting` and
one tested as `closed`.
`read portfolio-sources` lists
every Builder run and every `research/<item>/study*.json` whose arms carry engine trades, for
Compare's portfolio tab (any file under `results/` is listed as licensed).

**The random-entry placebo** (`placebo.py`, #1730) is a
step of its own (`automation_backtest.py placebo --name <run>`): each signal-entered arm's structure,
entered at minutes drawn from its own entries on every session (`placebo.RULE`: 20 draws, one seed),
written once to `<run>.placebo.json` beside the result. The Builder's run queues it (`--queue-placebo`)
when its result is written and a signal-entered arm traded (`placebo.is_signal`: an opening-range break
or a trigger that is not a fixed time). The answer (`placebo.answer`) is yes when the arm's mean net is
above its placebo's per-session mean at t >= 2 and in each half of the run, no otherwise, too few under
30 trades or 20 sessions, a placebo filled on under 20 sessions, or a half with nothing to read. Both
sides are pooled per session, the placebo by stream: draw N is `<arm>~pNN` every session, so the arm's
own limits carry across sessions as they do for the arm. The step refuses a store or session count that
differs from the run's; the card's `placebo` reads `not run` until the file is written, and is None
for a fixed-time entry. **The filtered control** (#1792; `--filtered`, queued beside the plain one) is
the same step for an arm whose intraday signal keeps `only_when` filters (`placebo.filters_of`): the
arm's structure at the plain control's drawn minutes, entered only where every filter holds on the last
bar done by then (a fixed-time trigger with the arm's filters, draw N `<arm>~fNN`), written once to
`<run>.filtered-placebo.json`, and read as "beats a random entry time inside its filters?" on the card
(`placebo_filtered`). An edge that lives in the filters alone beats the plain control and not this one.
A daily signal takes none. Item 90's control is the reference (`tests/test_placebo.py` holds the draws and
the read to its own); items 90 and 97 keep their copies.

**The idea search** (`ideasearch.py`, pure; `ideafiles.py`; `scripts/idea_search.py`) reads one Builder
run and hands back entry filters as hypotheses, never a change. `ideas plan` names the newest run with
120 or more entry sessions and fixes the split two thirds of the way through its span; the
orchestrator puts both in the queued command. The search reads the P&L of trades entered before the
split only (the later sessions are counted by name, for each idea's planned test size). The menu is
fixed in code (`DIMS`, `EVENT_LABELS`): each bin or tail of the prior close's VIX, RSI(14), 200-day
trend and move, VIX over 20-day realised volatility, the opening gap, the weekday and each event
label, read from our own daily bars, VIX closes and the event calendar; pairs are two single bins
of two dimensions. A candidate skips 10 or more design sessions and at most half. It survives only
if the skipped sessions' bootstrap interval is below zero, it beats the best random filter of the
whole menu (`core.stats.menu_placebo`, `p_menu` at most 0.05), no ordered condition is a lone peak,
it loses in both design halves and 3 of 4 folds, each part adds on its own (a pair's second
condition; a tail's widest bin), and the kept trades pay at 1.5x fees and slippage. Holm and BH
over every try are reported beside it. `held_out.testable` is `planned_mde` over the held-out
count against the uplift left after the menu's luck (`uplift_shrunk`). The result,
`ideas-<automation>-<stamp>.json`, sits beside its run (licensed when the run was) with every
session's features. `ideas declare` drafts a surviving testable idea's register row into it (no
figures; the id, study and mechanism are left for the orchestrator, which writes the row into the
register with the mechanism the person typed); a second Declare is refused with the stored draft, so a
register write that failed can be made from it; `ideas holdout` reads a declared idea's
later sessions once, by the rule in its row, and logs each use in `held_out_uses`. A licensed run is
searched or tested only while the licence allows new work. `read idea-searches` and `read
idea-search` serve the Builder.

**The settings grid** (`exitgrid.py`, pure; `gridfiles.py`; `scripts/exit_grid.py`) asks which exits and
width, where the idea search asks which days. A setting changes the trades, so each is its own replay:
the driver takes the run `ideas plan` names (the same split rule, `grid plan`) and replays the
automation that run stored, as the base, and every setting of the grid beside it in one pass of the
automation driver over that run's span and store (`automation_backtest.prepare`, the Builder run's own
choice); `base_matches_run` says whether the base gave the run's trades again, and `base_mismatch`
(`exitgrid.base_mismatch`) where it did not: each session once, the run's only, the replay's only or
both with other trades, and the half days among them, where the engine now makes no entry, so a run
made before that rule differs there alone. A variant batch records both the same way. The grid is fixed in
code (`AXES`), one setting changed at a time: credit stops at 1, 1.5, 2 and 3x, debit stops at 25, 50
and 75%, profit targets at 25, 50 and 75%, a close 15, 60 or 120 minutes before a same-day expiry or 7,
14 or 21 days before a later one, the width (legs placed by points from another leg) at 0.5, 1.5 and
2x, and each exit the automation sets switched off; its own value is the base, a stop kind it does not
set is skipped where it sets the other, a stop its entry can't fire is skipped (`core.structures.entry_kind`: a credit
where every bought leg is a wing placed further out from a sold one, a debit the other way round, both
kinds where the rule doesn't say), and a setting the module's check refuses is listed and never
replayed. Each runs under its own name, its group cap counting only its own positions and any gate
that names the automation naming it. A setting is scored by its per-session change against the base
over the design sessions (0 where neither traded); one changing fewer than `MIN_MOVED` sessions is
listed unscored. It survives only if the mean change's bootstrap interval is above zero, it beats the
best random change of the whole grid (`core.stats.setting_placebo`, a sign-flip max-T, `p_menu` at
most 0.05), it is no lone peak on its axis (`robustness.neighbourhood`, the base at 0 among its
neighbours), it gains in both design halves and 3 of 4 folds, and the change stays positive with fees
and slippage at 1.5x. The result, `grid-<automation>-<stamp>.json`, sits beside its run and holds
every setting's trades over the whole span; its reads (`read settings-grids`, `read settings-grid`)
never serve them, and only `grid holdout` reads a declared setting's later sessions, once, logged in
`held_out_uses`.

**One held-out part per run** (`heldout.py`, pure). Every idea search, grid and variant batch on a run
takes the same split (`ideafiles.run_split`), so the run's later sessions are one part, spent by all of
them. Each result's read says how often in all (`held_out_used`, counted from every result naming that
run across the three tools, `held_out_by_tool`) and how often by that result (`held_out_used_here`);
each held-out test answers with the run's total (`run_uses`). Nothing is stored for it: the count is
read from the results' own `held_out_uses`, once per listing (`heldout.index`). A result file it cannot
read is counted (`held_out_unreadable`) and the Builder then says "at least".

**The advisor's variants** (`variantgrid.py`, pure; `scripts/variant_replay.py`; #1548). The advisor
proposes up to five variants of one saved automation as a sealed batch, from a brief that holds no
figure from any run; this package tests them. `variant_replay.py inputs` prints what the advisor builds
its brief from: the automation as the Builder run stored it, its schema in words from the automations
module's own tables (`builderform.tables`), what the grid and the idea search already try, and every
variant already replayed on the automation with its design-part word only (`variantgrid.verdict`).
`variant_replay.py run` takes the brief and the batch by path and replays nothing until the batch passes
`variantgrid.problems`: both still sealed (`core.jsonio.canonical_sha256`), the batch made from that
brief, both naming this automation, run and split, and the run's own split (`ideafiles.run_split`). The
brief must also have shown the automation as the run stored it, and the batch must not have been
replayed on this run before. Its shape is checked too, since a seal proves only that nothing was edited:
the brief's patchable keys are the advisor's, and at most five proposals, each with its own id. A
variant is the stored automation with only its patchable keys taken from the proposal (`arm_of`): its
size, caps, group and budget stay the run's. Its legs are read in the engine's spelling. A variant is
refused, with why, where the module's check refuses it, where it needs another kind of history than the
run read (same-day, intraday or end-of-day, or another volume symbol,
`automation_backtest.history_kind`), or where it repeats the base, a grid setting or a variant already
replayed on this run (`fingerprint`: names, budget and self-naming gates set aside). That admission is
`variantgrid.admit`, pure, with the module's check and the legs' spelling handed in by the script
(`exit_grid.refusal`, `arms.internal_legs`). The rest are replayed with the base in one pass over the
run's span and store (`exit_grid`'s `the_run`, `the_store` and `replay`). They are scored by
`exitgrid.score`, the grid's own rules, with **every variant already replayed on this run in the placebo
and the Holm and BH count** (`family`, `<result>/<id>`), so each later batch must beat every earlier
try; only this batch gets rows. A variant that changes one number or one `HH:MM` time is also replayed a
step either side (`neighbors`: 15 minutes, or a quarter of the larger of the value and its change, at
least 1 for a whole number; a step onto the base's own value is the base, and one that is another
variant of the batch reads that variant's replay). It must not be a lone peak among them. Neighbors are
never candidates or trials, and any other variant reads `no_neighbours`. The result,
`variants-<automation>-<stamp>.json`, sits beside its run (licensed when the run was), and never
replaces one already written. It keeps each variant's name, change and hypothesis, every refusal, the
batch's hashes and model, and every replay's trades. Its reads (`read variant-batches`, `read
variant-batch`; `variantfiles.py`) serve the rows with each variant's name, change and hypothesis, its
refusals and the batch's ideas, never a trade or a variant's automation. `variants declare` drafts a
surviving, testable variant's register row into the result, for the orchestrator to write into the
register (`variantgrid.declaration`: `setup` the
automation, `side` `variant`, no figures, the model's hypothesis kept as what was proposed and never as
the mechanism), and `variants holdout` reads its later sessions once by the grid's own rule
(`exitgrid.holdout`), logged in `held_out_uses` and counted in the run's shared part; both are the
grid's own code (`gridfiles.declare_item`, `holdout_item`). `read declared` lists a declared variant
beside the ideas and settings. A held-out pass is a reason to try the variant in paper, saved as an
automation and switched off, never a verdict.

**The library screen** (`library.py`; `scripts/library_screen.py`; #1729). Every candidate the advisor's
scout admitted (`advisor scout-admit`, a sealed batch under `data/advisor/scout/`) is an explore run,
never a register item, replayed on the **design part of its window only**. `library_screen.py plan
--batch --candidate --from --to [--source]` reads the candidate from its batch (`library.candidate`: the
scout's kind, still sealed, and the automation still hashing to the trade it was admitted as), loads it
as the module would from no config of this machine's, runs the module's check (`exit_grid.refusal`),
names the grid's settings the check accepts (`exitgrid.variants`, each a trial of its own here beside the
candidate as written, `base`), fixes the split two thirds of the way through the window (`window`, the
idea search's own `split_date`) and writes the plan (`data/library/plans/library-<stamp>-<id>.plan.json`,
no figure in it, write-once). It then counts every point in **the library's trial ledger**
(`data/library/trials.db`: one row per trade hash and window across every batch, the candidate's own hash
as the scout admitted it, hashes and names only), before the plan is written, so a plan on disk is always
counted and a run that never finishes still counts. The ledger sits outside `results/`, so `purge
--derived` does not reset the count. `library_screen.py run --plan` replays the plan's points in one pass
(`automation_backtest.prepare` and `exit_grid.replay`) over the sessions up to the day before the split,
and refuses a plan that was changed (it is sealed), whose split is not the one its window fixes, or whose
points the grid's code no longer gives. A held-out session never reaches a library result. The result,
`library-<stamp>-<id>.json`, goes to its own folder (`paths.library_dir`: under `results/` when the store
was the vendor's), never beside Builder runs, so no Builder reader takes it for a whole run, and is
write-once. Each point's row is its design read (`library.read`): trades, sessions entered, net after
fees and slippage, the net at 1.5x those costs, and **a design pass** (`passes`: at least 30 trades and
20 sessions, both nets positive): worth a look, not a survivor of the library's luck. **The rank**
(`library.ranks`, read by `library results`, never stored since the count only grows) is each point's
deflated Sharpe on its per-session net after fees and slippage (`stats.dsr`), at the ledger's trial
count, the spread of luck taken from every point's own Sharpe; under 30 trades or 20 sessions a point
reads "too few", never a rank, one whose sessions have no spread reads "no rank", and `ranking` lists the
ranked points best first. Return on drawdown, win rate and profit factor never rank alone. **The
placebo** (`library_screen.py placebo --result`, queued by `screen` once its result is written, only for
a candidate that enters on a signal, and again by a retried `screen` while no placebo file exists)
replays the candidate as published and each passing setting at random entry minutes on the same design
sessions of the store the result records (refused when it records none)
(`automation_backtest.replay_placebo`, `placebo.py`) and writes `library-<stamp>-<id>.placebo.json`
beside the result, by point, once; each row's `placebo` reads "beats a random entry time?" or `not run`
until then. A candidate whose signal keeps filters is also queued its filtered control (`placebo
--result --filtered`, `library-<stamp>-<id>.filtered-placebo.json`), read as each row's
`placebo_filtered`. `library_screen.py screen --batch --candidate` is the research queue's job for one candidate
(queued by the orchestrator's `library_queue`): its window and chain store from the automations module's
suggestion (`drafts.draft` from shipped defaults only, as the plan loads it; a candidate our data does
not cover, or whose chains need different stores, is refused and never counted), then `plan`, then `run`,
keeping an earlier attempt's plan on a retry; a candidate already screened answers with its result.
`library results` lists every result's rows with their rank and placebo, the ranking and the ledger's
count, never a trade. Each row also carries **its automation as a person can save it**
(`library.automations`): the candidate as the scout wrote it, read from its sealed batch, and each
setting that automation with its one change (`exitgrid.setting`, the function the grid itself builds
its settings with), so a setting loads to the trade the plan counted; a result whose plan or batch is
gone or changed carries none and says why (`automations_refused`). `library declare --id --point`
drafts a passing point's register row into its result once, for the orchestrator to write into the
register (a second Declare is refused with the stored draft) (`declaration`: `side` `entry`, the scout's
sources and mechanism, the split, the library's trial count as the rival's check). **A signal entry is
declared only once its placebo answers yes** (`why_not_declared`, mutant `library-declare-ungated`):
"no", "too few" and "not run" refuse, and so does a result whose sealed plan cannot be read, since
nobody can then tell what its entry waits for (mutant `library-plan-unread`); a retried `screen` of
such a result queues no placebo and says why. **A signal entry with filters is declared only once its
filtered control also answers yes** (#1792; the Declare boundary is 2026-12-06: points declared before it
were read against the plain control alone). Each row's `why_not` says the same to a reader, and is
empty where the point can be declared.
The held-out test of a declared point is a later replay of the sessions from the split.

**The flow fetch** (`fetch-flow`, `flowfetch.py`; `research/flow-signal-plan.md` step 1): each stock's
day of option prints with the quote at each, grouped into orders by `flow.py` (pure, and the same
rules the broker's nightly feed will import), every order of `flow.KEEP_PREMIUM` or more kept with
its contract's open interest either side, and every order's premium in a per-day histogram for the
top-share rule. Its own store, `flow.db`, in the marked licensed directory. A day waits as
`awaiting_oi` until the next session's open interest is reported, and is fetched again whole.

- **The rules are declared in the plan and never tuned here**: the condition sets, `ORDER_GAP_S`,
  `READ_EDGE`, `CUTS`, `TOP_SHARE`, `OPEN_SHARE`. Changing one is changing the declared test.
- **Most of a day's cost is not the vendor's network**: the library converts the reply row by row
  in Python, and a liquid name's day is hundreds of thousands of prints, so the vendor's reply time
  also varies widely between requests. The full design window across the universe does not fit in
  nights; how it is thinned is decided before any outcome is read (the plan).

**The open-interest fetch** (`fetch-oi`, `oifetch.py`; item 30): each name's open interest per
contract per session, every expiry from the session through `MAX_DAYS` (100) calendar days, one
vendor call a name-day, from a `{sessions: {session: [symbols]}}` plan as `fetch-flow` reads. Its own
store, `open_interest.db`, in the marked licensed directory. Session D's row is the vendor's morning
report, the previous close's figure, so a reading at D's close uses nothing published after it.

**The intraday chain fetch** (`fetch-intraday-chains`, `intradayfetch.py`; item 31): a single name's expiry
chain at the bars of a window of one session (`ThetaDataClient.chain_window`: quote, delta, implied
volatility and the underlying's price per contract), from a `{requests: [{symbol, session, expiration,
start, end, interval?}]}` file as `fetch-chains` reads. Its own store, `intraday_chains.db`, in the
marked licensed directory; resumable, a refusal recorded and retried (one refused again with the same
fixed reason counted `settled`, as the path fetch counts it), `--stop-by` bounds a run, so the
research queue runs it. It, the end-of-day chain store and the add-on store open in WAL
(`chainfetch.prefer_wal`), so the inventory job's count of a large store never holds a fetch's write;
a store busy at connect keeps its mode for that run and switches on the next quiet one. The coverage pilot that decides item 31's basis is `packages/backtest/scripts/earnings_item31.py`
(`plan`, `pilot`); it reads presence and counts, never a price.

A request may also carry `strike_range` (a positive whole number of strikes either side of the money; item
38 asks for 50, its listing probes 2); absent means the whole chain, as item 31's files always have. The
range is no part of a request's identity, so two requests for overlapping bars of one expiry should ask for
the same range, and a file repeating a window with two ranges is refused. Item 38 (the calendars module's
own rule, `packages/backtest/scripts/calendars_item38.py`) finds its start with the same verb: its listing step is a file of
one-bar probes, not a call to the vendor's expirations list, which a `script` row may not make.

A file may name its store at the top (`"store"`), one of `intradayfetch.STORES`: the shared one or the
full set's per-underlying stores (`fullset.INTRADAY_STORES`, same schema). Any other name is refused before
a request is sent.

**The full set** (`fullset.py`, pure; `packages/backtest/scripts/fetch_full_set.py`): SPX, QQQ, XSP, SPY,
IWM, GLD and TLT from 2020-01-01 in three stores per underlying (same-day at 60 s under the `full` tag,
1-7 days out at one minute, 8-90 days out at five minutes) and a fourth for SPX alone, plus every weekly,
monthly and quarter-end expiry's end-of-day path and open interest. SPX's fourth store is
`SPX-long-5m.db`: the standard monthlies 15-120 days out under the AM-settled `SPX` root, every strike,
at five minutes (`fullset.LONG_DAYS`, the spec's `long_root`), so a structure with a far wing (a 3-delta
put about 100 days out) is marked intraday. The middle store's strike range stops short of that wing, so
a study holding one reads the long store alone, never a union with the middle store over the days both
hold. The long part is fetched last, after ten of its own requests as a probe (the nightly refresh drops
the set's probe but keeps this one), and is never planned for an addition. The plan asks for candidate
expiries by the exchanges' rules, never the vendor's listing, so planning holds no vendor session; an
expiry never listed comes back `empty` once. `plan` writes the request files, the script's CHAIN queues
the fetches (a probe first, and another before the long part), and `status` reads overall, per-part and
per-underlying progress from the stores' own ledgers (`fullsetprogress.py`, also `read fullset` for the
console's Data tab). The same-day part's total is the span's sessions less the days its store records as
listing no same-day expiry (`vendor_unlisted_days`, written by every `fetch`; `fetch --listing-only`, a
`fetch-sessions` row's `listing_only`, records them and pulls no session).

**Additions to the full set** (`fullsetadd.py`, the script's `add SYM [--from] [--dry-run]` and
`ADD_CHAIN`): another underlying, added on this machine and recorded in the set's folder
(`additions.json`, never in the repo), planned like the seven (`fullset.plan_added`, its symbol its
root) from its own first session. Every addition shares three declared stores, its rows keyed by
symbol, so adding one declares no file: `added-60s.db` (the `added` store tag, `shared`; the fetch
takes an added symbol as its dataset, `fetch._dataset`), `added-near-1m.db` and `added-mid-5m.db`.
The registry reads which symbols each holds from its ledger's per-symbol spans (`stores._shape`, the
same-day `vendor_sessions` by `trade_date`). While `additions.json` names no underlying, the inventory
marks an absent one of the three `empty` (`stores.UNTIL_ADDED`), not missing: nothing was meant to
write it yet. `plan` writes the additions' files too. The orchestrator's
`fullset_add` queues an addition from the Builder (up to 300 sessions a click).

**The add-on weeklies fetch** (`fetch-addon-weeklies`, `addonfetch.py`; item 35): SPXW weekly put minute
greeks over a bwb position's life, plus a 10:00 strip of ATM calls, from a `{requests: [{expiration, first,
last}]}` file (an expiry and a span of sessions, so a Thursday entry into a Friday is a one-session
request). It writes `addon_weeklies.db`, the add-on standalone study's store, in the shape that study
read; `fetched_spans` records each request and a span replaces only its own sessions. The research queue
runs it as a `fetch-addon-weeklies` row; `packages/backtest/scripts/fetch_addon_weeklies.py requests` works out what the
store lacks. `fetch-oi` keeps only an SPXW weekly's expiries within ten days (`oifetch.WEEKLY_ONLY`),
not the hundred days of dailies the other roots keep.
