import fs from "node:fs";
import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AutomationsClosed, AutomationTrade } from "@console/shared";
import { endedClass, endedWords, reach } from "../src/lib/automationsClosed";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const { AutomationsClosedView } = await import("../src/pages/Automations/AutomationsClosed");

/** Automations › history draws the server's sums and the module's trade as they are. The trades are the made-up ones in
 *  `tools/states`. */
const scenario = (name: string) =>
  JSON.parse(fs.readFileSync(new URL(`../../tools/states/automations-history-${name}.json`, import.meta.url), "utf8")) as {
    route: string;
    expect: string[];
    api: Record<string, unknown>;
  };
const CLOSED = scenario("closed");
const ROLLED = scenario("rolled");
const list = (s: typeof CLOSED) => structuredClone(s.api["/api/automations/closed"]) as AutomationsClosed;
const trade = (s: typeof CLOSED) => structuredClone(s.api["/api/automations/trade"]) as AutomationTrade;

const BREAKS = [{ date: "2026-12-01", key: "a-break", note: "why" }];

function html(t: AutomationsClosed, at: string, d?: AutomationTrade): string {
  const c = new QueryClient();
  const asked = new URLSearchParams(at.split("?")[1] ?? "");
  const q = new URLSearchParams();
  for (const k of ["from", "to", "auto", "symbol", "how"]) if (asked.get(k)) q.set(k, asked.get(k)!);
  if (asked.get("trade")) q.set("at", asked.get("trade")!);
  c.setQueryData(["automations-closed", q.toString()], t);
  if (d !== undefined) c.setQueryData(["automation-trade", asked.get("trade")], d);
  return renderToString(
    <QueryClientProvider client={c}>
      <MemoryRouter initialEntries={[at]}>
        <AutomationsClosedView breaks={BREAKS} />
      </MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
}
const words = (t: AutomationsClosed, at: string, d?: AutomationTrade) =>
  html(t, at, d)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");
const card = (out: string, from: string, to?: string) => out.slice(out.indexOf(from), to === undefined ? undefined : out.indexOf(to));

describe("Automations › history", () => {
  it("draws every made-up state with what it says it shows", () => {
    for (const name of ["closed", "rolled", "none"]) {
      const s = scenario(name);
      const out = words(list(s), s.route, s.api["/api/automations/trade"] as AutomationTrade | undefined);
      for (const text of s.expect) expect(out, `${name}: ${text}`).toContain(text);
    }
  });

  it("leads with the net and lays out the rows that reach it, as the server gave them", () => {
    const out = card(words(list(CLOSED), "/automations/history"), "What they made", "How they ended");
    for (const row of [
      "+$9,237.34 net",
      "23 of 33 trades made money, after every cost",
      "Paid and taken in to open -$59,664.50",
      "Paid and taken in to close +$69,750.00",
      "Gross +$10,085.50",
      "Fees -$263.16",
      "Settlement fees -$20.00",
      "Slippage -$565.00",
      "Net +$9,237.34",
      "The 23 that made money +$14,980.44",
      "The 10 that lost -$5,743.10",
    ])
      expect(out).toContain(row);
  });

  it("says none lost rather than naming no trades", () => {
    const t = { ...list(ROLLED), lost: { trades: 0, net: 0 } };
    expect(words(t, ROLLED.route)).toContain("None lost $0.00");
    expect(words(list(ROLLED), ROLLED.route)).toContain("The 1 that lost -$557.94");
  });

  it("gives the net without a trade at a floor value, marks its row, and says how many had no net", () => {
    const t = list(ROLLED);
    const out = html({ ...t, noNet: 2 }, ROLLED.route);
    expect(out).toContain("1 at a floor value");
    expect(out.match(/>at a floor value</g)?.length).toBe(1);
    expect(out).toContain("2 with no net, not counted");
    expect(words(t, ROLLED.route)).not.toContain("with no net");
  });

  it("words each ending, and presses the one picked", () => {
    const t = list(CLOSED);
    const out = html(t, "/automations/history?how=roll");
    expect(out.match(/<button[^>]*aria-pressed="true"[^>]*>(?:<i[^>]*><\/i>)?Rolled/g)?.length).toBe(1);
    const said = card(words(t, "/automations/history"), "How they ended", "Which days made it?");
    expect(said).toContain("Held to expiry 19 +$7,937.08");
    expect(said).toContain("Net per trade +$279.92");
    expect([endedWords(null), endedWords("none"), endedWords("a_new_rule")]).toEqual([
      "ending not recorded",
      "ending not recorded",
      "a new rule",
    ]);
    expect(endedClass("a_new_rule")).toBe("ac-other");
  });

  it("gives every ending the loop can record words of its own", () => {
    const engine = [
      "touch",
      "event",
      "stop",
      "trailing_stop",
      "profit_target",
      "delta",
      "signal",
      "dte",
      "time",
      "roll",
      "hold",
      "manual",
      "settlement",
    ];
    expect(new Set(engine.map(endedWords)).size).toBe(engine.length);
    for (const e of engine) expect(endedClass(e), e).not.toBe("ac-other");
  });

  it("lists each trade under its day with the day's own net, and how many more there are", () => {
    const t = list(CLOSED);
    const out = card(words(t, "/automations/history"), "Closed trades");
    expect(out).toMatch(/Wed, Jan 20 2 trades \+\$2,\d{3}\.\d\d/);
    expect(out).toContain("calendar-7-30 INDX, 2440 put, 2495 call Jan 13 on its closing day 3:30 PM -$4,210.00 +$5,245.00 +$1,035.00");
    expect(out).toContain("condor-1345 INDX, sold 2465 put, 2520 call, owns 2445 put, 2540 call Jan 19 held to expiry expired Jan 19");
    expect(out).toContain(`${t.list.trades} of 33 trades Older`);
    const all = { ...t, list: { ...t.list, trades: 33 } };
    expect(words(all, "/automations/history")).not.toContain("Older");
  });

  it("opens a trade in place: its graphs to the booked net, a share's prices, and how it went", () => {
    const d = trade(CLOSED);
    const at = `/automations/history?trade=${d.positionId}`;
    const out = html(list(CLOSED), at, d);
    expect(out.match(/aria-expanded="true" aria-controls="trade-/g)?.length).toBe(1);
    expect(out).toContain("ended +$998.74");
    const said = words(list(CLOSED), at, d);
    expect(said).toContain("Price per share, opened 42.10 db");
    expect(said).toContain("Price per share, closed 52.45 cr");
    expect(said).toContain("Held 5 sessions");
    // A roll opened by itself: there is no entry decision to read.
    expect(out).toContain(`href="/automations/decisions?pick=${d.positionId.replace(":", "&amp;date=")}"`);
    expect(html(list(CLOSED), at, { ...d, rolled: true })).not.toContain("decisions?pick=");
    expect(said).not.toContain("One long, rolled");
    expect(words(list(CLOSED), at, { ...d, priced: false })).toContain("No price was recorded between the two ends.");
  });

  it("keeps the ledger's money when the module could not answer, and says so", () => {
    const d = trade(CLOSED);
    const out = words(list(CLOSED), `/automations/history?trade=${d.positionId}`, {
      ...d,
      ok: false,
      found: false,
      error: "not installed",
    });
    expect(out).toContain("its prices could not be read");
    expect(out).toContain("Paid to open -$4,210.00");
  });

  it("lays out the cycles of a rolled long, each with its own net, and adds only the ended ones", () => {
    const d = trade(ROLLED);
    const out = words(list(ROLLED), ROLLED.route, d);
    expect(out).toContain("One long, rolled 3 times until Dec 31");
    expect(out).toContain("since Jan 15 still open");
    expect(out).toContain("The 3 that have ended, together +$485.86");
    expect(out).toContain("Value when it began, from a roll");
    expect(out).toContain("Worth when it rolled");
    const two = { ...d, chain: d.chain.slice(0, 3) };
    expect(words(list(ROLLED), ROLLED.route, two)).toContain("One long, rolled twice");
  });

  it("keeps the recording changes behind their chip, and no chip with none", () => {
    const out = words(list(CLOSED), "/automations/history");
    expect(out).toContain("measurement integrity");
    expect(out).not.toContain("a-break");
  });

  it("takes off only a filter that could hide the cycle pressed", () => {
    const c = { closedOn: "2027-01-08" };
    const f = { from: "2027-01-01", to: "2027-01-20", how: null };
    expect(reach(c, f)).toEqual({});
    expect(reach(c, { ...f, from: "2027-01-08", to: "2027-01-08" })).toEqual({});
    expect(reach(c, { ...f, from: "2027-01-09" })).toEqual({ from: null, to: null });
    expect(reach(c, { ...f, to: "2027-01-07" })).toEqual({ from: null, to: null });
    expect(reach(c, { ...f, how: "roll" })).toEqual({ how: null });
  });

  it("does not pass a ledger that would not open for one with nothing in it", () => {
    const out = words({ ...list(scenario("none")), dbPresent: false }, "/automations/history");
    expect(out).toContain("The closed trades could not be read");
    expect(out).not.toContain("Nothing has closed yet");
  });

  it("tells nothing closed yet from nothing that matches", () => {
    const none = { ...list(scenario("none")) };
    expect(words(none, "/automations/history")).toContain("Nothing has closed yet");
    expect(words(none, "/automations/history?symbol=GLDR")).toContain("Nothing closed matches these filters");
  });
});
