# cherrypick-core

Shared library for the suite, consumed by every package as `cherrypick.core.*`. See
[README.md](README.md) for the design invariants and layout.

**This monorepo is the source of truth.** Core has no other copy to keep in sync.

## Stay import-self-contained

**The core imports nothing from a consumer.** Everything a consumer supplies is injected or
parameterized, never reached back into; a new core module imports only `cherrypick.core.*` and the
standard library. This keeps `git subtree split --prefix=packages/core` a byte-identical reproduction
of core as a standalone repo — the escape hatch if core ever has to be split out.

`tests/test_core_imports_no_consumer.py` checks the invariant directly. It derives the consumers from
the `packages/*/src/cherrypick/*` directories, so a new package is covered the day it lands, and fails
on any import of one from core. It also fails if `cherrypick/__init__.py` appears (the PEP 420 rule
below). If the subtree split must ever run for real, run it where `git subtree` works.

## Layout stays flat, not src-layout

`packages/core/cherrypick/` sits directly under the package root, unlike the other packages, on
purpose: it matches the standalone repo so the split needs no path rewriting, and `tests/conftest.py`
bootstraps `parents[1]` onto `sys.path`, which depends on it. **`cherrypick/` must never gain an
`__init__.py`** — it is a PEP 420 namespace package that composes with every module's
`cherrypick.<module>` under one import root, and an `__init__.py` would break that for every consumer
at once. Accepted cost: `tests/` would be a top-level importable name if `packages/core` ever landed
directly on `sys.path`; nothing does that (core is always reached as an installed distribution).

## The module map

Which module owns what, one line each, is in [docs/module-map.md](docs/module-map.md). Open it
before adding a helper: what you need may already have a home.

**The bar for putting something here is that two packages would otherwise disagree** — on what a fee
is, what a trading day is, what "net" means. A helper only one package uses belongs in that package.

## Old `advised:` rows

The advisor's paper-experiment loop, and the advice contract it wrote through, are retired (#1548).
Its rows stay in each module's ledger as history: an `advised:<experiment>` arm with an
`experiment_id`, never pooled into its base arm. The readers that keep them apart (`ledgers`,
`compare`, `metrics`) still read both, and `config.BASE_ARM_KEYS` still names the base an old
decision measured against.

## Commands

Install, lint and test commands are in [README.md](README.md#develop).

## Guardrails

`auth` and `broker` are where account numbers and credentials flow, and every package imports this
one, so a slip here surfaces everywhere.
