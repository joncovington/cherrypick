import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { SupervisorJob, SystemSupervisorPayload } from "@console/shared";
import { SupervisorTab } from "../src/pages/System/SystemTabs";

/**
 * System › supervisor's jobs table opens on the jobs that need attention (#994), with every job one
 * click away on the filter, and says so when none does rather than drawing an empty table.
 */

function job(id: string, over: Partial<SupervisorJob> = {}): SupervisorJob {
  return {
    id,
    kind: "interval",
    enabled: true,
    enabledReason: null,
    schedule: "every 60s",
    state: "idle",
    level: "ok",
    runningPid: null,
    pidStartedAt: null,
    lastStart: null,
    lastExitCode: 0,
    lastExitAt: null,
    lastExitRequested: false,
    lastExitClass: null,
    lastExitStep: null,
    lastExitFailed: false,
    consecutiveFailures: 0,
    backoffUntil: null,
    nextRun: null,
    lastFireDay: null,
    missed: null,
    lastError: null,
    lastRestart: null,
    stderrLog: null,
    ...over,
  }; // fmt: skip
}

function payload(jobs: SupervisorJob[]): SystemSupervisorPayload {
  return {
    heartbeat: {
      present: true,
      alive: true,
      ageSeconds: 3,
      pid: 1,
      pidAlive: true,
      startedAt: null,
      loopSeq: 1,
      jobs: jobs.length,
      residentChildren: 0,
      rssMb: 50,
    },
    registry: { writtenAt: null, ageSeconds: 3, deriveErrors: {} },
    jobs,
    holds: [],
    restartRequests: [],
    daemons: [],
    anchor: { status: "OK", message: "ok", probeFailures: 0 },
  }; // fmt: skip
}

function render(p: SystemSupervisorPayload): string {
  const client = new QueryClient();
  client.setQueryData(["system", "supervisor"], p);
  return renderToString(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <SupervisorTab />
      </QueryClientProvider>
    </MemoryRouter>,
  ).replace(/<!-- -->/g, "");
}

const rows = (html: string) => [...html.matchAll(/<tr><td>([a-z0-9-]+)<\/td>/g)].map((m) => m[1]);

describe("the supervisor's jobs table", () => {
  it("opens on the jobs that need attention, the rest behind the filter", () => {
    const html = render(
      payload([
        job("watchdog"),
        job("meic-paper", { state: "failing", level: "warn", consecutiveFailures: 3 }),
        job("review-final"),
        job("streamer", { state: "failing", level: "critical" }),
      ]),
    );
    expect(rows(html).sort()).toEqual(["meic-paper", "streamer"]);
    expect(html).toContain("jobs needing attention");
    expect(html).toContain("2 of 4");
  });

  it("shows why a job ended in the suite's word, the code and step on hover, and a bare code without one", () => {
    const html = render(
      payload([
        job("morning-data", {
          state: "failing",
          level: "warn",
          lastExitCode: 65,
          lastExitClass: "source down",
          lastExitStep: "fundamentals-sec",
          lastExitFailed: true,
        }),
        job("reconcile", { state: "failing", level: "warn", lastExitCode: 3, lastExitFailed: true }),
      ]),
    );
    expect(html).toMatch(/class="pnl-neg" title="fundamentals-sec · exit 65 · [^"]*">source down ·/);
    expect(html).toMatch(/class="pnl-neg" title="[^"]*">exit 3 ·/);
  });

  it("keeps a job that only waits out of the ones needing attention", () => {
    const waiting = job("market-files", { state: "waiting", level: "unknown", lastExitCode: 75, lastExitClass: "source down" });
    expect(render(payload([waiting]))).toContain("No job needs attention.");
  });

  it("says when no job needs attention, never an empty table", () => {
    const html = render(payload([job("watchdog"), job("review-final")]));
    expect(rows(html)).toEqual([]);
    expect(html).toContain("No job needs attention. All 2 are under");
    expect(render(payload([]))).toContain("registry holds no job.");
  });
});
