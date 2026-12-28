# Research and backtests

The suite does not take a strategy on trust. An idea is written down as a test, run once, and recorded
whatever it finds. This page explains how that works and how to read it: the research register, a declared
test, the research queue, the backtest package, stock minute bars from Alpaca, and the reports the console
draws from them.

## The licence rule

**Vendor data, and anything derived from it, stays under `~/.cherrypick`. It never goes into the repo,
a pull request, an issue, a screenshot or a post.**

Backtests run on historical option quotes from ThetaData, under a personal-use licence. The licence
forbids passing the data on, and requires it to be deleted within 30 days of the subscription ending. A
result computed from the data counts as the data. That covers a table, a chart, a headline number or a
screenshot of the Backtest page.

- Keep results and reports on your machine.
- A write-up that leaves your machine says what a test decided (it passed or failed) and where the local
  result file is. It never says what the data showed.
- The repo, its issues and its pull requests are public. Do not paste backtest output into any of them,
  including to ask for help.

The Backtest page repeats a licensed-data note at the top of every tab for the same reason. This guide has
no screenshot of it.

## The research register

Each research item's declaration is its own file, `research/items/itemN.md`: the idea stated as the
edge it would need, what would show it wrong, and the test. `research/edge-hypotheses-plan.md` holds the
rule every study is judged by, the declaration template, a short summary of what the items have found,
and the list of items, one `### N. <title>` heading per item linking to its file. Many items concern
the retired modules.

The register and the results live on your machine only, never in the repo, under the home's
`data/research/`:

- `hypotheses.json`, the register: one row per item with its declared parts, its rule, its status, its
  outcome in words and a pointer to its declaration. Every reader (the `hypotheses` command, the Studies
  board, the scorecard, the retests) reads it there; a home without one reads as an empty register.
- `results/itemNN.md`, each item's Result paragraph: what the study found and what that decides.

A new study is declared in one PR: its item file, with its register row in a fenced `register-row`
block inside it, and its heading in the plan's list (`tools/study_new.py` prints one to fill). The register imports that row the first time
it is read after the PR lands, and never changes a row it already holds. An idea, a setting or a
variant found for a saved automation, or a library setting, is declared from its result instead: Declare writes
its register row on this machine, the next free item number, with the mechanism the person typed (the
library's scout gives its own) and a pointer back to the result in place of a declaration. Its one
held-out test is run from that tool, never by a script of the chain, and it is never re-run by year. A commit that puts
`research/hypotheses.json` back in the repo is refused, by CI and by the pre-commit hook.

Once the PR is merged and the live checkout is on it, the study queues itself: every five minutes the
`research-auto-queue` job queues the chain of each declared study from item 117 on whose card is
whole, whose first script is committed on main in the checkout and declares a `CHAIN`, and that has
never been queued; a chain you cancel stays cancelled. A study it cannot queue is named on the list
of research tasks that need someone and on the study's waiting-on line, with why. While the live
checkout is off main, nothing queues itself, and the list says so once. A study declared before item 117 is queued by hand with
`run.py queue-chain`.
A running task that has reported no progress for ten minutes is on the same list, with how long it has
been quiet: its script has a stretch it does not count, which is a fix to the script.

A forward-only study reads rows that arrive after its declaration, so it is read more than once. Its
script declares `REREAD_DAYS = N` beside its `CHAIN` (1 to 90), and once it has been read the same job
queues its chain again N days after its last row finished, while its register row is `declared` and its
newest result says only `no verdict`. A pass or a fail stops it for a person to record, since a later
read could move it, and so does a newest row that failed or was cancelled. Below item 117 the first read
is queued by hand; from 117 on the job queues it too. The queue, which records a result from 117 on by
itself, leaves such a study's `no verdict` unrecorded, so it stays `declared` and is read again; a pass
or a fail it records as ever. Between reads its
waiting-on line says when it is read again, and a result that says only `no verdict` is not a
verdict to record. A study whose script has no `CHAIN` (a tracker run by hand at its declared sample)
waits on its sample, not on a queue. Its script may declare that sample as `SAMPLE`: the module, its
`core.ledgers` reader (`schema`), the arm, the first session counted (`since`), the count declared
(`needed`) and its `unit` (`cycles` or `sessions`). The board then counts the sessions in which that arm
closed a trade, for example "Paper cycles: 2 of 40", and once the count is in, asks you to run the script
and record the verdict. It only counts; it judges nothing.

The block carries the study's **card**: its purpose, its hypothesis, what we hope to find, and what
changes if it passes and if it fails, each a sentence or two in plain words with no decimal or dollar figure. A block
without its whole card is refused, and a later correction to a declared card reaches the register
with its PR. A study declared before item 117 has its card written on this
machine with `run.py study-card --study itemN --card '{...}'`; `run.py hypotheses` lists the ones
still without one. What was done about a result (proposed, done or declined, with a link) is
recorded the same way with `--acted` once the study has a verdict, and never in the repo.

Every study says what it is waiting on in one line: you, the queue, forward data, a code change, or
nothing. A study judged only on paper shows how many sessions it has of how many it needs and, once
the pace can be told, about when. A pass, or a fail whose card says something changes, stays on the
awaiting-a-decision list until an action is recorded for it; a card whose `if_fail` starts with
"Nothing" asks for none. `run.py hypotheses-board` carries the line on each row, and both it and
`run.py hypotheses` carry the list.

When a queued study's `study` row finishes with the study kit's verdict block (computed from the declared
rule), the queue records it itself: the row's status (passed when an arm passed, no verdict when no arm was
judged, else failed), an outcome line of words (each arm and its verdict), the result file, when and by
which task, and the Result paragraph drafted from the block. Its finish notice names the verdict and says it
was recorded. A study is recorded once; a re-run never rewrites it.

From item 117 on, a study may judge itself by a rule the kit does not compute. Its result then carries
one shape (`cherrypick.core.studyresult`): the rule it judged by, echoed; each arm's `n`, its word
(`pass`, `fail` or `no verdict`) and a one-line `why`; and the verdict again by arm. The queue records it
when the echoed rule is the RULE (or FORECAST_RULE) its script declares on main, with an outcome of words
and a Result paragraph giving each arm's why. Its smoke is held to the same shape against the same rule,
so a study whose result could not be recorded fails in minutes rather than after its whole run. A study
from the scaffold writes the kit's block with each arm's why, which is in the shape, and its test file
checks it. Its `plan` and `study` steps are the study kit's (`study.common.step`): the script holds only
what its declaration decides.

A study the queue could not record (an older result without the kit's block, one that finished before the
queue recorded verdicts, or one it refused, with why in the finish notice) is recorded by hand:

```
python tools/record_verdict.py item90 --dry-run   # what would be recorded, printed
python tools/record_verdict.py item90             # record it
python tools/record_verdict.py item90 --status failed --outcome "fail: ..., by the declared rule"
```

The last form is for a result without the kit's block: read the declared rule, and write words only.

**What a study reports beside its verdict covers only what that verdict read.** When the design fails,
the holdout is not read, and nothing in the result file may show it: no holdout report, no table by
year that runs past the split, no trade dump of its dates. A new study cuts every such figure with the
study kit's `reported` (a study from `tools/study_new.py` gets the cut from `study.common`). A recorded study whose files do show
a holdout its verdict left unread is marked on its register row, by hand:

```
python tools/mark_holdout_seen.py item92 --why "its reported block covers the holdout" --dry-run
python tools/mark_holdout_seen.py item92 --why "its reported block covers the holdout"
```

A marked study's holdout is spent: a re-test of the idea has no clean holdout. The console's Report tab
shows a marked study's design window only and says why; the Studies tab shows its verdict words but
not its result notes or settings grid, which can carry the holdout too; and `hypotheses --similar`
names the mark on any look-alike it lists.

**A study another item replaced names it.** A closed study (retired, failed or no verdict) whose
question a later item now answers carries `superseded_by` on its register row, by hand; `--retire`
closes a declared row as retired in the same write, and `--undo` takes the mark off:

```
python tools/supersede_study.py item69 --by 121 --why "the weekly-put automations carry it" --retire --dry-run
python tools/supersede_study.py item69 --by 121 --why "the weekly-put automations carry it" --retire
python tools/supersede_study.py item69 --undo
```

On the Studies tab a replaced study carries a muted `replaced → #N` chip and its successor a
`replaces #M` chip; in a study's dialog each is a hover card with the reason and a link to the other
study. A study its `forward` block judges carries a blue `forward` chip (a paper arm with no script) or
`replay + forward` (both), with what it waits on in its hover card. A retired row is never read
forward. The chip follows the `forward` block alone: a study whose script waits on paper data it reads
by hand (item 69) or on forward rows of its own (item 107) has none.

Check the register with:

```
python packages/orchestrator/run.py hypotheses
```

It prints whether every row is well formed and every pointer names a real heading, any study in your queue
or result folders with no row, the next free item number, and any logged rule change that is due a
re-read. It exits non-zero on a problem. To see rejected look-alikes before declaring a new idea, give it
a proposal:

```
python packages/orchestrator/run.py hypotheses --similar '{"setup": "down-day", "structure": "put-bwb"}'
```

A rejected look-alike is named in the declaration, so a retest is a choice that is said out loud. (In
Windows PowerShell, write each inner double quote as `\"`, or run the command from Command Prompt.)

Two more commands read the register:

- `python packages/orchestrator/run.py hypotheses-board` prints each item with its verdict, its queue rows
  and its result files. It is what the Backtest page's `studies` tab draws.
- `python packages/orchestrator/run.py study-report --study item69` reads one study's result files as a
  report. Both read licensed result files, so what they print stays on your machine.

## A declared test

A test is **declared before it is run.** The declaration fixes four things, and none can be changed after
the data is read, because a rule changed after the fact is no longer a test:

1. **The rule:** what is measured, and how a trade is built.
2. **The windows:** the data it may use, and any split dates that divide it. The study runs **once
   over the whole history**. By default that one read is the verdict (no split). When the owner asks
   for a split, the result is cut afterwards at the declared dates: a design part, where the rule is
   set and looked at, and a holdout part, read after a design pass to check that the result was not
   fitted to the design part. A declaration may name several splits (walk-forward folds, say). Each
   trade belongs to the part holding its entry session, and a split date is the first day of the part
   after it. Only the declared splits decide the verdict;
   any other cut of the same run (years, regimes) is reported beside it, never judged.
3. **The pass test:** the statistic and the bar, in words and numbers, and that it must hold in both
   halves of time. Larger studies add that it holds in both halves of the names. Every new study is
   judged on three bars, which suit a book run for capital efficiency, a small delta and no tail risk:
   - **capital:** each trade's net, less the T-bill rate on its buying power over the days it was
     held, is above zero with a one-sided t at the declared bar;
   - **tail:** a bad year is earned back within two years: the 99th-percentile drawdown over one
     year of trades (a bootstrap of the study's own trades) is smaller than two years of mean net. A
     study declared before item 147 is read at one year, the bar it was declared on;
   - **delta**, for a structure with net delta: its net less the same delta financed on the same
     capital is above zero, so the result is not just the market's direction.
   Holding the same delta in shares is not a rival. Same-capital rivals (a long call or put at the
   same maximum loss, one side of a structure alone, the plain condor or strangle at the same buying
   power) are reported beside the verdict, never judged. A share-holding module (the ladder) is
   judged against holding its own shares, which is the choice it makes.
4. **The sample:** how many sessions or trades it needs, so that "no result" is read as "too few to see an
   edge larger than X" and not as "no edge".

The declaration also says which rival explanations could produce the same result, and the check that rules
each out. A result that passes is then re-read with its parameter's neighbours (is it a plateau or a lone
peak), at higher costs, and with its drawdown range. Those are reported beside a pass. They are never used
to choose the setting again.

The verdict is one of passed, failed, no verdict (too little data), or observation. A study that fails is
kept. The register's negative results are the point of it: most ideas that look good do not survive
costs, and the register is where that is written down. Nothing is built from an item until
it has passed.

## The research queue

A long study can mean hours of data fetching. The research queue runs such tasks in two lanes (fetches one at a time on the vendor's one session, and scripts two at a time beside them), from rows
in a table, so a task does not die with your terminal and never collides with the nightly fetch. The
supervisor's two queue jobs each take their lane's next ready row every minute.

A row is named `study/step`, such as `item69/study`. Rows run in priority order, oldest first among equals.
A row can wait on another (`--after`), for a time (`--not-before`), or for a free vendor session. A fetch
that reaches its stop time or the nightly window stops and is queued again to resume, and so is one
that found its store locked by another writer, or that fetched nothing at all, once each.

| Command | What it does |
| --- | --- |
| `python packages/orchestrator/run.py queue-list` | The rows, newest first, with why each queued row is waiting and where a finished row's result is. `--study item69` narrows it. |
| `python packages/orchestrator/run.py queue-priority --task-id 12 --priority 5` | Reorders a queued row. A higher number runs first. |
| `python packages/orchestrator/run.py queue-cancel --task-id 12` | Cancels a queued row. |
| `python packages/orchestrator/run.py queue-stop --task-id 12` | Stops a running row. Within a few seconds the queue ends the task and everything it started, removes the run's progress files and any output this run wrote, and marks the row cancelled. |
| `python packages/orchestrator/run.py queue-retry --task-id 12` | Runs a failed or stopped row's job again, as a new row with the same name and arguments. Rows that were held behind the failure then wait on the new row. Refused while the row waits for your decision. |
| `python packages/orchestrator/run.py queue-dismiss --task-id 12 --why "replaced by item 70"` | Sets a failed or stopped row aside with your reason, so it stops asking for attention. It stays in the list as failed. For a re-run that needs your decision, this keeps the recorded result. |
| `python packages/backtest/scripts/reproduce_studies.py accept --study item72` | Records a re-run whose verdict changed over the recorded result, keeps the old result as a backup, and sets the row aside. |
| `python packages/orchestrator/run.py queue-run --lane vendor\|local` | What the two jobs run: one lane's ready rows one after another until none is ready. You rarely run it by hand. |
| `python packages/orchestrator/run.py queue-add --study item69 --task script ...` | Adds a row. `--task-args` is a JSON object whose keys depend on the kind. |

A row can only be one of a short allow-list of kinds: the ThetaData fetches, or a
`script` that is a file already committed to the repo. It is never a command you type, because the
supervisor runs with your credentials in reach. That is why `queue-add` is mostly used by a developer, or
with Claude Code, alongside a study script. The full list of kinds and their arguments is in
[orchestrator-cli.md](../orchestrator-cli.md).

## The backtest package

`packages/backtest` replays the suite's own rules over years of ThetaData history, so a question can be
answered in weeks instead of waiting for paper arms to gather sessions. It never trades and never touches a
live loop. It reads a local store and reproduces exactly.

### Setting it up

You need a ThetaData subscription that covers what you will fetch, named in the config's
`vendor.subscription`. Options Value (intraday quotes from 2020) is enough: the fetch computes delta
and IV from the quotes. Options Standard adds the vendor's own greeks, option prints and history
from 2016.

1. **Store your API key in the keyring**, never in a file:

   ```
   python -m cherrypick.backtest key set
   ```

   If the key is already in the `THETADATA_API_KEY` environment variable, `python -m cherrypick.backtest key
   import-env` copies it once. Then remove the variable. `key status` says whether a key is present, and
   never shows it.
2. **Write the config.** Copy `packages/backtest/config.example.json` to
   `~/.cherrypick/config/backtest.json` and set `"enabled": true`. An unknown key is refused with its
   path, so a typo fails loudly.
3. **Install the vendor library**, which only the fetch needs:
   `pip install -e "packages/backtest[thetadata]"`.
4. **Check it:** `python -m cherrypick.backtest status` shows the config, whether the key is present, the
   store and the licence clock.

### Fetching and running

```
python -m cherrypick.backtest fetch --cadence 60 --from 2022-05-16 --to 2026-10-16
python -m cherrypick.backtest coverage --cadence 60
python -m cherrypick.backtest run meic --arms control --window design --cadence 60
```

- `fetch` is the only command that uses the network. It skips sessions already complete, records every
  refusal with its reason, and is resumable. History is fetched at 1 minute (`--cadence 60`).
- **Run one vendor client at a time.** Your account has one session. A second login, such as the vendor's
  own terminal, ends the fetch's.
- **A store is taken as recorded.** Data from our own recorders or a subscribed vendor is not checked
  against another source before a run.
- `run` replays a module's arms. `control` always runs beside the arms you name, and each arm is paired
  with it. The windows are `design`, `holdout` and `all`: `all` is one run over the whole
  history that a study cuts at its declared split dates afterwards. Any window runs as often as
  asked. A design or `all` run is recorded as a trial, so a result is
  judged against how many things were tried.

### Fetching the full set

To have the same history the suite's own studies draw on, fetch the full set: option data for SPX, QQQ,
XSP, SPY, IWM, GLD and TLT from 2020:

```
python packages/backtest/scripts/fetch_full_set.py plan
python packages/orchestrator/run.py queue-chain --study fullset --script packages/backtest/scripts/fetch_full_set.py
python packages/backtest/scripts/fetch_full_set.py status
```

`plan` writes the request files and prints how many requests each part holds and the most disk the
intraday parts could take (a few hundred gigabytes, so point `store.dir` at a big drive first).
`queue-chain` queues the fetches on the research queue: a ten-request probe first, so a subscription that
cannot serve the set stops at once, then each underlying's same-day expiries, the end-of-day chains,
open interest, the expiries 1 to 7 days out at one minute, those 8 to 90 days out at five minutes,
and last, for SPX, the monthlies 15 to 120 days out at five minutes with every strike.
It runs for days at up to four requests at a time, and resumes wherever it stopped. `status` shows how far it
has got, overall, for each part and for each underlying, and so does the **Full set fetch** card at the
top of Backtest → Data. To bring the set up to date later, run `plan`
and `queue-chain` again: only what is new is fetched.

To fetch each new session automatically, set `"backtest": {"fetch": true}` in `~/.cherrypick/config.json`
and run `python packages/orchestrator/run.py install` again. The `backtest-fetch` job then runs at 18:45 ET
on trading days. It holds the vendor account's session while it runs.

### Where the data and results live

Everything is under `~/.cherrypick/data/backtest/`:

- the vendor store, by default `vendor/thetadata/`, one file per dataset and cadence;
- results, runs and reports under `results/`, and nowhere else.

The vendor store can be large (tens of gigabytes). `store.dir` in `backtest.json` points it at a bigger
drive, or you can keep the whole `data/backtest` folder on one, such as `D:`, as a directory link, which
leaves every path in the config unchanged. The data directory carries a marker file. The nightly backup
skips any directory with it, and `purge` removes only such directories.

### Ending a subscription

Set `vendor.license.terminated_on` to the end date in `backtest.json`. The licence then requires the data
to be deleted within 30 days:

```
python -m cherrypick.backtest purge
python -m cherrypick.backtest purge --apply
```

The first command is a dry run that lists what would go. `purge --apply --derived` also removes results
computed from the data.

## Stock minute bars from Alpaca

ThetaData is the source for option quotes. For a study that needs a fund's or a stock's own price minute
by minute over years, Alpaca's market-data API is an alternative. The broker's candles reach back only a
few weeks at five minutes and about ten months hourly, and Yahoo's hourly bars about two years. Items 95
and 96 (the share ladder at minute resolution) use it.

**What a free Alpaca account serves:**

- **One-minute bars from 2016** on the consolidated tape, 04:00 to 20:00 ET (pre-market and after-hours
  included). The last 15 minutes are refused, so a fetch always ends before then.
- **The overnight session** (20:00 to 04:00 ET, Blue Ocean), from about September 2024 for the leveraged
  funds checked.
- **Unadjusted prices**, the ones a fund actually traded at. A study applies splits itself.
- Up to 200 requests a minute.

**Setting it up:**

1. Sign up at [alpaca.markets](https://alpaca.markets). A paper-trading account is enough: nothing needs to
   be funded, and the suite sends no real order through Alpaca.
2. In the paper account's dashboard, generate an API key. You get a key ID and a secret.
3. Store both in your keyring. Input is hidden, so nothing shows as you paste:

   ```bash
   python scripts/fetch_minute_bars.py key set
   python scripts/fetch_minute_bars.py key status
   ```

   `key status` says whether each one is stored, never its value. They live under the keyring service
   `cherrypick-alpaca`.

**Fetching:** a fetch names the symbols and the first month, and resumes month by month:

```bash
python scripts/fetch_minute_bars.py fetch --symbols SOXL,TQQQ --from 2016-01
python scripts/fetch_minute_bars.py fetch --feed boats --symbols SOXL,TQQQ --from 2024-09
python scripts/fetch_minute_bars.py status [--feed boats]
```

The day bars go to `~/.cherrypick/data/research/item95/minute_bars.db` and the overnight bars to
`item96/overnight_bars.db`. A month already fetched is skipped, and the current month is always fetched
again. Seventeen funds from 2016 take about an hour at the free plan's rate.

**The rule for this data:** it is free, but for your personal use, like the suite's Yahoo data. It stays
under `~/.cherrypick` and never goes into the repo, a pull request or a post. It is not ThetaData's
licence: nothing has to be deleted when you stop, and a result computed from it may be described in the
plan.

## Reading a study's report

The console's Backtest page (`/backtest`) draws all of this. It is read-only: rows are added from the
command line, never from the page. Its tabs are `studies`, `library`, `queue`, `sources`, `runs` and `data`.

The page is always there, but **anything that shows the vendor's licensed data is shown only while
those results may be**:
- the `runs` and `data` tabs;
- a study's figures, report and notes;
- a queue task's log.

That needs the config enabled, licensed data on the machine and today before the licence's purge date.
So the results stay readable after the licence ends, through the keeping and final-review weeks, until
`purge --derived` removes them. Otherwise those tabs are gone and those panels say "Withheld". The
studies' names, statuses and verdict words, the queue's rows and studies on our own data are always
shown.

### `studies`

One tile per register item, in order: in progress, declared, finished, observations. A finished tile's big
word is the register's status. It reads "2 pass, 5 fail" where the newest result's arms disagree. Chips on
a tile mark a result as **stale** (the study's replay was corrected after the result was written),
**provisional** (the register's outcome says so: an earlier study read the same data, or the holdout was
small), and its window. **This week** lists studies with a result or a finished step since Monday.

Open a tile for five tabs:

- **report:** what the figures say, what to do next with the figure behind each suggestion, the gates in
  plain words, every arm charted by window, and each arm's long run where the study wrote one. It is
  drawn by VIX band: the trades entered with the prior close in each band, their net, mean and
  t against bills (a dash under 30 trades), with a row for the whole run, and the arm's tail ratio
  beside the same figure for holding SPY over the same window. A result with no bands is drawn year
  by year: net, worst drawdown and the market that year, a partial year marked where it starts or
  stops. A study under the yearly rule keeps its years above the bands and adds each year against
  bills: held, fell short, or too few trades to count, with its hard years marked, and "held in N of
  M" for the whole run. Every sentence comes
  from fixed rules in `study-report`, never from a model.
- **overview:** the decision and the run's figures, each arm's net per session and its running net.
- **declaration:** the measure, the sample, the pass test and the rival explanations, as written before the
  run.
- **grid:** a study that tried one parameter at several values draws each value's mean net, labelled as a
  plateau or a lone peak.
- **queue:** each result file's verdicts and the study's queue rows.

### How to read a report

- **The register's verdict decides.** If a script's own word for an arm differs, the register's outcome
  leads.
- **A pass needs both halves.** A result that holds in the first half of the window and not the second
  has not passed.
- **Read the paired difference against the baseline,** not an arm's own net. A rising market lifts every
  arm.
- **"Stale" means re-read.** The result predates a correction to how the replay worked.
- **Provisional is a hint, not a decision.** The outcome says why; a fresh read has to agree.
- **The long run is reported, not judged.** It covers only the parts the verdict read, and a bad year or
  band in it changes no verdict. A band that looks good is a reason to declare a new study, nothing
  more. The SPY figure beside the tail ratio says how the same bar reads on simply holding the market. "From May" in a year's sessions is where the arm's coverage began or widened,
  as when an index added expiries. Its "against bills" column is the one exception: it is the yearly
  verdict's own year bar, shown year by year, so it says nothing the verdict did not already judge.
- **Money is net,** whole-position dollars, with fees shown as a cost already taken out, as everywhere. See
  [money-layout.md](../conventions/money-layout.md).

### `queue`, `sources`, `runs` and `data`

`queue` is what the supervisor is doing now: the running task with its progress (overall, and for each
symbol when the task covers several: a task's detail lists them as `SPX 120/300 (40%)`), what is up next and why
each row waits, and anything that failed in the last 7 days. `runs` is one tile per replay, with a summary
of each arm against `control`, its equity line, health checks and settings. The health checks list the
warnings first, such as a result resting on its best five sessions. `data` shows the licence clock
and a tile per store with what it holds and which sessions were refused.

`sources` lists every data store the suite holds, ours and the vendor's: what it holds, its cadence,
the expiries a chain carries, how many symbols and which dates, read each morning by the
`sources-inventory` job. Its form answers "does our data cover this?": pick a field, a symbol and
dates, and it names the store that covers them, or says why none does (it starts too late, ends too
early, or is thin inside the window). The vendor's stores show only while their results may be shown.

## What to do

- Before you test an idea, check the register for a look-alike. If it has failed, the burden is on the new
  version to say what is different.
- Write the declaration first: the rule, the windows, the pass test. Commit nothing that depends on the
  result until it has passed.
- Use the Backtest page to read verdicts. Do not copy a figure out of it.
- Treat a pass as a reason to run a paper arm beside `control`, not as a reason to change a live loop. See
  [experimenting-with-arms.md](experimenting-with-arms.md).
- If your subscription ends, set the end date and purge.
