/**
 * The suite review: read the fact sets, render nothing new.
 *
 * This reader deliberately does almost no arithmetic. `packages/review` writes one versioned JSON
 * per session and every surface is supposed to read *that* — the alternative is what this console
 * already did once with `services/report.ts`, a hand-copied port of the orchestrator's per-schema
 * P&L rules whose own docstring flagged them as "copied exactly", and which had already drifted
 * (the orchestrator reads flies from `fly_positions`, that port reads `fly_books`).
 *
 * So: parse, shape for the page, and pass through. The one derived figure is the all-time roll-up,
 * which is a SUM OF THE FACT SETS rather than a fresh pass over the ledgers. That means its depth
 * is exactly what has been built — currently 2026-07-10 onward — and the payload states the range
 * it covers so the number is never read as all-of-history when it is not.
 *
 * Fact-set fields are read defensively: the artifact is versioned and will gain fields, and a
 * console that throws on an unfamiliar shape would take the page down for an additive change.
 */

import fs from "node:fs";
import path from "node:path";
import { meicSetApartGroup } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { num, suiteEra, obj as rec } from "./db.js";

export interface ReviewArm {
  arm: string;
  closed: number;
  net: number;
  wins: number;
  capitalAtRisk: number | null;
  onMaxRisk: number | null;
  /** The centring rule, when every entry used one — the tell for an arm that collapsed into another. */
  centredBy: string | null;
}

/** A group of arms the module's row leaves out (MEIC's `control` and `advised:*`, fact set v11), on a line of its own. */
export interface ReviewSetApart {
  group: string;
  arms: string[];
  closed: number;
  net: number;
  wins: number;
  capitalAtRisk: number | null;
  onMaxRisk: number | null;
}

export interface ReviewModule {
  module: string;
  ok: boolean;
  reason: string | null;
  loopTicked: boolean | null;
  iterations: number | null;
  errors: number | null;
  /** The row's figures, closed through events: the module's, or where it sets arms apart its pooled arms' alone. */
  closed: number;
  net: number;
  gross: number;
  cost: number;
  wins: number;
  capitalAtRisk: number | null;
  onMaxRisk: number | null;
  n: number | null;
  /** Independent (session, symbol) events -- the fact set's `sample.effective_n`, which is not the
   *  regime cuts' `effective_n` despite the shared key. */
  events: number | null;
  /** Every trade was one market event -- stamped by the writer (`sample.single_event`). */
  singleEvent: boolean;
  /** null = the module does not track breaks at all, which is weaker than an empty list. */
  breaks: string[] | null;
  suspectedBreak: { ratio: number; trades: number; trailingMedian: number } | null;
  expectedBasis: string | null;
  expected: number | null;
  observed: number | null;
  carriedPositions: number;
  carriedCapital: number | null;
  carriedCapitalUnknown: number;
  arms: ReviewArm[];
  /** What the row leaves out, one line a group that traded; empty where nothing was set apart. */
  setApart: ReviewSetApart[];
}

export interface ReviewSession {
  session: string;
  status: string;
  factVersion: number | null;
  generatedAt: string | null;
  modules: ReviewModule[];
  /** The narrative, if one has been written. Interpretation — never mixed into the numbers above. */
  note: string | null;
}

export interface ReviewPayload {
  sessions: string[];
  current: ReviewSession | null;
  /**
   * Era totals — the sum of fact sets from the suite's declared era (`data_epoch`) onward.
   *
   * This was `allTime` until 2026-08-21: a sum over every artifact ever built. The advisor-era
   * cutover retired every hand-designed arm at that boundary, so a total pooled across it reads as
   * one experiment when it is really two incomparable ones. `eraFrom` names the boundary on the
   * payload so the page can say what the number covers; a null `eraFrom` (no declared epoch) falls
   * back to everything, labeled accordingly.
   */
  era: {
    eraFrom: string | null;
    eraNote: string | null;
    sessions: number;
    from: string | null;
    to: string | null;
    netByModule: Record<string, number>;
    closedByModule: Record<string, number>;
    /** Per-module per-session nets in session order — the sparkline series. Same pass as the
     *  totals above, so the line and the tile it sits under cannot disagree. */
    trendByModule: Record<string, Array<{ session: string; net: number }>>;
    /** Suite net per session (every readable module summed) — the Overview calendar strip's
     *  series. A session with no readable module is ABSENT, never a zero day. */
    suiteDaily: Array<{ session: string; net: number; closed: number }>;
  };
}

function readFacts(dir: string, session: string): Record<string, unknown> | null {
  try {
    return JSON.parse(fs.readFileSync(path.join(dir, `eod-${session}.json`), "utf-8"));
  } catch {
    return null;
  }
}

function readNote(dir: string, session: string): string | null {
  try {
    return fs.readFileSync(path.join(dir, `eod-${session}.note.md`), "utf-8");
  } catch {
    return null;
  }
}

export function listSessions(config: ConsoleConfig): string[] {
  try {
    return fs
      .readdirSync(config.paths.reviewDir)
      .filter((f) => f.startsWith("eod-") && f.endsWith(".json"))
      .map((f) => f.slice(4, -5))
      .sort();
  } catch {
    return [];
  }
}

function shapeArms(byArm: Record<string, unknown>): ReviewArm[] {
  return Object.entries(byArm)
    .map(([arm, raw]) => {
      const g = rec(raw);
      const ret = rec(g["return"]);
      return {
        arm,
        closed: num(g["closed"]) ?? 0,
        net: num(g["net"]) ?? 0,
        wins: num(g["wins"]) ?? 0,
        capitalAtRisk: num(ret["capital_at_risk"]),
        onMaxRisk: num(ret["on_max_risk"]),
        centredBy: typeof g["centred_by"] === "string" ? (g["centred_by"] as string) : null,
      };
    })
    .sort((a, b) => b.net - a.net);
}

function shapeModule(name: string, raw: unknown): ReviewModule {
  const m = rec(raw);
  if (m["ok"] !== true) {
    return {
      module: name,
      ok: false,
      reason: typeof m["reason"] === "string" ? (m["reason"] as string) : "unreadable",
      loopTicked: null,
      iterations: null,
      errors: null,
      closed: 0,
      net: 0,
      gross: 0,
      cost: 0,
      wins: 0,
      capitalAtRisk: null,
      onMaxRisk: null,
      n: null,
      events: null,
      singleEvent: false,
      breaks: null,
      suspectedBreak: null,
      expectedBasis: null,
      expected: null,
      observed: null,
      carriedPositions: 0,
      carriedCapital: null,
      carriedCapitalUnknown: 0,
      arms: [],
      setApart: [],
    };
  }
  // A module that sets arms apart (MEIC, #1762) shows its pooled arms in the row, so the row's net and
  // its return on risk are of the same trades, and each group left out on a line of its own.
  const lines = grouping(name, m);
  const pooled = lines?.pooled ?? null;
  const results = pooled ?? rec(m["results"]);
  const ret = rec(pooled === null ? m["return"] : pooled["return"]);
  const sample = rec(m["sample"]);
  // A set before v11 records no events for its arms alone (`sumArms` knows only the count), so its row
  // takes the session's own: MEIC's arms trade the same symbols on the same session as the rest.
  const rowSample = pooled === null ? sample : { ...sample, ...rec(pooled["sample"]) };
  const health = rec(m["health"]);
  const expected = rec(m["expected_vs_observed"]);
  const carried = rec(m["carried_overnight"]);
  const suspected = rec(sample["suspected_break"]);

  return {
    module: name,
    ok: true,
    reason: null,
    loopTicked: typeof health["loop_ticked"] === "boolean" ? (health["loop_ticked"] as boolean) : null,
    iterations: num(health["iterations"]),
    errors: num(health["errors"]),
    closed: num(results["closed"]) ?? 0,
    net: num(results["net"]) ?? 0,
    gross: num(results["gross"]) ?? 0,
    cost: num(results["cost"]) ?? 0,
    wins: num(results["wins"]) ?? 0,
    capitalAtRisk: num(ret["capital_at_risk"]),
    onMaxRisk: num(ret["on_max_risk"]),
    n: num(rowSample["n"]),
    events: num(rowSample["effective_n"]),
    // The writer's flag since 2026-09-24. Sets written before it carry none; for those the same
    // exactly-one-event rule is applied here, so the picker's older sessions keep their chip.
    singleEvent: typeof rowSample["single_event"] === "boolean" ? rowSample["single_event"] : num(rowSample["effective_n"]) === 1,
    // Preserve null-vs-empty: null means the module tracks no breaks at all.
    breaks: Array.isArray(sample["breaks"]) ? (sample["breaks"] as string[]) : null,
    suspectedBreak: num(suspected["ratio"])
      ? {
          ratio: num(suspected["ratio"]) as number,
          trades: num(suspected["trades"]) ?? 0,
          trailingMedian: num(suspected["trailing_median_trades"]) ?? 0,
        }
      : null,
    expectedBasis: typeof expected["basis"] === "string" ? (expected["basis"] as string) : null,
    expected: num(expected["expected"]),
    observed: num(expected["observed"]),
    carriedPositions: num(carried["positions"]) ?? 0,
    carriedCapital: num(carried["capital_at_risk"]),
    // How many carried positions the capital total leaves out for want of a recorded capital. Absent
    // on sets written before 2026-09-24, which folded those in as 0.0 -- read as 0 there.
    carriedCapitalUnknown: num(carried["capital_unknown"]) ?? 0,
    // `by_arm` from fact_version 8, `by_profile` in every set written before it. The console
    // renders old sessions from the picker, so both spellings are read here for good.
    arms: shapeArms(rec(m["by_arm"] ?? m["by_profile"])),
    setApart: shapeSetApart(lines?.setApart ?? {}),
  };
}

function shapeSetApart(lines: Record<string, unknown>): ReviewSetApart[] {
  return Object.entries(lines).map(([group, raw]) => {
    const g = rec(raw);
    const ret = rec(g["return"]);
    return {
      group,
      arms: Array.isArray(g["arms"]) ? (g["arms"] as unknown[]).filter((a): a is string => typeof a === "string") : [],
      closed: num(g["closed"]) ?? 0,
      net: num(g["net"]) ?? 0,
      wins: num(g["wins"]) ?? 0,
      capitalAtRisk: num(ret["capital_at_risk"]),
      onMaxRisk: num(ret["on_max_risk"]),
    };
  });
}

type Block = Record<string, unknown>;

/** Arm rows added into one line in the fact set's shape: the money, the capital and its return on risk. */
function sumArms(rows: Block[]): Block {
  // To the cent, as the fact set rounds its own sums.
  const cents = (v: number) => Math.round(v * 100) / 100;
  const total = (k: string) => cents(rows.reduce((a, g) => a + (num(g[k]) ?? 0), 0));
  const capitals = rows.map((g) => num(rec(g["return"])["capital_at_risk"])).filter((c): c is number => c !== null);
  const net = total("net");
  const capital = capitals.length > 0 ? cents(capitals.reduce((a, c) => a + c, 0)) : null;
  return {
    closed: total("closed"),
    gross: total("gross"),
    cost: total("cost"),
    net,
    wins: total("wins"),
    losses: total("losses"),
    return: { capital_at_risk: capital, on_max_risk: capital ? net / capital : null },
    sample: { n: total("closed") },
  };
}

/**
 * A module's pooled arms and the groups set apart from them (#1738, #1762), or null where it sets none
 * apart. From fact set v11 the set says so (`pooled`, `set_apart`). An older MEIC set pooled every arm
 * into its `results` and `return`, so its lines are added up here from its arm rows (`by_arm`, or
 * `by_profile` before v8) through `meicSetApartGroup`, and its row, the era and the suite report
 * (`services/report.ts`) read the arms alone too.
 */
export function grouping(name: string, m: Block): { pooled: Block; setApart: Block } | null {
  if (m["pooled"] !== undefined) return { pooled: rec(m["pooled"]), setApart: rec(m["set_apart"]) };
  const armRows = m["by_arm"] ?? m["by_profile"];
  if (name !== "meic" || armRows === undefined) return null;
  const pooled: Block[] = [];
  const groups = new Map<string, Array<[string, Block]>>();
  for (const [arm, raw] of Object.entries(rec(armRows))) {
    const group = meicSetApartGroup(arm);
    if (group === null) pooled.push(rec(raw));
    else groups.set(group, [...(groups.get(group) ?? []), [arm, rec(raw)]]);
  }
  const setApart: Block = {};
  for (const [group, rows] of [...groups.entries()].sort()) {
    setApart[group] = { arms: rows.map(([arm]) => arm).sort(), ...sumArms(rows.map(([, g]) => g)) };
  }
  return { pooled: sumArms(pooled), setApart };
}

/** A module's net and closed count for one session of the era: its pooled arms' where it sets some apart, as its row is. */
function eraFigures(name: string, m: Block): { net: number; closed: number } {
  const totals = grouping(name, m)?.pooled ?? rec(m["results"]);
  return { net: num(totals["net"]) ?? 0, closed: num(totals["closed"]) ?? 0 };
}

export function readReview(config: ConsoleConfig, session?: string): ReviewPayload {
  const dir = config.paths.reviewDir;
  const sessions = listSessions(config);
  const chosen = session && sessions.includes(session) ? session : sessions[sessions.length - 1];

  let current: ReviewSession | null = null;
  if (chosen) {
    const facts = readFacts(dir, chosen);
    if (facts) {
      const modules = rec(facts["modules"]);
      current = {
        session: chosen,
        status: typeof facts["status"] === "string" ? (facts["status"] as string) : "unknown",
        factVersion: num(facts["fact_version"]),
        generatedAt: typeof facts["generated_at"] === "string" ? (facts["generated_at"] as string) : null,
        modules: Object.keys(modules).map((name) => shapeModule(name, modules[name])),
        note: readNote(dir, chosen),
      };
    }
  }

  // Era totals are a sum of the artifacts, never a fresh pass over the ledgers — so they cannot
  // disagree with the per-session view. Bounded to the declared era (data_epoch): the advisor-era
  // cutover retired every hand-designed arm at 2026-08-21, and pooling across that boundary reads
  // as one experiment when it is really two incomparable ones.
  const era = suiteEra(config.paths.orchestratorConfig);
  const eraSessions = era.from === null ? sessions : sessions.filter((s) => era.from !== null && s >= era.from);
  const netByModule: Record<string, number> = {};
  const closedByModule: Record<string, number> = {};
  // The per-session series come out of the SAME pass as the totals, so a sparkline and the tile it
  // sits under can never disagree, and reading them costs no extra artifact reads.
  const trendByModule: Record<string, Array<{ session: string; net: number }>> = {};
  const suiteDaily: Array<{ session: string; net: number; closed: number }> = [];
  for (const s of eraSessions) {
    const facts = readFacts(dir, s);
    if (!facts) continue;
    const modules = rec(facts["modules"]);
    let dayNet = 0;
    let dayClosed = 0;
    let dayReadable = false;
    for (const [name, raw] of Object.entries(modules)) {
      const m = rec(raw);
      if (m["ok"] !== true) continue;
      const { net, closed } = eraFigures(name, m);
      netByModule[name] = (netByModule[name] ?? 0) + net;
      closedByModule[name] = (closedByModule[name] ?? 0) + closed;
      (trendByModule[name] ??= []).push({ session: s, net: Math.round(net * 100) / 100 });
      dayNet += net;
      dayClosed += closed;
      dayReadable = true;
    }
    // A session where nothing was readable is left OUT of the suite series rather than pushed as a
    // zero day — the page's own null-is-not-zero rule applied to the series, so a broken artifact
    // reads as a gap in the strip and never as a flat day.
    if (dayReadable) {
      suiteDaily.push({ session: s, net: Math.round(dayNet * 100) / 100, closed: dayClosed });
    }
  }

  return {
    sessions,
    current,
    era: {
      eraFrom: era.from,
      eraNote: era.note,
      sessions: eraSessions.length,
      from: eraSessions[0] ?? null,
      to: eraSessions[eraSessions.length - 1] ?? null,
      netByModule,
      closedByModule,
      trendByModule,
      suiteDaily,
    },
  };
}
