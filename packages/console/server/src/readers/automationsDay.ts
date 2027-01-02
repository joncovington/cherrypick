import {
  readModelledCounts,
  type AutomationDayDecision,
  type AutomationDayMoney,
  type AutomationDecisionKind,
  type AutomationsDay,
  type ModelledKind,
} from "@console/shared";
import { AsyncMemo } from "../services/asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "../services/moduleCli.js";

/**
 * One automations session as it happened, asked of the module (`python -m cherrypick.automations.cli
 * day [--date]`): each automation's decision in words, its positions with their money, the estimated
 * settlement of a position past its expiry's close, the book's totals and the next session. Which
 * automations were due, why one did not enter, what a settlement would book: all the module's
 * (`day.py`), so nothing is worked out here. The document's snake_case keys become camelCase and
 * nothing else changes. A failure folds to `{ok: false, error}`, never an empty day.
 */

const UNAVAILABLE = "the day read is unavailable — the automations package must be installed (pip install -e packages/automations)";
const TTL_MS = 30_000;

/** A session date as the route accepts it. */
export const SESSION = /^\d{4}-\d{2}-\d{2}$/;

type Caller = (argv: string[]) => SpawnedJson | Promise<SpawnedJson>;
const spawnCli: Caller = (argv) => spawnModuleCliAsync(["-m", "cherrypick.automations.cli", "day", ...argv], UNAVAILABLE);
let caller: Caller = spawnCli;
const memo = new AsyncMemo<SpawnedJson>();

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setAutomationsDayCaller(fn?: Caller): void {
  caller = fn ?? spawnCli;
  memo.clear();
}

/** The module's American money keys in the console's British spelling (TypeScript identifiers are
 * British, Python's American). */
const BRITISH: Record<string, string> = {
  realized: "realised",
  unrealized: "unrealised",
  realized_floor: "realisedFloor",
  realized_priced: "realisedPriced",
  realized_modeled: "realisedModelled",
  modeled: "modelled",
};

/** Keys whose value is keyed by core's kind names, which stay as core spells them. */
const KEPT = new Set(["realized_modeled"]);

const camelKey = (k: string): string => BRITISH[k] ?? k.replace(/_([a-z0-9])/g, (_, c: string) => c.toUpperCase());

/** Every object key from snake_case to camelCase (and the money keys to British), values untouched.
 * `paths` is keyed by symbol, which has no underscore, so it passes through as it is. */
export function camelize(v: unknown): unknown {
  if (Array.isArray(v)) return v.map(camelize);
  if (typeof v === "object" && v !== null) {
    return Object.fromEntries(Object.entries(v as Record<string, unknown>).map(([k, x]) => [camelKey(k), KEPT.has(k) ? x : camelize(x)]));
  }
  return v;
}

/** A module from before the kinds says only that it passed: the rule is what it always said. */
function kindOf(d: Partial<AutomationDayDecision>): AutomationDecisionKind {
  if (d.kind !== undefined) return d.kind;
  return d.state === undefined || d.state === "passed" ? "rule" : d.state;
}

/** What a gate from before its numbers left out. */
const EMPTY_GATE = { needs: null, min: null, max: null, scale: null };

const EMPTY_MONEY: AutomationDayMoney = {
  realised: null,
  settling: null,
  change: null,
  unrealised: null,
  realisedFloor: 0,
  realisedPriced: null,
  realisedModelled: {},
  settlingFloor: 0,
  unmarked: 0,
};

/**
 * The fields a module from before them left out: the floor ones (#1686) read no floor trade, never
 * undefined. A money block missing its counts reads none; an exit or estimate missing its marker reads
 * measured. `realisedPriced` then stands as `realised`, since every close it counted was measured.
 */
function withFloorDefaults(doc: Partial<AutomationsDay>): Partial<AutomationsDay> {
  const money = <M extends Partial<AutomationDayMoney>>(m: M): M => ({
    ...m,
    realisedFloor: m.realisedFloor ?? 0,
    settlingFloor: m.settlingFloor ?? 0,
    unmarked: m.unmarked ?? 0,
    realisedPriced: m.realisedPriced !== undefined ? m.realisedPriced : (m.realised ?? null),
    // Before the counts by kind, the floor's count is the only one.
    realisedModelled:
      m.realisedModelled !== undefined ? readModelledCounts(m.realisedModelled) : readModelledCounts({ floor_settled: m.realisedFloor }),
  });
  const kindsOf = (e: { floorSettled?: boolean; modelled?: ModelledKind[] }): ModelledKind[] =>
    e.modelled ?? (e.floorSettled === true ? ["floor_settled"] : []);
  return {
    ...doc,
    ...(doc.book ? { book: money(doc.book) } : {}),
    ...(doc.cards
      ? {
          cards: doc.cards.map((c) =>
            money({
              ...c,
              structure: c.structure ?? null,
              maxOpen: c.maxOpen ?? null,
              open: c.open ?? (c.positions ?? []).filter((p) => p.state === "entered" || p.state === "held").length,
              rules: c.rules ?? [],
              decision: c.decision
                ? {
                    ...c.decision,
                    kind: kindOf(c.decision),
                    brief: c.decision.brief ?? null,
                    ...(c.decision.gate ? { gate: { ...EMPTY_GATE, ...c.decision.gate } } : {}),
                  }
                : null,
              positions: (c.positions ?? []).map((p) => ({
                ...p,
                nextExit: p.nextExit ?? null,
                settling: p.settling ? { ...p.settling, floorSettled: p.settling.floorSettled ?? false } : p.settling,
                exit: p.exit ? { ...p.exit, floorSettled: p.exit.floorSettled ?? false, modelled: kindsOf(p.exit) } : p.exit,
              })),
            }),
          ),
        }
      : {}),
  };
}

const EMPTY_COUNTS = {
  due: 0,
  entered: 0,
  passed: 0,
  full: 0,
  rule: 0,
  unplaced: 0,
  noData: 0,
  pending: 0,
  settling: 0,
  settled: 0,
  closed: 0,
  open: 0,
};

export function emptyDay(error: string | null, session: string | null = null): AutomationsDay {
  return {
    ok: error === null,
    error,
    absent: false,
    session,
    weekday: null,
    isToday: false,
    sessionOver: false,
    halfDay: false,
    tradingDay: false,
    sessions: [],
    latest: null,
    previous: null,
    next: null,
    paths: {},
    cards: [],
    notDue: [],
    off: 0,
    retired: 0,
    counts: EMPTY_COUNTS,
    book: { ...EMPTY_MONEY },
    later: null,
    ahead: null,
  };
}

export async function readAutomationsDay(date: string | null, now: number = Date.now()): Promise<AutomationsDay> {
  if (date !== null && !SESSION.test(date)) return emptyDay(`not a session date: ${date}`);
  const argv = date === null ? [] : ["--date", date];
  const res = await memo.get(argv.join(" ") || "latest", TTL_MS, now, () => caller(argv));
  if (!res.ok || res.json === null) return emptyDay(res.ok ? "the day read gave nothing" : res.error, date);
  if (res.json["ok"] !== true) return emptyDay(String(res.json["error"] ?? "the day read failed"), date);
  const doc = withFloorDefaults(camelize(res.json) as Partial<AutomationsDay>);
  if (doc.absent === true) return { ...emptyDay(null, date), absent: true };
  return { ...emptyDay(null, date), ...doc, ok: true, error: null, absent: false };
}
