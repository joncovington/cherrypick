# cherrypick-review — Operational Instructions

> Operating contract for the suite's cross-module **end-of-day review**. Suite-wide context is in
> the root [documentation index](../../docs/README.md).

Every session this package answers **what did the suite do today, was it what we expected, and what
should change** — for every module with a ledger reader, together, because answering it per package
produces report families that cannot be compared.

**It is read-only over every other package.** It reads ledgers through `cherrypick.core.ledgers` and
writes only into `~/.cherrypick/data/review`. It never opens, closes, adjusts or cancels anything,
never writes a module's database, and has no broker credentials or network access.

## The artifact is the product

A **fact set**, not a document: one versioned JSON per session, plus renders.

- `eod-<date>.json` — the facts, and the only thing any surface reads;
- `eod-<date>.md` — the human render of those facts;
- `eod-<date>.note.md` — the narrative, beside the facts, never inside them.

Nothing downstream re-derives. The render, the console page and the narrative read the same JSON, so
they cannot disagree.

## Rules the fact set enforces

- **`None` is not zero.** A field with no recorded value is null (averaging missing slippage as zero
  understates a module's cost).
- **Costs are separate columns** (fact set v10): `fees`, `settlement` (null and counted when
  unrecorded) and `slippage` with its `slippage_basis` (`in_gross` for meic/flies, a charged `cost`
  elsewhere), from `core.ledgers`' record parts. The total `cost` stays beside them for older readers.
- **Effective sample sits beside raw N.** Trades sharing a symbol and session share one market event.
- **Measurement breaks travel with the numbers**, and results either side are never pooled. A module
  with no breaks table reports `null`, not `[]`, so a trend cannot assume continuity it never verified.
- **A session is `provisional` before it is `final`.** 0DTE modules complete at the close; earnings
  settles the next morning, so session D is finalised on D+1.
- **`carried_overnight` is read as of the session's close.** `build_module_facts` asks
  `core.ledgers.OPEN_AS_OF_READERS` which positions were held at that close (rule in the ledgers module
  docstring), so a rebuild of a past session answers what it did on the day, however much has closed
  since, and a ledger correction that changes what was held shows in the rebuild. The block is the
  positions the session put on and held past its close. The provisional pass and the 10:15 final pass
  read the same way, so earnings' overnight settlement does not drop a position from session D's set.
  A row closed with no exit date recorded cannot be placed in time and is left out.
- **Every module with a `core.ledgers` reader is reviewed.** A module with no results reports as such;
  being absent is a different, wrong statement. `tests/test_module_coverage.py` drives off `READERS`
  and fails on a reader with no `MODULES` entry, on a reviewed module naming a nonexistent schema, and
  on a module missing from `HEALTH_READERS` or `EXPECTED_READERS` (which `build_module_facts` indexes
  directly).

## The arms are the experiment — never collapse them

A module's arms run against the same underlying on the same sessions: a paired comparison, and the
reason they exist. A module-level total averages them and hides the finding (one arm can take no stops and return well while a sibling stops a quarter of its book). So `by_arm` rides on
every module block and every trend (`by_profile` before fact set v8), grouped through
`cherrypick.core.profiles.group_by_tag`
(never a hand-rolled grouping). The render shows the table only when a module has more than one arm,
because a one-row comparison table implies a comparison. An arm that degraded to the control's own
strategy is not an independent observation: `centred_by` and the render's collapsed-arms note say so.

**MEIC sets arms apart** (fact set v11), by the console's rule (#1738): `meic_set_apart_group` names the
sampling arm `control` and the past advisor arms `advised:*`, whose hundreds of condors a session would
make any pooled MEIC figure theirs. MEIC's `return` is the arms' own; `pooled` holds the figures it is
of and `set_apart` one line per group left out. `results`, `by_arm` and `concentration` stay the whole
ledger, and the render's module table gives each line a row. The console's set-apart test runs this
rule over the same arm names as its own.

A trend reads the arm rows through the same rule: `arms` holds the pooled arms' closed, net and win
rate, and `set_apart` each group's. The render's Trend row is the arms', with each group on a line
under the table.

**Concentration** (fact set v6) rides beside it: each arm's contribution, the largest, the net without
it, and `sign_flips_without_largest`. **Read `sign_flips_without_largest` first** — a total that
changes sign without its biggest contributor measures that arm, not the module; being *dominated* is
not being *inverted*, and a flag that fired on both would be ignored. Two shares: `share_of_net`
(signed arm/total; may exceed 100% when other arms net against the leader; `None` at a ~0 total) and
`share_of_movement` (|arm| / Σ|arm|, bounded). The arithmetic lives in `cherrypick.core.ledgers` so
every module gets the same answer. This package publishes it and labels nothing: whether the leader
clears its module's sample and day bars is that module's rule, so its trade and session counts travel
with it.

## Trends stop at breaks, and suspected breaks get flagged

A trend never crosses a journaled measurement break. A thin window that stops where the evidence stops
is the correct output, not a defect.

Review also **detects** unjournaled regime changes and reports them — it never writes one, because
deciding that a book changed is a judgement about what the module did. The detector needs all three
conditions: a departure from the trailing median, a departure from the preceding session (or one event
re-reports daily), and an absolute floor (or it fires on ratios of trivial counts, such as 6 trades to 2).
Without the second condition one event is re-reported every session until the median catches up.

## The narrative lives outside every package

`scripts/eod_narrative.py` writes `eod-<day>.note.md`. It is deliberately not in a package, so no loop
can import it, no package gains an API key or network dependency, and deleting it costs a note and
nothing else. Four constraints hold:

- it is given **the fact set JSON and nothing else** — no database, ledger or shell — so every claim
  traces to a recorded number;
- it runs on **final sessions only**;
- it is **written once and frozen** — an existing note is left alone unless `--force`, which stamps a
  new version;
- it can only ever **fail to write a note** — no exit path touches the fact set, a ledger or a loop.

`--file-issues` turns recommendations into issues (label `eod-finding`), capped per run and deduped
against open issues.

## Reconciliation is not optional

`reconcile` re-counts each module's totals with **independent SQL** and reports deltas rather than
merely failing. Proving the code equals itself is worthless; the failures worth catching are scope
differences (the earnings reader does no SQL date pushdown, which would report every closed trade as
settling today). Run it after any change to a collector and after any module changes its schema.

Every reviewed schema has its own independent query, bwb, curve, contango, weeklyput, automations and
ladder included. It checks the closed count, gross and cost, and for each multi-day module the carried
count (`carried_overnight.positions`), each by its own SQL. Carried is the as-of rule in `core.ledgers`'
docstring, restricted to rows entered on the session: on the book by the schema's own status rule, and
exited on a later session or not yet. A test holds each table's count equal to `OPEN_AS_OF_READERS`'. A
set written before the carried block is unchecked on it. A session still trading is left out and named in `skipped`, because the status digest refreshes today's
provisional set through the day; every closed session is checked.

**`reconcile --rebuild`** is what the 10:15 `review-final` pass runs. A ledger correction to a past
session leaves its final set disagreeing, so each final set that fails is rebuilt (`build --session
<day> --final`, with its render) and checked again; only what still disagrees afterwards is a failure,
and each rebuild is listed in `rebuilt` (with its error when it raised). A provisional set is never
rebuilt there, and at most the 30 most recent are rebuilt in one pass. A rebuild that would leave a
module unreadable which the stored set had read (a ledger locked at 10:15) is refused and the stored
set stays. A rebuild reads the carried block as of the session's close, so a correction that changed
what was carried is absorbed like any other. The narrative notes are not touched: they are written once, so a rebuilt set can move
under a note written from the old one.

Package guardrail, on top of the root's:

- **The fact set is deterministic; the narrative is not, and is fenced accordingly.** Every figure is
  computed from closed rows; the narrative is generated outside this package by a scheduled agent
  reading the fact set, so a failed narrative can never damage a report.

## Tool Reference

| Command | Purpose |
|---|---|
| `python -m cherrypick.review build [--session YYYY-MM-DD] [--final]` | Build and write one session's fact set. Defaults to today, `provisional` unless `--final`. |
| `python -m cherrypick.review backfill [--since YYYY-MM-DD]` | Build every session any module has a closed trade for. Backfilled sessions are `final` by definition. |
| `python -m cherrypick.review render [--session YYYY-MM-DD]` | Re-render one session's markdown. `build` and `backfill` render automatically. |
| `python -m cherrypick.review reconcile [--since YYYY-MM-DD] [--rebuild]` | Check every written fact set against independently computed ledger totals; reports the delta per module and field. `--rebuild` rebuilds each final set that disagrees and checks it again. |

## Where the shared rules live

`cherrypick.core.ledgers` is the single Python home for per-schema net, cost, capital and session
rules, and for the concentration arithmetic. The orchestrator's report and this package both import
from it. **Do not add another implementation** — its docstring records why.
