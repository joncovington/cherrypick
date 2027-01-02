import fs from "node:fs";
import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AutomationDecidedOne, AutomationDecidedRule, AutomationsDecided, AutomationTry } from "@console/shared";
import { against, dayLog, lastColumn, pickedOf, ruleScale, saidOf, spanWords, ticksOf, tilesOf } from "../src/lib/automationsDecided";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const { AutomationsDecidedView } = await import("../src/pages/Automations/AutomationsDecided");

/** Automations › decisions draws the module's decisions and the server's counts as they are. The decisions are the
 *  made-up ones in `tools/states`. */
const scenario = (name: string) =>
  JSON.parse(fs.readFileSync(new URL(`../../tools/states/automations-decisions-${name}.json`, import.meta.url), "utf8")) as {
    route: string;
    expect: string[];
    api: Record<string, unknown>;
  };
type Scene = ReturnType<typeof scenario>;
const STOPPED = scenario("stopped");
const ENTERED = scenario("entered");
const FULL = scenario("full");
const all = (s: Scene) => structuredClone(s.api["/api/automations/decided"]) as AutomationsDecided;
const one = (s: Scene) => structuredClone(s.api["/api/automations/decided/one"]) as AutomationDecidedOne;
const rule = (s: Scene) => structuredClone(s.api["/api/automations/decided/rule"]) as AutomationDecidedRule;

interface Parts {
  t?: AutomationsDecided;
  d?: AutomationDecidedOne;
  r?: AutomationDecidedRule;
  at?: string;
}
function html(s: Scene, { t = all(s), d = one(s), r = rule(s), at = s.route }: Parts = {}): string {
  const c = new QueryClient();
  const asked = new URLSearchParams(at.split("?")[1] ?? "");
  const q = new URLSearchParams();
  for (const k of ["from", "to", "auto", "symbol"]) if (asked.get(k)) q.set(k, asked.get(k)!);
  c.setQueryData(["automations-decided", q.toString()], t);
  const p = t.ok ? pickedOf(t, asked.get("pick") ?? asked.get("auto"), asked.get("date")) : null;
  if (p !== null) {
    if (d !== undefined) c.setQueryData(["automation-decided-one", p.row.name, p.cell.session], d);
    const on = new URLSearchParams({ name: p.row.name, date: p.cell.session });
    if (r !== undefined) c.setQueryData(["automation-decided-rule", on.toString()], r);
  }
  return renderToString(
    <QueryClientProvider client={c}>
      <MemoryRouter initialEntries={[at]}>
        <AutomationsDecidedView breaks={[]} />
      </MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
}
const plain = (out: string) =>
  out
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");
const words = (s: Scene, p?: Parts) => plain(html(s, p));
const card = (out: string, from: string, to?: string) => out.slice(out.indexOf(from), to === undefined ? undefined : out.indexOf(to));

describe("Automations › decisions", () => {
  it("draws every made-up state with what it says it shows", () => {
    for (const name of ["stopped", "entered", "full", "none"]) {
      const s = scenario(name);
      const out = words(s);
      for (const text of s.expect) expect(out, `${name}: ${text}`).toContain(text);
    }
  });

  it("counts what the server counted, and says what is still to decide apart", () => {
    const out = card(words(STOPPED), "What they decided", "What kept them out");
    for (const row of ["38 of 141 entered", "entered 38", "already full 18", "its rules said no 76", "no trade to place 7", "no data 2"])
      expect(out).toContain(row);
    expect(out).not.toContain("still to decide");
    expect(words(STOPPED, { t: { ...all(STOPPED), pending: 3 } })).toContain("3 still to decide");
  });

  it("draws one square for each decision of each automation, and presses only the one picked", () => {
    const out = html(STOPPED);
    const squares = out.match(/<button[^>]*class="dq-sq[^>]*>/g)!;
    const t = all(STOPPED);
    expect(squares.length).toBe(t.rows.reduce((n, r) => n + r.cells.length, 0));
    const on = squares.filter((b) => b.includes('aria-pressed="true"'));
    expect(on.length).toBe(1);
    expect(on[0]).toContain("put-spread-1300, ");
    // One square takes the Tab key.
    expect(squares.filter((b) => b.includes('tabindex="0"')).length).toBe(1);
  });

  it("lights the squares of an outcome or a reason, and changes no count", () => {
    const dim = (out: string) => (out.match(/<button[^>]*is-dim/g) ?? []).length;
    const t = all(STOPPED);
    const cells = t.rows.flatMap((r) => r.cells);
    const full = html(STOPPED, { at: `${STOPPED.route}&outcome=full` });
    expect(dim(html(STOPPED))).toBe(0);
    expect(dim(full)).toBe(cells.length - t.counts.full);
    expect(plain(full)).toContain("38 of 141 entered");
    expect(plain(full)).toContain("lit: already full");
    const why = html(STOPPED, { at: `${STOPPED.route}&why=Stochastic+too+low` });
    expect(dim(why)).toBe(cells.length - t.reasons.find((r) => r.out === "Stochastic too low")!.count);
  });

  it("names the rule that stopped it, and calls the ones after it not reached", () => {
    const out = card(words(STOPPED), "Every rule, in the order", "That day, in order");
    expect(out).toContain("Stochastic 50 or more 31 stopped here");
    expect(out.match(/stopped here/g)?.length).toBe(1);
    expect(out.match(/not reached/g)?.length).toBe(2);
  });

  it("shows what one that entered opened, at a share and in cash, and how that ended", () => {
    const out = words(ENTERED);
    expect(out).toContain("1:47 PM entered on its third try");
    expect(out).toContain("11.60 cr per share +$1,160.00 taken in, at the middle price");
    expect(out).toContain("Most it could lose $1,340");
    expect(out).toContain("How it ended: settled, booked Jan 15 -$349.88");
    const d = one(ENTERED);
    expect(words(ENTERED, { d: { ...d, opened: { ...d.opened!, closedOn: null, net: null, reason: null } } })).toContain("still open");
  });

  it("draws no rule on other days where no number decided it", () => {
    expect(words(FULL)).not.toContain("How close did it come on other days?");
    const r = { ...rule(STOPPED), found: false };
    expect(words(STOPPED, { r })).not.toContain("How close did it come on other days?");
  });

  it("gives the nearest reading that was not enough, and says when the range was not one throughout", () => {
    expect(words(STOPPED)).toContain("Sessions with a reading 17 of 20 Passed 3 Closest miss, Jan 14 48");
    expect(words(STOPPED, { r: { ...rule(STOPPED), changed: true, leftOut: 4 } })).toMatch(/its range changed.*4 sessions not read/);
  });

  it("does not call one that may still enter decided", () => {
    const t = all(STOPPED);
    const c = t.rows.find((r) => r.name === "put-spread-1300")!.cells.find((x) => x.session === "2027-01-20")!;
    Object.assign(c, { kind: "pending", out: null });
    const out = words(STOPPED, { t, d: { ...one(STOPPED), kind: "pending", out: null } });
    expect(out).toContain("needed, and it may still enter");
    expect(out).toContain("Stochastic, so far");
    expect(out).toContain("not met yet");
    expect(out).not.toMatch(/so it did not enter|stopped here/);
  });

  it("does not pass the last recorded try for the one that ended the session", () => {
    const d = { ...one(STOPPED), kind: "no_data" as const, out: "No price for its underlying", turnedOn: null, rules: [], later: true };
    const out = words(STOPPED, { d });
    expect(out).toContain("No price for its underlying");
    expect(out).toContain("It was stopped again after the last try on record");
    expect(out).not.toContain("at 1:04 PM");
  });

  it("marks only a rule that had held it back, and counts the tries the ledger did", () => {
    const d = one(ENTERED);
    expect(words(ENTERED, { d: { ...d, turnedOn: { ...d.turnedOn!, passed: true } } }).match(/on its third try/g)?.length).toBe(1);
    expect(words(ENTERED).match(/on its third try/g)?.length).toBe(2);
    const t = all(ENTERED);
    t.rows.find((r) => r.name === d.name)!.cells.find((c) => c.session === d.session)!.tries = 5;
    expect(words(ENTERED, { t })).toContain("entered on its fifth try");
  });

  it("links to the closed trades its net adds up, under the same filters", () => {
    expect(html(STOPPED)).toContain('href="/automations/history?from=2027-01-20&amp;to=2027-01-20"');
    const at = "/automations/decisions?symbol=INDX&pick=put-spread-1300&date=2027-01-20";
    expect(html(STOPPED, { at })).toContain('href="/automations/history?from=2027-01-20&amp;to=2027-01-20&amp;symbol=INDX"');
  });

  it("says when a session kept no record of its tries", () => {
    const d = { ...one(STOPPED), recorded: false, tries: [], rules: [], turnedOn: null };
    const out = words(STOPPED, { d });
    expect(out).toContain("No record of each try was kept that session");
    expect(out).not.toContain("Each minute it tried");
    expect(out).toContain("It tried 5 times with nothing to read.");
  });

  it("says so when a read failed, and never as nothing decided", () => {
    const t = { ...all(scenario("none")), ok: false, error: "not installed" };
    const out = words(STOPPED, { t });
    expect(out).toContain("The decisions could not be read Not installed.");
    expect(out).not.toContain("Nothing has been decided yet");
    expect(words(STOPPED, { d: { ...one(STOPPED), ok: false, error: "timed out" } })).toContain("this decision could not be read");
  });

  it("tells nothing decided yet from nothing that matches", () => {
    const t = all(scenario("none"));
    expect(words(STOPPED, { t, at: "/automations/decisions" })).toContain("Nothing has been decided yet");
    expect(words(STOPPED, { t, at: "/automations/decisions?symbol=GLDR" })).toContain("No decision matches these filters");
  });

  it("says none may still enter where the dates hold only trades that ended", () => {
    const t = { ...all(STOPPED), decided: 0, reasons: [], counts: { entered: 0, full: 0, rule: 0, unplaced: 0, no_data: 0 } };
    expect(words(STOPPED, { t })).toContain("Nothing was due Only trades that ended are here.");
    expect(words(STOPPED, { t: { ...t, pending: 2 } })).toContain("None decided yet Each one here may still enter today.");
  });

  it("sums the trades that ended that day as the server did, and counts one with no net apart", () => {
    const t = all(STOPPED);
    expect(card(words(STOPPED), "That day, in order")).toContain("2 trades ended, net +$2,213.86");
    const end = t.ends.find((e) => e.session === "2027-01-20")!;
    end.noNet = 1;
    expect(words(STOPPED, { t })).toMatch(/1 with no net, not counted.*1 trade ended, net/);
  });
});

describe("which decision opens, and where things go", () => {
  const t = all(STOPPED);
  const at = (name: string | null, date: string | null) => {
    const p = pickedOf(t, name, date);
    return p === null ? null : `${p.row.name} ${p.cell.session}`;
  };

  it("opens the one named, else the same day's with most to say, else the latest day's", () => {
    expect(at("condor-1345", "2027-01-14")).toBe("condor-1345 2027-01-14");
    expect(at("nobody", "2027-01-14")).toMatch(/ 2027-01-14$/);
    expect(pickedOf(t, "nobody", "2027-01-14")!.cell.kind).toBe("rule");
    expect(at("condor-1345", "2001-01-01")).toBe("condor-1345 2027-01-20");
    expect(pickedOf({ ...t, rows: [] }, null, null)).toBeNull();
  });

  it("starts at the newest columns unless the pick is older, and stays where the reader left it", () => {
    expect([lastColumn(27, 20, 26, null), lastColumn(27, 20, 7, null), lastColumn(27, 20, 2, null)]).toEqual([27, 27, 20]);
    expect([lastColumn(27, 20, 26, 20), lastColumn(5, 20, 2, null), lastColumn(60, 20, 25, null)]).toEqual([20, 5, 35]);
  });

  it("folds tries that read the same into one, and never the one that entered", () => {
    const tries = [1, 2, 2, 2].map((v, i): AutomationTry => ({ minute: 780 + i, entered: i === 3, read: String(v), word: "too low" }));
    const { tiles, before } = tilesOf(tries);
    expect(tiles.map((x) => [x.from, x.to, x.tries, x.entered])).toEqual([
      [780, 780, 1, false],
      [781, 782, 2, false],
      [783, 783, 1, true],
    ]);
    expect(before).toBe(0);
    const many = Array.from({ length: 15 }, (_, i): AutomationTry => ({ minute: i, entered: false, read: String(i), word: "x" }));
    expect(tilesOf(many).before).toBe(5);
  });

  it("puts a day in order by the clock, an expired trade before the open", () => {
    const log = dayLog(t, "2027-01-20", { "condor-1345": 825 });
    expect(log[0]).toMatchObject({ at: -1, kind: "end" });
    expect(log.map((r) => r.at)).toEqual([...log.map((r) => r.at)].sort((a, b) => a - b));
    expect(log.length).toBe(9);
  });

  it("says a minute, a span and an outcome in words", () => {
    expect([spanWords(780, 780), spanWords(780, 784), spanWords(690, 725)]).toEqual(["1:00 PM", "1:00 to 1:04 PM", "11:30 AM to 12:05 PM"]);
    expect([
      saidOf("rule", "VIX too high"),
      saidOf("rule", "Stochastic too low"),
      saidOf("full", "Already full"),
      saidOf(null, null),
    ]).toEqual(["its rules said no, VIX too high", "its rules said no, stochastic too low", "already full", "not due"]);
  });

  it("keeps every reading inside the graph and measures it from the nearer end of its range", () => {
    const bounds = [
      { side: "min" as const, value: -1, read: "-1" },
      { side: "max" as const, value: 2, read: "2" },
    ];
    expect([against(-3, { bounds }), against(1.9, { bounds }), against(0, { bounds: [] })]).toEqual([-1, 2, null]);
    const points = [{ session: "2027-01-20", value: -3, read: "-3", passed: false, entered: false, recorded: true }];
    const s = ruleScale({ scale: null, points, bounds });
    expect(s.lo).toBeLessThan(-3);
    expect(s.hi).toBeGreaterThan(2);
    expect(ticksOf(20)).toEqual([0, 6, 13, 19]);
  });
});
