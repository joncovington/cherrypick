# Research pages

Two pages look across the suite rather than at one module: Compare at `/compare` and Backtest at `/backtest`. Compare is always there. Backtest is off by default and does not appear until you switch it on. The AI advisor has no page of its own: it proposes variants of a saved automation from Backtest › library's Hand-built tab (see [Suggest variants](strategy-pages.md)).

## Compare (`/compare`)

Compare puts every arm of every module beside its own control, from one reader, so the numbers are measured the same way everywhere. Its tabs are `scorecard`, `arms`, `calendar`, `portfolio`, `signals` and `settings`. Two more, `slices` and `studies`, appear only while licensed results may be shown (see Backtest below).

### The scorecard

Compare opens on the scorecard: one row per arm and automation in the suite's enabled modules. Each row shows:

- **Research:** the register's verdict for the study it carries forward.
- **vs backtest:** its forward check, collecting until its declared sample, then confirm, drift or kill. While licensed results are hidden, a state set against a licensed backtest reads withheld.
- **vs control:** the reading against the arm it is measured beside, as the module's `changes` tab gives it. MEIC's tab may differ: it can read an arm against one other than control, and restarts a count only when a rule change touched either arm.
- **Sample:** how far it has come: the forward check's count against its minimum, or the sessions the control reading still needs.
- **Net and drawdown:** paper's, over the module's current era.

A row that needs a look says why, and those rows come first. The reason is the first of these that holds, worst first:

1. its forward check reads kill;
2. its forward check reads drift;
3. a decision against its control is due;
4. its session net is below zero beyond chance over ten sessions or more;
5. its study failed and it still runs.

Each row links to the arm's or automation's own page where it has one. A box above the table narrows it to the rows that need a look.

### What you see

![Compare arms tab: a scope selector, a note on how the figures are computed, then one block per module with each arm's trades, gross, costs, net and its comparison against control](../images/compare-arms.png)

`arms` is a block per module. A module with no ledger on your machine says so ("No ledger on this machine: no paper ledger"), which is what you see for a module that has not run here. Where a module has trades, each arm gets a row: trades, gross, costs, net, win rate, max drawdown, the mean per session, net per $100 of risk, and then a group of columns against the control, over the sessions both arms closed. Click an arm's row to open its per-trade net histogram.

The scope selector at the top has two settings. "each module's era" is the default and reads each module from its own latest measurement break. "all rows (pooled across breaks)" mixes eras and is a stated widening, never the default.

The risk columns of `arms` give every arm's risk over its own window: peak risk, a drawdown estimate from resampling, and the slippage at which the net would reach zero. `calendar` is a month grid of each arm's settled net per session, with weekly totals. `portfolio` takes one arm from each module and holds them together: how correlated they are, how many independent bets you really have, and whether combining them cuts the drawdown.

`studies` puts picked research studies side by side, window by window, each with its recorded verdict. `settings` puts any runs' settings side by side in the Builder's words, differences only.

`signals` shows a signal studied on the underlying alone, before any option is priced. For each time it fired, it shows what the price did:
- the move to the close and to a number of sessions later;
- how far it ran against the expected move;
- how often it reached a distance you chose.

Each figure sits beside a control: the same minute on sessions where the signal had not fired by then. It is shown by year and for every firing. Studies are run with `packages/backtest/scripts/signal_study.py`. One run on public daily bars or the recorder's minutes is always shown. One run on the vendor's data appears only while the licensed-data feature is on. A signal that does nothing for the underlying is unlikely to be rescued by an option structure built on it. A signal that does something is a lead to declare and test, never a result.

### How to read it

- **Net is after every cost.** Gross less costs, where costs are fees, settlement and slippage for the modules that charge slippage as a cost. MEIC concedes its slippage inside the fill, so it is already in gross.
- **Intervals are bootstrap intervals,** not predictions. An interval that spans zero says the data cannot tell the arm from nothing yet. The "sessions until" column projects how many more sessions the interval would need to exclude zero, at the observed mean and spread. It is a projection, not a forecast.
- **Paired columns use only sessions both arms closed.** A session that only one side closed is counted but never filled with zero.
- **A row marked thin** has too few sessions or periods to read. It is shown and never a finding.
- **The same trap applies as everywhere:** paper is an upper bound. See [strategy-pages.md](strategy-pages.md).

### What to do

Use Compare to decide whether an arm is worth keeping, and be patient. Prefer the paired difference against control to an arm's own net, and a figure over dozens of sessions to one over a few. Don't promote or switch off an arm on a thin row.

## Backtest (`/backtest`)

Backtest shows replays of the strategies over licensed historical data. It has six tabs: `studies`, `library`, `queue`, `sources`, `runs` and `data`. `studies` is what was tested and what was found, `library` is a board of ideas, each screened against our own data, with the ones the data cannot cover yet listed, `queue` is the research tasks the supervisor runs in two lanes (fetches, and scripts beside them), `runs` is the replays, `sources` is every data store the suite holds and what each covers, and `data` is whether the history can be trusted, the licence and the data stores.

**The page is always there; what shows licensed data is not.** Results derived from licensed vendor history may not be redistributed. So the `runs` and `data` tabs, a study's figures, report and notes, a queue task's log and Compare's `slices` tab appear only while those results may be shown. That is from setup until the licence's purge date, which includes the weeks after the licence ends. Otherwise those tabs are gone and those panels say "Withheld". The studies' names, statuses and verdict words, the queue and studies on our own data are always shown. Nothing licensed is shown in this guide, and the data and anything derived from it stay on your machine. The data and anything derived from it never go in a public issue, a pull request or a shared page. How the research register, the queue and the backtest package work is in [research-and-backtests.md](research-and-backtests.md).
