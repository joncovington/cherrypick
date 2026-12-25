/**
 * The summary slide's one read, checked against the ledger it reads — the reconciliation identity
 * the slide's design promises: the hero's money is the SUM OF THE ARMS' rows, to the cent, over
 * every window, the set-apart arms (control and the advised arms, #1738) each on their own line and
 * never in the hero; and the hero itself agrees with `readMeic`'s own totals for the same window (the
 * shape the history table shows), because two readers answering one question differently is the
 * failure this endpoint exists to prevent.
 *
 * Skipped when no paper ledger exists locally, like every mirror test in this suite.
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";

import { meicSetApartGroup } from "@console/shared";
import { loadConfig } from "../src/config.js";
import { readMeic, readMeicSummary } from "../src/readers/meic.js";

const LEDGER = path.join(os.homedir(), ".cherrypick", "data", "meic", "paper_trades.db");
const available = fs.existsSync(LEDGER);

// Real-ledger reads: each summary is several full scans of the paper ledger, so under the suite's
// parallel load these tests get more than vitest's 5 s default.
describe.skipIf(!available)("readMeicSummary reconciles", { timeout: 30_000 }, () => {
  const config = loadConfig();

  // One test per window, so each has the whole limit: the long windows scan the ledger for seconds each.
  it.each(["day", "week", "month", "year", "all"] as const)(
    "hero equals the sum of the arms it pools, and the set-apart lines the rest, over the window: %s",
    (range) => {
      const s = readMeicSummary(config, "paper", { symbol: null, profile: null, era: null }, range, null, 1);
      const cents = (rows: Array<{ net: number }>) => Math.round(rows.reduce((sum, a) => sum + a.net, 0) * 100);
      expect(cents(s.arms.filter((a) => meicSetApartGroup(a.arm) === null))).toBe(Math.round(s.hero.net * 100));
      for (const line of s.setApart ?? []) {
        expect(cents(s.arms.filter((a) => meicSetApartGroup(a.arm) === line.group))).toBe(Math.round(line.net * 100));
      }
    },
  );

  it("hero agrees with readMeic's totals for the same day window", () => {
    const s = readMeicSummary(config, "paper", { symbol: null, profile: null, era: null }, "day", null, 1);
    if (s.window.from === null) return; // no resolved session — nothing to compare
    const m = readMeic(config, "paper", {
      ...{ symbol: null, profile: null, era: null },
      day: null,
      from: s.window.from,
      to: s.window.to,
      outcome: "all",
      view: "history",
      reason: null,
      search: "",
      limit: 1,
      offset: 0,
    });
    expect(s.hero.net).toBe(m.totals.net);
    expect(s.hero.gross).toBe(m.totals.gross);
    expect(s.hero.fees).toBe(m.totals.fees);
    expect(s.hero.settlement).toBe(m.totals.settlementFees);
    expect(s.hero.trades).toBe(m.totals.trades);
  });

  it("return on risk equals the review fact set's on_max_risk for the same session", () => {
    // The review artifact is the validated derivation (core.ledgers._meic_closed._capital);
    // the mirror is checked against it where their windows coincide: the "day" range resolves
    // to the review artifact's own session whenever the review has written one for it.
    const s = readMeicSummary(config, "paper", { symbol: null, profile: null, era: null }, "day", null, 1);
    if (s.window.from === null || s.window.from !== s.window.to) return; // open window — nothing to compare
    const dir = path.join(os.homedir(), ".cherrypick", "data", "review");
    let raw: string;
    try {
      raw = fs.readFileSync(path.join(dir, `eod-${s.window.from}.json`), "utf-8");
    } catch {
      return; // the review has not written this session — the mirror stands on the SQL identity
    }
    const facts = JSON.parse(raw) as Record<string, unknown>;
    const mod = (facts["modules"] ?? {}) as Record<string, unknown>;
    const meic = mod["meic"] as Record<string, unknown> | undefined;
    if (meic === undefined || meic["ok"] !== true) return;
    // Both are the arms' own from fact set v11 (#1762), which marks it with `pooled`: a set written
    // before it pooled control and the advised arms into MEIC's return, as the hero does not (#1738).
    if (meic["pooled"] === undefined) return;
    const ret = meic["return"] as Record<string, unknown> | undefined;
    const onMax = ret?.["on_max_risk"];
    if (typeof onMax !== "number") return;
    // The comparison is in whole parts per ten-thousand: the artifact rounds to 6dp, the gauge
    // to 0.1% — both are the same number underneath, and neither side is the other's authority.
    expect(s.returnOnRisk.rorRawPct).toBeCloseTo(onMax * 100, 4);
    const cap = ret?.["capital_at_risk"];
    if (typeof cap === "number") expect(s.returnOnRisk.capitalAtRisk).toBe(cap);
  });

  it("the refusal ledger's parts account for every evaluation", () => {
    const s = readMeicSummary(config, "paper", { symbol: null, profile: null, era: null }, "all", null, 1);
    const outcomeSum = s.evaluations.outcomes.reduce((sum, o) => sum + o.n, 0);
    expect(outcomeSum).toBe(s.evaluations.refused);
    expect(s.evaluations.filled + s.evaluations.refused).toBe(s.evaluations.evaluated);
  });
});
