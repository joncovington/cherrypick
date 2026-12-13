"""Item 140's script (slv_jade_lizard_item140.py): invented chains only, the store never read."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import date
from pathlib import Path

from cherrypick.core import bs, progress, studyresult
from stall_guard import STEP, StallGuard

from cherrypick.backtest.study import rule as kit_rule
from cherrypick.backtest.study.chains import Chain
from cherrypick.backtest.study.inputs import Inputs

_spec = importlib.util.spec_from_file_location(
    "slv_jade_lizard_item140", Path(__file__).resolve().parents[1] / "scripts" / "slv_jade_lizard_item140.py"
)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)

STRIKES = [x / 2 for x in range(50, 111)]  # 25.0 to 55.0 by 0.5


def _rows(session: str, expiry: str, fwd: float, vol: float) -> list[tuple]:
    """Invented quotes at Black-76 prices, a cent either side of mid (a zero bid allowed)."""
    t = max((date.fromisoformat(expiry) - date.fromisoformat(session)).days, 1) / 365.0
    out = []
    for k in STRIKES:
        for r in ("C", "P"):
            mid = round(bs.price(fwd, k, t, vol, r, 0.0), 2)
            out.append((k, "CALL" if r == "C" else "PUT", max(mid - 0.01, 0.0), mid + 0.01))
    return out


def _chain(session, expiry, fwd, vol=0.35):
    return Chain(_rows(session, expiry, fwd, vol), session, expiry)


def _paths(spec: dict):
    """`chains(expiry)` over invented paths: {expiry: {session: (fwd, vol)}}."""

    def chains(expiry):
        days = spec[expiry]
        return sorted(days), lambda s: _chain(s, expiry, *days[s]) if s in days else m.NOT_FETCHED

    return chains


ENTRY = {"entry": "2024-01-08", "expiry": "2024-02-16", "close": "2024-01-26", "roll_to": "2024-03-15"}


def test_the_declared_rule_is_complete():
    kit_rule.check_rule(m.RULE)


def test_the_result_is_one_the_queue_can_record():
    rows = [
        {"date": f"2024-01-{d:02d}", "net": 1.0, "bp": 100.0, "days": 1, "rate": 0.0, "financed": 0.0}
        for d in range(2, 9)
    ]
    doc = json.loads(json.dumps(m.result_doc({"lizard": rows}), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []


def test_the_chain_samples_smokes_then_fetches_and_studies():
    assert [s["step"] for s in m.CHAIN] == ["plan", "fetch-sample", "smoke", "fetch-chains", "study"]


def test_the_calendar():
    assert m.close_session("2024-02-16") == "2024-01-26"
    assert m.close_session("2024-03-15") == "2024-02-23"
    assert m.week_starts(date(2024, 1, 1), date(2024, 1, 21)) == ["2024-01-02", "2024-01-08", "2024-01-16"]
    months = ["2024-01-19", "2024-02-16", "2024-03-15"]
    assert m.target_expiry("2024-01-08", months) == "2024-02-16"  # January's close is past
    assert m.next_monthly("2024-02-16", months) == "2024-03-15"
    plan = m.plan_entries(date(2024, 3, 1))
    assert plan["entries"][0]["entry"] == "2020-01-02"
    assert all(e["close"] < "2024-03-01" for e in plan["entries"])
    feb = [r for r in plan["requests"] if r["expiration"] == "2024-02-16"][0]
    assert feb["through"] == "2024-01-26" and feb["start"] <= "2023-12-29"  # January's roll lands on it


def test_the_lizard_is_the_put_near_25_delta_and_the_farthest_call_spread_above_the_width():
    ch = _chain("2024-01-08", "2024-02-16", 40.0)
    got = m.open_lizard(ch)
    put, short_c, long_c = got["legs"]
    assert put["right"] == "P" and abs(abs(ch.delta(put["q0"])) - 0.25) < 0.05
    assert long_c["strike"] - short_c["strike"] == 0.5 and short_c["strike"] > 40.0
    assert -m.value(got["legs"]) / 100.0 > 0.5
    k = short_c["strike"] + 0.5  # one strike farther out cannot be sold or no longer clears the width
    lo, hi = ch.by["C"][k], ch.by["C"][k + 0.5]
    assert lo["bid"] <= 0 or m._mid(put["q0"]) + m._mid(lo) - m._mid(hi) <= 0.5


def test_the_call_width_is_the_narrowest_listed_step_above_the_forward():
    assert m.call_width(_chain("2024-01-08", "2024-02-16", 40.0)) == 0.5
    whole = Chain([r for r in _rows("2024-01-08", "2024-02-16", 40.0, 0.6) if r[0] == int(r[0])],
                  "2024-01-08", "2024-02-16")  # fmt: skip
    assert m.call_width(whole) == 1.0
    legs = m.open_lizard(whole)["legs"]
    assert legs[2]["strike"] - legs[1]["strike"] == 1.0 and -m.value(legs) / 100.0 > 1.0


def test_a_cheap_chain_is_a_rule_skip_not_an_unpriced_entry(monkeypatch):
    monkeypatch.setattr(m, "call_width", lambda ch: 5.0)  # no spread lifts this chain's credit that high
    assert m.open_lizard(_chain("2024-01-08", "2024-02-16", 40.0)) == {
        "rule_skip": "credit not above the call width"
    }
    assert m.open_lizard(None) == {"skip": "no chain"}
    assert m.open_lizard(m.NOT_FETCHED) == {"skip": m.NOT_FETCHED}


def test_half_the_credit_is_taken_before_the_close():
    chains = _paths(
        {"2024-02-16": {"2024-01-08": (40.0, 0.35), "2024-01-10": (40.5, 0.15), "2024-01-26": (40.0, 0.35)}}
    )
    got = m.run_entry(ENTRY, chains)
    assert got["lizard"]["why"] == "take profit" and got["lizard"]["exit"] == "2024-01-10"
    assert got["lizard"]["net"] > 0
    assert got["repair"]["net"] == got["lizard"]["net"]  # nothing to repair


def test_held_to_the_close_and_an_itm_put_is_rolled_once():
    chains = _paths(
        {
            "2024-02-16": {"2024-01-08": (40.0, 0.35), "2024-01-26": (36.5, 0.40)},
            "2024-03-15": {"2024-01-26": (36.5, 0.40), "2024-02-23": (38.0, 0.35)},
        }
    )
    got = m.run_entry(ENTRY, chains)
    assert got["lizard"]["why"] == "21 days" and got["lizard"]["net"] < 0
    assert got["repair"]["why"].startswith("rolled") and got["repair"]["exit"] == "2024-02-23"
    assert got["repair"]["net"] != got["lizard"]["net"]
    assert got["winged"]["net"] > got["lizard"]["net"]  # the wing pays on the fall
    assert got["winged"]["bp"] < got["lizard"]["bp"]


def test_a_roll_with_no_spread_to_pay_for_it_closes_as_shown():
    chains = _paths(
        {
            "2024-02-16": {"2024-01-08": (40.0, 0.35), "2024-01-26": (34.0, 0.45)},
            "2024-03-15": {"2024-01-26": (34.0, 0.01)},
        }
    )
    got = m.run_entry(ENTRY, chains)
    assert got["repair"]["why"] == "roll refused"
    assert round(got["repair"]["net"], 6) == round(got["lizard"]["net"], 6)


def test_a_position_open_at_the_last_stored_session_pays_no_close():
    chains = _paths({"2024-02-16": {"2024-01-08": (40.0, 0.35), "2024-01-09": (40.0, 0.35)}})
    assert m.run_entry(ENTRY, chains)["lizard"]["why"] == "last stored session"


def test_a_leg_unquoted_keeps_its_last_mid():
    legs = m.open_lizard(_chain("2024-01-08", "2024-02-16", 40.0))["legs"]
    before = [lg["last"] for lg in legs]
    assert m.remark(legs, m.NOT_FETCHED) == 3
    assert [lg["last"] for lg in legs] == before


def _small_store(tmp_path, monkeypatch):
    """Many rows under few sessions, so a scan of the store costs far more than a seek: write them to a
    SQLite file under `tmp_path` and return `(inputs, path_to_the_file)`. Do not open the file here: the
    test opens it under the guard, and a connection opened before the guard counts nothing."""
    db = tmp_path / "eod_chains.db"
    c = sqlite3.connect(db)
    c.execute(
        "CREATE TABLE eod_chain_quotes (symbol TEXT NOT NULL, session TEXT NOT NULL, "
        "expiration TEXT NOT NULL, strike REAL NOT NULL, right TEXT NOT NULL, bid REAL, ask REAL, "
        "close REAL, volume REAL, bid_size REAL, ask_size REAL, "
        "PRIMARY KEY (symbol, session, expiration, strike, right))"
    )
    c.execute(
        "CREATE TABLE eod_chain_paths (symbol TEXT NOT NULL, expiration TEXT NOT NULL, start TEXT NOT NULL, "
        "through TEXT NOT NULL, status TEXT NOT NULL, sessions INTEGER NOT NULL DEFAULT 0, "
        "rows INTEGER NOT NULL DEFAULT 0, detail TEXT, fetched_at REAL NOT NULL, "
        "PRIMARY KEY (symbol, expiration, start, through))"
    )
    plan = m.plan_entries(date(2024, 4, 1))
    entries = [e for e in plan["entries"] if e["entry"] >= "2024-01-01"]
    wanted = {e["expiry"] for e in entries} | {e["roll_to"] for e in entries}
    reqs = [r for r in plan["requests"] if r["expiration"] in wanted]
    for r in reqs:
        exp = r["expiration"]
        sessions = (
            {e["entry"] for e in entries if e["expiry"] == exp}
            | {e["close"] for e in entries if e["roll_to"] == exp}
            | {r["through"]}
        )
        for s in sorted(sessions):
            rows = [("SLV", s, exp, k, rt, b, a) for k, rt, b, a in _rows(s, exp, 40.0, 0.35)]
            for x in range(30):  # other expiries on the same session: a scan reads them, a seek skips
                rows += [
                    ("SLV", s, f"2027-{x // 28 + 1:02d}-{x % 28 + 1:02d}", k, rt, 1.0, 1.1)
                    for k in STRIKES
                    for rt in ("CALL", "PUT")
                ]
            c.executemany(
                "INSERT OR IGNORE INTO eod_chain_quotes "
                "(symbol, session, expiration, strike, right, bid, ask) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        c.execute(
            "INSERT INTO eod_chain_paths VALUES ('SLV', ?, ?, ?, 'complete', 1, 1, NULL, 0)",
            (exp, r["start"], r["through"]),
        )
    c.commit()
    c.close()
    (tmp_path / "path_requests.json").write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    (tmp_path / "plan.json").write_text(json.dumps({**plan, "entries": entries}), encoding="utf-8")
    monkeypatch.setattr(m.common, "rate_reader", lambda n: lambda d: 0.01)
    return Inputs(tmp_path / "path_requests.json"), db


def test_the_study_does_not_go_quiet(tmp_path, monkeypatch):
    # A study that cannot show it reports as it goes is not done.
    inputs, db = _small_store(tmp_path, monkeypatch)
    with StallGuard(limit=5 * STEP) as guard:
        conn = sqlite3.connect(db)
        try:
            with progress.Reporter("item140-stall") as rep:
                m.trades(inputs, conn, rep)
        finally:
            conn.close()
    guard.assert_quiet()


def test_the_whole_study_writes_a_result_the_queue_can_record(tmp_path, monkeypatch):
    inputs, db = _small_store(tmp_path, monkeypatch)
    conn = sqlite3.connect(db)
    try:
        with progress.Reporter("item140-e2e") as rep:
            got = m.trades(inputs, conn, rep)
            phase = {p["name"]: p for p in rep.doc["phases"]}["entries"]
    finally:
        conn.close()
    doc = json.loads(json.dumps(m.result_doc(got.model, extra=got.extra), default=str))
    rule = studyresult.declared_rule(Path(m.__file__).read_text(encoding="utf-8"))
    assert studyresult.problems(doc, rule) == []
    assert doc["verdict"] == {a: "no verdict" for a in m.ARMS}  # a few weeks, under 100
    assert phase["done"] == phase["total"] > 0
    assert len(got.model["lizard"]) + sum(doc["skips"].values()) == phase["total"]
    assert len(got.model["lizard"]) >= 6
    assert set(doc["beside"]) == {f"{a}@{s[0]}" for a in m.ARMS for s in m.STRESSES}
