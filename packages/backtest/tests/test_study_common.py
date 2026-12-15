"""The shared study helpers (#2000), each pinned to the recorded script it was copied from. Stubs and
invented quotes only; no store is read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from cherrypick.core import observationresult, studyresult, treasury

from cherrypick.backtest import paths, settings
from cherrypick.backtest.study import chainsource, cli, common, minutesource, observed

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


i92 = _script("premium_filters_item92")
i122 = _script("em_put_spread_item122")
i127 = _script("ivr_single_names_item127")


def test_out_dir_is_item_122s(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "results_dir", lambda: tmp_path / "results")
    got = common.out_dir(122)
    assert got == i122.out_dir()
    assert got.is_dir()
    assert common.out_dir(7) == tmp_path / "results" / "research" / "item7"


def _yields(table):
    def yield_before(session, tenor):
        assert tenor == "3m"
        return table.get(session)

    return yield_before


S_FRESH, S_EDGE, S_STALE, S_NONE = "2024-03-15", "2024-03-20", "2024-03-18", "2024-03-19"
YIELDS = {
    S_FRESH: (date(2024, 3, 14), 5.2),
    S_EDGE: (date(2024, 3, 20) - timedelta(days=10), 5.3),  # exactly 10 days back: still fresh
    S_STALE: (date(2024, 3, 18) - timedelta(days=11), 5.1),
}


def test_rate_reader_is_item_92s_fresh_stale_and_none(monkeypatch):
    monkeypatch.setattr(treasury, "yield_before", _yields(YIELDS))
    mine, theirs = common.rate_reader(10), i92.rate_reader()
    assert mine(S_FRESH) == theirs(S_FRESH) == pytest.approx(0.052)
    assert mine(S_EDGE) == theirs(S_EDGE) == pytest.approx(0.053)
    for session in (S_STALE, S_NONE):
        with pytest.raises(SystemExit) as a:
            mine(session)
        with pytest.raises(SystemExit) as b:
            theirs(session)
        assert str(a.value) == str(b.value)


def test_rate_reader_takes_its_staleness_and_asks_once_per_session(monkeypatch):
    asked = []

    def yield_before(session, tenor):
        asked.append(session)
        return YIELDS.get(session)

    monkeypatch.setattr(treasury, "yield_before", yield_before)
    loose = common.rate_reader(11)
    assert loose(S_STALE) == pytest.approx(0.051)  # 11 days back, inside 11
    loose(S_STALE)
    assert asked == [S_STALE]
    with pytest.raises(TypeError):
        common.rate_reader()  # no default: a declaration fixes it


QUOTES = [
    None,
    {},
    {"bid": 0.0, "ask": 0.05},  # zero bid allowed
    {"bid": 0.0, "ask": 0.0},  # nothing offered
    {"bid": None, "ask": 0.5},  # missing side
    {"bid": 0.3, "ask": None},
    {"bid": 0.6, "ask": 0.5},  # crossed
    {"bid": -0.1, "ask": 0.5},
    {"bid": 1.2, "ask": 1.25},
    {"bid": 1.2, "ask": 1.2},  # locked
]


@pytest.mark.parametrize("q", QUOTES)
def test_two_sided_is_item_122s(q):
    assert common.two_sided(q) == bool(i122.two_sided(q))
    assert isinstance(common.two_sided(q), bool)


def test_chain_store_opens_item_127s_file_read_only(tmp_path, monkeypatch):
    sqlite3.connect(tmp_path / "eod_chains.db").close()  # an empty file of the store's name, not the store
    monkeypatch.setattr(settings, "load", lambda: object())
    monkeypatch.setattr(paths, "vendor_dir", lambda s: tmp_path)

    def where(conn):
        return [r[2] for r in conn.execute("PRAGMA database_list")]

    mine, theirs = chainsource.chain_store(), i127.chain_store()
    try:
        assert where(mine) == where(theirs)
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            mine.execute("CREATE TABLE t (x)")
    finally:
        mine.close()
        theirs.close()


def test_license_is_item_122s_wording():
    import inspect

    assert f'"licence": "{common.LICENSE}"' in inspect.getsource(i122)


# ------------------------------------------------------------------ the shared `plan` and `study` steps
ITEM = 9001
RULE = {
    "t_bar": 2.0,
    "min_n": 5,
    "holdout_min_n": 2,
    "tail": {"per_year": "sample", "resamples": 200, "seed": 9001},
    "delta": False,
    "splits": ["2024-06-01"],
}
#: An observation's reading bars: the same keys, no holdout and no split (it is read whole).
READING = {k: v for k, v in RULE.items() if k != "holdout_min_n"} | {"splits": []}
OBSERVATION = {"replays": {}, "already_read": ""}
REQUESTS = [{"symbol": "SPX", "expiration": "2024-03-15", "start": "2024-01-02", "through": "2024-03-15"}]


def _rows(days, net):
    return [{"date": d, "net": net, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0} for d in days]


DESIGN = [f"2024-0{m}-{d:02d}" for m in (1, 2, 3) for d in (2, 9, 16, 23)]
HOLDOUT = [f"2024-0{m}-{d:02d}" for m in (7, 8) for d in (1, 8, 15)]
#: Losing in the design part, so the holdout is never read and nothing reported beside may show it.
ARMS = {"a": _rows(DESIGN, -1.0) + _rows(HOLDOUT, 5.0)}


def report(rows):
    return {"n": len(rows)}


@pytest.fixture
def study_home(tmp_path, monkeypatch):
    """The results folder and an invented store holding only the store's two tables, empty."""
    monkeypatch.setattr(paths, "results_dir", lambda: tmp_path / "results")
    monkeypatch.setattr(settings, "load", lambda: object())
    monkeypatch.setattr(paths, "vendor_dir", lambda s: tmp_path / "vendor")
    (tmp_path / "vendor").mkdir()
    db = sqlite3.connect(tmp_path / "vendor" / "eod_chains.db")
    db.execute("CREATE TABLE eod_chain_paths (symbol, expiration, start, through, status)")
    db.execute("CREATE TABLE eod_chain_quotes (symbol, expiration, session, strike, right, bid, ask)")
    db.commit()
    db.close()
    return tmp_path / "results" / "research" / f"item{ITEM}"


def _trades(inputs, conn, rep):
    assert inputs.keys == [("SPX", "2024-03-15", "2024-01-02", "2024-03-15")]  # its own requests only
    rep.split("sessions", ["SPX"], unit="days")
    rep.advance("sessions", key="SPX", current="2024-01-02")
    return {a: list(r) for a, r in ARMS.items()}


def _cli(*argv, observation=False, trades=_trades, description=None, **kw):
    """A chain study's step as its scaffolded `main` runs it: `cli.parse`, then `common.step`."""
    if observation:
        doc = lambda arms: observed.observation_doc(ITEM, READING, OBSERVATION, arms, report)  # noqa: E731
        kw.setdefault("kind", observed.OBSERVED)
    else:
        doc = lambda arms: common.result_doc(ITEM, RULE, arms, report)  # noqa: E731
    kw.setdefault("result_doc", doc)
    args = cli.parse(list(argv), plan=True, description=description)
    return common.step(args, ITEM, chainsource.source(lambda: REQUESTS), trades=trades, **kw)


def _printed(capsys):
    return json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def test_plan_writes_the_requests_and_says_where(study_home, capsys):
    assert _cli("plan") == 0
    written = study_home / "path_requests.json"
    assert json.loads(written.read_text(encoding="utf-8")) == {"requests": REQUESTS}
    assert _printed(capsys) == {"written": str(study_home / "path_requests.json")}


def test_plan_takes_out(study_home, tmp_path, capsys):
    _cli("plan", "--out", str(tmp_path / "x" / "req.json"))
    assert json.loads((tmp_path / "x" / "req.json").read_text(encoding="utf-8")) == {"requests": REQUESTS}
    assert not study_home.exists()  # as the scaffold's own `plan` did: no results folder made


def _studied(study_home, capsys, *argv, **kw):
    _cli("plan")
    capsys.readouterr()
    assert _cli("study", *argv, **kw) == 0
    said = _printed(capsys)
    return said, json.loads(Path(said["written"]).read_text(encoding="utf-8"))


def test_study_writes_a_result_the_queue_can_record_and_rows_tied_to_it(study_home, capsys):
    said, doc = _studied(study_home, capsys)
    assert said["written"] == str(study_home / "results.json") and said["verdict"] == doc["verdict"]
    assert studyresult.problems(doc, RULE) == []
    assert doc["licence"] == common.LICENSE and doc["item"] == ITEM
    assert doc["inputs"]["requests"] == "path_requests.json" and doc["inputs"]["paths"] == 1
    head = json.loads((study_home / "trades.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert head["inputs"] == doc["inputs"] and head["study"] == f"item{ITEM}"


def test_what_is_reported_beside_the_verdict_covers_only_the_parts_it_read(study_home, capsys):
    _, doc = _studied(study_home, capsys)
    assert doc["arms"]["a"]["verdict"] == "fail"  # the design part lost: the holdout is never read
    assert doc["reported"] == {"a": {"n": len(DESIGN)}}
    assert set(doc["long_run"]["arms"]) == {"a"}
    assert doc["long_run"]["arms"]["a"]["left_out"] == [{"from": "2024-06-01", "before": None}]
    # Its trades by VIX band and its tail beside the market's ride in the same table, cut the same way.
    run = doc["long_run"]["arms"]["a"]
    assert sum(b["n"] for b in run["bands"]["rows"]) == len(DESIGN) or run["bands"]["words"]
    assert set(run["tail_reference"]) >= {"bar", "ratio", "market"}
    lines = (study_home / "trades.jsonl").read_text(encoding="utf-8").splitlines()[1:]
    assert len(lines) == len(DESIGN) and all(json.loads(x)["date"] in DESIGN for x in lines)


def test_a_smoke_is_marked_and_writes_no_rows(study_home, capsys):
    said, doc = _studied(study_home, capsys, "--smoke")
    assert said["written"] == str(study_home / "smoke.json")
    assert doc["smoke"] is True and doc["verdict"] == "smoke"
    assert not (study_home / "trades.jsonl").exists() and not (study_home / "results.json").exists()


def test_study_takes_out_for_the_result_and_its_rows(study_home, tmp_path, capsys):
    out = tmp_path / "elsewhere" / "results.json"
    said, doc = _studied(study_home, capsys, "--out", str(out))
    assert said["written"] == str(out) and (out.parent / "trades.jsonl").is_file()
    assert not (study_home / "results.json").exists()


def test_an_observation_writes_its_shape_and_never_a_verdict(study_home, capsys):
    said, doc = _studied(study_home, capsys, observation=True)
    assert said == {"written": str(study_home / "results.json"), "observation": True}
    assert observationresult.problems(doc, READING, OBSERVATION) == []
    assert doc["reported"] == {"a": {"n": len(ARMS["a"])}} and doc["licence"] == common.LICENSE
    head = json.loads((study_home / "trades.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert head["inputs"] == doc["inputs"] and head["fills"] == ["model"]


def test_an_observation_smoke_is_marked(study_home, capsys):
    said, doc = _studied(study_home, capsys, "--smoke", observation=True)
    assert said["written"] == str(study_home / "smoke.json") and doc["smoke"] is True


def test_a_script_may_replace_the_result_and_the_rows(study_home, capsys):
    seen = {}

    def rows_file(arms, doc):
        seen["inputs"] = doc["inputs"]
        return [{"study": "mine", "inputs": doc["inputs"]}]

    def result_doc(arms):
        return {**common.result_doc(ITEM, RULE, arms, report), "extra": 1}

    _, doc = _studied(study_home, capsys, result_doc=result_doc, rows_file=rows_file)
    assert doc["extra"] == 1 and seen["inputs"] == doc["inputs"]
    assert (study_home / "trades.jsonl").read_text(encoding="utf-8").count("\n") == 1


def test_help_reads_the_scripts_own_description(study_home, capsys):
    with pytest.raises(SystemExit):
        _cli("--help", description="Item 9001: a study.")
    assert "Item 9001: a study." in capsys.readouterr().out


# --------------------------------------------------------------------------- a mid fill beside the verdict's
#: The same trades at mid: a little better on every one, and a trade the model fill never made.
MID = {"a": _rows(DESIGN, -0.5) + _rows(HOLDOUT, 5.5) + _rows(["2024-04-01"], -0.2)}


def _mid_trades(inputs, conn, rep):
    return common.Fills(model=_trades(inputs, conn, rep), mid={a: list(r) for a, r in MID.items()})


def _fills(study_home):
    lines = [json.loads(x) for x in (study_home / "trades.jsonl").read_text(encoding="utf-8").splitlines()]
    head, rows = lines[0], lines[1:]
    by = {f: sorted((r["date"], r["net"]) for r in rows if r["fill"] == f) for f in head["fills"]}
    return head, by


def test_a_mid_fill_is_written_beside_the_model_fill_and_never_judged(study_home, capsys):
    _, plain = _studied(study_home, capsys)
    _, doc = _studied(study_home, capsys, trades=_mid_trades)
    assert doc == plain  # the verdict, what is reported and the long run read the model fill only
    head, by = _fills(study_home)
    assert head["fills"] == ["model", "mid"] and head["verdict_fill"] == "model"
    # Cut to the parts the verdict read, as the model fill is: the unread holdout stays out of both.
    assert by["model"] == [(d, -1.0) for d in DESIGN]
    assert by["mid"] == sorted([(d, -0.5) for d in DESIGN] + [("2024-04-01", -0.2)])


def test_plain_arms_write_the_model_fill_only(study_home, capsys):
    _studied(study_home, capsys)
    head, _ = _fills(study_home)
    assert head["fills"] == ["model"]


def test_a_mid_arm_the_model_fill_lacks_is_refused(study_home, capsys):
    def stray(inputs, conn, rep):
        return common.Fills(model=_trades(inputs, conn, rep), mid={"b": _rows(DESIGN, 1.0)})

    _cli("plan")
    with pytest.raises(ValueError, match="b"):
        _cli("study", trades=stray)


def test_an_observation_writes_a_mid_fill_in_its_window(study_home, capsys):
    _, doc = _studied(study_home, capsys, observation=True, trades=_mid_trades)
    assert observationresult.problems(doc, READING, OBSERVATION) == []
    assert doc["arms"] == {"a": {"n": len(ARMS["a"])}}  # the model fill's count
    head, by = _fills(study_home)
    assert head["fills"] == ["model", "mid"] and len(by["mid"]) == len(MID["a"])
    assert head["windows"][0]["from"] == DESIGN[0] and head["windows"][0]["through"] == HOLDOUT[-1]


def test_compare_reads_the_mid_fill_the_kit_wrote(study_home, capsys):
    from cherrypick.backtest.study import compare, detail

    _studied(study_home, capsys)
    words = detail.fill_only(compare.load(study_home)["head"], "mid")
    assert words == "this study recorded the model fill only"
    _studied(study_home, capsys, trades=_mid_trades)
    study = compare.load(study_home)  # the rows still tie to the result
    assert detail.fill_only(study["head"], "mid") is None
    design = compare.columns([study])[0]  # the design part its verdict read
    _, jobs = compare.plan(study, [design], "mid")
    assert [k for k, _ in jobs] == [design["key"]]
    assert sorted(r["net"] for r in jobs[0][1]["a"]) == sorted([-0.5] * len(DESIGN) + [-0.2])


# --------------------------------------------------------------------------- a study on a minute store
MINUTE = {"store": "SPX-60s-full.db", "from": "2024-11-25", "through": "2024-12-31", "smoke_sessions": 3}


def test_minute_sessions_are_item_122s_full_sessions():
    # Thanksgiving, the early close after it, Christmas Eve's early close and Christmas left out.
    for start, through in (
        ("2024-11-25", "2024-12-31"),
        ("2020-01-02", "2020-03-31"),
        ("2024-07-01", "2024-07-08"),
    ):
        assert minutesource.sessions_in(start, through) == i122.sessions_in(start, through)
    got = minutesource.sessions_in("2024-11-25", "2024-12-02")
    assert got == ["2024-11-25", "2024-11-26", "2024-11-27", "2024-12-02"]


@pytest.fixture
def minute_home(tmp_path, monkeypatch):
    """The results folder and an invented minute store (one table, a row per session), never the real one."""
    from cherrypick.backtest import licensing

    monkeypatch.setattr(paths, "results_dir", lambda: tmp_path / "results")
    monkeypatch.setattr(settings, "load", lambda: {"invented": True})
    monkeypatch.setattr(paths, "vendor_dir", lambda s: tmp_path / "vendor")
    monkeypatch.setattr(licensing, "status", lambda s: {"active": True})
    (tmp_path / "vendor").mkdir()
    db = sqlite3.connect(tmp_path / "vendor" / MINUTE["store"])
    db.execute("CREATE TABLE marks (session, spot)")
    db.executemany(
        "INSERT INTO marks VALUES (?, ?)",
        [(d, 5000.0 + i) for i, d in enumerate(minutesource.sessions_in("2024-11-25", "2024-12-31"))],
    )
    db.commit()
    db.close()
    return tmp_path / "results" / "research" / f"item{ITEM}"


def _minute_trades(inputs, conn, rep):
    rep.split("sessions", ["SPX"] * len(inputs.sessions), unit="days")
    rows = []
    for day in inputs.sessions:
        (spot,) = conn.execute("SELECT spot FROM marks WHERE session = ?", (day,)).fetchone()
        inputs.saw(f"{day}:{spot};")
        rows.append({"date": day, "net": -1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0})
        rep.advance("sessions", key="SPX", current=day)
    return {"a": rows}


def _minute(*argv, trades=_minute_trades, **kw):
    """A minute-store study's step as its scaffolded `main` runs it."""
    kw.setdefault("result_doc", lambda arms: common.result_doc(ITEM, RULE, arms, report))
    args = cli.parse(list(argv), plan=False)
    return common.step(args, ITEM, minutesource.source(MINUTE), trades=trades, **kw)


def _expected_sha(days):
    import hashlib

    h = hashlib.sha256()
    for i, d in enumerate(minutesource.sessions_in("2024-11-25", "2024-12-31")):
        if d in days:
            h.update(f"{d}:{5000.0 + i};".encode())
    return h.hexdigest()


def test_a_minute_study_reads_its_window_and_fingerprints_what_it_read(minute_home, capsys):
    assert _minute("study") == 0
    said = _printed(capsys)
    doc = json.loads(Path(said["written"]).read_text(encoding="utf-8"))
    days = minutesource.sessions_in(MINUTE["from"], MINUTE["through"])
    assert said["written"] == str(minute_home / "results.json")
    assert studyresult.problems(doc, RULE) == []
    assert doc["inputs"] == {
        "stores": [MINUTE["store"]],
        "sessions": len(days),
        "sha256": _expected_sha(days),
    }
    head = json.loads((minute_home / "trades.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert head["inputs"] == doc["inputs"]


def test_a_minute_smoke_reads_its_first_sessions_and_is_marked(minute_home, capsys):
    assert _minute("study", "--smoke") == 0
    said = _printed(capsys)
    doc = json.loads(Path(said["written"]).read_text(encoding="utf-8"))
    first = minutesource.sessions_in(MINUTE["from"], MINUTE["through"])[: MINUTE["smoke_sessions"]]
    assert said["written"] == str(minute_home / "smoke.json") and doc["smoke"] is True
    assert doc["inputs"]["sessions"] == len(first) and doc["inputs"]["sha256"] == _expected_sha(first)


def test_a_minute_study_opens_its_store_read_only(minute_home, capsys):
    def writes(inputs, conn, rep):
        conn.execute("CREATE TABLE t (x)")

    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        _minute("study", trades=writes)


def test_a_minute_study_is_refused_when_the_licence_allows_no_new_work(minute_home, monkeypatch):
    from cherrypick.backtest import licensing

    monkeypatch.setattr(licensing, "status", lambda s: {"active": False})
    with pytest.raises(SystemExit, match="licence"):
        _minute("study")


def test_a_minute_study_has_no_plan_step_and_writes_a_mid_fill_too(minute_home, capsys):
    with pytest.raises(SystemExit):
        _minute("plan")

    def both(inputs, conn, rep):
        model = _minute_trades(inputs, conn, rep)
        return common.Fills(model=model, mid={"a": [{**r, "net": -0.5} for r in model["a"]]})

    _minute("study", trades=both)
    head = json.loads((minute_home / "trades.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert head["fills"] == ["model", "mid"]


@pytest.mark.parametrize(
    "minute",
    [
        {k: v for k, v in MINUTE.items() if k != "smoke_sessions"},  # one key short
        {**MINUTE, "extra": 1},  # one key too many
        {**MINUTE, "store": None},  # not yet filled by the declaration
    ],
)
def test_a_minute_source_takes_only_a_whole_filled_window(minute):
    with pytest.raises(ValueError):
        minutesource.source(minute)


# --------------------------------------------------------------------------- what trades can tell and keep
def test_a_chain_studys_trades_can_tell_a_smoke_from_the_whole_run(study_home, capsys):
    seen = []

    def chain_trades(inputs, conn, rep):
        seen.append(inputs.smoke)
        return _trades(inputs, conn, rep)

    _cli("plan")
    _cli("study", "--smoke", trades=chain_trades)
    _cli("study", trades=chain_trades)
    assert seen == [True, False]


def test_a_minute_studys_trades_can_tell_a_smoke_from_the_whole_run(minute_home, capsys):
    seen = []

    def minute_trades(inputs, conn, rep):
        seen.append((inputs.smoke, len(inputs.sessions)))
        return _minute_trades(inputs, conn, rep)

    _minute("study", "--smoke", trades=minute_trades)
    _minute("study", trades=minute_trades)
    whole = len(minutesource.sessions_in(MINUTE["from"], MINUTE["through"]))
    assert seen == [(True, MINUTE["smoke_sessions"]), (False, whole)]


def test_extras_from_trades_reach_the_scripts_result_and_never_the_verdict(study_home, capsys):
    def keeps(inputs, conn, rep):
        return common.Fills(_trades(inputs, conn, rep), extra={"placebo": [1.0, 2.0]})

    def result_doc(arms, extra=None):
        return {**common.result_doc(ITEM, RULE, arms, report), "placebo": extra["placebo"]}

    _, plain = _studied(study_home, capsys)
    _, doc = _studied(study_home, capsys, trades=keeps, result_doc=result_doc)
    assert doc.pop("placebo") == [1.0, 2.0] and doc == plain
    head, _ = _fills(study_home)
    assert head["fills"] == ["model"]  # extras are not a fill


def test_a_result_doc_without_extras_is_called_as_before(study_home, capsys):
    calls = []

    def result_doc(arms):
        calls.append(len(arms["a"]))
        return common.result_doc(ITEM, RULE, arms, report)

    _studied(study_home, capsys, trades=lambda i, c, r: common.Fills(_trades(i, c, r)), result_doc=result_doc)
    assert calls == [len(ARMS["a"])]
