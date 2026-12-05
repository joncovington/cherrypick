import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { SessionDay } from "@console/shared";
import { calendarWeeks, SessionCalendar } from "../src/components/performance/SessionCalendar";

const html = (el: React.ReactElement) => renderToString(el).replace(/<!--\s*-->/g, "");

// Thanksgiving week 2026 and the week after: a close, a quiet run, the holiday, the early close.
const DAYS: SessionDay[] = [
  { date: "2026-11-23", net: 138.12 },
  { date: "2026-11-24", net: 0, quiet: true },
  { date: "2026-11-25", net: 38.8 },
  { date: "2026-11-26", holiday: true },
  { date: "2026-11-27", net: 110.03, early_close: true },
  { date: "2026-11-30", net: 226.98 },
  { date: "2026-12-01" },
];

describe("an arm's sessions as a calendar", () => {
  it("lays a column a week, a row a weekday, and totals each week", () => {
    const weeks = calendarWeeks(DAYS);
    expect(weeks.map((w) => w.monday)).toEqual(["2026-11-23", "2026-11-30"]);
    expect(weeks[0].net).toBe(286.95);
    expect(weeks[1].cells[1]).toEqual({ date: "2026-12-01" });
    expect(weeks[1].cells[2]).toBeUndefined();
  });

  it("says $0 for a quiet run, closed for a holiday, ½ for an early close, and counts both", () => {
    const out = html(<SessionCalendar days={DAYS} />);
    expect(out).toContain("23 Nov");
    expect(out).toContain("+$138.12");
    expect(out).toContain(">$0<");
    expect(out).toContain(">closed<");
    expect(out).toContain("½");
    expect(out).toContain("+$286.95");
    expect(out).toContain("5 sessions, 4 with a close");
  });
});

describe("an arm no longer trading", () => {
  it("ends its calendar at its last day, and a week with nothing known totals a dash", () => {
    const days: SessionDay[] = [...DAYS, { date: "2026-12-07" }, { date: "2026-12-08", net: 0, quiet: true }];
    const cut = html(<SessionCalendar days={days} until="2026-11-30" />);
    expect(cut).not.toContain("7 Dec");
    expect(cut).toContain("5 sessions, 4 with a close");
    expect(calendarWeeks([{ date: "2026-12-07" }])[0].net).toBeNull();
  });

  it("dashes a session the loop was down for part of, with or without a close, and says when", () => {
    const gap = { from: "09:54", to: "16:00" };
    const days: SessionDay[] = [
      { date: "2026-11-30", net: 0, quiet: true },
      { date: "2026-12-01", partial: gap },
      { date: "2026-12-02", net: -4533.14, partial: gap },
    ];
    const out = html(<SessionCalendar days={days} />);
    expect(out.match(/sc-partial/g)).toHaveLength(2);
    expect(out).toContain(">partial<");
    expect(out).toContain("-$4,533.14");
    expect(out).toContain("the loop was down 09:54–16:00 ET");
    expect(out).toContain("3 sessions, 1 with a close");
    expect(out).toContain("Dashed: the loop was down for part of the session (2).");
  });

  it("says a module without a log of its runs cannot tell a quiet session from an unknown one", () => {
    const out = html(<SessionCalendar days={[{ date: "2026-11-30", net: 5 }, { date: "2026-12-01" }]} loopLog={false} />);
    expect(out).toContain("1 sessions with a close");
    expect(out).toContain("keeps no log of its loop&#x27;s runs");
    expect(out).not.toContain("$0 ran and closed nothing");
  });
});
