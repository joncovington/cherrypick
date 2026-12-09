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
