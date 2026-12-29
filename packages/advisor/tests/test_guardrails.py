"""The package's guardrails, enforced by reading the source rather than by trusting prose.

1. **No AI, no network, no broker in this package.** The AI touchpoints are scripts outside every
   package (`scripts/advisor_variants.py`, `scripts/advisor_scout.py`); a client library, an API key,
   or a socket appearing here would quietly move it back inside the fence that keeps loops
   importable-clean.
2. **No database at all.** The brief is built from an inputs document handed in, and the batch is a
   file: nothing here opens another module's ledger, read-only or otherwise.
3. **Only core is a dependency.**
"""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
SRC = PACKAGE_ROOT / "src" / "cherrypick" / "advisor"

FORBIDDEN_IMPORTS = {
    # broker / credentials
    "tastytrade",
    "keyring",
    "cherrypick.core.auth",
    "cherrypick.core.alpaca",
    "cherrypick.core.broker",
    "cherrypick.core.execution",  # the live adapter over broker; the same fence
    # the first-party doors to the same socket and SDK: each reaches DXLink or the broker session
    "cherrypick.core.dxfeed",
    "cherrypick.core.streamer",
    "cherrypick.core.streamrequests",
    # network
    "requests",
    "httpx",
    "urllib.request",
    "urllib3",
    "http.client",
    "socket",
    "websocket",
    "websockets",
    "asyncio",
    # AI clients -- the model is invoked by scripts/advisor_*.py, never from a package
    "anthropic",
    "openai",
    # this package shells out to nothing: it IS what gets shelled out to
    "subprocess",
    # no ledger of any module is read here, so no database is opened
    "sqlite3",
    "cherrypick.core.db",
}


def _modules() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def _imported_names(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            yield node.module
            for alias in node.names:
                yield f"{node.module}.{alias.name}"


def offenders(sources: dict[str, str]) -> list[str]:
    out = []
    for name, text in sources.items():
        for imported in _imported_names(ast.parse(text, filename=name)):
            if imported in FORBIDDEN_IMPORTS or imported.split(".")[0] in FORBIDDEN_IMPORTS:
                out.append(f"{name}: {imported}")
    return out


def test_no_ai_no_network_no_broker_and_no_database_imports():
    found = offenders({py.name: py.read_text(encoding="utf-8") for py in _modules()})
    assert not found, (
        "this package must never invoke AI, open a socket or a database, or touch broker credentials "
        f"-- the AI touchpoints are scripts/advisor_*.py, outside every package: {found}"
    )


def test_the_scan_sees_a_planted_import():
    """The scan is worth only what it catches: each kind of forbidden import, planted, is named."""
    planted = {
        "a.py": "import sqlite3\n",
        "b.py": "from cherrypick.core import broker\n",
        "c.py": "import anthropic.types\n",
        "d.py": "from urllib.request import urlopen\n",
    }
    assert len(offenders(planted)) == 4


def test_the_package_declares_only_core_as_a_dependency():
    """A dependency list is the other place an API key or an HTTP client sneaks in."""
    pyproject = (PACKAGE_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    body = pyproject.split("[project.optional-dependencies]")[0]
    declared = body.split("dependencies = ")[1].split("]")[0]
    assert "cherrypick-core" in declared
    assert declared.count('"') == 2, f"only cherrypick-core may be a runtime dependency: {declared}"
