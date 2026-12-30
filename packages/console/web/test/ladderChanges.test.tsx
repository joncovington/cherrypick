import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { LadderChange, LadderChangeRule, LadderChanges, LadderLiveChanges, LadderRuleChange } from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

let paperRead: unknown;
let liveRead: unknown;
vi.mock("../src/lib/api", async (orig) => ({
  ...(await orig<typeof import("../src/lib/api")>()),
  useLadderChanges: () => ({ data: paperRead }),
  useLadderLiveChanges: () => ({ data: liveRead }),
  useLadderLive: () => ({ data: { ledger: "ok" } }),
}));

const page = await import("../src/pages/Ladder/LadderChangesTab");

/** The changes tab, paper and live: every figure, day and limit here is invented. */
const html = (el: React.ReactElement) => renderToString(<MemoryRouter>{el}</MemoryRouter>).replace(/<!--\s*-->/g, "");
const words = (el: React.ReactElement) =>
  html(el)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ")
    .trim();

const rule = (entry: string, over: Partial<LadderChangeRule> = {}): LadderChangeRule => ({
  entry,
  drop: 0.07,
  target: { rule: "fixed", gain: 0.04, hold_days: null, breakeven_days: null, floor: null },
  size: { lot_dollars: 1000, min_shares: 3, max_open_lots: 3, max_open_lots_total: 6 },
  ...over,
});
const falls = { rule: "decay", gain: 0.04, hold_days: 30, breakeven_days: 120, floor: 0.95 };

const change = (over: Partial<LadderChange> = {}): LadderChange => ({
  arm: "once",
  against: "session",
  since: "2026-11-02",
  restarted: false,
  differs: ["entry"],
  rules: { own: rule("once"), against: rule("session") },
  sessions: 12,
  unpriced: 0,
  to: "2026-12-09",
  total: { own: 120, against: 60 },
  gap: 60,
  mean: 5,
  range: [2, 9],
  direction: "better",
  to_go: null,
  used: null,
  state: "ready",
  left_out: { own: 0, against: 0 },
  path: [
    ["2026-11-04", 3, -20, 30],
    ["2026-11-05", 4, -10, 20],
    ["2026-11-06", 5, 2, 9],
  ],
  ...over,
});
const short = change({ arm: "close-reset", sessions: 7, mean: null, range: null, state: "short", gap: 14, path: [] });
const unused = change({
  arm: "session-decay",
  differs: ["target"],
  rules: { own: rule("session", { target: falls }), against: rule("session") },
  state: "unused",
  used: 0,
  range: [-4, 7],
});
const log = (over: Partial<LadderRuleChange>): LadderRuleChange => ({
  date: "2026-11-30",
  kind: "rule",
  key: "half_day_no_entries",
  arms: [],
  restarts: false,
  was: null,
  now: null,
  limits: null,
  note: null,
  sessions: 9,
  ...over,
});
const tab = (over: Partial<LadderChanges> = {}): LadderChanges => ({
  ok: true,
  mode: "paper",
  date: "2026-12-10",
  to: "2026-12-09",
  min_sessions: 10,
  changes: [change(), unused, short],
  rules: [log({})],
  ...over,
});

describe("what a change reads as", () => {
  it("is ahead or behind only when the module says ready, and coloured only then", () => {
    expect(page.stateWords(change(), 10)).toEqual({ word: "ahead of Every session", tone: "ok" });
    expect(page.stateWords(change({ direction: "worse" }), 10)).toEqual({ word: "behind Every session", tone: "bad" });
    expect(page.stateWords(change({ state: "leaning", direction: "worse" }), 10)).toEqual({
      word: "leaning behind Every session",
      tone: "",
    });
    expect(
      ["cant", "same", "unused", "short"].map((state) => page.stateWords(change({ state: state as LadderChange["state"] }), 10)),
    ).toEqual([
      { word: "can't tell yet", tone: "" },
      { word: "the same so far", tone: "" },
      { word: "not used yet", tone: "" },
      { word: "12 of 10 sessions", tone: "" },
    ]);
  });

  it("says why, and that a gap before the falling target acts is not the change's", () => {
    expect(page.whyWords(unused, 10)).toBe(
      "No lot counted here has been held past day 30. The gap comes from which lots each arm had room for.",
    );
    expect(page.whyWords({ ...unused, gap: 0 }, 10)).toBe("No lot counted here has been held past day 30. There is nothing to read yet.");
    expect(page.whyWords(short, 10)).toBe("It is read after 3 more sessions.");
    expect(page.whyWords({ ...short, since: null }, 10)).toBe("One of the two has bought no lot yet.");
    expect(page.whyWords(change({ state: "leaning", to_go: 1 }), 10)).toContain("About 1 more session would settle it");
  });

  it("names the one rule it changes", () => {
    expect(page.changeWords(change())).toBe("one buy a day, not several");
    expect(page.changeWords(unused)).toBe("after day 30, sells at breakeven");
    expect(page.changeWords(change({ differs: ["drop"], rules: { own: rule("session", { drop: 0.05 }), against: rule("session") } }))).toBe(
      "buys at 5% steps, not 7%",
    );
    expect(page.changeWords(change({ differs: [] }))).toBe("another setting differs");
  });
});

describe("every change under test", () => {
  it("counts the clear ones, and gives each its two totals and its gap", () => {
    const out = words(<page.EveryChange t={tab()} picked="once" onPick={() => undefined} />);
    expect(out).toContain("1 of 3 has a clear gap so far 1 not used yet, 1 short of sessions");
    expect(out).toContain("this change +$120.00 Every session +$60.00 Difference +$60.00 +$5.00 per session ahead of Every session");
    expect(out).toContain("to Dec 9's close");
  });

  it("says which close a row is as of when the last one had no price", () => {
    const late = change({ to: "2026-12-08", unpriced: 1 });
    expect(words(<page.EveryChange t={tab({ changes: [late] })} picked={null} onPick={() => undefined} />)).toContain(
      "as of Dec 8's close",
    );
    expect(words(<page.EveryChange t={tab()} picked={null} onPick={() => undefined} />)).not.toContain("as of");
  });

  it("draws no bar under ten sessions, and n/r where nothing was ever counted", () => {
    const none = { ...short, since: null, sessions: 0, total: null, gap: null };
    const out = html(<page.EveryChange t={tab({ changes: [none] })} picked={null} onPick={() => undefined} />);
    expect(out).toContain("no gap until 10 sessions");
    expect(out).not.toContain("rg-range");
    expect(out.match(/n\/r/g)).toHaveLength(3);
    expect(out).toContain("no lot yet");
  });

  it("colours a bar only when its gap is clear", () => {
    const bar = (c: LadderChange) => html(<page.EveryChange t={tab({ changes: [c] })} picked={null} onPick={() => undefined} />);
    expect(bar(change())).toContain("rg-range is-worthless");
    expect(bar(change({ state: "cant" }))).not.toContain("rg-range is-");
  });

  it("marks the picked one, and falls back to the first when the arm picked elsewhere is no change", () => {
    expect(page.pickedOf(tab(), "close-reset")?.arm).toBe("close-reset");
    expect(page.pickedOf(tab(), "session")?.arm).toBe("once");
    expect(page.pickedOf(tab({ changes: [] }), "session")).toBeUndefined();
    const out = html(<page.EveryChange t={tab()} picked="close-reset" onPick={() => undefined} />);
    expect(out.match(/aria-pressed="true"/g)).toHaveLength(1);
    expect(out).toMatch(/aria-pressed="true"[^>]*><span class="ldc-name"><b>Every close/);
  });
});

describe("the picked change", () => {
  it("shows a falling target by the days it acts on, and what is the same", () => {
    expect(page.ruleLines(unused).map(([name, theirs, mine]) => [name, theirs === mine, mine])).toEqual([
      ["Where it buys", true, "7% steps under the last close"],
      ["Lots and size", true, "$1,000, 3 per fund, 6 in all"],
      ["Day 0 to 30, sells at", true, "4% over cost"],
      ["Day 31 to 120", false, "breakeven after fees"],
      ["From day 121", false, "95% of cost, a loss"],
    ]);
    expect(page.ruleLines(change()).map(([name, theirs, mine]) => [name, theirs === mine])).toEqual([
      ["Where it buys", false],
      ["Lots and size", true],
      ["Sells at", true],
    ]);
  });

  it("sets off only the lines that differ", () => {
    const out = html(<page.OneChange c={change()} least={10} />);
    expect(out.match(/is-changed/g)).toHaveLength(1);
    expect(out).toMatch(/is-changed"><b>Where it buys/);
    expect(out.match(/>the same</g)).toHaveLength(2);
  });

  it("shows the fewest shares only where the two differ on it", () => {
    const five = rule("session", { size: { ...rule("session").size, min_shares: 5 } });
    const [, size] = page.ruleLines(change({ differs: ["size"], rules: { own: five, against: rule("session") } }));
    expect(size).toEqual([
      "Lots and size",
      "$1,000, 3 per fund, 6 in all, at least 3 shares",
      "$1,000, 3 per fund, 6 in all, at least 5 shares",
    ]);
  });

  it("counts by the session, and says what was left out and what had no price", () => {
    const out = words(<page.OneChange c={change({ left_out: { own: 1, against: 2 }, unpriced: 1 })} least={10} />);
    expect(out).toContain("gap per session +$5.00");
    expect(out).not.toContain("condor");
    expect(out).toContain("3 earlier lots left out");
    expect(out).toContain("1 session n/r");
    expect(out).toContain("one rule differs");
  });
});

describe("the lots left out", () => {
  it("says why: a rule changed, or the newer arm was not running yet", () => {
    const card = (restarted: boolean) => words(<page.LeftOut c={change({ restarted, left_out: { own: 0, against: 1 } })} />);
    expect(card(false)).toBe(
      "Bought before Nov 2, the first day on record for both. The newer arm could not have bought it, so it is on neither side.",
    );
    expect(card(true)).toBe("Bought before Nov 2, when a rule last changed for one of the two. Lots from before it are on neither side.");
  });
});

describe("the rule log", () => {
  const say = (over: Partial<LadderRuleChange>, live = false) => page.ruleChangeWords(log(over), live);

  it("puts the journal's rows in words", () => {
    expect(say({}).title).toBe("No new lot on a half day");
    expect(say({ kind: "joined", key: "arm_added", arms: ["close-reset"] })).toMatchObject({ title: "Every close joins", was: null });
    expect(say({ kind: "start", arms: ["session", "once"] })).toMatchObject({ title: "The record starts", now: "2 paper arms" });
    expect(say({ key: "stale_quote_gate", now: "no_fresh_quote over 600s" }).now).toBe("no quote for 10 minutes, no new buy");
    const limits = {
      was: { lot_dollars: 1100, max_open_dollars: 2300 },
      now: { lot_dollars: 1500, max_open_dollars: 4600, max_open_lots_total: 3 },
    };
    expect(say({ kind: "limits", key: "live_limits", limits }, true)).toEqual({
      title: "Live lots made bigger",
      now: "$1,500 per lot, $4,600 in all, 3 open",
      was: "$1,100 per lot, $2,300 in all",
    });
  });

  it("shows every limit the loop writes down, so no change reads as none", () => {
    const at = (n: number) => page.limitWords({ lot_dollars: 1500, max_open_lots: n, max_open_lots_per_group: 3 });
    expect([at(1), at(2)]).toEqual(["$1,500 per lot, 1 per fund, 3 per group", "$1,500 per lot, 2 per fund, 3 per group"]);
  });

  it("shows a change it has no words for as recorded", () => {
    expect(say({ key: "close_source:close-reset", was: "last price", now: "official close" })).toEqual({
      title: "Close source",
      now: "official close",
      was: "last price",
    });
  });

  it("marks only a change that restarts a count", () => {
    expect(words(<page.RuleChanges rules={[log({})]} live={false} />)).not.toContain("restarts the count");
    expect(words(<page.RuleChanges rules={[log({ restarts: true })]} live={false} />)).toContain("restarts the count");
  });
});

describe("live", () => {
  const live: LadderLiveChanges = {
    ok: true,
    mode: "live",
    date: "2026-12-10",
    to: "2026-12-09",
    since: "2026-12-01",
    arm: "session",
    funds: ["SEMX"],
    limits: { lot_dollars: 1500, max_open_lots_total: 3 },
    bought_by: [{ entry: "session", target: "fixed", lots: 4 }],
    rules: [log({ kind: "start", key: "start" })],
  };
  const ok = <T,>(data: T) => ({ ok: true, error: null, data });

  it("draws the read the mode names, and never the other's", () => {
    [paperRead, liveRead] = [ok(tab()), ok(live)];
    const at = (mode: "paper" | "live") => words(<page.LadderChangesTab mode={mode} arm={null} onArm={() => undefined} />);
    expect(at("live")).toContain("Is anything being tested with real money?");
    expect(at("live")).not.toContain("Every change under test");
    expect(at("paper")).toContain("Every change under test");
    expect(at("paper")).not.toContain("SEMX");
  });

  it("says nothing is tested with real money, and by which rule its lots were bought", () => {
    const out = words(<page.LadderLiveChangesView res={ok(live)} absent={false} />);
    expect(out).toContain("No live trades one rule");
    expect(out).toContain("Every session, all 4 lots");
    expect(out).toContain("$1,500 per lot, 3 open");
    expect(out).toContain("Which live rules changed since Dec 1?");
    expect(page.boughtWords([...live.bought_by, { entry: "once", target: "decay", lots: 1 }])).toMatch(/4 lots; .*1 lot$/);
    expect(page.boughtWords([])).toBe("no lot yet");
  });

  it("never shows a paper figure or a live one when live has not run or cannot be read", () => {
    expect(words(<page.LadderLiveChangesView res={ok(live)} absent />)).not.toContain("SEMX");
    const failed = words(<page.LadderLiveChangesView res={{ ok: false, error: "no python", data: null }} absent={false} />);
    expect(failed).toContain("no python");
    expect(failed).not.toContain("Nothing under test");
    expect(
      words(<page.LadderPaperChanges res={{ ok: false, error: "no python", data: null }} arm={null} onArm={() => undefined} />),
    ).toContain("no python");
  });
});
