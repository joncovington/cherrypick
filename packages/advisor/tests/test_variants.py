"""Variants of a saved automation (#1548): the brief is built by whitelist so no run figure reaches the
model, a reply becomes a write-once batch whose refusals say why, and a change that only scales
exposure is refused."""

from __future__ import annotations

import ast
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import fakes
import pytest

from cherrypick.advisor import __main__ as cli
from cherrypick.advisor import paths, variants

ARMS_SOURCE = (
    Path(__file__).resolve().parents[2] / "automations" / "src" / "cherrypick" / "automations" / "arms.py"
)
#: A figure planted wherever a run's result could ride along. It must never reach the brief.
FIGURE = 98765.4321


def _leg(name, action, side, qty=1, **strike):
    return {"name": name, "action": action, "qty": qty, "side": side, "strike": strike}


ARM = {
    "name": "fly-1000",
    "symbol": "SPX",
    "group": "default",
    "enabled": True,
    "register": {"item": 75, "verdict": "failed"},
    "note": f"made {FIGURE} last year",
    "budget": FIGURE,
    "expiry": {"kind": "dte", "days": 0},
    "entry": {"kind": "time", "at": "10:00", "window": 5},
    "weekdays": [0, 2, 4],
    "legs": [
        _leg("short_put", "sell", "P", rule="prev_close", points=0.01),
        _leg("short_call", "sell", "C", rule="same_as", leg="short_put"),
        _leg("long_put", "buy", "P", rule="from_leg", leg="short_put", points=-10),
        _leg("long_call", "buy", "C", rule="from_leg", leg="short_call", points=10),
    ],
    "gates": [{"gate": "bid_ask", "max": 2.0}],
    "size": {"max_risk": 250, "minimum": 1},
    "limits": {"max_open": 1, "per_day": 1},
    "exit": {},
}


def _inputs(**over):
    doc = {
        "automation": "fly-1000",
        "run": "builder-fly-1000-2611161730",
        "split": "2025-08-01",
        "arm": ARM,
        "trades": [{"session": "2025-01-02", "net": FIGURE}],
        "schema": {"fields": {"exit": "profit target, stops, time exit", "budget": f"{FIGURE}", "legs": 7}},
        "covered": {
            "grid": [
                {
                    "axis": "profit_target_pct",
                    "values": [25, 50, 75],
                    "words": "profit target",
                    "mean": FIGURE,
                },
                {"axis": "stop_credit_multiple", "values": [1, FIGURE], "words": "credit stop"},
            ],
            "ideas": [
                {
                    "dim": "vix",
                    "bins": ["under 15", "15-20"],
                    "words": "VIX at the prior close",
                    "uplift": FIGURE,
                },
                {"dim": "gap", "bins": ["down 1%", FIGURE], "words": "the opening gap"},
            ],
        },
        "register": [
            {
                "title": "fly-1000: stop 2x",
                "status": "failed",
                "side": "exit",
                "mechanism": "chop",
                "outcome": f"+${FIGURE}",
                "expected": FIGURE,
                "sample": f"{FIGURE} sessions",
                "net": FIGURE,
            },
            {"title": "fly-1000: no title status", "status": f"{FIGURE}"},
        ],  # fmt: skip
        "earlier": [
            {
                "batch": "variants-fly-1000-2611200900",
                "variants": [
                    {
                        "name": "later-entry",
                        "diff": {"entry": {"at": "11:00"}, "size": {"contracts": 9}},
                        "hypothesis": "less morning noise",
                        "verdict": "failed",
                        "gain": FIGURE,
                    },
                    {
                        "name": "odd-verdict",
                        "diff": {"weekdays": [1]},
                        "hypothesis": "x",
                        "verdict": f"{FIGURE}",
                    },
                ],
            },
        ],  # fmt: skip
    }
    doc.update(over)
    return doc


def _reply(variants_list, ideas=()):
    return "Here are mine:\n" + json.dumps({"variants": list(variants_list), "ideas": list(ideas)})


def _v(name, diff, hypothesis="should raise the net"):
    return {"name": name, "diff": diff, "hypothesis": hypothesis}


# --------------------------------------------------------------------------- the brief
def test_no_figure_from_a_run_reaches_the_brief_wherever_the_inputs_carry_one():
    out = variants.canonical(variants.brief(_inputs()))
    assert "98765" not in out


def test_the_brief_keeps_the_settings_the_menus_and_what_was_tried():
    b = variants.brief(_inputs())
    assert b["arm"]["legs"] == ARM["legs"] and b["arm"]["size"] == ARM["size"]
    assert not {"note", "register", "group", "enabled", "budget"} & set(b["arm"])
    assert b["schema"] == {"exit": "profit target, stops, time exit"}
    assert b["covered"]["grid"] == [
        {"axis": "profit_target_pct", "words": "profit target", "values": [25, 50, 75]},
        {"axis": "stop_credit_multiple", "words": "credit stop"},
    ], "a list holding anything but menu entries is dropped whole"
    assert b["covered"]["ideas"][1] == {"dim": "gap", "words": "the opening gap"}, "bins are names only"
    assert [r["title"] for r in b["tried"]["register"]] == ["fly-1000: stop 2x"]
    assert set(b["tried"]["register"][0]) == {"title", "status", "side", "mechanism"}
    earlier = b["tried"]["earlier"]
    assert earlier[0]["diff"] == {"entry": {"at": "11:00"}}, "a protected key of an earlier change is dropped"
    assert earlier[1]["verdict"] == "untested", "only a verdict word passes"
    assert b["reply"]["batch_size"] == variants.BATCH_SIZE and "size" in b["protected"]


@pytest.mark.parametrize(
    "over, words",
    [
        ({"split": "soon"}, "split"),
        ({"automation": "Fly 1000"}, "automation"),
        ({"arm": {**ARM, "name": "other"}}, "not the automation"),
        ({"run": ""}, "run"),
    ],
)
def test_inputs_that_cannot_name_one_run_of_one_automation_are_refused(over, words):
    with pytest.raises(variants.InputsError, match=words):
        variants.brief(_inputs(**over))


# --------------------------------------------------------------------------- admitting a reply
def _admit(raw):
    return variants.admit(
        raw, variants.brief(_inputs()), model="strong", model_id="m-1", at="2026-11-29T10:00:00"
    )


def test_each_variant_is_admitted_with_a_stable_id_or_refused_with_its_reason():
    doubled = [{**leg, "qty": 2} for leg in ARM["legs"]]
    ratio = [{**leg, "qty": 2} if leg["name"] == "short_put" else leg for leg in ARM["legs"]]
    batch = _admit(
        _reply(
            [
                _v("later-entry", {"entry": {"at": "11:00"}}),
                _v("bigger", {"size": {"max_risk": 500}}),
                _v("odd-key", {"colour": "red"}),
                _v("same", {"entry": {"at": "10:00"}}),
                _v("later-again", {"entry": {"at": "11:00"}}),
                _v("later-entry", {"weekdays": [1]}),
                _v("twice", {"legs": doubled}),
                _v("Bad Name", {"weekdays": [1]}),
                _v("silent", {"weekdays": [1]}, hypothesis=" "),
                _v("ratio", {"legs": ratio}),
            ]
        )
    )
    assert [(p["id"], p["name"]) for p in batch["proposals"]] == [("v1", "later-entry"), ("v2", "ratio")]
    assert batch["proposals"][0]["arm"]["entry"] == {"kind": "time", "at": "11:00", "window": 5}
    assert {r["name"]: r["reason"] for r in batch["refused"]} == {
        "bigger": "protected_key:size",
        "odd-key": "unknown_key:colour",
        "same": "no_change",
        "later-again": "duplicate_in_batch",
        "later-entry": "duplicate_name",
        "twice": "scales_exposure",
        "Bad Name": "bad_name",
        "silent": "no_hypothesis",
    }
    assert batch["error"] is None and variants.intact(batch)


def test_more_of_every_leg_is_refused_whatever_else_changes_and_in_either_spelling():
    doubled = [{**leg, "qty": 2} for leg in ARM["legs"]]
    batch = _admit(
        _reply(
            [
                _v("twice-later", {"legs": doubled, "entry": {"at": "11:00"}}),
                _v(
                    "twice-wider",
                    {"legs": [{**doubled[0], "strike": {"rule": "prev_close", "points": 5}}, *doubled[1:]]},
                ),
                _v("same-qty", {"legs": [{**leg, "qty": 1} for leg in ARM["legs"]], "weekdays": [1]}),
            ]
        )
    )
    assert {r["name"]: r["reason"] for r in batch["refused"]} == {
        "twice-later": "scales_exposure",
        "twice-wider": "scales_exposure",
    }
    assert [p["name"] for p in batch["proposals"]] == ["same-qty"], "a multiple of 1 is no scaling"
    older = {
        "legs": [
            {"name": "p", "right": "P", "side": -1, "strike": {}},
            {"name": "c", "right": "C", "side": 1, "strike": {}},
        ]
    }
    scaled = {"legs": [{**older["legs"][0], "side": -3}, {**older["legs"][1], "side": 3}]}
    assert variants._scales_exposure(older, scaled) and not variants._scales_exposure(older, older)


@pytest.mark.parametrize(
    "diff, reason",
    [
        ({"legs": None}, "removes_required:legs"),
        ({"entry": None}, "removes_required:entry"),
        ({"legs": "x"}, "bad_shape:legs"),
        ({"legs": []}, "bad_shape:legs"),
        ({"weekdays": {"mon": True}}, "bad_shape:weekdays"),
        ({"exit": 3}, "bad_shape:exit"),
    ],
)
def test_a_change_that_leaves_the_automation_unable_to_run_is_refused(diff, reason):
    batch = _admit(_reply([_v("broken", diff)]))
    assert batch["refused"] == [{"index": 0, "name": "broken", "reason": reason}] and not batch["proposals"]


def test_every_patchable_key_has_a_shape():
    assert set(variants.SHAPES) == set(variants.PATCHABLE) and set(variants.REQUIRED) <= set(
        variants.PATCHABLE
    )


def test_a_batch_admits_at_most_its_size_and_says_so_of_the_rest():
    many = [_v(f"day-{d}", {"weekdays": [d]}) for d in range(5)] + [_v("window", {"entry": {"window": 10}})]
    batch = _admit(_reply(many))
    assert [p["id"] for p in batch["proposals"]] == ["v1", "v2", "v3", "v4", "v5"]
    assert batch["refused"] == [{"index": 5, "name": "window", "reason": "over_batch_size"}]


def test_a_merge_patch_merges_objects_replaces_lists_and_removes_on_null():
    patched = variants.merge_patch(
        ARM, {"entry": {"window": None, "at": "11:00"}, "weekdays": [1], "gates": None}
    )
    assert patched["entry"] == {"kind": "time", "at": "11:00"} and patched["weekdays"] == [1]
    assert "gates" not in patched and ARM["gates"], "the base is never changed"


def test_ideas_are_kept_as_text_and_an_unreadable_reply_is_a_batch_with_its_error():
    batch = _admit(
        _reply([], ideas=[{"title": "a put hedge", "text": "add a far put"}, {"title": "no text"}])
    )
    assert batch["ideas"] == [{"title": "a put hedge", "text": "add a far put"}] and not batch["proposals"]
    broken = _admit("I could not think of any.")
    assert broken["error"].startswith("no readable reply") and not broken["proposals"]
    assert variants.intact(broken)


def test_an_edited_batch_is_no_longer_intact():
    batch = _admit(_reply([_v("later-entry", {"entry": {"at": "11:00"}})]))
    batch["proposals"][0]["arm"]["entry"]["at"] = "12:00"
    assert not variants.intact(batch)


def test_every_automation_key_is_either_patchable_or_protected():
    """The advisor cannot import the automations package (core is its only dependency), so it reads
    the schema's key set from the source: a key added there must be classified here."""
    tree = ast.parse(ARMS_SOURCE.read_text(encoding="utf-8"))
    top = next(
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "TOP_KEYS" for t in n.targets)
    )
    keys = set(ast.literal_eval(top))
    assert set(variants.PATCHABLE) | set(variants.PROTECTED) == keys
    assert not set(variants.PATCHABLE) & set(variants.PROTECTED)


# --------------------------------------------------------------------------- the CLI
STAMP = "2611291000"


def _cli(capsys, *argv: str) -> tuple[int, dict]:
    code = cli.main(list(argv))
    return code, json.loads(capsys.readouterr().out)


def test_the_cli_writes_brief_raw_and_batch_once_each_and_only_in_its_own_store(tmp_home, capsys):
    inputs = tmp_home / "inputs.json"
    inputs.write_text(json.dumps(_inputs()), encoding="utf-8")
    raw = tmp_home / "reply.txt"
    raw.write_text(_reply([_v("later-entry", {"entry": {"at": "11:00"}})]), encoding="utf-8")
    other = tmp_home / "other-reply.txt"
    other.write_text(_reply([_v("other", {"weekdays": [1]})]), encoding="utf-8")

    def brief(stamp=STAMP):
        return _cli(capsys, "variant-brief", "--inputs", str(inputs), "--stamp", stamp)

    def admit(*extra, reply=raw):
        return _cli(
            capsys, "variant-admit", "--automation", "fly-1000", "--stamp", STAMP, "--raw", str(reply), *extra
        )

    before = fakes.snapshot(tmp_home)
    code, out = admit()
    assert code == 1 and "build it first" in out["error"]
    code, out = brief()
    assert code == 0 and Path(out["brief"]).name == f"variants-fly-1000-{STAMP}.brief.json"
    assert "98765" not in Path(out["brief"]).read_text(encoding="utf-8")
    assert brief()[1]["error"].endswith("write-once")
    assert brief("26112910")[1]["error"] == "stamp must be YYMMDDHHMM"
    code, out = admit("--model", "strong", "--model-id", "m-1")
    assert code == 0 and out["proposals"] == [{"id": "v1", "name": "later-entry"}]
    first = raw.read_text(encoding="utf-8")
    assert admit(reply=other)[1]["error"].endswith("write-once")

    batch = json.loads(paths.variant_path("fly-1000", STAMP, "batch").read_text(encoding="utf-8"))
    kept = paths.variant_path("fly-1000", STAMP, "raw").read_text(encoding="utf-8")
    assert batch["model_id"] == "m-1" and batch["run"] == "builder-fly-1000-2611161730"
    assert variants.intact(batch) and kept == first, "a refused second admit leaves the kept reply alone"
    assert batch["raw_sha256"] == hashlib.sha256(kept.encode("utf-8")).hexdigest(), (
        "the raw kept is the one admitted"
    )
    after = fakes.snapshot(tmp_home)
    touched = {r for r in after if before.get(r) != after[r]}
    assert touched and all(Path(r).parts[:3] == ("data", "advisor", "variants") for r in touched), touched
    assert not [r for r in after if r.endswith(".tmp")], "no temporary file is left behind"


def test_write_once_loses_to_a_file_already_there_and_leaves_no_temporary(tmp_path):
    """The exists check in each verb is only a fast answer: two calls that pass it together still
    race for the name, and only one may place its file."""
    target = tmp_path / "variants" / "x.json"
    assert cli._write_once(target, {"a": 1}) is True
    assert cli._write_once(target, {"a": 2}) is False
    assert json.loads(target.read_text(encoding="utf-8")) == {"a": 1}
    assert [p.name for p in target.parent.iterdir()] == ["x.json"]


def test_a_brief_changed_after_it_was_built_is_refused_at_admit(tmp_home, capsys):
    inputs = tmp_home / "inputs.json"
    inputs.write_text(json.dumps(_inputs()), encoding="utf-8")
    raw = tmp_home / "reply.txt"
    raw.write_text(_reply([_v("later-entry", {"entry": {"at": "11:00"}})]), encoding="utf-8")
    assert _cli(capsys, "variant-brief", "--inputs", str(inputs), "--stamp", STAMP)[0] == 0
    path = paths.variant_path("fly-1000", STAMP, "brief")
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["arm"]["weekdays"] = [3]
    path.write_text(json.dumps(doc), encoding="utf-8")
    code, out = _cli(capsys, "variant-admit", "--automation", "fly-1000", "--stamp", STAMP, "--raw", str(raw))
    assert code == 1 and out["error"].endswith("was changed after it was built")
    assert not paths.variant_path("fly-1000", STAMP, "batch").exists()


def test_a_verb_prints_one_json_object_and_nothing_else(tmp_home):
    """One real process: the script that calls these verbs parses stdout whole."""
    argv = [
        sys.executable,
        "-m",
        "cherrypick.advisor",
        "variant-brief",
        "--inputs",
        "nowhere.json",
        "--stamp",
        "1",
    ]
    proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert proc.returncode == 1 and json.loads(proc.stdout) == {
        "ok": False,
        "error": "stamp must be YYMMDDHHMM",
    }


# --------------------------------------------------------------------------- the backtest's side
SHARED = Path(__file__).resolve().parents[2] / "backtest" / "tests" / "fixtures" / "advisor_variants"


@pytest.mark.skipif(not SHARED.is_dir(), reason="the backtest's shared fixture is not in this checkout")
def test_the_advisor_still_makes_the_brief_and_batch_the_backtest_replays():
    """The backtest's replay is tested on this brief and batch (`backtest/tests/test_variantgrid.py`);
    a change to either shape fails here first."""
    inputs = json.loads((SHARED / "inputs.json").read_text(encoding="utf-8"))
    brief = variants.brief(inputs)
    assert brief == json.loads((SHARED / "brief.json").read_text(encoding="utf-8"))
    raw = (SHARED / "reply.txt").read_text(encoding="utf-8").removesuffix("\n")
    batch = variants.admit(raw, brief, model="opus", model_id="claude-test", at="2026-11-29T12:00:00-05:00")
    assert batch == json.loads((SHARED / "batch.json").read_text(encoding="utf-8"))
