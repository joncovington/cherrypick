import { afterEach, beforeEach, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import type { MeicReport, MeicReportTrend, MeicSplit, MeicSplitKey } from "@console/shared";
import { loadConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { readMeicRecord, readMeicRecordMarket } from "../src/readers/meicRecord.js";
import {
  MIN_CONDORS,
  STUDIED,
  VIX_BANDS,
  readMeicReport,
  readMeicReportRules,
  readMeicReportStudies,
  readMeicReportTrend,
} from "../src/readers/meicReport.js";
import { resetExcursionsCache, setExcursionsCaller } from "../src/services/excursionsBridge.js";
import { resetMetricsCache, setMetricsCaller } from "../src/services/metricsBridge.js";
import { resetStudiesCache, setStudiesCaller } from "../src/services/studiesBridge.js";

/** The report tab's read: every card obeys every filter, its parts add up, and what each group means. */

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "meic-ledger-schema.sql"), "utf-8");
/** Fourteen weekdays from Monday, Nov 2. */
const DAYS = Array.from({ length: 14 }, (_, i) => `2026-11-${String(2 + i + 2 * Math.floor(i / 5)).padStart(2, "0")}`);

interface Trade {
  id: string;
  arm: string;
  symbol: string;
  era: string;
  day: string;
  pnl: number;
  fees: number | null;
  credit: number | null;
  at: string | null;
  gamma: number | null;
  iv: number | null;
  put: number | null;
  call: number | null;
  width: number;
  reason: string;
  settle: number;
}
const trade = (over: Partial<Trade> & Pick<Trade, "id">): Trade => ({
  arm: "mine",
  symbol: "SPX",
  era: "advisor",
  day: DAYS[0]!,
  pnl: 104,
  fees: 4,
  credit: 1.2,
  at: "11:30",
  gamma: 1,
  iv: 0.4,
  put: -0.12,
  call: 0.11,
  width: 10,
  reason: "expired",
  settle: 0,
  ...over,
});

function ledger(file: string, trades: Trade[], breaks: Array<[date: string, scope: string, kind: string]>): void {
  const db = new Database(file);
  db.exec(SCHEMA);
  const put = db.prepare(
    `INSERT INTO ic_trades (ic_order_id, trade_date, arm, live_arm, symbol, era, status, exit_reason, pnl, fees, net_credit, quantity,
       dollar_multiplier, wing_width, entry_time, gex_positive_at_entry, iv_pct_at_entry, put_delta_at_entry, call_delta_at_entry,
       put_settle_value, created_at, updated_at)
     VALUES (@id, @day, @tag, @arm, @symbol, @era, 'closed', @reason, @pnl, @fees, @credit, 1, 100, @width, @entry, @gamma, @iv, @put, @call,
       @settle, @day, @day)`,
  );
  // The live ledger tags every row with the account and keeps the arm in a column of its own.
  const live = path.basename(file) === "meic_trades.db";
  db.exec("BEGIN");
  for (const t of trades) put.run({ ...t, tag: live ? "live" : t.arm, entry: t.at === null ? null : `${t.day} ${t.at}:00-05:00` });
  db.exec("COMMIT");
  const add = db.prepare("INSERT INTO measurement_breaks (break_date, scope, kind, reason, created_at) VALUES (?, ?, ?, 'why', ?)");
  for (const [date, scope, kind] of breaks) add.run(date, scope, kind, date);
  db.close();
}

/** Made-up closes: the Friday before the first session, then every session's own but the last. */
const VIX: Array<[string, number]> = [
  ["2026-10-30", 17],
  ...DAYS.slice(0, -1).map((d, i): [string, number] => [d, [18, 18.01, 26, 36][i % 4]!]),
];

interface Home {
  paper?: Trade[];
  live?: Trade[];
  breaks?: Array<[string, string, string]>;
  off?: string[];
  vix?: Array<[string, number]> | null;
  report?: unknown;
}
function home(o: Home) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "console-meic-report-"));
  if (o.paper) ledger(path.join(dir, "paper_trades.db"), o.paper, o.breaks ?? []);
  if (o.live) ledger(path.join(dir, "meic_trades.db"), o.live, []);
  const risk = path.join(dir, "risk.json");
  const arms = ["mine", "other", "control", ...(o.off ?? [])];
  fs.writeFileSync(risk, JSON.stringify({ profiles: Object.fromEntries(arms.map((a) => [a, { enabled: !(o.off ?? []).includes(a) }])) }));
  if (o.vix !== null) {
    const at = path.join(dir, "data", "market-files", "cboe");
    fs.mkdirSync(at, { recursive: true });
    const line = ([d, v]: [string, number]) => `${d.slice(5, 7)}/${d.slice(8)}/${d.slice(0, 4)},1,2,3,${String(v)}`;
    fs.writeFileSync(path.join(at, "VIX.csv"), `DATE,OPEN,HIGH,LOW,CLOSE\n${(o.vix ?? VIX).map(line).join("\n")}\n`);
  }
  if (o.report !== undefined) fs.writeFileSync(path.join(dir, "trade_report-paper.json"), JSON.stringify(o.report));
  const config = loadConfig();
  return { ...config, paths: { ...config.paths, cherrypick: dir, meicDir: dir, meicRiskConfig: risk } } as ReturnType<typeof loadConfig>;
}

/** Four condors a session of one kind, their readings and nets moved by `seed`, so no two kinds read alike. */
const run = (kind: string, seed: number, over: Partial<Trade>) =>
  DAYS.flatMap((day, i) =>
    [0, 1, 2, 3].map((k) => {
      const m = i * 4 + k + seed;
      const lost = m % 3 === 0;
      return trade({
        id: `${kind}-${String(i)}-${String(k)}`,
        day,
        pnl: lost ? -200 - seed * 10 - m * 3 : 60 + seed * 3 + m,
        credit: 1 + (m % 7) / 10,
        at: `${String(10 + (m % 5))}:15`,
        gamma: m % 4 < 2 ? 1 : 0,
        iv: (m % 10) / 10,
        put: -(0.08 + (m % 9) / 100),
        width: m % 5 < 2 ? 5 : 10,
        reason: lost && m % 2 === 0 ? "stop" : "expired",
        settle: lost ? 3 : 0,
        ...over,
      });
    }),
  );
const MINE = run("mine", 1, {});
const OTHERS = {
  arm: run("arm", 2, { arm: "other" }),
  symbol: run("symbol", 5, { symbol: "XSP" }),
  era: run("era", 4, { era: "sample" }),
};
const LIVE = run("live", 7, {});
const all = { symbol: null, profile: null, era: "ALL" };

beforeEach(() => {
  resetExcursionsCache();
  resetMetricsCache();
  resetStudiesCache();
  setExcursionsCaller(() => ({ ok: false, data: null, error: "not asked" }));
  setMetricsCaller(() => ({
    ok: true,
    error: null,
    metrics: {
      schema: "meic_ic",
      n_records: 0,
      groups: {},
      money: null,
      regime: { ok: true, labels: Object.fromEntries(DAYS.slice(1).map((d, i) => [d, i % 3 === 0 ? "uptrend" : "downtrend"])) },
    },
  }));
});
afterEach(() => {
  closePooledDbs();
  setExcursionsCaller();
  setMetricsCaller();
  setStudiesCaller();
});

type Both = { report: MeicReport; trend: MeicReportTrend };
async function both(config: ReturnType<typeof loadConfig>, mode: "paper" | "live", scope: Record<string, string | null>): Promise<Both> {
  const s = scope as typeof all;
  return { report: await readMeicReport(config, mode, s), trend: await readMeicReportTrend(config, mode, s) };
}
const splitOf = (b: Both, key: MeicSplitKey): MeicSplit => [...b.report.splits, b.trend.split].find((s) => s.key === key)!;
const KEYS: MeicSplitKey[] = ["entry", "vix", "gamma", "trend", "iv", "delta", "width", "ending"];

/** What each card draws. */
const CARDS: Record<string, (b: Both) => unknown> = {
  "worst to best: the net": ({ report: { own } }) => [own.net, own.condors, own.perCondor, own.range],
  "worst to best: the chart": (b) => b.report.own.sorted!.curve,
  "worst to best: the worst tenth": (b) => b.report.own.sorted!.worst,
  "worst to best: the sums": ({ report: { own } }) => [own.sorted!.won, own.sorted!.lost, own.sorted!.topThree, own.sorted!.capped],
  "the largest losses": (b) => b.report.own.sorted!.largest.map((l) => [l.net, l.timesCredit]),
  ...Object.fromEntries(KEYS.map((k) => [`groups by ${k}`, (b: Both) => splitOf(b, k).groups])),
};

describe("every card obeys every filter", () => {
  const FILTERS = {
    arm: { extra: OTHERS.arm, scope: { ...all, profile: "mine" } },
    symbol: { extra: OTHERS.symbol, scope: { ...all, symbol: "SPX" } },
    era: { extra: OTHERS.era, scope: { ...all, era: "advisor" } },
  };
  for (const [filter, { extra, scope }] of Object.entries(FILTERS)) {
    it(`${filter}: reads the ${filter} picked as if the rest were not in the ledger`, async () => {
      const picked = await both(home({ paper: [...MINE, ...extra] }), "paper", scope);
      const mixed = await both(home({ paper: [...MINE, ...extra] }), "paper", all);
      const alone = await both(home({ paper: MINE }), "paper", all);
      expect([alone.report.own.condors, mixed.report.own.condors]).toEqual([56, 112]);
      for (const [card, of] of Object.entries(CARDS)) {
        expect([card, of(picked)]).toEqual([card, of(alone)]);
        expect([card, of(picked)]).not.toEqual([card, of(mixed)]);
      }
    });
  }
  it("ledger: reads live alone, and only the arm picked there", async () => {
    const config = home({ paper: MINE, live: [...LIVE, ...OTHERS.arm] });
    const scope = { ...all, profile: "mine" };
    const [live, paper] = [await both(config, "live", scope), await both(config, "paper", scope)];
    const alone = await both(home({ live: LIVE }), "live", scope);
    for (const [card, of] of Object.entries(CARDS)) {
      expect([card, of(live)]).toEqual([card, of(alone)]);
      expect([card, of(live)]).not.toEqual([card, of(paper)]);
    }
    expect(live.report.arms.map((a) => a.arm)).toEqual(["mine"]);
  });
  it("the arm rows obey the symbol and the era, and never the arm", async () => {
    const config = home({ paper: [...MINE, ...OTHERS.arm, ...OTHERS.symbol, ...OTHERS.era] });
    const rows = async (scope: Record<string, string | null>) =>
      (await readMeicReport(config, "paper", scope as typeof all)).arms.map((a) => [a.arm, a.condors]);
    const every = [
      ["mine", 168],
      ["other", 56],
    ];
    expect(await rows(all)).toEqual(every);
    expect(await rows({ ...all, profile: "other" })).toEqual(every);
    expect(await rows({ ...all, symbol: "XSP" })).toEqual([["mine", 56]]);
    expect(await rows({ ...all, era: "sample" })).toEqual([["mine", 56]]);
  });
});

describe("the parts", () => {
  const paper = [...MINE, ...OTHERS.arm, ...run("control", 6, { arm: "control" }), ...run("past", 8, { arm: "advised:past" })];
  it("agree with the performance tab, scope by scope", async () => {
    const config = home({ paper });
    for (const profile of [null, "mine", "control", "advised:past"]) {
      const b = await both(config, "paper", { ...all, profile });
      const { own } = await readMeicRecord(config, "paper", { ...all, profile });
      const market = await readMeicRecordMarket(config, "paper", { ...all, profile });
      expect([b.report.own.net, b.report.own.condors, b.report.own.sessions, b.report.own.range]).toEqual([
        own.net,
        own.condors,
        own.sessions,
        own.range,
      ]);
      expect([b.report.own.sorted!.won.condors, b.report.own.sorted!.lost.condors]).toEqual([own.outcomes!.wins, own.outcomes!.losses]);
      expect(b.trend.split.groups.map(({ inWorst: _, ...c }) => c)).toEqual(market.trend.cuts);
    }
  });
  it("pool the arms that are not set apart", async () => {
    const r = await readMeicReport(home({ paper, off: ["other"] }), "paper", all);
    expect([r.pooled, r.own.condors]).toEqual([112, 112]);
    expect(Object.fromEntries(r.arms.map((a) => [a.arm, [a.group, a.retired]]))).toEqual({
      mine: [null, false],
      other: [null, true],
      control: ["control", false],
      "advised:past": ["advised", false],
    });
  });
  it("add up: every split to the net and the condors, and the worst tenth across it", async () => {
    const b = await both(home({ paper }), "paper", all);
    const { own } = b.report;
    const add = (vs: number[]) => vs.reduce((t, v) => t + v, 0);
    for (const key of KEYS) {
      const { groups } = splitOf(b, key);
      expect([key, add(groups.map((g) => g.condors))]).toEqual([key, own.condors]);
      expect(add(groups.map((g) => g.net!))).toBeCloseTo(own.net!, 1);
      expect([key, add(groups.map((g) => g.inWorst))]).toEqual([key, own.sorted!.worst.condors]);
    }
    expect(own.sorted!.won.net + own.sorted!.lost.net).toBeCloseTo(own.net!, 1);
  });
});

describe("worst to best", () => {
  // Nets of -300, -200, -100, 0 and fifteen of 100: the credit is $120 each.
  const nets = [-300, -200, -100, 0, ...Array.from({ length: 16 }, () => 100)];
  const paper = nets.map((net, i) => trade({ id: `t${String(i).padStart(2, "0")}`, pnl: net + 4, day: DAYS[i % 3]! }));
  it("sorts, sums and caps them", async () => {
    const { own, splits } = await readMeicReport(home({ paper }), "paper", all);
    const s = own.sorted!;
    // A condor that made nothing after its fees is not a win.
    expect([s.won, s.lost]).toEqual([
      { condors: 16, net: 1600 },
      { condors: 4, net: -600 },
    ]);
    expect(s.topThree).toBe(1);
    // -300 and -200 held to -120; -100 never reached it.
    expect(s.capped).toBe(1600 - 120 - 120 - 100);
    expect(s.worst).toEqual({ condors: 2, net: -500, share: 500 / 600, sessions: 2 });
    expect(s.curve.map(([, net]) => net)).toEqual(nets);
    expect(s.largest.map((l) => [l.net, l.timesCredit])).toEqual([
      [-300, 2.5],
      [-200, 200 / 120],
      [-100, 100 / 120],
      [0, -0],
    ]);
    // Too few to divide.
    expect(splits).toEqual([]);
  });
  it("counts at least one as the worst tenth, and no winner's money as a loss", async () => {
    const few = (await readMeicReport(home({ paper: paper.slice(0, 3) }), "paper", all)).own.sorted!;
    expect(few.worst.condors).toBe(1);
    // One loser in twenty: the second of the worst tenth is a winner.
    const rare = (
      await readMeicReport(home({ paper: [paper[0]!, ...paper.slice(4), ...MINE.filter((t) => t.pnl > 4).slice(0, 3)] }), "paper", all)
    ).own.sorted!;
    expect([rare.worst.condors, rare.worst.share]).toEqual([2, 1]);
    const won = (await readMeicReport(home({ paper: paper.slice(4) }), "paper", all)).own.sorted!;
    expect([won.worst.share, won.topThree, won.largest]).toEqual([null, null, []]);
  });
  it("lists eight losses and keeps the chart short, with both ends and the turn", async () => {
    const many = Array.from({ length: 900 }, (_, i) =>
      trade({ id: `m${String(i)}`, day: DAYS[i % 14]!, pnl: i < 303 ? i - 401 : i - 200 }),
    );
    const s = (await readMeicReport(home({ paper: many }), "paper", all)).own.sorted!;
    expect(s.largest).toHaveLength(8);
    expect(s.curve.length).toBeLessThan(250);
    const at = new Map(s.curve);
    expect([at.get(0), at.get(303), at.get(899)]).toEqual([-405, 99, 695]);
  });
  it("orders nothing while a condor has no fees, and says no cap without a credit", async () => {
    // Core's fee schedule prices an SPX condor, so a symbol it cannot price stands in for a fee never recorded.
    const none = await readMeicReport(home({ paper: [...MINE, trade({ id: "x", symbol: "ZZZ", fees: null })] }), "paper", all);
    expect([none.own.net, none.own.sorted]).toEqual([null, null]);
    expect(none.splits[0]!.groups.every((g) => g.inWorst === 0)).toBe(true);
    const bare = await readMeicReport(home({ paper: [...paper, trade({ id: "y", pnl: -500, credit: null })] }), "paper", all);
    expect([bare.own.sorted!.capped, bare.own.sorted!.largest[0]!.timesCredit]).toEqual([null, null]);
  });
});

describe("the groups", () => {
  const at = async (over: Array<Partial<Trade>>, vix?: Home["vix"]) => {
    // Padded to enough condors with ones that read nothing.
    const pad = Array.from({ length: 50 }, (_, i) =>
      trade({ id: `pad${String(i)}`, at: null, gamma: null, iv: null, put: null, call: null, day: "2026-10-01" }),
    );
    const paper = [...pad, ...over.map((o, i) => trade({ id: `o${String(i)}`, ...o }))];
    const b = await both(home({ paper, vix }), "paper", all);
    return (key: MeicSplitKey) => splitOf(b, key).groups.map((g) => [g.key, g.condors]);
  };
  it("read each edge into the group above it, and put what was not recorded last", async () => {
    const g = await at([
      { iv: 0.2499, put: -0.0999, call: 0.02, at: "09:45", gamma: 0 },
      { iv: 0.25, put: -0.02, call: 0.1, at: "10:00" },
      { iv: 0.75, put: -0.2, call: 0.1, at: "12:59" },
      { iv: 1, put: null, call: 0.15, at: "15:01" },
    ]);
    expect(g("iv")).toEqual([
      ["0.25", 1],
      ["0.5", 1],
      ["over", 2],
      ["none", 50],
    ]);
    expect(g("delta")).toEqual([
      ["0.1", 1],
      ["0.15", 1],
      ["0.2", 1],
      ["over", 1],
      ["none", 50],
    ]);
    expect(g("entry")).toEqual([
      ["9", 1],
      ["10", 1],
      ["12", 1],
      ["15", 1],
      ["none", 50],
    ]);
    expect(g("gamma")).toEqual([
      ["positive", 3],
      ["negative", 1],
      ["none", 50],
    ]);
  });
  it("read VIX at its last close before the session, never the session's own", async () => {
    const days: Array<[string, number]> = [
      ["2026-10-30", 18],
      ["2026-11-02", 25],
      ["2026-11-03", 35],
      ["2026-11-04", 35.01],
    ];
    const g = await at(
      ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05"].map((day) => ({ day })),
      days,
    );
    // Monday reads Friday. The padding is older than the file.
    expect(g("vix")).toEqual([
      ["low", 1],
      ["elevated", 1],
      ["high", 1],
      ["crisis", 1],
      ["none", 50],
    ]);
  });
  it("say so where there is no file of closes, and divide the rest", async () => {
    const r = await readMeicReport(home({ paper: MINE, vix: null }), "paper", all);
    const vix = r.splits.find((s) => s.key === "vix")!;
    expect([vix.error, vix.groups]).toEqual(["no file of VIX closes here", []]);
    expect(r.splits.find((s) => s.key === "entry")!.groups.length).toBeGreaterThan(1);
  });
  it("mark what is known only at the end, and nothing else", async () => {
    const b = await both(home({ paper: MINE }), "paper", all);
    expect(KEYS.filter((k) => splitOf(b, k).after)).toEqual(["ending"]);
  });
  it("say core's own reason where the trend could not be read", async () => {
    setMetricsCaller(() => ({ ok: false, metrics: null, error: "no bars today" }));
    const { split } = await readMeicReportTrend(home({ paper: MINE }), "paper", all);
    expect([split.error, split.groups]).toEqual(["no bars today", []]);
  });
  it("need as many condors as the nightly report does", () => {
    const core = fs.readFileSync(
      path.join(__dirname, "..", "..", "..", "core", "cherrypick", "core", "tradereport", "__init__.py"),
      "utf-8",
    );
    expect(Number(/^MIN_TRADES = (\d+)$/m.exec(core)![1])).toBe(MIN_CONDORS);
  });
  it("use the bands MEIC's own delta rule steps by", () => {
    const core = fs.readFileSync(path.join(__dirname, "..", "..", "..", "core", "cherrypick", "core", "volindex", "__init__.py"), "utf-8");
    const block = /MEIC_BANDS: [^\n]*= \(\n([\s\S]*?)\n\)/.exec(core)![1]!;
    const bands = [...block.matchAll(/\("(\w+)", ([\w.]+)\)/g)].map((m) => [m[1], m[2] === "math.inf" ? Infinity : Number(m[2])]);
    expect(bands).toEqual(VIX_BANDS.map((b) => [...b]));
  });
});

describe("the rule changes", () => {
  it("are the picked arm's and the whole book's, inside its record", async () => {
    const breaks: Home["breaks"] = [
      [DAYS[3]!, "*", "stop_rule_changed"],
      [DAYS[4]!, "mine", "credit_floor_changed"],
      [DAYS[5]!, "other", "config_changed"],
      [DAYS[6]!, "*", "partial_session"],
    ];
    const config = home({ paper: [...MINE, ...OTHERS.arm], breaks });
    const keys = async (profile: string | null) =>
      (await readMeicReport(config, "paper", { ...all, profile })).own.changes.map((c) => c.key);
    expect(await keys("mine")).toEqual(["stop_rule_changed", "credit_floor_changed"]);
    expect(await keys(null)).toEqual(["stop_rule_changed"]);
  });
});

describe("the module's own words and the register", () => {
  it("hands on the rules, the fills and the caveat, and why there are none", () => {
    const report = {
      mode: "paper",
      as_of: DAYS[0],
      scopes: [
        {
          scope: { mode: "paper", name: "arms" },
          rules: ["one"],
          fill_and_cost: { text: ["two"], caveat: "three" },
          footnote: { trades: 1 },
        },
      ],
    };
    expect(readMeicReportRules(home({ report }), "paper")).toEqual({
      mode: "paper",
      rules: ["one"],
      fills: ["two"],
      caveat: "three",
      reason: null,
    });
    expect(readMeicReportRules(home({}), "live").reason).toMatch(/no live report yet/);
  });
  const row = (id: number, status: string) => ({ id, study: `item${String(id)}`, title: `study ${String(id)}`, status, group: "finished" });
  it("takes each study's verdict from the register, and names none it does not hold", async () => {
    setStudiesCaller(() => Promise.resolve({ ok: true, error: null, json: { ok: true, rows: [row(24, "passed"), row(1, "failed")] } }));
    expect(await readMeicReportStudies(true)).toEqual({
      error: null,
      studies: [{ split: "entry", id: 24, title: "study 24", status: "passed" }],
    });
    expect(Object.keys(STUDIED)).not.toContain("gamma");
  });
  it("says why the register could not be read", async () => {
    setStudiesCaller(() => Promise.resolve({ ok: false, error: "not installed", json: null }));
    expect(await readMeicReportStudies(true)).toEqual({ error: "not installed", studies: [] });
  });
});
