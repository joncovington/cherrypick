"""The study kit: the pieces study scripts share, as plain functions and small types (#1068).

A study script under `packages/backtest/scripts/` calls these; nothing here is a framework to
subclass. The kit holds data access, calendars, chain maths and (later) the declared checks, never a
trading rule: where a module exists, a study drives the module's own code.

The kit's constraints (#1068's design comment), in short:

- **Copied, never moved.** Each piece is copied from a script whose results are recorded, and a test
  pins it to that script's copy. Finished studies keep their own code, so no recorded result moves.
  A script moves onto the kit only when a logged correction touches it.
- **No defaults for anything a declaration fixes** (entry tenor and band, deltas, test bars): those
  are required arguments.
- **Costs come from the suite** (`core.fees`, core's slippage), never from here.
- **Deterministic**, and tested harder than any one study (property tests on synthetic chains).

Modules: `calendars` (monthly expiries, entry sessions), `chains` (one expiry's end-of-day chain:
its parity forward, Black-76 deltas at r = 0, out-of-the-money strikes, nearest strike by delta),
`checks` (the three verdict bars every new study is judged on: return on buying power over the bill,
a bad year earned back within the declared time, edge beyond the financed delta) and `rule` (a script's
declared RULE: one run cut at its split dates, a holdout read only after a pass, and the verdict
block the queue and the register read), `reported` (the rows a study may report beside that block:
only those in a part each arm's verdict read, so an unread holdout stays unseen), `holdout` (a run
into the holdout refused unless the study's design result passes every arm), `holdout_arms` (the
arms a runner holdout run may spend: those whose design passed), `inputs` (the
chain paths a study declared in its own requests file, the only ones it may read, and a fingerprint
of what they hold), `run` (what every study's `study` step does the same way: its progress file, the
cut of what it reports beside the verdict, and the result file with a smoke marked for the queue),
`rows` (the per-trade rows beside the result, `trades.jsonl`, cut to what the verdict read),
`observation` (an observation's result and rows: a study declared and run, never judged),
`compare` (studies side by side from their results and rows: recorded parts, readings elsewhere),
`detail` (the readings under that table: cumulative net, derived pairs, VIX bands, a declared
parent's split, years, each arm's whole span),
`bands` (MEIC's VIX bands, core's `volindex.MEIC_BANDS`),
`tradereport` (a judged study's trade-analysis report, `core.tradereport` over its rows, on demand),
`common` (the base of the plumbing each script carried its own copy of: its results folder, the
Treasury rate reader, the zero-bid two-sided test, the licence note, a judged study's result and
rows, and `step`, a script's `plan` and `study` steps), with one module per shape beside it:
`chainsource` (a study on the chain store and its own requested paths), `minutesource` (a study on
a declared window of a minute store), `observed` (an observation's result and rows) and `cli` (the
command line only); for new and rebuilt studies only, never imported by a finished script, and
`splits` (a share path restated across a split from the committed split calendar, `splits.csv`: the
ex-date bar is post-split, earlier prices times `for / to`, volumes the other way).
"""
