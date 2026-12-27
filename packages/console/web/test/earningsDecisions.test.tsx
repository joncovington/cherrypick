import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import type { ReactElement } from "react";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { EarningsDecisionDetail, EarningsDecisions as Decisions, EarningsDecisionStep } from "@console/shared";
import { fmtUsd } from "../src/components/summary/kit";
import { atWords, axisOf, exitWords, headOf, heldWords, stateWords, stepWords } from "../src/lib/earningsDecisions";
import {
  ByExitCard,
  EarningsDecisions,
  LanesCard,
  LengthCard,
  SeenCard,
  StepCard,
  UsualCard,
  WaitCard,
} from "../src/pages/Earnings/EarningsDecisions";

/** Earnings' decisions tab on the made-up states `pnpm state-preview` draws. */
const api = (name: string) =>
  (
    JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "tools", "states", `earnings-decisions-${name}.json`), "utf-8")) as {
      api: Record<string, unknown>;
    }
  ).api;
const busy = api("busy")["/api/earnings/decisions"] as Decisions;
const quiet = api("quiet")["/api/earnings/decisions"] as Decisions;
const id = busy.lanes[0]!.orderId;
const detail = api("busy")[`/api/earnings/decision/${id}`] as EarningsDecisionDetail;

const html = (el: ReactElement, c = new QueryClient(), at = "/earnings/decisions") =>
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
const count = (s: string, what: RegExp) => (s.match(what) ?? []).length;

describe("what the loop decided", () => {
  it("counts the exits seen, and how each came out", () => {
    const s = text(html(<SeenCard x={busy} onDay={nothing} />));
    expect(s).toMatch(/8 of 10 closed .*Taken at once 2 After a wait 6 Waiting now 1 Reason went away 1/);
    expect(s).toMatch(/At target 8 At stop 2 Open trades with no exit seen 3 Checks, one a minute 73/);
    expect(s).toContain("set-apart trades left out");
  });
  it("calls one still held after the session not closed", () => {
    const s = text(html(<SeenCard x={{ ...busy, running: false }} onDay={nothing} />));
    expect(s).toContain("Not closed 1");
    expect(stateWords({ state: "waiting", at: 600 }, false)).toBe("not closed");
  });
  it("says there was nothing to decide, and where the last exit was", () => {
    const s = text(html(<SeenCard x={quiet} onDay={nothing} />));
    expect(s).toContain("Nothing to decide");
    expect(s).toContain("last check 12:59 PM");
    expect(s).toContain("Go to Dec 23");
    expect(s).not.toContain("Checks, one a minute");
    expect(s).toContain("No strategy had a trade open");
    const q = (why: "entered" | "unpriced" | "unchecked", open = 2) =>
      text(html(<SeenCard x={{ ...quiet, quiet: { ...quiet.quiet!, why, open } }} onDay={nothing} />));
    expect(q("unpriced")).toContain("Nothing decided 2 trades were open, and no check had a usable price.");
    expect(q("unchecked", 1)).toContain("1 trade was open, and none was checked.");
    expect(q("entered")).toContain("first checked the session after");
  });
});

describe("the lanes", () => {
  it("lists every trade, two set apart, and says each in words", () => {
    const s = html(<LanesCard x={busy} on={id} onPick={nothing} />);
    expect(count(s, /class="ed-lane/g)).toBe(busy.lanes.length + 2 + 1);
    expect(count(s, /aria-pressed="true"/g)).toBe(1);
    expect(s).toContain(
      'aria-label="NORV Iron condor, at stop, first seen 9:30 AM, closed 9:41 AM, before 9:40 10 min, waiting its turn 1 min"',
    );
    expect(text(s)).toContain(`All ${busy.apart.length} set-apart exits`);
  });
  it("shows a dozen first, and dates each on a longer range", () => {
    const many = {
      ...busy,
      span: "month" as const,
      lanes: Array.from({ length: 20 }, (_, i) => ({ ...busy.lanes[3]!, orderId: `L${i}` })),
      apart: [],
    };
    const s = html(<LanesCard x={many} on={null} onPick={nothing} />);
    expect(count(s, /<button[^>]*class="ed-lane/g)).toBe(12);
    expect(text(s)).toContain("All 20 trades");
    expect(count(s, /<small>Jan 21<\/small>/g)).toBe(24);
  });
  it("runs from the open past the last mark, with the start of exits marked where there is room", () => {
    const a = axisOf(busy.lanes, "09:40");
    expect([a.from, a.to]).toEqual([570, 645]);
    expect(a.ticks).toContain(580);
    expect(a.ticks).not.toContain(585);
    expect(a.ticks.every((m) => m >= a.from && m < a.to)).toBe(true);
    const long = axisOf([{ ...busy.lanes[0]!, at: 940, runs: [] }], "09:40");
    expect(long.to).toBe(945);
    expect(long.ticks).not.toContain(580);
    expect(axisOf([], "09:40").to).toBeGreaterThan(600);
  });
});

describe("the words", () => {
  it("says how long, on what, and why nothing came of it", () => {
    expect([null, 0, 18, 60, 66].map(heldWords)).toEqual(["none", "under 1 min", "18 min", "1 h", "1 h 6 min"]);
    expect([atWords(580), atWords(780), atWords(580, true)]).toEqual(["9:40 AM", "1:00 PM", "9:40"]);
    expect([exitWords("profit_target"), exitWords("pead_loser")]).toEqual(["At target", "Losing on the first morning"]);
    const step = (over: Partial<EarningsDecisionStep>) =>
      stepWords({ from: 1, to: 1, state: "hold", kind: null, reason: null, grossFrom: 0, grossTo: 0, ...over }, "09:40");
    expect(step({}).why).toBe("no exit seen");
    expect(step({ reason: "profit_target" }).why).toBe("back below target");
    expect(step({ reason: "stop_loss" }).why).toBe("back above the stop");
    expect(step({ state: "held", kind: "early", reason: "stop_loss" })).toEqual({ did: "Close at stop", why: "before 9:40" });
    expect(step({ state: "closed", reason: "max_hold" })).toEqual({ did: "Closed for session limit", why: "" });
    expect(["hold_3", "expiry_close", "expired", "profit_target"].map((reason) => step({ state: "closed", reason }).did)).toEqual([
      "Closed after 3 sessions",
      "Closed on its last day",
      "Closed at expiration",
      "Closed at target",
    ]);
    expect(step({ state: "unpriced" }).why).toBe("no usable price");
  });
  it("leads an opened trade with the time that matters", () => {
    expect(headOf(detail)).toMatchObject({ value: "10:46 AM", unit: "at the latest" });
    expect(headOf({ ...detail, until: { kind: "early", at: "09:40" } })).toMatchObject({ value: "9:40 AM", unit: "at the earliest" });
    expect(headOf({ ...detail, until: null })!.value).toBe("Next check");
    expect(headOf({ ...detail, until: null, running: false })!.value).toBe("Not closed");
    expect(headOf({ ...detail, until: null, state: "gone" })!.value).toBe("Went away");
    const closed = { ...detail.steps[0]!, state: "closed" as const, from: 586 };
    expect(headOf({ ...detail, until: null, state: "closed", steps: [closed] })).toMatchObject({ value: "9:46 AM", unit: "closed" });
  });
});

describe("one trade, step by step", () => {
  it("shows its limit, its price and each stretch", () => {
    const c = new QueryClient();
    c.setQueryData(["earnings-decision", id, busy.to ?? ""], detail);
    const s = text(html(<StepCard id={id} to={busy.to} exits="09:40" />, c));
    expect(s).toContain("ZEPH iron condor, step by step");
    expect(s).toMatch(/Target, gross \+\$66\.00/);
    expect(s).toMatch(/Widest leg, limit 35% 80%/);
    expect(s).toMatch(/10:27 – now Close at target quotes too wide/);
    expect(s).toContain("Its position");
  });
});

describe("what waiting did", () => {
  it("adds up from the first price to the close, before costs", () => {
    const w = busy.wait;
    expect(w.first! + w.change!).toBe(w.close);
    const s = text(html(<WaitCard x={busy} />));
    expect(s).toContain(`${fmtUsd(w.change!)} change while waiting`);
    expect(s).toContain("first price often not tradable");
    expect(s).toContain("before costs");
    expect(s).toContain("Same change on the 2 taken at once");
  });
  it("orders the trades from the most gained to the most lost, and reads n/r where a price is missing", () => {
    const s = text(html(<WaitCard x={busy} />));
    const rows = busy.lanes.filter((l) => l.held !== null && l.state === "closed").map((l) => l.change!);
    const best = fmtUsd(Math.max(...rows));
    const worst = fmtUsd(Math.min(...rows));
    expect(s.indexOf(best)).toBeLessThan(s.indexOf(worst));
    expect(text(html(<WaitCard x={{ ...busy, wait: { ...busy.wait, first: null, change: null } }} />))).toContain(
      "n/r change while waiting",
    );
    const older = text(html(<WaitCard x={{ ...busy, wait: { ...busy.wait, higher: null, atMid: false } }} />));
    expect(older).toContain("n/r of 6 closed higher");
    expect(older).not.toContain("at the middle price");
    expect(s).toContain("at the middle price");
  });
});

describe("how it usually goes", () => {
  it("adds the blockers and the exits up to the same trades", () => {
    const u = busy.usual;
    expect(u.blockers.reduce((n, b) => n + b.exits, 0)).toBe(u.waited.exits);
    expect(u.reasons.reduce((n, r) => n + r.closed, 0)).toBe(u.closed);
    expect(u.lengths.reduce((n, v) => n + v, 0)).toBe(u.waited.exits);
    expect(u.waited.exits + u.once.exits).toBe(u.closed);
    const s = text(html(<UsualCard x={busy} />));
    expect(s).toContain("since Nov 6");
    expect(s).toContain("no reading");
    expect(s).toMatch(/Set apart, not in the figures above .*Filtered condor and fly.*Ended trials/);
    expect(text(html(<ByExitCard x={busy} />))).toContain(`All ${u.closed} ${u.waited.exits}`);
    expect(text(html(<LengthCard x={busy} />))).toContain(`${heldWords(u.waited.usual)} usual time held`);
  });
  it("says so where none has closed", () => {
    const none = { ...busy, usual: { ...busy.usual, closed: 0 } };
    expect(text(html(<UsualCard x={none} />))).toContain("no exit has closed since Nov 6");
  });
});

describe("the page", () => {
  const page = (x: Decisions, at = "/earnings/decisions", era: string | null = null) => {
    const c = new QueryClient();
    const q = new URL(at, "http://x").searchParams;
    const key = new URLSearchParams();
    for (const k of ["span", "day", "symbol"]) if (q.get(k)) key.set(k, q.get(k)!);
    if (era) key.set("era", era);
    c.setQueryData(["earnings-decisions", key.toString()], x);
    c.setQueryData(["earnings-decision", id, x.to ?? ""], detail);
    return text(html(<EarningsDecisions era={era} />, c, at));
  };
  it("asks for the range, the day, the name and the era picked, and opens the trade in the address", () => {
    const s = page(busy, `/earnings/decisions?span=week&symbol=ZEPH&trade=${id}`, "ALL");
    expect(s).toContain("8 of 10 closed");
    expect(s).toContain("ZEPH iron condor, step by step");
  });
  it("leaves out the lanes and the wait on a quiet day, and keeps the usual figures", () => {
    const s = page(quiet);
    expect(s).toContain("half day");
    expect(s).not.toContain("Every exit seen, and what held it");
    expect(s).not.toContain("change while waiting 0");
    expect(s).toContain("What held exits back");
  });
});
