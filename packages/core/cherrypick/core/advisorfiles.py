"""Where the advisor's variant batches (#1548) and scout batches (#1728) live, in one place for the
producer and its readers.

The advisor writes each batch's brief, the model's raw reply and the batch (`cherrypick.advisor`'s
`variant-brief` and `variant-admit`); the orchestrator names the brief and the batch on the replay's
command line, and may not import the advisor. Both call this, so the two can never disagree on a
folder or a file name. The folder is the advisor's data folder (`ADVISOR_DATA_DIR`, else the suite
home's), as `core.home` resolves every module's.
"""

from __future__ import annotations

from pathlib import Path

from cherrypick.core import home as _home

PACKAGE = "advisor"
ENV = "ADVISOR_DATA_DIR"
#: Each part of a batch, by the suffix after `variants-<automation>-<stamp>`.
SUFFIXES = {"brief": ".brief.json", "raw": ".raw.txt", "batch": ".json"}


def variants_dir() -> Path:
    """The variant batches' folder: each batch's brief, raw reply and batch, write-once."""
    return _home.data_dir(PACKAGE, env=ENV) / "variants"


def variant_path(automation: str, stamp: str, part: str) -> Path:
    """`variants-<automation>-<stamp>` and its part: `brief`, `raw` or `batch`."""
    return variants_dir() / f"variants-{automation}-{stamp}{SUFFIXES[part]}"


def scout_dir() -> Path:
    """The scout's batches (#1728): each batch's brief, raw reply and batch, write-once."""
    return _home.data_dir(PACKAGE, env=ENV) / "scout"


def scout_path(stamp: str, part: str) -> Path:
    """`scout-<stamp>` and its part: `brief`, `raw` or `batch`."""
    return scout_dir() / f"scout-{stamp}{SUFFIXES[part]}"
