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
  to arm while off), each behind its own gate and a per-day arm. Every other package is paper-only
  or read-only. ladder's live path ships in dry-run and off (#1337): with `live.dry_run` true it
  journals the orders it would send and places nothing. Its arm is per-day too unless the
  hand-set, guarded `live.arm_persists` is true, when an arm stands every trading day until a person
  disarms it. A second real account of the ladder's (`live_accounts.<login>`, none shipped) has its own gates,
  arm and `arm_persists`. earnings has a live path for one iron-condor arm that ships off and in dry-run and
  sends no order yet: it journals the broker's dry run of each one. Its arm is per-day too unless its
  own guarded `live.arm_persists` is true. A **paper pair** of MEIC or the ladder
  (`live_accounts."alpaca.paper"`, none shipped) sends simulated orders to Alpaca's paper address and runs
  with no arm; nothing else does.
- **orchestrator** drives modules by subprocess, never by import. It places no order and never flips
  a live gate. It runs a live loop only while that day's human-written arm record is valid, or
  ladder's or earnings' standing arm record (MEIC's and earnings' also run unarmed, to manage their
  books; only entries need the arm). A paper pair's loop needs none. Its live-config actions are onboarding/account
  selection and choosing which arm MEIC's live loop runs; neither arms anything.
- **streamer** is the only writer of the stream cache. Modules declare symbols in
  `state/stream_requests/`.
- **console** holds no path that touches an order. Its writes are paper-only config edits through
  the orchestrator's editor, plus one off-by-default live switch (`live_arming`, ships false) that
  runs the module's own `live_loop --arm --confirm YES` or `--disarm` behind a typed `YES`. It
  never clears the halt flag. The full list of writes is in
  [packages.md](docs/conventions/packages.md); read it before changing the console.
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
  **A new test must be seen to fail** first (written before the change, or broken by hand once).
  **A new guard must be shown to fail** by breaking its invariant on purpose. See
  [working-rules.md](docs/conventions/working-rules.md).
- **Owner's calls:** a spec's assumptions tagged `measurement`, `live`, `money` or `licence` are the
  owner's to decide; the tags and the suite's spec rules are in
  [working-rules.md](docs/conventions/working-rules.md#owners-calls).
