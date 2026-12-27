import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import type { ReactElement } from "react";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { EarningsScreenBreakdown, EarningsScreenCounts, EarningsScreening as Screening } from "@console/shared";
import { BANDS, LIMIT_AT, meterOf, missWords, nearOf, reportWords, whyWords } from "../src/lib/earningsScreening";
import { EarningsScreening, NearCard, ReviewCard, ScanChip, SoonCard, StepsCard, WhyCard } from "../src/pages/Earnings/EarningsScreening";

/** Earnings' screening tab on the made-up states `pnpm state-preview` draws. */
const api = (name: string) =>
  (
    JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "tools", "states", `earnings-screening-${name}.json`), "utf-8")) as {
      api: Record<string, unknown>;
    }
  ).api;
const full = api("full")["/api/earnings/screening"] as Screening;
const empty = api("empty")["/api/earnings/screening"] as Screening;
const counts = api("full")["/api/earnings/screen"] as EarningsScreenCounts;
const m = counts.metrics!;
const b = m.breakdown;

const html = (el: ReactElement, c = new QueryClient(), at = "/earnings/screening") =>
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

describe("who reports soon", () => {
  it("counts each name once, over the states and over the days", () => {
    expect(Object.values(full.counts).reduce((a, v) => a + v, 0)).toBe(full.names.length);
    expect(full.days.reduce((a, d) => a + d.names, 0)).toBe(full.names.length);
    const s = text(html(<SoonCard x={full} />));
    expect(s).toContain(`${full.counts.passes} of ${full.names.length} pass the morning check`);
    expect(s).toContain("screened again on live prices at 3:35 PM");
    expect(s).toContain("110 more names");
  });
  it("names the first thing short and says how many more there are", () => {
    const s = text(html(<SoonCard x={{ ...full, names: full.names.filter((n) => n.misses.length > 1).slice(0, 1) }} />));
    expect(s).toMatch(/needs [\d,.$%]+ +and 1 more/);
  });
  it("draws a meter and its legend only where a reading was measured", () => {
    const passing = { ...full, names: full.names.filter((n) => n.state === "passes") };
    expect(html(<SoonCard x={passing} />)).not.toContain("es-toward");
    expect(html(<SoonCard x={full} />)).toContain("es-toward");
  });
  it("shows a missing reading as n/r and keeps the module's words", () => {
    const one = {
      ...full.names[0]!,
      state: "unchecked" as const,
      misses: [],
      note: "no option chain",
      expectedPct: null,
      ivRv: null,
      insidePct: null,
    };
    const s = text(html(<SoonCard x={{ ...full, names: [one] }} />));
    expect(s.match(/n\/r/g)).toHaveLength(3);
    expect(s).toContain("no option chain");
    expect(s).toContain("not checked");
  });
  it("says why the list is empty, without a chip about readings", () => {
    const s = text(html(<SoonCard x={empty} />));
    expect(s).toContain("No names in the next ten sessions");
    expect(s).toContain("It found none to read.");
    expect(s).not.toContain("morning reading");
    expect(text(html(<SoonCard x={{ ...empty, scan: { ...empty.scan, reach: 3 } }} />))).toContain("Next 3 sessions");
  });
  it("warns when this morning's scan has not finished", () => {
    const chip = (state: Screening["scan"]["state"]) => text(html(<ScanChip x={{ ...full, scan: { ...full.scan, state } }} />));
    expect(chip("late")).toContain("not scanned today");
    expect(chip("running")).toContain("scanning, 118 of 118");
    expect(chip("done")).toContain("scanned 6:41 AM, 118 of 118");
    expect(chip("none")).toContain("no morning scan yet");
  });
});

describe("the words", () => {
  it("puts each reading in its own unit", () => {
    const w = (criterion: string, measured: number | null, needs: number) => missWords({ criterion, kind: "near", measured, needs });
    expect(w("winrate", 0.46, 0.5)).toBe("Stayed inside 46%, needs 50%");
    expect(w("price", 4.5, 10)).toBe("Price $4.50, needs $10.00");
    expect(w("term_structure", 0.001, -0.004)).toBe("Term structure 0.001, needs -0.004 or lower");
    expect(w("avg_volume", null, 1_500_000)).toBe("Average volume not read");
  });
  it("puts the limit at one place on every meter", () => {
    const at = (measured: number | null, needs: number) => meterOf({ criterion: "price", kind: "near", measured, needs });
    expect([at(5, 10), at(10, 10), at(99, 10), at(-1, 10), at(null, 10)]).toEqual([LIMIT_AT / 2, LIMIT_AT, 100, 0, null]);
  });
  it("reads an unknown or missing reason plainly", () => {
    expect([whyWords("iv_rv_ratio_unverified"), whyWords("some_new_check"), whyWords(null)]).toEqual([
      "A reading was missing",
      "Some new check",
      "Reason not recorded",
    ]);
    expect(reportWords({ date: null, when: "unknown" })).toBe("time not given");
  });
  it("names the distance bands the module counts", () => {
    const src = fs.readFileSync(
      path.resolve(__dirname, "..", "..", "..", "earnings", "src", "cherrypick", "earnings", "screen_metrics.py"),
      "utf-8",
    );
    expect(/DISTANCE_EDGES = \((.*)\)/.exec(src)![1]).toBe("0.10, 0.25, 0.50");
    expect(BANDS.map(([, words]) => words)).toEqual(["within a tenth", "a tenth to a quarter", "a quarter to half", "further off"]);
  });
  it("has words for every reason the scanner can give", () => {
    const src = fs.readFileSync(
      path.resolve(__dirname, "..", "..", "..", "earnings", "src", "cherrypick", "earnings", "scanner.py"),
      "utf-8",
    );
    const map = /_REJECT_REASON_MAP[^=]*= \{([\s\S]*?)\n\}/.exec(src)![1]!;
    const reasons = [...map.matchAll(/"([a-z_]+)":/g)].map((r) => r[1]!).filter((r) => !r.endsWith("_unverified"));
    expect(reasons.length).toBeGreaterThan(10);
    const raw = (r: string) => r.charAt(0).toUpperCase() + r.slice(1).replace(/_/g, " ");
    expect(reasons.filter((r) => whyWords(r) === raw(r) && !["strategy_retired", "no_weekly_options"].includes(r))).toEqual([]);
  });
});

describe("how names thin out", () => {
  it("adds up from screened to opened", () => {
    expect(b.accepted + b.rejected).toBe(b.screened);
    expect(b.drops.reduce((a, d) => a + d.count, 0) + b.unrecorded).toBe(b.accepted - b.opened);
    const s = text(html(<StepsCard m={m} entryAt="15:35" />));
    expect(s).toContain("92 opened from 4,120 screened");
    expect(s).toContain("76 passed but did not open");
    expect(s).toContain("Strategy retired 31");
    expect(s).toContain("7 set aside earlier");
  });
  it("counts rows from older rules on a chip, and not test rows", () => {
    const s = text(
      html(
        <StepsCard
          m={{
            ...m,
            excluded: [
              { kind: "legacy", rows: 40, note: "" },
              { kind: "session", rows: 9, note: "" },
            ],
          }}
          entryAt="15:35"
        />,
      ),
    );
    expect(s).toContain("40 older rows left out");
  });
  it("gives a check made first no count of its own", () => {
    const s = text(html(<WhyCard b={b} />));
    expect(s).toMatch(/Average volume too low 2,610 No options listed 310/);
    expect(s).toMatch(/Spread too wide 720 96/);
    expect(s).toContain("48 not measured");
    expect(s).toContain("3 checks that never acted alone");
    expect(s).not.toContain("Term structure too flat");
  });
  it("keeps average volume out of the near-miss total", () => {
    expect(nearOf(b)).toEqual({ close: 47, all: 153 });
    const s = text(html(<NearCard b={b} />));
    expect(s).toContain("47 of 153 were within a tenth of the limit");
    expect(s).toContain("counts, not profit");
    expect(s).toContain("Average volume too low 118 of 2,530");
  });
  it("says so when nothing was near a limit", () => {
    const none: EarningsScreenBreakdown = { ...b, distances: [] };
    expect(text(html(<NearCard b={none} />))).toContain("nothing was turned away by one measured check alone");
  });
});

describe("one session's reviews", () => {
  const review = (r: Screening["review"]) => text(html(<ReviewCard r={r} today={full.today} onDay={nothing} />));
  it("accounts for every name", () => {
    const r = full.review!;
    expect(r.opened.length + r.groups.reduce((a, g) => a + g.names.length, 0)).toBe(r.names);
    const s = review(r);
    expect(s).toContain("5 of 23 names opened at least one trade");
    expect(s).toContain("The other 18 names, by why");
    expect(s).toContain("others: spread too wide");
  });
  it("offers the last day with names on an empty one", () => {
    expect(review(empty.review)).toMatch(/No earnings on the calendar.*Go to the last day with names/);
    expect(review({ ...empty.review!, empty: "all set aside" })).toContain("Every name was set aside");
    expect(review(null)).toContain("no entry scan is recorded in this era");
  });
});

describe("the page", () => {
  const page = (screen: EarningsScreenCounts | undefined, at = "/earnings/screening", era: string | null = null) => {
    const c = new QueryClient();
    const q = new URL(at, "http://x").searchParams;
    const key = new URLSearchParams();
    if (q.get("day")) key.set("day", q.get("day")!);
    if (era) key.set("era", era);
    c.setQueryData(["earnings-screening", key.toString()], full);
    if (screen) c.setQueryData(["earnings-screen-counts", era ?? ""], screen);
    return text(html(<EarningsScreening era={era} />, c, at));
  };
  it("asks for the day and the era picked", () => {
    expect(page(counts, "/earnings/screening?day=2027-01-20", "ALL")).toContain("92 opened");
  });
  it("shows the morning and the reviews while the slower counts load", () => {
    const s = page(undefined);
    expect(s).toContain("19 of 118");
    expect(s).toContain("5 of 23");
    expect(s).not.toContain("92 opened");
  });
  it("says a failed count failed, never as none", () => {
    const s = page({ ok: false, error: "the module did not answer", metrics: null });
    expect(s).toContain("the module did not answer");
    expect(s).not.toContain("no name has been screened");
  });
});
