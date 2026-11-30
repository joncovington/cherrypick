# cherrypick suite (monorepo)

One workspace for the trading-tool suite. Work in the package for your area; its CLAUDE.md holds the
detail. What each package may do (live or paper, credentials, what it writes) is in
[docs/conventions/packages.md](docs/conventions/packages.md). Read a package's entry there before
changing a package you don't know.

Packages: `packages/orchestrator`, `packages/meic`, `packages/earnings`, `packages/gex`,
`packages/streamer`, `packages/flies` (retired 2026-10-19), `packages/calendars` (retired 2026-11-21),
`packages/pmcc`, `packages/curve` (retired 2026-11-01), `packages/contango` (retired 2026-11-21), `packages/weeklyput`, `packages/automations`, `packages/ladder`, `packages/bwb`, `packages/overview`, `packages/technicals`, `packages/fundamentals`,
`packages/console`, `packages/review`, `packages/manage`, `packages/advisor`, `packages/backtest`.
`cherrypick.core` is `packages/core`, an editable dependency of each. Users install with the root
`install.*`; developers run `scripts/dev-install.ps1`/`.sh`.

## Limits most tasks run into

- **Live orders** exist only in meic, flies and bwb (flies and bwb are retired, ship off and refuse
  to arm while off), each behind its own gate and a per-day arm. Every other package is paper-only or read-only.
  ladder has a live gate, a per-day arm and an order path that ships in dry-run and off (#1337): with
  `live.dry_run` true (the shipped value) it reads the broker and journals the orders it would send, and
  places nothing.
- **orchestrator** drives modules by subprocess, never by import. It places no order and never flips
  a live gate. It runs a module's live loop only while that day's human-written arm record is valid
  (MEIC's also runs unarmed, to manage what its book holds; only entries need the arm), settles
  overdue live sessions through the module's own command, and its live-config actions are two: onboarding/account selection and choosing which arm MEIC's live loop runs (`livearm.py`, only when flat and settled, with a typed phrase).
  Neither arms anything or changes a gate.
- **streamer** is the only writer of the stream cache. Modules declare symbols in
  `state/stream_requests/`.
- **console** holds no path that touches an order. Its writes are the Config page (its halt toggle, its settings, and the arm each live loop runs through its own orchestrator operation) and the Builder's
  save of one automation (always off), both through the orchestrator's config editor, and the
  Builder's backtest: one explore run of one saved automation, queued on the research queue by
  the orchestrator, only where our data covers it (our own stores first, the vendor's only while
  the licence allows new work, its result then licensed), and the Builder's addition of an
  underlying to the full set: its vendor fetches queued by the orchestrator, up to 300 sessions a
  click and only while the licence allows new work, with that automation's run after them, and the
  Builder's idea search: one search of one saved automation's newest long run, queued on the research
  queue by the orchestrator, its Declare (one surviving idea's register row drafted into the search's
  result) and one held-out test per declared idea, logged there, and its settings grid the same way
  (one replay of that run's automation and each exit and width setting beside it, its Declare and one
  held-out test per declared setting), and its advisor variants the same way (one batch of a model's
  proposed changes and its replay, queued together, needing the `claude` capability, its Declare and
  one held-out test per declared variant), and the Builder's pin of one of an automation's own Builder
  runs as its backtest reference (the config's `references` block alone, through the same editor
  after the automations module's check). The
  Automations › Groups tab writes the automation groups (each group's switch, start, allocation, cap
  and shares, which group each automation is in, and each automation's own switch and start, switched
  on from the next session it can still trade; once a group has run, a budget change is dated from the
  next session), through
  the same editor after the automations module's own check. An automation's page retires or
  reinstates it (its `retired` and `enabled` false, nothing else) the same way. Those writes are paper only.
  **The Live page is no longer read-only for one switch:** with `live_arming` true in console.json
  (it ships false), each live loop's card on Live › today has an arm-for-today switch for MEIC's main
  account and the ladder. It writes or deletes today's arm record by running the module's own
  `live_loop --arm --confirm YES` or `--disarm`, behind the module's readiness, the disclaimer read from
  `DISCLAIMER.md` and a typed `YES` the server checks again. The console holds no arming logic, never
  clears the halt flag (while it is up, arming is refused), and still places no order.
- **backtest**: the licence outranks everything. Vendor data and anything derived from it stay under
  `~/.cherrypick`, never in this repo, a PR, an issue or a published artifact.

## Suite-wide guardrails

- Instruction files hold no code.
- Account numbers masked to `****1234`.
- Portable paths only. No home directory and no local user name anywhere in the repo, file and folder
  names included: `tools/check_personal.py` refuses them in CI and in the pre-commit hook.
- Human-voice docs and commits, no AI attribution: no `Co-Authored-By` trailer naming a model and no
  "Generated with" line in commits or PR bodies. This outranks any session default that adds them.
- **Docs describe the current version only.** When something changes, edit the docs to the new state
  rather than adding a dated note. Finished plans and history don't live in docs: git and the tags
  keep them. Open work goes in an issue. Research declarations live in `research/`; the register, each
  Result and every result stay under `~/.cherrypick/data/research/` (the queue records a finished study
  there), and a measurement boundary that still matters is stated as a current fact.
- Prefer deterministic solutions: a pure function over data you already have. Where AI earns a
  place, it lives in `scripts/`, never in a package. Prefer the local stream cache to the network.
- **Batch measurement-affecting changes** (tick cadence, entry pacing, gate semantics, a net
  definition, which arms exist) to a declared boundary. A fix to a number recorded wrong lands
  immediately, as do refactors and read surfaces.

A package's CLAUDE.md adds or tightens; it never restates this file. A documentation review covers
package docs too.

## Conventions (detail in docs/conventions/)

- **`arm`** is the word for one configured variant. Never call one a `book`, `profile` or
  `strategy`: those words are taken. Old config spellings (`books`, `profiles`, ...) resolve for
  good. See [working-rules.md](docs/conventions/working-rules.md).
- **Spelling:** Python identifiers American, TypeScript identifiers British, prose American;
  `cancelled` British everywhere, stored values included.
- **Money:** "P&L" means net; signed cash flow; whole-position dollars; rows add up; fees,
  settlement and slippage each in their own column. Read
  [money-layout.md](docs/conventions/money-layout.md) before changing any surface that shows a trade.
- **Before folding a duplication,** normalize out the varying identifier and read the call sites.
  **A new guard must be shown to fail** by breaking its invariant on purpose. See
  [working-rules.md](docs/conventions/working-rules.md).
