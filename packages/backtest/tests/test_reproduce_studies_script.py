"""#1088's reproduce step on a throwaway study: identical, differs, failed, and the recorded folder
always put back exactly as it was. No store is read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "reproduce_studies", Path(__file__).resolve().parents[1] / "scripts" / "reproduce_studies.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

STUDY = """import json, sys
from pathlib import Path
out = Path(sys.argv[1])
mode = sys.argv[2]
if mode == "crash":
    raise SystemExit("TypeError: a chain had no forward")
value = 2 if mode in ("moved", "more-data", "new-method-moved") else 1
inputs = {"sha256": "b" if mode == "more-data" else "a"}
if mode.startswith("new-method"):
    inputs = {"method": "read", "sha256": "c", "sessions": 3}
if mode.startswith("nested"):
    inputs = {
        "paths": {"method": "read", "sha256": "d", "rows": 9},
        "listing": {"method": "read", "sha256": "e", "rows": 4},
        "window": "2026-11-27" if mode == "nested-window-moved" else "2026-11-13",
    }
doc = {"verdict": {"A": "fail"}, "arms": {"A": {"mean": value}}, "inputs": inputs, "at": "now"}
out.write_text(json.dumps(doc))
"""


@pytest.fixture
def world(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / "packages/backtest/scripts").mkdir(parents=True)
    (repo / "packages/backtest/scripts/fake_item90.py").write_text(STUDY, encoding="utf-8")
    research = tmp_path / "results" / "research"
    folder = research / "item90"
    folder.mkdir(parents=True)
    recorded = {"verdict": {"A": "fail"}, "arms": {"A": {"mean": 1}}, "inputs": {"sha256": "a"}, "at": "then"}
    (folder / "results.json").write_text(json.dumps(recorded), encoding="utf-8")
    (folder / "results.version.json").write_text(json.dumps({"version": 0}), encoding="utf-8")
    (folder / "notes.md").write_text("kept", encoding="utf-8")
    monkeypatch.setattr(m, "REPO", repo)
    monkeypatch.setattr(m, "results_dir", lambda: research)
    db = tmp_path / "q.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE tasks (id INTEGER, study TEXT, step TEXT, kind TEXT, status TEXT, args TEXT)")
    conn.commit()
    conn.close()
    return {"repo": repo, "folder": folder, "db": db, "out": tmp_path / "out", "recorded": recorded}


def _queue(w, mode, step="study", rid=1, path="packages/backtest/scripts/fake_item90.py"):
    conn = sqlite3.connect(w["db"])
    args = {"path": path, "args": [str(w["folder"] / "results.json"), mode]}
    conn.execute(
        "INSERT INTO tasks VALUES (?, 'item90', ?, 'script', 'done', ?)", (rid, step, json.dumps(args))
    )
    conn.commit()
    conn.close()


def _snapshot(folder: Path, stamps: bool = True) -> dict:
    return {
        p.name: p.read_bytes()
        for p in sorted(folder.iterdir())
        if stamps or not p.name.endswith(".version.json")
    }


def _run(w):
    before = _snapshot(w["folder"])
    out = m.reproduce("item90", db=w["db"], out_root=w["out"], python=sys.executable)
    # Put back exactly, every time; only an identical run's re-stamped stamps may differ.
    restamped = bool(out.get("restamped"))
    assert _snapshot(w["folder"], stamps=not restamped) == _snapshot_of(before, stamps=not restamped)
    return out


def _snapshot_of(snap: dict, stamps: bool) -> dict:
    return {k: v for k, v in snap.items() if stamps or not k.endswith(".version.json")}


def test_the_same_code_on_the_same_data_is_identical_and_run_time_fields_are_ignored(world):
    _queue(world, "same")
    out = _run(world)
    assert out["status"] == "identical" and out["files"] == ["results.json"]
    assert json.loads((world["out"] / "item90" / "results.json").read_text())["at"] == "now"


def _stamp(world) -> dict:
    return json.loads((world["folder"] / "results.version.json").read_text(encoding="utf-8"))


def test_an_identical_result_is_restamped_and_any_other_keeps_its_stamp(world, monkeypatch):
    pytest.importorskip("cherrypick.orchestrator.studyversion")
    monkeypatch.setattr(m, "restamp_refusal", lambda: None)  # the test repo is no git checkout
    script = "packages/backtest/scripts/fake_item90.py"
    stamp = {"script": script, "version": 0, "commit": "abc", "depends": {}}
    (world["folder"] / "results.version.json").write_text(json.dumps(stamp), encoding="utf-8")
    _queue(world, "moved")
    assert "restamped" not in _run(world) and _stamp(world) == stamp, "a differing result keeps its stamp"
    _queue(world, "same", rid=2)
    out = _run(world)
    assert out["status"] == "identical" and out["restamped"] == ["results.json"]
    after = _stamp(world)
    assert after["commit"] == "abc" and "reproduced" in after
    assert list(after["depends"]) == [stamp["script"]]


def test_only_a_clean_checkout_on_main_restamps(world):
    def fake(results):
        def run(argv, **_kw):
            code, text = results[argv[3]]
            return type("Done", (), {"returncode": code, "stdout": text})()

        return run

    on_main = {"merge-base": (0, ""), "status": (0, "")}
    assert m.restamp_refusal(world["repo"], fake(on_main)) is None
    assert "not on origin/main" in m.restamp_refusal(world["repo"], fake({**on_main, "merge-base": (1, "")}))
    dirty = {**on_main, "status": (0, " M packages/x.py\n")}
    assert "uncommitted" in m.restamp_refusal(world["repo"], fake(dirty))
    # Off main, an identical study says why it kept its stamp, and keeps it byte for byte.
    (world["folder"] / "results.version.json").write_text('{"version": 0}', encoding="utf-8")
    _queue(world, "same")
    out = _run(world)  # not a git checkout: refused
    assert out["status"] == "identical" and "restamped" not in out and out["restamp_skipped"]


def test_a_moved_result_names_the_path_that_moved_not_its_value(world):
    _queue(world, "moved")
    out = _run(world)
    assert out["status"] == "differs" and out["moved"] == {"results.json": ["arms.A.mean"]}


def test_a_crash_is_failed_with_its_last_line_and_the_folder_is_restored(world):
    _queue(world, "crash")
    out = _run(world)
    assert out["status"] == "failed" and "no forward" in out["said"]


def test_a_difference_with_its_declared_inputs_moved_is_inputs_changed(world):
    _queue(world, "more-data")
    out = _run(world)
    assert out["status"] == "inputs_changed" and "inputs.sha256" in out["moved"]["results.json"]


def test_a_result_fingerprinted_by_the_older_method_is_compared_without_its_inputs(world):
    from cherrypick.backtest.study.inputs import FINGERPRINT_METHOD

    assert FINGERPRINT_METHOD == "read"  # the method the fake study writes
    _queue(world, "new-method")
    out = _run(world)
    assert out["status"] == "identical" and out["older_fingerprint"] == ["results.json"]
    assert "older method" in out["why"]
    # The rest of the result is still compared, and a move there is not put down to the inputs.
    _queue(world, "new-method-moved", rid=2)
    out = _run(world)
    assert out["status"] == "differs" and out["moved"] == {"results.json": ["arms.A.mean"]}


def test_a_nested_fingerprint_by_the_older_method_is_left_out_and_the_rest_of_inputs_compared(world):
    # A study with several inputs nests one fingerprint each (items 103 and 104), recorded before the
    # fingerprint carried its method.
    recorded = {
        **world["recorded"],
        "inputs": {
            "paths": {"sha256": "x", "rows": 7},
            "listing": {"sha256": "y", "rows": 4},
            "window": "2026-11-13",
        },
    }
    (world["folder"] / "results.json").write_text(json.dumps(recorded), encoding="utf-8")
    _queue(world, "nested")
    out = _run(world)
    assert out["status"] == "identical" and out["older_fingerprint"] == ["results.json"]
    # A move in `inputs` outside the older fingerprints is still a move of the inputs.
    (world["folder"] / "results.json").write_text(json.dumps(recorded), encoding="utf-8")
    _queue(world, "nested-window-moved", rid=2)
    out = _run(world)
    assert out["status"] == "inputs_changed" and out["moved"] == {"results.json": ["inputs.window"]}


def test_fingerprints_are_found_at_the_top_or_nested_and_only_an_older_method_is_named():
    from cherrypick.backtest.study.inputs import FINGERPRINT_METHOD as cur

    assert m._older_fingerprints({"inputs": {"sha256": "a"}}, {"inputs": {"method": cur, "sha256": "b"}}) == [
        "inputs"
    ]
    was = {"inputs": {"a": {"sha256": "1"}, "b": {"method": cur, "sha256": "2"}}}
    now = {"inputs": {"a": {"method": cur, "sha256": "3"}, "b": {"method": cur, "sha256": "4"}}}
    assert m._older_fingerprints(was, now) == ["inputs.a"]
    assert m._older_fingerprints(now, now) == []
    assert m._older_fingerprints({"inputs": {}}, now) == []  # a fingerprint new in the re-run is not older
    # One recorded fingerprint, since split per input: its own fields and the new ones are left out,
    # and a sibling of them is still compared.
    split = m._older_fingerprints(
        {"inputs": {"sha256": "a", "rows": 3}}, {"inputs": {**now["inputs"], "window": "x"}}
    )
    assert split == ["inputs.a", "inputs.b", "inputs.rows", "inputs.sha256"]
    assert not any(m._under("inputs.window", p) for p in split)
    assert m._under("inputs.a.rows", "inputs.a") and m._under("inputs.a", "inputs.a")
    assert not m._under("inputs.ab", "inputs.a")


def test_a_difference_after_a_logged_correction_is_expected(world, monkeypatch):
    _queue(world, "moved")
    monkeypatch.setattr(m, "_corrections", lambda script: 1)  # the log grew to version 1; the stamp says 0
    assert _run(world)["status"] == "expected"


def test_the_newest_row_of_each_study_step_reruns_in_queue_order(world):
    _queue(world, "moved", step="study", rid=1)
    _queue(world, "same", step="study", rid=5)  # the re-run that replaced row 1
    _queue(world, "same", step="study-holdout", rid=3)
    rows = m.last_study_rows("item90", world["db"])
    assert [r["id"] for r in rows] == [3, 5]


def test_a_script_moved_since_its_row_was_queued_is_found_where_it_lives_now(world):
    assert m.script_path("scripts/fake_item90.py", world["repo"]) == (
        world["repo"] / "packages/backtest/scripts/fake_item90.py"
    )
    assert m.script_path("scripts/gone_item91.py", world["repo"]) is None


def test_nothing_to_rerun_is_skipped(world):
    assert m.reproduce("item90", db=world["db"], out_root=world["out"])["status"] == "skipped"


def test_diff_paths_reads_lists_missing_keys_and_exact_floats():
    assert m.diff_paths({"a": [1, 2], "b": 0.1}, {"a": [1, 3], "b": 0.1}) == ["a[1]"]
    assert m.diff_paths({"a": 1}, {"a": 1, "c": 2}) == ["c"]
    assert m.diff_paths({"x": 0.30000000000000004}, {"x": 0.3}) == ["x"]
    assert m.diff_paths({"at": 1, "y": [1]}, {"at": 2, "y": [1, 1]}) == ["y[len]"]
