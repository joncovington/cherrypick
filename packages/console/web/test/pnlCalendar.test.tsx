import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { PnlCalendarResult, PnlDay, PnlExcursion, PnlTrade } from "@console/shared";
import {
  CalendarView,
  CalendarWarnings,
  DayDetail,
  ExcursionView,
  MonthGrid,
  TradesTable,
  stamp,
  totalsBySession,
  windowNote,
} from "../src/pages/Compare/CalendarTab";

const text = (node: React.ReactElement) => renderToString(<MemoryRouter>{node}</MemoryRouter>).replace(/<!--\s*-->/g, "");

const day = (module: PnlDay["module"], tag: string, session: string, net: number): PnlDay => ({ module, tag, session, net });

const rows: PnlDay[] = [
  day("flies", "control", "2026-10-13", -300),
  day("meic", "control", "2026-10-13", 500),
  day("flies", "control", "2026-10-14", 120),
  day("flies", "range-high", "2026-10-16", -80),
];

describe("totalsBySession", () => {
  it("sums every picked arm per session and keeps the arms", () => {
    const t = totalsBySession(rows);
    expect(t.get("2026-10-13")?.net).toBe(200);
    expect(t.get("2026-10-13")?.arms).toHaveLength(2);
    expect(t.has("2026-10-15")).toBe(false);
  });
});

describe("MonthGrid", () => {
  it("draws Mon–Fri weeks with a weekly total, and leaves a day nothing traded blank", () => {
    const html = text(<MonthGrid month="2026-10" totals={totalsBySession(rows)} picked={null} onPick={() => {}} />);
    // Week of 10-12: 200 + 120 - 80 = 240.
    expect(html).toContain("$240.00");
    expect(html).toContain("$200.00");
    expect(html).not.toMatch(/>\$0\.00</);
    expect(html).toContain(">Fri<");
    expect(html).not.toContain(">Sat<");
  });
});

describe("a week that straddles two months", () => {
  it("draws the neighbouring month's days so the row adds up to its week total", () => {
    const straddle = totalsBySession([day("flies", "control", "2026-09-30", 100), day("flies", "control", "2026-10-01", 50)]);
    const sept = text(<MonthGrid month="2026-09" totals={straddle} picked={null} onPick={() => {}} />);
    // The week of 09-28 shows October's $50 dimmed beside September's $100, and totals $150.
    expect(sept).toContain("$50.00");
    expect(sept).toContain("$150.00");
    // The month's own total counts only its own days.
    expect(sept).toMatch(/2026-09 <span class="pnl-pos">\$100\.00/);
  });
});

describe("DayDetail", () => {
  it("lists the arms that traded, largest move first", () => {
    const t = totalsBySession(rows).get("2026-10-13");
    const html = text(<DayDetail session="2026-10-13" total={t!} mode="paper" />);
    expect(html.indexOf("$500.00")).toBeLessThan(html.indexOf("-$300.00"));
  });
});

// The card carries the warning chips in its head and the view in its body; a test reads both.
function View(p: { data: PnlCalendarResult; visible: (m: string) => boolean; module?: string | null; arm?: string | null }) {
  return (
    <>
      <CalendarWarnings {...p} />
      <CalendarView {...p} />
    </>
  );
}

describe("CalendarView", () => {
  const data: PnlCalendarResult = {
    mode: "paper",
    from: "2026-08-21",
    note: null,
    days: rows,
    failures: [{ module: "curve", error: "x" }],
  };

  it("says which window it shows, and names a module that failed", () => {
    const html = text(<View data={data} visible={() => true} />);
    expect(windowNote(data)).toContain("from 2026-08-21 — the suite window, not each arm");
    expect(html).toContain("could not be read");
  });

  it("narrows to the module and arm the card's filter names", () => {
    const html = text(<View data={data} visible={() => true} module="flies" />);
    expect(html).toContain("-$300.00");
    expect(html).not.toContain("$500.00");
  });

  it("leaves a history arm out of every total, and shows it only when it is the arm picked", () => {
    const withHistory: PnlCalendarResult = { ...data, days: [...rows, { ...day("flies", "advised:x", "2026-10-15", 777), history: true }] };
    const all = text(<View data={withHistory} visible={() => true} />);
    // The week of 10-12 is the registry arms' 240 alone, and the page says one session was left out.
    expect(all).toContain("$240.00");
    expect(all).not.toContain("777");
    expect(all).toContain("1 session of history arms left out");
    const flies = text(<View data={withHistory} visible={() => true} module="flies" />);
    expect(flies).not.toContain("777");
    expect(flies).toContain("-$300.00");
    const picked = text(<View data={withHistory} visible={() => true} module="flies" arm="advised:x" />);
    expect(picked).toContain("$777.00");
    expect(picked).not.toContain("left out");
    // Where the server marks nothing history (the registry unknown), every arm counts as before.
    expect(text(<View data={data} visible={() => true} />)).not.toContain("left out");
  });

  it("says so when every day a module settled was a history arm's", () => {
    const onlyHistory: PnlCalendarResult = { ...data, days: [{ ...day("pmcc", "keltner", "2026-10-13", 50), history: true }] };
    const html = text(<View data={onlyHistory} visible={() => true} module="pmcc" />);
    expect(html).toContain("nothing settled in this window");
    expect(html).toContain("1 session of history arms left out");
  });

  it("leaves out a module that is switched off", () => {
    const html = text(<View data={data} visible={(m) => m !== "meic" && m !== "curve"} />);
    // Without meic the 10-13 session is flies' -300 alone.
    expect(html).toContain("-$300.00");
    expect(html).not.toContain("could not be read");
  });
});

const trade = (over: Partial<PnlTrade>): PnlTrade => ({
  tag: "control",
  position_id: "SPX:control:2026-10-15",
  symbol: "SPX",
  strategy: "bwb_132",
  session: "2026-10-16",
  entry_time: "2026-10-15T10:00:30-04:00",
  exit_time: "2026-10-16T16:20:03-04:00",
  entry_spot: null,
  exit_spot: null,
  gross_pnl: 115,
  fees: 10.33,
  settlement: 0,
  slippage: 11.25,
  slippage_basis: "cost",
  net_pnl: 93.42,
  ...over,
});

describe("stamp", () => {
  it("shows the time, with the date in front when it is not the session's day", () => {
    expect(stamp("2026-10-16T16:20:03-04:00", "2026-10-16")).toBe("16:20");
    expect(stamp("2026-10-15T10:00:30-04:00", "2026-10-16")).toBe("10-15 10:00");
    expect(stamp("2026-10-16 15:29:37.556772-04:00", "2026-10-16")).toBe("15:29");
    expect(stamp(null, "2026-10-16")).toBe("—");
  });
});

describe("TradesTable", () => {
  it("lays money out gross, each cost, net, and names the slippage model", () => {
    const html = text(<TradesTable trades={[trade({})]} cellNet={93.42} />);
    for (const s of ["$115.00", "$10.33", "$11.25", "cost", "$93.42", "10-15 10:00", "16:20"]) expect(html).toContain(s);
    expect(html).not.toContain("does not reconcile");
  });

  it("reads an unrecorded cost as n/r, never $0.00", () => {
    const html = text(<TradesTable trades={[trade({ settlement: null, slippage: null })]} cellNet={93.42} />);
    expect(html).toContain("n/r");
    expect(html).not.toContain("$0.00");
  });

  it("says so when the trades do not sum to the cell", () => {
    const html = text(<TradesTable trades={[trade({})]} cellNet={100} />);
    expect(html).toContain("does not reconcile");
    expect(html).toContain("the cell says $100.00");
  });

  it("offers a trade's excursion only where it knows the module and the trade has a position id", () => {
    expect(text(<TradesTable trades={[trade({})]} cellNet={93.42} module="bwb" />)).toContain("▸");
    expect(text(<TradesTable trades={[trade({})]} cellNet={93.42} />)).not.toContain("▸");
    expect(text(<TradesTable trades={[trade({ position_id: null })]} cellNet={93.42} module="meic" />)).not.toContain("▸");
  });
});

const excursion = (over: Partial<PnlExcursion>): PnlExcursion => ({
  ok: true,
  recorded: true,
  basis: "gross_at_mid",
  ticks: 1200,
  refused_ticks: 4,
  best: { pnl: 90, at: "2026-08-28T10:20:11-04:00" },
  worst: { pnl: -135, at: "2026-08-24T12:02:55-04:00" },
  path: [
    ["2026-08-24T10:00:00-04:00", 0],
    ["2026-08-24T12:02:55-04:00", -135],
    ["2026-08-28T10:20:11-04:00", 90],
    ["2026-08-28T16:20:00-04:00", 85],
  ],
  endpoint: 85,
  gross: 85,
  reconciles: true,
  ...over,
});

describe("ExcursionView", () => {
  it("shows the best and worst with when, the exit, and the basis it is in", () => {
    const html = text(<ExcursionView x={excursion({})} />);
    for (const s of ["$90.00", "08-28 10:20", "-$135.00", "08-24 12:02", "exit $85.00", "equals the recorded gross"]) {
      expect(html).toContain(s);
    }
    expect(html).toContain("gross at mid");
    expect(html).toContain("4 refused");
  });

  it("flags an endpoint that does not reconcile with the recorded gross", () => {
    const html = text(<ExcursionView x={excursion({ reconciles: false, gross: 80 })} />);
    expect(html).toContain("does not reconcile with the recorded gross $80.00");
  });

  it("names a quote-history path as such, so it is not read as the module's own marks", () => {
    const html = text(<ExcursionView x={excursion({ basis: "gross_at_mid_from_quote_history" })} />);
    expect(html).toContain("priced from the recorded SPX quote history");
  });

  it("says why a module keeps no path, and draws nothing in its place", () => {
    const html = text(<ExcursionView x={{ ok: true, recorded: false, reason: "MEIC records each side's worst spot" }} />);
    expect(html).toContain("no excursion — MEIC records each side");
    expect(html).not.toContain("<svg");
  });
});
