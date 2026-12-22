"""#1082: a stamp records the files a study rests on, and a change to one marks its result stale."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cherrypick.orchestrator import studyversion as sv

ONE = {"on": "2026-11-27", "what": "a", "why": "b", "decided": "user", "before_read": True}


@pytest.fixture
def repo(tmp_path):
    core = tmp_path / "packages" / "core" / "cherrypick" / "core"
    core.mkdir(parents=True)
    (core / "__init__.py").write_text("", encoding="utf-8")
    (core / "bs.py").write_text("def price(): ...\n", encoding="utf-8")
    (core / "home.py").write_text("X = 1\n", encoding="utf-8")
    kit = tmp_path / "packages" / "backtest" / "src" / "cherrypick" / "backtest" / "study"
    kit.mkdir(parents=True)
    (kit.parent / "__init__.py").write_text("", encoding="utf-8")
    (kit / "__init__.py").write_text("", encoding="utf-8")
    (kit / "checks.py").write_text("T = 2\n", encoding="utf-8")
    scripts = tmp_path / "packages" / "backtest" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "chain_item59.py").write_text("from cherrypick.core import home\n", encoding="utf-8")
    (scripts / "study_item90.py").write_text(
        # A long docstring with a newline: not a script name, and never asked of the filesystem (on
        # Linux that fails outright, "File name too long").
        '"""' + "A study. " * 60 + '\nMore."""\n'
        "from cherrypick.core import bs\n"
        "from cherrypick.backtest.study import checks\n"
        "import json\n"
        "i59 = _load('chain_item59')\n",
        encoding="utf-8",
    )
    return tmp_path


def test_the_script_its_loaded_scripts_and_its_direct_imports_are_its_dependencies(repo):
    deps = sv.dependencies(repo / "packages/backtest/scripts/study_item90.py", repo)
    assert deps == [
        "packages/backtest/scripts/chain_item59.py",
        "packages/backtest/scripts/study_item90.py",
        "packages/backtest/src/cherrypick/backtest/study/checks.py",
        "packages/core/cherrypick/core/bs.py",
        "packages/core/cherrypick/core/home.py",  # through the loaded script, followed
    ]


def _stamped(repo, out):
    return sv.stamp(
        out, repo / "packages/backtest/scripts/study_item90.py", repo, now="2026-11-14", sha="abc"
    )


def test_a_change_to_a_dependency_marks_the_result_stale_and_names_it(repo, tmp_path):
    out = tmp_path / "results.json"
    out.write_text("{}", encoding="utf-8")
    doc = _stamped(repo, out)
    assert sv.state(doc, [], repo) == {**sv.state(doc, [], repo), "stale": False, "changed_files": []}
    (repo / "packages/backtest/scripts/chain_item59.py").write_text(
        "from cherrypick.core import home\nY = 2\n"
    )
    st = sv.state(sv.read_stamp(out), [], repo)
    assert st["stale"] is True and st["changed_files"] == ["packages/backtest/scripts/chain_item59.py"]


def test_a_package_init_is_not_a_dependency_of_a_submodule_import(repo, tmp_path):
    out = tmp_path / "results.json"
    out.write_text("{}", encoding="utf-8")
    doc = _stamped(repo, out)
    (repo / "packages/core/cherrypick/core/__init__.py").write_text("# unrelated\n")
    assert sv.state(doc, [], repo)["changed_files"] == []


def test_a_stamp_without_depends_reads_as_before(repo):
    old = {"version": 0, "script": "s.py", "commit": None}
    st = sv.state(old, [], repo)
    assert st["stale"] is False and st["changed_files"] == []


def test_a_change_to_a_file_that_only_finds_folders_is_recorded_but_never_stale(repo, tmp_path):
    out = tmp_path / "results.json"
    out.write_text("{}", encoding="utf-8")
    doc = _stamped(repo, out)
    assert "packages/core/cherrypick/core/home.py" in doc["depends"], "still recorded"
    (repo / "packages/core/cherrypick/core/home.py").write_text("X = 2\n", encoding="utf-8")
    quiet = sv.state(doc, [], repo)
    assert quiet["stale"] is False and quiet["changed_ignored"] == ["packages/core/cherrypick/core/home.py"]
    (repo / "packages/core/cherrypick/core/bs.py").write_text("def price(): return 1\n", encoding="utf-8")
    st = sv.state(doc, [], repo)
    assert st["stale"] is True and st["changed_files"] == ["packages/core/cherrypick/core/bs.py"]


def test_a_restamp_brings_the_stamp_to_the_code_now_and_keeps_its_commit(repo, tmp_path):
    out = tmp_path / "results.json"
    out.write_text("{}", encoding="utf-8")
    doc = _stamped(repo, out)
    script = repo / "packages/backtest/scripts/study_item90.py"
    (repo / "packages/core/cherrypick/core/bs.py").write_text("def price(): return 1\n", encoding="utf-8")
    log = f"REPLAY_CORRECTIONS = ({ONE!r},)\n"
    script.write_text(script.read_text(encoding="utf-8") + log, encoding="utf-8")
    assert sv.state(sv.read_stamp(out), sv.corrections(script), repo)["stale"] is True
    again = sv.restamp(out, script, repo, now="2026-11-28", sha="def")
    assert again["commit"] == "abc" and again["reproduced"] == {"at": "2026-11-28", "commit": "def"}
    assert again["version"] == 1 and again["stamped_at"] == doc["stamped_at"]
    assert sv.state(sv.read_stamp(out), sv.corrections(script), repo)["stale"] is False
    assert sv.restamp(tmp_path / "unstamped.json", script, repo, now="2026-11-28") is None


def test_the_stamp_file_carries_the_hashes(repo, tmp_path):
    out = tmp_path / "results.json"
    out.write_text("{}", encoding="utf-8")
    _stamped(repo, out)
    doc = json.loads(sv.stamp_path(out).read_text(encoding="utf-8"))
    assert len(doc["depends"]) == 5 and all(len(h) == 64 for h in doc["depends"].values())


# --------------------------------------------------------------------------- the shared study module (#2000)
KIT = "packages/backtest/src/cherrypick/backtest/study"
FOUR = ("rule", "run", "rows", "inputs")


@pytest.fixture
def common_repo(repo):
    """The fixture repo with a shared `common` importing the four kit modules a study's result rests
    on, and a `rule` that itself imports `checks`."""
    kit = repo / KIT
    (kit / "common.py").write_text(
        "".join(f"from cherrypick.backtest.study import {m}\n" for m in FOUR) + "import json\n",
        encoding="utf-8",
    )
    (kit / "rule.py").write_text("from cherrypick.backtest.study import checks\n", encoding="utf-8")
    for m in ("run", "rows", "inputs"):
        (kit / f"{m}.py").write_text("X = 1\n", encoding="utf-8")
    (repo / "packages/backtest/scripts/new_item200.py").write_text(
        "from cherrypick.backtest.study import common\nfrom cherrypick.core import bs\n", encoding="utf-8"
    )
    return repo


def test_a_script_on_the_shared_module_rests_on_what_that_module_imports(common_repo):
    deps = sv.dependencies(common_repo / "packages/backtest/scripts/new_item200.py", common_repo)
    assert deps == [
        "packages/backtest/scripts/new_item200.py",
        f"{KIT}/common.py",
        f"{KIT}/inputs.py",
        f"{KIT}/rows.py",
        f"{KIT}/rule.py",
        f"{KIT}/run.py",
        "packages/core/cherrypick/core/bs.py",
    ]
    # One level only: `checks` comes in through `rule`, which is recorded, never followed.
    assert f"{KIT}/checks.py" not in deps


def test_a_change_to_what_the_shared_module_imports_marks_its_importers_stale(common_repo, tmp_path):
    out = tmp_path / "results.json"
    out.write_text("{}", encoding="utf-8")
    doc = sv.stamp(
        out, common_repo / "packages/backtest/scripts/new_item200.py", common_repo, now="2026-12-10", sha="a"
    )
    (common_repo / KIT / "run.py").write_text("X = 2\n", encoding="utf-8")
    assert sv.state(doc, [], common_repo)["changed_files"] == [f"{KIT}/run.py"]


@pytest.fixture
def kit_repo(common_repo):
    """`common_repo` with a shape module (`observed`) that imports `common` and the kit's own
    `observation`, and a script that imports only it."""
    kit = common_repo / KIT
    (kit / "observed.py").write_text(
        "from cherrypick.backtest.study import common\nfrom cherrypick.backtest.study import observation\n",
        encoding="utf-8",
    )
    (kit / "observation.py").write_text("X = 1\n", encoding="utf-8")
    (common_repo / "packages/backtest/scripts/obs_item201.py").write_text(
        "from cherrypick.backtest.study import observed\n", encoding="utf-8"
    )
    return common_repo


def test_kit_modules_are_followed_through_each_other(kit_repo):
    # A script that imports only a shape module still rests on what the base it imports rests on.
    deps = sv.dependencies(kit_repo / "packages/backtest/scripts/obs_item201.py", kit_repo)
    assert {f"{KIT}/{m}.py" for m in ("observed", "observation", "common", *FOUR)} <= set(deps)
    assert f"{KIT}/checks.py" not in deps  # still never past the kit's own modules


ROOT = Path(__file__).resolve().parents[3]


def test_the_command_line_rests_on_nothing_and_never_moves_a_result():
    # `cli.py` is exempt from staleness, so it may import nothing the stamp would then miss.
    assert sv.dependencies(ROOT / KIT / "cli.py", ROOT) == [f"{KIT}/cli.py"]
    assert f"{KIT}/cli.py" in sv.NOT_RESULT_BEARING and f"{KIT}/cli.py" not in sv.FOLLOWED


def _scaffold(tmp_name: str, **flags) -> list[str]:
    """What a script from the real scaffold is stamped with, the kit as it is now."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("study_new", ROOT / "tools" / "study_new.py")
    sn = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sn)
    template = sn.SCRIPT
    if flags.get("minute"):
        template = sn.MINUTE_SCRIPT
    elif flags.get("observation"):
        template = sn.OBSERVATION_SCRIPT
    script = ROOT / "packages/backtest/scripts" / f"{tmp_name}_item0.py"
    script.write_text(template.format(n="0"), encoding="utf-8")
    try:
        deps = sv.dependencies(script, ROOT)
    finally:
        script.unlink()
    return [d.removeprefix(f"{KIT}/") for d in deps if d.startswith(KIT)]


def test_a_judged_chain_study_rests_on_its_shape_and_the_base_only():
    deps = _scaffold("zz_stamp_chain")
    assert {"common.py", "chainsource.py", "cli.py", *(f"{m}.py" for m in FOUR)} <= set(deps)
    assert not {"minutesource.py", "observed.py", "observation.py"} & set(deps)


def test_an_observation_rests_on_its_shape_and_the_base_only():
    deps = _scaffold("zz_stamp_obs", observation=True)
    shape = {"common.py", "chainsource.py", "observed.py", "observation.py", "cli.py"}
    assert shape | {f"{m}.py" for m in FOUR} <= set(deps)
    assert "minutesource.py" not in deps


def test_a_minute_study_rests_on_its_shape_and_the_base_only():
    deps = _scaffold("zz_stamp_minute", minute=True)
    assert {"common.py", "minutesource.py", "cli.py", "rule.py", "run.py", "rows.py"} <= set(deps)
    assert not {"chainsource.py", "inputs.py", "observed.py", "observation.py"} & set(deps)


def test_the_kit_imports_its_own_modules_absolutely():
    # `dependencies` reads no relative import, so a `from . import rule` would drop rule.py from every
    # importer's stamp.
    for f in sorted(sv.FOLLOWED):
        text = (ROOT / f).read_text(encoding="utf-8")
        assert "from ." not in text, f


def test_a_runner_study_rests_on_the_replay_it_drives(repo):
    # `backtest.runner` replays MEIC by subprocess (`python -m cherrypick.meic.replay`), so no import
    # names MEIC: `module="meic"` in the script is what says the result rests on its replay.
    meic = repo / "packages" / "meic" / "src" / "cherrypick" / "meic"
    meic.mkdir(parents=True)
    (meic / "__init__.py").write_text("", encoding="utf-8")
    (meic / "replay.py").write_text("from cherrypick.meic import paper\n", encoding="utf-8")
    (meic / "paper.py").write_text("from cherrypick.meic import db\n", encoding="utf-8")
    (meic / "db.py").write_text("X = 1\n", encoding="utf-8")
    (repo / "packages/backtest/scripts/grid_item300.py").write_text(
        'def main(runner):\n    return runner.run(days=[], module="meic")\n', encoding="utf-8"
    )
    deps = sv.dependencies(repo / "packages/backtest/scripts/grid_item300.py", repo)
    assert "packages/meic/src/cherrypick/meic/replay.py" in deps
    assert "packages/meic/src/cherrypick/meic/paper.py" in deps  # what the replay imports, one level
    assert "packages/meic/src/cherrypick/meic/db.py" not in deps  # never further
    assert sv.package_logs({d: "h" for d in deps}) == ["packages/meic/src/cherrypick/meic/corrections.py"]


def test_a_module_keyword_naming_no_replay_adds_nothing(repo):
    (repo / "packages/backtest/scripts/grid_item301.py").write_text(
        'def main(f):\n    return f(module="json")\n', encoding="utf-8"
    )
    deps = sv.dependencies(repo / "packages/backtest/scripts/grid_item301.py", repo)
    assert deps == ["packages/backtest/scripts/grid_item301.py"]
