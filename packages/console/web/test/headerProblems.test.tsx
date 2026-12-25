import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import type { AlertDaemonHealth, DeskLiveness } from "@console/shared";
import { listProblems, ProblemList, type Problem, type ProblemInput } from "../src/components/shell/HeaderProblems";

/** The top bar's left side: only what is in error or warning, errors first, and nothing for what is well. */

const producer = (id: string, overBy: number | null, ageSeconds: number | null = 30): DeskLiveness =>
  ({ id, label: id, kind: "loop", ageSeconds, cadenceSeconds: 60, overBy }) as DeskLiveness;
const daemon = (state: AlertDaemonHealth["state"]): AlertDaemonHealth =>
  ({ state, pid: 1, ageSeconds: 600, alertsSeen: 0 }) as unknown as AlertDaemonHealth;
const phase = (p: string) => ({ phase: p, reason: null, gatesTotal: 5, gatesMeasured: 5, gatesMet: 4 });

const WELL: ProblemInput = {
  apiUnreachable: false,
  dxlink: "connected",
  readOnlyCredential: false,
  liveness: [producer("streamer", null), producer("gex", null, null)],
  featuresFailure: null,
  watchdog: { overall: "OK", ageSeconds: 60 },
  morning: phase("green"),
  universe: [],
  alertDaemon: daemon("ok"),
};
const texts = (over: Partial<ProblemInput>) => listProblems({ ...WELL, ...over }).map((p) => p.text);

describe("listProblems", () => {
  it("has nothing for a suite that is well, idle or still loading", () => {
    expect(texts({})).toEqual([]);
    expect(texts({ dxlink: "disconnected", alertDaemon: daemon("off") })).toEqual([]);
    expect(texts({ dxlink: "connecting", liveness: [], watchdog: undefined, morning: null, alertDaemon: null })).toEqual([]);
  });

  it("puts errors before warnings", () => {
    const all = listProblems({
      ...WELL,
      apiUnreachable: true,
      dxlink: "error",
      readOnlyCredential: true,
      liveness: [producer("meic", 90, 150), producer("streamer", null)],
      featuresFailure: "no answer",
      watchdog: { overall: "WARN", ageSeconds: 540 },
      morning: phase("yellow"),
      universe: ["universe not rebuilt since 2026-12-09", "watchlist not synced since 2026-12-09"],
      alertDaemon: daemon("down"),
    });
    expect(all.map((p) => `${p.tone}: ${p.text}`)).toEqual([
      "error: console API unreachable",
      "error: dxlink error",
      "error: meic 2m 30s",
      "warn: read-only credential",
      "warn: module switches unknown",
      "warn: watchdog WARN, 9m",
      "warn: morning YELLOW, 4 of 5 measured gates met",
      "warn: universe not rebuilt since 2026-12-09 +1",
      "warn: alert daemon down",
    ]);
  });

  it("puts a critical watchdog among the errors", () => {
    expect(listProblems({ ...WELL, watchdog: { overall: "CRITICAL", ageSeconds: 60 }, readOnlyCredential: true })[0]).toMatchObject({
      key: "watchdog",
      tone: "error",
    });
  });

  it("counts a red morning as an error and a stale alert daemon as a warning", () => {
    expect(listProblems({ ...WELL, morning: phase("red") })[0]?.tone).toBe("error");
    expect(listProblems({ ...WELL, alertDaemon: daemon("stale") })).toMatchObject([{ tone: "warn", text: "alert daemon stale, 10m ago" }]);
  });
});

describe("ProblemList", () => {
  const some = (n: number): Problem[] =>
    Array.from({ length: n }, (_, i) => ({ key: `k${i}`, tone: "warn", text: `p${i}`, detail: `why ${i}` }));
  const html = (n: number, open = false) =>
    renderToString(<ProblemList problems={some(n)} initiallyOpen={open} />).replace(/<!-- -->/g, "");

  it("draws nothing with no problem", () => {
    expect(html(0)).toBe("");
  });

  it("counts what each width leaves out, and has no button where nothing is", () => {
    expect(html(1)).not.toContain("more");
    expect(html(3)).not.toContain("more-count-wide");
    expect(html(3)).toMatch(/more-count-tablet">\+1 more/);
    const five = html(5);
    expect(five).toMatch(/more-count-wide">\+2 more/);
    expect(five).toMatch(/more-count-phone">\+4 more/);
    expect(five).not.toContain("p3");
  });

  it("lists every problem with its detail once open", () => {
    expect(html(5, true)).toContain("why 4");
  });
});
