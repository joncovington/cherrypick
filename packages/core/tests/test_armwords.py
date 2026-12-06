"""A module arm's settings in words (#1798): values written by kind, arms lined up row by row, and a
key the table does not know still shown when an arm sets it. Invented settings only."""

from cherrypick.core.armwords import DEFAULT, Said, Setting, arm_rows, arm_settings, unknown_keys, why, words

TABLE = (
    Setting("delta", "TRADE", "Short delta"),
    Setting("start", "ENTRY", "From", "time"),
    Setting("floor", "FILTERS", "Least credit, of the width", "frac"),
    Setting("stop", "EXITS", "Stop at", "x"),
    Setting("cap", "SIZE", "Account cap", "pct"),
    Setting("gate", "FILTERS", "Gate", "on"),
)


def test_each_kind_writes_its_unit():
    assert words(0.015, "frac") == "1.5%"
    assert words(50, "pct") == "50%"
    assert words(1.5, "x") == "1.5×"
    assert words("10:00", "time") == "10:00 ET"
    assert words(True, "on") == "on" and words(False, "on") == "off"
    assert words(None, "frac") == "off"
    assert words(0.1) == "0.1"
    assert words({"SPX": [5, 10], "QQQ": 5}) == "SPX: 5, 10 · QQQ: 5"
    assert words([], "num") == "none"
    assert words({}) == "none"
    assert (words(1234567.0, "usd"), words(1234568.0, "usd"), words(0.00351, "frac")) == (
        "$1234567",
        "$1234568",
        "0.351%",
    )
    # Never an exponent, never rounded: a tiny value, a huge one, and the float's own last digit.
    assert words(0.00002) == "0.00002"
    assert words(1234567890123.5, "usd") == "$1234567890123.5"
    assert words(0.1 + 0.2) == "0.30000000000000004"
    assert (words(1e-7, "frac"), words(0.015, "frac"), words(1, "frac")) == ("0.00001%", "1.5%", "100%")
    assert (words(5, "min"), words(45, "sec"), words(10, "pts"), words(0.05, "usd")) == (
        "5 min",
        "45 s",
        "10 points",
        "$0.05",
    )
    assert (words(1, "on"), words(0, "on"), words(True, "frac")) == ("on", "off", "on")


def test_a_value_already_in_words_is_written_as_it_is_whatever_the_kind():
    assert [words(Said("does not apply"), k) for k in ("x", "pct", "usd", "frac")] == ["does not apply"] * 4
    assert words("does not apply", "x") == "does not apply×"


def test_why_an_arm_does_not_read_names_the_error_and_its_text():
    assert why(KeyError("entry")) == "KeyError: 'entry'"


def test_a_setting_one_arm_leaves_to_the_default_reads_so_and_one_no_arm_holds_is_left_out():
    doc = arm_settings(
        "mod",
        [("a", {"delta": 0.16, "stop": 2}, {}), ("b", {"delta": 0.1}, {})],
        TABLE,
        skip=(),
    )
    a, b = (dict((r["key"], r["value"]) for r in arm["rows"]) for arm in doc["arms"])
    assert a == {"mod:delta": "0.16", "mod:stop": "2×"}
    assert b == {"mod:delta": "0.1", "mod:stop": DEFAULT}


def test_a_key_an_arm_sets_that_the_table_does_not_know_shows_in_every_arm_and_a_skipped_one_never():
    doc = arm_settings(
        "mod",
        [
            ("a", {"delta": 0.2, "secret": 1, "novel": 3}, {"novel": 3, "secret": 1, "_note": "x"}),
            ("b", {"delta": 0.2, "secret": 1}, {}),
        ],
        TABLE,
        skip={"secret"},
    )
    a, b = ([(r["section"], r["key"], r["value"]) for r in arm["rows"]] for arm in doc["arms"])
    assert a == [("TRADE", "mod:delta", "0.2"), ("OTHER", "mod:novel", "3")]
    assert b == [("TRADE", "mod:delta", "0.2"), ("OTHER", "mod:novel", DEFAULT)]


def test_rows_for_the_keys_asked():
    assert [r["key"] for r in arm_rows("mod", {"delta": 0.2, "stop": 2}, TABLE, {"stop"})] == ["mod:stop"]


def test_the_shared_rows_and_the_automation_fragment_come_first():
    doc = arm_settings(
        "mod",
        [("a", {"delta": 0.2}, {})],
        TABLE,
        skip=(),
        shared=lambda p: (
            {"size": {"contracts": 1}},
            [{"section": "TRADE", "key": "symbol", "label": "S", "value": "SPX"}],
        ),
    )
    arm = doc["arms"][0]
    assert arm["spec"] == {"size": {"contracts": 1}}
    assert [r["key"] for r in arm["rows"]] == ["symbol", "mod:delta"]


def test_the_keys_neither_worded_nor_skipped():
    assert unknown_keys(["delta", "zeta", "secret", "novel", "_note", "x_header"], TABLE, {"secret"}) == [
        "novel",
        "zeta",
    ]


def test_a_later_arm_lines_up_too_and_a_key_only_the_merge_holds_gets_no_row():
    doc = arm_settings(
        "mod",
        [
            ("a", {"delta": 0.2, "inherited": 1}, {}),
            ("b", {"delta": 0.2, "stop": 2, "inherited": 1, "novel": 3}, {"stop": 2, "novel": 3}),
        ],
        TABLE,
        skip=(),
    )
    a, b = ({r["key"]: r["value"] for r in arm["rows"]} for arm in doc["arms"])
    assert a == {"mod:delta": "0.2", "mod:stop": DEFAULT, "mod:novel": DEFAULT}
    assert b == {"mod:delta": "0.2", "mod:stop": "2×", "mod:novel": "3"}


MODULE_WIDE = (
    Setting("delta", "TRADE", "Short delta", absent="none: a naked put"),
    Setting("window", "ENTRY", "Window", "min", scope="module"),
)


def test_a_module_wide_setting_reads_the_module_and_an_arm_that_sets_it_is_told_it_is_not_read():
    doc = arm_settings(
        "mod",
        [("a", {"delta": 0.2, "window": 99}, {"window": 99}), ("b", {"window": 10}, {})],
        MODULE_WIDE,
        skip=(),
        base={"window": 10},
    )
    a, b = (
        {r["key"]: (r["section"], r["value"], r.get("scope")) for r in arm["rows"]} for arm in doc["arms"]
    )
    assert a["mod:window"] == ("ENTRY", "10 min", "module") == b["mod:window"]
    # The arm's own value runs nowhere: it says so, in every arm, so the rows still line up.
    assert a["mod:window:arm"] == ("OTHER", "99 min, not read: the module's value runs", None)
    assert b["mod:window:arm"] == ("OTHER", "not set", None)
    assert a["mod:delta"][1] == "0.2" and b["mod:delta"][1] == "none: a naked put"
    labels = [r["label"] for r in doc["arms"][0]["rows"] if r["key"] == "mod:window:arm"]
    assert labels == ["Window, set on this arm"]


def test_a_module_wide_setting_the_module_has_none_of_reads_absent_never_the_arm_s_value():
    doc = arm_settings("mod", [("a", {"window": 99}, {"window": 99})], MODULE_WIDE, skip=(), base={})
    rows = {r["key"]: r["value"] for r in doc["arms"][0]["rows"]}
    assert "mod:window" not in rows
    assert rows["mod:window:arm"] == "99 min, not read: the module's value runs"


def test_each_arm_carries_its_state_and_the_module_its_note():
    doc = arm_settings(
        "mod",
        [("a", {}, {}), ("b", {}, {}), ("c", {}, {})],
        TABLE,
        skip=(),
        states={"b": ("off", None), "c": ("retired", "retired 2026-10-15")},
        note="winding down",
    )
    assert [(a["name"], a["state"], a["reason"]) for a in doc["arms"]] == [
        ("a", "running", None),
        ("b", "off", None),
        ("c", "retired", "retired 2026-10-15"),
    ]
    assert doc["note"] == "winding down"
    assert arm_settings("mod", [("a", {}, {})], TABLE, skip=())["note"] is None


def test_a_state_or_scope_the_tab_cannot_read_is_refused():
    import pytest

    with pytest.raises(ValueError):
        Setting("x", "TRADE", "X", scope="arms")
    with pytest.raises(ValueError):
        arm_settings("mod", [("a", {}, {})], TABLE, skip=(), states={"a": ("asleep", None)})
    with pytest.raises(ValueError):
        arm_settings("mod", [("a", {}, {})], TABLE, skip=(), states={"typo": ("off", None)})
