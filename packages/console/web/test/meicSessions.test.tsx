import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { MeicSessionRow, SessionDay } from "@console/shared";
import { addSessions, marketDay, sessionPeriods } from "../src/lib/meicSessions";
import { scopedSessionDays } from "../src/lib/sessionDays";
import {
  CutsCard,
  MadeCard,
  PeriodCard,
  SessionsCalendarCard,
  SessionsTable,
  bucketName,
  cellShort,
  readableCuts,
  sessionsPage,
} from "../src/pages/Meic/MeicSessions";

/** MEIC's sessions tab: every card is a sum of the same rows. */

const row = (date: string, net: number | null, over: Partial<MeicSessionRow> = {}): MeicSessionRow => ({
  date,
  condors: 4,
  won: net === null ? null : 3,
  endings: [
    { ending: "expired", trades: 3 },
    { ending: "stopped", trades: 1 },
  ],
  gross: (net ?? 0) + 25,
  fees: net === null ? null : 20,
  settlementFees: net === null ? null : 5,
  net,
  feesMissing: net === null ? 1 : 0,
  ...over,
});
const html = (el: React.ReactElement) => renderToString(<MemoryRouter>{el}</MemoryRouter>).replace(/<!-- -->/g, "");
const text = (el: React.ReactElement) =>
  html(el)
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ");
const nothing = () => undefined;

describe("what a run of sessions adds up to", () => {
  it("adds up line by line, and counts the sessions above zero", () => {
    const t = addSessions([row("2026-12-03", 100.1), row("2026-12-02", -40.05), row("2026-12-01", 0)]);
    expect(t).toMatchObject({ sessions: 3, up: 1, condors: 12, won: 9, gross: 135.05, fees: 60, settlementFees: 15, net: 60.05 });
    expect(t.gross - t.fees! - t.settlementFees!).toBeCloseTo(t.net!, 6);
  });

  it("puts settlement inside the fees once a session never split it, so it still adds up", () => {
    const t = addSessions([row("2026-12-03", 100), row("2026-12-02", 50, { fees: 25, settlementFees: null })]);
    expect(t).toMatchObject({ gross: 200, fees: 50, settlementFees: null, net: 150 });
  });

  it("has no net, and no count of sessions up, while a session has none", () => {
    expect(addSessions([row("2026-12-03", 100), row("2026-12-02", null)])).toMatchObject({
      net: null,
      up: null,
      won: null,
      fees: null,
      settlementFees: null,
      feesMissing: 1,
    });
  });

  it("cuts the periods on Monday and the 1st, across a year's end", () => {
    const rows = ["2027-01-04", "2026-12-31", "2026-12-01", "2026-11-30"].map((d) => row(d, 1));
    const of = (today: string) => Object.fromEntries(sessionPeriods(rows, today).map((p) => [p.name, p.rows.map((r) => r.date)]));
    expect(of("2027-01-04")).toEqual({
      Today: ["2027-01-04"],
      "This week": ["2027-01-04"],
      "This month": ["2027-01-04"],
      "Last month": ["2026-12-31", "2026-12-01"],
    });
    expect(of("2027-01-03")).toMatchObject({ Today: [], "This week": ["2026-12-31"] });
  });
});

describe("the market's day", () => {
  it("is open from 09:30 to 16:00, to 13:00 on a half day, and never on a holiday or a weekend", () => {
    const marks = [
      { date: "2026-12-24", early_close: true },
      { date: "2026-12-25", holiday: true },
    ];
    const at = (day: string, clock: string) => marketDay(day, clock, marks);
    expect(["09:29:59", "09:30:00", "15:59:59", "16:00:00"].map((c) => at("2026-12-23", c).open)).toEqual([false, true, true, false]);
    expect(["12:59:59", "13:00:00"].map((c) => at("2026-12-24", c).open)).toEqual([true, false]);
    expect([at("2026-12-25", "11:00:00"), at("2026-12-26", "11:00:00")]).toEqual([
      { closed: true, open: false },
      { closed: true, open: false },
    ]);
  });
});

describe("the two cards", () => {
  const rows = [row("2026-12-03", 100), row("2026-12-02", -40), row("2026-12-01", 30)];

  it("headline the net with the sessions up, and name the best and the worst", () => {
    const out = text(<MadeCard rows={rows} onOpen={nothing} />);
    expect(out).toContain("+$90.00 net 2 of 3 sessions up, after every cost");
    expect(out).toMatch(/Best session, Dec 3 › \+\$100\.00 Worst session, Dec 2 › -\$40\.00 Average per session \+\$30\.00/);
  });

  it("say how many condors have no fees instead of a net", () => {
    const out = text(<MadeCard rows={[...rows, row("2026-11-30", null)]} onOpen={nothing} />);
    expect(out).toContain("n/r net fees not recorded on 1 of 16 condors");
  });

  it("end the periods on the whole scope, and say why a day is empty", () => {
    const card = (closed: boolean) => text(<PeriodCard rows={rows} today="2026-12-05" marketClosed={closed} whole="Whole era" />);
    expect(card(true)).toContain("Today market closed");
    expect(card(false)).toContain("Today nothing closed yet");
    expect(card(true)).toContain("Last month nothing closed");
    expect(card(true)).toMatch(/Whole era 2 of 3 sessions up 75% won \+\$90\.00/);
  });
});

describe("the calendar", () => {
  const rows = [row("2026-12-22", 1722.42), row("2026-12-21", -33373.2)];
  const marks: SessionDay[] = [
    { date: "2026-12-23", net: 0, quiet: true },
    { date: "2026-12-24", early_close: true },
    { date: "2026-12-25", holiday: true },
  ];
  const card = (today: string, open: boolean, days = scopedSessionDays(rows, [marks], today)) =>
    html(<SessionsCalendarCard rows={rows} days={days} today={today} open={open} marksFailed={false} onOpen={nothing} />);

  it("reads each kind of day, and the week adds up to its cells", () => {
    const out = card("2026-12-25", false);
    expect(out).toContain('title="Tue, Dec 22: +$1722.42, 4 condors"');
    expect(out).toContain("Wed, Dec 23: ran, closed nothing");
    expect(out).toContain("the market closed early");
    expect(out).toContain("Fri, Dec 25: market closed");
    expect(out).toContain("-$31,651");
    // A session opens; a holiday and an unrecorded day do not.
    expect(out.match(/<button[^>]*class="ss-day/g)).toHaveLength(3);
  });

  it("rings today and calls it open only while the market is", () => {
    const days = scopedSessionDays(rows, [], "2026-12-23");
    expect(card("2026-12-23", true, days)).toContain("open, nothing closed yet");
    const after = card("2026-12-23", false, days);
    expect(after).toContain("is-now");
    expect(after).not.toContain(">open<");
  });

  it("shortens a net for a narrow cell", () => {
    expect([1104, -33373, 128.4, -0.5, 9949, 0].map(cellShort)).toEqual(["+1.1k", "-33k", "+128", "-<1", "+9.9k", "$0"]);
  });
});

describe("the cuts by entry", () => {
  const cut = (bucket: string, trades: number, avgNet: number | null, sessions = 10) => ({ bucket, trades, sessions, winPct: 75, avgNet });

  it("keep a cut with groups to compare and list the rest in words", () => {
    const r = readableCuts([
      { title: "Weekday", rows: [cut("Mon", 100, 5), cut("Tue", 100, -5), cut("Sat", 1, 90)] },
      { title: "Symbol", rows: [cut("SPX", 200, 1), cut("XSP", 1, 1, 1)] },
      { title: "Wing width", rows: [] },
    ]);
    expect(r.kept.map((c) => [c.title, c.rows.map((x) => x.bucket)])).toEqual([["Weekday", ["Mon", "Tue"]]]);
    expect(r.cutsOut).toEqual(["Symbol: SPX (200 condors over 10 sessions), XSP (1 condor over 1 session)"]);
    expect([r.groupsOut, r.thinGroups]).toEqual([["Weekday: Sat (1 condor over 10 sessions)"], 1]);
  });

  it("name a ledger's groups in words, and read n/r without fees", () => {
    expect(["<0.10", "0.10-0.15", ">=0.20", "5-wide", "10:00-11:00", "08:00-09:00 *", "unknown"].map(bucketName)).toEqual([
      "Under 0.10",
      "0.10 to 0.15",
      "0.20 or more",
      "5 wide",
      "10:00",
      "08:00",
      "Not recorded",
    ]);
    const out = text(<CutsCard loading={false} cuts={[{ title: "Weekday", rows: [cut("Mon", 10, 5), cut("Tue", 10, null)] }]} />);
    expect(out).toMatch(/Mon 10 75% \+\$5\.00/);
    expect(out).toMatch(/Tue 10 75% n\/r/);
  });
});

describe("a read that failed", () => {
  it("is said, not shown as nothing to compare", () => {
    expect(text(<CutsCard loading={false} failed cuts={[{ title: "Weekday", rows: [] }]} />)).toContain("the cuts could not be read");
  });
});

describe("the table", () => {
  it("shows the newest 20 of every session, each adding up, with each ending counted", () => {
    const rows = Array.from({ length: 23 }, (_, i) => row(`2026-10-${String(30 - i).padStart(2, "0")}`, i === 0 ? null : i));
    const out = text(<SessionsTable rows={rows} onOpen={nothing} />);
    expect(out).toContain("1 to 20 of 23");
    expect(out).toContain("Fri, Oct 30 4 n/r of 4 won +$25.00 n/r n/r n/r");
    expect(out).toContain("Thu, Oct 29 4 3 of 4 won +$26.00 -$20.00 -$5.00 +$1.00");
    expect(html(<SessionsTable rows={rows} onOpen={nothing} />)).toContain('aria-label="3 expired worthless, 1 stopped"');
  });

  it("ranks every session before it cuts a page, a cost as cash out, n/r last, and lands inside a shorter list", () => {
    const rows = Array.from({ length: 23 }, (_, i) => row(`2026-10-${String(30 - i).padStart(2, "0")}`, i === 5 ? null : i, { fees: i }));
    const nets = (key: string, dir: "asc" | "desc", offset: number) => sessionsPage(rows, { key, dir }, offset).shown.map((r) => r.net);
    expect(nets("net", "desc", 0).slice(0, 2)).toEqual([22, 21]);
    expect(nets("net", "asc", 20)).toEqual([21, 22, null]);
    expect(sessionsPage(rows, { key: "fees", dir: "desc" }, 0).shown[0]?.fees).toBe(0);
    expect(sessionsPage(rows.slice(0, 3), { key: "date", dir: "desc" }, 20)).toMatchObject({ at: 0, shown: { length: 3 } });
  });

  it("gives every ending that happened its color in the legend", () => {
    const early = row("2026-12-18", 5, { endings: [{ ending: "early", trades: 4 }] });
    expect(text(<SessionsTable rows={[early]} onOpen={nothing} />)).toContain("closed early");
    expect(text(<SessionsTable rows={[row("2026-12-18", 5)]} onOpen={nothing} />)).not.toContain("closed early");
  });
});
