"""Compare › studies' orchestrator command (`studycompare`, `study-compare`): the backtest stubbed,
invented register rows and figures only."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from cherrypick import cli
from cherrypick.orchestrator import ideaqueue, studycompare


def _row(study, **kw):
    return {
        "study": study,
        "id": int(study[4:]),
        "title": f"{study} title",
        "status": "rejected",
        "outcome": "failed every arm",
        "card": {"hypothesis": f"{study} hypothesis"},
        "results": [
            {
                "name": "results.json",
                "path": f"/r/{study}/results.json",
                "version": {"stale": kw.pop("stale", False)},
            }
        ],
        **kw,
    }


ROWS = [_row("item7"), _row("item8", holdout_seen=True)]
COLUMNS = [
    {
        "key": "c0",
        "from": "2020-01-01",
        "through": "2020-12-31",
        "judged": ["item8"],
        "reported": [],
        "whole": False,
    },
    {
        "key": "c1",
        "from": "2021-01-01",
        "through": "2021-12-31",
        "judged": ["item8"],
        "reported": [],
        "whole": False,
    },
    {
        "key": "c2",
        "from": "2022-01-01",
        "through": "2022-12-31",
        "judged": ["item7"],
        "reported": [],
        "whole": False,
    },
    {"key": "c3", "from": "2020-01-01", "through": "2022-12-31", "judged": [], "reported": [], "whole": True},
]


def _cells(kind):
    return [{"column": c["key"], "kind": kind, "n": 40} for c in COLUMNS]


def _answer(argv):
    if "--ids" not in argv:
        return {
            "ok": True,
            "studies": [
                {"study": "item7", "comparable": True},
                {"study": "item8", "comparable": False, "why": "no rows file"},
            ],
        }
    return {
        "ok": True,
        "fill": argv[argv.index("--fill") + 1],
        "columns": COLUMNS,
        "studies": [
            {
                "study": "item7",
                "comparable": True,
                "splits": [],
                "windows": [
                    {
                        "key": "judged",
                        "from": "2022-01-01",
                        "through": "2022-12-31",
                        "judged": True,
                        "part": 0,
                    }
                ],
                "arms": [{"arm": "hold", "verdict": "fail", "why": "failed", "cells": _cells("reading")}],
            },
            {
                "study": "item8",
                "comparable": True,
                "splits": ["2021-01-01"],
                "windows": [
                    {
                        "key": "design",
                        "from": "2020-01-01",
                        "through": "2020-12-31",
                        "judged": True,
                        "part": 0,
                    },
                    {
                        "key": "holdout1",
                        "from": "2021-01-01",
                        "through": "2021-12-31",
                        "judged": True,
                        "part": 1,
                    },
                ],
                "arms": [{"arm": "hold", "verdict": "fail", "why": "failed", "cells": _cells("verdict")}],
            },
        ],
    }


class Spy:
    def __init__(self):
        self.calls = []

    def __call__(self, argv):
        self.calls.append(argv)
        return _answer(argv)


def test_the_comparison_carries_the_registers_words():
    spy = Spy()
    out = studycompare.compare(["item7", "item8"], "model", ROWS, spy)
    assert spy.calls == [
        ["read", "study-compare", "--ids", "item7,item8", "--fill", "model", "--design-only", "item8"]
    ]
    seven = out["studies"][0]
    assert (seven["title"], seven["hypothesis"], seven["status"]) == (
        "item7 title",
        "item7 hypothesis",
        "rejected",
    )
    assert seven["holdout_seen"] is False and seven["stale"] is False and seven["provisional"] is False
    assert [d["term"] for d in out["definitions"]][:3] == ["Capital bar", "Tail bar", "Delta bar"]


def test_a_seen_holdout_shows_its_design_part_only():
    out = studycompare.compare(["item7", "item8"], "model", ROWS, Spy())
    eight = out["studies"][1]
    assert [w["key"] for w in eight["windows"]] == ["design"]
    cells = {c["column"]: c for c in eight["arms"][0]["cells"]}
    assert cells["c0"]["kind"] == "verdict"
    assert all(
        cells[k] == {"column": k, "kind": "empty", "words": studycompare.SEEN_HOLDOUT} for k in ("c2", "c3")
    )
    # the holdout's own column goes: no kept window stands behind it
    assert [c["key"] for c in out["columns"]] == ["c0", "c2", "c3"]
    assert all("c1" not in {c["column"] for c in a["cells"]} for s in out["studies"] for a in s["arms"])


def test_a_closed_gate_withholds_licensed_picks_without_asking_the_backtest():
    spy = Spy()
    out = studycompare.compare(
        ["item7", "item8"], "model", ROWS, spy, licensed=lambda row: row["study"] == "item8"
    )
    assert out == {"ok": False, "error": studycompare.WITHHELD} and spy.calls == []


def test_the_list_form_gives_names_and_words_only_while_the_gate_is_closed():
    assert all(not s["comparable"] for s in studycompare.listing(ROWS, None)["studies"])
    spy = Spy()
    open_ = studycompare.listing([*ROWS, _row("item9")], spy)["studies"]
    assert [(s["study"], s["comparable"], s.get("why")) for s in open_] == [
        ("item7", True, None),
        ("item8", False, "no rows file"),
        ("item9", False, "no result"),
    ]


@pytest.mark.parametrize(
    ("picks", "fill", "error"),
    [
        (["item9"], "model", "no register row for study item9"),
        (["item7"], "bid", "fill is one of model, mid"),
        ([f"item{i}" for i in range(7)], "model", "pick 1 to 6 different studies"),
        (["item7", "item7"], "model", "pick 1 to 6 different studies"),
    ],
)
def test_bad_picks_are_refused_before_the_backtest(picks, fill, error):
    spy = Spy()
    assert studycompare.compare(picks, fill, ROWS, spy) == {"ok": False, "error": error} and spy.calls == []


def test_the_command_withholds_while_the_gate_is_closed(monkeypatch, capsys, tmp_path):
    from cherrypick.core import home as core_home

    spy = Spy()
    monkeypatch.setattr(core_home, "home", lambda: tmp_path)
    monkeypatch.setattr(cli, "_board", lambda cfg=None: ({"rows": ROWS}, None))
    monkeypatch.setattr(cli, "_licensed_while_closed", lambda: lambda path: path.startswith("/r/item8"))
    monkeypatch.setattr(ideaqueue, "_backtest", spy)
    with pytest.raises(SystemExit):
        cli.cmd_study_compare(SimpleNamespace(studies="item7,item8", fill="model"))
    assert json.loads(capsys.readouterr().out)["error"] == studycompare.WITHHELD and spy.calls == []
    cli.cmd_study_compare(SimpleNamespace(studies=None, fill="model"))
    assert json.loads(capsys.readouterr().out)["withheld"] is True and spy.calls == []
    monkeypatch.setattr(cli, "_licensed_while_closed", lambda: None)
    cli.cmd_study_compare(SimpleNamespace(studies="item7", fill="mid"))
    assert json.loads(capsys.readouterr().out)["ok"] and spy.calls[-1][-1] == "mid"


# --------------------------------------------------------------------------- slice 2
PAIR = {"kind": "across", "a": {"study": "item8", "arm": "hold"}, "b": {"study": "item7", "arm": "hold"}}
DETAIL = {
    "cumulative": [
        {"study": "item7", "arm": "hold", "points": [["2022-01-03", 100]], "judged": []},
        {"study": "item8", "arm": "hold", "points": [["2021-06-01", 900]], "judged": []},
    ],
    "pairs": [{**PAIR, "cells": []}],
    "bands": {"bands": [], "arms": [{"study": "item8", "arm": "hold", "groups": [{"band": "low", "n": 3}]}]},
    "filters": [{"child": "item8", "parent": "item7", "arms": []}],
    "years": {
        "years": [2021],
        "arms": [{"study": "item8", "arm": "hold", "cells": [{"year": 2021, "n": 1}]}],
    },
    "whole": [{"study": "item8", "arm": "hold", "trades": 9}],
}


class Echo(Spy):
    """The backtest, with or without echoing the design-only cut."""

    def __init__(self, echo):
        super().__init__()
        self.echo = echo

    def __call__(self, argv):
        out = super().__call__(argv)
        if "--ids" in argv:
            out = {**out, "detail": DETAIL}
            if self.echo:
                out["studies"] = [{**x, "cut_before": "2021-01-01"} if x["study"] == "item8" else x
                                  for x in out["studies"]]  # fmt: skip
        return out


def test_a_seen_holdouts_figures_go_when_the_backtest_does_not_echo_its_cut():
    kept = studycompare.compare(["item7", "item8"], "model", ROWS, Echo(True))["detail"]
    assert kept == DETAIL
    gone = studycompare.compare(["item7", "item8"], "model", ROWS, Echo(False))["detail"]
    words = {"study": "item8", "arm": "hold", "words": studycompare.SEEN_HOLDOUT}
    assert gone["cumulative"] == [DETAIL["cumulative"][0], words]
    assert gone["pairs"] == [] and gone["filters"] == []
    assert gone["bands"]["arms"] == [words] and gone["years"]["arms"] == [words] and gone["whole"] == [words]


def test_a_declared_parent_is_read_from_the_script_and_sent(tmp_path):
    script = tmp_path / "x_item8.py"
    script.write_text(
        'PARENT = {"study": "item7", "filter": {"measure": "prior_vix_close", "above": 18.0},'
        ' "words": "w"}\n',
        encoding="utf-8",
    )
    got = studycompare.read_parent(script)
    assert got == {"study": "item7", "filter": {"measure": "prior_vix_close", "above": 18.0}, "words": "w"}
    spy = Spy()
    studycompare.compare(
        ["item7", "item8"], "model", ROWS, spy, parent_of=lambda r: got if r["study"] == "item8" else None
    )
    argv = spy.calls[-1]
    assert json.loads(argv[argv.index("--parents") + 1]) == {"item8": got}
    for bad in (
        'PARENT = {"study": 8}',
        "PARENT = make()",
        'PARENT = {"study": "a", "filter": {"above": "x"}}',
        'PARENT = {"study": "a", "filter": {"measure": "prior_vix_close", "above": "18"}}',
        'PARENT = {"study": "a", "filter": {"measure": "prior_vix_close", "above": True}}',
        "X = 1",
    ):
        script.write_text(bad + "\n", encoding="utf-8")
        assert studycompare.read_parent(script) is None
    assert studycompare.read_parent(tmp_path / "missing.py") is None


def test_the_facts_are_counted_with_their_rules():
    bars = {"capital": {"verdict": "pass"}, "tail": {"verdict": "pass"}, "delta": {"verdict": "pass"}}
    no_delta = {
        "capital": {"verdict": "pass"},
        "tail": {"verdict": "pass"},
        "delta": {"verdict": "not applicable"},
    }
    studies = [
        {"study": "a", "comparable": True, "arms": [
            {"arm": "hold", "verdict": "pass", "failed": [], "cells": [
                {"kind": "reading", "bars": bars},
                {"kind": "reading", "bars": bars, "holm_ok": False},
                {"kind": "reading", "bars": no_delta},
                {"kind": "verdict", "bars": bars},
            ]},
            {"arm": "stop1", "verdict": "fail", "failed": ["delta"], "cells": [
                {"kind": "reading", "bars": {**bars, "tail": {"verdict": "fail"}}},
            ]},
            {"arm": "stop2", "verdict": "fail", "failed": ["capital", "delta"], "cells": []},
        ]},
        {"study": "b", "comparable": False},
    ]  # fmt: skip
    got = {f["key"]: (f["count"], f["of"]) for f in studycompare.facts(studies)}
    assert got == {"passed": (1, 3), "cleared": (2, 4), "delta_only": (1, 3)}
    assert all(f["rule"] and f["words"] for f in studycompare.facts(studies))


def test_the_definitions_name_the_new_figures():
    terms = [d["term"] for d in studycompare.DEFINITIONS]
    assert {"Paired difference", "Welch t", "VIX band", "p99 yearly drawdown"} <= set(terms)


# --------------------------------------------------------------------------- observations (slice 4)
NOT_HERE = "not replayed here"
OBS_COLS = [
    {
        "key": "c0",
        "from": "2019-01-01",
        "through": "2019-12-31",
        "judged": ["item20"],
        "reported": [],
        "whole": False,
    },
    {
        "key": "c1",
        "from": "2020-01-01",
        "through": "2020-12-31",
        "judged": [],
        "reported": ["item9200", "item9201"],
        "whole": False,
    },
    {
        "key": "c2",
        "from": "2021-01-01",
        "through": "2021-12-31",
        "judged": ["item21"],
        "reported": [],
        "whole": False,
    },
    {"key": "c3", "from": "2019-01-01", "through": "2021-12-31", "judged": [], "reported": [], "whole": True},
]
PASSING = {"capital": {"verdict": "pass"}, "tail": {"verdict": "pass"}, "delta": {"verdict": "pass"}}


def _c(key, kind, words=None):
    if kind == "empty":
        return {"column": key, "kind": "empty", "words": words}
    return {"column": key, "kind": kind, "n": 40, "bars": PASSING, "holm_ok": True}


def _win(key, start, through, judged):
    return {
        "key": key,
        "from": start,
        "through": through,
        "judged": judged,
        **({"part": 0} if judged else {}),
    }


def _verdict_study(name, judged_col, arms, *, c1=NOT_HERE):
    cols = {"c0": ("2019-01-01", "2019-12-31"), "c2": ("2021-01-01", "2021-12-31")}
    cells = {k: _c(k, "empty", "replayed for part of this window") for k in ("c0", "c1", "c2", "c3")}
    cells[judged_col] = _c(judged_col, "verdict")
    cells["c1"] = _c("c1", "empty", c1)
    return {
        "study": name,
        "comparable": True,
        "splits": [],
        "windows": [_win("judged", *cols[judged_col], True)],
        "arms": [
            {
                "arm": a,
                "verdict": "fail",
                "why": "failed",
                "failed": ["delta"],
                "baseline": a == "hold",
                "cells": [dict(cells[k]) for k in ("c0", "c1", "c2", "c3")],
            }
            for a in arms
        ],
    }


def _obs_study(
    name, replays, *, eligible=True, last="2020-11-20", first_split="2021-06-01", extra_reading=None
):
    arms = []
    for a in [*replays, "own"]:
        cells = [
            _c("c0", "empty", NOT_HERE),
            _c("c1", "reading"),
            _c("c2", "empty", NOT_HERE),
            _c("c3", "empty", "replayed for part of this window"),
        ]
        if extra_reading:
            cells[int(extra_reading[1])] = _c(extra_reading, "reading")
        arm = {
            "arm": a,
            "verdict": None,
            "why": None,
            "failed": [],
            "baseline": a in ("r_hold", "own"),
            "cells": cells,
        }
        if a in replays:
            ok = eligible if isinstance(eligible, bool) else eligible.get(a, True)
            arm["replays"] = {
                **replays[a],
                "eligible": ok,
                "why": None if ok else "not a comparable pick",
                "first_split": first_split,
                "last": last,
            }
        arms.append(arm)
    return {
        "study": name,
        "comparable": True,
        "splits": [],
        "windows": [_win("read", "2020-01-01", "2020-12-31", False)],
        "observation": {"replays": replays, "already_read": ""},
        "arms": arms,
    }


REPLAYS_20_21 = {
    "r_hold": {"study": "item20", "arm": "hold"},
    "r_stop1": {"study": "item20", "arm": "stop1"},
    "q_hold": {"study": "item21", "arm": "hold"},
}
OBS_ROWS = [
    _row("item20"),
    _row("item21"),
    _row("item22", holdout_seen=True),
    _row("item9200", status="observation"),
    _row("item9201", status="observation"),
]


def _detail(*studies):
    return {
        "cumulative": [{"study": s, "arm": "own", "points": [["2020-02-03", 100]]} for s in studies],
        "pairs": [],
        "bands": {"arms": []},
        "filters": [],
        "years": {"arms": []},
        "whole": [],
    }


def _run(studies, picks, fill="model"):
    reply = {
        "ok": True,
        "fill": fill,
        "columns": [dict(c) for c in OBS_COLS],
        "studies": studies,
        "detail": _detail(*[s["study"] for s in studies]),
    }
    return studycompare.compare(picks, fill, OBS_ROWS, lambda argv: json.loads(json.dumps(reply)))


def _arm_cells(out, study, arm):
    s = next(x for x in out["studies"] if x["study"] == study)
    a = next(x for x in s["arms"] if x["arm"] == arm)
    return {c["column"]: c for c in a["cells"]}


def _arms_of(out, study):
    return [a["arm"] for a in next(x for x in out["studies"] if x["study"] == study)["arms"]]


@pytest.mark.parametrize("fill", ["model", "mid"])
def test_a_replay_fills_the_arms_it_replays_when_both_studies_are_picked(fill):
    out = _run(
        [
            _verdict_study("item20", "c0", ["hold", "stop1"]),
            _verdict_study("item21", "c2", ["hold"]),
            _obs_study("item9200", REPLAYS_20_21),
        ],
        ["item20", "item21", "item9200"],
        fill,
    )
    for study, arm in (("item20", "hold"), ("item20", "stop1"), ("item21", "hold")):
        cell = _arm_cells(out, study, arm)["c1"]
        assert cell["kind"] == "reading" and cell["via"] == "item9200"
    assert _arms_of(out, "item9200") == ["own"]
    assert {c["key"]: c["observed"] for c in out["columns"]}["c1"] == ["item9200"]


def test_an_arm_whose_study_is_not_picked_stays_in_the_observations_rows():
    obs = _obs_study("item9200", REPLAYS_20_21, eligible={"q_hold": False})
    out = _run([_verdict_study("item20", "c0", ["hold", "stop1"]), obs], ["item20", "item9200"])
    assert _arms_of(out, "item9200") == ["q_hold", "own"]
    assert _arm_cells(out, "item20", "hold")["c1"]["via"] == "item9200"


def test_with_neither_study_picked_the_replay_is_its_own_group():
    out = _run([_obs_study("item9200", REPLAYS_20_21, eligible=False)], ["item9200"])
    assert _arms_of(out, "item9200") == ["r_hold", "r_stop1", "q_hold", "own"]
    assert {c["key"]: c["observed"] for c in out["columns"]}["c1"] == ["item9200"]


@pytest.mark.parametrize(
    "words",
    [
        "replayed for part of this window",
        "not read by its verdict",
        "this study recorded the model fill only",
        studycompare.SEEN_HOLDOUT,
    ],
)
def test_guard_only_not_replayed_here_is_filled(words):
    # Guard 10. Mutant: fill any `empty` cell; these then carry `via`.
    out = _run(
        [_verdict_study("item20", "c0", ["hold", "stop1"], c1=words), _obs_study("item9200", REPLAYS_20_21)],
        ["item20", "item9200"],
    )
    assert _arm_cells(out, "item20", "hold")["c1"] == {"column": "c1", "kind": "empty", "words": words}
    assert "r_hold" in _arms_of(out, "item9200")


def test_an_arm_merges_whole_or_not_at_all():
    # A reading in a column where the replayed arm has its own figure keeps the whole arm in its group.
    obs = _obs_study("item9200", REPLAYS_20_21, extra_reading="c0")
    out = _run([_verdict_study("item20", "c0", ["hold", "stop1"]), obs], ["item20", "item9200"])
    assert _arm_cells(out, "item20", "hold")["c1"]["words"] == NOT_HERE
    assert "r_hold" in _arms_of(out, "item9200")


REPLAYS_22 = {"s_hold": {"study": "item22", "arm": "hold"}}


@pytest.mark.parametrize(
    "first_split,last,withheld",
    [("2020-06-01", "2020-11-20", True), (None, "2020-11-20", True), ("2021-06-01", "2020-11-20", False)],
)
def test_guard_a_seen_holdout_stays_shut_to_an_observation(first_split, last, withheld):
    # Guard 11. Mutant: skip the withhold; the rows past item22's split then show in item9201's group.
    obs = _obs_study("item9201", REPLAYS_22, eligible=False, first_split=first_split, last=last)
    out = _run([_verdict_study("item20", "c0", ["hold", "stop1"]), obs], ["item20", "item9201"])
    s = next(x for x in out["studies"] if x["study"] == "item9201")
    if withheld:
        assert s["comparable"] is False and s["why"] == studycompare.OBS_WITHHELD and "arms" not in s
        assert next(x for x in out["detail"]["cumulative"] if x["study"] == "item9201") == {
            "study": "item9201",
            "arm": "own",
            "words": studycompare.OBS_WITHHELD,
        }
        assert all(
            "item9201" not in c["reported"] and "item9201" not in c.get("observed", [])
            for c in out["columns"]
        )
    else:
        assert s["comparable"] is True and _arms_of(out, "item9201") == ["s_hold", "own"]


@pytest.mark.parametrize("first_split,withheld", [("2020-06-01", True), (None, True), ("2021-06-01", False)])
def test_guard_an_unread_holdout_stays_shut_to_an_observation(first_split, withheld):
    # Guard 11b. Mutant: withhold only a seen holdout's replay; item20's unread holdout then shows.
    obs = _obs_study("item9200", REPLAYS_20_21, eligible=False, first_split=first_split)
    out = _run([_verdict_study("item20", "c0", ["hold", "stop1"]), obs], ["item20", "item9200"])
    s = next(x for x in out["studies"] if x["study"] == "item9200")
    if withheld:
        assert s["comparable"] is False and s["why"] == studycompare.OBS_WITHHELD and "arms" not in s
        assert next(x for x in out["detail"]["cumulative"] if x["study"] == "item9200")["words"] == (
            studycompare.OBS_WITHHELD
        )
    else:
        assert s["comparable"] is True


def test_the_facts_leave_observations_out_of_the_verdicts_and_count_their_readings():
    out = _run(
        [_verdict_study("item20", "c0", ["hold", "stop1"]), _obs_study("item9200", REPLAYS_20_21)],
        ["item20", "item9200"],
    )
    facts = {f["key"]: f for f in out["facts"]}
    assert (facts["passed"]["count"], facts["passed"]["of"]) == (0, 2)
    assert (facts["delta_only"]["count"], facts["delta_only"]["of"]) == (2, 2)
    # item20's two via cells, then item9200's own arms' readings (q_hold and own): each counted once.
    assert (facts["cleared"]["count"], facts["cleared"]["of"]) == (4, 4)
    assert "observations have none and are left out" in facts["passed"]["rule"]
    assert "observations' cells included" in facts["cleared"]["rule"]


def test_with_only_observations_picked_the_verdict_facts_say_there_is_none():
    out = _run([_obs_study("item9200", REPLAYS_20_21, eligible=False)], ["item9200"])
    facts = {f["key"]: f for f in out["facts"]}
    for k in ("passed", "delta_only"):
        assert (
            facts[k]["count"] is None
            and facts[k]["of"] is None
            and facts[k]["words"] == "no recorded verdict"
        )
    assert facts["cleared"]["of"] == 4


def test_the_glossary_says_which_declarations_read_the_tail_bar_at_two_years():
    text = next(d["text"] for d in studycompare.DEFINITIONS if d["term"] == "Tail bar")
    assert "two years" in text and "one year" in text and "item 147" in text
