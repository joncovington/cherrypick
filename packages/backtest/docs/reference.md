# cherrypick-backtest: what the package holds

The config, the key verbs, the licence clock, purge, the backup skip, the fence, the store, the
fetch (SPXW 0DTE, any cadence the profile cadence divides), regime rows, the flies
and MEIC runners with their statistics, and the flow fetch (below). The flow test (item 32): the rules are
`flowstudy.py` (pure), the stores are read by `packages/backtest/scripts/flow_signal_item32.py`, which reads its grid
from the plan file (`packages/backtest/scripts/flow_fetch_plan.py`, never recounted from the calendar) and spends the
holdout once (a marker is written before the read).
**Where a history is cut** (`splitrule.py`, pure) is the one rule the package's tools read a split
by; an item's own script keeps its copy, and so does the study kit (`study.rule.part_of`, held to the
same answers by the test, so no finished study's stamp moves). A split date opens the part after it (`part`, `before`). Days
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
Compare → `studies` reads `read study-compare [--ids item122,item123] [--fill model|mid]`
(`study/compare.py`): from each study folder under `results/research/` only `results.json` and its
rows file, `trades.jsonl`, written beside it by the kit (`study/rows.py`): a header with the result's
`inputs`, the fills, the verdict's fill and the study's windows (each judged part with its index in
the block, and each reported-only window), then one line per arm, fill and trade, judged rows cut to
the parts the verdict read. Rows whose `inputs` or judged-part counts differ from the result are
refused. With no `--ids` it lists every study folder and why one cannot be compared (`no rows file`,
`rows do not match the result`, `a yearly rule`, ...). Columns are the picks' read judged parts and
reported windows, identical spans merged, then the whole span. A cell is the recorded part (`verdict`)
on a study's own judged window at its verdict fill, else a `reading` by its rule with no split and no
coverage floor (Holm kept) where its rows cover every session of the column, else words; readings run
in parallel. Beside the table the reply carries `detail` (`study/detail.py`), every figure a reading:
each arm's cumulative net in cents, derived paired differences per column on shared sessions with a
t, each arm in MEIC's VIX bands on the prior session's Cboe close (`core.volindex.closes("VIX")`, a
band holding up to and including its top, plus the trades with no prior close), a declared parent's
trades split by its child's filter with Welch's t (`core.stats.welch`), years, and each arm's whole
span (its tail figures the recorded part's where the span is one judged part on the verdict's fill,
else a reading). `--design-only a,b` cuts those studies before their first split before anything is
summed, and each echoes `cut_before`; `--parents` is a JSON object of each child's `PARENT`.
An observation (`core.observationresult`: declared and run, never judged; written by
`study/observation.py` with no verdict fill, every window unjudged and each arm's `n` its model-fill
rows) is read the same way and never has a `verdict` cell: a result out of its shape, a header with a
verdict fill or a judged window, or counts that differ is refused. It echoes `observation`, and each
arm that replays another study's arm echoes `replays`: that study and arm, `eligible` when the study is
a comparable pick with that arm, both recorded the fill read and their reading rules are equal but for
the tail's seed (`why` when not), the replayed study's `first_split` from its own result, picked or
not, and the arm's `last` row date over every fill. Its pairs and baselines are taken per study it
replays.
`trades.jsonl` is derived like the result: `purge --derived` removes it.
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

A study's `trades` tab reads `read study-trade-report [--ids item158] [--arm A] [--window K]
[--design-only item158]` (`study/tradereport.py`): `core.tradereport` over the same two files, one
report per arm and judged window on the verdict fill, never pooled and never saved. A row maps to a
record with its `cost` under fees (gross is net plus cost), settlement and slippage not recorded, no
credit (its unit differs by script, so the counterfactual reads n/r) and the entry date as its
session. The bands are MEIC's VIX band on the prior Cboe close, and how the trade ended (an
outcome); every candidate reads `not adopted`, a lead for a new declared item. A study is covered
when `compare.load` accepts it, it is judged, and no verdict-fill row has `bp` 1 (nets that are
returns). Not covered: a study with no rows file, a yearly rule, an observation, return-valued nets,
runner runs (`run meic`, `run flies`) and Builder and library runs. With no `--ids` it lists every
study folder and whether its report can be built, with why not. It writes nothing.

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
the code key; their placebo draws run again. Item 90's study (`signal_entries_item90.py`) resumes both its
passes the same way, the arms and then the placebo, whose key also names its draws and their plan.

`read automation-specs [--name N]` (`automationspecs.py`) lists each finished Builder result's stored
automation, by automation and newest first, for the automations module's readiness read: the run's name,
`generated_at`, `sizing`, `licensed` and the automation, and nothing a run measured
(`tests/test_automation_specs_read.py`). A result without its automation is listed with `automation`
null; a file that does not parse is named in `unreadable`.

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
empty before the first trade. Paper's floor closes are counted (`floor_settled`, also on each row)
with the net and mean without them (`net_priced`, `mean_priced`) beside the whole figures, which
every place, band and state reads. Its state
is `no_reference`, `no_trades`, `too_few` (under 5 trades) or the running net's place.
`read automation-readings --ids a=run[:declared],...` is every pinned automation's reading in one
read, each cut to a row (state, licensed, paper's trades, place counts, net, mean and entry rate, the
sample, the run's trades, mean and entry rate, and each side's `floor_settled` and `mean_priced`); a pair that cannot be read carries its own `error`.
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
fixed in code (`DIMS`, `EVENT_LABELS`): each bin or tail of the prior close's VIX, RSI(14), ADX(14)
(under 20, 20-25, 25-40, 40 and over; a bar that lacks a high or low reads none until 14 good bars follow), 200-day
trend and move, VIX over 20-day realised volatility, the opening gap, the session's first entry's
reward over risk (the engine's recorded `max_profit` over `risk`, `session_reward_risk`; bands under
0.25, 0.25-0.5, 0.5-1, 1 and over; a run made before the ceiling was recorded reads none), the weekday
and each event label, read from our own daily bars, VIX closes, the run's trades and the event
calendar; pairs are two single bins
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
both with other trades, and the half days among them, where the engine makes no entry, so an
older run differs there alone. A variant batch records both the same way. The grid is fixed in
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
deflated Sharpe on its per-session net after fees and slippage (`stats.dsr`), at the library's trial
count (`library.tried`: the ledger's rows less each point whose written result shows it entering no
design session, which tried nothing on the data, with points that gave the same design trades on the
same window counted once, whichever candidate or setting they are (`traded_alike`, the trades without
the name they ran under); a point planned and not yet replayed counts alone, and the ledger itself
keeps every planned row; from 2026-12-15, #2098, before which every planned point counted), the spread of luck taken from the Sharpes of every point under the same window rule (a Sharpe
over a few months and one over years are not draws from one spread; the count is the whole library's); under 30 trades or 20 sessions a point
reads "too few", never a rank, one whose sessions have no spread reads "no rank", and `ranking` lists the
ranked points best first. **Each row keeps why its sessions did not enter** (`library_screen.entered`,
`library.ENTRY_KEYS`): the driver's count of sessions by their last reason, the sessions entered against
those open to it (`entries.entry_share`, the Builder run's own reading), the sessions lost by step and
every skip with its step. A point under the floor that entered no session, or under the entry floor's
share of the sessions open to it, reads **"not tested"** with its largest skip by the engine's key and
step (`library.untested`), and so does every point of a result that replayed no session; a signal that is
only rare stays "too few". The reasons move no rank: a "not tested" point's Sharpe stays in the spread
and it still counts as a try. A trigger that never fired and one that lacked the history to compute read
the same key (`entry_not_due`): the engine gives one. A result written before its rows kept them gets
them from `library_screen.py reasons --result`, which replays its sealed plan on the design sessions of
the store the result records and writes `library-<stamp>-<id>.reasons.json` beside it, by point, once
(`library.KIND_REASONS`, never read as a result). It plans and counts nothing, and writes nothing unless
the replay reads the result's own store and sessions. A replay that gives other trades than the result's
(`library.same_trades`, mutant `library-reasons-other-trades`) is refused, and the sidecar then holds the
refusal and no point, so the result reads as it did and is not replayed again. A retried `screen` queues
`reasons` for a result that has neither reasons nor a sidecar.
`library results` reads a row's own reasons, else the sidecar's. Return on drawdown, win rate and profit factor never rank alone. **The
placebo** (`library_screen.py placebo --result`, queued by `screen` once its result is written, only for
a candidate that enters on a signal, and again by a retried `screen` while no placebo file exists)
replays the candidate as published and each passing setting at random entry minutes on the same design
sessions of the store the result records (refused when it records none)
(`automation_backtest.replay_placebo`, `placebo.py`) and writes `library-<stamp>-<id>.placebo.json`
beside the result, by point, once; each row's `placebo` reads "beats a random entry time?" or `not run`
until then. A candidate whose signal keeps filters is also queued its filtered control (`placebo
--result --filtered`, `library-<stamp>-<id>.filtered-placebo.json`), read as each row's
`placebo_filtered`. `library_screen.py screen --batch --candidate` is the research queue's job for one candidate
(queued by the orchestrator's `library_queue`): whether our data covers it from the automations module's
suggestion (`drafts.draft` from shipped defaults only, as the plan loads it; a candidate our data does
not cover, or whose chains need different stores, is refused and never counted), its window as below,
then `plan`, then `run`,
keeping an earlier attempt's plan on a retry; a candidate already screened answers with its result.
**The window a new screen plans on** (`library_screen.long_window`, `window_rule` in the plan and the
result) starts as early as a store kept current covers whole: of the windows the automations module offers
a run from what the stores hold (`enrollment.windows`, the Builder's own list, the vendor's while the
licence allows new work), among those from a store kept current (one of our own, or a vendor store in `stores.REFRESHED`) the
one that starts earliest and is not thin, the first offered on a tie (`store_span`). A vendor store
nothing refreshes is never taken, however far back it reaches. Where none starts before the suggestion's twelve months, the suggestion's window and
store (`suggested`). No person chooses it. A candidate that reads an event whose dates the calendar does
not hold over all of the long window (one it skips entries on, one its exit closes ahead of, or one a signal names) keeps the suggested window,
since an unknown date passes its gate and it would trade through events its rule skips. Whether our data
covers a candidate is still the suggestion's answer alone. The split is two thirds of the way through
whichever window is taken. **The boundary is 2026-12-15:** a plan written before it carries no rule and
reads `suggested`, and a candidate planned before it keeps its plan and its window. A window a person
names to the `plan` verb is marked `by_hand` and shares neither rule's spread.
**A re-screen** (`screen --rescreen`) is the second result of a candidate first screened on the
suggestion's twelve months, on its `store_span` window, named `library-<stamp>-<id>w`
(`library.RESCREEN`; `library.RESULT_NAME` takes that name and no other). Only a candidate nobody could
read gets one: it is refused where any point of the first result reached the floor (`library.readable`,
held by mutant `library-rescreen-readable`), where there is no first result, and where the stores hold
no longer window than the first one's, each before anything is planned or counted. Its points on the
new window are new trials in the ledger. Its plan and result carry `earlier` (the first result's name,
window and replayed days), and a draft declared from it says which days of its held-out part that
earlier screen replayed (`library.earlier_read`), never that they were never replayed. The first result
and plan stay as they were; a re-screen is never screened again. `library_screen.py rescreens --batch
--candidate [--candidate ..]` answers whether each candidate may be (`screened`, `planned`, `eligible`,
`refused`) and writes nothing; the orchestrator's `library-rescreen` verb asks it and queues the rows.
`library_screen.py coverage --batch --candidate [--candidate ..]` answers each named candidate's state and
writes nothing: `screened`, `planned`, `covered` (window and store), `not_covered` or `refused`, from the
same check `screen` refuses on (`assess`), asking about the licence once for all of them. A `not_covered` candidate carries each uncovered need as the
suggestion gave it, with its fixes (`library.fixes`, keyed on the need's shape): `add_to_full_set` for an
underlying outside the full set, `nearest_store`, `monthly_candidate` (a different candidate: a sealed one
is never rewritten; `licensed` where a licensed store holds the monthlies), `no_store` and `none_known`. The orchestrator's `library-uncovered` review and
`library-requeue` job ask it.
**An adapted copy** is that different candidate. `library_screen.py adapt --batch --candidate --change
monthly|daily` writes one copy of a scout candidate with one named change from a closed set
(`library.CHANGES`, `library.adapted`): `monthly` sets `expiry.monthly`; `daily` makes the entry
trigger, and a signal exit's, read daily bars in the closing window, 15:55 to 16:00, with no
`bar_minutes`. It writes only where the parent reads `not_covered`, the copy reads `covered` and the
module's check accepts it, and no copy of the same trade exists; it counts nothing and queues nothing.
The copy's id is its parent's and `a<n>` (`c4a1`), under the parent's stamp, so its result is
`library-<stamp>-c4a1` and never a scout candidate's name; a copy of a copy is refused. Its derived batch,
`data/library/adapted/adapted-<stamp>-<id>.json` (`paths.library_adapted_dir`, outside `results/`,
write-once), is sealed and names the parent batch's home path and hash, the parent's id and trade hash and
the change; the copy keeps the parent's name, title, mechanism and sources and carries `adapted` (from,
change, words), with no store, window or figure. Every other verb takes a copy by its id under the
parent's scout batch (`--candidate c4a1`) and accepts it only as exactly its parent's named change
(`library.adapted_candidate`: the derived batch sealed, its parent hash the scout batch's, the parent
still its trade, the automation the change applied to the parent's). Its plan and result name the derived
batch; it is counted in the ledger when it is planned, as any candidate is; its base row and its drafted
register row say "adapted", never "as published", and the draft's `library` block names the parent and
the change.
`library results` lists every result's rows with their rank and placebo, the ranking and the ledger's
count, never a trade. **It keeps a summary of each result** (`library._summarize`, `summaries.py`) in a
`summaries` folder inside the result's own, so a licensed result's sits under `results/` and `purge
--derived` removes it, and a read with nothing changed opens no result file. A summary holds what that
result and its plan, batch, sidecar and placebo files say, each point's net per design session among it,
and never what depends on the rest of the library: the trial count, a deflated Sharpe, a rank and the
ranking are worked out on every read. It is used only while every file it was built from keeps its
modification time and size, one that was not there included, and only by the code that wrote it (a hash
of the modules that build one); otherwise it is built again. Deleting the folder costs one slower read.
Each row also carries **its automation as a person can save it**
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

**The stock minute fetch** (`fetch-stock-minutes --symbols A,B --from D --to D`, `stockfetch.py`):
each stock's quote every minute from 04:00 to 20:00 ET (`ThetaDataClient.stock_quotes`) and each
session's end-of-day close (`stock_closes`), for every trading day of the span, half days included.
The stock tier serves history from 2021-01-04 (`stockfetch.HISTORY_FROM`), and the verb refuses an
earlier `--from` before any login. Its own store, `stock_minutes.db`, in the marked licensed directory:
`stock_days` (status, minutes, `close`, `fetched_at`) and `stock_quotes` (`ts`, bid, ask and sizes).
Prices are raw, as served: the vendor does not adjust its stock history for splits, and a reader
restates through `study.splits`. Session D's `close` is the vendor's end-of-day close for D, so D's
reference close is D-1's, and the first served session has none. A day is `complete` only with its
minutes and its close, written together; one fetched before the vendor publishes its close is
`refused: no_close` and is asked again. `fetched_at` dates each day's fetch. `stock-minutes-status`
counts days by status per symbol and the complete full sessions short of 961 minutes, never a price.
The research queue runs it (kind `fetch-stock-minutes`), and the full set's last step keeps the stocks
of `fullset.STOCK_SYMBOLS` current each night from 2021-01-04 through the last session, so the store
is a refreshed one (`stores.REFRESHED`). A study reading another stock's minutes adds it to that list
and the script's step together.

**The lean rebuild** (`lean-store --store FILE`, `leanstore.py`): one intraday chain store written again with
its quotes table `WITHOUT ROWID`, under the vendor session's lock so no fetch writes meanwhile, compared row
by row with the old file and swapped in only when they match. The old file stays as `<store>.fat` until
`--drop-old`. `--all` takes every store on disk, the smallest first, and with `--drop-old` deletes each old file
as it goes. A dry run without `--apply`. New stores are still created in the old layout
(`intradayfetch.SCHEMA`); both layouts read and write the same.

**Closed months as Parquet** (`month-store --store FILE`, `monthstore.py`): each (symbol, month) of a full-set
intraday store older than the newest two calendar months becomes one Parquet file in `<store>.months/`, and the
store is rebuilt with the months that stay, the whole request log and `intraday_chain_months`, the list of what
moved. `core.intradaychains` reads both as one store. Under the vendor session's lock, every row of every
expiry is read from the old store and the new one through that reader and compared before the swap; the
old file stays as `<store>.fat` until `--drop-old`. `--all` takes every full-set store, the smallest first. A dry
run without `--apply`. The fetch is unchanged: it writes to SQLite, and an answer for a moved month (a refused
request that came in, a refetch) replaces that window of the file when read, until the next pass writes the
month again whole. A file the store does not name is never read, and the next pass clears it. The inventory
counts moved months in the quotes' rows, span and bytes. `intraday_chains.db` is never moved: finished study
scripts query it directly.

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
1-7 days out at one minute, 8-90 days out at five minutes) and a fourth for SPX and XSP, plus every weekly,
monthly and quarter-end expiry's end-of-day path and open interest. The fourth store is
`SPX-long-5m.db` and `XSP-long-5m.db`: the standard monthlies 15-120 days out (SPX's under the
AM-settled `SPX` root, XSP's under its own), every strike,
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
