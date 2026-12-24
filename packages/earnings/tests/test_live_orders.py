"""The live condor's order builders: one contract, a floor under the entry, a bound over the close."""

import ast
import json
from pathlib import Path

import pytest

from cherrypick.earnings import live_orders as lo

SRC = Path(lo.__file__).parent
PURE = ("live_orders.py", "live_select.py", "live_db.py", "filtered_arm.py")
FORBIDDEN = ("broker", "execution", "tastytrade", "auth", "earnings.tt", "subprocess")
SESSION = "2027-01-14"

SC, SP = "AAA   270115C00110000", "AAA   270115P00090000"
LC, LP = "AAA   270115C00120000", "AAA   270115P00080000"


def leg(symbol, action, quantity=1):
    return {"symbol": symbol, "action": action, "quantity": quantity, "instrument_type": "Equity Option"}


LEGS = [
    leg(SC, "Sell to Open"),
    leg(SP, "Sell to Open"),
    leg(LC, "Buy to Open"),
    leg(LP, "Buy to Open"),
]
QUOTES = {
    SC: {"bid": 1.9, "ask": 2.1},
    SP: {"bid": 1.8, "ask": 2.0},
    LC: {"bid": 0.4, "ask": 0.6},
    LP: {"bid": 0.3, "ask": 0.5},
}


def entry(**kw):
    return lo.entry_spec(LEGS, **{"mid": 3.02, "floor": 2.5, "symbol": "AAA", "session": SESSION, **kw})


def refusal(build, *args, **kw) -> str | None:
    """What the builder refused with, or None when it built: an assertion, so a guard mutant is killed."""
    try:
        build(*args, **kw)
    except ValueError as exc:
        return str(exc)
    return None


# --------------------------------------------------------------------------- legs and quotes
def test_a_stored_condor_reads_back_with_its_strikes():
    c = lo.condor(json.dumps(LEGS))
    assert c["expiration"] == "2027-01-15"
    assert (c["long_put_strike"], c["short_put_strike"]) == (80.0, 90.0)
    assert (c["short_call_strike"], c["long_call_strike"]) == (110.0, 120.0)


@pytest.mark.parametrize(
    "legs",
    [
        "not json",
        LEGS[:3],
        [*LEGS[:3], LEGS[0]],
        [LEGS[0], LEGS[1], LEGS[2], leg("AAA   270122P00080000", "Buy to Open")],
        [LEGS[0], LEGS[1], leg("AAA   270115C00105000", "Buy to Open"), LEGS[3]],
        [LEGS[0], LEGS[1], LEGS[2], leg("AAA   270115P00095000", "Buy to Open")],
        [leg("junk", "Sell to Open"), *LEGS[1:]],
    ],
    ids=["text", "three", "twice", "two expiries", "call wing inside", "put wing inside", "symbol"],
)
def test_anything_but_one_condor_is_refused(legs):
    assert refusal(lo.condor, legs)


@pytest.mark.parametrize("quantity", [0, 2, None, True, 1.5])
def test_any_quantity_but_one_is_refused(quantity):
    legs = [leg(SC, "Sell to Open", quantity), *LEGS[1:]]
    for said in (
        refusal(entry, quantity=quantity),
        refusal(lo.close_spec, LEGS, price=1.0, symbol="AAA", session=SESSION, quantity=quantity),
        refusal(lo.condor, legs),
    ):
        assert said and "one contract" in said


def test_the_market_is_the_mid_and_the_natural_close():
    assert lo.market(LEGS, QUOTES) == {"mid": 3.0, "natural": 3.4}
    worthless = {**QUOTES, LP: {"bid": 0.0, "ask": 0.05}}
    assert lo.market(LEGS, worthless)["natural"] == 3.7


@pytest.mark.parametrize(
    ("quote", "reason"),
    [
        (None, "leg_unquoted"),
        ({"bid": None, "ask": 2.1}, "leg_unquoted"),
        ({"bid": 0.0, "ask": 0.0}, "leg_unquoted"),
        ({"bid": float("nan"), "ask": 2.1}, "leg_unquoted"),
        ({"bid": 2.2, "ask": 2.1}, "leg_crossed"),
    ],
)
def test_a_leg_without_a_two_sided_quote_is_refused(quote, reason):
    assert (refusal(lo.market, LEGS, {**QUOTES, SC: quote}) or "").startswith(reason)


# --------------------------------------------------------------------------- the entry
def test_the_entry_sells_the_twins_legs_at_the_mid_floored_to_the_tick():
    spec = entry()
    assert spec["price"] == 3.0 and spec["price_effect"] == "credit"
    assert (spec["time_in_force"], spec["order_type"]) == ("Day", "Limit")
    assert [(g["symbol"], g["action"], g["quantity"]) for g in spec["legs"]] == [
        (g["symbol"], g["action"], 1) for g in LEGS
    ]
    assert spec["external_identifier"] == "ern.e.AAA.20270114.0.300"


def test_core_builds_the_order_with_its_client_id_and_its_sign():
    from types import SimpleNamespace

    from cherrypick.core import broker

    class Action:
        def __class_getitem__(cls, name):
            return name

    ns = SimpleNamespace(
        Leg=lambda **k: k,
        NewOrder=lambda **k: k,
        OrderAction=Action,
        OrderTimeInForce=str,
        OrderType=str,
    )
    opened = broker.build_order(entry(), order_ns=ns)
    assert float(opened["price"]) == 3.0 and opened["external_identifier"].startswith("ern.")
    spec = lo.close_spec(LEGS, price=1.5, symbol="AAA", session=SESSION)
    assert float(broker.build_order(spec, order_ns=ns)["price"]) == -1.5


def test_the_floor_is_a_share_of_the_twins_credit_raised_to_the_tick():
    assert lo.entry_floor(3.0, 0.9) == 2.7
    assert lo.entry_floor(3.01, 0.9) == 2.75
    for credit, share in ((0, 0.9), (None, 0.9), (3.0, 0), (3.0, 1.1), (3.0, None)):
        with pytest.raises(ValueError):
            lo.entry_floor(credit, share)


def test_a_credit_under_the_floor_is_refused():
    for said in (refusal(entry, mid=2.45), refusal(entry, price=2.45, step=11)):
        assert said and said.startswith("credit_below_floor")
    assert entry(mid=2.5)["price"] == 2.5


def test_the_entry_walks_one_tick_at_a_time_and_stops_on_the_floor():
    price, seen = 2.7, []
    while (price := lo.next_entry_price(price, 2.5)) is not None:
        seen.append(price)
    assert seen == [2.65, 2.6, 2.55, 2.5]


# --------------------------------------------------------------------------- the close
def test_the_close_reverses_every_leg_for_a_debit():
    spec = lo.close_spec(LEGS, price=1.5, symbol="AAA", session=SESSION, step=2)
    assert spec["price_effect"] == "debit" and spec["external_identifier"] == "ern.x.AAA.20270114.2.150"
    assert [g["action"] for g in spec["legs"]] == ["Buy to Close"] * 2 + ["Sell to Close"] * 2


def walk(*, mid, natural, forced, steps=400):
    price = lo.close_price(LEGS, mid=mid, natural=natural, forced=forced)
    seen = [price]
    for _ in range(steps):
        price = lo.close_price(LEGS, mid=mid, natural=natural, forced=forced, working=price)
        if price == seen[-1]:
            break
        seen.append(price)
    return seen


def test_an_ordinary_close_walks_from_the_mid_to_the_natural_price_and_stops():
    assert walk(mid=3.02, natural=3.18, forced=False) == [3.05, 3.1, 3.15, 3.2]


def test_a_forced_close_starts_at_the_natural_price_and_stops_at_the_width():
    seen = walk(mid=9.0, natural=9.82, forced=True)
    assert seen == [9.85, 9.9, 9.95, 10.0]
    assert walk(mid=9.0, natural=14.0, forced=True) == [10.0]


def test_a_working_close_never_moves_down_and_jumps_when_it_becomes_forced():
    assert lo.close_price(LEGS, mid=1.0, natural=1.2, forced=False, working=2.0) == 2.0
    assert lo.close_price(LEGS, mid=2.0, natural=3.0, forced=True, working=2.1) == 3.0


def test_a_worthless_condor_still_asks_a_tick():
    assert lo.close_price(LEGS, mid=-0.02, natural=0.0, forced=False) == 0.05


@pytest.mark.parametrize("price", [0, -1.0, 10.05, None, float("nan")])
def test_a_close_outside_the_payoff_is_refused(price):
    with pytest.raises(ValueError, match="width"):
        lo.close_spec(LEGS, price=price, symbol="AAA", session=SESSION)


def test_a_close_off_the_tick_is_refused():
    assert "off the tick" in refusal(lo.close_spec, LEGS, price=1.52, symbol="AAA", session=SESSION)


# --------------------------------------------------------------------------- the fence
def violations(source: str) -> list[str]:
    names = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names += [node.module or ""] + [f"{node.module}.{a.name}" for a in node.names]
    return [n for n in names if any(word in n.lower() for word in FORBIDDEN)]


@pytest.mark.parametrize("name", PURE)
def test_the_pure_pieces_import_nothing_that_can_trade(name):
    assert violations((SRC / name).read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "line",
    [
        "from cherrypick.core import execution",
        "from cherrypick.core.broker import build_order",
        "from cherrypick.earnings import tt",
        "import tastytrade",
    ],
)
def test_the_fence_catches_a_trading_import(line):
    assert violations(line + "\n")
