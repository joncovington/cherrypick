import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { SessionDay } from "@console/shared";
import { calendarWeeks, SessionCalendar } from "../src/components/performance/SessionCalendar";
import { scopedSessionDays } from "../src/lib/sessionDays";

/**
 * #1835: a day holding a condor whose fees are not recorded has no net, so the calendar
 * reads that day n/r, never as gross less $0.
 */

const html = (el: React.ReactElement, client = new QueryClient()) =>
  renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");

describe("a session without a net in the calendar (#1835)", () => {
  const DAYS: SessionDay[] = [
    { date: "2026-11-02", net: 44 },
    { date: "2026-11-03", unrecorded: true },
    { date: "2026-11-04", net: 30 },
    { date: "2026-11-09", net: 12 },
  ];

  it("reads the day and its week n/r, never the other days' sum", () => {
    const weeks = calendarWeeks(DAYS);
    expect(weeks.map((w) => [w.monday, w.net, w.unrecorded])).toEqual([
      ["2026-11-02", null, true],
      ["2026-11-09", 12, false],
    ]);
    const out = html(<SessionCalendar days={DAYS} />);
    expect(out.match(/>n\/r</g)).toHaveLength(2);
    expect(out).not.toContain("+$74.00");
    expect(out).toContain("+$12.00");
    expect(out).toContain("4 sessions, 4 with a close");
    expect(out).toContain("n/r: a condor's fees are not recorded".replace("'", "&#x27;"));
  });

  it("is laid over the arms' calendars as a session with no net, not an unknown one", () => {
    const days = scopedSessionDays(
      [
        { date: "2026-11-02", net: 44 },
        { date: "2026-11-03", net: null },
      ],
      [],
    );
    expect(days).toEqual([
      { date: "2026-11-02", net: 44 },
      { date: "2026-11-03", unrecorded: true },
    ]);
  });
});
