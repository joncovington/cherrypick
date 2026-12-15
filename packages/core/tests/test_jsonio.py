"""The shared atomic JSON writer: the two formatting knobs its callers depend on."""

import json

import pytest

from cherrypick.core import jsonio, regimecuts


def test_compact_form_is_one_line(tmp_path):
    target = jsonio.write_json_atomic(tmp_path / "req.json", {"a": [1, 2]}, indent=None)
    assert target.read_text(encoding="utf-8") == '{"a": [1, 2]}'


def test_strict_default_refuses_and_leaves_nothing_behind(tmp_path):
    """`default=None` is advice's and the stream requests' posture: a non-JSON value is an error,
    and because the text is encoded before the tmp file opens, the refusal leaves no file."""
    target = tmp_path / "sub" / "advice.json"
    with pytest.raises(TypeError):
        jsonio.write_json_atomic(target, {"when": {1, 2}}, default=None)
    assert list(target.parent.iterdir()) == []


def test_default_writes_a_non_json_value_as_its_str(tmp_path):
    target = jsonio.write_json_atomic(tmp_path / "x.json", {"s": {"only"}})
    assert json.loads(target.read_text(encoding="utf-8")) == {"s": "{'only'}"}


def test_a_replace_held_for_a_moment_is_retried_and_one_held_for_good_raises(monkeypatch, tmp_path):
    """Windows refuses a replace onto a file another process holds open for a moment; the
    supervisor died seven times on that before the retry existed (2026-09-21 to 10-08)."""
    calls = {"n": 0}
    real = jsonio.os.replace

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError(5, "Access is denied")
        real(src, dst)

    monkeypatch.setattr(jsonio, "_REPLACE_PAUSE_S", 0)
    monkeypatch.setattr(jsonio.os, "replace", flaky)
    target = jsonio.write_json_atomic(tmp_path / "x.json", {"a": 1})
    assert calls["n"] == 3 and json.loads(target.read_text(encoding="utf-8")) == {"a": 1}

    def held(src, dst):
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(jsonio.os, "replace", held)
    with pytest.raises(PermissionError):
        jsonio.write_json_atomic(tmp_path / "y.json", {"a": 1})
    assert [p.name for p in tmp_path.iterdir()] == ["x.json"], "the temp file of the write that gave up goes"


def test_a_second_writer_to_the_same_target_does_not_take_the_firsts_temp_file(monkeypatch, tmp_path):
    """Two runs of one spec write the same pending-run file at once (#1871): the second write lands
    whole inside the first writer's replace, the worst moment for it."""
    target = tmp_path / "pending.json"
    real = jsonio.os.replace

    def second_writer_first(src, dst):
        monkeypatch.setattr(jsonio.os, "replace", real)  # the nested write replaces for real
        jsonio.write_text_atomic(target, "second")
        assert target.read_text(encoding="utf-8") == "second"
        real(src, dst)

    monkeypatch.setattr(jsonio.os, "replace", second_writer_first)
    jsonio.write_text_atomic(target, "first")
    assert target.read_text(encoding="utf-8") == "first", "each replace moved its own writer's text"
    assert [p.name for p in tmp_path.iterdir()] == ["pending.json"]


def test_a_write_that_raises_leaves_no_temp_file_and_keeps_the_old_text(tmp_path):
    target = jsonio.write_text_atomic(tmp_path / "x.txt", "kept")
    with pytest.raises(UnicodeEncodeError):
        # A lone surrogate is refused by the encoder, after the temp file is open.
        jsonio.write_text_atomic(target, "half " + chr(0xD800))
    assert target.read_text(encoding="utf-8") == "kept"
    assert [p.name for p in tmp_path.iterdir()] == ["x.txt"]


def test_the_canonical_form_ignores_key_order_and_the_hash_tells_one_change():
    a = {"b": [1, {"y": 2, "x": "é"}], "a": None}
    b = {"a": None, "b": [1, {"x": "é", "y": 2}]}
    assert jsonio.canonical_json(a) == jsonio.canonical_json(b) == '{"a":null,"b":[1,{"x":"é","y":2}]}'
    assert jsonio.canonical_sha256(a) == jsonio.canonical_sha256(b) and len(jsonio.canonical_sha256(a)) == 64
    assert jsonio.canonical_sha256({**a, "a": 0}) != jsonio.canonical_sha256(a)
    assert jsonio.canonical_sha256({"b": [{"y": 2, "x": "é"}, 1], "a": None}) != jsonio.canonical_sha256(a), (
        "a list's order is part of its value"
    )


def test_regimecuts_still_exports_the_same_function():
    assert regimecuts.write_json_atomic is jsonio.write_json_atomic
