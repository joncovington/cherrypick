import { afterEach, beforeEach, describe, expect, it } from "vitest";
import Fastify from "fastify";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { ConsoleConfig } from "../src/config.js";
import { readCreditSpreadList, readDebitSpreadList, readIncomeList, readJadeLizardList } from "../src/readers/incomeLists.js";
import { etParts } from "../src/readers/earningsCommon.js";
import type { ListClock } from "../src/readers/listRefresh.js";
import { registerScreenerRoutes } from "../src/routes/screeners.js";
import { setMarketHolidaysCaller } from "../src/services/marketHolidaysBridge.js";
import type { SpawnedJson } from "../src/services/moduleCli.js";

/**
 * A list refreshed during the day (`technicals income-lists --intraday`) on the four income tabs: shown with no
 * day asked for while it is newer than every recorded list, never one of the recorded days, and never said to
 * fit an account.
 */

const LISTS = ["short-puts", "covered-calls", "credit-spreads", "jade-lizards", "debit-spreads"] as const;
const READERS = [
  ["short puts", (c: ConsoleConfig, day: string | null, clock: ListClock) => readIncomeList(c, "short-puts", day, clock)],
  ["covered calls", (c: ConsoleConfig, day: string | null, clock: ListClock) => readIncomeList(c, "covered-calls", day, clock)],
  ["credit spreads", readCreditSpreadList],
  ["jade lizards", readJadeLizardList],
  ["debit spreads", readDebitSpreadList],
] as const;

const FRI = "2026-12-31";
const MON = "2027-01-04";
/** 12:02 PM ET on the Monday. */
const NOON: ListClock = { now: Date.parse("2027-01-04T17:02:00Z"), earlyCloses: [] };
const at = (iso: string, earlyCloses: string[] = []): ListClock => ({ now: Date.parse(iso), earlyCloses });

let tmp: string;
let config: ConsoleConfig;

function put(file: string, doc: unknown): void {
  const p = path.join(tmp, file);
  fs.mkdirSync(path.dirname(p), { recursive: true });
  fs.writeFileSync(p, JSON.stringify(doc));
}

const leg = { strike: 88, delta: 0.3, bid: 1, ask: 1.1 };
const ROWS: Record<(typeof LISTS)[number], unknown> = {
  "short-puts": { symbol: "AAA", spot: 100, strike: 88, delta: -0.16 },
  "covered-calls": { symbol: "AAA", spot: 100, strike: 110, delta: 0.16 },
  "credit-spreads": { symbol: "AAA", spot: 100, spread: "put", short: leg },
  "jade-lizards": {
    symbol: "AAA",
    spot: 100,
    short_put: leg,
    classic: { call_short: 110, call_long: 111, credit: 1.2, max_loss: 8680, breakeven_low: 86.8 },
  },
  "debit-spreads": {
    symbol: "AAA",
    spot: 100,
    spread: "call",
    iv_rank: 12,
    long: leg,
    widths: [
      {
        short: leg,
        width: 5,
        debit: 2,
        reward_risk: 1.5,
        breakeven: 90,
        max_loss: 200,
        max_profit_dollars: 300,
        trade: { fee_open: 2, cost: 202, max_profit: 298, profit_per_dollar: 1.47, breakeven: 90.02, move: 0.01 },
      },
    ],
  },
};

const list = (day: string, takenAt: string, lists: readonly string[] = LISTS) => ({
  session: day,
  built_at: takenAt,
  chain_taken_at: takenAt,
  chain_complete: true,
  names: 24,
  lists: Object.fromEntries(lists.map((l) => [l, [ROWS[l as (typeof LISTS)[number]]]])),
  dropped: {},
  rule: {},
});
const recorded = (day: string) => put(`technicals/income-lists/${day}.json`, list(day, `${day}T19:45:20Z`));
const refreshed = (day: string, takenAt = `${day}T16:45:20Z`, lists?: readonly string[]) =>
  put(`technicals/income-lists/intraday/${day}.json`, list(day, takenAt, lists));

const WARNED =
  "the 10:45 and 11:45 ET refreshes of the income lists brought nothing new: the Screeners page still shows the last recorded list.";
const watchdog = (over: Record<string, unknown> = {}, ts = "2027-01-04T17:00:00Z") =>
  put("state/watchdog.last.json", {
    ts,
    findings: [{ key: "screeners.refresh", status: "WARN", message: WARNED, members: [MON], ...over }],
  });

beforeEach(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-list-refresh-"));
  config = {
    paths: {
      cherrypick: tmp,
      technicalsDir: path.join(tmp, "technicals"),
      manageDir: path.join(tmp, "manage"),
      watchdogLast: path.join(tmp, "state", "watchdog.last.json"),
    },
  } as unknown as ConsoleConfig;
  const daily = (times: string, enabled = true) => ({ enabled, schedule: `daily ${times} ET, trading days` });
  put("state/supervisor-jobs.json", {
    jobs: {
      "report-income-refresh": daily("10:45, 11:45, 12:45, 13:45"),
      "report-income-chains": daily("14:45"),
      "technicals-income-lists": daily("15:10"),
    },
  });
  // Manage's reading of the account on the Monday morning: it judged the last recorded list, not this one.
  put(`manage/eval-${MON}.json`, {
    accounts: [
      {
        account: "****1234",
        net_liq: 20000,
        portfolio: {
          candidates: {
            account_basis: "cash",
            available_bp: 9000,
            screen_fit: {
              AAA: { short_put: { "88": { bp: 8678, fits: true } }, covered_call: 1, jade_lizard: { "88": { form: "classic", bp: 8680 } } },
            },
            debit_spread_budget: { cap_pct: 3.5, available_bp: 9000, dollars: 700 },
          },
        },
      },
    ],
  });
  recorded(FRI);
});

describe.each(READERS)("%s", (_name, read) => {
  it("shows a refreshed list newer than the last recorded day, with its time, and keeps it out of the days", () => {
    refreshed(MON);
    const p = read(config, null, NOON);
    expect(p).toMatchObject({ day: MON, days: [FRI], chainTakenAt: `${MON}T16:45:20Z` });
    expect(p.rows).toHaveLength(1);
    expect(p.refresh).toEqual({
      day: MON,
      shown: true,
      current: true,
      times: ["10:45", "11:45", "12:45", "13:45"],
      next: "12:45",
      record: { read: "14:45", built: "15:10", overdue: false },
      late: null,
    });
  });

  it("gives way to that day's recorded list, and an older one is never shown", () => {
    refreshed(MON);
    recorded(MON);
    expect(read(config, null, NOON)).toMatchObject({ day: MON, chainTakenAt: `${MON}T19:45:20Z`, refresh: null });
    recorded("2027-01-05");
    expect(read(config, null, NOON)).toMatchObject({ day: "2027-01-05", refresh: null });
  });

  it("a day asked for reads the recorded list as before, and says only that a refreshed one is ahead", () => {
    const before = read(config, FRI, NOON);
    refreshed(MON);
    watchdog();
    const { refresh, ...rest } = read(config, FRI, NOON);
    expect({ ...rest, refresh: null }).toEqual(before);
    expect(refresh).toMatchObject({ day: MON, shown: false, late: null });
    // The refreshed day is not a recorded one, so asking for it by name falls back to the newest that is.
    expect(read(config, MON, NOON).day).toBe(FRI);
  });

  it("carries nothing judged for the account, whatever that day's evaluation holds", () => {
    refreshed(MON);
    const p = read(config, null, NOON);
    expect(p.planAccount).toBeNull();
    expect("fitBasis" in p ? p.fitBasis : null).toBeNull();
    expect("account" in p ? p.account : null).toBeNull();
    expect("lastFit" in p ? p.lastFit : null).toBeNull();
    for (const r of p.rows as unknown as Array<Record<string, unknown>>) {
      for (const k of ["fit", "cashNeeded", "accountForm", "accountBp"]) expect(r[k] ?? null).toBeNull();
    }
    // The same evaluation does judge the recorded list once it is there.
    recorded(MON);
    expect(read(config, null, NOON).planAccount).toEqual({ name: "****1234", netLiq: 20000 });
  });

  it("a refreshed file without this list leaves the recorded one in place", () => {
    refreshed(
      MON,
      undefined,
      LISTS.filter((l) => l === "short-puts"),
    );
    const p = read(config, null, NOON);
    expect(p.day).toBe(_name === "short puts" ? MON : FRI);
  });

  it("is late while the watchdog warns of today, over the last list there is", () => {
    watchdog();
    expect(read(config, null, NOON)).toMatchObject({
      day: FRI,
      refresh: { day: null, shown: false, current: false, next: "12:45", late: { slots: ["10:45", "11:45"] } },
    });
    refreshed(MON, `${MON}T14:45:20Z`);
    expect(read(config, null, NOON)).toMatchObject({ day: MON, refresh: { shown: true, late: { slots: ["10:45", "11:45"] } } });
    recorded(MON);
    expect(read(config, null, NOON).refresh).toBeNull();
  });
});

describe("the watchdog's word", () => {
  const late = () => readIncomeList(config, "short-puts", null, NOON).refresh?.late ?? null;

  it("is not read from another day, from a check that did not run, or from one that passed", () => {
    watchdog({ members: [FRI] });
    expect(late()).toBeNull();
    watchdog({ members: [], message: "KeyError: 'x'" });
    expect(late()).toBeNull();
    watchdog({ status: "OK" });
    expect(late()).toBeNull();
  });

  it("is over once a list was read after it was given", () => {
    // Read at 10:45, landed after the watchdog's run: its next one will call this over, so the page does.
    refreshed(MON, `${MON}T15:45:02Z`);
    watchdog({}, "2027-01-04T17:00:00Z");
    expect(late()).toBeNull();
    refreshed(MON, `${MON}T15:44:58Z`);
    expect(late()).toEqual({ slots: ["10:45", "11:45"] });
    watchdog({ message: "two refreshes brought nothing" }, "2027-01-04T15:00:00Z");
    expect(late()).toBeNull();
  });

  it("stands without its times when the message names none", () => {
    watchdog({ message: "two refreshes brought nothing" });
    expect(late()).toEqual({ slots: [] });
  });
});

describe("the recorded list still to come", () => {
  const refresh = (clock: ListClock) => readIncomeList(config, "short-puts", null, clock).refresh;
  beforeEach(() => refreshed(MON));

  it("is waited for all day, and overdue from its own time", () => {
    expect(refresh(at("2027-01-04T20:09:00Z"))?.record).toEqual({ read: "14:45", built: "15:10", overdue: false });
    expect(refresh(at("2027-01-04T20:10:00Z"))?.record).toMatchObject({ overdue: true });
    expect(refresh(at("2027-01-05T02:00:00Z"))?.record).toMatchObject({ overdue: true });
  });

  it("is not promised, nor is another refresh, when the calendar could not be read", () => {
    expect(refresh({ now: NOON.now, earlyCloses: null })).toMatchObject({ shown: true, current: true, record: null, next: null });
  });

  it("is never due on an early close, whose refreshes end at 12:30", () => {
    expect(refresh(at("2027-01-04T17:02:00Z", [MON]))).toMatchObject({ record: null, times: ["10:45", "11:45"], next: null });
  });

  it("is never due for a day gone by", () => {
    expect(refresh(at("2027-01-05T14:00:00Z"))).toMatchObject({ shown: true, current: false, record: null });
  });

  it("names no time of a job that is off", () => {
    put("state/supervisor-jobs.json", {
      jobs: { "report-income-refresh": { enabled: false, schedule: "daily 10:45 ET, trading days" } },
    });
    expect(refresh(NOON)).toMatchObject({ times: [], next: null, record: null });
  });
});

describe("GET /api/screeners/own/:list", () => {
  afterEach(() => setMarketHolidaysCaller());

  it("answers each list with its own, and asks the calendar only when there is a refresh to speak of", async () => {
    const today = etParts(Date.now()).date;
    let asked = 0;
    setMarketHolidaysCaller(() => {
      asked += 1;
      return { ok: true, json: { holidays: { "2027": [] }, early_closes: { "2027": [today] } } } as unknown as SpawnedJson;
    });
    const app = Fastify();
    registerScreenerRoutes(app, config);
    const get = async (list: string) => (await app.inject(`/api/screeners/own/${list}`)).json() as Record<string, unknown>;
    expect(await get("short-puts")).toMatchObject({ list: "short-puts", day: FRI, refresh: null });
    expect(asked).toBe(0);
    refreshed(today);
    for (const list of LISTS) expect(await get(list)).toMatchObject({ day: today, refresh: { shown: true, current: true, record: null } });
    expect(asked).toBeGreaterThan(0);
    expect(await get("covered-calls")).toMatchObject({ list: "covered-calls" });
    expect(await get("credit-spreads")).toHaveProperty("rule.creditShare");
    expect(await get("debit-spreads")).toHaveProperty("rule.ivRankMax");
    expect(await get("jade-lizards")).toHaveProperty("rule.putDelta");
    expect((await app.inject("/api/screeners/own/nope")).statusCode).toBe(404);
    // A calendar that cannot be read is not one with no early close.
    setMarketHolidaysCaller(() => ({ ok: false, json: null, error: "no python" }) as unknown as SpawnedJson);
    expect(await get("short-puts")).toMatchObject({ refresh: { shown: true, record: null } });
    await app.close();
  });
});

describe("what the page restates from the orchestrator", () => {
  // Read from this checkout's source: the early-close cut, and the words the late times are read out of.
  const root = path.resolve(import.meta.dirname, "..", "..", "..", "orchestrator", "src", "cherrypick", "orchestrator", "watchdog.py");
  const check = /def _check_income_refresh[\s\S]*?\ndef /.exec(fs.readFileSync(root, "utf-8"))![0];

  it("the chains are read until half an hour before the close, 12:30 on an early one", () => {
    expect(check).toContain("close.hour, minute=close.minute, second=0, microsecond=0) - timedelta(minutes=30)");
  });

  it("the warning names its two times the way they are read here, and carries its day", () => {
    expect(check).toContain("the {over[0]:%H:%M} and {over[1]:%H:%M} ET refreshes");
    expect(check).toContain("members=(now.date().isoformat(),)");
  });
});
