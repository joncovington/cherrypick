"""Every study script that spends the holdout through the runner hands it only the arms whose design
passed (`study.holdout_arms.passed`), read as source: the scripts are never imported here."""

from __future__ import annotations

import ast
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
KIT = "cherrypick.backtest.study"

#: Finished studies whose every arm has spent its holdout (the runner's `holdout_spent`), so the runner
#: refuses any rerun of them. Each spent it before this guard; a new arm in one is a change to the
#: script, and the script then leaves this list and gates through `holdout_arms.passed`.
FINISHED = {
    "flies_entry_limit_item21.py": "spent 2026-10-28",
    "meic_delta_grid_item23.py": "spent",
    "meic_entry_slot_item24.py": "spent",
    "meic_stabilization_item41.py": "spent",
    "meic_be_condor_item42.py": "spent",
    "meic_wing_width_item43.py": "spent",
    "meic_wing_width_item44.py": "spent",
    "meic_wing_width_gated_item50.py": "spent",
    "meic_symbols_item68.py": "spent",
    "meic_xsp_item72.py": "spent",
    # Gates per arm with its own copy (`holdout_arms`), the rule the kit module was copied from.
    "flies_item40.py": "its own holdout_arms",
}


def spends(tree: ast.AST) -> bool:
    """Whether the source passes `spend_holdout` anything but a literal False."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "spend_holdout" and not (
                    isinstance(kw.value, ast.Constant) and kw.value.value is False
                ):
                    return True
    return False


def gates(tree: ast.AST) -> bool:
    """Whether the source calls the kit's `holdout_arms.passed`, under whatever name it imports it."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == KIT:
            names |= {a.asname or a.name for a in node.names if a.name == "holdout_arms"}
        elif isinstance(node, ast.ImportFrom) and node.module == f"{KIT}.holdout_arms":
            names |= {f"!{a.asname or a.name}" for a in node.names if a.name == "passed"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr == "passed" and isinstance(f.value, ast.Name):
                if f.value.id in names:
                    return True
            if isinstance(f, ast.Name) and f"!{f.id}" in names:
                return True
    return False


def ungated(folder: Path, allowed=FINISHED) -> list[str]:
    out = []
    for p in sorted(folder.glob("*.py")):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        if spends(tree) and not gates(tree) and p.name not in allowed:
            out.append(p.name)
    return out


def test_every_script_that_spends_the_holdout_gates_it_per_arm():
    assert ungated(SCRIPTS) == [], "hand the runner only holdout_arms.passed(...) arms"


def test_each_finished_entry_is_a_real_script_that_still_spends():
    # An entry that no longer spends, or is gone, is stale: drop it rather than keep a blanket pass.
    for name in FINISHED:
        tree = ast.parse((SCRIPTS / name).read_text(encoding="utf-8"))
        assert spends(tree), name


def test_the_guard_flags_a_script_that_spends_without_the_gate(tmp_path):
    (tmp_path / "new_item999.py").write_text(
        "def main(args):\n    runner.run(s, arms, args.window, spend_holdout=args.window == 'holdout')\n",
        encoding="utf-8",
    )
    (tmp_path / "gated_item998.py").write_text(
        "from cherrypick.backtest.study import holdout_arms as ha\n"
        "def main(args, prior):\n"
        "    arms = ha.passed(prior, ARMS)\n"
        "    runner.run(s, arms, args.window, spend_holdout=args.window == 'holdout')\n",
        encoding="utf-8",
    )
    (tmp_path / "named_item997.py").write_text(
        "from cherrypick.backtest.study.holdout_arms import passed\n"
        "def main(args, prior):\n"
        "    runner.run(s, passed(prior, ARMS), 'holdout', spend_holdout=True)\n",
        encoding="utf-8",
    )
    (tmp_path / "design_item996.py").write_text(
        "def main(s, arms):\n    runner.run(s, arms, 'design', spend_holdout=False)\n", encoding="utf-8"
    )
    assert ungated(tmp_path, allowed={}) == ["new_item999.py"]
