import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ResearchProgress, ResearchQueue, ResearchTask, StudyRow } from "@console/shared";
import {
  QueueCards,
  QueueDialogBody,
  TaskDetail,
  ago,
  argRows,
  argsLine,
  etMs,
  etaText,
  BacktestQueueTab,
  headline,
  laneOf,
  laneStyle,
  originLabel,
  paceText,
  rateText,
  plan,
  queueItems,
  queuePollMs,
  resultLine,
  stamp,
  taskRow,
  type QueueItem,
} from "../src/pages/Backtest/QueueTab";
import { indexStudies, splitTitle, type StudyIndex } from "../src/pages/Backtest/studyIndex";
import { ListViewContext } from "../src/components/ViewSwitch";

describe("the research queue tab: rows", () => {
  it("lists up next and the failures as rows, in the same order, with the running task still large", () => {
    const tasks = [
      task({ id: 6, step: "running", status: "running", startedAt: "2026-10-27T11:00:00", waits: null }),
      task({ id: 3, step: "ready-early", waits: "ready" }),
      task({ id: 2, step: "early-wait" }),
      task({ id: 4, step: "study-failed", status: "failed", finishedAt: "2026-10-27T09:00:00", waits: null, exitCode: 1 }),
    ];
    const out = wrap(
      <ListViewContext.Provider value="rows">
        <QueueCards q={queue(tasks)} nowMs={NOW} />
      </ListViewContext.Provider>,
    );
    expect(out).toContain('class="study-tile study-hero q-hero" data-task="6"');
    expect(out.match(/class="bt-row"/g)?.length).toBe(3);
    expect(out).not.toContain('class="study-tile" data-task');
    expect(out.indexOf("ready-early")).toBeLessThan(out.indexOf("early-wait"));
    expect(out).toContain('class="tr-item bt-item is-attn"');
    expect(out).toContain("ready: starts next");
  });
});

/**
 * The Backtest page's queue tab (as cards 2026-11-03): the running task large, then up next in the
 * runner's order, the last week's failures and runs started by hand, each opening to a lightbox. Why
 * a row waits is the orchestrator's reason, shown verbatim; the page decides nothing about the
 * queue, only how to lay it out.
 */

const NOW = etMs("2026-10-27T12:00:00") as number;

function task(over: Partial<ResearchTask>): ResearchTask {
  const t: ResearchTask = {
    id: 1,
    study: "item17",
    step: "fetch-chains",
    name: "item17/fetch-chains",
    kind: "fetch-chains",
    output: null,
    result: null,
    args: { requests: "C:\\Users\\x\\.cherrypick\\research\\item17\\requests.json", workers: 3 },
    needs: "thetadata",
    notBefore: null,
    stopBy: null,
    status: "queued",
    createdAt: "2026-10-26T20:00:00",
    startedAt: null,
    finishedAt: null,
    runs: 0,
    exitCode: null,
    note: null,
    waits: "the ThetaData session is held by another process",
    lane: null,
    position: null,
    progress: null,
    ...over,
  };
  return { ...t, name: `${t.study}/${t.step}` };
}

function byHand(over: Partial<ResearchProgress>): ResearchProgress {
  return {
    file: "backtest-run-meic-77",
    job: "backtest-run-meic",
    state: "running",
    phases: [{ name: "sessions", done: 3, total: 10, unit: "days", current: "2026-10-14" }],
    fraction: 0.3,
    etaSeconds: 600,
    rate: { phase: "sessions", secondsEach: 57.2 },
    ageSeconds: 2,
    line: "sessions 3/10 days (2026-10-14) · ~00:10 remaining",
    note: null,
    startedAt: Date.now() / 1000 - 300,
    updatedAt: Date.now() / 1000 - 2,
    ...over,
  };
}

function queue(tasks: ResearchTask[], hand: ResearchProgress[] = []): ResearchQueue {
  return { sessionHeld: true, blackout: ["18:30", "20:30"], tasks, byHand: hand };
}

const wrap = (node: React.ReactNode) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!-- -->/g, "");

function render(q: ResearchQueue, studies?: StudyIndex): string {
  return wrap(<QueueCards q={q} nowMs={NOW} studies={studies} />);
}

describe("the research queue tab: the footer", () => {
  it("keeps the wait rules and queue-add syntax behind the card's ?, not on the page", () => {
    const out = wrap(<BacktestQueueTab />).replace(/<!-- -->/g, "");
    expect(out).toContain("About Research queue");
    expect(out).not.toContain("queue-add");
    expect(out).not.toContain("--not-before");
  });
});

describe("the research queue tab: two lanes", () => {
  const script = { kind: "script", needs: "", args: { path: "packages/backtest/scripts/x.py" } };
  const tasks = () => [
    task({
      id: 377,
      study: "item90",
      step: "study",
      name: "item90/study",
      ...script,
      lane: "local",
      status: "running",
      startedAt: "2026-11-16T23:45:24",
      waits: null,
    }),
    task({ id: 390, study: "fullset", step: "probe", name: "fullset/probe", lane: "vendor", waits: "ready", position: 1 }),
    task({
      id: 391,
      study: "fullset",
      step: "zero-spx",
      name: "fullset/zero-spx",
      lane: "vendor",
      waits: "waits for fullset/probe",
      position: 2,
    }),
    task({ id: 378, study: "item91", step: "plan", name: "item91/plan", ...script, lane: "local", waits: "ready", position: 1 }),
  ];

  it("numbers up next within each lane and names each lane's next row", () => {
    const items = queueItems(queue(tasks()), NOW);
    const next = items.filter((i) => i.kind === "task" && i.section === "next");
    expect(next.map((i) => (i.kind === "task" ? `${laneOf(i.t)}:${String(i.pos)}:${i.t.step}` : ""))).toEqual([
      "vendor:1:probe",
      "vendor:2:zero-spx",
      "local:1:plan",
    ]);
    expect(headline(plan(queue(tasks())))).toBe("1 running · 3 queued · next vendor: fullset/probe · next local: item91/plan");
  });

  it("shows only the lanes running something, and one up-next list per lane", () => {
    const html = render(queue(tasks()));
    // The vendor lane runs nothing, so it has no column; its queued rows still list below.
    expect(html).not.toContain('data-lane="vendor"');
    expect(html).toMatch(/data-lane="local"[\s\S]*?data-task="377"/);
    expect(html).not.toContain('data-lane="hand"');
    expect(html).not.toContain("Nothing running");
    expect(html).toContain("Up next · vendor lane");
    expect(html).toContain("Up next · local lane");
  });

  it("draws the vendor lane alone when only a fetch runs, and two local tasks side by side in a lane twice as wide", () => {
    const idle = tasks().filter((t) => t.status !== "running");
    const fetching = render(
      queue([...idle.filter((t) => t.id !== 390), { ...idle.find((t) => t.id === 390)!, status: "running", waits: null }]),
    );
    expect(fetching).toMatch(/data-lane="vendor"[\s\S]*?data-task="390"/);
    expect(fetching).not.toContain('data-lane="local"');
    const running = tasks().find((t) => t.status === "running")!;
    const twoLocal = render(queue([...tasks(), { ...running, id: 379, step: "smoke", name: "item90/smoke" }]));
    const lane = /<section[^>]*data-lane="local"[^>]*>/.exec(twoLocal)?.[0] ?? "";
    expect(lane).toContain("flex-grow:2");
    expect(lane).toContain("flex-basis:532px");
    expect(twoLocal).toMatch(/q-lane-tiles[\s\S]*?data-task="377"[\s\S]*?data-task="379"/);
    expect(laneStyle(1)).toEqual({ flexGrow: 1, flexBasis: "260px" });
  });

  it("gives the runs by hand a column only while one is live, and one idle tile when nothing runs", () => {
    const idle = tasks().filter((t) => t.status !== "running");
    const html = render(queue(idle));
    expect(html).not.toContain("data-lane=");
    expect(html).toContain("Nothing running");
    expect(html).toContain("The top ready row starts at the next tick.");
    const waiting = render(queue(idle.map((t) => ({ ...t, waits: "waits for x/fetch" }))));
    expect(waiting).toContain("Everything queued is waiting");
    const withHand = render(queue(idle, [byHand({})]));
    expect(withHand).toContain('data-lane="hand"');
    expect(withHand).not.toContain("Nothing running");
  });

  it("reads an older orchestrator's row's lane from what it needs", () => {
    expect(laneOf(task({ lane: null }))).toBe("vendor");
    expect(laneOf(task({ lane: null, needs: "", kind: "script" }))).toBe("local");
  });
});

describe("the research queue tab: sections", () => {
  it("lists queued rows by the orchestrator's position, so a raised row queued last is next", () => {
    const tasks = [
      task({ id: 378, step: "plan", waits: "ready", position: 2 }),
      task({ id: 384, step: "plan-2", waits: "ready", position: 3 }),
      task({ id: 390, step: "probe", waits: "ready", position: 1 }),
      task({ id: 391, step: "zero-spx", waits: "waits for fullset/probe", position: 4 }),
    ];
    const p = plan(queue(tasks));
    expect(p.queued.map((x) => x.id)).toEqual([390, 378, 384, 391]);
    expect(headline(p)).toContain("next vendor: item17/probe");
  });

  it("puts running first, then queued in the runner's order: ready first, oldest first", () => {
    const tasks = [
      task({ id: 5, step: "late-wait" }),
      task({ id: 4, step: "ready-late", waits: "ready" }),
      task({ id: 2, step: "early-wait" }),
      task({ id: 3, step: "ready-early", waits: "ready" }),
      task({ id: 6, step: "running", status: "running", startedAt: "2026-10-27T11:00:00", waits: null }),
    ];
    const p = plan(queue(tasks));
    expect(p.running.map((t) => t.step)).toEqual(["running"]);
    expect(p.queued.map((t) => t.step)).toEqual(["ready-early", "ready-late", "early-wait", "late-wait"]);
    expect(headline(p)).toBe("1 running · 4 queued · next vendor: item17/ready-early");
    // The running task is the large tile; up next is numbered in the runner's order.
    const items = queueItems(queue(tasks), NOW);
    expect(items.map((i) => (i.kind === "task" ? `${i.section}:${i.t.step}` : i.key))).toEqual([
      "running:running",
      "next:ready-early",
      "next:ready-late",
      "next:early-wait",
      "next:late-wait",
    ]);
    const html = render(queue(tasks));
    expect(html).toContain('class="study-tile study-hero q-hero" data-task="6"');
    expect(html.indexOf("ready-early")).toBeLessThan(html.indexOf("ready-late"));
    expect(html.indexOf("ready-late")).toBeLessThan(html.indexOf("early-wait"));
    expect(html).toContain('class="q-pos">1<');
    expect(html).toContain('class="q-pos is-waiting">3<');
    expect(html.match(/>ready</g)).toHaveLength(2);
    expect(html.match(/>waiting</g)).toHaveLength(2);
  });

  it("keeps finished rows off the tab, except a failure or stop in the last week, newest first", () => {
    const tasks = [
      task({ id: 1, step: "fetch", status: "done", finishedAt: "2026-10-26T10:00:00", waits: null }),
      task({ id: 2, step: "study-old", status: "failed", finishedAt: "2026-10-01T10:00:00", waits: null, exitCode: 1 }),
      task({ id: 3, step: "study-stopped", status: "stopped", finishedAt: "2026-10-25T10:00:00", waits: null }),
      task({ id: 4, step: "study-failed", status: "failed", finishedAt: "2026-10-27T09:00:00", waits: null, exitCode: 1 }),
      task({ id: 5, step: "plan", status: "cancelled", finishedAt: "2026-10-27T09:30:00", waits: null }),
    ];
    const p = plan(queue(tasks), undefined, NOW);
    expect(p.attention.map((t) => t.step)).toEqual(["study-failed", "study-stopped"]);
    const html = render(queue(tasks));
    expect(html).toContain("Failed or stopped");
    expect(html).toContain("last 7 days");
    expect(html.indexOf("study-failed")).toBeLessThan(html.indexOf("study-stopped"));
    for (const gone of ["· fetch ·", "study-old", "· plan ·"]) expect(html).not.toContain(gone);
    expect(html).toContain("Nothing running");
  });

  it("moves a failure a later run of its step finished to its own section, and says what a pending re-run is doing", () => {
    const tasks = [
      task({ id: 10, step: "study", status: "failed", finishedAt: "2026-10-26T10:00:00", waits: null, exitCode: 1 }),
      task({ id: 11, step: "study", status: "failed", finishedAt: "2026-10-26T11:00:00", waits: null, exitCode: 1 }),
      task({ id: 12, step: "study", status: "done", finishedAt: "2026-10-26T12:00:00", waits: null }),
      task({ id: 20, step: "smoke", status: "failed", finishedAt: "2026-10-27T08:00:00", waits: null, exitCode: 1 }),
      task({ id: 21, step: "smoke", status: "queued", waits: "ready" }),
      task({ id: 30, step: "plan", status: "failed", finishedAt: "2026-10-27T07:00:00", waits: null, exitCode: 1 }),
    ];
    const p = plan(queue(tasks), undefined, NOW);
    // 10 and 11 were fixed by 12 (11 failed again before it); 20 waits on its re-run; 30 has none.
    expect(p.attention.map((t) => t.id)).toEqual([20, 30]);
    expect(p.resolved.map((t) => t.id)).toEqual([11, 10]);
    expect(p.rerunOf.get(10)?.id).toBe(12);
    const html = render(queue(tasks));
    expect(html).toContain("Fixed by a later run");
    expect(html).toContain("fixed by #12, done");
    expect(html.match(/>fixed</g)).toHaveLength(2); // the fixed ones read calm, not as failures
    expect(html).toContain("re-run #21 queued");
    expect(html.indexOf("Failed or stopped")).toBeLessThan(html.indexOf("Fixed by a later run"));
  });

  it("lists each job's newest failure only, and none that was set aside", () => {
    const failed = { status: "failed", waits: null, exitCode: 1 } as const;
    const tasks = [
      task({ ...failed, id: 10, step: "twice", finishedAt: "2026-10-26T10:00:00", failure: { state: "open", by: 11 } }),
      task({ ...failed, id: 11, step: "twice", finishedAt: "2026-10-26T11:00:00", failure: { state: "open", by: null } }),
      task({ ...failed, id: 20, step: "aside", finishedAt: "2026-10-26T10:00:00", failure: { state: "dismissed", by: 21 } }),
      task({ ...failed, id: 21, step: "aside", finishedAt: "2026-10-26T11:00:00", failure: { state: "dismissed", by: null } }),
    ].map((t) => ({ ...t, name: `${t.study}/${t.step}` }));
    expect(plan(queue(tasks), undefined, NOW).attention.map((t) => t.id)).toEqual([11]);
  });

  it("says when a failure happened, date and time, on its card and its row", () => {
    const t = task({ id: 4, step: "study", status: "failed", finishedAt: "2026-10-27T09:05:30", waits: null, exitCode: 1 });
    expect(render(queue([t]))).toContain("failed Oct 27 09:05 ET");
    const item = queueItems(queue([t]), NOW)[0] as Extract<QueueItem, { kind: "task" }>;
    expect(taskRow(item, undefined, NOW, () => undefined).meta).toContain("failed Oct 27 09:05 ET");
    // A row still waiting has not ended, so it says nothing of the kind.
    const next = queueItems(queue([task({ id: 5 })]), NOW)[0] as Extract<QueueItem, { kind: "task" }>;
    expect(taskRow(next, undefined, NOW, () => undefined).meta).not.toContain(" ET");
  });

  it("puts a verdict that changed under its own heading, however old, until it is decided", () => {
    const asked = (id: number, state: "open" | "dismissed") =>
      task({
        id,
        study: "reproduce",
        step: `item${String(id)}`,
        name: `reproduce/item${String(id)}`,
        status: "failed",
        finishedAt: "2026-10-01T10:00:00",
        waits: null,
        exitCode: 1,
        failure: { state, by: null },
        result: { log: "x.log", report: null, input: null, store: null, output: null, outputExists: null, decision: "a1 fail to pass" },
      });
    const p = plan(queue([asked(72, "open"), asked(43, "dismissed")]), undefined, NOW);
    expect(p.decisions.map((t) => t.id)).toEqual([72]);
    expect(p.attention).toEqual([]);
    const html = render(queue([asked(72, "open"), asked(43, "dismissed")]));
    expect(html).toContain("Needs your decision");
    expect(html).toContain(">needs your decision<");
    expect(html).toContain("a1 fail to pass");
    expect(html).not.toContain("Failed or stopped");
    expect(html).not.toContain("item43");
  });

  it("counts a failure fixed by any later finished run of its step, even one that failed again after", () => {
    const tasks = [
      task({ id: 10, step: "study", status: "failed", finishedAt: "2026-10-26T10:00:00", waits: null, exitCode: 1 }),
      task({ id: 12, step: "study", status: "done", finishedAt: "2026-10-26T12:00:00", waits: null }),
      task({ id: 13, step: "study", status: "failed", finishedAt: "2026-10-27T08:00:00", waits: null, exitCode: 1 }),
      task({ id: 20, step: "smoke", status: "failed", finishedAt: "2026-10-27T08:00:00", waits: null, exitCode: 1 }),
      task({ id: 21, step: "smoke", status: "cancelled", finishedAt: "2026-10-27T09:00:00", waits: null }),
    ];
    const p = plan(queue(tasks), undefined, NOW);
    // 10 stays fixed by 12; 13 is new trouble; 20's only re-run was cancelled.
    expect(p.resolved.map((t) => t.id)).toEqual([10]);
    expect(p.attention.map((t) => t.id)).toEqual([20, 13]); // same finish: newest id first
    expect(p.rerunOf.get(10)?.id).toBe(12);
    const html = render(queue(tasks));
    expect(html).toContain("re-run #21 cancelled");
    expect(html).not.toContain("cancelled too");
  });

  it("shows a queued row's wait reason as the orchestrator gives it, and a ready one as ready", () => {
    const html = render(queue([task({ id: 2 }), task({ id: 1, step: "plan", waits: "ready" })]));
    expect(html).toContain("the ThetaData session is held by another process");
    // The first ready row starts next; a ready row behind it says it is in line.
    expect(html).toContain("ready: starts next");
    const two = render(queue([task({ id: 1, step: "a", waits: "ready" }), task({ id: 2, step: "b", waits: "ready" })]));
    expect(two).toContain("ready: starts next");
    expect(two).toContain("ready, in line behind the rows above");
    expect(html).toContain("· ThetaData");
  });

  it("shows a run started by hand under Now with its meter, and a finished one under Recent", () => {
    const html = render(
      queue(
        [],
        [
          byHand({ origin: "hand" }),
          byHand({ file: "x-1", job: "meic-replay-check", state: "done", fraction: 1, line: "sessions 4/4 days" }),
        ],
      ),
    );
    expect(html).toContain("backtest-run-meic");
    expect(html).toContain("Started by hand");
    expect(html).toContain("30.0% · sessions 3/10 days");
    expect(html.indexOf("backtest-run-meic")).toBeLessThan(html.indexOf("meic-replay-check"));
  });

  it("names a scheduled run by its job, never as started by hand (2026-12-02: the nightly fetch read so)", () => {
    const nightly = byHand({
      file: "backtest-fetch-sessions-11288",
      job: "backtest-fetch-sessions",
      origin: "scheduled",
      scheduledJob: "backtest-fetch",
    });
    const html = render(queue([], [nightly]));
    expect(html).toContain("Scheduled · backtest-fetch");
    expect(html).not.toContain("Started by hand");
    expect(originLabel(byHand({}))).toBe("Outside the queue"); // a file from before the field
  });

  it("says when the queue is empty", () => {
    expect(render(queue([]))).toContain("The queue is empty.");
    expect(render(queue([], [byHand({})]))).not.toContain("The queue is empty.");
  });
});

describe("the research queue tab: rows", () => {
  it("opens to the fields that do not fit: arguments, timings, exit code, result fields", () => {
    const failed = task({
      status: "failed",
      exitCode: 1,
      runs: 2,
      startedAt: "2026-10-27T09:00:00",
      finishedAt: "2026-10-27T09:30:00",
      result: {
        log: "C:\\logs\\3.log",
        report: { complete: 40, refused: 1 },
        input: "C:\\r\\requests.json",
        store: null,
        output: null,
        outputExists: null,
      },
    });
    const html = renderToString(<TaskDetail t={failed} withLog={false} />).replace(/<!-- -->/g, "");
    expect(html).toContain('<span class="pnl-neg">1</span>');
    expect(html).toContain("C:\\r\\requests.json");
    expect(html).toContain("<dt>refused</dt><dd>1</dd>");
    expect(html).toContain("Oct 27 09:00 · Oct 27 09:30");
  });

  it("points a finished fetch at its counts, its input and its log, each by name, in the row", () => {
    const done = task({
      status: "done",
      waits: null,
      finishedAt: "2026-10-27T10:00:00",
      result: {
        log: "C:\\logs\\1.log",
        report: { complete: 40, refused: 1, stopped: false },
        input: "C:\\r\\requests.json",
        store: "x",
        output: null,
        outputExists: null,
      },
    });
    expect(resultLine(done)).toBe("40 complete, 1 refused · from requests.json · 1.log");
    // The collapsed row shows names, never paths (a failed row is the finished one this tab shows).
    const html = render(queue([{ ...done, status: "failed" }]));
    expect(html).toContain("1.log");
    expect(html).not.toContain("Users");
  });

  it("points a script at its declared conclusion, marked when it is missing", () => {
    const pending = task({ kind: "script", step: "study", output: "C:\\out\\item17-report.md", needs: "" });
    expect(resultLine(pending)).toBe("will write item17-report.md");
    const missing = task({
      kind: "script",
      step: "study",
      status: "failed",
      finishedAt: "2026-10-27T10:00:00",
      output: "C:\\out\\item17-report.md",
      result: { log: "C:\\logs\\4.log", report: null, input: null, store: null, output: "C:\\out\\item17-report.md", outputExists: false },
    });
    expect(resultLine(missing)).toBe("item17-report.md (missing) · 4.log");
    expect(render(queue([missing]))).toMatch(/pnl-neg[^>]*>item17-report\.md \(missing\)/);
    // The lightbox's result tab names the output, marked missing, and the log by name.
    const item = queueItems(queue([missing]), NOW)[0]!;
    const box = wrap(
      <QueueDialogBody
        item={item}
        tab="result"
        onTab={() => undefined}
        nowMs={NOW}
        position="1 of 1"
        onPrev={() => undefined}
        onNext={() => undefined}
        onClose={() => undefined}
      />,
    );
    expect(box).toContain("item17-report.md (missing)");
    expect(box).toContain("4.log");
    expect(box).not.toContain("C:\\out");
  });
});

function board(rows: Array<Partial<StudyRow> & { study: string; title: string }>): StudyIndex {
  return indexStudies({
    rows: rows.map((r, i) => ({
      id: i + 1,
      status: "failed",
      legacy: false,
      pointer: null,
      outcome: null,
      measure: null,
      expected: null,
      sample: null,
      rule: null,
      mechanism: null,
      rivals: [],
      group: "finished",
      results: [],
      queueActive: false,
      tasks: [],
      lastActivity: null,
      ...r,
    })),
    unregistered: [],
  });
}

describe("the research queue tab: naming a study", () => {
  const done = (over: Partial<ResearchTask>) => task({ status: "queued", waits: "ready", needs: "", ...over });

  it("leads with the register title, split at its colon, and keeps the slug as a tag", () => {
    expect(splitTitle("The wing width of MEIC's live rule: 15, 20, 25 and 30 against 10")).toEqual([
      "The wing width of MEIC's live rule",
      "15, 20, 25 and 30 against 10",
    ]);
    expect(splitTitle("No colon here")).toEqual(["No colon here", null]);
    const studies = board([{ study: "item43", title: "The wing width of MEIC's live rule: 15, 20, 25 and 30 against 10" }]);
    const html = render(queue([done({ study: "item43", step: "study-design" })]), studies);
    expect(html).toContain("The wing width of MEIC&#x27;s live rule");
    expect(html).not.toContain("15, 20, 25 and 30 against 10");
    expect(html).toContain('class="study-tile-slug">item43<');
    // The lightbox names it in full, the slug as a tag.
    const item = queueItems(queue([done({ study: "item43", step: "study-design" })]), NOW)[0]!;
    const box = wrap(
      <QueueDialogBody
        item={item}
        tab="overview"
        onTab={() => undefined}
        studies={studies}
        nowMs={NOW}
        position="1 of 1"
        onPrev={() => undefined}
        onNext={() => undefined}
        onClose={() => undefined}
      />,
    );
    expect(box).toContain("<strong>The wing width of MEIC&#x27;s live rule</strong>");
    expect(box).toContain('class="chip muted queue-slug">item43<');
  });

  it("names a study the register lacks by its slug, and says so", () => {
    const html = render(queue([done({ study: "gate-oracle", step: "pm-200-design" })]), board([]));
    expect(html).toContain("gate-oracle");
    expect(html).toContain("not in the register");
    // Before the board loads there is no index, and nothing is said about the register.
    expect(render(queue([done({ study: "gate-oracle", step: "pm-200-design" })]))).not.toContain("not in the register");
  });
});

describe("the research queue tab: helpers", () => {
  it("says how long ago, from ET stamps", () => {
    expect(ago(etMs("2026-10-27T11:48:00"), NOW)).toBe("12 min ago");
    expect(ago(etMs("2026-10-27T09:00:00"), NOW)).toBe("3 h ago");
    expect(ago(etMs("2026-10-20T12:00:00"), NOW)).toBe("7 d ago");
    expect(ago(null, NOW)).toBe("—");
  });

  it("words a meter's time left, and lists each argument with a file by its name", () => {
    expect(etaText(3900)).toBe("about 1 h 5 min left");
    expect(etaText(600)).toBe("about 10 min left");
    expect(etaText(20)).toBe("under a minute left");
    expect(etaText(null)).toBeNull();
    // a job counted in steps: the estimate is the running step's (2026-11-18: the full set read 6 h for 48 min)
    expect(etaText(2880, 1)).toBe("about 48 min left in this step, then 1 more step");
    expect(etaText(2880, 2)).toBe("about 48 min left in this step, then 2 more steps");
    expect(etaText(20, 0)).toBe("under a minute left in this step");
    expect(paceText(byHand({ etaSeconds: 2880, stepsAfter: 1 }))).toBe("57.2 s/session · about 48 min left in this step, then 1 more step");
    // the rate sits beside the time left (2026-11-06: the card showed only the time left)
    expect(rateText({ phase: "sessions", secondsEach: 57.24 })).toBe("57.2 s/session");
    expect(rateText({ phase: "symbol-days", secondsEach: 0.25 })).toBe("4.0 symbol-days/s");
    // an -ies unit's singular is -y (it read "s/studie" on the reproduce run's card)
    expect(rateText({ phase: "studies", secondsEach: 115.9 })).toBe("115.9 s/study");
    expect(rateText({ phase: "entries", secondsEach: 2 })).toBe("2.0 s/entry");
    expect(rateText(null)).toBeNull();
    expect(paceText(byHand({ etaSeconds: 3900 }))).toBe("57.2 s/session · about 1 h 5 min left");
    expect(paceText(byHand({ rate: null, etaSeconds: null }))).toBe("");
    expect(argRows({ requests: "C:\\a\\b\\requests.json", workers: 3, args: ["--item", "C:\\x\\y.json"] })).toEqual([
      ["requests", "requests.json"],
      ["workers", "3"],
      ["args", "--item y.json"],
    ]);
  });

  it("opens a card from the URL, and steps through every card in layout order", () => {
    const q = queue(
      [task({ id: 9, status: "running", startedAt: "2026-10-27T11:00:00", waits: null }), task({ id: 4, waits: "ready" })],
      [byHand({})],
    );
    expect(queueItems(q, NOW).map((i) => i.key)).toEqual(["9", "hand:backtest-run-meic-77", "4"]);
  });

  it("shows a file argument by its name, never its full path", () => {
    expect(argsLine({ requests: "C:\\a\\b\\requests.json", workers: 3 })).toBe("requests requests.json · workers 3");
    expect(argsLine({ path: "scripts/study.py", args: ["--item", "17"] })).toBe("path study.py · args --item 17");
  });

  it("polls every 2 s while anything runs, 5 s while rows wait, 30 s otherwise", () => {
    const ok = (q: ResearchQueue) => ({ ok: true as const, data: q, error: null });
    expect(queuePollMs(ok(queue([task({ status: "running", waits: null }), task({ id: 2 })])))).toBe(2_000);
    expect(queuePollMs(ok(queue([], [byHand({})])))).toBe(2_000);
    expect(queuePollMs(ok(queue([task({})], [byHand({ state: "done" })])))).toBe(5_000);
    expect(queuePollMs(ok(queue([task({ status: "done" })])))).toBe(30_000);
    expect(queuePollMs(undefined)).toBe(30_000);
    expect(queuePollMs({ ok: false, data: null, error: "down" })).toBe(30_000);
  });

  it("formats ET stamps without a timezone shift", () => {
    expect(stamp("2026-10-26T18:30:05")).toBe("Oct 26 18:30");
    expect(stamp(null)).toBe("—");
  });
});
