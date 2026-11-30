"""tools/find_clones.py: function bodies that match once names and literals are taken out (#1522)."""

from __future__ import annotations

import json
import sys
import textwrap
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import find_clones as fc  # noqa: E402

# The calendars/pmcc shape that a by-hand count got wrong: the same row mechanics over a different table.
CALENDARS = '''
import json


def open_positions(conn, limit):
    """Every open position, newest first."""
    rows = conn.execute("SELECT * FROM dc_positions WHERE status = 'open' ORDER BY id DESC LIMIT ?", (limit,))
    out = []
    for row in rows:
        out.append({key: row[key] for key in row.keys() if key != "raw"})
    return json.dumps(out)


def expiring(conn, day):
    rows = conn.execute("SELECT p.id, p.side FROM dc_positions p WHERE p.expiry = ?", (day,)).fetchall()
    seen = {}
    for row in rows:
        seen[row[0]] = seen.get(row[0], 0) + 1
    return sorted(seen.items())
'''

PMCC = """
import json


def open_positions(db, n):
    rows = db.execute("SELECT * FROM pmcc_positions WHERE status = 'open' ORDER BY id DESC LIMIT ?", (n,))
    result = []
    for r in rows:
        result.append({k: r[k] for k in r.keys() if k != "raw"})
    return json.dumps(result)


def expiring(conn, day):
    rows = conn.execute("SELECT p.id FROM pmcc_positions p WHERE p.expiry = ?", (day,)).fetchall()
    seen = {}
    for row in rows:
        seen[row[0]] = seen.get(row[0], 0) + 1
    return sorted(seen.items())
"""


def _tree(tmp_path: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")
    return tmp_path


def _names(groups) -> list[set[str]]:
    return [{f"{Path(f.path).parent.name}.{f.name}" for f in g.functions} for g in groups]


@pytest.fixture
def ledgers(tmp_path):
    return _tree(tmp_path, {"calendars/db.py": CALENDARS, "pmcc/db.py": PMCC})


def test_a_renamed_copy_over_another_table_is_one_group(ledgers):
    groups = fc.scan([ledgers], min_nodes=0)
    assert {"calendars.open_positions", "pmcc.open_positions"} in _names(groups)


def test_the_literal_words_that_differ_are_reported(ledgers):
    (group,) = [g for g in fc.scan([ledgers], min_nodes=0) if g.functions[0].name == "open_positions"]
    assert [f.differences for f in group.functions] == [[], ["dc_positions -> pmcc_positions"]]


def test_kept_literals_split_the_copies_the_way_the_by_hand_count_did(ledgers):
    assert fc.scan([ledgers], literals="keep", min_nodes=0) == []


def test_a_query_that_selects_another_column_is_kept_apart_but_a_placeholder_hides_it(ledgers):
    words = _names(fc.scan([ledgers], min_nodes=0))
    assert {"calendars.expiring", "pmcc.expiring"} not in words
    placeholder = _names(fc.scan([ledgers], literals="placeholder", min_nodes=0))
    assert {"calendars.expiring", "pmcc.expiring"} in placeholder


def test_a_rename_must_be_one_to_one():
    one = _text(_def("def f(a, b):\n    return a + b * a\n"))
    same = _text(_def("def g(x, y):\n    return x + y * x\n"))
    other = _text(_def("def h(x, y):\n    return x + y * y\n"))
    assert one == same and one != other


def test_the_docstring_and_type_hints_do_not_count():
    plain = _text(_def("def f(a):\n    return a + 1\n"))
    dressed = _text(_def('def f(a: int) -> int:\n    """Add one."""\n    return a + 1\n'))
    assert plain == dressed


def test_an_imported_name_is_what_the_body_calls_and_is_not_renamed(tmp_path):
    root = _tree(
        tmp_path,
        {
            "a.py": "import json\n\ndef dump(x):\n    y = [x, x]\n    return json.dumps(y)\n",
            "b.py": "import pickle\n\ndef dump(x):\n    y = [x, x]\n    return pickle.dumps(y)\n",
        },
    )
    assert fc.scan([root], min_nodes=0) == []


def test_small_bodies_are_left_out(ledgers):
    assert fc.scan([ledgers], min_nodes=10_000) == []


def test_the_command_reports_and_exits_zero(ledgers, capsys):
    assert fc.main([str(ledgers), "--min-nodes", "0", "--json"]) == 0
    groups = json.loads(capsys.readouterr().out)
    group = next(g for g in groups if g["functions"][0]["name"] == "open_positions")
    assert {f["name"] for f in group["functions"]} == {"open_positions"}
    assert [f["differences"] for f in group["functions"]] == [[], ["dc_positions -> pmcc_positions"]]
    assert fc.main([str(ledgers), "--min-nodes", "0"]) == 0
    assert "copies" in capsys.readouterr().out


def _def(source: str):
    import ast

    return ast.parse(source).body[0]


def _text(func) -> str:
    return fc.normalize(func).text


def test_a_builtin_is_what_the_body_calls_and_is_not_renamed():
    assert _text(_def("def f(rows):\n    return len(rows)\n")) != _text(
        _def("def f(rows):\n    return sum(rows)\n")
    )


def test_an_outside_name_a_copy_reads_is_renamed_and_reported(tmp_path):
    """`_dc_helper` and `_pmcc_helper` are the same call to a module-level helper of each file's own: the
    copies match, and the report names the helper so a reader sees what a fold would have to pass in."""
    body = (
        "def save(conn, row):\n"
        "    data = {k: v for k, v in row.items() if v is not None}\n"
        "    return {H}(conn, data)\n"
    )
    root = _tree(
        tmp_path, {"a.py": body.replace("{H}", "_dc_helper"), "b.py": body.replace("{H}", "_pmcc_helper")}
    )
    (group,) = fc.scan([root], min_nodes=0)
    assert [f.differences for f in group.functions] == [[], ["name _dc_helper -> _pmcc_helper"]]
