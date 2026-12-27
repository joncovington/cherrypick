import { afterEach, beforeEach, describe, expect, it } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";
import type { MeicRecord, MeicRecordMarket } from "@console/shared";
import { loadConfig } from "../src/config.js";
import { closePooledDbs } from "../src/readers/db.js";
import { againstControl, cutOf, quartiles, readMeicRecord, readMeicRecordMarket, t90, type CondorRow } from "../src/readers/meicRecord.js";
import { resetExcursionsCache, setExcursionsCaller } from "../src/services/excursionsBridge.js";
import { resetMetricsCache, setMetricsCaller } from "../src/services/metricsBridge.js";

/** The performance tab's read: every card obeys every filter, and what its figures mean. */

const SCHEMA = fs.readFileSync(path.join(__dirname, "fixtures", "meic-ledger-schema.sql"), "utf-8");
/** Twelve weekdays from Monday, Nov 2. */
const DAYS = Array.from({ length: 12 }, (_, i) => `2026-11-${String(2 + i + 2 * Math.floor(i / 5)).padStart(2, "0")}`);

interface Trade {
  id: string;
  arm: string;
  symbol: string;
  era: string;
  day: string;
  pnl: number;
  fees: number | null;
  at: string;
}
const trade = (over: Partial<Trade> & Pick<Trade, "id">): Trade => ({
  arm: "mine",
  symbol: "SPX",
  era: "advisor",
  day: DAYS[0]!,
  pnl: 100,
  fees: 4,
  at: "11:30",
  ...over,
});

function ledger(file: string, trades: Trade[], breaks: Array<[date: string, scope: string, kind: string]> = []): void {
  const db = new Database(file);
  db.exec(SCHEMA);
  const put = db.prepare(
    `INSERT INTO ic_trades (ic_order_id, trade_date, arm, live_arm, symbol, era, status, pnl, fees, net_credit, quantity, dollar_multiplier,
       wing_width, entry_time, entry_gex_bucket, created_at, updated_at)
     VALUES (@id, @day, @tag, @arm, @symbol, @era, 'expired', @pnl, @fees, 1.2, 1, 100, 10, @entry, @gex, @entry, @entry)`,
  );
  // The live ledger tags every row with the account and keeps the arm in a column of its own.
  const live = path.basename(file) === "meic_trades.db";
  db.exec("BEGIN");
  for (const t of trades)
    put.run({
      ...t,
      tag: live ? "live" : t.arm,
      entry: `${t.day} ${t.at}:00-05:00`,
      gex: t.id.endsWith("0") || t.id.startsWith("live-1") ? null : "negative",
    });
  db.exec("COMMIT");
  for (const [date, scope, kind] of breaks) {
    db.prepare("INSERT INTO measurement_breaks (break_date, scope, kind, reason, created_at) VALUES (?, ?, ?, 'why', ?)").run(
      date,
      scope,
      kind,
      date,
    );
  }
  db.close();
}

function home(o: { paper?: Trade[]; live?: Trade[]; breaks?: Array<[string, string, string]>; off?: string[] }) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "console-meic-record-"));
  if (o.paper) ledger(path.join(dir, "paper_trades.db"), o.paper, o.breaks);
  if (o.live) ledger(path.join(dir, "meic_trades.db"), o.live);
  const risk = path.join(dir, "risk.json");
  const arms = ["mine", "other", "control", ...(o.off ?? [])];
  fs.writeFileSync(risk, JSON.stringify({ profiles: Object.fromEntries(arms.map((a) => [a, { enabled: !(o.off ?? []).includes(a) }])) }));
  const config = loadConfig();
  return { ...config, paths: { ...config.paths, cherrypick: dir, meicDir: dir, meicRiskConfig: risk } } as ReturnType<typeof loadConfig>;
}

/** Twelve sessions of one kind of condor. Its hours, wins and sizes move with `seed`, so no two kinds read alike. */
const run = (kind: string, seed: number, over: Partial<Trade>) =>
  DAYS.flatMap((day, i) =>
    [0, 1].map((k) =>
      trade({
        id: `${kind}-${String(i)}-${String(k)}`,
        day,
        pnl: (i * 7 + k * 5 + seed) % 3 === 0 ? -150 - seed * 10 - i : 60 + seed * 3 + i,
        at: `${String(10 + ((i + k + seed) % 5))}:15`,
        ...over,
      }),
    ),
  );
const MINE = run("mine", 1, {});
const OTHERS = {
  arm: run("arm", 2, { arm: "other" }),
  symbol: run("symbol", 3, { symbol: "XSP" }),
  era: run("era", 5, { era: "sample" }),
};
const LIVE = run("live", 7, {});

const all = { symbol: null, profile: null, era: "ALL" };
const PRICES: Record<string, { mae: number; mfe: number }> = Object.fromEntries(
  [...MINE, ...Object.values(OTHERS).flat(), ...LIVE]
    .filter((_, i) => i % 6 !== 5)
    .map((t, i) => [t.id, { mae: -20 - ((i * 13) % 90), mfe: 5 + ((i * 17) % 110) }]),
);

beforeEach(() => {
  resetExcursionsCache();
  resetMetricsCache();
  setExcursionsCaller(() => ({
    ok: true,
    error: null,
    data: {
      positions: Object.entries(PRICES).map(([id, p]) => ({ id, tag: "any", symbol: "?", ...p, n: 9, basis: "gross_at_mid" })),
      maeDistribution: { median: null, n: 0 },
      mfeDistribution: { median: null, n: 0 },
      notPriced: {},
    },
  }));
  setMetricsCaller(() => ({
    ok: true,
    error: null,
    metrics: {
      schema: "meic_ic",
      n_records: 0,
      groups: {},
      money: null,
      regime: { ok: true, labels: Object.fromEntries(DAYS.slice(1).map((d, i) => [d, i % 2 === 0 ? "uptrend" : "downtrend"])) },
    },
  }));
});
afterEach(() => {
  closePooledDbs();
  setExcursionsCaller();
  setMetricsCaller();
});

type Both = { record: MeicRecord; market: MeicRecordMarket };
async function both(
  config: ReturnType<typeof loadConfig>,
  mode: "paper" | "live",
  scope: typeof all | Record<string, string | null>,
): Promise<Both> {
  const s = scope as typeof all;
  return { record: await readMeicRecord(config, mode, s), market: await readMeicRecordMarket(config, mode, s) };
}

/** What each card draws. */
const CARDS: Record<string, (b: Both) => unknown> = {
  "every arm: the pooled row": (b) => b.record.pool,
  "how it got there: the net": ({ record: { own } }) => [own.net, own.gross, own.fees, own.condors, own.sessions],
  "how it got there: the chart": (b) => b.record.own.days,
  "wins against losses": (b) => b.record.own.outcomes,
  "wins against losses: the ratios": (b) => b.record.own.ratios,
  "before the end": (b) => b.market.moves,
  "by time": (b) => b.record.own.byEntry,
  "by trend": (b) => b.market.trend.cuts,
  "readings missing": (b) => b.record.own.unread,
};

describe("every card obeys every filter", () => {
  const FILTERS = {
    arm: { extra: OTHERS.arm, scope: { ...all, profile: "mine" }, blind: ["every arm: the pooled row"] },
    symbol: { extra: OTHERS.symbol, scope: { ...all, symbol: "SPX" }, blind: [] as string[] },
    era: { extra: OTHERS.era, scope: { ...all, era: "advisor" }, blind: [] as string[] },
  };
  for (const [filter, { extra, scope, blind }] of Object.entries(FILTERS)) {
    it(`${filter}: reads the ${filter} picked as if the rest were not in the ledger`, async () => {
      const picked = await both(home({ paper: [...MINE, ...extra] }), "paper", scope);
      const mixed = await both(home({ paper: [...MINE, ...extra] }), "paper", all);
      const alone = await both(home({ paper: MINE }), "paper", all);
      expect(alone.record.own.condors).toBe(24);
      for (const [card, of] of Object.entries(CARDS)) {
        if (blind.includes(card)) {
          // The list is where the arm is picked, so it alone stays whole.
          expect([card, of(picked)]).toEqual([card, of(mixed)]);
          continue;
        }
        expect([card, of(picked)]).toEqual([card, of(alone)]);
        expect([card, of(picked)]).not.toEqual([card, of(mixed)]);
      }
    });
  }

  it("ledger: reads live alone, and only the arm picked there", async () => {
    const config = home({ paper: MINE, live: [...LIVE, ...run("live2", 4, { arm: "other" })] });
    const live = await both(config, "live", { ...all, profile: "mine" });
    const paper = await both(config, "paper", { ...all, profile: "mine" });
    const alone = await both(home({ live: LIVE }), "live", { ...all, profile: "mine" });
    expect(live.record.own.condors).toBe(24);
    for (const [card, of] of Object.entries(CARDS)) {
      expect([card, of(live)]).toEqual([card, of(alone)]);
      expect([card, of(live)]).not.toEqual([card, of(paper)]);
    }
    expect(live.record.arms.map((a) => a.arm)).toEqual(["mine"]);
  });

  it("the arm rows obey the symbol and the era, and never the arm", async () => {
    const config = home({ paper: [...MINE, ...OTHERS.arm, ...OTHERS.symbol, ...OTHERS.era] });
    const rows = async (scope: Record<string, string | null>) =>
      (await readMeicRecord(config, "paper", scope as typeof all)).arms.map((a) => [a.arm, a.condors]).sort();
    expect(await rows(all)).toEqual([
      ["mine", 72],
      ["other", 24],
    ]);
    expect(await rows({ ...all, profile: "other" })).toEqual([
      ["mine", 72],
      ["other", 24],
    ]);
    expect(await rows({ ...all, symbol: "XSP" })).toEqual([["mine", 24]]);
    expect(await rows({ ...all, symbol: "SPX", era: "advisor" })).toEqual([
      ["mine", 24],
      ["other", 24],
    ]);
  });
});

describe("the arms", () => {
  const paper = [...MINE, ...OTHERS.arm, ...run("control", 4, { arm: "control" }), ...run("past", 6, { arm: "advised:past" })];
  it("pools the arms of its own alone, and the picked one's figures are its row's", async () => {
    const config = home({ paper });
    const r = await readMeicRecord(config, "paper", all);
    const own = r.arms.filter((a) => a.group === null);
    expect(own.map((a) => a.arm).sort()).toEqual(["mine", "other"]);
    expect(r.pool.condors).toBe(48);
    expect(r.pool.net).toBeCloseTo(
      own.reduce((t, a) => t + a.net!, 0),
      2,
    );
    expect(r.own.net).toBe(r.pool.net);
    for (const arm of ["control", "advised:past", "mine"]) {
      const one = await readMeicRecord(config, "paper", { ...all, profile: arm });
      const row = r.arms.find((a) => a.arm === arm)!;
      expect([one.own.condors, one.own.net, one.own.perCondor, one.own.range]).toEqual([row.condors, row.net, row.perCondor, row.range]);
    }
  });
  it("reads the parts of the picked arm back to its net", async () => {
    const { record, market } = await both(home({ paper }), "paper", { ...all, profile: "mine" });
    const { own } = record;
    const add = (vs: Array<number | null>) => vs.reduce<number>((t, v) => t + v!, 0);
    expect(add(own.days.map((d) => d.net))).toBeCloseTo(own.net!, 6);
    expect(add(own.byEntry.map((c) => c.net))).toBeCloseTo(own.net!, 2);
    expect(add(market.trend.cuts.map((c) => c.net))).toBeCloseTo(own.net!, 2);
    expect(own.gross - own.fees!).toBeCloseTo(own.net!, 2);
    expect(own.outcomes!.wins + own.outcomes!.losses).toBe(own.condors);
    expect(market.moves.priced + market.moves.unpriced).toBe(own.condors);
    // The first session has no trend on file, so its condors stand in a row of their own.
    expect(market.trend.cuts.find((c) => c.key === "none")).toMatchObject({ sessions: 1, condors: 2 });
  });
  it("sets no arm against control in live, nor control against itself", async () => {
    const vs = (r: MeicRecord) => Object.fromEntries(r.arms.map((a) => [a.arm, a.vsControl === null]));
    expect(vs(await readMeicRecord(home({ paper }), "paper", all))).toEqual({
      mine: false,
      other: false,
      control: true,
      "advised:past": false,
    });
    expect(vs(await readMeicRecord(home({ live: paper }), "live", { ...all, profile: "mine" }))).toEqual({ mine: true });
  });
  it("sets an arm against the control of the symbol picked", async () => {
    const xsp = run("cx", 9, { arm: "control", symbol: "XSP" });
    const gap = async (rows: Trade[], symbol: string | null) =>
      (await readMeicRecord(home({ paper: rows }), "paper", { ...all, symbol })).arms.find((a) => a.arm === "mine")!.vsControl;
    expect(await gap([...paper, ...xsp], "SPX")).toEqual(await gap(paper, null));
    expect(await gap([...paper, ...xsp], null)).not.toEqual(await gap(paper, null));
  });
  it("marks an arm the config turned off as retired", async () => {
    const r = await readMeicRecord(home({ paper: [...MINE, ...OTHERS.arm], off: ["other"] }), "paper", all);
    expect(Object.fromEntries(r.arms.map((a) => [a.arm, a.retired]))).toEqual({ mine: false, other: true });
    expect(r.pool.condors).toBe(48);
  });
  it("dates the record by the arms it pools, whichever is picked", async () => {
    const early = [trade({ id: "e", arm: "other", day: "2026-10-20" }), trade({ id: "c", arm: "control", day: "2026-10-01" })];
    const config = home({ paper: [...MINE, ...early] });
    for (const profile of [null, "mine"]) expect((await readMeicRecord(config, "paper", { ...all, profile })).since).toBe("2026-10-20");
  });
});

describe("a condor without recorded fees", () => {
  it("leaves every figure that holds it without a net, and says which day", async () => {
    // Core's fee schedule prices an SPX condor, so a symbol it cannot price stands in for a fee never recorded.
    const paper = [...MINE, trade({ id: "nofee", symbol: "ZZZ", fees: null, day: DAYS[5]! })];
    const { record, market } = await both(home({ paper }), "paper", all);
    expect([record.own.net, record.own.fees, record.own.perCondor, record.own.range, record.own.sign, record.own.outcomes]).toEqual(
      Array.from({ length: 6 }, () => null),
    );
    expect(record.own.ratios.sharpe).toBeNull();
    expect(record.own.days.filter((d) => d.net === null).map((d) => d.date)).toEqual([DAYS[5]]);
    expect(record.arms[0]!.net).toBeNull();
    expect(market.trend.cuts.filter((c) => c.net === null)).toHaveLength(1);
  });
});

describe("the rule changes", () => {
  const breaks: Array<[string, string, string]> = [
    [DAYS[0]!, "*", "gate_changed"],
    [DAYS[3]!, "*", "stop_rule_changed"],
    [DAYS[4]!, "mine", "credit_floor_changed"],
    [DAYS[5]!, "other", "config_changed"],
    [DAYS[6]!, "*", "partial_session"],
    [DAYS[7]!, "mine", "arm_added"],
    ["2026-12-20", "*", "gate_changed"],
  ];
  it("marks the picked arm's and the whole book's, inside its record, and no outage", async () => {
    const config = home({ paper: [...MINE, ...OTHERS.arm], breaks });
    const keys = async (profile: string | null) =>
      (await readMeicRecord(config, "paper", { ...all, profile })).own.changes.map((c) => [c.date, c.key]);
    expect(await keys("mine")).toEqual([
      [DAYS[3], "stop_rule_changed"],
      [DAYS[4], "credit_floor_changed"],
    ]);
    expect(await keys(null)).toEqual([[DAYS[3], "stop_rule_changed"]]);
  });
});

describe("the range", () => {
  const row = (day: string, net: number): CondorRow => ({
    id: "",
    arm: "a",
    symbol: "SPX",
    day,
    entryTime: null,
    gross: net,
    fees: 0,
    net,
    credit: 120,
    lots: 1,
    hour: 11,
    unread: [],
    gamma: null,
    ivPct: null,
    delta: null,
    width: 10,
    ending: "expired",
  });
  it("is taken between sessions, so twice the condors of the same days is no surer", () => {
    const once = DAYS.map((d, i) => row(d, i % 2 === 0 ? 100 : -40));
    const sd = Math.sqrt((12 / 11) * 12 * 70 ** 2) / 12;
    const one = cutOf(once);
    expect(one.perCondor).toBe(30);
    expect(one.range![0]).toBeCloseTo(30 - t90(11) * sd, 1);
    expect(cutOf([...once, ...once]).range).toEqual(one.range);
  });
  it("is clear of zero only when all of it is, and absent under ten sessions", () => {
    const flat = (n: number, net: number) => cutOf(DAYS.slice(0, n).map((d, i) => row(d, net + (i % 2))));
    expect(flat(12, 50).sign).toBe("up");
    expect(flat(12, -50).sign).toBe("down");
    expect(cutOf(DAYS.map((d, i) => row(d, i % 2 === 0 ? 100 : -90))).sign).toBe("unclear");
    expect([flat(9, 50).sign, flat(9, 50).range]).toEqual(["few", null]);
    expect(flat(10, 50).sign).toBe("up");
    expect(cutOf([])).toMatchObject({ condors: 0, net: 0, perCondor: null, sign: null });
  });
  it("sets an arm against control on the sessions both have, a condor at a time", () => {
    const mine = DAYS.map((d) => row(d, 50));
    // Control trades three times a session, and lost heavily on a day the arm sat out.
    const control = [...DAYS.flatMap((d, i) => [row(d, 20 + i), row(d, 20 + i), row(d, 20 + i)]), row("2026-12-01", -5000)];
    const vs = againstControl(mine, control)!;
    expect(vs.sessions).toBe(12);
    expect(vs.diff).toBeCloseTo(50 - 25.5, 2);
    expect(vs.sign).toBe("up");
    expect(againstControl(mine, [row("2026-12-01", 1)])).toBeNull();
    expect(againstControl(mine.slice(0, 9), control)!.sign).toBe("few");
  });
  it("holds t at the table's end and past it", () => {
    expect([t90(9), t90(29)]).toEqual([1.833, 1.699]);
    expect(t90(30)).toBeCloseTo(1.697, 2);
    expect(t90(120)).toBeCloseTo(1.658, 2);
  });
});

describe("before the end", () => {
  it("takes quartiles between the two nearest", () => {
    expect(quartiles([4, 1, 3, 2])).toEqual({ n: 4, q: [1.75, 2.5, 3.25] });
    expect(quartiles([])).toBeNull();
  });
  it("reads winners at their worst and losers at their best, and counts a loser once ahead by half its credit", async () => {
    // A $120 credit: half of it is $60.
    const paper = [
      trade({ id: "mine-0-0", pnl: 100 }),
      trade({ id: "mine-1-0", pnl: -100 }),
      trade({ id: "mine-1-1", pnl: -100 }),
      trade({ id: "nothing", pnl: -100 }),
    ];
    const at = { "mine-0-0": { mae: -33, mfe: 90 }, "mine-1-0": { mae: -80, mfe: 60 }, "mine-1-1": { mae: -80, mfe: 59 } };
    setExcursionsCaller(() => ({
      ok: true,
      error: null,
      data: {
        positions: Object.entries(at).map(([id, p]) => ({ id, tag: "", symbol: "", ...p, n: 9, basis: "" })),
        maeDistribution: { median: null, n: 0 },
        mfeDistribution: { median: null, n: 0 },
        notPriced: {},
      },
    }));
    const { moves } = await readMeicRecordMarket(home({ paper }), "paper", all);
    expect(moves).toMatchObject({
      priced: 3,
      unpriced: 1,
      losersAhead: 1,
      winners: { n: 1, q: [-33, -33, -33] },
      losers: { n: 2, q: [59.25, 59.5, 59.75] },
    });
  });
  it("says core's own reason where prices or the trend could not be read", async () => {
    setExcursionsCaller(() => ({ ok: false, data: null, error: "no prices today" }));
    setMetricsCaller(() => ({ ok: false, metrics: null, error: "no bars today" }));
    const m = await readMeicRecordMarket(home({ paper: MINE }), "paper", all);
    expect([m.moves.error, m.trend.error, m.trend.cuts]).toEqual(["no prices today", "no bars today", []]);
  });
});
