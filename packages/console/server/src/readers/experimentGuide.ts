import fs from "node:fs";
import path from "node:path";
import type {
  ExperimentGuide,
  ExperimentGuideEntry,
  GuideNote,
  GuideOverride,
  TradingMode,
} from "@console/shared";
import { meicRiskConfigPath, type ConsoleConfig } from "../config.js";
import { armColumnOf, readJson, str, withReadOnlyDb } from "./db.js";
import { registryFile, registryOf } from "./armStatus.js";

/**
 * What each experiment arm (flies) or risk profile (MEIC) is, what makes it different, and when it
 * ran — assembled from the three places that already know, rather than from prose written a second
 * time here.
 *
 *  - The module's own config notes. The suite documents its configs in their own data (`_note`,
 *    `_history_note`), so these are the module describing itself, not the console describing it.
 *  - The settings, reduced to the ones that actually distinguish. A plain diff against the base
 *    listed `entry_windows` for eleven of flies' twelve arms: true, and useless, since it separates
 *    them from nothing.
 *  - The ledger, for when it actually traded — the config says what something IS, only the book says
 *    whether it ever ran.
 */

/** The arm's own one-line summary and dates (docs/history/progress-queue-arms-plan.md (tag archive/docs-2026-11), phase 3): underscore
 *  keys, so documentation and never a setting. pmcc's `from` (a real setting: the arm starts entering
 *  then) is read as the start where no `_since` is written. */
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

function isoDate(v: unknown): string | null {
  return typeof v === "string" && ISO_DATE.test(v) ? v : null;
}

/** A date key's date: the value itself when it is one, else the first date its prose names. The
 *  deployed configs' 2026-10-12 retirements wrote `_retired` as prose ("Retired 2026-10-15 (…): …")
 *  before the cards read it, and that prose stays the arm's note (`collectNotes`). */
function dateIn(v: unknown): string | null {
  if (typeof v !== "string") return null;
  return isoDate(v) ?? v.match(/\b(\d{4}-\d{2}-\d{2})\b/)?.[1] ?? null;
}

export function armMeta(block: Record<string, unknown>): { summary: string | null; since: string | null; retiredOn: string | null } {
  const summary = typeof block["_summary"] === "string" && block["_summary"].trim() !== "" ? block["_summary"].trim() : null;
  return { summary, since: dateIn(block["_since"]) ?? isoDate(block["from"]), retiredOn: dateIn(block["_retired"]) };
}

/** Keys the card shows as fields rather than notes: the summary always, a date key only when it is
 *  a bare date -- one written as prose is a note too, and hiding it would lose what it says. */
function isMetaField(k: string, v: unknown): boolean {
  if (k === "_summary") return true;
  return (k === "_since" || k === "_retired") && isoDate(v) !== null;
}

function collectNotes(block: Record<string, unknown>): GuideNote[] {
  const notes: GuideNote[] = [];
  for (const [k, v] of Object.entries(block)) {
    if (isMetaField(k, v) || !k.startsWith("_") || typeof v !== "string" || v.trim() === "") continue;
    notes.push({ key: k.replace(/^_/, ""), text: v });
  }
  // `_note` is the definition and leads; the rest keep config order behind it.
  notes.sort((a, b) => Number(b.key === "note") - Number(a.key === "note"));
  return notes;
}

const SEP = "␟";

/**
 * The (key, value) pairs MOST siblings state identically — a house convention rather than a
 * distinguisher.
 *
 * Majority rather than unanimity, deliberately: one arm departing from the convention is precisely
 * what makes that departure interesting, and a unanimity test would let a single dissenter suppress
 * the convention for everybody else.
 */
function majorityValues(blocks: Array<[string, Record<string, unknown>]>): Map<string, string> {
  const shared = new Map<string, string>();
  if (blocks.length <= 2) return shared;
  const tally = new Map<string, number>();
  for (const [, b] of blocks) {
    for (const [k, v] of Object.entries(b)) {
      if (k.startsWith("_") || k === "enabled") continue;
      const id = `${k}${SEP}${JSON.stringify(v)}`;
      tally.set(id, (tally.get(id) ?? 0) + 1);
    }
  }
  for (const [id, n] of tally) {
    if (n * 2 <= blocks.length) continue;
    const cut = id.indexOf(SEP);
    shared.set(id.slice(0, cut), id.slice(cut + SEP.length));
  }
  return shared;
}

function buildOverrides(
  block: Record<string, unknown>,
  defaults: Record<string, unknown>,
  shared: Map<string, string>,
): GuideOverride[] {
  const out: GuideOverride[] = [];
  for (const [k, v] of Object.entries(block)) {
    if (k.startsWith("_") || k === "enabled") continue;
    const inDefaults = Object.prototype.hasOwnProperty.call(defaults, k);
    const encoded = JSON.stringify(v);
    out.push({
      key: k,
      value: v,
      fallback: inDefaults ? defaults[k] : null,
      inDefaults,
      // Kept and labelled rather than dropped: "width-5 sets wing_width 5, same as the default" is
      // the answer to why that arm shows no width, and silence would just look like a bug.
      matchesDefault: inDefaults && JSON.stringify(defaults[k]) === encoded,
      sharedByMostArms: shared.get(k) === encoded,
    });
  }
  return out;
}

interface LedgerRow {
  first: string;
  last: string;
  n: number;
}

function ledgerSpans(dbPath: string, table: string, dateColumn = "trade_date"): Map<string, LedgerRow> {
  return withReadOnlyDb<Map<string, LedgerRow>>(dbPath, new Map(), (db) => {
    const column = armColumnOf(db, table);
    const out = new Map<string, LedgerRow>();
    for (const r of db
      .prepare<[], Record<string, unknown>>(
        `SELECT ${column} AS k, MIN(${dateColumn}) AS first, MAX(${dateColumn}) AS last, COUNT(*) AS n
           FROM ${table} WHERE ${column} IS NOT NULL GROUP BY ${column}`,
      )
      .all()) {
      out.set(String(r["k"]), { first: str(r["first"]) ?? "", last: str(r["last"]) ?? "", n: Number(r["n"] ?? 0) });
    }
    return out;
  });
}

function measurementBreaks(dbPath: string): ExperimentGuide["breaks"] {
  return withReadOnlyDb<ExperimentGuide["breaks"]>(dbPath, [], (db) => {
    const cols = new Set(db.prepare<[], { name: string }>("PRAGMA table_info(measurement_breaks)").all().map((c) => c.name));
    if (cols.has("scope")) {
      // flies and MEIC: break_date, scope, kind, reason.
      return db
        .prepare<[], Record<string, unknown>>("SELECT break_date, scope, kind, reason FROM measurement_breaks ORDER BY break_date")
        .all()
        .map((r) => ({
          date: str(r["break_date"]) ?? "",
          scope: str(r["scope"]) ?? "*",
          kind: str(r["kind"]) ?? "",
          reason: str(r["reason"]) ?? "",
        }));
    }
    if (!cols.has("key")) return [];
    // The newer modules: break_date, key, old_value, new_value, note -- one changed setting a row.
    return db
      .prepare<[], Record<string, unknown>>(
        "SELECT break_date, key, old_value, new_value, note FROM measurement_breaks ORDER BY break_date",
      )
      .all()
      .map((r) => {
        const change = `${str(r["key"]) ?? "?"}: ${str(r["old_value"]) ?? "—"} → ${str(r["new_value"]) ?? "—"}`;
        const note = str(r["note"]);
        return { date: str(r["break_date"]) ?? "", scope: "*", kind: str(r["key"]) ?? "", reason: note ? `${change}. ${note}` : change };
      });
  });
}

/** Running first, then finished, then gone-from-config; each group in the config's own order. */
function order(entries: ExperimentGuideEntry[]): ExperimentGuideEntry[] {
  const rank = (e: ExperimentGuideEntry) => (e.removed ? 2 : e.enabled ? 0 : 1);
  return entries.sort((a, b) => rank(a) - rank(b));
}

/** A book the retired advisor loop ran beside its base (`advised:<name>`): history, never config. */
export function isAdvisedTag(name: string): boolean {
  return name.startsWith("advised:");
}

const ADVISED_SUMMARY =
  "A paper book the advisor's old experiment loop ran beside its base until the loop retired. Its rows stay as history.";

/**
 * Rows in the ledger that the config no longer mentions. Without these the guide silently omits
 * profiles the History tab still shows — MEIC's book carries four (`large-spx`, `small-xsp`, …)
 * that were removed from config months ago, and a reader meeting one has nowhere to look it up.
 */
function removedEntries(seen: Map<string, LedgerRow>, known: Set<string>): ExperimentGuideEntry[] {
  const out: ExperimentGuideEntry[] = [];
  for (const [name, row] of seen) {
    if (known.has(name)) continue;
    // A past advised book was never in the config, so it is retired history, not a config arm gone missing.
    const advised = isAdvisedTag(name);
    out.push({
      name,
      enabled: false,
      retired: advised,
      removed: !advised,
      summary: advised ? ADVISED_SUMMARY : null,
      since: null,
      retiredOn: null,
      notes: [],
      overrides: [],
      derived: [],
      firstSession: row.first,
      lastSession: row.last,
      positions: row.n,
    });
  }
  return out.sort((a, b) => (a.name < b.name ? -1 : 1));
}

// ---------------------------------------------------------------------------------------------
// flies — arms
// ---------------------------------------------------------------------------------------------

export function readFliesArmGuide(config: ConsoleConfig, mode: TradingMode): ExperimentGuide {
  const base: ExperimentGuide = {
    module: "flies",
    mode,
    unit: "arm",
    groupNotes: [],
    breaks: [],
    entries: [],
    configMissing: true,
  };
  const doc = readJson(config.paths.fliesConfig);
  if (doc === null) return base;

  const armsBlock = (doc["arms"] ?? {}) as Record<string, unknown>;
  const defaults = (doc["defaults"] ?? {}) as Record<string, unknown>;
  const dbPath = path.join(config.paths.fliesDir, mode === "live" ? "live_trades.db" : "paper_trades.db");
  const seen = ledgerSpans(dbPath, "fly_positions");

  const blocks = Object.entries(armsBlock).filter(
    ([n, v]) => !n.startsWith("_") && typeof v === "object" && v !== null,
  ) as Array<[string, Record<string, unknown>]>;
  const shared = majorityValues(blocks);

  const entries: ExperimentGuideEntry[] = blocks.map(([name, block]) => {
    const row = seen.get(name);
    const enabled = block["enabled"] === true;
    // Mirrors engine.select_center: `center_rule` if the arm sets one, else the arm's OWN NAME.
    // Without this the headline comparison is invisible — the `gex` arm carries no center_rule key,
    // so a pure config diff reports nothing separating it from `control` when the centring rule is
    // the whole experiment.
    const explicitRule = typeof block["center_rule"] === "string" ? block["center_rule"] : null;
    const centring = (explicitRule ?? name) === "gex" ? "GEX" : "ATM";
    const meta = armMeta(block);
    return {
      name,
      enabled,
      retired: !enabled && (row !== undefined || meta.retiredOn !== null),
      removed: false,
      ...meta,
      notes: collectNotes(block),
      overrides: buildOverrides(block, defaults, shared),
      derived: [
        {
          label: "centres on",
          value: centring,
          detail: explicitRule === null ? "from the arm's own name — no center_rule set" : "set by center_rule",
        },
      ],
      firstSession: row?.first ?? null,
      lastSession: row?.last ?? null,
      positions: row?.n ?? 0,
    };
  });

  return {
    ...base,
    configMissing: false,
    groupNotes: collectNotes(armsBlock),
    breaks: measurementBreaks(dbPath),
    entries: order([
      ...entries,
      ...removedEntries(seen, new Set(entries.map((e) => e.name))),
    ]),
  };
}

// ---------------------------------------------------------------------------------------------
// MEIC — risk profiles
// ---------------------------------------------------------------------------------------------

export function readMeicProfileGuide(config: ConsoleConfig, mode: TradingMode): ExperimentGuide {
  const base: ExperimentGuide = {
    module: "meic",
    mode,
    unit: "risk profile",
    groupNotes: [],
    breaks: [],
    entries: [],
    configMissing: true,
  };
  const doc = readJson(meicRiskConfigPath(config));
  if (doc === null) return base;

  const profiles = (doc["profiles"] ?? {}) as Record<string, unknown>;
  // Unlike flies, a profile states every parameter rather than overriding a `defaults` block, so
  // the base values come from the module's own config and the majority rule does most of the work.
  const moduleConfig = readJson(path.join(config.paths.cherrypick, "config", "meic.json")) ?? {};
  const dbPath = path.join(config.paths.meicDir, mode === "live" ? "meic_trades.db" : "paper_trades.db");
  const seen = ledgerSpans(dbPath, "ic_trades");

  const blocks = Object.entries(profiles).filter(
    ([n, v]) => !n.startsWith("_") && typeof v === "object" && v !== null,
  ) as Array<[string, Record<string, unknown>]>;
  const shared = majorityValues(blocks);

  const entries: ExperimentGuideEntry[] = blocks.map(([name, block]) => {
    const row = seen.get(name);
    const enabled = block["enabled"] === true;
    const meta = armMeta(block);
    return {
      name,
      enabled,
      retired: !enabled && (row !== undefined || meta.retiredOn !== null),
      removed: false,
      ...meta,
      notes: collectNotes(block),
      overrides: buildOverrides(block, moduleConfig, shared),
      derived: [],
      firstSession: row?.first ?? null,
      lastSession: row?.last ?? null,
      positions: row?.n ?? 0,
    };
  });

  // The notes describing the profile set live at the root here, not inside `profiles`.
  const groupNotes = [...collectNotes(doc), ...collectNotes(profiles)];

  return {
    ...base,
    configMissing: false,
    groupNotes,
    breaks: measurementBreaks(dbPath),
    entries: order([
      ...entries,
      ...removedEntries(seen, new Set(entries.map((e) => e.name))),
    ]),
  };
}

// ---------------------------------------------------------------------------------------------
// The book modules -- calendars, pmcc, curve, contango, bwb (paper)
// ---------------------------------------------------------------------------------------------

/** Each book module's ledger: one positions table, an `arm` column, the session it entered. */
export const BOOK_MODULES = {
  calendars: { table: "dc_positions", dir: "calendarsDir", baseKey: "base_book" },
  pmcc: { table: "pmcc_positions", dir: "pmccDir", baseKey: "base_book" },
  curve: { table: "curve_positions", dir: "curveDir", baseKey: "base_book" },
  contango: { table: "contango_positions", dir: "contangoDir", baseKey: "base_arm" },
  bwb: { table: "bwb_positions", dir: "bwbDir", baseKey: "base_book" },
} as const;

export type BookModule = keyof typeof BOOK_MODULES;

export function isBookModule(m: string): m is BookModule {
  return Object.prototype.hasOwnProperty.call(BOOK_MODULES, m);
}

export function readBookGuide(config: ConsoleConfig, module: BookModule): ExperimentGuide {
  const spec = BOOK_MODULES[module];
  const base: ExperimentGuide = {
    module,
    mode: "paper",
    unit: "arm",
    groupNotes: [],
    breaks: [],
    entries: [],
    configMissing: true,
  };
  const doc = readJson(registryFile(config, module));
  if (doc === null) return base;
  const registry = registryOf(doc);
  const defaults = (doc["defaults"] ?? {}) as Record<string, unknown>;
  const dbPath = path.join(config.paths[spec.dir], "paper_trades.db");
  const seen = ledgerSpans(dbPath, spec.table, "entry_session");
  const blocks = Object.entries(registry).filter(
    ([n, v]) => !n.startsWith("_") && typeof v === "object" && v !== null,
  ) as Array<[string, Record<string, unknown>]>;
  const shared = majorityValues(blocks);
  const entries: ExperimentGuideEntry[] = blocks.map(([name, block]) => {
    const row = seen.get(name);
    const meta = armMeta(block);
    // These modules default an arm to enabled (each engine reads `enabled` with a true default).
    // Status is what the loop obeys; a `_retired` date is shown, never read as the switch.
    const enabled = block["enabled"] !== false;
    return {
      name,
      enabled,
      retired: !enabled && (row !== undefined || meta.retiredOn !== null),
      removed: false,
      ...meta,
      notes: collectNotes(block),
      overrides: buildOverrides(block, defaults, shared),
      derived: [],
      firstSession: row?.first ?? null,
      lastSession: row?.last ?? null,
      positions: row?.n ?? 0,
    };
  });
  return {
    ...base,
    configMissing: false,
    groupNotes: collectNotes(registry),
    breaks: measurementBreaks(dbPath),
    entries: order([
      ...entries,
      ...removedEntries(seen, new Set(entries.map((e) => e.name))),
    ]),
  };
}
