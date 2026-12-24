# cherrypick-advisor

The deterministic half of the advisor: a model proposes variants of one saved automation, or scouts
the web for new ones, and the backtest replays and judges them.

From an automation's Test it panel in Backtest › library's Hand-built tab, **Suggest variants** queues two research-queue rows. The first runs
`scripts/advisor_variants.py`, which gathers the inputs, has this package build a sealed **brief**
(`variant-brief`), hands it to the model with no tools, and has this package turn the reply into a
write-once **batch** (`variant-admit`). The second runs the backtest's `variant_replay.py`, which
replays each admitted variant beside the automation and scores it.

`scripts/advisor_scout.py` is the scout: a model with web search and web fetch, and no other tool,
looks for option strategies people publish that enter on a signal, and writes each as an automation.
This package builds its sealed brief (`scout-brief`: the Builder's schema, examples and what was
already tried, nothing of this machine's), reads the reply's candidates (`scout-candidates`) for the
automations module's own check, builds the request for a second call that opens each cited page and
says whether the automation is the published rule (`scout-verify`), and admits the checked and
verified ones into a write-once batch (`scout-admit`), each switched off. A strategy published on
shares comes back as its signal alone: it becomes one candidate per structure a person set in
`advisor.structures`, never one the model chose.

This package holds **no AI**: the models are called by `scripts/advisor_variants.py` and
`scripts/advisor_scout.py`, outside every package, so no suite package acquires an API key, a network dependency, or a reason to be imported by
a loop.

## What it can and cannot do

| | |
|---|---|
| **Can** | Build a brief from an inputs document, by whitelist: no figure from any run reaches the model |
| **Can** | Admit up to five variants as JSON merge patches over the automation, and refuse the rest with why |
| **Can** | Keep ideas the automation's schema cannot express, as text for a person |
| **Can** | Admit up to twenty scouted candidates, each passed by the module's own check and switched off |
| **Cannot** | Replay, score or judge a variant (the backtest's job) |
| **Cannot** | Change a saved automation, a module config or any ledger |
| **Cannot** | Open a database, a socket or a broker session |

## The pieces

```
variants.py     the brief's whitelist, its seal, and the batch's admission
scout.py        the scout's brief (no suite data), its verifier's request, and its candidates' admission
reply.py        the JSON object in a model's reply
paths.py        where batches live (core.advisorfiles)
```

## Quick start

```
python -m cherrypick.advisor variant-brief --inputs <inputs.json> --stamp YYMMDDHHMM
python -m cherrypick.advisor variant-admit --automation A --stamp YYMMDDHHMM --raw <reply.txt>
python scripts/advisor_scout.py --focus "SPX 0DTE"   # --model <name> overrides; or --dry-run
```

The model named by `advisor.deep_model` in `~/.cherrypick/config.json` answers the variants, and
`advisor.scout_model` (falling back to `deep_model`) the scout, on a machine with
the `claude` capability (Claude Code, recorded by `run.py capabilities`).

See [CLAUDE.md](CLAUDE.md) for the operating contract and the guardrails that are enforced by tests
rather than prose.
