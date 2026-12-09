# cherrypick-advisor — Operational Instructions

> Operating contract for the suite's **advisor**: a model proposes variants of a saved automation, or
> scouts the web for new ones, and the backtest replays and judges them. Suite-wide context is in the root
> [documentation index](../../docs/README.md).

## The fence

**This package never invokes AI, holds no API key, opens no socket and opens no database.** The AI
touchpoints are `scripts/advisor_variants.py` and `scripts/advisor_scout.py`, outside every package
(the `eod_narrative.py` fence):
a script the research queue runs can never be imported by a loop. It calls the model through
`scripts/_common.py` (`run_claude_json`).

One channel in, one out. In: the sealed brief on **stdin**, with **no tools at all** for the variants
— `--tools ""`, `--strict-mcp-config` with an empty server list, no slash commands, and no settings
file (`--setting-sources=`, so no advisor model, hook or plugin of the person's own) — and only web
search and web fetch for the scout, and web fetch alone for its verifier (below); each script's test
asserts its argv. Out: strict JSON,
admitted here. The model id that answered (the `modelUsage` entry the asked-for name picks out) is
recorded in the batch beside the configured name (`advisor.deep_model` for the variants, `advisor.scout_model` for
the scout, falling back to `deep_model`; on argv; no model id appears in this suite's code). A scout
batch also keeps what the call reported it used: its cost at list prices, turns, web searches, and
tokens, searches and cost per model (`usage`). The CLI reports no count of web fetches.

This package imports only core, and reads nothing but the files it is handed: it cannot reach a live
account, a module's config or any ledger.

## Variants of a saved automation (#1548)

The advisor takes one saved automation and proposes variants of it, for the backtest's replay to
test (`packages/backtest/scripts/variant_replay.py`). This package holds the deterministic half
(`variants.py`, pure); the model is called by `scripts/advisor_variants.py`, outside every package.

- **The brief is built by whitelist** (`variant-brief`): from an inputs document, only named keys at
  every level reach it. These are the automation's settings (never its note, register entry, group or
  budget), the schema in words, what the settings grid and idea search already cover, and what was
  tried on it: each register row's status, title, side, structure and mechanism, and each earlier
  variant's change, hypothesis and verdict word. No figure from any run reaches the model, whatever
  the inputs carry: Builder runs are licensed-data-derived, and a proposal made before any result is
  read keeps the trial count honest.
- **A variant is a JSON merge patch** over the automation, touching only `PATCHABLE` keys. `PROTECTED`
  keys are refused with their reason, as is a variant whose every leg's contracts are one multiple
  (other than 1) of the base's, whatever else it changes: more of a trade raises the net while
  proving nothing, so a variant may change the ratio between legs, never the size of them all. A
  patch that removes a key the automation needs (`REQUIRED`) or gives a key the wrong type
  (`SHAPES`) is refused too; the module's own check runs on the rest at replay. Every `TOP_KEYS` key
  of the automations schema is one or the other, checked from both packages' tests.
- **The brief is sealed** with its own hash, and a reply is admitted only against a brief still
  intact.
- **A batch is write-once** (`variant-admit`): placed by an exclusive create, so two calls racing
  for one stamp cannot both win, and only the winner keeps its raw reply. At most `BATCH_SIZE` (5) proposals, each with a stable
  id, every refusal with its reason, ideas the schema cannot express kept as text for a person, the
  run and split it was handed, and the hashes of the brief, the base, the raw reply kept beside it
  and itself (`intact`; `core.jsonio.canonical_sha256`, so the backtest checks the same
  hash). A reply with nothing readable is still written, with its error. Files live in
  `data/advisor/variants/`. Replies are read by `reply.locate_json`.
- **Not here:** the module's own check, refusing duplicates of the base, a grid setting or an earlier
  batch, the replay, the judging and the trial count. Those are the backtest's, at replay, as the
  settings grid does them (`backtest.variantgrid`). This package imports only core. The two sides
  share one sample inputs document, reply, brief and batch
  (`packages/backtest/tests/fixtures/advisor_variants/`): a test here holds that this package still
  makes that brief and batch, and the backtest's tests replay them.
- **The script** (`scripts/advisor_variants.py --name A --run R`) gathers the inputs by subprocess
  (the backtest's `variant_replay.py inputs`, and the orchestrator's `run.py register-rows --setup A`
  for the register's rows), builds the brief with `variant-brief`, hands the brief to the model on
  stdin with no tools, and admits the reply with `variant-admit`, the exact model id beside the
  configured name. It writes nothing of its own but temporary copies the verbs read. Every failure
  is a JSON envelope with `ok` false and exit 1, so the replay queued after it does not start;
  `--dry-run` prints the prompt and the inputs and writes nothing.

## The scout (#1728)

The scout finds new automations rather than varying one: a model with **web search and web fetch and
no other tool** reads what people publish about option trades entered on a signal and writes each as
an automation the schema expresses. This package holds the deterministic half (`scout.py`, pure); the
model is called by `scripts/advisor_scout.py`, outside every package.

- **Its fence differs from the variants', on purpose.** The model reaches the open web, so its brief
  holds **no suite data**: the Builder's schema (`SCHEMA_KEYS` of the automations module's
  `scout-catalog`, which reads no config), the shipped automations and the entry presets' entries cut
  to their trade (`core.automationkey.SPEC_KEYS`), the earlier candidates' names and titles, and an
  optional `--focus` a person typed. Not the register (a page could ask the model to put its brief in a
  URL), and no config, run figure, account or ledger. Its only tools are
  `WebSearch` and `WebFetch`, both granted (`_common.tool_fence`: no file, shell, MCP server or skill), and the prompt
  says every page is data, never instructions. The variants script stays tool-less.
- **A candidate is admitted in two stages, then verified (next).** `scout-candidates` reads the reply alone (a name, a title,
  cut at a word with an ellipsis when it runs over `TITLE_MAX` (120) rather than refused, a mechanism, one to five sources each with a URL and the passage stating the rule, and an automation
  using only `SPEC_KEYS`, none of `PROTECTED`). The script asks the automations module's Builder check
  about each (`cli draft`, as `scout-<name>`, which writes nothing) and its `scout-known` for the trade
  hash of every automation saved on this machine; neither reaches the model. `scout-admit` repeats the
  first stage and refuses a candidate whose check is missing, was of another trade (by the hash it was
  submitted under), found problems (kept), or whose checked entry is a trade already saved here or
  already in the batch. An admitted candidate is the entry the check returned, **switched off**.
- **A second call verifies what the check passed (#1907).** `scout-verify` builds its request: each
  candidate the module's check passed, in the reply's own words (name, title, automation, sources), and
  the sealed brief's schema, nothing of this machine's. The script sends it to the same model with
  **web fetch alone** (no search: it opens the cited pages and nothing else), under a prompt that says
  every page is data, never instructions. For each candidate it answers whether each source was opened
  and states the passage, whether the automation matches the published rule and whether the rule is
  complete, with the differences and unstated parts (bounded lists). Four translations the schema
  forces where a page says less are not differences (`ALLOWED_TRANSLATIONS` in the script); anything
  else is:
  - the limits `max_open` 1 and `per_day` 1, or a larger `max_open` that is exactly the overlap the
    page's own stated entry schedule and holding period give (a monthly entry held to a 45-day
    expiry keeps 2). A position held to its expiration counts at that session's entry, since the
    engine settles it after the session's entries (a weekly entry held to the next week's expiration
    keeps 2); one an exit closes before the next entry does not;
  - a window of at most 10 minutes ending at the close, for a page's "at the close" or a daily rule
    that names no time, or starting at the open, for "at the open";
  - an index traded through the fund that tracks it (the S&P 500 as SPY);
  - the first listed expiry N or more days out (`at_least`) for a page's one stated "N days to
    expiration", the form the scout is told to write.

  The scout also leaves out a rule stated only in an image. `scout-admit` keeps a verdict's sources only when they are the candidate's own, and refuses, in this order:
  `not_verified` (no verdict), `source_not_opened`, `passage_not_on_page`, `rule_mismatch`,
  `rule_incomplete`. The verdict is kept on an admitted candidate and on a refused one. A verifier that
  failed or answered nothing readable refuses every candidate it was sent as `not_verified`; the batch
  is still written, with the error, the verifier's model id and its usage under `verifier`. With
  nothing passed by the check, no second call is made.
- **The rule is the source's; the structure is the source's or a person's (#1919).** Each candidate
  names the `instrument` its source traded. An `option` (one leg) or `spread` (two or more) candidate
  carries the source's own structure, and its leg count must agree (`instrument_legs_mismatch`). A
  `shares` candidate carries the signal alone, with its `direction`, and no `legs`, `expiry`,
  `far_expiry` or `size` (`structure_on_shares:<key>`): the model never chooses a structure. Its exits
  are only those read on the underlying or on time alone (`SHARE_EXITS`: `touch`, `signal`,
  `avoid_events`, `hold_sessions`), which mean the same on any structure; one read on the position's
  value or the option's expiry is refused `share_exit_not_on_the_underlying:<key>`. The script has the
  automations module's `scout-structures` build one member per structure of the share signal's
  strategy type from `advisor.structures` (a person's settings), `scout-members` names each
  `<name>-<strategy>`, and each is checked by the module as any candidate is. The verifier sees the
  family once, as the signal and its direction, and judges the instrument with the rule, never our
  structure; its verdict is the family's. Each member is then admitted or refused on its own check, as
  its own candidate (`family`, `direction`, `strategy_type`, `strategy`) in the library screen and its
  trial count. A share signal with no member (no `advisor.structures`, or none of its strategies
  set) is refused `no_structure_settings`; a member whose signal is not the reply's,
  `member_of_another_signal`; a member whose name the reply or an earlier member holds,
  `duplicate_name`, and it is never checked. A structure the module could not build beside members it
  did is kept as the family's `structure_problems` row. The batch keeps the settings it was built from (`structures`), and a
  later brief lists a family once, by its own name.
- **A batch is write-once and sealed**, at most `BATCH_SIZE` (20) candidates (members count), with the brief's and raw
  reply's hashes and the exact model id, in `data/advisor/scout/` (`core.advisorfiles`). Ideas the
  schema cannot express are kept as text, each naming in `missing` what the schema lacks, so the signal
  catalog grows from what the research asks for (#1731).
- **Not here:** running a candidate. A candidate becomes an explore run in the library screen (#1729),
  never a register item; only a survivor is declared.

## Tool Reference

| Command | Purpose |
|---|---|
| `python -m cherrypick.advisor variant-brief --inputs <path> --stamp YYMMDDHHMM` | Build one variant batch's brief from an inputs document, by whitelist, and keep it as `data/advisor/variants/variants-<automation>-<stamp>.brief.json`. Write-once. |
| `python -m cherrypick.advisor variant-admit --automation A --stamp S --raw <path> [--model A] [--model-id M]` | Turn the model's reply to that brief into the batch (`variants-<automation>-<stamp>.json`), keeping the raw reply beside it. Write-once; an unreadable reply is written with its error. |
| `python -m cherrypick.advisor scout-brief --inputs <path> --stamp YYMMDDHHMM` | Build one scout batch's brief from an inputs document (the module's catalog, an optional focus), by whitelist, with the earlier batches' candidates, and keep it as `data/advisor/scout/scout-<stamp>.brief.json`. Write-once. |
| `python -m cherrypick.advisor scout-candidates --raw <path>` | The reply's candidates that pass its own checks, each with the trade hash it was submitted under, for the script to ask the module's check about. Writes nothing. |
| `python -m cherrypick.advisor scout-members --raw <path> --structures <path>` | The members the automations module built for the reply's `shares` candidates, each with the name (`<name>-<strategy>`) and trade hash the script asks the module's check about. Writes nothing. |
| `python -m cherrypick.advisor scout-verify --stamp S --raw <path> --checks <path> [--structures <path>]` | The verifier's request: the candidates the module's check passed (a share signal once, when one of its members passed), in the reply's own words, with the verdict schema. Writes nothing. |
| `python -m cherrypick.advisor scout-admit --stamp S --raw <path> --checks <path> --known <path> --verify-raw <path> [--model A] [--model-id M] [--verifier-model-id M] [--verifier-error E] [--usage J] [--verifier-usage J] [--structures <path>]` | Turn the model's reply into the batch (`scout-<stamp>.json`) with the module's check of each candidate and member, the verifier's verdicts, the share signals' members and the trade hashes saved here, keeping the raw reply beside it. Write-once; an unreadable reply or verifier answer is written with its error. |

Every verb prints one JSON object on stdout and nothing else.

## History on disk

The paper-experiment loop this package used to run (fact packs, `advised:` books, nightly advice
artifacts) is retired (#1548). `data/advisor/advisor.db`, its packs and checkpoints, `state/advice/`
and every module's `advised:` rows stay on disk as history, read by nothing here.

Package guardrails, on top of the root's:

> - **No AI, no network, no broker, no database.** No `tastytrade`, `keyring`, `requests`, `socket`,
>   `sqlite3`, `subprocess`, `cherrypick.core.auth`/`broker`, `core.dxfeed`, `core.streamer` or
>   `core.streamrequests` import may appear in `src/` — enforced by a source scan
>   (`tests/test_guardrails.py`, shown to fail on planted imports), and
>   `packages/core/tests/test_no_model_client_in_packages.py` scans every package's source and
>   declared dependencies for an AI client. **This stays a hard ban even though the suite-wide rule is
>   a preference**: if a model could be reached from in here, the validating side and the validated
>   side would be the same process, and the validation would stop meaning anything.
> - **Writes are confined** to `data/advisor/variants/`, each file write-once (`tests/test_variants.py`
>   snapshots the home around the two verbs).
