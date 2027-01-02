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
  chains, `bands` for MEIC's VIX bands from core), never by loading another study's script. The kit is copied from recorded scripts and
  pinned to them by test; a finished study keeps its own copy until a logged correction moves it.
  A new or rebuilt study takes its plumbing from `study.common` (`out_dir(item)`,
  `rate_reader(stale_days)`, `chain_store()`, `two_sided(q)`, `LICENSE`). A finished script is never
  moved onto it outside a rebuild: `orchestrator/tests/test_study_common_importers.py` lists every
  script that existed when it landed, and a rebuild adds its script to `REBUILT` there.
  Its constraints (no defaults for declared parameters, no trading rules, costs from core) are in
  the package docstring and #1068. **A new study reads the chain store only through `Inputs`**
  (the paths its own requests file names) and writes `Inputs.fingerprint` into its result as
  `inputs`, so another study's fetch cannot move its result and the reproduce step can tell a data
  change (`inputs_changed`) from a code change.
- **A new study reads only the stores kept current** (`stores.REFRESHED`: the nightly `SPX-60s.db`
  and everything the full set writes, its additions, end-of-day chains, open interest and the stock
  minutes of `fullset.STOCK_SYMBOLS` included; a study reading another stock's minutes adds it there).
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
  script and its test file, whose rule test fails until the declaration fills `RULE`. The script holds
  only what the declaration decides: the correction log, an unfilled `RULE` (its tail bar already at
  two years of mean net, `tail.max_ratio`: a script from item 147 on declares it and an earlier one
  never does, which `rule.tail_boundary_problems` holds), the `CHAIN`, `requests`,
  `trades`, `report` and a `result_doc`, and a `main` that parses its command line with `study.cli`
  and hands its `plan` and `study` steps to `study.common.step` on its source,
  `chainsource.source(requests)` (the progress file, the study's own requested paths, their
  fingerprint as `inputs`, the rows beside the result and the result, a smoke always marked for the
  queue). `inputs.smoke` tells `trades` a smoke from the whole run. A `trades` that also prices each
  trade at mid, or keeps more for its own result, returns `common.Fills(model, mid, extra)`: the
  verdict reads `model`, the rows file carries `mid` beside it, cut to the same parts, as a reading,
  and `extra` goes to `result_doc(arms, extra=...)`. The kit is split by shape (`common` the base,
  `chainsource`, `minutesource`, `observed`, and `cli`), and the stamp counts each kit module's own
  imports as the script's, followed through each other (`studyversion.FOLLOWED`), so a study rests
  only on its own shape: a change to the base or to its shape's modules (the kit's `rule`, `run`,
  `rows`, and `inputs` or `observation` as its shape needs, core's `treasury`, a minute store's
  `calendar` and `licensing`) marks its result stale, and a change to `cli`, the command line only,
  never does. Its result is the kit's block with each arm's
  one-line `why` (`common.result_doc`), the shape the queue records a verdict from
  (`cherrypick.core.studyresult`); the test file holds it there and the queue holds its smoke there.
  `--observation` writes an observation's script instead: `RULE` holds its reading bars (the kit's keys,
  no split), an `OBSERVATION` literal names the arms it replays and the sessions already read, and its
  result is in `cherrypick.core.observationresult`'s shape, which its test and the queue hold it to. Its
  chain fetches a sample of 20 paths and runs `study --smoke` on it (`smoke.json`, never a verdict)
  before the full fetch, so a crash or an arm judging no trades shows in minutes (#1072). An arm
  whose gate reads more history than the sample holds is named in the smoke's `warmup_arms` with
  why (item 104's script is the example). On a smoke where some arm traded, the queue passes the
  other empty arms with a warning naming them (a VIX band or rare signal the sample never met); a
  smoke with no trades at all fails on every arm not named, and a full study's empty arm always fails. `--minute` writes a study on a minute store
  instead (items 122-124's shape): a `MINUTE` literal names the store, its window and the smoke's
  sessions, nothing is planned or fetched, its chain is the smoke then the study, and
  `minutesource.source(MINUTE)` reads the window's full sessions (no holiday, no early close) from
  the store opened read-only, refused while the vendor's licence allows no new work. Its `trades`
  hands what it read of each session to `inputs.saw`, which the result's `inputs` hashes.
- **A change to shared study code is reproduced before it merges.** From the PR's worktree (its
  packages first on `PYTHONPATH`), `python packages/backtest/scripts/reproduce_studies.py run`
  re-runs the standing sample (`SAMPLE`; `--studies` for others) by each study's last queue command
  and compares every result file with the recorded one, restoring the recorded folder. Merge on
  `identical`, or on `expected` (the study's correction log grew, or a package it rests on logged
  one); a `differs` is read before anything merges, and so is a `window_grew` (it read its store to a
  later day, so nothing was compared) and a `needs_decision` (a verdict or check changed).
  **On main, an `expected` run that moved only numbers is recorded by itself** (`rerecorded`; the old
  folder is kept beside the re-run). A changed verdict never is: the owner runs
  `reproduce_studies.py accept --study X`, or keeps the recorded result with `queue-dismiss`, and until
  then the queue takes no new row for that study. `accept` leaves the register's verdict as it was.
  The conditions are in the script's docstring. **Merging while a study runs** spoils its re-run only
  when the merge touches the code that study runs on: its own scripts and every package they reach
  (`studyversion.reached`). An automations study reaches everything. **A change to a package's shared replay
  that moves results** (the automations engine's half-day rule) gets an entry in that package's
  `corrections.py` once its moves are read and put down to it, so each study it moved reads
  `expected`, not `differs`. An entry explains every later move in that package's studies stamped
  before its day, so those studies are re-run once it lands, and their new stamps leave it nothing
  to explain. An `identical` study's stamps are brought to the code it ran on,
  so the studies board stops reading it as stale. After the merge, `reproduce_studies.py queue`
  (`--studies` as for `run`) confirms the live checkout with one queue row per study
  (`reproduce/<study>`), each with its own log, verdict and retry; the rows declare one output, so
  they run one at a time. Do not run it by hand while the queue runs one of the sample's studies.
  **It can be stopped anywhere.** The recorded folder waits under `results/research/reproduce/aside/`
  while its study re-runs, and the next run puts back any copy a stopped one left before it runs
  anything; each study's entry is saved as it finishes, so a retry over the same studies from the same
  checkout carries on from the study it was in, and runs the finished ones again only after a merge
  that touched code (`code_fingerprint`). One run at a time (`state/reproduce.lock`): a second is
  refused. A study killed partway, or one that failed, re-runs from its start, except that a study that
  replays through `replayresume` (item 90) carries on from its saved book when its code is committed.
  Each start that fails a study keeps the reason in `reproduce/<stamp>/<study>/failed-<start>.json`,
  since the next run's report replaces this one's; a reproduce process that is itself killed writes
  none. A copy of a study's
  folder in the temp folder (`reproduce-<study>-` and eight characters) that differs from it, or
  whose folder is gone, holds that study (`held`, exit 1) until a person compares the two and
  deletes it.
- **A new study is one read over its whole window** (`splits: []`) unless the owner asks for a
  design/holdout split. A requested split cuts at `2020-01-01`, design from 2000 or the data's first
  session, and reads its holdout part only after a design pass. The plan's declaration template holds
  the rule; declared studies keep their own windows, and the runner's `windows` setting is not a
  study's.
- **A study reports only what its verdict read.** Every figure a result file carries beside the
  kit's block (a breakdown by year or band, other fills, neighbours, a placebo, worst trades, a
  planned MDE, a trade dump) is computed from the rows `study.reported.only_read` keeps for that arm,
  so a holdout a failed design left unread never appears in a file the console or a person reads. A
  recorded study whose files break this is marked `holdout_seen` on its register row
  (`tools/mark_holdout_seen.py`): its holdout is spent, and the Report tab shows its design rows only.
  A study's per-trade rows go beside its result the same way: `study.rows` writes `trades.jsonl`,
  judged rows cut to the parts each arm's verdict read in every fill, its reported-only windows named
  apart, and a new study from the scaffold writes it. Compare → `studies` reads only that file and
  `results.json` (`study.compare`, `study.detail`), and refuses rows whose `inputs` are not the
  result's; its readings under the table also read Cboe's VIX closes. A study that filters another
  names it in a `PARENT` literal (`{"study", "filter": {"measure": "prior_vix_close", "above"},
  "words"}`), which the orchestrator parses and the page splits the parent by; it is added by hand.
  An observation (a study declared and run, never judged: `core.observationresult`) writes its result
  and rows through `study.observation` instead: no verdict anywhere, no verdict fill and every window
  unjudged, so every cell of it on that page is a reading.
- **Every new result carries the long run** (`study.longrun.long_run`, written by the scaffold as
  `long_run`): each arm year by year over the same read parts, with the sessions it traded, its net,
  its worst drawdown, the market that year in words (SPY's return beyond ±5% rising or falling, else
  flat; the year's mean VIX under 16 calm, over 22 volatile, both read only to the run's last trade)
  and a whole-run row. The sessions are stored as pieces (weekdays, the day coverage began, the run's
  last day) for the console to word. An arm with trades also carries `bands`, its trades by VIX
  band (the prior session's close at entry, on `core.volindex.MEIC_BANDS`: count, net, mean and the
  capital bar's t from 30 trades up, or words when the VIX file is not there), and `tail_reference`,
  its tail ratio and the bar it was judged at beside the same ratio for holding SPY over the arm's
  window, on weekly closes. A good band is a lead for a new declared item, never a verdict. It is reported beside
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
- **The runner refuses no span.** A study with a declared split that runs its holdout part through
  the runner hands it only the arms whose design passed (`study.holdout_arms.passed(...)`; item 40's
  script has its own copy), since the runner holds no verdict.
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
- **A finished run's ledgers are compressed in place** (`compressruns.py`, the `compress-runs` verb): same
  bytes, size and modified time, less disk. It takes only a run whose report is written and that no pending
  file names. No study may import it, or a change there marks finished results stale.
- **An intraday chain store may be rebuilt `WITHOUT ROWID`** (`leanstore.py`, the `lean-store` verb): same rows,
  each key kept once. So no code reads a row id of `intraday_chain_quotes`, and a read that needs an order
  says so. No study may import the module, or a change there marks finished results stale.
- **A full-set intraday store keeps only its newest months in SQLite once `month-store` has run** (`monthstore.py`);
  the rest are Parquet files it names. So everything reads those stores through `core.intradaychains`, never by
  SQL on the quotes table, and a new one goes in `fullset.INTRADAY_STORES`. `intraday_chains.db` is never moved.
  No study may import the module, or a change there marks finished results stale.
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

**`windows` are declared once and never tuned.** They are never chosen by the advisor, which
already knows how those years went.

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

**A session settles on the official close** (`officialcloses.py`). `daily_closes` holds the vendor's
index close where the account's index tier reaches the session, else the close in the index's public
daily file (`core.volindex.closes`, source `cboe:index_close`; XSP takes a tenth of SPX's, to the
cent). Only a session neither holds (an ETF
or a stock, or a day the file has not reached) carries the session's last underlying price, labelled
`last_underlying`: not the print, and a study that needs the print refuses it by its label. The
`official-closes` verb counts a store's last prices the public file can replace, and writes them with
`--apply`; the runner folds corrected sessions into a run's data stamp. Every reader settles on what
the table holds, so a close is corrected there and never in a reader.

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
  field. The recorder's gamma came from the live feed. The vendor's IV counts to 16:00 on every day
  and never less than an hour, so it is too low in the last hour and all through an early close.
  There it is solved here from the row's mid (`fetch.profile_ivs`). Sessions fetched before
  2026-12-28 (`vendor_sessions.fetched_at`, whatever their own date) keep the old IV and gamma (#2271)
  until `rebuild-gamma --apply` rebuilds them; without a flag it only lists them. A rebuilt session is
  in the store's `gamma_rebuilds`, its old values in `gamma_before_rebuild`, and `--restore` puts them
  back.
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
python-dotenv without declaring it, so the extra lists both. It also sets floors on certifi (the
login's roots) and grpcio (the data calls' roots): older ones trust a compromised emSign root.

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
and few items), and the same guard. The guard runs in tests and sees SQLite only. In a real run, the
watchdog names a research task that is running but has written no progress for `core.progress`'s stall
time (ten minutes), or no progress file at all, on the list of research tasks that need someone
(`researchqueue.quiet`): a network call, a Python loop or a scan the script does not count shows there.
A keyed fetch opens its progress through `fetchprogress.track`: the whole list split by symbol, the
requests it holds skipped, one count per handled request, a stop note, and `failed` on an abort or an
exception. Every pooled fetch is on it (`intradayfetch`, `chainfetch`, `addonfetch`, `flowfetch`, `oifetch`,
`stockfetch`);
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
- **`holdout`** runs the holdout window's sessions, as often as asked.
- **`all`** is one run over the whole history, from the design window's start (or `--from`) through
  what the store holds (or `--to`); a study declared with split dates cuts the sessions at them
  afterwards (`study.rule.cut`). It counts as a trial as a design run does.

Runs made while history waited on a check against the recorder recorded no trial and carry a
`provisional` mark in their stored report; the readout leaves that mark out (`readout.OLD_MARKS`),
and the trial count covers only the runs since. `--provisional`, `--unvalidated-holdout` and
`--spend-holdout` are accepted and do nothing.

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

**Declared gaps:** the suite's events calendar does not reach the history on BEA and FRED (2022–2024
read unknown on both; 2025 on FRED), so an arm conditioned on those releases cannot be backtested until
they are backfilled (FOMC is held from 2000, `core.calendar`); and the vendor store carries no volume, so the regime rows' flow columns are NULL.

## What the package holds

The verbs, stores, fetches and study runners are catalogued in [docs/reference.md](docs/reference.md): the end-of-day chain fetch, the run cards and health checks, the sizing check and trade path, the gates-off oracle, signal studies, automation backtests, the placebo, the idea search and settings grid, the held-out part, the advisor's variants, the library screen, and the flow, open-interest, intraday chain, full-set and add-on weeklies fetches. Read the entry for a verb before changing it; the rules above outrank it.
