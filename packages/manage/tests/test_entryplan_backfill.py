"""Plans for the hand trades already open when the record began (entryplan.backfill). Invented names,
prices and ids."""

import json

import pytest
from test_entryplan import DAY, FILLED, KEY, RULES, calendar, call_spread, fill, held, judge, put_spread, snap

from cherrypick.manage import __main__ as cli
from cherrypick.manage import entryplan

BEFORE = "2027-02-10T17:00:00Z"
OLDER = {"opened": "2027-02-10"}


def old(make=put_spread):
    rows, legs = make()
    return [{**r, "executed_at": BEFORE, "transaction_date": OLDER["opened"]} for r in rows], legs


def back(snapshot, path, *, apply=True, rules=RULES):
    return entryplan.backfill(
        snapshot, judge(snapshot, rules), rules, path, made_on="2027-03-06", apply=apply
    )


def records(path):
    return json.loads(path.read_text(encoding="utf-8"))["records"]


@pytest.fixture
def path(tmp_path):
    return tmp_path / "entry-plans.json"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MANAGE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("CHERRYPICK_HOME", str(tmp_path / "suite"))
    (tmp_path / "rules.json").write_text("{}", encoding="utf-8")
    return tmp_path


def command(home, capsys, monkeypatch, *argv):
    monkeypatch.setattr("sys.argv", ["manage", "entry-plans", "--rules", str(home / "rules.json"), *argv])
    with pytest.raises(SystemExit) as done:
        cli.main()
    text = capsys.readouterr().out
    return done.value.code, json.loads(text), text


def keep(home, snapshot, session=DAY):
    (home / f"snapshot-{session}.json").write_text(json.dumps(snapshot), encoding="utf-8")


def test_backfill_is_a_dry_run_unless_applied(home, capsys, monkeypatch):
    keep(home, snap(*old()))
    store = home / "entry-plans.json"
    code, out, text = command(home, capsys, monkeypatch, "--backfill")
    assert code == 0 and not store.exists() and out["applied"] is False
    (row,) = out["backfill"]
    assert (row["account"], row["underlying"], row["opened"]) == (f"****{KEY[-4:]}", "XYZ", "2027-02-10")
    assert row["stop"]["close_value"] == -300.0 and row["time_exit"]
    assert KEY not in text
    code, out, _ = command(home, capsys, monkeypatch, "--backfill", "--apply")
    assert code == 0 and out["applied"] is True and out["timing"] == {"backfill": 1}
    assert list(records(store)) == [f"hand:{KEY}:11"]


def test_with_no_flag_it_only_counts(home, capsys, monkeypatch):
    keep(home, snap(*old()))
    code, out, _ = command(home, capsys, monkeypatch)
    assert code == 0 and out["timing"] == {} and "backfill" not in out
    assert command(home, capsys, monkeypatch, "--apply")[0] == 1  # nothing says what to apply
    assert not (home / "entry-plans.json").exists()


@pytest.mark.parametrize("make", [put_spread, call_spread, calendar])
def test_a_backfilled_record_can_never_read_as_made_at_entry(path, make):
    """Not even for an order filled moments before the snapshot it is made from."""
    for rows, legs in (make(), old(make)):
        path.unlink(missing_ok=True)
        back(snap(rows, legs), path)
        (rec,) = records(path).values()
        assert rec["timing"] == "backfill" and rec["late_reason"] and rec["session"] == DAY
        assert rec["plan"]["priced_from"] == "fills" and rec["quotes"] is None
        assert rec["made_on"] == "2027-03-06" and rec["trade"]["exit_levels"] is None
        assert rec["risk"]["net_liq"] is None and rec["risk"]["share"] is None


def test_it_is_priced_from_its_fills_and_dated_from_its_open(path, tmp_path):
    rows, legs = old()
    back(snap(rows, legs), path)
    moved = [{**x, "mid": 3 * x["mid"]} for x in legs]
    back(snap(rows, moved), tmp_path / "other.json")
    (one,), (two,) = records(path).values(), records(tmp_path / "other.json").values()
    assert one["plan"] == two["plan"]
    assert one["order"]["opened"] == "2027-02-10"
    assert one["plan"]["time_exit"]["date"] < "2027-03-13"  # thirty days from the open, not from today


def test_a_second_apply_adds_nothing(path):
    back(snap(*old()), path)
    before = path.read_bytes()
    assert back(snap(*old()), path)["added"] == [] and path.read_bytes() == before


def test_a_closed_trade_and_a_loops_are_left_out(path):
    rows, legs = old()
    shut = [
        fill(90, "Buy to Close" if r["action"] == "Sell to Open" else "Sell to Close", r["symbol"], 1, 1.0)
        for r in rows
    ]
    assert back(snap(rows + shut, []), path)["added"] == []
    ledger = {
        "meic": {"error": None, "positions": [{"key": "7", "orders": [{"order_id": "11", "role": "entry"}]}]}
    }
    assert back(snap(rows, legs, ledger=ledger), path)["added"] == []
    assert not path.exists()  # nothing to write starts no store


def test_a_store_it_starts_leaves_the_first_day_to_the_evaluation(path):
    """A backfill before the record's first reading must not decide which orders are new."""
    back(snap(*old()), path)
    assert json.loads(path.read_text(encoding="utf-8"))["since"] is None
    rows, legs = old()
    new, more = put_spread(12, FILLED, exp="2027-04-16")
    snapshot = snap(rows + new, legs + more)
    out = entryplan.record(snapshot, judge(snapshot), RULES, path)
    assert out["added"] == [f"hand:{KEY}:12"]
    assert json.loads(path.read_text(encoding="utf-8"))["since"] == DAY
    assert {r["timing"] for r in records(path).values()} == {"backfill", "at_entry"}


def test_an_order_the_evaluation_will_record_is_left_to_it(path):
    """Filled since the record began, or still filling: its own plan is made from quotes at entry."""
    first = snap(*put_spread(), taken=f"{DAY}T09:00:00-0500")
    path.write_text(json.dumps({"since": DAY, "rules": {}, "records": {}, "differs": []}), encoding="utf-8")
    assert back(first, path)["added"] == []
    path.unlink()
    out = back(snap(*old(), orders=[{"id": 11, "status": "Live"}]), path)
    assert out["added"] == [] and out["waiting"] == 1


def test_a_damaged_store_is_left_alone(path):
    path.write_text("{not json", encoding="utf-8")
    assert back(snap(*old()), path)["errors"] and path.read_text(encoding="utf-8") == "{not json"


def test_only_the_newest_snapshot_can_be_applied(home, capsys, monkeypatch):
    """A trade open in an older one may have closed since."""
    keep(home, snap(*old(), session="2027-02-26"), "2027-02-26")
    keep(home, snap([], []))
    code, out, _ = command(home, capsys, monkeypatch, "--session", "2027-02-26", "--backfill", "--apply")
    assert code == 1 and "newest" in out["error"] and not (home / "entry-plans.json").exists()
    assert command(home, capsys, monkeypatch, "--session", "2027-02-26", "--backfill")[0] == 0


def test_a_backfilled_plan_prices_no_exit_ticket(path):
    """It was not made at entry, so it has no claim over the evaluation's own levels."""
    back(snap(*old()), path)
    assert entryplan.carried(path) == {}


def test_turned_off_it_writes_nothing(path):
    off = {**RULES, "entry_plan": {**RULES["entry_plan"], "enabled": False}}
    assert back(snap(*old()), path, rules=off) is None and not path.exists()


def test_unread_history_is_said(path):
    ledger = {"meic": {"error": "locked", "positions": []}}
    out = back(snap(*old(), ledger=ledger), path)
    assert out["errors"] and not path.exists()


def test_held_legs_without_an_opening_order_are_not_invented(path):
    _, legs = put_spread()
    assert back(snap([], [*legs, held("XYZ", 100, 50.0, 50.0)]), path)["added"] == []


def test_an_earnings_trade_is_out_the_day_after_its_report(path):
    rows, legs = put_spread(exp="2027-03-05")
    rows = [{**r, "executed_at": "2027-02-26T17:00:00Z"} for r in rows]
    snapshot = snap(rows, legs)
    snapshot["metrics"]["XYZ"] |= {"earnings_date": "2027-03-02", "earnings_time": "AMC"}
    (live,) = judge(snapshot)["accounts"][0]["trades"]
    back(snapshot, path)
    (rec,) = records(path).values()
    assert rec["plan"]["time_exit"]["date"] == live["exit_levels"]["time_exit"]["date"] == "2027-03-03"


def test_a_plan_saved_while_it_ran_is_kept(path, monkeypatch):
    """An evaluation writes the same file, and nothing in it may be lost or replaced."""
    snapshot = snap(*old())
    result, real = judge(snapshot), entryplan._add
    other = {"since": DAY, "rules": {"r": 1}, "records": {"theirs": {"timing": "at_entry"}}, "differs": ["d"]}

    def slow(*args, **kw):
        real(*args, **kw)
        path.write_text(json.dumps(other), encoding="utf-8")

    monkeypatch.setattr(entryplan, "_add", slow)
    entryplan.backfill(snapshot, result, RULES, path, made_on="2027-03-06", apply=True)
    now = json.loads(path.read_text(encoding="utf-8"))
    assert set(now["records"]) == {"theirs", f"hand:{KEY}:11"}
    assert (now["since"], now["differs"], len(now["rules"])) == (DAY, ["d"], 2)
