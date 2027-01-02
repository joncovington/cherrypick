"""The Groups page's view and check: each automation's own switch beside its group's, and a change
checked by the same load the loop runs, so the page can write only what the loop would accept."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from cherrypick.automations import arms, groupedit
from cherrypick.automations import config as config_mod

SHIPPED = sorted(arms.ARMS)


def _automations_on() -> dict:
    return {"enabled": True}


def test_the_view_lists_every_group_with_each_members_own_switch():
    cfg = {"groups": {"default": {"enabled": False}}, "automations": {"iron-fly-1000": {"enabled": False}}}
    v = groupedit.view(cfg)
    (g,) = v["groups"]
    assert g["name"] == "default" and g["enabled"] is False
    assert [m["name"] for m in g["members"]] == SHIPPED
    own = {m["name"]: m["enabled"] for m in g["members"]}
    # The group being off does not show as each member off: the member's own switch is what is listed.
    assert own["iron-fly-1000"] is False and own["iron-condor-1345"] is True
    assert v["ungrouped"] == []
    assert all(m["shipped"] for m in g["members"])


def test_a_group_not_named_in_the_file_shows_on_as_the_loop_reads_it():
    (g,) = groupedit.view({})["groups"]
    assert g["enabled"] is True and "allocation" not in g


def test_a_valid_change_returns_the_block_and_the_moves_to_write():
    cfg = {"groups": {"_note": "kept", "default": {"enabled": False, "_why": "kept too"}}}  # not yet run
    r = groupedit.check(
        cfg,
        {
            "groups": {"default": {"enabled": False, "max_risk": 2000}, "gold": {"enabled": False}},
            "members": {"gld-call-spread-1dte": "gold"},
        },
    )
    assert r["problems"] == []
    assert r["block"] == {
        "_note": "kept",
        "default": {"_why": "kept too", "enabled": False, "max_risk": 2000},
        "gold": {"enabled": False},
    }
    assert r["moves"] == {"gld-call-spread-1dte": "gold"}
    # Laid over the config, the loop loads it: the moved automation is in its new group, off with it.
    after = config_mod.load_arms(
        {**cfg, "groups": r["block"], "automations": {"gld-call-spread-1dte": {"group": "gold"}}}
    )
    assert (
        after["gld-call-spread-1dte"]["group"] == "gold" and after["gld-call-spread-1dte"]["enabled"] is False
    )


def test_an_automation_taken_out_of_every_group_is_written_as_null():
    r = groupedit.check(
        {}, {"groups": {"default": _automations_on()}, "members": {"gld-call-spread-1dte": None}}
    )
    assert r["problems"] == [] and r["moves"] == {"gld-call-spread-1dte": None}
    after = config_mod.load_arms({"automations": {"gld-call-spread-1dte": {"group": None}}})
    assert after["gld-call-spread-1dte"].get("group") is None
    assert {
        m["name"]
        for m in groupedit.view({"automations": {"gld-call-spread-1dte": {"group": None}}})["ungrouped"]
    } == {"gld-call-spread-1dte"}


def test_a_group_emptied_of_members_is_dropped_from_the_block():
    moves = {n: "rest" for n in SHIPPED}
    r = groupedit.check(
        {"groups": {"default": {"enabled": True}}}, {"groups": {"rest": _automations_on()}, "members": moves}
    )
    assert r["problems"] == [] and set(r["block"]) == {"rest"}


def test_the_loops_own_rules_refuse_a_bad_change():
    over = groupedit.check(
        {},
        {
            "groups": {
                "default": {
                    "enabled": True,
                    "allocation": 1000,
                    "shares": {"iron-fly-1000": 60, "iron-condor-1345": 60},
                }
            },
            "members": {},
        },
    )
    assert over["block"] is None and any("more than 100" in p for p in over["problems"])
    outsider = groupedit.check(
        {"automations": {"gld-call-spread-1dte": {"group": None}}},
        {
            "groups": {"default": {"enabled": True, "max_risk": 500, "shares": {"gld-call-spread-1dte": 10}}},
            "members": {},
        },
    )
    assert any("not a member" in p for p in outsider["problems"])
    nothing = groupedit.check(
        {}, {"groups": {"default": {"enabled": True, "shares": {"iron-fly-1000": 10}}}, "members": {}}
    )
    assert any("share of nothing" in p for p in nothing["problems"])


def test_a_group_with_members_must_say_whether_it_is_on_and_names_are_checked():
    r = groupedit.check({}, {"groups": {}, "members": {}})
    assert r["problems"] == ["groups.default: has members, so say whether it is on"]
    r = groupedit.check({}, {"groups": {"default": {"enabled": "yes"}}, "members": {}})
    assert any("enabled: true or false" in p for p in r["problems"])
    r = groupedit.check(
        {}, {"groups": {"default": _automations_on()}, "members": {"nope": "x", "iron-fly-1000": " pad"}}
    )
    assert "members.nope: no such automation" in r["problems"]
    assert "members.iron-fly-1000: a group name, or null for none" in r["problems"]
    r = groupedit.check({}, {"groups": {"default": {"enabled": True, "colour": "red"}}, "members": {}})
    assert r["problems"] == ["groups.default: unknown key 'colour'"]


WED = date(2026, 11, 18)


def test_each_automation_is_named_with_the_one_thing_that_stops_it():
    cfg = {
        "groups": {"default": {"enabled": False}},
        "automations": {
            "iron-fly-1000": {"enabled": False},
            "gld-call-spread-1dte": {"group": None, "start": "2026-11-20"},
            "gld-call-spread-20d": {"group": None},
        },
    }
    v = groupedit.view(cfg, WED)
    assert v["today"] == "2026-11-18" and v["next_session"] == "2026-11-19"
    rows = {m["name"]: m for g in v["groups"] for m in g["members"]} | {m["name"]: m for m in v["ungrouped"]}
    assert rows["iron-fly-1000"]["state"] == "off_own"  # its own switch, though its group is off too
    assert rows["iron-condor-1345"]["state"] == "off_group"
    # In no group, an automation answers to its own switch and its start alone.
    assert (rows["gld-call-spread-1dte"]["state"], rows["gld-call-spread-1dte"]["from"]) == (
        "waiting",
        "2026-11-20",
    )
    assert rows["gld-call-spread-20d"]["state"] == "on"
    assert v["counts"] == {"on": 1, "waiting": 1, "off_group": 5, "off_own": 1, "retired": 0}


def test_a_group_switched_on_starts_at_the_next_session():
    r = groupedit.check(
        {"groups": {"default": {"enabled": False}}}, {"groups": {"default": {"enabled": True}}}, WED
    )
    assert r["problems"] == [] and r["block"] == {"default": {"enabled": True, "start": "2026-11-19"}}
    assert r["notes"] == ["default switches on from 2026-11-19, the next session"]
    states = {m["state"] for m in r["after"]["groups"][0]["members"]}
    assert states == {"waiting"}
    # A later start the page gives is kept; a group already on is left as it is.
    r = groupedit.check(
        {"groups": {"default": {"enabled": False}}},
        {"groups": {"default": {"enabled": True, "start": "2026-12-01"}}},
        WED,
    )
    assert r["block"]["default"]["start"] == "2026-12-01"
    r = groupedit.check({}, {"groups": {"default": {"enabled": True}}}, WED)
    assert "start" not in r["block"]["default"]


def _et(d: date, hh: int, mm: int) -> datetime:
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=ZoneInfo("America/New_York"))


def test_the_next_session_is_the_first_one_not_yet_open():
    mon = date(2026, 11, 30)
    assert groupedit.next_session(_et(mon, 2, 0)) == mon  # before the open: today's session
    assert groupedit.next_session(_et(mon, 9, 29)) == mon
    assert groupedit.next_session(_et(mon, 9, 30)) == date(2026, 12, 1)  # open: never mid-day
    assert groupedit.next_session(_et(mon, 17, 0)) == date(2026, 12, 1)
    assert groupedit.next_session(_et(date(2026, 11, 28), 8, 0)) == mon  # a Saturday
    assert groupedit.next_session(_et(date(2026, 11, 26), 8, 0)) == date(2026, 11, 27)  # Thanksgiving
    assert groupedit.next_session(_et(date(2026, 11, 27), 8, 0)) == date(2026, 11, 27)  # a half day opens
    # Read in ET whatever zone the clock gives: 13:00 UTC is 08:00 ET, before the open.
    assert groupedit.next_session(datetime(2026, 11, 30, 13, 0, tzinfo=UTC)) == mon
    assert groupedit.next_session(mon) == date(2026, 12, 1)  # a plain date: after its open


def test_a_switch_made_before_the_open_starts_that_session():
    mon = date(2026, 11, 30)
    cfg = {"groups": {"default": {"enabled": False}}, "automations": {"iron-fly-1000": {"enabled": False}}}
    r = groupedit.check(
        cfg,
        {"groups": {"default": {"enabled": True}}, "switches": {"iron-fly-1000": True}},
        _et(mon, 2, 0),
    )
    assert r["problems"] == []
    assert r["block"]["default"]["start"] == "2026-11-30"
    assert r["switches"]["iron-fly-1000"] == {"enabled": True, "start": "2026-11-30"}
    assert r["notes"][0] == "default switches on from 2026-11-30, today: its entry is still ahead"
    assert groupedit.view(cfg, _et(mon, 2, 0))["next_session"] == "2026-11-30"
    assert groupedit.view(cfg, _et(mon, 10, 0))["next_session"] == "2026-12-01"


def test_a_switch_in_the_session_starts_today_while_its_entry_is_more_than_the_lead_away():
    mon, tue = date(2026, 11, 30), "2026-12-01"
    off = {"automations": {"iron-fly-1000": {"enabled": False}, "iron-condor-1345": {"enabled": False}}}

    def starts(hh, mm, cfg=off):
        r = groupedit.check(
            cfg,
            {
                "groups": {"default": _automations_on()},
                "switches": {"iron-fly-1000": True, "iron-condor-1345": True},
            },
            _et(mon, hh, mm),
        )
        assert r["problems"] == []
        return {n: e["start"] for n, e in r["switches"].items()}

    # iron-fly-1000 enters at 10:00, iron-condor-1345 at 13:45; the stream lead is 10 minutes.
    assert starts(9, 49) == {"iron-fly-1000": "2026-11-30", "iron-condor-1345": "2026-11-30"}
    assert starts(9, 50) == {"iron-fly-1000": tue, "iron-condor-1345": "2026-11-30"}  # inside the lead
    assert starts(13, 35) == {"iron-fly-1000": tue, "iron-condor-1345": tue}
    assert starts(17, 0) == {"iron-fly-1000": tue, "iron-condor-1345": tue}
    on = {"groups": {"default": _automations_on()}, "switches": {"iron-fly-1000": True}}
    sat = groupedit.check(off, on, _et(date(2026, 11, 28), 12, 0))
    assert sat["switches"]["iron-fly-1000"]["start"] == "2026-11-30"
    # A group starts today only when every member it sets trading may: at 09:55 the 10:00 fly is in its lead.
    grp = {"groups": {"default": {"enabled": False}}, "automations": {"iron-fly-1000": {"enabled": False}}}
    r = groupedit.check(grp, {"groups": {"default": {"enabled": True}}}, _et(mon, 9, 55))
    # The fly is off, so it does not hold the group back.
    assert r["block"]["default"]["start"] == "2026-11-30"
    r = groupedit.check(
        grp, {"groups": {"default": {"enabled": True}}, "switches": {"iron-fly-1000": True}}, _et(mon, 9, 55)
    )
    assert r["block"]["default"]["start"] == tue
    assert r["notes"][0] == f"default switches on from {tue}, the next session"
    # The page reads the same answers before any change: each automation's and each group's on_from.
    v = groupedit.view(off, _et(mon, 9, 55))
    rows = {m["name"]: m for m in v["groups"][0]["members"]}
    assert (rows["iron-fly-1000"]["on_from"], rows["iron-condor-1345"]["on_from"]) == (tue, "2026-11-30")
    assert (rows["iron-fly-1000"]["earliest"], rows["iron-condor-1345"]["earliest"]) == (tue, "2026-11-30")
    assert v["groups"][0]["on_from"] == "2026-11-30"  # the fly is off, so it does not count
    assert v["next_session"] == tue  # a budget change: the session has opened
    v = groupedit.view(grp, _et(mon, 9, 55))
    assert v["groups"][0]["on_from"] == "2026-11-30"


def test_a_half_day_is_no_first_session_and_a_naive_clock_is_read_as_et():
    fly = arms.load_arms({})["iron-fly-1000"]  # enters at 10:00
    fri = date(2026, 11, 27)  # 13:00 close: no new entries
    assert groupedit.start_for(fly, _et(fri, 8, 0), 10) == date(2026, 11, 30)
    assert groupedit.next_session(_et(fri, 8, 0)) == fri  # a budget change: the session still opens
    mon = date(2026, 11, 30)
    assert groupedit.start_for(fly, datetime(2026, 11, 30, 9, 0), 10) == mon  # 09:00 ET, whatever the host
    assert groupedit.next_session(datetime(2026, 11, 30, 9, 0)) == mon
    # 01:00 UTC Tuesday is 20:00 ET Monday: after Monday's close.
    assert groupedit.next_session(datetime(2026, 12, 1, 1, 0, tzinfo=UTC)) == date(2026, 12, 1)
    assert groupedit.start_for(fly, datetime(2026, 12, 1, 1, 0, tzinfo=UTC), 10) == date(2026, 12, 1)


def test_an_automation_switched_on_starts_at_the_next_session_and_off_is_written_as_is():
    cfg = {"automations": {"iron-fly-1000": {"enabled": False}}}
    r = groupedit.check(
        cfg,
        {
            "groups": {"default": _automations_on()},
            "switches": {"iron-fly-1000": True, "long-put-1030": False},
        },
        WED,
    )
    assert r["problems"] == []
    assert r["switches"] == {
        "iron-fly-1000": {"enabled": True, "start": "2026-11-19"},
        "long-put-1030": {"enabled": False},
    }
    rows = {m["name"]: m for m in r["after"]["groups"][0]["members"]}
    assert (rows["iron-fly-1000"]["state"], rows["iron-fly-1000"]["from"]) == ("waiting", "2026-11-19")
    assert rows["long-put-1030"]["state"] == "off_own"
    # A switch to what it already is, is no switch.
    r = groupedit.check(
        cfg, {"groups": {"default": _automations_on()}, "switches": {"long-put-1030": True}}, WED
    )
    assert r["switches"] == {}


def test_a_switch_with_a_forward_rule_keeps_the_start_its_rule_reads_from(monkeypatch):
    arm = {
        **arms.ARMS["iron-fly-1000"],
        "enabled": False,
        "start": "2026-10-01",
        "forward": {"measure": "net"},
    }
    monkeypatch.setattr(groupedit, "_own_arms", lambda config: {**arms.ARMS, "iron-fly-1000": arm})
    monkeypatch.setattr(config_mod, "load_arms", lambda config, **kw: {**arms.ARMS, "iron-fly-1000": arm})
    r = groupedit.check(
        {}, {"groups": {"default": _automations_on()}, "switches": {"iron-fly-1000": True}}, WED
    )
    assert r["switches"] == {"iron-fly-1000": {"enabled": True}}
    assert r["notes"] == ["iron-fly-1000 keeps its start 2026-10-01: its forward rule reads from it"]


def test_a_group_or_automation_switched_back_on_keeps_the_start_its_record_began_while_it_starts_today():
    mon = date(2026, 11, 30)
    cfg = {
        "groups": {"default": {"enabled": False, "start": "2026-11-23"}},
        "automations": {"iron-fly-1000": {"enabled": False, "start": "2026-11-23"}},
    }
    on = {
        "groups": {"default": {"enabled": True, "start": "2026-11-23"}},
        "switches": {"iron-fly-1000": True},
    }
    r = groupedit.check(cfg, on, _et(mon, 2, 0))  # before the open: it would start today anyway
    assert r["problems"] == []
    assert r["block"]["default"]["start"] == "2026-11-23"
    assert r["switches"]["iron-fly-1000"] == {"enabled": True}  # its 11-23 kept, nothing written
    assert "default switches on today and keeps its start 2026-11-23" in r["notes"]
    assert "iron-fly-1000 switches on today and keeps its start 2026-11-23" in r["notes"]
    # Inside the session with the fly's 10:00 entry gone, it could not start today: tomorrow is written.
    r = groupedit.check(cfg, on, _et(mon, 12, 0))
    assert r["block"]["default"]["start"] == "2026-12-01"
    assert r["switches"]["iron-fly-1000"] == {"enabled": True, "start": "2026-12-01"}


def test_an_automations_own_start_is_set_from_the_first_session_it_could_still_start():
    mon = date(2026, 11, 30)
    cfg = {"automations": {"iron-fly-1000": {"start": "2026-12-01"}, "iron-condor-1345": {"enabled": False}}}
    grp = {"default": _automations_on()}

    def run(starts, switches=None, at=None):
        proposal = {"groups": grp, "switches": switches or {}, "starts": starts}
        return groupedit.check(cfg, proposal, at or _et(mon, 2, 0))

    r = run({"iron-fly-1000": "2026-11-30"})
    assert r["problems"] == [] and r["switches"] == {"iron-fly-1000": {"start": "2026-11-30"}}
    assert r["notes"] == ["iron-fly-1000 starts 2026-11-30"]
    rows = {m["name"]: m for m in r["after"]["groups"][0]["members"]}
    assert (rows["iron-fly-1000"]["start"], rows["iron-fly-1000"]["state"]) == ("2026-11-30", "on")
    # Inside the lead of its 10:00 entry, today is too late; a later date is fine.
    r = run({"iron-fly-1000": "2026-11-30"}, at=_et(mon, 9, 55))
    assert r["problems"] == ["starts.iron-fly-1000: the earliest it can start is 2026-12-01"]
    assert r["block"] is None and r["switches"] == {}
    assert run({"iron-fly-1000": "2026-12-04"}, at=_et(mon, 9, 55))["problems"] == []
    # The same start as now is no change; a bad date and an unknown name are refused.
    assert run({"iron-fly-1000": "2026-12-01"})["switches"] == {}
    assert run({"iron-fly-1000": "12/01/2026"})["problems"] == ["starts.iron-fly-1000: a date, YYYY-MM-DD"]
    assert run({"nope": "2026-12-01"})["problems"] == ["starts.nope: no such automation"]
    # Set with a switch on, the start given is the one written.
    r = run({"iron-condor-1345": "2026-12-02"}, {"iron-condor-1345": True})
    assert r["switches"]["iron-condor-1345"] == {"enabled": True, "start": "2026-12-02"}
    assert "iron-condor-1345 switches on; its start becomes 2026-12-02" in r["notes"]
    # Set with a switch off, it is written with it, never dropped.
    cfg["automations"]["iron-condor-1345"] = {"enabled": True}
    r = run({"iron-condor-1345": "2026-12-03"}, {"iron-condor-1345": False})
    assert r["switches"]["iron-condor-1345"] == {"enabled": False, "start": "2026-12-03"}


def test_a_forward_rules_start_is_never_moved_once_it_has_come(monkeypatch):
    def with_start(start, switch=False):
        arm = {**arms.ARMS["iron-fly-1000"], "start": start, "forward": {"measure": "net"}}
        arm["enabled"] = not switch
        monkeypatch.setattr(groupedit, "_own_arms", lambda config: {**arms.ARMS, "iron-fly-1000": arm})
        monkeypatch.setattr(config_mod, "load_arms", lambda config, **kw: {**arms.ARMS, "iron-fly-1000": arm})
        proposal = {"groups": {"default": _automations_on()}, "starts": {"iron-fly-1000": "2026-12-07"}}
        if switch:
            proposal["switches"] = {"iron-fly-1000": True}
        return groupedit.check({}, proposal, _et(date(2026, 11, 30), 2, 0))

    assert with_start("2026-11-30")["problems"] == [
        "starts.iron-fly-1000: its forward rule reads from 2026-11-30, which has come"
    ]
    assert with_start("2026-12-01")["switches"] == {"iron-fly-1000": {"start": "2026-12-07"}}
    # Still ahead, it moves with a switch on too: the start set is written, not the one it had.
    r = with_start("2026-12-01", switch=True)
    assert r["problems"] == []
    assert r["switches"] == {"iron-fly-1000": {"enabled": True, "start": "2026-12-07"}}


def test_a_bad_switch_is_refused():
    r = groupedit.check(
        {}, {"groups": {"default": _automations_on()}, "switches": {"nope": True, "iron-fly-1000": "on"}}, WED
    )
    assert "switches.nope: no such automation" in r["problems"]
    assert "switches.iron-fly-1000: true or false" in r["problems"]
    assert r["block"] is None and r["switches"] == {}


def test_an_unchanged_member_is_not_a_move():
    r = groupedit.check(
        {}, {"groups": {"default": _automations_on()}, "members": {"iron-fly-1000": "default"}}
    )
    assert r["problems"] == [] and r["moves"] == {}


def test_each_member_says_what_it_trades_in_the_builders_words(tmp_path, capsys):
    from cherrypick.automations import cli

    path = tmp_path / "automations.json"
    path.write_text("{}", encoding="utf-8")
    assert cli.main(["--config", str(path), "builder"]) == 0
    built = {a["name"]: a["structure"] for a in json.loads(capsys.readouterr().out)["automations"]}
    (g,) = groupedit.view({})["groups"]
    assert {m["name"]: m["structure"] for m in g["members"]} == built
    assert {m["name"]: m["structure"] for m in g["members"]}["iron-condor-1345"] == "Iron condor"


def test_the_builder_says_each_automations_state_as_the_groups_page_does(tmp_path, capsys):
    from cherrypick.automations import cli

    cfg = {
        "groups": {"default": {"enabled": False}},
        "automations": {
            "iron-fly-1000": {"enabled": False},
            "iron-condor-1345": {"group": None},
            "put-spread-1300": {"enabled": False, "retired": "2026-11-21"},
        },
    }
    path = tmp_path / "automations.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    assert cli.main(["--config", str(path), "builder"]) == 0
    got = {a["name"]: a["state"] for a in json.loads(capsys.readouterr().out)["automations"]}
    v = groupedit.view(cfg)
    want = {m["name"]: m["state"] for m in [*v["ungrouped"], *(m for g in v["groups"] for m in g["members"])]}
    assert got == want
    assert (got["iron-fly-1000"], got["put-spread-1300"]) == ("off_own", "retired")
    assert "off_group" in got.values()
