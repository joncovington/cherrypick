"""#1088's reproduce step on a throwaway study: identical, differs, failed, and the recorded folder
always put back exactly as it was. No store is read."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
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
value = 2 if mode in ("moved", "moved-two", "more-data", "new-method-moved") else 1
inputs = {"sha256": "b" if mode.startswith("more-data") else "a"}
if mode.startswith("new-method"):
    inputs = {"method": "read", "sha256": "c", "sessions": 3}
if mode.startswith("nested"):
    inputs = {
        "paths": {"method": "read", "sha256": "d", "rows": 9},
        "listing": {"method": "read", "sha256": "e", "rows": 4},
        "window": "2026-11-27" if mode == "nested-window-moved" else "2026-11-13",
    }
if mode == "window-grew":
    value = 2
doc = {"verdict": {"A": "fail"}, "arms": {"A": {"mean": value}}, "inputs": inputs, "at": "now"}
if mode in ("flip", "flip-again"):
    doc["verdict"]["A"] = "pass"
if mode == "flip-again":
    doc["arms"]["A"]["mean"] = 3
if mode.startswith("flip"):
    out.with_name("report.md").write_text("new report")
if mode == "new-field":
    doc["arms"]["A"]["n"] = 5
if mode == "lost-field":
    del doc["arms"]["A"]["mean"]
if mode == "words":
    doc["reading"] = "moved"
if mode == "own-ids":
    doc.update(run_id="run-new", live_1400_run_id="run-new", item43_run_id="other-2")
if mode == "run-id":
    doc["run_id"] = "run-new"
if mode == "still-provisional":
    doc["provisional"] = False
if mode.startswith("window"):
    doc["window"] = ["2022-05-16", "2026-11-27" if mode == "window-grew" else "2026-11-13"]
if mode == "registry-grew":
    out.with_name("meic.risk.holdout.json").write_text(json.dumps({"profiles": {"a": {}, "new": {}}}))
if mode == "more-data-wide":
    doc["arms"].update({f"B{i:02d}": i for i in range(25)})
out.write_text(json.dumps(doc))
if mode == "moved-two":
    out.with_name("extra.json").write_text(json.dumps(doc))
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
    monkeypatch.setattr(m, "queue_db", lambda: tmp_path / "q.db")
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(m, "temp_dir", lambda: tmp_path / "temp")  # never this machine's own temp folder
    monkeypatch.setattr(m, "_head", lambda: "c0ffee")  # the fake repo has no git
    db = tmp_path / "q.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE tasks (id INTEGER, study TEXT, step TEXT, kind TEXT, status TEXT, args TEXT,"
        " result TEXT, dismissed_at TEXT)"
    )
    conn.commit()
    conn.close()
    return {
        "repo": repo,
        "folder": folder,
        "db": db,
        "out": tmp_path / "out",
        "recorded": recorded,
        "temp": tmp_path / "temp",
    }


def _queue(w, mode, step="study", rid=1, path="packages/backtest/scripts/fake_item90.py"):
    conn = sqlite3.connect(w["db"])
    args = {"path": path, "args": [str(w["folder"] / "results.json"), mode]}
    conn.execute(
        "INSERT INTO tasks (id, study, step, kind, status, args)"
        " VALUES (?, 'item90', ?, 'script', 'done', ?)",
        (rid, step, json.dumps(args)),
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


def test_inputs_moved_past_the_reported_paths_is_still_inputs_changed(world):
    # The report keeps the first paths of each file; the label reads every path, so an `inputs` move
    # that sorts after many others (item160's came 327th) is not read as `differs`.
    _queue(world, "more-data-wide")
    out = _run(world)
    assert "inputs.sha256" not in out["moved"]["results.json"]
    assert out["status"] == "inputs_changed"


def test_a_copy_of_the_meic_registry_is_not_compared(world):
    # A MEIC study saves the home registry beside its result; an arm added there since (item72's
    # `pm1400-n1`) is not a result moving, and its unstamped copy kept a logged correction from
    # explaining the study.
    (world["folder"] / "meic.risk.holdout.json").write_text(
        json.dumps({"profiles": {"a": {}}}), encoding="utf-8"
    )
    _queue(world, "registry-grew")
    out = _run(world)
    assert out["status"] == "identical" and out["config_copies"] == ["meic.risk.holdout.json"]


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


def _record(world, **extra):
    (world["folder"] / "results.json").write_text(
        json.dumps({**world["recorded"], **extra}), encoding="utf-8"
    )


def test_a_run_id_and_an_old_mark_the_rerun_no_longer_writes_are_not_a_difference(world):
    # Items 33 and 82: a backtest run's id is new on every run, and old runs carry a `provisional`
    # mark the runner no longer writes (the readout leaves it out too).
    _record(world, run_id="run-old", provisional=True)
    _queue(world, "run-id")
    assert _run(world)["status"] == "identical"
    # A mark the re-run still writes is compared: kept on both sides, a match and a move.
    _record(world, provisional=False)
    _queue(world, "still-provisional", rid=2)
    assert _run(world)["status"] == "identical"
    _record(world, provisional=True)
    _queue(world, "still-provisional", rid=3)
    out = _run(world)
    assert out["status"] == "differs" and out["moved"] == {"results.json": ["provisional"]}


def test_a_window_read_to_a_later_day_is_window_grew_not_differs(world):
    # Item 75 reads whatever its store holds: the re-run's window ends later, so it cannot match.
    _record(world, window=["2022-05-16", "2026-11-13"])
    _queue(world, "window-grew")
    out = _run(world)
    assert out["status"] == "window_grew" and out["window_grew"] == ["results.json"]
    assert out["moved"] == {"results.json": ["arms.A.mean", "window[1]"]}
    # The same window is compared as any other field.
    _record(world, window=["2022-05-16", "2026-11-13"])
    _queue(world, "window-same", rid=2)
    out = _run(world)
    assert out["status"] == "identical" and "window_grew" not in out


@pytest.mark.parametrize("log", ["script", "package"])
def test_a_grown_window_compared_nothing_so_no_correction_makes_it_expected(world, monkeypatch, log):
    pytest.importorskip("cherrypick.orchestrator.studyversion")
    if log == "script":
        monkeypatch.setattr(m, "_corrections", lambda script: 1)
    else:
        _engine_world(world, "2026-11-21T01:18:39")
    _record(world, window=["2022-05-16", "2026-11-13"])
    _queue(world, "window-grew")
    assert _run(world)["status"] == "window_grew"


def test_a_moved_input_is_inputs_changed_even_with_a_package_correction_since(world):
    pytest.importorskip("cherrypick.orchestrator.studyversion")
    _engine_world(world, "2026-11-21T01:18:39")
    _queue(world, "more-data")
    assert _run(world)["status"] == "inputs_changed"


def test_a_window_is_read_as_a_pair_or_a_from_through_block():
    assert m._window({"window": ["2022-05-16", "2026-11-13"]}) == ("2022-05-16", "2026-11-13")
    assert m._window({"window": {"from": "2022-05-16", "through": "2026-11-20", "splits": []}}) == (
        "2022-05-16",
        "2026-11-20",
    )
    assert m._window({"window": "2022-05-16..2025-06-30"}) is None
    assert not m._window_grew(
        {"window": ["2022-05-16", "2026-11-13"]}, {"window": ["2022-06-01", "2026-11-27"]}
    )
    assert not m._window_grew(
        {"window": ["2022-05-16", "2026-11-27"]}, {"window": ["2022-05-16", "2026-11-13"]}
    )


ENGINE = "packages/automations/src/cherrypick/automations"
LOG = """REPLAY_CORRECTIONS = (
    {"on": "2026-11-27", "what": "no entries on a half day", "why": "the rule", "decided": "user",
     "before_read": False},
)
"""


def _engine_world(world, stamped_at, depends=(f"{ENGINE}/driver.py",)):
    (world["repo"] / ENGINE).mkdir(parents=True, exist_ok=True)
    (world["repo"] / ENGINE / "corrections.py").write_text(LOG, encoding="utf-8")
    stamp = {"version": 0, "stamped_at": stamped_at, "depends": {d: "h" for d in depends}}
    (world["folder"] / "results.version.json").write_text(json.dumps(stamp), encoding="utf-8")


def test_a_move_after_a_correction_in_a_package_it_rests_on_is_expected(world):
    pytest.importorskip("cherrypick.orchestrator.studyversion")
    # Items 97 and 98: the automations engine stopped entering on half days after they were stamped.
    _engine_world(world, "2026-11-21T01:18:39")
    _queue(world, "moved")
    out = _run(world)
    assert out["status"] == "expected" and "automations" in out["why"]
    assert out["corrections"] == [
        {"log": f"{ENGINE}/corrections.py", "on": "2026-11-27", "what": "no entries on a half day"}
    ]


def test_a_package_entry_explains_nothing_stamped_on_its_day_or_later_or_outside_the_package(world):
    pytest.importorskip("cherrypick.orchestrator.studyversion")
    _engine_world(world, "2026-11-27T10:00:00")
    _queue(world, "moved")
    assert _run(world)["status"] == "differs"
    _engine_world(world, "2026-11-21T01:18:39", depends=("packages/core/cherrypick/core/home.py",))
    _queue(world, "moved", rid=2)
    assert _run(world)["status"] == "differs"


def test_a_package_entry_must_explain_every_moved_file(world):
    pytest.importorskip("cherrypick.orchestrator.studyversion")
    _engine_world(world, "2026-11-21T01:18:39")  # results.json rests on the engine
    (world["folder"] / "extra.json").write_text(json.dumps(world["recorded"]), encoding="utf-8")
    other = {
        "version": 0,
        "stamped_at": "2026-11-21T01:18:39",
        "depends": {"packages/backtest/scripts/x.py": "h"},
    }
    (world["folder"] / "extra.version.json").write_text(json.dumps(other), encoding="utf-8")
    _queue(world, "moved-two")
    out = _run(world)
    assert sorted(out["moved"]) == ["extra.json", "results.json"] and out["status"] == "differs"


def test_the_automations_log_parses():
    studyversion = pytest.importorskip("cherrypick.orchestrator.studyversion")
    log = Path(__file__).resolve().parents[3] / ENGINE / "corrections.py"
    assert studyversion.corrections(log), "the automations engine's correction log reads as entries"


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


def _stopped_mid_study(world):
    """What a power cut leaves: the recorded folder aside, and the re-run's file in its place."""
    m._put_aside("item90", world["folder"])
    moved = {**world["recorded"], "arms": {"A": {"mean": 2}}, "at": "now"}
    (world["folder"] / "results.json").write_text(json.dumps(moved), encoding="utf-8")


def _report(world) -> dict:
    return json.loads((m.results_dir() / "reproduce" / "latest.json").read_text(encoding="utf-8"))


def test_a_run_stopped_mid_study_is_put_back_first_so_the_next_never_reads_its_own_rerun(world):
    recorded = _snapshot(world["folder"])
    _stopped_mid_study(world)
    _queue(world, "moved")  # the re-run writes what the stopped one wrote
    assert m.main(["run", "--studies", "item90"]) == 1
    # Put back before the study ran again, so the re-run is compared with the recorded result.
    assert _report(world)["studies"]["item90"]["status"] == "differs"
    assert _snapshot(world["folder"]) == recorded
    assert not any(m.aside_root().iterdir()), "the copy goes once its folder is whole again"


def test_without_the_put_back_a_copy_still_aside_refuses_the_study_rather_than_overwrite_it(
    world, monkeypatch
):
    _stopped_mid_study(world)
    _queue(world, "moved")
    monkeypatch.setattr(m, "recover", lambda: [])
    with pytest.raises(FileExistsError, match="already aside"):  # refused before any copying
        m.main(["run", "--studies", "item90"])
    assert (m.aside_root() / "item90" / "results.json").read_text(encoding="utf-8") == json.dumps(
        world["recorded"]
    ), "the recorded copy is never replaced"


def test_a_copy_cut_short_is_dropped_and_its_folder_left_as_it_is(world):
    (m.aside_root() / "item90.partial" / "before").mkdir(parents=True)
    (m.aside_root() / "item90.restored").mkdir()
    before = _snapshot(world["folder"])
    assert m.recover() == []
    assert _snapshot(world["folder"]) == before and not any(m.aside_root().iterdir())


def test_a_put_back_cut_short_is_finished_by_the_next_run(world, monkeypatch):
    recorded = _snapshot(world["folder"])
    _stopped_mid_study(world)
    real = shutil.copytree

    def cut(src, dst, **kw):  # the power goes halfway through copying the folder back
        Path(dst).mkdir(parents=True)
        raise KeyboardInterrupt

    monkeypatch.setattr(shutil, "copytree", cut)
    with pytest.raises(KeyboardInterrupt):
        m.recover()
    monkeypatch.setattr(shutil, "copytree", real)
    assert m.recover() == ["item90"] and _snapshot(world["folder"]) == recorded


def test_a_stopped_run_carries_on_from_the_studies_it_finished(world, monkeypatch):
    _queue(world, "same")
    calls = []
    real = m.reproduce

    def once_then_power_cut(study, **kw):
        calls.append(study)
        if study == "item91" and calls.count("item91") == 1:
            raise KeyboardInterrupt
        return real(study, **kw)

    monkeypatch.setattr(m, "reproduce", once_then_power_cut)
    with pytest.raises(KeyboardInterrupt):
        m.main(["run", "--studies", "item90", "item91"])
    progress = m.progress_path(["item90", "item91"])
    first = json.loads(progress.read_text(encoding="utf-8"))
    assert list(first["done"]) == ["item90"]
    assert m.main(["run", "--studies", "item90", "item91"]) == 0
    assert calls == ["item90", "item91", "item91"], "item 90 is not run again"
    report = _report(world)
    assert report["at"] == first["at"] and report["starts"] == 2
    assert report["studies"]["item90"]["status"] == "identical"
    assert report["studies"]["item91"]["status"] == "skipped"
    assert "commit" in report["studies"]["item90"]
    assert not progress.exists(), "the progress goes once the report is written"


def test_progress_is_kept_apart_per_list_of_studies_and_per_checkout(world, monkeypatch):
    a = m.progress_path(["item90", "item91"])
    assert a != m.progress_path(["item91", "item90"]) and a != m.progress_path(["item90"])
    monkeypatch.setattr(m, "REPO", world["repo"] / "worktree")
    assert m.progress_path(["item90", "item91"]) != a


def test_a_second_run_is_refused_while_one_holds_the_lock(world):
    from cherrypick.core import looplock

    assert looplock.acquire(m.lock_path())
    try:
        assert m.main(["run", "--studies", "item90"]) == 2
    finally:
        looplock.release(m.lock_path())


def test_a_study_that_failed_is_never_saved_so_the_retry_runs_it_again(world, monkeypatch):
    # A shutdown can stop item 90's own process first, which reads as its failure, then stop the step.
    _queue(world, "crash")
    studies = ["item90", "item91", "item92"]
    calls = []
    real = m.reproduce

    def power_cut_at_item92(study, **kw):
        calls.append(study)
        if study == "item92" and calls.count("item92") == 1:
            raise KeyboardInterrupt
        return real(study, **kw)

    monkeypatch.setattr(m, "reproduce", power_cut_at_item92)
    with pytest.raises(KeyboardInterrupt):
        m.main(["run", "--studies", *studies])
    saved = json.loads(m.progress_path(studies).read_text(encoding="utf-8"))
    assert list(saved["done"]) == ["item91"], "the failure is not saved; the study after it is"
    _queue(world, "same", rid=2)  # back up: its process now finishes
    assert m.main(["run", "--studies", *studies]) == 0
    assert calls == ["item90", "item91", "item92", "item90", "item92"]
    report = _report(world)
    assert list(report["studies"]) == studies, "in the order asked"
    assert report["studies"]["item90"]["status"] == "identical"
    assert report["counts"] == {"identical": 1, "skipped": 2}


def _stopped_at_item91(world, monkeypatch) -> list[str]:
    """Item 90 finished and saved, then the power went in item 91: the studies each start ran."""
    _queue(world, "same")
    calls = []
    real = m.reproduce

    def power_cut_at_item91(study, **kw):
        calls.append(study)
        if study == "item91" and calls.count("item91") == 1:
            raise KeyboardInterrupt
        return real(study, **kw)

    monkeypatch.setattr(m, "reproduce", power_cut_at_item91)
    with pytest.raises(KeyboardInterrupt):
        m.main(["run", "--studies", "item90", "item91"])
    return calls


def test_a_merge_that_touched_no_code_does_not_run_a_finished_study_again(world, monkeypatch):
    calls = _stopped_at_item91(world, monkeypatch)
    # A merge was pulled before the retry: a new commit, and only docs and tests changed.
    monkeypatch.setattr(m, "_head", lambda: "beef00")
    for rel in (
        "docs/guide.md",
        "packages/backtest/tests/test_x.py",
        "packages/backtest/scripts/notes.md",
        "packages/backtest/docs/x.json",
        "packages/console/server/src/page.json",
        "packages/meic/.tmp/scratch.py",
    ):
        (world["repo"] / rel).parent.mkdir(parents=True, exist_ok=True)
        (world["repo"] / rel).write_text("new\n", encoding="utf-8")
    assert m.main(["run", "--studies", "item90", "item91"]) == 0
    assert calls == ["item90", "item91", "item91"], "item 90's code is unchanged, so it carries on"
    assert _report(world)["studies"]["item90"]["commit"] == "c0ffee", "and says the commit it ran at"


@pytest.mark.parametrize(
    "rel",
    [
        "packages/backtest/scripts/fake_item90.py",  # the study's own script
        "packages/core/cherrypick/core/bs.py",  # a module some module it imports imports
        "packages/meic/src/cherrypick/meic/replay.py",  # a replay a runner starts by subprocess
        "packages/backtest/src/cherrypick/backtest/store_contract.json",
        "packages/meic/config.example.json",  # a config falls back to its example
        "packages/earnings/config/config.example.json",
        "packages/orchestrator/run.py",
        "packages/technicals/tools/build.py",
        "packages/automations/pyproject.toml",
        "scripts/helper.py",
    ],
)
def test_a_merge_that_touched_any_code_runs_a_finished_study_again(world, monkeypatch, rel):
    calls = _stopped_at_item91(world, monkeypatch)
    path = world["repo"] / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        (path.read_text(encoding="utf-8") if path.exists() else "") + "# changed\n", encoding="utf-8"
    )
    assert m.main(["run", "--studies", "item90", "item91"]) == 0
    assert calls == ["item90", "item91", "item90", "item91"], "item 90 ran on other code"


def test_an_entry_with_no_record_of_its_code_runs_again(world, monkeypatch):
    calls = _stopped_at_item91(world, monkeypatch)
    progress = m.progress_path(["item90", "item91"])
    saved = json.loads(progress.read_text(encoding="utf-8"))
    del saved["done"]["item90"]["code"]  # a progress file from before the code was recorded
    progress.write_text(json.dumps(saved), encoding="utf-8")
    assert m.main(["run", "--studies", "item90", "item91"]) == 0
    assert calls == ["item90", "item91", "item90", "item91"]


def _old_copy(world, name="reproduce-item90-abc12345", same=True) -> Path:
    """A copy the older script left in temp: of the folder as it is, or of a recorded result it lost."""
    copy = world["temp"] / name
    shutil.copytree(world["folder"], copy / "before")
    if not same:
        (copy / "before" / "results.json").write_text('{"the": "recorded one"}', encoding="utf-8")
    return copy


def test_an_old_copy_in_temp_that_differs_holds_the_study_for_a_person(world):
    copy = _old_copy(world, same=False)
    _queue(world, "same")
    before = _snapshot(world["folder"])
    assert m.main(["run", "--studies", "item90"]) == 1, "the queue row says so"
    out = _report(world)["studies"]["item90"]
    assert out["status"] == "held" and str(copy) in out["why"]
    assert _snapshot(world["folder"]) == before and copy.is_dir(), "nothing is run, moved or deleted"
    assert list(json.loads(m.progress_path(["item90"]).read_text(encoding="utf-8"))["done"]) == []
    # Once a person has read it and deleted the copy, the retry runs the study.
    shutil.rmtree(copy)
    assert m.main(["run", "--studies", "item90"]) == 0
    assert _report(world)["studies"]["item90"]["status"] == "identical"


def test_an_old_copy_in_temp_the_same_as_the_folder_is_left_alone_and_the_study_runs(world):
    copy = _old_copy(world)
    _queue(world, "same")
    assert m.main(["run", "--studies", "item90"]) == 0
    assert _report(world)["studies"]["item90"]["status"] == "identical"
    assert copy.is_dir(), "an older run still going may be about to put it back"


def test_a_copy_that_cannot_be_read_holds_the_study(world, monkeypatch):
    # The queue's elevated account made it owner-only; from 3.13 is_dir() reads that as no folder.
    copy = _old_copy(world)
    real_stat = Path.stat

    def refused(self, *a, **kw):
        if self == copy / "before":
            raise PermissionError(13, "Access is denied", str(self))
        return real_stat(self, *a, **kw)

    real_is_dir = Path.is_dir
    monkeypatch.setattr(Path, "stat", refused)
    monkeypatch.setattr(
        Path, "is_dir", lambda self, **kw: self != copy / "before" and real_is_dir(self, **kw)
    )
    monkeypatch.setattr(m, "_same_tree", lambda *_: False)  # its files cannot be read either
    _queue(world, "same")
    assert m.main(["run", "--studies", "item90"]) == 1
    assert _report(world)["studies"]["item90"]["status"] == "held"


def test_every_differing_copy_is_named_at_once(world):
    first = _old_copy(world, same=False)
    second = _old_copy(world, name="reproduce-item90-def67890", same=False)
    _queue(world, "same")
    assert m.main(["run", "--studies", "item90"]) == 1
    why = _report(world)["studies"]["item90"]["why"]
    assert str(first) in why and str(second) in why


def test_an_old_copy_the_same_but_for_its_stamps_holds_nothing(world):
    # An identical run re-stamps the folder; the copy left alone beside it then differs only there.
    copy = _old_copy(world)
    (world["folder"] / "results.version.json").write_text(
        '{"version": 0, "reproduced": "now"}', encoding="utf-8"
    )
    _queue(world, "same")
    assert m.main(["run", "--studies", "item90"]) == 0
    assert _report(world)["studies"]["item90"]["status"] == "identical" and copy.is_dir()


def test_a_copy_whose_folder_a_stopped_run_deleted_holds_the_study_even_with_no_row(world):
    # The older script deleted the folder, then was stopped before it copied the recorded one back.
    copy = _old_copy(world)
    shutil.rmtree(world["folder"])
    assert m.main(["run", "--studies", "item90"]) == 1
    out = _report(world)["studies"]["item90"]
    assert out["status"] == "held" and str(copy) in out["why"]


def test_an_empty_copy_lost_nothing_and_the_study_runs(world):
    (world["temp"] / "reproduce-item90-abc12345").mkdir()  # stopped before it copied anything
    _queue(world, "same")
    assert m.main(["run", "--studies", "item90"]) == 0
    assert _report(world)["studies"]["item90"]["status"] == "identical"


def test_an_old_copy_is_matched_by_its_whole_name_only(world):
    _old_copy(world, "reproduce-item9-foo-abc12345")  # study item9-foo's copy
    _old_copy(world, "reproduce-item9-abcdefgh")
    (world["temp"] / "reproduce-item9-x").mkdir()  # not a name mkdtemp makes
    assert [p.name for p in m.legacy_copies("item9")] == ["reproduce-item9-abcdefgh"]
    assert [p.name for p in m.legacy_copies("item9-foo")] == ["reproduce-item9-foo-abc12345"]
    assert m.legacy_copies("item[9]") == []


def test_a_report_with_a_failed_study_keeps_the_progress_for_the_retry(world, monkeypatch):
    _queue(world, "crash")
    studies = ["item90", "item91"]
    assert m.main(["run", "--studies", *studies]) == 1
    saved = json.loads(m.progress_path(studies).read_text(encoding="utf-8"))
    assert list(saved["done"]) == ["item91"]
    _queue(world, "same", rid=2)
    calls = []
    real = m.reproduce
    monkeypatch.setattr(m, "reproduce", lambda study, **kw: calls.append(study) or real(study, **kw))
    assert m.main(["run", "--studies", *studies]) == 0
    assert calls == ["item90"], "only the failed study runs again"
    assert not m.progress_path(studies).exists(), "and with none failed the progress goes"


def test_a_failed_study_keeps_its_reason_beside_the_run_whatever_runs_next(world):
    # The report is overwritten by the next run, so each start's failure is kept in the run's folder.
    _queue(world, "crash")
    assert m.main(["run", "--studies", "item90"]) == 1
    assert m.main(["run", "--studies", "item90"]) == 1, "the retry fails the same way"
    _queue(world, "same", rid=2)
    assert m.main(["run", "--studies", "item90"]) == 0
    assert _report(world)["studies"]["item90"]["status"] == "identical", "the report moved on"
    kept = sorted((world["folder"].parent / "reproduce").glob("*/item90/failed-*.json"))
    assert [p.name for p in kept] == ["failed-1.json", "failed-2.json"], "one per start, in the run's folder"
    for p in kept:
        doc = json.loads(p.read_text(encoding="utf-8"))
        assert doc["step"] == "study" and doc["exit"] == 1 and "no forward" in doc["said"]
        assert doc["commit"] == "c0ffee"


def test_diff_paths_reads_lists_missing_keys_and_exact_floats():
    assert m.diff_paths({"a": [1, 2], "b": 0.1}, {"a": [1, 3], "b": 0.1}) == ["a[1]"]
    assert m.diff_paths({"a": 1}, {"a": 1, "c": 2}) == ["c"]
    assert m.diff_paths({"x": 0.30000000000000004}, {"x": 0.3}) == ["x"]
    assert m.diff_paths({"at": 1, "y": [1]}, {"at": 2, "y": [1, 1]}) == ["y[len]"]
    assert m.diff_paths({"written_at": "then", "y": 1}, {"written_at": "now", "y": 1}) == []


def _queued(world, monkeypatch, refuse=()):
    """Run the `queue` verb with `run.py queue-add` faked: the argv of each call, in order."""
    calls = []

    def fake(argv, **kw):
        calls.append(argv)
        step = argv[argv.index("--step") + 1]
        refused = step in refuse
        out = json.dumps({"ok": False, "error": "already queued"} if refused else {"ok": True, "id": 1})
        return type("Done", (), {"returncode": 1 if refused else 0, "stdout": out, "stderr": ""})()

    monkeypatch.setattr(m.subprocess, "run", fake)
    return calls


def test_queue_adds_one_row_per_study_each_running_that_study_alone(world, monkeypatch):
    calls = _queued(world, monkeypatch)
    assert m.main(["queue", "--studies", "item75", "item90"]) == 0
    assert [c[c.index("--step") + 1] for c in calls] == ["item75", "item90"]
    for c, s in zip(calls, ("item75", "item90"), strict=True):
        assert c[1] == str(world["repo"] / "packages" / "orchestrator" / "run.py")
        assert c[c.index("--study") + 1] == "reproduce" and c[c.index("--task") + 1] == "script"
        task = json.loads(c[c.index("--task-args") + 1])
        assert task == {
            "path": "packages/backtest/scripts/reproduce_studies.py",
            "args": ["run", "--studies", s],
        }


def test_queued_rows_declare_one_output_so_the_queue_never_runs_two_at_once(world, monkeypatch):
    calls = _queued(world, monkeypatch)
    assert m.main(["queue", "--studies", "item75", "item90"]) == 0
    outputs = {c[c.index("--output") + 1] for c in calls}
    assert outputs == {str(m.results_dir() / "reproduce" / "latest.json")}


def test_queue_defaults_to_the_sample_and_says_which_rows_it_could_not_add(world, monkeypatch, capsys):
    calls = _queued(world, monkeypatch, refuse={"item59"})
    assert m.main(["queue"]) == 1
    assert [c[c.index("--step") + 1] for c in calls] == list(m.SAMPLE)
    said = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert said["refused"] == {"item59": "already queued"} and "item57" in said["queued"]


def test_the_last_line_names_each_study_with_its_status(world, monkeypatch, capsys):
    _queue(world, "same")
    assert m.main(["run", "--studies", "item90"]) == 0
    said = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert said["studies"] == {"item90": "identical"}


# --------------------------------------------------------------------------- what becomes of a difference
def test_a_copy_of_the_runs_own_id_is_no_difference_and_another_runs_id_is(world):
    # Item 50 writes its run id again as `live_1400_run_id`, so it never read identical.
    _record(world, run_id="run-old", live_1400_run_id="run-old", item43_run_id="other-2")
    _queue(world, "own-ids")
    assert _run(world)["status"] == "identical"
    _record(world, run_id="run-old", live_1400_run_id="run-old", item43_run_id="other-1")
    out = _run(world)
    assert out["status"] == "differs" and out["moved"] == {"results.json": ["item43_run_id"]}
    # A copy that named another run when recorded, and names this one now, did change.
    _record(world, run_id="run-old", live_1400_run_id="run-older", item43_run_id="other-2")
    assert _run(world)["moved"] == {"results.json": ["live_1400_run_id"]}


@pytest.fixture
def on_main(world, monkeypatch):
    """The checkout is clean on main, and an engine correction explains any move."""
    pytest.importorskip("cherrypick.orchestrator.studyversion")
    monkeypatch.setattr(m, "restamp_refusal", lambda: None)
    _engine_world(world, "2026-11-21T01:18:39")
    return world


def _rerun(w):
    return m.reproduce("item90", db=w["db"], out_root=w["out"], python=sys.executable)


def _mean(w):
    return json.loads((w["folder"] / "results.json").read_text(encoding="utf-8"))["arms"]["A"]["mean"]


def test_an_explained_move_of_numbers_alone_is_recorded_with_the_old_folder_kept(on_main):
    before = _snapshot(on_main["folder"])
    _queue(on_main, "moved")
    out = _rerun(on_main)
    assert out["status"] == "rerecorded" and _mean(on_main) == 2
    assert _snapshot(Path(out["backup"])) == before, "the whole recorded folder is kept"
    assert (on_main["folder"] / "notes.md").read_text(encoding="utf-8") == "kept"
    assert _stamp(on_main)["stamped_at"][:10] > "2026-11-27", "the new result is stamped now"
    assert not list(m.aside_root().iterdir())
    assert _rerun(on_main)["status"] == "identical"


@pytest.mark.parametrize(
    "mode, why",
    [
        ("words", "more than numbers"),
        ("new-field", "more than numbers"),
        ("lost-field", "more than numbers"),
        ("moved", "step(s) kill"),
        ("moved", "not on"),
        ("moved", "uncommitted"),
        ("moved", "could not be stamped"),
    ],
)
def test_an_explained_move_that_is_not_safe_leaves_the_recorded_folder(on_main, monkeypatch, mode, why):
    before = _snapshot(on_main["folder"])
    _queue(on_main, mode)
    if "kill" in why:
        _queue(on_main, "same", step="kill", rid=2)
    if why in ("not on", "uncommitted"):
        said = {"not on": "HEAD is not on origin/main", "uncommitted": "uncommitted changes"}[why]
        monkeypatch.setattr(m, "restamp_refusal", lambda: said)
    if why == "could not be stamped":  # a malformed log must not lose the whole run's report
        monkeypatch.setattr(m, "_stamp_rerun", lambda *a: (_ for _ in ()).throw(ValueError("bad log")))
    out = _rerun(on_main)
    assert out["status"] == "expected" and why in out["rerecord_skipped"]
    assert _snapshot(on_main["folder"]) == before


@pytest.mark.parametrize(
    "mode, why", [("more-data", "more than numbers"), ("moved-two", "more than numbers")]
)
def test_a_moved_input_or_a_new_file_under_a_grown_script_log_is_not_recorded(
    on_main, monkeypatch, mode, why
):
    monkeypatch.setattr(m, "_corrections", lambda script: 1)
    before = _snapshot(on_main["folder"])
    _queue(on_main, mode)
    out = _rerun(on_main)
    assert out["status"] == "expected" and why in out["rerecord_skipped"]
    assert _snapshot(on_main["folder"]) == before


@pytest.mark.parametrize("key", ["inputs_moved", "older_fingerprint", "window_grew", "later_steps"])
def test_each_doubt_alone_stops_a_re_record(key):
    safe = {"only_numbers": True, "later_steps": []}
    assert m._not_only_numbers(safe) is None
    assert m._not_only_numbers({**safe, key: ["x"]}) is not None
    assert m._not_only_numbers({**safe, "only_numbers": False}) is not None


def test_a_step_before_the_study_does_not_hold_a_re_record(on_main):
    _queue(on_main, "same", step="smoke", rid=1)
    _queue(on_main, "moved", rid=2)
    assert _rerun(on_main)["status"] == "rerecorded"


#: What the fake study reaches: core's `bs` imports `rates`, and MEIC's replay is started by its name.
REACHING = """
if 0:
    from cherrypick.core import bs
RUNS = ["-m", "cherrypick.meic.replay"]
"""


def _put(w, rel: str, text: str = "X = 1\n") -> Path:
    p = w["repo"] / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def _reaching(w) -> None:
    _put(w, "packages/backtest/scripts/fake_item90.py", STUDY + REACHING)
    _put(w, "packages/core/cherrypick/core/bs.py", "from . import rates\n")
    _put(w, "packages/core/cherrypick/core/rates.py")
    _put(w, "packages/meic/src/cherrypick/meic/replay.py")


IN_REACH = [
    "packages/backtest/scripts/fake_item90.py",  # its own script
    "packages/core/cherrypick/core/rates.py",  # an import of an import
    "packages/core/cherrypick/core/new.py",  # any file of a package it reaches
    "packages/meic/src/cherrypick/meic/replay.py",  # a replay it starts by subprocess
    "packages/meic/config.example.json",  # a config falls back to its example
]
OUT_OF_REACH = [
    "packages/backtest/scripts/other_item91.py",  # another study
    "packages/earnings/src/cherrypick/earnings/live_loop.py",
    "packages/orchestrator/run.py",
    "packages/meic/tests/test_x.py",
    "packages/meic/docs/x.json",
    "docs/guide.md",
]


def _merge_midway(monkeypatch, change) -> None:
    """`change` lands after the study ran and before its re-run is settled."""
    real = m.compare_folders
    monkeypatch.setattr(m, "compare_folders", lambda *a: (change(), real(*a))[1])


@pytest.mark.parametrize("rel", IN_REACH)
def test_a_change_to_the_code_a_study_runs_on_while_it_ran_is_never_recorded(on_main, monkeypatch, rel):
    _reaching(on_main)
    _queue(on_main, "moved")
    path = on_main["repo"] / rel
    _merge_midway(
        monkeypatch, lambda: _put(on_main, rel, (path.read_text() if path.exists() else "") + "# new\n")
    )
    out = _rerun(on_main)
    assert out["status"] == "expected" and "changed while" in out["rerecord_skipped"] and _mean(on_main) == 1


@pytest.mark.parametrize("rel", OUT_OF_REACH)
def test_a_change_elsewhere_while_a_study_ran_does_not_touch_its_result(on_main, monkeypatch, rel):
    _reaching(on_main)
    _queue(on_main, "moved")
    _merge_midway(monkeypatch, lambda: _put(on_main, rel))
    out = _rerun(on_main)
    assert out["status"] == "rerecorded" and _mean(on_main) == 2


def test_a_study_whose_reach_cannot_be_read_runs_on_everything(on_main, monkeypatch):
    built = 'name = "x"\nMODULE = f"cherrypick.{name}"\n'
    _put(on_main, "packages/backtest/scripts/fake_item90.py", STUDY + built)
    _queue(on_main, "moved")
    _merge_midway(monkeypatch, lambda: _put(on_main, "packages/earnings/src/cherrypick/earnings/db.py"))
    assert "changed while" in _rerun(on_main)["rerecord_skipped"]


def test_an_unexplained_move_is_never_recorded_by_itself(world, monkeypatch):
    monkeypatch.setattr(m, "restamp_refusal", lambda: None)
    pytest.importorskip("cherrypick.orchestrator.studyversion")
    _queue(world, "moved")
    assert _run(world)["status"] == "differs"


def test_a_re_record_cut_short_is_put_back_whole(on_main, monkeypatch):
    before = _snapshot(on_main["folder"])
    _queue(on_main, "moved")

    def cut(*a):  # the power goes with the new files in place, before the one step that commits
        raise KeyboardInterrupt

    with monkeypatch.context() as mp:
        mp.setattr(Path, "rename", _rename_but(m.aside_root() / "item90", cut))
        mp.setattr(m, "_put_back", lambda *a: None)  # nor does this process put anything back
        with pytest.raises(KeyboardInterrupt):
            _rerun(on_main)
    assert _mean(on_main) == 2
    assert m.recover() == ["item90"] and _snapshot(on_main["folder"]) == before


def test_a_re_record_cut_after_its_commit_is_the_new_result_with_a_whole_backup(on_main, monkeypatch):
    before = _snapshot(on_main["folder"])
    _queue(on_main, "moved")

    def cut(*a, **kw):  # the power goes before the re-run's own record is written
        raise KeyboardInterrupt

    with monkeypatch.context() as mp:
        mp.setattr(m, "write_json_atomic", cut)
        with pytest.raises(KeyboardInterrupt):
            _rerun(on_main)
    assert m.recover() == [] and _mean(on_main) == 2
    assert _snapshot(on_main["out"] / "item90.recorded") == before
    assert _rerun(on_main)["status"] == "identical"


def _rename_but(path, cut):
    real = Path.rename
    return lambda self, to: cut() if self == path else real(self, to)


def _decide(world, capsys, mode="flip"):
    """A `run` whose verdict flips: its exit and the last line the queue reads."""
    _queue(world, mode)
    code = m.main(["run", "--studies", "item90"])
    return code, json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def test_a_changed_verdict_is_the_owners_even_when_explained(on_main, capsys):
    before = _snapshot(on_main["folder"])
    code, said = _decide(on_main, capsys)
    assert code == 1 and said["studies"] == {"item90": "needs_decision"}
    assert said["error"] == "needs your decision: item90: A fail to pass"
    assert said["decision"]["item90"]["said"] == "A fail to pass"
    assert _snapshot(on_main["folder"]) == before


def test_the_flips_are_read_past_the_paths_the_report_lists():
    moves = {f"n{i:02}": i for i in range(m.MAX_PATHS + 5)}
    a = {**moves, "zz": {"ok": False}}
    b = {**{k: v + 1 for k, v in moves.items()}, "zz": {"ok": True}}
    assert [x[0] for x in m._moves(a, b) if m._judged(*x)] == ["zz.ok"]


@pytest.mark.parametrize(
    "path, was, now, judged",
    [
        ("arms.A.verdict", "fail", "pass", True),
        ("arms.A.checks.holm", False, True, True),
        ("arms.A.checks.t", 1.0, 2.0, False),
        ("arms.A.why", "t under the bar", "t over the bar", False),
        ("verdict.B", m._GONE, "pass", True),
    ],
)
def test_what_counts_as_a_judgement(path, was, now, judged):
    assert m._judged(path, was, now) is judged


def _row(w, rid, status="failed", result=None, dismissed=None):
    conn = sqlite3.connect(w["db"])
    conn.execute(
        "INSERT INTO tasks (id, study, step, kind, status, result, dismissed_at)"
        " VALUES (?, 'reproduce', 'item90', 'script', ?, ?, ?)",
        (rid, status, json.dumps(result), dismissed),
    )
    conn.commit()
    conn.close()


def test_a_re_run_the_owner_turned_down_is_not_asked_about_again(on_main, capsys):
    _, said = _decide(on_main, capsys)
    _row(on_main, 10, result={"decision": said["decision"]}, dismissed="2026-12-24T09:00:00")
    assert m.main(["run", "--studies", "item90"]) == 0
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["studies"] == {"item90": "kept"}
    code, said = _decide(on_main, capsys, mode="flip-again")  # other numbers: another question
    assert code == 1 and said["studies"] == {"item90": "needs_decision"}


@pytest.fixture
def dismissals(monkeypatch):
    calls, real = [], m.subprocess.run

    def fake(argv, **kw):
        if "queue-dismiss" in argv:
            calls.append(argv)
            return type("Done", (), {"returncode": 0, "stdout": "{}", "stderr": ""})()
        return real(argv, **kw)

    monkeypatch.setattr(m.subprocess, "run", fake)
    return calls


def test_accept_records_the_kept_re_run_and_sets_its_row_aside(on_main, capsys, dismissals):
    before = _snapshot(on_main["folder"])
    _decide(on_main, capsys)
    _row(on_main, 10)
    assert m.main(["accept", "--study", "item90"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["row"] == 10 and "register" in said and _snapshot(Path(said["backup"])) == before
    now = json.loads((on_main["folder"] / "results.json").read_text(encoding="utf-8"))
    assert now["verdict"] == {"A": "pass"} and _stamp(on_main)["stamped_at"][:10] > "2026-11-27"
    assert (on_main["folder"] / "report.md").read_text() == "new report", "all the run wrote, not only JSON"
    assert dismissals[0][dismissals[0].index("--task-id") + 1] == "10"
    assert m.main(["accept", "--study", "item90"]) == 1, "once"


def _another_kept(world, at, **over):
    """A later kept re-run than the one a row asked about, holding other figures."""
    first = next((m.results_dir() / "reproduce").glob("*/item90/reproduce-entry.json")).parent
    later = m.results_dir() / "reproduce" / at / "item90"
    shutil.copytree(first, later)
    doc = json.loads((later / "results.json").read_text(encoding="utf-8"))
    doc["arms"]["A"]["mean"] = 99
    (later / "results.json").write_text(json.dumps(doc), encoding="utf-8")
    entry = json.loads((later / m.ENTRY).read_text(encoding="utf-8"))
    (later / m.ENTRY).write_text(json.dumps({**entry, "digest": "other", **over}), encoding="utf-8")


def test_accept_records_the_re_run_the_row_asked_about_not_a_later_one(on_main, capsys, dismissals):
    os.utime(on_main["folder"] / "notes.md", (1, 1))  # there long before the run
    _, said = _decide(on_main, capsys)
    _row(on_main, 10, result={"decision": said["decision"]})
    _another_kept(on_main, "99990101-000000")
    assert m.main(["accept", "--study", "item90"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["rerun"] != "99990101-000000" and out["flips"] == "A fail to pass" and _mean(on_main) == 1
    assert out["not_rewritten"] == ["notes.md"]


def test_with_no_row_asking_accept_passes_over_a_worktrees_run(on_main, capsys, dismissals):
    _decide(on_main, capsys)
    _another_kept(on_main, "99990101-000000", unstamped="HEAD is not on origin/main")
    assert m.main(["accept", "--study", "item90"]) == 0
    assert _mean(on_main) == 1 and dismissals == []


def test_a_declined_re_run_can_still_be_accepted(on_main, capsys, dismissals):
    _, said = _decide(on_main, capsys)
    _row(on_main, 10, result={"decision": said["decision"]}, dismissed="2026-12-24T09:00:00")
    assert m.main(["run", "--studies", "item90"]) == 0  # kept
    capsys.readouterr()
    assert m.main(["accept", "--study", "item90"]) == 0


@pytest.mark.parametrize("change", ["recorded", "code", "copy", "nothing kept"])
def test_accept_refuses_a_re_run_that_no_longer_stands(on_main, capsys, dismissals, change):
    if change != "nothing kept":
        _decide(on_main, capsys)
    if change == "recorded":
        _record(on_main, arms={"A": {"mean": 7}})
    if change == "code":
        script = on_main["repo"] / "packages/backtest/scripts/fake_item90.py"
        script.write_text(STUDY + "# changed\n", encoding="utf-8")
    if change == "copy":
        next((m.results_dir() / "reproduce").glob("*/item90/report.md")).unlink()
    before = _snapshot(on_main["folder"])
    assert m.main(["accept", "--study", "item90"]) == 1
    assert not json.loads(capsys.readouterr().out)["ok"]
    assert _snapshot(on_main["folder"]) == before and dismissals == []


def _git(w, *a) -> str:
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    done = subprocess.run(["git", "-C", str(w["repo"]), *who, *a], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _commit(w, rel: str, text: str) -> str:
    _put(w, rel, text)
    _git(w, "add", "-A")
    _git(w, "commit", "-qm", rel)
    return _git(w, "rev-parse", "HEAD")


@pytest.fixture
def refused_before(on_main, monkeypatch, capsys):
    """A kept re-run of a changed verdict, set down as run on moving code by the check that read every
    package: what `accept` reads again. Its checkout is a real repository."""
    _reaching(on_main)
    _git(on_main, "init", "-q")
    start = _commit(on_main, "docs/start.md", "start")
    monkeypatch.setattr(m, "_head", lambda: start)
    _decide(on_main, capsys)
    entry = next((m.results_dir() / "reproduce").glob("*/item90/reproduce-entry.json"))
    for stamp in entry.parent.glob("*.version.json"):
        stamp.unlink()

    def rewrite(**over):
        doc = {**json.loads(entry.read_text(encoding="utf-8")), "unstamped": m.CODE_CHANGED, **over}
        entry.write_text(json.dumps({k: v for k, v in doc.items() if v is not None}), encoding="utf-8")

    rewrite()
    assert json.loads(entry.read_text(encoding="utf-8"))["started"] == start
    return {**on_main, "rewrite": rewrite, "start": start}


def _accepts(capsys) -> bool:
    code = m.main(["accept", "--study", "item90"])
    said = json.loads(capsys.readouterr().out)
    assert said["ok"] == (code == 0)
    return said["ok"]


def test_accept_takes_a_refused_re_run_whose_own_code_never_moved(refused_before, capsys, dismissals):
    for rel in OUT_OF_REACH:
        _commit(refused_before, rel, "Y = 2\n")
    assert _accepts(capsys)
    now = json.loads((refused_before["folder"] / "results.json").read_text(encoding="utf-8"))
    assert now["verdict"] == {"A": "pass"}
    assert _stamp(refused_before)["stamped_at"][:10] > "2026-11-27", "stamped as it is recorded"


@pytest.mark.parametrize("rel", IN_REACH)
def test_accept_refuses_a_re_run_whose_own_code_moved(refused_before, capsys, dismissals, rel):
    path = refused_before["repo"] / rel
    _commit(refused_before, rel, (path.read_text(encoding="utf-8") if path.exists() else "") + "# new\n")
    before = _snapshot(refused_before["folder"])
    assert not _accepts(capsys)
    assert _snapshot(refused_before["folder"]) == before and dismissals == []


def test_accept_refuses_a_change_put_back_since(refused_before, capsys, dismissals):
    rel = "packages/core/cherrypick/core/rates.py"
    _commit(refused_before, rel, "X = 2\n")
    _commit(refused_before, rel, "X = 1\n")
    assert _git(refused_before, "diff", "--name-only", refused_before["start"], "HEAD") == ""
    assert not _accepts(capsys)


def test_accept_reads_what_a_merge_brought_in(refused_before, capsys, dismissals):
    main = _git(refused_before, "rev-parse", "--abbrev-ref", "HEAD")
    _git(refused_before, "checkout", "-qb", "side")
    _commit(refused_before, "packages/core/cherrypick/core/rates.py", "X = 2\n")
    _git(refused_before, "checkout", "-q", main)
    _commit(refused_before, "docs/other.md", "x")
    _git(refused_before, "merge", "-q", "--no-ff", "-m", "merge", "side")
    assert not _accepts(capsys)


@pytest.mark.parametrize(
    "over", [{"started": None}, {"started": "0" * 40}, {"unstamped": "this checkout has uncommitted changes"}]
)
def test_accept_refuses_when_the_code_it_ran_on_cannot_be_told(refused_before, capsys, dismissals, over):
    refused_before["rewrite"](**over)
    (m.results_dir() / "reproduce" / "latest.json").unlink()
    assert not _accepts(capsys)


def test_a_re_run_kept_before_its_start_was_reads_it_from_its_own_report_only(
    refused_before, capsys, dismissals
):
    refused_before["rewrite"](started=None)
    path = m.results_dir() / "reproduce" / "latest.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["studies"]["item90"]["commit"] == refused_before["start"]
    path.write_text(json.dumps({**report, "at": "another run"}), encoding="utf-8")
    assert not _accepts(capsys)
    path.write_text(json.dumps(report), encoding="utf-8")
    assert _accepts(capsys)
