import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { MeicGuide, MeicGuideArm, MeicGuidePastArm } from "@console/shared";
import { MEIC_SLIDES } from "../src/lightbox/navGroups";
import { CONDOR, across, clockWord, openedArm, pressArm, stateWord, tabsByGroup, worthAt } from "../src/lib/meicGuide";
import { ArmsCard, CondorCard, HelpBody, OneArmCard, PastArmsCard, TabsCard } from "../src/pages/Meic/MeicHelp";

/** MEIC's help tab: what each card says of the arms, and that every tab has a question. */

const html = (el: React.ReactElement, at = "/meic/guide") =>
  renderToString(<MemoryRouter initialEntries={[at]}>{el}</MemoryRouter>).replace(/<!--\s*-->/g, "");
const text = (el: React.ReactElement) =>
  html(el)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");

const arm = (over: Partial<MeicGuideArm> = {}): MeicGuideArm => ({
  arm: "arm-a",
  against: "control",
  asked: null,
  says: "a capped arm",
  asks: "Does a cap cost anything?",
  how: "It waits for one to end.",
  first: "2026-10-05",
  starts: "2026-10-05",
  started: true,
  symbols: ["SPX"],
  cells: { when: ["10:00", "14:30"], a_day: "no limit", delta: "by VIX", wings: "10", stop: "none", buying_power: "$5,000" },
  differs: ["buying_power"],
  also: 0,
  settings: [{ label: "Buying power", against: "no limit", own: "$5,000" }],
  note: "the long note",
  ...over,
});
const control = arm({ arm: "control", against: null, says: "samples everything", asks: null, how: null, differs: [], settings: [] });
const later = arm({
  arm: "arm-l",
  first: null,
  starts: "2027-01-04",
  started: false,
  also: 2,
  differs: ["when", "wings"],
  settings: ["Wings", "Entry window", "Credit floor"].map((label) => ({ label, against: "1", own: "2" })),
});
const past = (over: Partial<MeicGuidePastArm> = {}): MeicGuidePastArm => ({
  arm: "old",
  state: "ended",
  says: "a floor",
  first: "2026-10-01",
  last: "2026-11-19",
  ended: "2026-11-20",
  why: "it cost money",
  ...over,
});
const x: MeicGuide = { error: null, arms: [control, arm(), later], past: [past()] };
const none = new Map<string, string>();
const nothing = () => undefined;

describe("the made-up condor", () => {
  it("keeps its credit between the strikes sold and loses no more past the ones bought", () => {
    expect([CONDOR.best, CONDOR.worst]).toEqual([160, -840]);
    expect([worthAt(7390), worthAt(7520), worthAt(7000), worthAt(8000)]).toEqual([160, 160, -840, -840]);
    expect(CONDOR.even.map((p) => Math.abs(worthAt(p)))).toEqual([0, 0]);
    expect(text(<CondorCard />)).toMatch(/made-up prices .*\$160 .*most it can lose is \$840/);
  });
});

describe("where to look", () => {
  it("gives every other tab of the rail one question, in the rail's own groups", () => {
    const tabs = tabsByGroup().flatMap((g) => g.tabs);
    expect(tabs.map((t) => t.id).sort()).toEqual(
      MEIC_SLIDES.map((s) => s.id)
        .filter((id) => id !== "guide")
        .sort(),
    );
    for (const t of tabs) expect(t.answers, t.id).toMatch(/\?$/);
    expect(new Set(tabs.map((t) => t.answers)).size).toBe(tabs.length);
  });

  it("links each tab on the ledger the page is on", () => {
    expect(html(<TabsCard />, "/meic/guide?mode=paper")).toContain('href="/meic/exits?mode=paper"');
  });
});

describe("every arm, side by side", () => {
  const card = (arms: MeicGuideArm[], picked: string | null = null) => (
    <ArmsCard arms={arms} colours={none} picked={picked} onPick={nothing} />
  );

  it("grays a setting only where it matches the arm it is read against", () => {
    const out = html(card([arm()]));
    expect(out).toMatch(/class="hg-cell is-same" data-label="Wings">10</);
    expect(out).toMatch(/class="hg-cell " data-label="Buying power">\$5,000</);
    expect(html(card([control]))).not.toMatch(/hg-cell is-same" data-label="Wings"/);
  });

  it("presses every arm but control, and counts what has no column", () => {
    const out = html(card([control, arm(), later], "arm-l"));
    expect(out.match(/aria-pressed/g)).toHaveLength(2);
    expect(out.match(/aria-pressed="true"/g)).toHaveLength(1);
    expect(text(card([control, arm(), later]))).toMatch(/2 running .*1 not started .*2 more/);
  });

  it("draws the entry window over the day it can enter", () => {
    expect([across(9.5), across(16), across(8)]).toEqual([0, 100, 0]);
    expect([clockWord("14:30"), clockWord("10:00"), clockWord("12:05")]).toEqual(["2:30", "10:00", "12:05"]);
    expect(html(card([arm()]))).toContain('aria-label="may enter 10:00 to 2:30"');
  });
});

describe("the arm pressed", () => {
  const card = (a: MeicGuideArm) => <OneArmCard a={a} colours={none} />;

  it("asks its question, says how, and lists what differs", () => {
    const out = text(card(arm()));
    expect(out).toMatch(/Does a cap cost anything\? It waits for one to end\./);
    expect(out).toMatch(/Trading since Oct 5/);
    expect(out).toMatch(/one setting .*Buying power no limit \$5,000/);
    expect(out).toContain("Its own note");
    expect(out).not.toContain("the long note");
  });

  it("falls back to its summary, once, and to saying it has neither", () => {
    expect(text(card(arm({ asks: null, how: null }))).match(/a capped arm/g)).toHaveLength(1);
    expect(text(card(arm({ asks: null, how: null, says: null })))).toContain("do not say what it is testing");
    expect(text(card(arm({ note: null })))).not.toContain("Its own note");
  });

  it("warns from three settings, and says when it has not started", () => {
    const out = text(card(later));
    expect(out).toMatch(/not started .*3 settings differ/);
    expect(out).toMatch(/First session Jan 4/);
    expect(html(card(later))).toContain("chip-warn");
    expect(html(card(arm()))).not.toContain("chip-warn");
  });

  it("says when the arm it names is not trading, and when nothing differs", () => {
    expect(text(card(arm({ asked: "nobody" })))).toContain("read against control");
    expect(text(card(arm({ settings: [] })))).toContain("the two arms have the same settings now");
    expect(text(card(arm({ first: null })))).toContain("Trading since no condor yet");
  });
});

describe("the arms that stopped", () => {
  it("shows five, says how many more, and why each stopped", () => {
    const out = text(<PastArmsCard past={Array.from({ length: 8 }, (_, i) => past({ arm: `old-${i}` }))} />);
    expect(out.match(/old-\d/g)).toHaveLength(5);
    expect(out).toMatch(/3 more/);
    expect(out).toMatch(/ended Oct 1 to Nov 19 it cost money/);
    expect(text(<PastArmsCard past={[]} />)).toContain("no arm has stopped yet");
  });

  it("gives dates alone where no reason was kept", () => {
    const why = /<button[^>]*>it cost money</;
    expect(html(<PastArmsCard past={[past()]} />)).toMatch(why);
    expect(html(<PastArmsCard past={[past({ why: null })]} />)).not.toMatch(/<\/span><button/);
    expect(text(<PastArmsCard past={[past({ first: null, last: null })]} />)).toContain("never traded, ended Nov 20");
  });

  it("names how each stands", () => {
    const said = (over: Partial<MeicGuidePastArm>) => stateWord(past(over));
    expect([said({ state: "live" }), said({}), said({ state: "off" })]).toEqual(["live only", "ended", "off"]);
    expect([said({ state: "gone" }), said({ state: "gone", arm: "advised:x" })]).toEqual(["not in the settings", "past study"]);
  });
});

describe("the page", () => {
  it("holds the arm pressed even when the page will not, and hands on only one with a condor", () => {
    const held: string[] = [];
    const handed: string[] = [];
    for (const a of ["arm-a", "arm-l"])
      pressArm(
        x,
        a,
        (n) => held.push(n),
        (n) => handed.push(n),
      );
    expect(held).toEqual(["arm-a", "arm-l"]);
    expect(handed).toEqual(["arm-a"]);
  });

  it("opens the arm asked for, else the first that is read against another", () => {
    expect(openedArm(x, "arm-l")?.arm).toBe("arm-l");
    expect(openedArm(x, "control")?.arm).toBe("arm-a");
    expect(openedArm(x, "gone")?.arm).toBe("arm-a");
    expect(openedArm({ ...x, arms: [control] }, null)).toBeNull();
  });

  it("keeps the fixed parts when the arms cannot be read", () => {
    const out = text(<HelpBody x={undefined} failed="timed out" arm={null} onArm={nothing} />);
    expect(out).toContain("the arms could not be read: timed out");
    expect(out).toContain("Words used here");
    expect(out).toContain("Every tab, by the question it answers");
    expect(out).not.toContain("no arm has stopped yet");
  });
});
