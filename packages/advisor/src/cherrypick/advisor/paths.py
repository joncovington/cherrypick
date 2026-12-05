"""Data-home path resolution for cherrypick-advisor.

A thin facade over :mod:`cherrypick.core.home`, the suite-wide resolver, as every other module has.
The advisor writes only into its own home (``~/.cherrypick/data/advisor`` by default, or
``ADVISOR_DATA_DIR``), and there only its variant and scout batches.

Portability guardrail: never hardcode an absolute path -- the home derives from ``Path.home()`` or
the documented overrides.
"""

from __future__ import annotations

from pathlib import Path

from cherrypick.core import advisorfiles as _advisorfiles
from cherrypick.core import home as _home

PACKAGE = "advisor"


def data_dir() -> Path:
    """The advisor's own store."""
    return _home.data_dir(PACKAGE, env="ADVISOR_DATA_DIR")


# Variant batches (#1548): each batch's brief, the model's raw reply and the batch, write-once. Named in
# core (`core.advisorfiles`), so the orchestrator, which names them on the replay's command line, reads
# the same names.
variants_dir = _advisorfiles.variants_dir
variant_path = _advisorfiles.variant_path
# Scout batches (#1728): the same three parts, one batch per stamp.
scout_dir = _advisorfiles.scout_dir
scout_path = _advisorfiles.scout_path
