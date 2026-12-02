"""Every study script that spends the holdout through the runner hands it only the arms whose design
passed (`study.holdout_arms.passed`), read as source: the scripts are never imported here.

A script spends when it calls `runner.run` with `spend_holdout` anything but a literal False, or with
`**` keywords (which could carry it). It is gated when that call's arms (its second argument, or
`arms=`) are a gate call, or a name assigned from an expression holding one (item 40's
`arms = holdout_arms(prior) if holdout else list(ARMS)`). A gate call is the kit's `passed` under any
import: `from ...study import holdout_arms` then `holdout_arms.passed(...)`, `from ...holdout_arms
import passed`, `import cherrypick.backtest.study.holdout_arms`, or `study.holdout_arms.passed(...)`.
"""

from __future__ import annotations

import ast
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"

#: Finished studies whose every arm has spent its holdout (the runner's `holdout_spent`), so the runner
#: refuses any rerun of them. Each spent it before this guard; a new arm in one is a change to the
#: script, which then leaves this list and gates through `holdout_arms.passed`.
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
}
#: Scripts that gate with their own copy of the rule, the function name it goes by: checked as the
#: kit's call is, never exempt.
OWN_COPY = {"flies_item40.py": "holdout_arms"}


def _dotted(node) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _gate_names(tree: ast.AST, own: str | None) -> tuple[set[str], set[str]]:
    """(names bound to the holdout_arms module, names bound to its `passed`)."""
    modules, funcs = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "cherrypick.backtest.study":
            modules |= {a.asname or a.name for a in node.names if a.name == "holdout_arms"}
        elif isinstance(node, ast.ImportFrom) and node.module == "cherrypick.backtest.study.holdout_arms":
            funcs |= {a.asname or a.name for a in node.names if a.name == "passed"}
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name == "cherrypick.backtest.study.holdout_arms":
                    modules.add(a.asname or a.name)
    if own:
        funcs.add(own)
    return modules, funcs


def _is_gate_call(node, modules: set[str], funcs: set[str]) -> bool:
    if not isinstance(node, ast.Call):
        return False
    f = node.func
    if isinstance(f, ast.Name):
        return f.id in funcs
    if isinstance(f, ast.Attribute) and f.attr == "passed":
        chain = _dotted(f.value)
        return chain in modules or chain.endswith("holdout_arms")
    return False


def _holds_gate(expr, modules, funcs) -> bool:
    return any(_is_gate_call(n, modules, funcs) for n in ast.walk(expr))


def _spending_runs(tree: ast.AST) -> list[ast.Call]:
    """The calls that may spend: any with a `spend_holdout` that is not a literal False, and a call of
    the runner itself (`runner.run`) with `**` keywords, which could carry it."""
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        runner = _dotted(node.func) == "runner.run" or _dotted(node.func).endswith(".runner.run")
        for kw in node.keywords:
            explicit = kw.arg == "spend_holdout" and not (
                isinstance(kw.value, ast.Constant) and kw.value.value is False
            )
            if explicit or (runner and kw.arg is None):
                out.append(node)
                break
    return out


def problems(path: Path, allowed=FINISHED, own_copy=OWN_COPY) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    runs = _spending_runs(tree)
    if not runs or path.name in allowed:
        return []
    modules, funcs = _gate_names(tree, own_copy.get(path.name))
    gated_names = {
        t.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign) and _holds_gate(node.value, modules, funcs)
        for t in node.targets
        if isinstance(t, ast.Name)
    }
    out = []
    for call in runs:
        arms = next((kw.value for kw in call.keywords if kw.arg == "arms"), None)
        if arms is None and len(call.args) >= 2:
            arms = call.args[1]
        ok = arms is not None and (
            _holds_gate(arms, modules, funcs) or (isinstance(arms, ast.Name) and arms.id in gated_names)
        )
        if not ok:
            out.append(f"{path.name}:{call.lineno}")
    return out


def ungated(folder: Path, allowed=FINISHED, own_copy=OWN_COPY) -> list[str]:
    return [p for f in sorted(folder.rglob("*.py")) for p in problems(f, allowed, own_copy)]


def test_every_script_that_spends_the_holdout_hands_on_only_the_passed_arms():
    assert ungated(SCRIPTS) == [], "hand the runner only holdout_arms.passed(...) arms"


def test_each_finished_entry_is_a_real_script_that_still_spends():
    # An entry that no longer spends, or is gone, is stale: drop it rather than keep a blanket pass.
    for name in [*FINISHED, *OWN_COPY]:
        assert _spending_runs(ast.parse((SCRIPTS / name).read_text(encoding="utf-8"))), name


GATED = {
    "attr_item901.py": "from cherrypick.backtest.study import holdout_arms as ha\n"
    "def main(args, prior):\n"
    "    arms = ha.passed(prior, ARMS) if args.window == 'holdout' else list(ARMS)\n"
    "    runner.run(s, arms, args.window, spend_holdout=args.window == 'holdout')\n",
    "named_item902.py": "from cherrypick.backtest.study.holdout_arms import passed\n"
    "def main(prior):\n"
    "    runner.run(s, passed(prior, ARMS), 'holdout', spend_holdout=True)\n",
    "package_item903.py": "from cherrypick.backtest import study\n"
    "def main(prior):\n"
    "    runner.run(s, arms=study.holdout_arms.passed(prior, ARMS), window='holdout', spend_holdout=True)\n",
    "import_item904.py": "import cherrypick.backtest.study.holdout_arms\n"
    "def main(prior):\n"
    "    arms = cherrypick.backtest.study.holdout_arms.passed(prior, ARMS)\n"
    "    runner.run(s, arms, 'holdout', spend_holdout=True)\n",
    "design_item905.py": "def main(s, arms):\n    runner.run(s, arms, 'design', spend_holdout=False)\n",
}
UNGATED = {
    "bare_item911.py": "def main(args):\n"
    "    runner.run(s, ARMS, args.window, spend_holdout=args.window == 'holdout')\n",
    "ignored_item912.py": "from cherrypick.backtest.study import holdout_arms\n"
    "def main(prior):\n"
    "    print(holdout_arms.passed(prior, ARMS))\n"
    "    runner.run(s, list(ARMS), 'holdout', spend_holdout=True)\n",
    "kwargs_item913.py": "def main(opts):\n    runner.run(s, ARMS, 'holdout', **opts)\n",
}


def test_the_guard_flags_each_ungated_spend_and_passes_each_gated_one(tmp_path):
    (tmp_path / "sub").mkdir()
    for name, src in GATED.items():
        (tmp_path / name).write_text(src, encoding="utf-8")
    for i, (name, src) in enumerate(UNGATED.items()):
        (tmp_path / ("sub" if i == 0 else ".") / name).write_text(src, encoding="utf-8")
    flagged = sorted(p.split(":")[0] for p in ungated(tmp_path, allowed={}, own_copy={}))
    assert flagged == sorted(UNGATED)


def test_an_own_copy_is_checked_not_exempt(tmp_path):
    src = (
        "def holdout_arms(prior):\n    return []\n"
        "def main(args, prior):\n"
        "    runner.run(s, list(ARMS), args.window, spend_holdout=args.window == 'holdout')\n"
    )
    (tmp_path / "flies_item40.py").write_text(src, encoding="utf-8")
    assert ungated(tmp_path, allowed={}) == ["flies_item40.py:4"]
