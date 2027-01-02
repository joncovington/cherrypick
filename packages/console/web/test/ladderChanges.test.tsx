import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type {
  LadderChange,
  LadderChangeRule,
  LadderChanges,
  LadderLiveChanges,
  LadderLotApart,
  LadderLotSide,
  LadderRuleChange,
} from "@console/shared";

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
  reached: null,
  lots: null,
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

  it("says why, and where a gap comes from before the falling target acts", () => {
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
    const levels = { AAAX: { drop: 0.04, gain: 0.02 } };
    const own = change({ differs: ["levels"], rules: { own: rule("session", { levels }), against: rule("session") } });
    expect(page.changeWords(own)).toBe("AAAX: 4% under, 2% over cost");
    expect(page.ruleLines(own)).toContainEqual(["Funds at their own percentages", "none", "AAAX: 4% under, 2% over cost"]);
    const back = change({ differs: ["levels"], rules: { own: rule("session"), against: rule("session", { levels }) } });
    expect(page.changeWords(back)).toBe("no percentage of its own on AAAX");
    const funds = change({
      differs: [],
      funds: ["AAAX"],
      rules: { own: rule("session", { symbols: ["AAAX"] }), against: rule("session") },
    });
    expect(page.changeWords(funds)).toBe("the same rule; compared on AAAX only");
    expect(page.changeWords({ ...own, funds: ["AAAX", "BBBX"] })).toBe("AAAX: 4% under, 2% over cost; compared on AAAX and BBBX only");
    expect(page.ruleLines(funds)).toContainEqual(["Funds it buys", "every fund", "AAAX"]);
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
  it("words an arm's own percentages and its funds, a first list of the same ones included", () => {
    expect(say({ key: "levels:once", was: "", now: "AAAX: 4% under, 2% over cost" })).toEqual({
      title: "Its own percentages for a fund",
      now: "AAAX: 4% under, 2% over cost",
      was: "none",
    });
    expect(say({ key: "symbols:once", was: "AAAX, BBBX", now: "AAAX" })).toEqual({
      title: "The funds it buys",
      now: "AAAX",
      was: "AAAX, BBBX",
    });
    expect(say({ key: "symbols:once", was: "AAAX", now: "AAAX" }).was).toBeNull();
  });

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

const lotSide = (over: Partial<LadderLotSide> = {}): LadderLotSide => ({
  shares: 25,
  paid: 33.15,
  open: false,
  sold: "2026-11-12",
  sold_price: 34.48,
  stage: "gain",
  above: false,
  value: 33.21,
  fees: null,
  ...over,
});
const held = lotSide({ open: true, sold: null, sold_price: null, stage: null, value: -12.5, fees: -0.04 });
const apart = (over: Partial<LadderLotApart> = {}): LadderLotApart => ({
  symbol: "SEMX",
  bought: "2026-11-10",
  time: "15:55",
  own: lotSide(),
  against: null,
  diff: 33.21,
  ...over,
});
const lots = (over: Partial<NonNullable<LadderChange["lots"]>> = {}): NonNullable<LadderChange["lots"]> => ({
  differ: 3,
  first: "2026-11-04",
  alike: { sold: 12, open: 1 },
  sold: 71.23,
  open: -11.19,
  fees: -0.04,
  more: { lots: 1, diff: 32.08 },
  rows: [apart(), apart({ symbol: "TRIQ", own: null, against: held, diff: 12.5 }), apart({ symbol: "HIDN", diff: 32.08 })],
  ...over,
});

describe("the lots behind a gap", () => {
  const target = rule("session").target;

  it("says what became of a lot, and nothing of a sale for one still open", () => {
    expect(page.lotWords(lotSide(), target)).toBe("paid 33.15, sold at 4% up, Nov 12");
    expect(page.lotWords(lotSide({ stage: "breakeven" }), falls)).toBe("paid 33.15, sold at breakeven, Nov 12");
    expect(page.lotWords(lotSide({ stage: "floor" }), falls)).toBe("paid 33.15, sold at 95% of cost, Nov 12");
    expect(page.lotWords(lotSide({ above: true }), target)).toBe("paid 33.15, sold over its target, Nov 12");
    expect(page.lotWords(lotSide({ sold: null, stage: null }), target)).toBe("paid 33.15, sold, day n/r");
    expect(page.lotWords(held, target, true)).toBe("25 shares, paid 33.15, still open");
  });

  it("lists the module's first rows, what the rest come to, and the sums as they were sent", () => {
    const out = words(<page.LotsApart c={change({ lots: lots() })} />);
    expect(out).toContain("One lot a session: the 3 lots that differ");
    expect(out).toContain(
      "SEMX Nov 10, 3:55 PM Every session not bought $0.00 One lot a session paid 33.15, sold at 4% up, Nov 12 +$33.21 +$33.21",
    );
    expect(out).toContain("TRIQ");
    expect(out).not.toContain("HIDN");
    expect(out).toMatch(/1 more lot\. See all 3 › \+\$32\.08/);
    expect(out).toContain("12 lots both sold alike, 1 both still hold $0.00");
    expect(out).toMatch(/Gap on lots sold, net \+\$71\.23 Gap on open lots, at the bid -\$11\.19/);
    expect(out).toMatch(/fees, estimated -\$0\.04 Total, sold and open \+\$60\.00/);
    expect(out).toContain("to Dec 9's close");
  });

  it("names the shares only where the two sizes differ", () => {
    const at = (shares: number) =>
      words(
        <page.LotsApart
          c={change({ lots: lots({ rows: [apart({ against: lotSide({ shares }) })], more: { lots: 0, diff: 0 }, differ: 1 }) })}
        />,
      );
    expect(at(25)).not.toContain("25 shares");
    expect(at(10)).toContain("10 shares, paid 33.15");
    expect(at(25)).toContain("the one lot that differs");
    expect(at(25)).not.toContain("See all");
  });

  it("says when both made the same trades, and when there is nothing to compare", () => {
    const none = lots({ differ: 0, first: null, rows: [], more: { lots: 0, diff: 0 } });
    expect(words(<page.LotsApart c={change({ gap: 0, lots: none })} />)).toContain(
      "Both arms made the same trades 12 lots both sold alike, 1 both still hold, so there is no gap.",
    );
    expect(words(<page.LotsApart c={change({ gap: null, lots: null })} />)).toContain("Nothing to set side by side yet");
    expect(words(<page.LotsApart c={change({ gap: null, lots: null })} />)).not.toContain("no lot differs");
    const empty = change({ gap: 0, lots: { ...none, alike: { sold: 0, open: 0 } } });
    expect(words(<page.LotsApart c={empty} />)).toContain("Nothing to set side by side yet");
    expect(words(<page.LotsApart c={empty} />)).not.toContain("same trades");
    expect(page.doneWords(empty)).toBe("no lot to compare yet");
    expect(page.alikeWords({ sold: 0, open: 2 })).toBe("2 lots both still hold");
    expect(page.alikeWords({ sold: 1, open: 0 })).toBe("1 lot both sold alike");
    expect(page.alikeWords({ sold: 0, open: 0 })).toBe("No lot came out the same");
  });
});

describe("what each rule has done", () => {
  const step = (sold: number, waiting: number, next: string | null) => ({ sold, waiting, next });
  const falling = (breakeven = step(0, 0, null), floor = step(0, 0, null)) => ({ ...unused, reached: { breakeven, floor } });

  it("counts the lots a falling target sold or holds at breakeven, or says when one can first get there", () => {
    expect(page.doneWords(falling(step(4, 1, null)))).toBe("4 sold at breakeven, 1 waiting there");
    expect(page.doneWords(falling(step(0, 2, null)))).toBe("2 waiting at breakeven");
    expect(page.doneWords(falling(step(3, 0, "2026-12-28")))).toBe("3 sold at breakeven");
    expect(page.doneWords(falling(step(0, 0, "2026-12-28")))).toBe("no lot past day 30 yet, Dec 28 at the earliest");
    expect(page.doneWords(falling())).toBe("no lot past day 30 yet");
    // Past day 120 is past day 30 too.
    expect(page.doneWords(falling(step(0, 0, "2027-01-04"), step(0, 1, null)))).toBe("1 waiting at 95% of cost");
    expect(page.doneWords(falling(step(2, 0, null), step(1, 0, null)))).toBe("2 sold at breakeven; 1 sold at 95% of cost");
  });

  it("counts the lots another way to buy made differ", () => {
    expect(page.doneWords(change({ lots: lots() }))).toBe("3 lots differ since Nov 2, the first bought Nov 4");
    expect(page.doneWords(change({ lots: lots({ differ: 1 }) }))).toBe("1 lot differs since Nov 2, bought Nov 4");
    expect(page.doneWords(change({ lots: lots({ differ: 0, first: null }) }))).toBe("no lot differs yet");
    expect(page.doneWords(change())).toBe("no lot to compare yet");
  });

  it("names the close a row stands at when it is not the latest", () => {
    const at = (to: string) => words(<page.RulesDone t={tab({ changes: [change({ to, lots: lots() })] })} />);
    expect(at("2026-12-08")).toContain("the first bought Nov 4, as of Dec 8's close");
    expect(at("2026-12-09")).not.toContain("as of");
  });

  it("calls the last step untried until a lot gets there, and names the arm once one has", () => {
    const at = (...changes: LadderChange[]) => words(<page.RulesDone t={tab({ changes })} />);
    const untried = at(falling(undefined, step(0, 0, "2027-03-05")), { ...falling(undefined, step(0, 0, "2027-03-03")), arm: "decay" });
    expect(untried).toContain("95% step: Mar 3 at the earliest");
    expect(untried).toContain("Sells at 95% of cost, from day 121 no lot yet");
    const tried = at(falling(step(2, 0, null), step(1, 1, "2027-03-05")));
    expect(tried).toMatch(/from day 121 [^:]+: 1 sold there, 1 waiting there/);
    expect(tried).not.toContain("at the earliest");
    expect(at(change({ lots: lots() }))).not.toContain("95%");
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
