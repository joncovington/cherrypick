# cherrypick-advisor

The deterministic half of the advisor's variants: a model proposes variants of one saved automation,
and the backtest replays and judges them.

From an automation's Builder page, **Suggest variants** queues two research-queue rows. The first runs
`scripts/advisor_variants.py`, which gathers the inputs, has this package build a sealed **brief**
(`variant-brief`), hands it to the model with no tools, and has this package turn the reply into a
write-once **batch** (`variant-admit`). The second runs the backtest's `variant_replay.py`, which
replays each admitted variant beside the automation and scores it.

This package holds **no AI**: the model is called by `scripts/advisor_variants.py`, outside every
package, so no suite package acquires an API key, a network dependency, or a reason to be imported by
a loop.

## What it can and cannot do

| | |
|---|---|
| **Can** | Build a brief from an inputs document, by whitelist: no figure from any run reaches the model |
| **Can** | Admit up to five variants as JSON merge patches over the automation, and refuse the rest with why |
| **Can** | Keep ideas the automation's schema cannot express, as text for a person |
| **Cannot** | Replay, score or judge a variant (the backtest's job) |
| **Cannot** | Change a saved automation, a module config or any ledger |
| **Cannot** | Open a database, a socket or a broker session |

## The pieces

```
variants.py     the brief's whitelist, its seal, and the batch's admission
reply.py        the JSON object in a model's reply
paths.py        where batches live (core.advisorfiles)
```

## Quick start

```
python -m cherrypick.advisor variant-brief --inputs <inputs.json> --stamp YYMMDDHHMM
python -m cherrypick.advisor variant-admit --automation A --stamp YYMMDDHHMM --raw <reply.txt>
```

The model named by `advisor.deep_model` in `~/.cherrypick/config.json` answers, on a machine with
the `claude` capability (Claude Code, recorded by `run.py capabilities`).

See [CLAUDE.md](CLAUDE.md) for the operating contract and the guardrails that are enforced by tests
rather than prose.
