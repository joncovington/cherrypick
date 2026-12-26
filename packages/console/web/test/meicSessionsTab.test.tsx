import { describe, it, expect, vi } from "vitest";
import type { ReactElement } from "react";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ModulePerformanceResult, SessionDay } from "@console/shared";
import { Cell, SessionCalendar } from "../src/components/performance/SessionCalendar";
import { MeicSessionsTab } from "../src/pages/Meic/MeicSessions";
import { sessionChoices } from "../src/lightbox/manifests/MeicLightbox";
import { stepDay } from "../src/lib/stepDay";

describe("a calendar cell that opens its session (#1739)", () => {
  const days: SessionDay[] = [
    { date: "2026-11-24", net: 40 },
    { date: "2026-11-25", net: 0, quiet: true },
    { date: "2026-11-26", holiday: true },
    { date: "2026-11-27" },
    { date: "2026-11-30", partial: { from: "10:05", to: "11:40" } },
  ];

  it("is a button for each session with a record where the page offers one, never a holiday or an unknown day", () => {
    const out = renderToString(<SessionCalendar days={days} onPick={() => undefined} />);
    expect(out.match(/<button/g)?.length).toBe(3);
    expect(out).toContain("2026-11-24: +$40");
    expect(out).toContain("open this session");
  });

  it("stays a plain cell everywhere else", () => {
    expect(renderToString(<SessionCalendar days={days} />)).not.toContain("<button");
  });

  it("hands the page its own date on a click", () => {
    const onPick = vi.fn();
    for (const d of [days[0]!, days[4]!]) {
      const el = Cell({ d, maxAbs: 40, onPick }) as ReactElement<{ type?: string; onClick?: () => void }>;
      expect(el.props.type).toBe("button");
      el.props.onClick?.();
    }
    expect(onPick.mock.calls).toEqual([["2026-11-24"], ["2026-11-30"]]);
  });
});

describe("the sessions tab's calendar on the page (#1739)", () => {
  const cal = (dates: string[]): SessionDay[] => dates.map((date) => ({ date, net: 1 }));
  const perf = {
    ok: true,
    module: "meic",
    mode: "paper",
    groups: [
      {
        tag: "bp-25k",
        calendar: cal(["2026-11-24", "2026-11-25"]),
        sessionNets: [],
        tradeNets: [],
        reading: {},
        standing: { kind: "trading" },
      },
      {
        tag: "old",
        calendar: cal(["2026-11-24"]),
        sessionNets: [["2026-11-24", 1]],
        tradeNets: [],
        reading: {},
        standing: { kind: "retired", since: "2026-11-24" },
      },
    ],
  } as unknown as ModulePerformanceResult;
  const render = (profile: string | null, mode: "paper" | "live" = "paper") => {
    const c = new QueryClient();
    const session = (date: string, net: number) => ({
      date,
      condors: 1,
      won: 1,
      endings: [{ ending: "expired", trades: 1 }],
      gross: net,
      fees: 0,
      settlementFees: 0,
      net,
      feesMissing: 0,
    });
    c.setQueryData(["meic-sessions", mode, null, profile, null], {
      mode,
      sessions: [session("2026-11-25", -5), session("2026-11-24", 40)],
    });
    // The marks come from every era's read.
    c.setQueryData(["performance", "meic", "ALL", mode], perf);
    c.setQueryData(["market-holidays"], { available: true, years: [2026], holidays: [], earlyCloses: [] });
    return renderToString(
      <QueryClientProvider client={c}>
        <MemoryRouter>
          <MeicSessionsTab
            mode={mode}
            onMode={() => undefined}
            day={null}
            onDay={() => undefined}
            onDayStep={() => undefined}
            sessions={[]}
            session={null}
            scope={{ day: null, symbol: null, profile, era: null }}
            ready
            apart={profile === null}
            onOpen={() => undefined}
          />
        </MemoryRouter>
      </QueryClientProvider>,
    );
  };

  it("draws every era's marks, and says what a pooled reading leaves out", () => {
    expect(render(null)).toContain("Wed, Nov 25: -$5.00, 1 condor");
    expect(render(null)).toContain("control set apart");
    expect(render("bp-25k")).not.toContain("control set apart");
  });

  it("ends a picked arm no longer trading at its last day", () => {
    const out = render("old");
    expect(out).toContain("Tue, Nov 24: +$40.00");
    expect(out).not.toContain("Nov 25: ");
  });

  it("carries the account's value in live only", () => {
    expect(render(null)).not.toContain("What is the account worth?");
    expect(render(null, "live")).toContain("What is the account worth?");
  });
});

describe("the header's session select (#1739)", () => {
  it("offers a day opened from the calendar that is not among the newest 20, once", () => {
    expect(sessionChoices("2026-10-01", ["2026-12-04", "2026-12-03"])).toEqual(["2026-10-01", "2026-12-04", "2026-12-03"]);
    expect(sessionChoices("2026-12-03", ["2026-12-04", "2026-12-03"])).toEqual(["2026-12-04", "2026-12-03"]);
    expect(sessionChoices(null, ["2026-12-04"])).toEqual(["2026-12-04"]);
  });

  it("walks the day arrows from a day opened outside the newest 20, as the header does", () => {
    const newest = ["2026-12-04", "2026-12-03"];
    const days = sessionChoices("2026-10-01", newest);
    expect(stepDay(days, "2026-10-01", "2026-12-05", 1)).toBe("2026-12-03");
    expect(stepDay(days, "2026-10-01", "2026-12-05", -1)).toBe("2026-10-01");
  });
});
