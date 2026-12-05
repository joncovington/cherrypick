import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { foldThinBuckets } from "../src/lib/power";
import { BreakdownsPanel, type BreakdownRow } from "../src/pages/Meic/MeicBreakdownsPanel";
import { MeicBreakdowns, MeicDeepCards, deepQuery } from "../src/pages/Meic/MeicDeepCards";

const row = (bucket: string, trades: number, sessions: number): BreakdownRow => ({ bucket, trades, sessions, winPct: 80, avgNet: 12.5 });
const strip = (html: string) => html.replace(/<!-- -->/g, "");
const names = (rows: Array<{ bucket: string }>) => rows.map((r) => r.bucket);

describe("a bucket too small to read beside the others (#1739)", () => {
  it("folds a bucket holding under 2% of the cut's trades, and keeps one just over", () => {
    const { kept, thin } = foldThinBuckets([row("wide", 500, 30), row("narrow", 480, 30), row("stray", 9, 2), row("late", 21, 9)]);
    expect(names(kept)).toEqual(["wide", "narrow", "late"]);
    expect(names(thin)).toEqual(["stray"]);
  });

  it("folds nothing where every bucket is small, and has nothing to fold in an empty cut", () => {
    // Three trades each: small, but none is small beside the others.
    expect(foldThinBuckets([row("a", 3, 1), row("b", 3, 1)]).thin).toEqual([]);
    expect(foldThinBuckets([])).toEqual({ kept: [], thin: [] });
    const even = Array.from({ length: 60 }, (_, i) => row(`b${String(i)}`, 5, 1));
    expect(foldThinBuckets(even)).toEqual({ kept: even, thin: [] });
  });
});

describe("the breakdowns panel (#1739)", () => {
  const cuts = [
    { title: "By wing width", head: "wing", rows: [row("10-wide", 600, 30), row("5-wide", 390, 30), row("2-wide", 10, 2)] },
    { title: "By symbol", head: "symbol", rows: [row("AAA", 990, 30), row("BBB", 10, 2)] },
    { title: "By entry hour (ET)", head: "hour", rows: [row("10:00-11:00", 700, 30), row("18:00-19:00 *", 300, 4)] },
    { title: "By weekday", head: "weekday", rows: [] },
  ];
  const html = (loading = false) =>
    strip(
      renderToString(
        <QueryClientProvider client={new QueryClient()}>
          <BreakdownsPanel scope="the arms" cuts={cuts} loading={loading} />
        </QueryClientProvider>,
      ),
    );

  it("is one card naming its scope, with a table per cut that has buckets to compare", () => {
    const out = html();
    expect(out.match(/class="card /g)?.length).toBe(1);
    expect(out).toContain("the arms");
    expect(out.match(/<table/g)?.length).toBe(2); // wing and hour
    expect(out).toContain("<th>wing</th>");
    expect(out).toContain("<td>10-wide</td>");
  });

  it("says a folded bucket in a line under its table, with its trades and sessions, and gives it no row", () => {
    const out = html();
    expect(out).not.toContain("<td>2-wide</td>");
    expect(out).toContain("too few to read: 2-wide (10 trades over 2 sessions)");
  });

  it("folds a cut left with one bucket into a line: the withheld note, and what was folded", () => {
    const out = html();
    expect(out).not.toContain("<th>symbol</th>");
    expect(out).toContain("By symbol");
    expect(out).toContain("Single bucket (AAA)");
    expect(out).toContain("too few to read: BBB (10 trades over 2 sessions)");
  });

  it("keeps the off-session marker out of the bucket's name, and says nothing of a cut with no trades", () => {
    const out = html();
    expect(out).toContain("<td>18:00-19:00<span");
    expect(out).toContain("outside 09:00–16:00 ET");
    expect(out).not.toContain("By weekday");
  });

  it("draws a skeleton and no table while its read is out", () => {
    const out = html(true);
    expect(out).toContain("skeleton");
    expect(out).not.toContain("<table");
  });
});

describe("the pages that carry the panel (#1739)", () => {
  const deep = {
    calendar: [{ date: "2026-11-24", net: 40, trades: 2 }],
    nlv: [],
    byDelta: [row("0.10-0.15", 60, 5), row("0.15-0.20", 40, 5)],
    byWing: [row("10-wide", 100, 5)],
    bySymbol: [row("AAA", 100, 5)],
    byWeekday: [row("Fri", 30, 2), row("Mon", 40, 3), row("Tue", 30, 2)],
    byHour: [row("10:00-11:00", 70, 5), row("11:00-12:00", 30, 4)],
  };
  const render = (el: React.ReactElement, profile: string | null) => {
    const c = new QueryClient();
    c.setQueryData(["meic-deep", "paper", null, profile, "e1"], deep);
    return strip(renderToString(<QueryClientProvider client={c}>{el}</QueryClientProvider>));
  };

  it("the sessions tab draws one breakdowns card for the picked arm, by symbol among its cuts", () => {
    const out = render(<MeicDeepCards mode="paper" profile="bp-25k" era="e1" />, "bp-25k");
    expect(out.match(/<table/g)?.length).toBe(3); // delta, weekday, hour
    expect(out).toContain("Breakdowns");
    expect(out).toContain("bp-25k");
    expect(out).toContain("Single bucket (AAA)");
    expect(out).not.toContain("lv-4");
    // The weekday cut reads as the week runs, not by name.
    expect(out.indexOf("<td>Mon</td>")).toBeLessThan(out.indexOf("<td>Tue</td>"));
    expect(out.indexOf("<td>Tue</td>")).toBeLessThan(out.indexOf("<td>Fri</td>"));
  });

  it("names the arms where no arm is picked", () => {
    expect(render(<MeicDeepCards mode="paper" era="e1" />, null)).toContain("the arms");
  });

  it("an arm's page draws the same card without the symbol cut", () => {
    const out = render(<MeicBreakdowns mode="paper" symbol={null} profile="bp-25k" era="e1" />, "bp-25k");
    expect(out.match(/<table/g)?.length).toBe(3);
    expect(out).not.toContain("By symbol");
  });

  it("holds its read until the page knows its era, showing the skeleton meanwhile", () => {
    const out = renderToString(
      <QueryClientProvider client={new QueryClient()}>
        <MeicDeepCards mode="paper" ready={false} />
      </QueryClientProvider>,
    );
    expect(out).toContain("skeleton");
    expect(out).not.toContain("<table");
    // No read is started for an era the page has not resolved.
    expect(deepQuery("paper", null, null, null, false).enabled).toBe(false);
    expect(deepQuery("paper", null, "bp-25k", "e1", true)).toMatchObject({
      enabled: true,
      queryKey: ["meic-deep", "paper", null, "bp-25k", "e1"],
    });
  });
});
