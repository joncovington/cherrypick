# Working rules and vocabulary

The root CLAUDE.md keeps a one-line summary of each.

## Deterministic first, and measurement boundaries

**Deterministic solutions are preferred over AI or agentic ones** — a standing preference, not a
prohibition. Where a problem can be solved by a pure function over data you already have, solve it
that way: this suite exists to measure whether strategies make money, and a measurement is only worth
its reproducibility (a deterministic path fails the same way twice and can be re-run over last month's
rows). That is why `engine.py`, `management.py`, `fly.py` are pure functions over a pre-fetched
snapshot. Network/MCP dependencies are non-deterministic inputs too: prefer the local stream cache,
and reach outward only to ACT or to confirm a fill — an external streamer once stalled silently for 34
hours and looked exactly like a quiet market. Where AI earns its place, contain it OUTSIDE the
packages, in `scripts/` (`eod_narrative.py`, `morning_narrative.py`, `advisor_variants.py`,
`flies_intraday_agent.py`), so a failure costs a narrative or one arm's decision and never a report, a
ledger or a loop. Leaning away from this is a choice to write down.

**Measurement-affecting changes are batched to declared boundaries.** A measurement-affecting change
alters what a session's numbers MEAN — tick cadence, entry pacing, gate semantics, a net
definition, which arms exist. Each landing restarts the evidence clock, so hold them to a declared
boundary, land them together, and journal the boundary once. A bug fix correcting a number the module
was recording WRONG is not in this category and lands immediately. Pure code changes (refactors, read
surfaces, dedup) aren't either.

## The suite's vocabulary

**An `arm` is one configured variant, run as its own portfolio** — control and treatment, in the
clinical sense. Modules shipped four names for it (`arm` in flies; `book` in bwb/pmcc/curve/calendars;
`risk_profile` in meic; `profile` in earnings). `core/ledgers.py` and the console's attempts reader
(`armColumnOf`) read each of them as `arm`. **The word is `arm`, everywhere a new name is chosen in
the older modules.**

**New work says `automation`.** A strategy built once and run forward in paper or replayed in a
backtest (`packages/automations`) is an **automation**; a set of like automations switched as one is
an **automation group** (the shipped eight are the `default` group). The automations package keeps
`arm` as its config key and in its code, where it was the word first; the older modules keep `arm`
until the plan that replaces them.

**Three words are taken, and must never be used for an arm:**

| Word | What it already means | Where |
|---|---|---|
| `book` | flies' per-session P&L roll-up **of** an arm — a time slice, not a variant | `fly_books`, `book_id` |
| `book` | the paper-vs-live ledger designation | review fact sets, `modules.<m>.book = "paper"` |
| `profile` | a config preset registry | MEIC's arm registry (`meic.risk.json`), `core.profiles.load_profiles` |
| `profile` | the gamma-by-strike curve | `GexProfileChart`, `useGexProfile` |
| `strategy` | earnings' **structure type** (iron_fly vs double_calendar) | earnings is the only two-axis module: profile × strategy |

**Existing spellings are never withdrawn.** A module config is a file a person keeps across upgrades
with no migration, so `books`/`profiles`/`base_book`/`base_profile` resolve for good through
`cherrypick.core.config`. That module also separates what `cfg.get(key, {})` collapses: a registry
**declared empty** is an operator turning every arm off; a registry **absent** is a moved key, and only
that one warns. Every config read defaults silently, so a moved key does not fail — every arm falls
through to its `enabled` default on `defaults`, and the A/B measures nothing while the P&L looks fine.

**A broker account's name is `<broker>.<account>`, lower case:** `tastytrade.ira`, `tastytrade.margin`,
`tastytrade.cash`, `alpaca.paper`. The account part says what kind of account it is. It is never `main`
(that is a login), holds no part of an account number, and `paper` is kept for paper accounts, the only
Alpaca accounts allowed. A name is not a login: one login can hold several accounts. Names are defined in
the suite config's `broker.accounts` (`core.auth.accountnames`), and naming an account lets nothing trade
it. What an arm trades where is written `<arm>@<account>`, as in `pm-200@alpaca.paper`: a label for
people, never a stored key. Live files, jobs and arguments of a tastytrade account keep the login's name.

**Spelling: Python identifiers are American, TypeScript identifiers are British, prose is American,
and `cancelled` is British everywhere including stored values.** The identifiers are the existing
convention (`realized_net` in `.py`, `unrealisedNet` in `.ts`); the boundary re-spells, which is not a
bug to fix. Prose written before the switch to American is converted when its file is next edited,
not in one sweep.

## Three working rules, all learned the hard way

**Measure a duplication before folding it, and normalize the identifier first.** "The same function in
six places" is the least reliable claim in this repo, both ways: one dedup pass found about ten false
premises (helpers that only look alike), and another reported 6 identical functions when there were
**22**, because it hashed table-name constants with the logic. Compare bodies with the varying
identifier normalized out (`python tools/find_clones.py <paths>` does it: names renumbered inside each
function, the words in strings too, and the literal words that differ shown beside each copy), then
read call sites before folding. Where copies differ, ask whether the
difference is the point — `_wing_width_multiple` is byte-identical across three earnings strategies and
stays copied, because it shapes an order and that file says so.

**A guard has to be shown to fail.** The config lints and enforcement tests (same-index correlation,
single cache writer, guarded-live-pointer table) are only worth their failures, and each was verified
by breaking the invariant on purpose and watching it report the right thing. Do the same for any new
one, and drive it off what the system itself declares (a module's config example, its own
`stream_requests` file) rather than a hand-kept list. A green check that cannot fire is worse than no
check: it reads as coverage. A guard on a live-order path adds its mutant to
`scripts/guard_mutants_plugin.py` in the same PR; a test fails a package that can place a live order and
has none. The console's guards have the same table in vitest (`packages/console/tools/guard-mutants/`,
run by `node tools/guard-mutants.mjs` in the console job): a guard on its live-arming surface adds
its mutant there. An ordinary test needs less, but it too is seen to fail once: write it before the
change it covers and run it red (a fix's test fails on the bug, a new behavior's test fails before
the behavior exists), or, written after, break the code by hand once (undo the fix) and watch it fail.
A guard is held to more because a later refactor can stop it firing while it stays green.

**A correction to a study's replay is logged in the script.** A research script (`scripts/*_itemNN.py`)
keeps `REPLAY_CORRECTIONS`: one entry per fix, with the date, the change, the reading that prompted it,
who decided, and whether it came before any arm or outcome was read. The research queue stamps each
output with the version that wrote it (`results.version.json`), and the studies board marks a result
stale once the log grows past its stamp, or once a file it imports changes, other than those that only
find folders or report progress (`orchestrator.studyversion`). A change to a package's shared replay
(the automations engine) is logged once, in that package's `corrections.py`, in the same form: a
result whose stamp depends on any module of that package reads stale once an entry is dated after its
stamp, and the reproduce step reads its moves `expected`. A reproduce run that finds the result
identical re-stamps it on the code now, and its day then counts as the stamp's; one that a logged
correction explains, with only numbers moved, records the new result by itself, and a changed verdict
waits for the owner (`reproduce_studies.py`). A fix to how a replay
reads its data, chooses a strike or gates a run lands with its entry in the same PR. The plan's prose
and the commit say why; the log is what lets a result say which replay produced it.

## Owner's calls

Before a non-trivial change, the user-level `spec-writer` agent writes a spec that goes into the PR
body. It covers the context, numbered acceptance criteria, what is out of scope, and the assumptions
it took. It reads this section for the suite's tags and for the spec rules that apply here. When an
assumption falls under one of these tags, the owner decides it, not the builder:

| Tag | An assumption that |
|---|---|
| `measurement` | changes what a running study measures: tick cadence, entry pacing, gate semantics, a net definition, which arms exist. It lands at a declared boundary, batched (see above). |
| `live` | touches a live order path, a live gate, an arm record, the halt flag, or the console's `live_arming` switch ([packages.md](packages.md) says which package holds which). |
| `money` | adds, moves or redefines a column or total on a surface that shows a trade ([money-layout.md](money-layout.md)). |
| `licence` | reads vendor data or anything derived from it, or could carry such data, or a figure from it, out of `~/.cherrypick` into the repo, a doc, a fixture, a PR or an issue. An ordinary repo edit is not one. |

The suite's spec rules, on top of the agent's own:

- **Console criteria** name the page, both widths (768 and 390), and both account views (one account and `?acct=all`).
- **A new guard** names the mutant it adds. A new test says how it is seen to fail.
- **No figures** from vendor data, the research register or results go in a spec or a PR body: verdicts and paths only.
- **Account numbers** are masked `****1234`.
- **A request that would cross a package boundary** in packages.md becomes the first Assumption, tagged. The spec then describes the version that stays inside the boundary.

The user-level `approver` agent reads this section as well. After review, it labels a branch `low-risk` or
`escalate` and never merges. On top of the four tags, it always escalates a change to:

- the installers (`install.*`, `upgrade.*`, `uninstall.*`);
- the supervisor (`supervisor.py`, `jobspec.py`, `watchdog.py` and `winservice.py` under
  `packages/orchestrator/src/cherrypick/orchestrator/`);
- the console's list of writes in packages.md;
- a guard mutant table.

It takes boundary-reviewer's report as given. A finding graded `blocking` or `owner's call` there
means escalate.

Every PR body carries an acceptance-criteria table, one row per criterion: `met` or `not met`, and the
evidence. The section is in [the PR template](../../.github/pull_request_template.md). A console row
names its screenshot and the widths and account views it was taken at. The table holds verdicts and
commands only, under the same no-figures rule as the spec.

## Formatting

Python is formatted by `ruff format`, which CI checks. The console's scripts (`.ts`, `.tsx`, `.mts`,
`.mjs`, `.js`) are formatted by prettier at 140 columns, set by the override in the root
`.prettierrc.json`. The pre-commit hook formats staged ones, `pnpm format` in `packages/console`
formats all of them, and `pnpm format:check` checks them in the console CI job.

Everything else is formatted by hand. The root config sets `requirePragma`, so prettier leaves CSS
and Markdown alone. It ignores that setting for JSON, so the root `.prettierignore` lists `*.json`. Keep a
hand-formatted edit to the lines it means to change. Files are stored with LF line endings: a script
that writes a file on Windows passes `newline="\n"`, or it rewrites every line.
