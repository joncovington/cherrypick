import type {
  AutomationState,
  BuilderAutomation,
  BuilderBlockState,
  BuilderResult,
  BuilderStrategyMatch,
  BuilderWindow,
} from "@console/shared";
import { AsyncMemo } from "./asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "./moduleCli.js";

/**
 * The Builder page's read (#1180): every automation block by block from the automations package itself
 * (`python -m cherrypick.automations.cli builder`), each block's backtest label, its start, its forward
 * rule and whether our data covers a backtest of it (our own stores, or a licensed one while the licence
 * allows new work, which the package marks `licensed`). Read-only; the package owns every label, so
 * nothing here is derived a second time. Memoised briefly: it changes only when the config does.
 */

const UNAVAILABLE =
  "the automation builder is unavailable — the automations package must be installed (pip install -e packages/automations)";
const TTL_MS = 60_000;
const STATES = new Set<BuilderBlockState>(["backtested", "changed", "not_backtested"]);

const MEMBER_STATES: AutomationState[] = ["on", "waiting", "off_group", "off_own", "retired"];

type Caller = () => SpawnedJson | Promise<SpawnedJson>;
const spawnCli: Caller = () => spawnModuleCliAsync(["-m", "cherrypick.automations.cli", "builder"], UNAVAILABLE);
let caller: Caller = spawnCli;
const memo = new AsyncMemo<SpawnedJson>();

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setAutomationsBuilderCaller(fn?: Caller): void {
  caller = fn ?? spawnCli;
  memo.clear();
}

function obj(v: unknown): Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : {};
}

function str(v: unknown): string | null {
  return typeof v === "string" && v !== "" ? v : null;
}

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

/** The windows a run may take, each checked; one without a key, dates or store is left out. */
function shapeWindows(v: unknown): BuilderWindow[] {
  const rows = Array.isArray(v) ? (v as unknown[]) : [];
  return rows.flatMap((raw) => {
    const w = obj(raw);
    const [key, start, end, source] = [str(w["key"]), str(w["start"]), str(w["end"]), str(w["source"])];
    if (key === null || start === null || end === null || source === null) return [];
    // Fail closed: a window not plainly our own is read as licensed.
    return [
      {
        key,
        start,
        end,
        source,
        licensed: w["licensed"] !== false,
        density: num(w["density"]),
        thin: w["thin"] === true,
        holds: str(w["holds"]) ?? "",
      },
    ];
  });
}

/** The strategy a saved automation's legs are, its settings plain values only. */
function shapeStrategy(v: unknown): BuilderStrategyMatch | null {
  const s = obj(v);
  const name = str(s["strategy"]);
  if (name === null) return null;
  const settings = Object.entries(obj(s["settings"])).filter(
    (e): e is [string, string | number] => str(e[1]) !== null || num(e[1]) !== null,
  );
  return { strategy: name, settings: Object.fromEntries(settings), exact: s["exact"] === true };
}

/** The CLI's rows, each field checked; a block with an unknown label reads as not backtested. */
export function shapeBuilder(json: Record<string, unknown> | null): BuilderAutomation[] {
  const rows = Array.isArray(json?.["automations"]) ? (json!["automations"] as unknown[]) : [];
  return rows.map((raw) => {
    const r = obj(raw);
    const reg = obj(r["register"]);
    const blocks = Array.isArray(r["blocks"]) ? (r["blocks"] as unknown[]) : [];
    const sug = r["suggestion"] === null || r["suggestion"] === undefined ? null : obj(r["suggestion"]);
    return {
      name: String(r["name"] ?? ""),
      group: str(r["group"]),
      symbol: String(r["symbol"] ?? ""),
      structure: str(r["structure"]),
      strategy: shapeStrategy(r["strategy"]),
      enabled: r["enabled"] !== false,
      state: MEMBER_STATES.find((s) => s === r["state"]) ?? null,
      note: str(r["note"]),
      start: str(r["start"]),
      register: typeof reg["item"] === "number" ? { item: reg["item"], verdict: String(reg["verdict"] ?? "") } : null,
      summary: String(r["summary"] ?? ""),
      blocks: blocks.map((b) => {
        const x = obj(b);
        const state = STATES.has(x["state"] as BuilderBlockState) ? (x["state"] as BuilderBlockState) : "not_backtested";
        return { block: String(x["block"] ?? ""), state, keys: obj(x["keys"]) };
      }),
      forward: r["forward"] ? obj(r["forward"]) : null,
      reference: str(r["reference"]),
      suggestion: sug
        ? {
            blocks: Array.isArray(sug["blocks"]) ? (sug["blocks"] as unknown[]).map(String) : [],
            window: Array.isArray(sug["window"]) ? [String(sug["window"][0] ?? ""), String(sug["window"][1] ?? "")] : ["", ""],
            needs: (Array.isArray(sug["needs"]) ? (sug["needs"] as unknown[]) : []).map((n) => {
              const y = obj(n);
              const near = y["nearest"] ? obj(y["nearest"]) : null;
              const monthly = y["monthly"] ? obj(y["monthly"]) : null;
              return {
                field: String(y["field"] ?? ""),
                ...(str(y["expiry"]) ? { expiry: String(y["expiry"]) } : {}),
                cadence: String(y["cadence"] ?? ""),
                covered: y["covered"] === true,
                source: str(y["source"]),
                // Fail closed: a need not plainly our own is read as licensed.
                licensed: y["licensed"] !== false,
                ...(near
                  ? {
                      nearest: {
                        source: String(near["source"] ?? ""),
                        first: str(near["first"]),
                        last: str(near["last"]),
                        why: str(near["why"]),
                      },
                    }
                  : {}),
                ...(str(y["through"]) ? { through: String(y["through"]) } : {}),
                ...(str(y["why"]) ? { why: String(y["why"]) } : {}),
                ...(monthly
                  ? { monthly: { source: String(monthly["source"] ?? ""), first: str(monthly["first"]), through: str(monthly["through"]) } }
                  : {}),
              };
            }),
            possible: sug["possible"] === true,
            licensed: sug["licensed"] !== false,
            // Fail closed: an addition is offered only for an underlying plainly outside the set.
            full_set: sug["full_set"] !== false,
            windows: shapeWindows(sug["windows"]),
          }
        : null,
    };
  });
}

/** Forget the memoised read, so the page shows a save at once. */
export function invalidateAutomationsBuilder(): void {
  memo.clear();
}

/**
 * The form's choices (`cli builder-schema`): the engine's own tables, so the page offers nothing
 * the module would refuse. They change only with the code, so the read is kept ten minutes.
 */
const SCHEMA_TTL_MS = 600_000;
const spawnSchema: Caller = () => spawnModuleCliAsync(["-m", "cherrypick.automations.cli", "builder-schema"], UNAVAILABLE);
let schemaCaller: Caller = spawnSchema;

/** Swap the schema subprocess out in tests. Pass nothing to restore the real one. */
export function setBuilderSchemaCaller(fn?: Caller): void {
  schemaCaller = fn ?? spawnSchema;
  memo.clear();
}

export async function readBuilderSchema(
  now: number = Date.now(),
): Promise<{ schema: Record<string, unknown> | null; error: string | null }> {
  const res = await memo.get("schema", SCHEMA_TTL_MS, now, () => schemaCaller());
  if (!res.ok || res.json === null || res.json["ok"] !== true) {
    return { schema: null, error: res.ok ? "the form's schema could not be read" : res.error };
  }
  const { ok: _ok, ...schema } = res.json;
  return { schema, error: null };
}

export async function readAutomationsBuilder(now: number = Date.now()): Promise<BuilderResult> {
  const res = await memo.get("builder", TTL_MS, now, () => caller());
  if (!res.ok) return { date: null, automations: [], error: res.error };
  return { date: str(res.json?.["date"]), automations: shapeBuilder(res.json), error: null };
}
