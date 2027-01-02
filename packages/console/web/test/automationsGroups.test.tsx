import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AutomationsDay, GroupsChange, GroupsCheckResult, GroupsEditMember, GroupsEditView } from "@console/shared";
import {
  addable,
  afterMap,
  changeItems,
  changeToSend,
  emptyGroups,
  impact,
  keepIn,
  moveTo,
  placement,
  removeFromGroup,
  saveReady,
  setShare,
  startDraft,
  switchOwn,
  whatHappens,
} from "../src/pages/Automations/groupDraft";
import { AutomationsGroupsHead, GroupsCard, GroupsFlow, groupLeaf, rightGroup } from "../src/pages/Automations/AutomationsGroups";
import { SaveBar } from "../src/pages/Automations/GroupSaveBar";
import { GroupView } from "../src/pages/Automations/GroupView";
import { type GroupProps, answer, firstDay, nextChance } from "../src/pages/Automations/GroupMembers";
import { amount } from "../src/pages/Automations/groupParts";
import { RetiredSection, retiredWords } from "../src/pages/Automations/RetiredSection";
import fs from "node:fs";
import path from "node:path";
import { AUTOMATIONS_SLIDES } from "../src/lightbox/navGroups";

const html = (el: React.ReactElement, url = "/automations/groups") =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[url]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");

const m = (name: string, over: Partial<GroupsEditMember> = {}): GroupsEditMember => ({
  name,
  enabled: true,
  start: null,
  state: "off_group",
  from: null,
  verdict: "no_verdict",
  symbol: "SPX",
  shipped: true,
  forward: false,
  ...over,
});

const VIEW: GroupsEditView = {
  today: "2026-11-18",
  next_session: "2026-11-19",
  counts: { on: 0, waiting: 0, off_group: 2, off_own: 1, retired: 0 },
  groups: [
    {
      name: "default",
      enabled: false,
      max_risk: 2000,
      shares: { "iron-condor-1345": 50 },
      members: [m("iron-condor-1345", { verdict: "passed" }), m("iron-fly-1000", { verdict: "failed" })],
    },
  ],
  ungrouped: [m("par-a1-fly-1000", { enabled: false, state: "off_own", verdict: null })],
};

describe("the draft", () => {
  it("starts from the groups as they are, nothing moved or switched", () => {
    const d = startDraft(VIEW);
    expect(d).toEqual({
      groups: { default: { enabled: false, max_risk: 2000, shares: { "iron-condor-1345": 50 } } },
      members: {},
      switches: {},
    });
    expect(changeItems(VIEW, d)).toEqual([]);
  });

  it("carries a group's limits through, which the page does not edit", () => {
    const view: GroupsEditView = {
      ...VIEW,
      groups: VIEW.groups.map((g) => ({ ...g, per_day: 2, max_open: 3, exclude: "same_side" as const })),
    };
    const d = startDraft(view);
    expect(d.groups["default"]).toMatchObject({ per_day: 2, max_open: 3, exclude: "same_side" });
    expect(changeItems(view, d)).toEqual([]);
  });

  it("lists each change in words, and sends only what changes", () => {
    const d = startDraft(VIEW);
    const draft = {
      groups: { ...d.groups, default: { ...d.groups["default"]!, enabled: true } },
      members: { "par-a1-fly-1000": "default" },
      switches: { "par-a1-fly-1000": true, "iron-fly-1000": false },
    };
    const items = changeItems(VIEW, draft).map((c) => [c.where, c.what, c.was, c.becomes]);
    expect(items).toEqual([
      ["default", "group switch", "off", "on from Nov 19"],
      ["iron-fly-1000", "its own switch", "on", "off"],
      ["par-a1-fly-1000", "group", "no group", "default"],
      ["par-a1-fly-1000", "its own switch", "off", "on from Nov 19"],
    ]);
    expect(changeToSend(VIEW, draft)).toEqual({
      groups: { default: draft.groups.default },
      members: { "par-a1-fly-1000": "default" },
      switches: { "iron-fly-1000": false, "par-a1-fly-1000": true },
    });
    expect(placement(VIEW, draft).find((r) => r.m.name === "par-a1-fly-1000")).toMatchObject({ was: null, now: "default", on: true });
  });

  it("says the start the module gives a switch on, today while the entry is still ahead", () => {
    const today: GroupsEditView = {
      ...VIEW,
      groups: [{ ...VIEW.groups[0]!, on_from: "2026-11-18" }],
      ungrouped: [m("par-a1-fly-1000", { enabled: false, state: "off_own", verdict: null, on_from: "2026-11-18" })],
    };
    const d = startDraft(today);
    const draft = {
      groups: { ...d.groups, default: { ...d.groups["default"]!, enabled: true } },
      members: {},
      switches: { "par-a1-fly-1000": true },
    };
    expect(changeItems(today, draft).map((c) => [c.where, c.becomes])).toEqual([
      ["default", "on from Nov 18"],
      ["par-a1-fly-1000", "on from Nov 18"],
    ]);
    // A later start the page holds is kept.
    const later = { ...draft, groups: { default: { ...draft.groups.default, start: "2026-12-01" } } };
    expect(changeItems(today, later)[0]!.becomes).toBe("on from Dec 1");
    // Once the module's check answers, its written starts are the words: here the member's entry was inside the lead.
    const after: GroupsEditView = {
      ...today,
      groups: [{ ...today.groups[0]!, enabled: true, start: "2026-11-19" }],
      ungrouped: [m("par-a1-fly-1000", { start: "2026-11-19", state: "waiting", from: "2026-11-19" })],
    };
    expect(changeItems(today, draft, after).map((c) => [c.where, c.becomes])).toEqual([
      ["default", "on from Nov 19"],
      ["par-a1-fly-1000", "on from Nov 19"],
    ]);
  });

  it("lists an own start set on the page, sends it, and undoes it alone", () => {
    const view: GroupsEditView = {
      ...VIEW,
      groups: [
        { ...VIEW.groups[0]!, members: [m("iron-condor-1345", { start: "2026-12-01", earliest: "2026-11-18" }), m("iron-fly-1000")] },
      ],
    };
    const d = { ...startDraft(view), starts: { "iron-condor-1345": "2026-11-18" } };
    expect(changeItems(view, d).map((c) => [c.where, c.what, c.was, c.becomes])).toEqual([
      ["iron-condor-1345", "its first day", "Dec 1", "Nov 18"],
    ]);
    expect(changeToSend(view, d).starts).toEqual({ "iron-condor-1345": "2026-11-18" });
    const undone = changeItems(view, d)[0]!.undo(d);
    expect(undone).toEqual(startDraft(view));
    expect(changeItems(view, undone)).toEqual([]);
    // Set back to the start it has, it is no change and nothing is sent.
    const same = { ...startDraft(view), starts: { "iron-condor-1345": "2026-12-01" } };
    expect(changeItems(view, same)).toEqual([]);
    expect("starts" in changeToSend(view, same)).toBe(false);
  });

  it("undoes one change alone", () => {
    const d = startDraft(VIEW);
    const draft = { ...d, members: { "par-a1-fly-1000": "default" }, switches: { "iron-fly-1000": false } };
    const items = changeItems(VIEW, draft);
    const undone = items.find((c) => c.what === "its own switch")!.undo(draft);
    expect(undone).toEqual({ ...draft, switches: {} });
    expect(changeItems(VIEW, undone).map((c) => c.what)).toEqual(["group"]);
  });
});

describe("what a change does to trading", () => {
  it("is who starts and who stops, between the view now and the module's after", () => {
    const after: GroupsEditView = {
      ...VIEW,
      groups: [
        {
          ...VIEW.groups[0]!,
          members: [m("iron-condor-1345", { state: "waiting", from: "2026-11-19" }), m("iron-fly-1000", { state: "off_own" })],
        },
      ],
    };
    const now: GroupsEditView = {
      ...VIEW,
      groups: [{ ...VIEW.groups[0]!, members: [m("iron-condor-1345"), m("iron-fly-1000", { state: "on" })] }],
    };
    const r = impact(now, after);
    expect(r.starts.map((x) => x.name)).toEqual(["iron-condor-1345"]);
    expect(r.stops.map((x) => x.name)).toEqual(["iron-fly-1000"]);
  });
});

const GROUP = "/automations/groups?group=default";

describe("every group", () => {
  it("says how many trade, what stops the rest and where, with a row for each group and one for none", () => {
    const out = html(<GroupsFlow view={VIEW} />);
    expect(out).toContain("What is trading, and what stops the rest?");
    expect(out).toContain("0 of 3");
    expect(out).toContain("<small>default 2</small>");
    expect(out).toContain("<small>in no group 1</small>");
    expect(out).toContain('href="/automations/groups?group=default"');
    expect(out).toContain('href="/automations/groups?group=_none"');
    expect(out).toContain('role="switch" aria-checked="false" aria-label="default: group switch"');
    expect(out).toContain("New group");
  });

  it("shows no bar until something is staged", () => {
    const out = html(<GroupsFlow view={VIEW} />);
    expect(out).not.toContain("not saved");
    expect(out).not.toContain(">Save</button>");
  });

  it("leaves out the row for none when every automation is in a group", () => {
    expect(html(<GroupsFlow view={{ ...VIEW, ungrouped: [] }} />)).not.toContain("group=_none");
  });

  it("is a tab of the automations module, with a header of its own", () => {
    expect(AUTOMATIONS_SLIDES.map((s) => s.id)).toContain("groups");
    expect(html(<AutomationsGroupsHead />)).toContain(">paper</span>");
  });
});

describe("the title", () => {
  it("names the group in the address, and none on the page of every group", () => {
    const back = "/automations/groups";
    expect(groupLeaf(new URLSearchParams("group=default&automation=iron-fly-1000"))).toEqual({ name: "default", back });
    expect(groupLeaf(new URLSearchParams("group=_none"))).toEqual({ name: "in no group", back });
    expect(groupLeaf(new URLSearchParams(""))).toBeUndefined();
  });
});

describe("one group", () => {
  it("has its switch, and each automation's own beside what happens to it", () => {
    const out = html(<GroupsFlow view={VIEW} />, GROUP);
    expect(out).toContain('aria-label="default: group switch"');
    expect(out).toContain("nothing in it enters");
    expect(out).toContain('role="switch" aria-checked="true" aria-label="iron-condor-1345: its own switch"');
    expect(out).toContain('<span class="ag-what">its group is off</span>');
    expect(out).toContain("Add automations");
  });

  it("opens the first automation, or the one the address names, with the three things it needs", () => {
    const first = html(<GroupsFlow view={VIEW} />, GROUP);
    expect(first).toContain('href="/automations/automation/iron-condor-1345"');
    expect(first).toContain(">backtest passed</span>");
    expect(first).toMatch(/<li class="is-no">.{0,80}<b>Its group is off<\/b>/);
    expect(first).toMatch(/<li class="is-ok">.{0,80}<b>Its own switch is on<\/b>/);
    const named = html(<GroupsFlow view={VIEW} />, `${GROUP}&automation=iron-fly-1000`);
    expect(named).toContain('href="/automations/automation/iron-fly-1000"');
    expect(named).toContain(">backtest failed</span>");
  });

  it("offers a share only where the group has money or a cap", () => {
    expect(html(<GroupsFlow view={VIEW} />, GROUP)).toContain("Share of the cap</label>");
    const bare = { ...VIEW, groups: [{ name: "default", enabled: false, members: VIEW.groups[0]!.members }] };
    expect(html(<GroupsFlow view={bare} />, GROUP)).not.toContain("Share of the cap</label>");
  });

  it("locks a retired one, counts it apart, and leads to its own page", () => {
    const view: GroupsEditView = {
      ...VIEW,
      groups: [
        {
          ...VIEW.groups[0]!,
          members: [
            m("iron-condor-1345"),
            m("iron-fly-1000", { verdict: "failed", enabled: false, state: "retired", retired: "2026-11-21" }),
          ],
        },
      ],
    };
    const out = html(<GroupsFlow view={view} />, GROUP);
    expect(out).toContain(">in use 1</button>");
    expect(out).toContain(">retired 1</button>");
    expect(out).not.toContain("<b>iron-fly-1000</b>");
    // Named in the address, its part of the list is the one shown.
    const own = html(<GroupsFlow view={view} />, `${GROUP}&automation=iron-fly-1000`);
    expect(own).toContain("<b>iron-fly-1000</b>");
    expect(own).toContain('<span class="tgl-locked"');
    expect(own).not.toContain('aria-label="iron-fly-1000: its own switch"');
    expect(own).toContain('href="/automations/automation/iron-fly-1000#automation-retired"');
    expect(own).not.toContain("No first day set");
  });

  it("says so when no group has that name, and leads back", () => {
    const out = html(<GroupsFlow view={VIEW} />, "/automations/groups?group=gone");
    expect(out).toContain("No group is named gone");
    expect(out).toContain('href="/automations/groups"');
  });

  it("the automations in none have no switch, no budget and no way out of a group", () => {
    const out = html(<GroupsFlow view={VIEW} />, "/automations/groups?group=_none");
    expect(out).toContain("Which automations are in no group?");
    expect(out).toContain("it answers to its own switch alone");
    expect(out).not.toContain("Budget and limits");
    expect(out).not.toContain("Take it out of the group");
    expect(out).not.toContain("group switch");
  });

  it("draws twelve of a long list and offers the rest", () => {
    const many = Array.from({ length: 30 }, (_, i) => m(`auto-${String(i).padStart(2, "0")}`));
    const view = { ...VIEW, groups: [{ name: "default", enabled: false, members: many }] };
    const out = html(<GroupsFlow view={view} />, GROUP);
    expect(out).toContain("<b>auto-11</b>");
    expect(out).not.toContain("<b>auto-12</b>");
    expect(out).toContain("Show all 30");
    // One named in the address is drawn wherever it sits.
    expect(html(<GroupsFlow view={view} />, `${GROUP}&automation=auto-25`)).toContain("<b>auto-25</b>");
  });
});

describe("a group's budget", () => {
  const ran = (over = {}): GroupsEditView => ({
    ...VIEW,
    groups: [
      {
        ...VIEW.groups[0]!,
        enabled: true,
        allocation: 12000,
        budget: { today: { allocation: 10000 }, pending: { from: "2026-11-19", allocation: 12000 }, dated: true, history: [] },
        suggested: { allocation: 9300, members: [{ name: "iron-condor-1345", risk: 9300, why: null }] },
        ...over,
      },
    ],
  });

  it("is fixed once the group has run: today's amounts, what is waiting, and the day a change starts", () => {
    const out = html(<GroupsFlow view={ran()} />, GROUP);
    expect(out).toContain("<dt>Money</dt><dd>$10,000</dd>");
    expect(out).toContain("changes Nov 19");
    expect(out).toContain("money $12,000");
    expect(out).toContain("Change the budget from Nov 19");
    expect(out).toContain("fixed while it runs");
    expect(out).not.toContain('id="grp-default-allocation"');
  });

  it("is a form before that, each field named, with the suggested money beside it", () => {
    const out = html(
      <GroupsFlow view={ran({ allocation: undefined, budget: { today: {}, pending: null, dated: false, history: [] } })} />,
      GROUP,
    );
    for (const k of ["allocation", "max_risk", "per_day", "max_open", "exclude", "start"]) expect(out).toContain(`for="grp-default-${k}"`);
    expect(out).toContain("Use $9,300");
    expect(out).toContain("Where $9,300 comes from");
    expect(out).toContain("all optional");
  });

  it("reads an amount as typed, blank as none, and refuses what is not one", () => {
    expect(amount(" $12,500 ")).toBe(12500);
    expect(amount("")).toBeUndefined();
    for (const bad of ["0", "-5", "ten"]) expect(amount(bad)).toBeNull();
  });

  it("names the money and the cap in the change list, from the next trading day once it has run", () => {
    const view = ran({ max_risk: 2000 });
    const d = startDraft(view);
    const draft = { ...d, groups: { default: { ...d.groups.default!, allocation: 15000, max_risk: 1500 } } };
    expect(changeItems(view, draft).map((c) => [c.what, c.was, c.becomes])).toEqual([
      ["money", "$12,000", "$15,000 from Nov 19"],
      ["risk cap", "$2,000", "$1,500 from Nov 19"],
    ]);
  });
});

describe("whether it trades, in words", () => {
  it("names each state", () => {
    expect(whatHappens({ state: "on", from: null })).toBe("trades");
    expect(whatHappens({ state: "waiting", from: "2026-11-23" })).toBe("starts Nov 23");
    expect(whatHappens({ state: "off_group", from: null })).toBe("its group is off");
    expect(whatHappens({ state: "off_own", from: null })).toBe("its own switch is off");
    expect(whatHappens({ state: "retired", from: null })).toBe("retired");
    expect(whatHappens({ state: "on", from: null }, "asking")).toBe("asking…");
    // The module answered with a problem: the row stops asking.
    expect(whatHappens({ state: "on", from: null }, "refused")).toBe("cannot be saved yet");
  });

  it("answers by the module's state, and says what a staged change will do", () => {
    const on = m("a", { state: "on" });
    const off = m("a", { state: "off_own", enabled: false });
    const soon = m("a", { state: "waiting", from: "2026-11-19" });
    expect(answer(on, on, null, 0, "its next chance is today at 1:45 PM")).toEqual({
      word: "Yes",
      unit: "it trades",
      why: "its next chance is today at 1:45 PM",
    });
    expect(answer(off, off, null, 0, null)).toEqual({ word: "No", unit: "it does not trade", why: "its own switch is off" });
    expect(answer(on, off, null, 2, null)).toEqual({
      word: "No",
      unit: "it will not trade",
      why: "once you save; its 2 open trades are still managed",
    });
    expect(answer(off, soon, null, 0, null)).toEqual({ word: "Not yet", unit: "it starts Nov 19", why: "once you save" });
    // While the module is asked, no answer is guessed.
    expect(answer(on, on, "asking", 0, null).word).toBe("…");
    expect(answer(on, on, "refused", 0, null)).toEqual({ word: "…", unit: "", why: "the change cannot be saved yet; the bar says why" });
  });

  it("gives the next chance from the day's list, and says when it is full", () => {
    const due = (name: string, full: boolean) => ({ kind: "due", name, time: "13:45", full, rules: [] });
    const day = (later: unknown, ahead: unknown) => ({ ok: true, later, ahead }) as unknown as AutomationsDay;
    const items = [due("a", false), due("b", true)];
    const today = day({ session: "2026-11-18", weekday: "Wed", items }, null);
    expect(nextChance(today, "a")).toBe("its next chance is today at 1:45 PM");
    expect(nextChance(today, "b")).toBe("it holds the most it may, so one has to close first");
    expect(nextChance(today, "c")).toBeNull();
    expect(nextChance(day(null, { session: "2026-11-19", weekday: "Thu", items }), "a")).toBe("its next chance is Thu, Nov 19, at 1:45 PM");
    expect(nextChance(undefined, "a")).toBeNull();
  });
});

describe("the bar of changes that wait", () => {
  const d = startDraft(VIEW);
  const draft: GroupsChange = {
    ...d,
    groups: { default: { ...d.groups.default!, enabled: true } },
    switches: { "iron-fly-1000": false },
  };
  const after: GroupsEditView = {
    ...VIEW,
    groups: [
      {
        ...VIEW.groups[0]!,
        members: [
          m("iron-condor-1345", { state: "waiting", from: "2026-11-19", verdict: "failed" }),
          m("iron-fly-1000", { state: "off_own", enabled: false }),
        ],
      },
    ],
  };
  const bar = (check: GroupsCheckResult | null, over: GroupsChange = draft) =>
    html(<SaveBar view={VIEW} draft={over} edit={() => {}} check={check} saved={null} onSaved={() => {}} />);

  it("says who starts by the module's check, and a failed backtest among them, and can be saved", () => {
    const out = bar({ ok: true, problems: [], after });
    expect(out).toContain("2 changes not saved");
    expect(out).toContain("iron-condor-1345 starts Nov 19");
    expect(out).toContain("1 failed its backtest");
    expect(out).toContain('<button type="button" class="btn btn-primary">Save</button>');
  });

  it("cannot be saved while the module is asked, or while it has a problem, which it says", () => {
    expect(bar(null)).toContain("asking the automations module…");
    expect(bar(null)).toMatch(/disabled="">Save</);
    const out = bar({ ok: true, problems: ["a made-up problem"], after });
    expect(out).toContain("Cannot be saved as it stands.");
    expect(out).toContain("<li>a made-up problem</li>");
    expect(out).toMatch(/disabled="">Save</);
  });

  it("holds a group that is on with nothing in it", () => {
    const empty = { ...d, groups: { ...d.groups, testing: { enabled: true } } };
    expect(bar({ ok: true, problems: [], after: VIEW }, empty)).toContain("testing has no automation left, so it cannot be on.");
  });

  it("is not drawn with nothing staged, and says what was saved after a save", () => {
    const still = (saved: string | null) =>
      html(<SaveBar view={VIEW} draft={d} edit={() => {}} check={null} saved={saved} onSaved={() => {}} />);
    expect(still(null)).toBe("");
    expect(still("Saved 2 changes.")).toContain('role="status">Saved 2 changes.');
  });
});

describe("a page with changes that wait", () => {
  // `soon` waits in `later`, whose first day is next week; `running` has been on for a while.
  const view: GroupsEditView = {
    ...VIEW,
    groups: [
      { name: "later", enabled: true, start: "2026-11-25", members: [m("soon", { state: "waiting", from: "2026-11-25" })] },
      { name: "off-one", enabled: false, on_from: "2026-11-18", members: [m("held"), m("held-too")] },
      { name: "running", enabled: true, start: "2026-11-02", members: [m("old", { state: "on" })] },
    ],
  };
  const props = (draft: GroupsChange, next: GroupsEditView | null, checked = next !== null): GroupProps => ({
    view,
    draft,
    edit: () => {},
    staged: true,
    checked,
    next,
    after: afterMap(next === null ? null : { ok: true, after: next }),
    reads: { units: undefined, unitsState: "wait", unitsError: null, lines: {}, open: {}, linesState: "wait" },
  });
  const moved = moveTo(startDraft(view), "soon", "later", "later", "running");

  it("gives the first day the module gave for the change, never the one the automation leaves behind", () => {
    const next = {
      ...view,
      groups: [
        { ...view.groups[0]!, members: [] },
        view.groups[1]!,
        { ...view.groups[2]!, members: [...view.groups[2]!.members, m("soon", { state: "on" })] },
      ],
    };
    const at = "/automations/groups?group=running&automation=soon";
    const out = html(<GroupView group="running" {...props(moved, next)} />, at);
    expect(out).toContain("<b>Its first day has come</b><small>Nov 2</small>");
    expect(out).not.toContain("Nov 25");
    // Until the module answers, no day is named.
    const asked = html(<GroupView group="running" {...props(moved, null)} />, at);
    expect(asked).toContain("<b>Its first day</b><small>asking…</small>");
    expect(html(<GroupView group="running" {...props(moved, null, true)} />, at)).toContain("<small>cannot be saved yet</small>");
  });

  it("reads a first day as the one waited for, else the later of its own and its group's", () => {
    expect(firstDay({ from: "2026-11-25", start: null }, { start: "2026-11-02" })).toBe("2026-11-25");
    expect(firstDay({ from: null, start: "2026-11-05" }, { start: "2026-11-02" })).toBe("2026-11-05");
    expect(firstDay({ from: null, start: null }, undefined)).toBeNull();
  });

  it("says when a group switched on starts only once the module has, by its date", () => {
    const d = startDraft(view);
    const on = { ...d, groups: { ...d.groups, "off-one": { enabled: true } } };
    const at = "/automations/groups?group=off-one";
    expect(html(<GroupView group="off-one" {...props(on, null)} />, at)).toContain("<span>on once you save</span>");
    const next = { ...view, groups: view.groups.map((g) => (g.name === "off-one" ? { ...g, enabled: true, start: "2026-11-19" } : g)) };
    expect(html(<GroupView group="off-one" {...props(on, next)} />, at)).toContain("on from Nov 19, once you save");
    // One that has run keeps its old start: a day gone by reads as today, in the bar too.
    const ran = { ...view, groups: view.groups.map((g) => (g.name === "off-one" ? { ...g, enabled: true, start: "2026-11-02" } : g)) };
    expect(html(<GroupView group="off-one" {...props(on, ran)} />, at)).toContain("on from Nov 18, once you save");
    expect(changeItems(view, on, ran)[0]!.becomes).toBe("on from Nov 18");
  });

  it("counts who is ready to start out of those the draft leaves in the group", () => {
    const at = "/automations/groups?group=off-one";
    const into = moveTo(startDraft(view), "soon", "later", "later", "off-one");
    expect(html(<GroupView group="off-one" {...props(into, null)} />, at)).toContain(">3 of 3 ready to start</span>");
    const r = placement(view, startDraft(view)).find((x) => x.m.name === "held")!;
    const out = removeFromGroup(startDraft(view), r);
    expect(html(<GroupView group="off-one" {...props(out, null)} />, at)).toContain(">1 of 1 ready to start</span>");
    expect(html(<GroupView group="_none" {...props(out, null)} />, "/automations/groups?group=_none")).not.toContain("ready to start");
  });

  it("keeps the list of groups as saved, with what moves counted beside it", () => {
    const into = moveTo(startDraft(view), "old", "running", "running", "off-one");
    const out = html(<GroupsCard {...props(into, null)} />);
    expect(out).toContain("<small>0 of 2 trading, 1 joining</small>");
    expect(out).toContain("<small>1 of 1 trading, 1 leaving</small>");
    // Those in no group keep their row, and its figures, while the last of them leaves.
    const alone = { ...view, ungrouped: [m("single", { enabled: false, state: "off_own" })] };
    const joined = moveTo(startDraft(alone), "single", null, null, "off-one");
    expect(html(<GroupsCard {...props(joined, null)} view={alone} />)).toContain("<small>0 of 1 trading, 1 leaving</small>");
  });

  it("sends a link to the group an automation is in, and leaves one to where it was or goes alone", () => {
    const d = startDraft(view);
    expect(rightGroup(view, d, "running", "soon")).toBe("/automations/groups?group=later&automation=soon");
    expect(rightGroup(view, moved, "running", "soon")).toBeNull();
    expect(rightGroup(view, moved, "later", "soon")).toBeNull();
    expect(rightGroup(view, d, "running", "no-such")).toBeNull();
    // The page asks only on arriving, so undoing a move never turns it to another group.
    const src = fs.readFileSync(path.join(__dirname, "../src/pages/Automations/AutomationsGroups.tsx"), "utf-8");
    expect(src.match(/rightGroup\(/g)).toHaveLength(2);
    expect(src).toContain("}, [group, automation]);");
  });
});

describe("the draft's small steps", () => {
  it("sets an own switch, and back to what is saved it is no change", () => {
    const d = startDraft(VIEW);
    const fly = m("iron-fly-1000");
    const off = switchOwn(d, fly, false);
    expect(off.switches).toEqual({ "iron-fly-1000": false });
    expect(switchOwn(off, fly, true)).toEqual(d);
  });

  it("keeps one that was leaving, its switch and its share with it", () => {
    const d = startDraft(VIEW);
    const at = (x: GroupsChange) => placement(VIEW, x).find((r) => r.m.name === "iron-condor-1345")!;
    const out = removeFromGroup(d, at(d));
    expect(changeItems(VIEW, out)).toHaveLength(3);
    expect(keepIn(VIEW, out, at(out))).toEqual(d);
  });

  it("sets a share, and the last one taken away takes the key with it", () => {
    const d = startDraft(VIEW);
    const more = setShare(d, "default", "iron-fly-1000", 20);
    expect(more.groups.default!.shares).toEqual({ "iron-condor-1345": 50, "iron-fly-1000": 20 });
    const none = setShare(setShare(more, "default", "iron-fly-1000", undefined), "default", "iron-condor-1345", undefined);
    expect("shares" in none.groups.default!).toBe(false);
  });

  it("maps the check's answer by name, those in no group with it", () => {
    expect([...afterMap({ ok: true, after: VIEW }).keys()]).toEqual(["iron-condor-1345", "iron-fly-1000", "par-a1-fly-1000"]);
    expect(afterMap(null).size).toBe(0);
  });
});

describe("the retired switch at the foot of an automation's page", () => {
  it("says it plainly and never names a research item", () => {
    expect(retiredWords({ retired: "2026-11-21", verdict: "failed" })).toBe("Retired 11-21: backtest failed.");
    expect(retiredWords({ retired: null, verdict: "failed" })).toMatch(/^Not retired\. Its backtest failed/);
    const out = html(<RetiredSection m={m("iron-fly-1000", { retired: "2026-11-21", verdict: "failed", state: "retired" })} open={0} />);
    expect(out).toContain('role="switch" aria-checked="true" aria-label="iron-fly-1000: retired"');
    expect(out).toContain("It is off and stays off until you reinstate it.");
    expect(out).not.toMatch(/item \d/);
  });
});

describe("removing an automation from its group", () => {
  it("is offered on the picked one", () => {
    expect(html(<GroupsFlow view={VIEW} />, GROUP)).toContain("Take it out of the group");
  });

  it("takes it out and switches it off, so it does not trade on its own", () => {
    const d = startDraft(VIEW);
    const r = placement(VIEW, d).find((x) => x.m.name === "iron-condor-1345")!;
    const after = removeFromGroup(d, r);
    expect(after.members).toEqual({ "iron-condor-1345": null });
    expect(after.switches).toEqual({ "iron-condor-1345": false });
    expect(changeItems(VIEW, after).map((c) => [c.where, c.what, c.becomes])).toEqual([
      ["default", "shares", "none"],
      ["iron-condor-1345", "group", "no group"],
      ["iron-condor-1345", "its own switch", "off"],
    ]);
  });

  it("leaves a retired or switched-off one's switch alone", () => {
    const view: GroupsEditView = {
      ...VIEW,
      groups: [{ ...VIEW.groups[0]!, members: [m("iron-fly-1000", { enabled: false, state: "retired", retired: "2026-11-21" })] }],
    };
    const d = startDraft(view);
    const r = placement(view, d).find((x) => x.m.name === "iron-fly-1000")!;
    expect(removeFromGroup(d, r).switches).toEqual({});
  });
});

describe("the add list", () => {
  it("offers the automations placed elsewhere, never a retired one", () => {
    const view: GroupsEditView = {
      ...VIEW,
      ungrouped: [
        m("iron-fly-1000", { enabled: false, state: "retired", retired: "2026-11-21" }),
        m("orb-put-spread", { state: "off_own", enabled: false }),
      ],
    };
    const rows = placement(view, startDraft(view));
    expect(addable(rows, "default").map((r) => r.m.name)).toEqual(["orb-put-spread"]);
    // One just added stays listed, so it can be taken back.
    const added = placement(view, moveTo(startDraft(view), "orb-put-spread", null, null, "default"));
    expect(addable(added, "default").map((r) => [r.m.name, r.now])).toEqual([["orb-put-spread", "default"]]);
  });
});

describe("a share leaves with its automation", () => {
  const shared: GroupsEditView = {
    ...VIEW,
    groups: [{ ...VIEW.groups[0]!, allocation: 5000, shares: { "iron-condor-1345": 40, "put-spread-1300": 30 } }],
  };

  it("is dropped from the group it leaves, as its own line in the save bar", () => {
    const d = startDraft(shared);
    const after = moveTo(d, "iron-condor-1345", "default", "default", null);
    expect(after.groups.default!.shares).toEqual({ "put-spread-1300": 30 });
    expect(changeItems(shared, after).map((c) => c.what)).toEqual(["shares", "group"]);
  });

  it("goes when removed, and the last share takes the key with it", () => {
    const one: GroupsEditView = { ...shared, groups: [{ ...shared.groups[0]!, shares: { "iron-condor-1345": 40 } }] };
    const d = startDraft(one);
    const r = placement(one, d).find((x) => x.m.name === "iron-condor-1345")!;
    expect(removeFromGroup(d, r).groups.default!.shares).toBeUndefined();
  });

  it("is left alone when the automation stays where it is", () => {
    const d = startDraft(shared);
    expect(moveTo(d, "iron-condor-1345", "default", "default", "default")).toEqual(d);
  });
});

describe("a group with no automation", () => {
  it("is saved, off, and sent with the change", () => {
    const d = startDraft(VIEW);
    const draft = { ...d, groups: { ...d.groups, testing: { enabled: false } } };
    expect(emptyGroups(VIEW, draft)).toEqual({ empty: ["testing"], on: [] });
    expect(changeToSend(VIEW, draft).groups["testing"]).toEqual({ enabled: false });
  });

  it("cannot be on: the save holds until it is off or has a member", () => {
    const d = startDraft(VIEW);
    const on = { ...d, groups: { ...d.groups, testing: { enabled: true } } };
    expect(emptyGroups(VIEW, on).on).toEqual(["testing"]);
    expect(emptyGroups(VIEW, { ...on, members: { "par-a1-fly-1000": "testing" } }).on).toEqual([]);
  });

  it("its switch cannot be turned on, and it can be deleted", () => {
    const view: GroupsEditView = { ...VIEW, groups: [...VIEW.groups, { name: "testing", enabled: false, members: [] }] };
    const out = html(<GroupsFlow view={view} />);
    expect(out).toMatch(/aria-label="testing: group switch"[^>]*disabled=""/);
    expect(out).toContain('aria-label="Delete testing"');
    const d = startDraft(view);
    const gone = { ...d, groups: { default: d.groups["default"]! } };
    expect(changeItems(view, gone).map((c) => [c.where, c.becomes])).toEqual([["testing", "deleted"]]);
    expect(changeToSend(view, gone).groups).not.toHaveProperty("testing");
  });
});

describe("readiness warns and never holds a save", () => {
  it("the save is ready on the module's check alone", () => {
    expect(saveReady(1, 0, { ok: true, problems: [] })).toBe(true);
    expect(saveReady(1, 0, { ok: true, problems: ["a made-up problem"] })).toBe(false);
    expect(saveReady(1, 0, null)).toBe(false);
    expect(saveReady(0, 0, { ok: true })).toBe(false);
    expect(saveReady(1, 1, { ok: true })).toBe(false);
  });

  it("nothing in the save's check reads readiness", () => {
    const at = (f: string) => fs.readFileSync(path.join(__dirname, "../src/pages/Automations", f), "utf-8");
    const draft = at("groupDraft.ts");
    const from = draft.slice(draft.indexOf("export function saveReady("));
    const body = from.slice(0, from.indexOf("\n}"));
    expect(body).toContain("check.ok");
    expect(body).not.toMatch(/readiness|notReady/i);
    const save = at("GroupSaveBar.tsx");
    expect(save).toContain("const ready = saveReady(items.length, empty.on.length, check);");
    expect(save).toMatch(/disabled=\{busy \|\| !ready\}/);
    expect(save).not.toMatch(/useAutomationsReadiness|notReady\(/);
  });
});
