# Research records

This folder holds the suite's research: what was tested, how the test was declared before any data was
read, and what it found. These files are records, not documentation of the software. They keep the
wording a test was declared in, because a declaration changed after the fact is no longer a test.

Results computed from licensed vendor data are not here: they stay under `~/.cherrypick` (see
[packages/backtest/CLAUDE.md](../packages/backtest/CLAUDE.md)). Nor is the register or any Result: the
register (`data/research/hypotheses.json`, one row per item with its status, outcome, rule and pointer, and for a closed study another item replaced, that item) and
each item's Result paragraph (`data/research/results/itemNN.md`) live on the machine that ran the studies,
under the home. The research queue records a finished study there itself. `cherrypick hypotheses` checks the
register, and the console's Backtest studies board reads it.

| File | What it is |
|---|---|
| [edge-hypotheses-plan.md](edge-hypotheses-plan.md) | The rule, the declaration template, what the items have found, and the list of items. |
| [items/](items/) | Each research item's declaration, `itemN.md`: the idea stated as the edge it would need, what would falsify it, and the declared test. Its Result is kept on the machine, as above. |
| [history-studies-2026-10.md](history-studies-2026-10.md), [-b](history-studies-2026-10-b.md), [-c](history-studies-2026-10-c.md) | Questions answered from history rather than by waiting: each one modelled, with a pass test declared before the run. |
| [flow-signal-plan.md](flow-signal-plan.md) | Large options orders as a signal: the declared test (research item 32). It failed. |
| [signal-log-plan.md](signal-log-plan.md) | The chart setups' historical study, scored against a matched random baseline. No setup was profitable after costs and better than random. |
| [openingrange.md](openingrange.md) | The frozen contract of the opening-range study (09:30 to 10:00 ET against the session's travel), a declared holdout read by `core.openingrange` and the console. It gates nothing. |
| [range-features.md](range-features.md) | The declared range-features study: four chart features against a HAR baseline for SPX range. It found nothing. |
| [box-edge-0dte-routine.md](box-edge-0dte-routine.md) | A daily SPX 0DTE routine reconstructed from public sessions, tested as reversion at the expected-move box edge (research item 8). It failed. |
| [breakeven-condor.md](breakeven-condor.md) | The 0DTE break-even iron condor and its fit as a MEIC arm. |
| [market-profile-entry-plan.md](market-profile-entry-plan.md) | Market Profile readings as SPX 0DTE entry signals: four candidates, each against the same trade on every day. Closed: all four failed as item 93. |
| [vxm-plan.md](vxm-plan.md) | The contango switch in Mini VIX futures, answered from settlement history. The half-size arm earns less than SVXY for the same drawdown, so it is not built. |

Sources are credited in [docs/strategy-sources.md](../docs/strategy-sources.md), each with our measured result.
