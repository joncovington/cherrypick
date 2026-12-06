import { describe, it, expect, beforeEach } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import { readEarningsCalendar } from "../src/readers/earningsCalendar.js";

/**
 * The earnings tab's reader renames the calendar file's fields and decides nothing. What it must get
 * right: the newest day by default and a named one on request; every field carried across, an
 * unknown time of day left null; a suggestion only where the file has a whole one; and an absent
 * folder read as no calendar, not an error.
 */

let tmp: string;
let config: ConsoleConfig;

function write(day: string, doc: unknown): void {
  const p = path.join(tmp, "technicals", "earnings-calendar", `${day}.json`);
  fs.mkdirSync(path.dirname(p), { recursive: true });
  fs.writeFileSync(p, JSON.stringify(doc));
}

const NFLX = {
  symbol: "NFLX",
  company: "Netflix, Inc.",
  date: "2026-10-20",
  timing: "amc",
  timing_source: "dolt",
  date_source: "broker",
  date_confirmed: true,
  date_gap_days: 0,
  entry_session: "2026-10-20",
  reaction_day: "2026-10-21",
  type: "Stock",
  region: "US",
  edge: "sbe",
  edge_label: "strong bear",
  strength: 2,
  iv_rank: 74,
  liquidity_rank: 1,
  optionable: true,
  sector: "Communication Services",
  price: 70.53,
  event_expiry: "2026-10-23",
  event_iv: 0.85571,
  sd_move: 8.36,
  sd_move_pct: 11.85,
  em_move: 5.67,
  em_move_pct: 8.04,
  read_session: "2026-10-16",
  vendor_edge: "brn",
  vendor_strength: 7,
  vendor_iv_rank: 31,
  suggestion: { kind: "credit", right: "C", short: 70.53, long: 76.1984, expiry: "2026-11-20" },
};

beforeEach(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-earnings-calendar-"));
  config = { paths: { technicalsDir: path.join(tmp, "technicals") } } as unknown as ConsoleConfig;
  write("2026-10-16", {
    session: "2026-10-16",
    settings: { iv_rank_cut: 50 },
    inputs: {
      security_list: "2026-10-16",
      expiry_iv: "2026-10-16",
      broker_dates: "2026-10-16",
      nasdaq_times: "2026-10-16",
      close_date: "2026-10-16",
    },
    rows: [
      NFLX,
      {
        ...NFLX,
        symbol: "META",
        timing: null,
        timing_source: null,
        usual_timing: "amc",
        entry_session: null,
        edge: "sb",
        suggestion: { kind: "credit" },
      },
      { ...NFLX, symbol: "WMT", timing: "bmo", timing_source: "yahoo" },
      { ...NFLX, symbol: "ODD", timing_source: "guess" },
      { symbol: "BROKEN" },
    ],
  });
  write("2026-10-15", { session: "2026-10-15", rows: [{ ...NFLX, symbol: "OLD" }] });
});

describe("readEarningsCalendar", () => {
  it("reads the newest day by default, a named one on request", () => {
    const p = readEarningsCalendar(config);
    expect(p.day).toBe("2026-10-16");
    expect(p.days).toEqual(["2026-10-16", "2026-10-15"]);
    expect(p.ivRankCut).toBe(50);
    expect(p.inputs).toEqual({
      securityList: "2026-10-16",
      expiryIv: "2026-10-16",
      brokerDates: "2026-10-16",
      nasdaqTimes: "2026-10-16",
      closeDate: "2026-10-16",
    });
    expect(readEarningsCalendar(config, "2026-10-15").rows.map((r) => r.symbol)).toEqual(["OLD"]);
  });

  it("carries every field across and drops a row without its date", () => {
    const rows = Object.fromEntries(readEarningsCalendar(config).rows.map((r) => [r.symbol, r]));
    expect(Object.keys(rows)).toEqual(["NFLX", "META", "WMT", "ODD"]);
    // A time Yahoo gave for a date Nasdaq did not answer keeps its source; an unknown one is none.
    expect(rows["WMT"]).toMatchObject({ timing: "bmo", timingSource: "yahoo" });
    expect(rows["ODD"]!.timingSource).toBeNull();
    expect(rows["NFLX"]).toMatchObject({
      company: "Netflix, Inc.",
      timing: "amc",
      timingSource: "dolt",
      dateSource: "broker",
      dateConfirmed: true,
      entrySession: "2026-10-20",
      edge: "sbe",
      edgeLabel: "strong bear",
      strength: 2,
      ivRank: 74,
      liquidityRank: 1,
      region: "US",
      sdMovePct: 11.85,
      emMovePct: 8.04,
      eventExpiry: "2026-10-23",
      suggestion: { kind: "credit", right: "C", short: 70.53, long: 76.1984, expiry: "2026-11-20" },
    });
    // No time of day is null, never a guess; a half-written suggestion is none.
    expect(rows["META"]).toMatchObject({ timing: null, usualTiming: "amc", entrySession: null, suggestion: null });
    // The read is ours and the IV rank the broker's; the vendor's ride along in the file, unread.
    expect(rows["NFLX"]!.readSession).toBe("2026-10-16");
    expect(JSON.stringify(rows["NFLX"])).not.toMatch(/vendor|"brn"|31/);
  });

  it("joins the evening's listed strikes, from the file naming this calendar", () => {
    const strikesFile = (day: string, calendarDay: string, strikes: number[]) => {
      const p = path.join(tmp, "market-report", "screener-greeks", "earnings-strikes", `${day}.json`);
      fs.mkdirSync(path.dirname(p), { recursive: true });
      fs.writeFileSync(
        p,
        JSON.stringify({
          calendar_day: calendarDay,
          rows: [
            {
              symbol: "NFLX",
              expiry: "2026-11-20",
              legs: strikes.map((k, i) => ({ role: i === 0 ? "long" : "short", strike: k })),
            },
            { symbol: "META", legs: null },
          ],
        }),
      );
    };
    strikesFile("2026-10-16", "2026-10-16", [76, 70.5]);
    strikesFile("2026-10-17", "2026-10-17", [99, 98]); // another calendar's: not this one's
    const rows = Object.fromEntries(readEarningsCalendar(config).rows.map((r) => [r.symbol, r]));
    expect(rows["NFLX"]!.listed).toEqual({ expiry: "2026-11-20", strikes: [76, 70.5] });
    expect(rows["META"]!.listed).toBeNull();
  });

  it("joins the latest reading taken OF this calendar to its suggested spreads", () => {
    const legsFile = (taken: string, hhmm: string, calendarDay: string, mid: number) => {
      const p = path.join(tmp, "market-report", "screener-greeks", "earnings-legs", taken, `${hhmm}.json`);
      fs.mkdirSync(path.dirname(p), { recursive: true });
      fs.writeFileSync(
        p,
        JSON.stringify({
          measured_at: `${taken}T${hhmm.slice(0, 2)}:${hhmm.slice(2)}:00Z`,
          calendar_day: calendarDay,
          rows: [
            {
              symbol: "NFLX",
              kind: "credit",
              right: "C",
              expiry: "2026-11-20",
              width: 5,
              legs: [
                { role: "long", strike: 75, quote: { bid: 1, ask: 1.1, open_interest: 900, volume: 40 }, passes: true },
                { role: "short", strike: 70, quote: { bid: 3, ask: 3.1, open_interest: 50, volume: 2 }, passes: false },
              ],
              mid,
              natural: 1.9,
              share_of_width: 0.4,
              max_loss: 300,
              passes: false,
            },
            { symbol: "META", legs: null },
          ],
        }),
      );
    };
    legsFile("2026-10-19", "1130", "2026-10-16", 2.0);
    legsFile("2026-10-19", "1430", "2026-10-16", 2.05);
    legsFile("2026-10-20", "1130", "2026-10-19", 9.99); // a later calendar's reading: not this one's
    const rows = Object.fromEntries(readEarningsCalendar(config).rows.map((r) => [r.symbol, r]));
    expect(rows["NFLX"]!.trade).toMatchObject({
      readingAt: "2026-10-19T14:30:00Z",
      kind: "credit",
      right: "C",
      mid: 2.05,
      maxLoss: 300,
      passes: false,
      legs: [
        { role: "long", strike: 75, openInterest: 900, passes: true },
        { role: "short", strike: 70, openInterest: 50, passes: false },
      ],
    });
    // META's suggestion was not listed on the chain, and a row without one is never joined.
    expect(rows["META"]!.trade).toBeNull();
  });

  it("never shows a reading taken after a before-the-open announcement as the entry read", () => {
    // NEE on the 2026-10-20 calendar: reports before the 10-21 open, so its entry session is 10-20.
    // The calendar's own reading is taken 10-21 at 14:30, hours after the report.
    write("2026-10-20", {
      session: "2026-10-20",
      inputs: {},
      rows: [
        { ...NFLX, symbol: "NEE", date: "2026-10-21", timing: "bmo", entry_session: "2026-10-20", reaction_day: "2026-10-21" },
        { ...NFLX, symbol: "LATE", date: "2026-10-21", timing: "bmo", entry_session: "2026-10-20", reaction_day: "2026-10-21" },
        { ...NFLX, symbol: "AMC", date: "2026-10-21", timing: "amc", entry_session: "2026-10-21", reaction_day: "2026-10-22" },
        { ...NFLX, symbol: "UNK", date: "2026-10-22", timing: null, entry_session: null, reaction_day: "2026-10-23" },
      ],
    });
    const spread = (symbol: string, mid: number) => ({
      symbol,
      date: "2026-10-21",
      kind: "credit",
      right: "C",
      expiry: "2026-12-18",
      width: 2.5,
      legs: [
        { role: "long", strike: 82.5, quote: { bid: 1.44, ask: 1.54 } },
        { role: "short", strike: 80, quote: { bid: 2.5, ask: 2.6 } },
      ],
      mid,
    });
    const legsFile = (taken: string, hhmm: string, calendarDay: string, rows: unknown[]) => {
      const p = path.join(tmp, "market-report", "screener-greeks", "earnings-legs", taken, `${hhmm}.json`);
      fs.mkdirSync(path.dirname(p), { recursive: true });
      fs.writeFileSync(
        p,
        JSON.stringify({ measured_at: `${taken}T${hhmm.slice(0, 2)}:${hhmm.slice(2)}:00Z`, calendar_day: calendarDay, rows }),
      );
    };
    // The 10-19 calendar's readings, taken on 10-20 -- the entry session -- list NEE (not LATE).
    legsFile("2026-10-20", "1130", "2026-10-19", [spread("NEE", 1.0)]);
    legsFile("2026-10-20", "1430", "2026-10-19", [spread("NEE", 1.06)]);
    // The 10-20 calendar's own, taken on 10-21: after NEE's and LATE's reports, before AMC's.
    legsFile("2026-10-21", "1430", "2026-10-20", [
      spread("NEE", 2.17),
      spread("LATE", 3.0),
      spread("AMC", 1.5),
      { ...spread("UNK", 0.9), date: "2026-10-22" },
    ]);
    const rows = Object.fromEntries(readEarningsCalendar(config, "2026-10-20").rows.map((r) => [r.symbol, r]));
    // NEE: the entry session's last reading stands in, as the forward record enters on it.
    expect(rows["NEE"]!.trade).toMatchObject({ mid: 1.06, takenOn: "2026-10-20", afterReport: false });
    // LATE: no reading before the report, so the later one, marked.
    expect(rows["LATE"]!.trade).toMatchObject({ mid: 3.0, takenOn: "2026-10-21", afterReport: true });
    // After the close: a reading taken on the report day is before it.
    expect(rows["AMC"]!.trade).toMatchObject({ mid: 1.5, afterReport: false });
    // Unknown time of day: cannot say.
    expect(rows["UNK"]!.trade).toMatchObject({ mid: 0.9, afterReport: null });
  });

  it("states how far past the reaction the event expiry is, from the file or from an older file's dates", () => {
    write("2026-10-20", {
      session: "2026-10-20",
      inputs: {},
      rows: [
        { ...NFLX, symbol: "OLD" }, // no event_expiry_days: 10-21 to 10-23
        { ...NFLX, symbol: "FIX", reaction_day: "2026-10-23", event_expiry: "2026-11-20", event_expiry_days: 28 },
      ],
    });
    const rows = Object.fromEntries(readEarningsCalendar(config, "2026-10-20").rows.map((r) => [r.symbol, r]));
    expect(rows["OLD"]!.eventExpiryDays).toBe(2);
    expect(rows["FIX"]!.eventExpiryDays).toBe(28);
  });

  it("an absent folder is no calendar, not an error", () => {
    fs.rmSync(tmp, { recursive: true, force: true });
    expect(readEarningsCalendar(config)).toMatchObject({ day: null, days: [], rows: [] });
  });
});
