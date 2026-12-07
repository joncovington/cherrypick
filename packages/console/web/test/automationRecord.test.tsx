import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type {
  AutomationsLine,
  AutomationsOpenMark,
  AutomationsPerformance,
  GroupsEditMember,
  GroupsEditView,
  ModulePerformanceResult,
} from "@console/shared";
import { AutomationRecordPage, DrawdownCard, findAutomation } from "../src/pages/Automations/AutomationRecord";
import { AutomationsGroupsPage } from "../src/pages/Automations/AutomationsGroups";
import { automationHref } from "../src/pages/Automations/automationsModels";
import { railSlide } from "../src/components/shell/Shell";

const m = (name: string, over: Partial<GroupsEditMember> = {}): GroupsEditMember => ({
  name,
  enabled: true,
  start: null,
  state: "off_group",
  from: null,
  verdict: "no_verdict",
  symbol: "SPX",
  shipped: true,
  forward: false,
  ...over,
});

const VIEW: GroupsEditView = {
  today: "2026-11-20",
  next_session: "2026-11-23",
  counts: { on: 0, waiting: 0, off_group: 1, off_own: 1 },
  groups: [{ name: "default", enabled: false, members: [m("iron-condor-1345", { verdict: "passed" })] }],
  ungrouped: [m("par-a1-fly-1000", { enabled: false, state: "off_own", verdict: null })],
};

const line = (over: Partial<AutomationsLine>): AutomationsLine => ({
  trades: 0,
  net: 0,
  gross: 0,
  fees: 0,
  settlement: 0,
  slippage: 0,
  netStress: 0,
  netMid: 0,
  wins: 0,
  mean: null,
  worst: null,
  drawdown: 0,
  curve: [],
  ...over,
});

function client(
  view: GroupsEditView = VIEW,
  arms: Record<string, AutomationsLine> = {},
  open: Record<string, AutomationsOpenMark> = {},
): QueryClient {
  const c = new QueryClient();
  c.setQueryData(["automations-groups-edit"], view);
  const perf: AutomationsPerformance = { dbPresent: true, arms, open, combined: line({}) };
  c.setQueryData(["automations-performance"], perf);
  return c;
}

const html = (el: React.ReactElement, c: QueryClient, url = "/") =>
  renderToString(
    <QueryClientProvider client={c}>
      <MemoryRouter initialEntries={[url]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");

describe("one automation's page", () => {
  it("has its own address, the name escaped", () => {
    expect(automationHref("iron-condor-1345")).toBe("/automations/automation/iron-condor-1345");
    expect(automationHref("a b/c")).toBe("/automations/automation/a%20b%2Fc");
  });

  it("finds the automation and its group, or none", () => {
    expect(findAutomation(VIEW, "iron-condor-1345")).toMatchObject({ group: "default", m: { verdict: "passed" } });
    expect(findAutomation(VIEW, "par-a1-fly-1000")).toMatchObject({ group: null });
    expect(findAutomation(VIEW, "nope")).toBeUndefined();
  });

  it("reads the rule, the record and the decisions, in that order, and changes nothing", () => {
    const out = html(
      <AutomationRecordPage name="iron-condor-1345" />,
      client(VIEW, { "iron-condor-1345": line({ trades: 9, wins: 7, net: 128, drawdown: 388 }) }),
    );
    expect(out).toContain(
      '<a href="/automations/groups">groups</a> / <a href="/automations/groups?group=default">default</a> / <b>iron-condor-1345</b>',
    );
    const rule = out.indexOf('id="automation-rule"');
    const record = out.indexOf('id="automation-record"');
    const decisions = out.indexOf('id="automation-decisions"');
    expect(rule).toBeGreaterThan(-1);
    expect(out.indexOf('id="automation-working"')).toBeGreaterThan(rule);
    expect(record).toBeGreaterThan(out.indexOf('id="automation-working"'));
    const entries = out.indexOf('id="automation-entries"');
    expect(entries).toBeGreaterThan(record);
    const ahead = out.indexOf('id="automation-ahead"');
    expect(ahead).toBeGreaterThan(entries);
    expect(decisions).toBeGreaterThan(ahead);
    expect(out).toContain('href="#automation-ahead"');
    expect(out).toContain('href="#automation-record"');
    expect(out).toContain('href="#automation-entries"');
    // Its analysis is on the page, after what it did, with a jump to it; the old tab's link is gone.
    expect(out).toContain('href="#automation-analysis"');
    expect(out.indexOf('id="automation-analysis"')).toBeGreaterThan(record);
    expect(out).not.toContain("/automations/analysis");
    expect(out).toContain("off · its group");
    expect(out).toContain('href="/automations/groups?group=default&amp;automation=iron-condor-1345"');
    expect(out).toContain('href="/automations/builder?automation=iron-condor-1345"');
    expect(out).toContain("$128.00");
    expect(out).toContain("7 with a net above zero");
    expect(out).not.toContain("<input");
    expect(out).not.toContain("<select");
  });

  it("names an automation in no group, and its switches drill-in", () => {
    const out = html(<AutomationRecordPage name="par-a1-fly-1000" />, client());
    expect(out).toContain(">in no group</a>");
    expect(out).toContain("none: it answers to its own switch alone");
    expect(out).toContain('href="/automations/groups?group=_none&amp;automation=par-a1-fly-1000"');
    expect(out).toContain("none closed yet");
  });

  it("keeps only its own decisions", () => {
    const c = client();
    c.setQueryData(["decisions", "automations", "paper"], {
      mode: "paper",
      tradeDate: "2026-11-20",
      rows: [
        { arm: "iron-condor-1345", symbol: "SPX", reason: "vix_max", accepted: false, occurrences: 4, detail: null },
        { arm: "par-a1-fly-1000", symbol: "SPX", reason: "entered", accepted: true, occurrences: 1, detail: null },
      ],
    });
    const out = html(<AutomationRecordPage name="iron-condor-1345" />, c);
    const decisions = out.slice(out.indexOf('id="automation-decisions"'));
    expect(decisions).toContain("vix_max");
    expect(decisions).not.toContain("par-a1-fly-1000");
  });

  it("says where it stands under the path back, and draws its drawdown by session in its record", () => {
    const c = client(VIEW, { "iron-condor-1345": line({ trades: 9, net: 128 }) });
    c.setQueryData(["performance", "automations", "current", "paper"], {
      groups: [
        {
          tag: "iron-condor-1345",
          reading: {},
          sessionNets: [],
          tradeNets: [],
          standing: { kind: "retired", since: "2026-11-21" },
          underwater: {
            series: [
              ["2026-11-19", 0],
              ["2026-11-20", -42.5],
            ],
            current: -42.5,
            max: -42.5,
            typical: -42.5,
            recovery_days: null,
            episodes: 1,
            closed: 0,
          },
        },
      ],
    } as unknown as ModulePerformanceResult);
    const out = html(<AutomationRecordPage name="iron-condor-1345" />, c);
    const standing = out.indexOf("retired 2026-11-21");
    expect(standing).toBeGreaterThan(out.indexOf("<b>iron-condor-1345</b>"));
    expect(standing).toBeLessThan(out.indexOf('id="automation-rule"'));
    const record = out.slice(out.indexOf('id="automation-record"'), out.indexOf('id="automation-entries"'));
    expect(record).toContain("drawdown by session");
    expect(record).toContain("days to a new high");
    expect(record).toContain("-$42.50");
  });

  it("passes where the automation's net stops to the drawdown on its page (#1858)", () => {
    const c = client(VIEW, { "iron-condor-1345": line({ trades: 9, net: 128 }) });
    c.setQueryData(["performance", "automations", "current", "paper"], {
      groups: [
        {
          tag: "iron-condor-1345",
          reading: {},
          sessionNets: [],
          tradeNets: [],
          firstUnscored: { session: "2026-11-20", records: 2 },
          underwater: {
            series: [
              ["2026-11-19", -5],
              ["2026-11-20", -42.5],
            ],
            current: -42.5,
            max: -42.5,
            typical: -42.5,
            recovery_days: null,
            episodes: 1,
            closed: 0,
          },
        },
      ],
    } as unknown as ModulePerformanceResult);
    const out = html(<AutomationRecordPage name="iron-condor-1345" />, c);
    expect(out).toContain("n/r from 2026-11-20: net not recorded on 2 trades; the drawdown chart stops before that session");
  });

  it("says where it stands with no drawdown card while the automation has no session", () => {
    const c = client();
    c.setQueryData(["performance", "automations", "current", "paper"], {
      groups: [
        { tag: "iron-condor-1345", reading: {}, sessionNets: [], tradeNets: [], standing: { kind: "retired", since: "2026-11-21" } },
      ],
    } as unknown as ModulePerformanceResult);
    const out = html(<AutomationRecordPage name="iron-condor-1345" />, c);
    expect(out).toContain("retired 2026-11-21");
    expect(out).not.toContain("drawdown by session");
  });

  it("draws no drawdown card and no standing before the performance read has the automation", () => {
    const out = html(<AutomationRecordPage name="iron-condor-1345" />, client());
    expect(out).not.toContain("drawdown by session");
    expect(out).not.toContain('class="arm-standing"');
    expect(
      html(
        <DrawdownCard
          u={{ series: [], current: 0, max: 0, typical: 0, recovery_days: null, episodes: 0, closed: 0 }}
          firstUnscored={undefined}
        />,
        client(),
      ),
    ).toBe("");
  });

  it("passes where the automation's net stops being recorded to its drawdown (#1858)", () => {
    const u = {
      series: [
        ["2026-11-16", -5],
        ["2026-11-17", -12],
      ] as [string, number][],
      current: -12,
      max: -12,
      typical: -12,
      recovery_days: null,
      episodes: 1,
      closed: 0,
    };
    const out = html(<DrawdownCard u={u} firstUnscored={{ session: "2026-11-17", records: 1 }} />, client());
    expect(out).toContain("n/r from 2026-11-17: net not recorded on 1 trade; the drawdown chart stops before that session");
  });

  it("says so when no automation has the name", () => {
    const out = html(<AutomationRecordPage name="gone" />, client());
    expect(out).toContain("No automation named gone.");
  });

  it("is what the Groups tab shows at /automations/automation/<name>", () => {
    const out = html(
      <Routes>
        <Route path="automations/automation/:name" element={<AutomationsGroupsPage />} />
      </Routes>,
      client(),
      "/automations/automation/iron-condor-1345",
    );
    expect(out).toContain('id="automation-rule"');
    expect(out).not.toContain("changes staged");
  });

  it("reads what a group holds at its mark where nothing has closed, never a green $0 (#1742)", () => {
    const held = { "iron-condor-1345": { positions: 2, marked: -1107.5 } };
    const arms = { "iron-condor-1345": line({}) };
    const page = (url: string) =>
      html(
        <Routes>
          <Route path="automations/groups" element={<AutomationsGroupsPage />} />
        </Routes>,
        client(VIEW, arms, held),
        url,
      );
    expect(page("/automations/groups")).toContain("open -$1,107.50 marked");
    expect(page("/automations/groups?group=default")).toContain("open -$1,107.50 marked");
    expect(page("/automations/groups")).not.toContain("$0.00");
    const unmarked = html(
      <Routes>
        <Route path="automations/groups" element={<AutomationsGroupsPage />} />
      </Routes>,
      client(VIEW, arms, { "iron-condor-1345": { positions: 1, marked: null } }),
      "/automations/groups",
    );
    expect(unmarked).toContain("open · 1 not marked yet");
  });

  it("keeps a group's closed net where a member has closed a trade, and reads the held mark only where none has (#1742)", () => {
    const view: GroupsEditView = {
      ...VIEW,
      groups: [{ name: "default", enabled: false, members: [m("closed-one"), m("held-one")] }],
      ungrouped: [],
    };
    const arms = { "closed-one": line({ trades: 2, net: 50 }), "held-one": line({}) };
    const open = { "closed-one": { positions: 1, marked: 7.25 }, "held-one": { positions: 1, marked: -3 } };
    const page = (url: string) =>
      html(
        <Routes>
          <Route path="automations/groups" element={<AutomationsGroupsPage />} />
        </Routes>,
        client(view, arms, open),
        url,
      );
    const index = page("/automations/groups");
    expect(index).toContain("$50.00"); // the group's net: the one member that closed
    expect(index).not.toContain("open $7.25 marked");
    const members = page("/automations/groups?group=default");
    expect(members).toContain("$50.00");
    expect(members).toContain("open -$3.00 marked");
    expect(members).not.toContain("open $7.25 marked");
  });

  it("marks the groups tab on the rail", () => {
    expect(railSlide("automations", "automation")).toBe("groups");
    expect(railSlide("automations", "history")).toBe("history");
    expect(railSlide("meic", "automation")).toBe("automation");
  });
});
