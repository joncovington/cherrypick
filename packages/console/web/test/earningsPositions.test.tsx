import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import type { ReactElement } from "react";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { EarningsLoopSays, EarningsPositionDetail, EarningsPositions as Positions } from "@console/shared";
import { fmtUsd } from "../src/components/summary/kit";
import { boxOf, copyWords, endWords, loopWords, nearestWords, runsOf, strikeWords, whenWords } from "../src/lib/earningsPositions";
import {
  CopiesCard,
  EarningsPositions,
  ExpiryCard,
  ListCard,
  NameCard,
  NextCard,
  NothingCard,
  NowCard,
  PriceCard,
} from "../src/pages/Earnings/EarningsPositions";

/** Earnings' positions tab on the made-up states `pnpm state-preview` draws. */
const api = (name: string) =>
  (
    JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "tools", "states", `earnings-positions-${name}.json`), "utf-8")) as {
      api: Record<string, unknown>;
    }
  ).api;
const open = api("open")["/api/earnings/positions"] as Positions;
const idle = api("idle")["/api/earnings/positions"] as Positions;
const detail = api("open")["/api/earnings/position/Z"] as EarningsPositionDetail;

const client = () => {
  const c = new QueryClient();
  c.setQueryData(["earnings-position", "Z"], detail);
  return c;
};
const html = (el: ReactElement, c = client(), at = "/earnings/positions") =>
  renderToString(
    <QueryClientProvider client={c}>
      <MemoryRouter initialEntries={[at]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const text = (s: string) =>
  s
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");
const nothing = () => {};
const page = (x: Positions, at = "/earnings/positions") => {
  const c = client();
  const q = new URL(at, "http://x").searchParams;
  const key = new URLSearchParams();
  for (const k of ["symbol", "strategy"]) if (q.get(k)) key.set(k, q.get(k)!);
  c.setQueryData(["earnings-positions", key.toString()], x);
  return html(<EarningsPositions />, c, at);
};

describe("what it is worth now", () => {
  it("shows the column to the net, and that closing is not paid for in it", () => {
    const s = text(html(<NowCard x={open} />));
    expect(s).toContain(`Net ${fmtUsd(open.held.net!)}`);
    expect(s).toContain("closing costs not in it");
    expect(s).toContain("First dated end Fri 9:40 AM");
  });
  it("gives no total where a trade has no price", () => {
    const s = text(html(<NowCard x={{ ...open, held: { ...open.held, unmarked: 1, net: null, closeNow: null, gross: null } }} />));
    expect(s).toContain("1 not priced");
    expect(s).toMatch(/Gross n\/r .*Net n\/r/);
  });
});

describe("the risk", () => {
  it("says how much of it one name holds, or n/r", () => {
    expect(text(html(<NameCard x={open} />))).toContain("58% of it is on BRYN");
    expect(text(html(<NameCard x={{ ...open, held: { ...open.held, atRisk: null } }} />))).toContain("n/r of it is on BRYN");
  });
  it("names the date the session limit gets to first", () => {
    expect(text(html(<ExpiryCard x={open} />))).toContain("Jan 29 closed by the session limit first");
    const none = { ...open, byExpiry: open.byExpiry.map((r) => ({ ...r, capped: false })) };
    expect(text(html(<ExpiryCard x={none} />))).not.toContain("closed by the session limit");
  });
});

describe("every open trade", () => {
  it("opens the first by itself, the one asked for, or none", () => {
    const opened = (at: string) =>
      [...page(open, at).matchAll(/class="ep-row" aria-expanded="true"[^>]*>.*?<b>([^<]+)<\/b>/g)].map((m) => m[1]);
    expect(opened("/earnings/positions")).toEqual(["Iron condor"]);
    expect(opened("/earnings/positions?trade=H")).toEqual(["Butterfly"]);
    expect(opened("/earnings/positions?trade=none")).toEqual([]);
    expect(opened("/earnings/positions?trade=closed-since")).toEqual(["Iron condor"]);
  });
  it("draws a mark for every strike and names what it lacks", () => {
    const s = html(<ListCard x={open} opened={null} onOpen={nothing} />);
    const legs = open.events.flatMap((e) => e.trades.flatMap((t) => t.legs));
    expect(s.match(/class="ep-sold"/g)).toHaveLength(legs.filter((l) => l.action === "sell").length);
    expect(s.match(/class="ep-bought"/g)).toHaveLength(legs.filter((l) => l.action === "buy").length);
    expect(text(s)).toContain("1 held back");
    expect(text(s)).toContain("1 expected move n/r");
  });
  it("adds a trade's legs and costs up, with rounding only where there is some", () => {
    const s = text(html(<ListCard x={open} opened="Z" onOpen={nothing} />));
    expect(s).toContain("best +$75.88 at 9:34 AM");
    expect(s).toContain("worst -$17.12 at 9:50 AM");
    expect(s).toContain("Session limit after expiry");
    expect(s).not.toContain("Off the leg middles");
    const c = client();
    c.setQueryData(["earnings-position", "Z"], { ...detail, difference: 0.5 });
    expect(text(html(<ListCard x={open} opened="Z" onOpen={nothing} />, c))).toContain("Off the leg middles +$0.50");
  });
});

describe("what would end them", () => {
  it("shows gross against the stop and target, the butterfly from the most it can lose", () => {
    const s = text(html(<PriceCard x={open} />));
    expect(s).toContain("-$115 most");
    expect(s).toContain("butterfly has no stop");
    const condors = { ...open, events: open.events.filter((e) => e.symbol !== "HALX") };
    expect(text(html(<PriceCard x={condors} />))).not.toContain("butterfly has no stop");
  });
});

describe("the copies", () => {
  it("stand beside their originals, a closed one with its time", () => {
    const s = text(html(<CopiesCard x={open} />));
    expect(s).toContain("6 copies open");
    expect(s).toContain("closed 10:12 AM");
  });
  it("say what differs and how far along each is", () => {
    const by = (id: string) => copyWords(open.copies.find((c) => c.orderId === id)!);
    expect(by("hB")).toEqual({ name: "Held 3 sessions", rule: "also closes after 3 sessions", now: "Session 2 of 3" });
    expect(by("xB").now).toBe("Armed");
    const xB = open.copies.find((c) => c.orderId === "xB")!;
    expect([copyWords({ ...xB, armed: false }).now, copyWords({ ...xB, armed: null }).now]).toEqual(["Not armed yet", "Armed n/r"]);
    expect(by("xZ").now).toBe("Held 12 of 30 min");
  });
  it("are left out of the page where there are none", () => {
    expect(text(page({ ...open, copies: [] }))).not.toContain("set-apart copies");
  });
});

describe("with nothing open", () => {
  it("says so, what closed last and when names are entered next", () => {
    const s = text(page(idle));
    expect(s).toContain("Nothing is open No money is at risk. The last trades closed on Mon, Dec 21.");
    expect(s).toContain("Mon 3:35 PM Names are screened and entered.");
    expect(s).toContain("half day, no entries");
    expect(s).not.toContain("Where is the risk?");
  });
  it("tells a filter that matches nothing from an empty book", () => {
    const s = text(html(<NothingCard x={idle} narrowed />));
    expect(s).toContain("No open trade matches what is picked above.");
    expect(s).not.toContain("No money is at risk");
  });
  it("names no entry day where the calendar is unread", () => {
    const s = text(html(<NextCard x={{ ...idle, idle: { ...idle.idle!, nextEntry: null } }} />));
    expect(s).toContain("the market calendar could not be read");
    expect(s).not.toContain("Names are screened");
  });
});

describe("what would end an open trade", () => {
  const opened = (d: Partial<EarningsPositionDetail>) => {
    const c = client();
    c.setQueryData(["earnings-position", "Z"], { ...detail, ...d });
    return text(html(<ListCard x={open} opened="Z" onOpen={nothing} />, c));
  };
  it("owes the first morning's check until a pass could act on it", () => {
    const at = (state: "ahead" | "owed" | "done") => opened({ firstCheck: { day: "2027-01-21", time: "09:40", state } });
    expect(at("owed")).toContain("Behind at 9:40 AM closes when it can");
    expect(at("done")).toContain("Behind at 9:40 AM no, passed");
  });
  it("has no expiry line where the session limit comes first", () => {
    expect(opened({})).toContain("Expiry close");
    expect(opened({ ends: { ...detail.ends, pin: null, expiry: null } })).not.toContain("Expiry close");
  });
  it("does not say the loop had nothing to price when a filter hid what it priced", () => {
    expect(text(html(<NextCard x={idle} />))).toContain("nothing to price");
    expect(text(html(<NextCard x={idle} narrowed />))).not.toContain("nothing to price");
  });
});

describe("the words", () => {
  const says = (o: Partial<EarningsLoopSays>): EarningsLoopSays => ({
    state: "held",
    reason: "stop_loss",
    gate: "spread_too_wide",
    waited: null,
    ...o,
  });
  it("gives what the loop did", () => {
    expect(loopWords(says({ waited: { minutes: 41, of: 30 } })).chip).toBe("held 30 of 30 min");
    expect(loopWords(says({ gate: "tick_execution_cap" }))).toEqual({ chip: "held", warn: true, words: "Stop reached, next in line" });
    expect(loopWords(says({ state: "unpriced" })).chip).toBe("not priced");
    expect(loopWords(says({ state: "entry" })).warn).toBe(false);
  });
  it("gives a strike's distance", () => {
    expect(nearestWords({ kind: "put", awayPct: -1.36, above: true })).toBe("put 1.4% past");
    expect(nearestWords({ kind: "call", awayPct: 6.64, above: true })).toBe("call 6.6% away");
    expect(nearestWords({ kind: "middle", awayPct: 4.77, above: false })).toBe("middle 4.8% below");
    expect(strikeWords(open.events[0]!.trades[0]!.legs)).toBe("47 / 52 put, 61 / 66 call");
  });
  it("gives a day as near as it can be said", () => {
    expect(["2027-01-21", "2027-01-22", "2027-01-28"].map((d) => whenWords(d, "15:20", "2027-01-21"))).toEqual([
      "3:20 PM",
      "Fri 3:20 PM",
      "Jan 28 3:20 PM",
    ]);
  });
  it("gives one trade its own verb", () => {
    const e = open.calendar.find((c) => c.kind === "expiry")!;
    expect(endWords(e)).toBe("ZEPH, TESK, HALX expire that day and close.");
    expect(endWords({ ...e, trades: e.trades.slice(0, 1) })).toBe("ZEPH expires that day and closes.");
  });
});

describe("the time axis", () => {
  const two = { sessions: [...detail.sessions, { day: "2027-01-22", close: "13:00" }] };
  it("gives the entry afternoon a strip and each session since the same width", () => {
    const one = boxOf(detail, "09:40");
    expect([one.x("2027-01-20", "15:45"), one.x("2027-01-21", "09:30"), one.x("2027-01-21", "16:00")]).toEqual([4, 10, 100]);
    const box = boxOf(two, "09:40");
    expect(box.x("2027-01-22", "13:00")).toBeCloseTo(100, 6);
    expect(box.x("2027-01-22", "09:30") - box.x("2027-01-21", "16:00")).toBeCloseTo(2, 6);
    expect(box.marks.map((m) => m.words)).toEqual(["Wed", "Thu", "Fri"]);
    expect(box.shut).toHaveLength(2);
  });
  it("breaks the line at each night", () => {
    const pts = [
      { day: "2027-01-21", time: "15:59", v: 1 },
      { day: "2027-01-22", time: "09:30", v: 2 },
    ];
    expect(runsOf(pts, boxOf(two, "09:40"), 0, 4)).toHaveLength(2);
  });
});
