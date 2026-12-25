"""What the library's read keeps of each result, so a read with nothing changed opens no result file.

One summary per result, in a `summaries` folder inside the result's own (`paths.library_dir`): a licensed
result's sits under `results/` and goes with it in `purge --derived`. What one holds is the library's
business (`library._summarize`); this module says when one may be used.

- **Its inputs are the files it was built from**, whichever those were: `Inputs` stamps each file (its
  modification time and size) before opening it, one that was not there included. A summary is used only
  while every stamp still holds. Every writer of an input replaces the file whole.
- **It is used only by the code that wrote it** (`code_key`): a hash of the source of each module that
  builds one, so no version number has to be remembered.
- **It is never the only copy of anything.** One that is missing, unreadable, another result's or out of
  date is built again, and a folder that cannot be written costs the time saved and nothing else.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from cherrypick.core import automationkey, jsonio

from . import ideafiles

KIND = "library-summary"
FOLDER = "summaries"
#: The modules of this package whose code decides what a summary holds, beside core's two in `code_key`.
BUILT_BY = ("exitgrid", "ideafiles", "library", "paths", "placebo", "splitrule", "summaries", "variantgrid")


@functools.cache
def code_key() -> str:
    """The hash of the source that builds a summary."""
    here = Path(__file__).parent
    sources = [here / f"{name}.py" for name in BUILT_BY] + [Path(m.__file__) for m in (automationkey, jsonio)]
    digest = hashlib.sha256()
    for source in sources:
        digest.update(source.read_bytes())
    return digest.hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def stamp(path: Path) -> list[int] | None:
    """A file's modification time and size, or None where there is no such file. Any other failure is
    raised: a file that cannot be looked at is not one that is absent."""
    try:
        found = path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return None
    return [found.st_mtime_ns, found.st_size]


class Inputs:
    """Reads the files one summary is built from as `read_json` does, and keeps each one's stamp, taken
    before the file is opened, so a change while it is read shows at the next look.

    `sure` turns False when a file that is there could not be read (another process held it): what was
    built from that is this read's answer and is not kept."""

    def __init__(self, shared: dict[Path, tuple[list[int] | None, Any]] | None = None):
        self.stamps: dict[str, list[int] | None] = {}
        self.sure = True
        self._shared = {} if shared is None else shared

    def __call__(self, path: Path) -> Any:
        try:
            seen = self.stamps[ideafiles.home_path(path)] = stamp(path)
            if seen is None:
                raise FileNotFoundError(path)
            return read_json(path)
        except FileNotFoundError:
            raise
        except OSError:
            self.sure = False
            raise

    def shared(self, path: Path) -> Any:
        """The same read, for a file many results name (a batch): opened once, stamped for each."""
        if path not in self._shared:
            doc = self(path)
            self._shared[path] = (self.stamps[ideafiles.home_path(path)], doc)
        seen, doc = self._shared[path]
        self.stamps[ideafiles.home_path(path)] = seen
        return doc


def file_for(result: Path) -> Path:
    return result.parent / FOLDER / result.name


def load(result: Path, keys: Iterable[str]) -> dict[str, Any] | None:
    """`result`'s kept summary, or None where there is none this read may use."""
    try:
        doc = read_json(file_for(result))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("kind") != KIND or doc.get("code") != code_key():
        return None
    inputs, body = doc.get("inputs"), doc.get("body")
    if not isinstance(inputs, dict) or not isinstance(body, dict) or not body.keys() >= set(keys):
        return None
    if ideafiles.home_path(result) not in inputs:  # another result's summary under this one's name
        return None
    try:
        held = all(stamp(ideafiles.from_home(where)) == seen for where, seen in inputs.items())
    except OSError:
        return None
    return body if held else None


def save(result: Path, body: Mapping[str, Any], inputs: Inputs) -> bool:
    """Keep `result`'s summary. False where the folder refused it."""
    doc = {"kind": KIND, "code": code_key(), "inputs": inputs.stamps, "body": body}
    try:
        jsonio.write_json_atomic(file_for(result), doc, indent=None, default=None, separators=(",", ":"))
    except OSError:
        return False
    return True


def sweep(folder: Path, results: set[str]) -> None:
    """Remove the summaries in `folder`'s own `summaries` whose result is not one of `results` (names)."""
    for kept in (folder / FOLDER).glob("*.json"):
        if kept.name not in results:
            with contextlib.suppress(OSError):
                kept.unlink()
