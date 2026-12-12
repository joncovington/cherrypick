"""Where a chain study's data comes from (#2000): the end-of-day chain store, read only through the
paths its own requests file names.

- `chain_store`: the store, opened read-only (item 127's copy, pinned by test).
- `source(requests)`: what `common.step` runs a chain study on. Its `plan` writes the requests file
  from the script's `requests()`; its `open` reads that file into `Inputs` and opens the store.

Stamped: a study that imports this module rests on what it imports (`studyversion.FOLLOWED`).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from pathlib import Path

from cherrypick.core.jsonio import write_text_atomic

from cherrypick.backtest import paths, settings
from cherrypick.backtest.study.inputs import Inputs

REQUESTS = "path_requests.json"


def chain_store() -> sqlite3.Connection:
    """The end-of-day chain store, opened read-only (item 127's)."""
    db = paths.vendor_dir(settings.load()) / "eod_chains.db"
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


class ChainSource:
    """A chain study's source: the paths it requests, planned and then read."""

    file = REQUESTS

    def __init__(self, requests: Callable[[], list[dict]]):
        self.requests = requests

    def plan(self, path: Path) -> int:
        write_text_atomic(path, json.dumps({"requests": self.requests()}, indent=1))
        print(json.dumps({"written": str(path)}))
        return 0

    def open(self, results: Path, smoke: bool) -> tuple[Inputs, sqlite3.Connection]:
        """The study's own requested paths and the store, `inputs.smoke` set on a smoke (which reads
        what the sample fetched)."""
        inputs = Inputs(results / REQUESTS)
        inputs.smoke = smoke
        return inputs, chain_store()


def source(requests: Callable[[], list[dict]]) -> ChainSource:
    return ChainSource(requests)


__all__ = ["Inputs", "REQUESTS", "ChainSource", "chain_store", "source"]
