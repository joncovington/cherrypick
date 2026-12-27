import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { EarningsHeldTrade, EarningsToday } from "@console/shared";
import { EarningsTodayCards } from "../src/pages/Earnings/EarningsToday";
import { armWords, clock12, clockSteps, costShare, spread, trackOf, waitingWords } from "../src/lib/earningsToday";

/** Earnings' today tab on the made-up states `pnpm state-preview` draws. */
const state = (name: string): EarningsToday =>
  (
    JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "tools", "states", `earnings-today-${name}.json`), "utf-8")) as {
      api: Record<string, EarningsToday>;
    }
  ).api["/api/earnings/today"]!;

const html = (t: EarningsToday) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <EarningsTodayCards t={t} />
      </MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const text = (t: EarningsToday) =>
  html(t)
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");

const busy = state("busy");
const quiet = state("quiet");
const scanned = state("scanned");

describe("a session with trades", () => {
  const out = text(busy);

  it("adds up from entries to net, slippage on its own line, and says what costs took", () => {
    expect(out).toContain("+$58.91 net 6 of 8 trades won, after every cost");
    expect(out).toContain(
      "Entries +$1,591.00 Exits -$1,412.00 Gross +$179.00 Fees -$35.84 Settlement fees $0.00 Slippage -$84.25 Net +$58.91",
    );
    expect(out).toContain("67% of the gross");
  });

  it("counts only the reports with both moves, and says how many were left out", () => {
    expect(out).toContain("1 of 3 moved more than expected");
    expect(out).toContain("1 move n/r");
    expect(html(busy)).toContain("NORV: expected 8.4% either way, moved -11.9%");
    expect(html(busy)).toContain("ZEPH: expected not recorded, moved +1.4%");
  });

  it("marks the set-apart arms, and draws a held trade between its stop and its target", () => {
    expect(out).toContain("Iron condor, protects breakeven 3 2 set apart -$187.60");
    expect(html(busy)).toContain("between stop -$66.00 and target +$66.00");
    expect(html(busy)).toContain("between most it can lose -$115.00 and target +$135.00");
    expect(out).toContain("target reached, quotes too wide");
  });

  it("never promises tonight's names", () => {
    expect(out).toContain("3 of 4 passed the morning check screened again on live prices at 3:35 PM, so none is certain");
  });

  it("says the screen is running rather than what it has reached", () => {
    const out = text({ ...busy, tonight: { ...busy.tonight!, scanning: true } });
    expect(out).toContain("screening now");
    expect(out).toContain("being screened again on live prices now");
  });

  it("shows entering's fees and slippage on lines of their own", () => {
    expect(out).toContain("Entry fees -$11.52 Entry slippage -$21.55");
  });

  it("names the whole window in the total row when not every trade is listed", () => {
    const cut = { ...busy, closed: { ...busy.closed, rows: busy.closed.rows.slice(0, 2) } };
    expect(text(cut)).toContain("newest 2 shown");
    expect(text(cut)).toContain("All 8");
  });
});

describe("a quiet day", () => {
  const out = text(quiet);

  it("says nothing closed, and links to the last day that did", () => {
    expect(out).toContain("Nothing closed today The last trades closed on Mon, Dec 21.");
    expect(html(quiet)).toContain('href="/earnings/summary?day=2026-12-21"');
    expect(out).toContain("Nothing is open");
    expect(out).not.toContain("How did it go?");
    expect(out).not.toContain("What closed, and why?");
  });

  it("says nothing of what is open or coming on a past day", () => {
    const past = text({ ...busy, current: false, open: null, clock: null, tonight: null });
    for (const gone of ["Held now", "Today's clock", "Reporting before", "Still open"]) expect(past).not.toContain(gone);
  });

  it("leaves the open count out of a past window, and does not call a trade open that closed on another day", () => {
    const past = { ...busy, current: false, open: null, clock: null, tonight: null };
    const arms = busy.arms.map((a) => ({ ...a, open: null }));
    const moves = busy.moves.map((m) => ({ ...m, net: null, open: 0 }));
    const out = text({ ...past, arms, moves });
    expect(html({ ...past, arms })).toContain("open now is not part of this window");
    expect(out).toContain("another day");
    expect(out).not.toMatch(/% open /);
  });

  it("says the calendar could not be read rather than that the market is closed", () => {
    expect(text({ ...quiet, tradingDay: null, clock: null, nextSession: null })).toContain("The market calendar could not be read");
    expect(text({ ...quiet, tradingDay: false, clock: null })).toContain("The market is closed today");
  });
});

describe("a losing day, after the scan", () => {
  const out = text(scanned);

  it("does not draw a share of a gross that was a loss", () => {
    expect(out).toContain("Costs added to the loss $58.90");
    expect(out).not.toContain("of the gross");
  });

  it("holds the sum back while a trade has no price", () => {
    expect(out).toContain("1 not priced");
    expect(out).toContain("n/r net at the last price");
    expect(out).toContain("a quote is missing, no usable price");
  });

  it("reads what the scan did once it has run", () => {
    expect(out).toContain("2 of 23 screened names entered ARDO, QUIL");
    expect(out).toContain("Too little volume 12");
    expect(out).not.toContain("passed the morning check");
  });
});

describe("the words and sums behind it", () => {
  it("names an arm in words", () => {
    expect(armWords("strat_test:directional_credit_spread")).toBe("Credit spread");
    expect(armWords("filtered:iron_fly")).toBe("Filtered iron fly");
    expect(armWords("exit:hold-3:expected_move_butterfly")).toBe("Butterfly, held 3 sessions");
    expect(armWords("advised:trial-a:iron_fly")).toBe("Iron fly, trial a");
  });

  it("writes times on a twelve-hour clock", () => {
    expect(["09:40", "12:20", "15:35", "00:05"].map(clock12)).toEqual(["9:40 AM", "12:20 PM", "3:35 PM", "12:05 AM"]);
  });

  it("runs one step at a time, and none before the open or after the close", () => {
    const states = (now: string) => clockSteps({ ...busy.clock!, now }).map((s) => s.state);
    expect(states("08:00")).toEqual(["ahead", "ahead", "ahead", "ahead", "ahead"]);
    expect(states("09:40")).toEqual(["done", "now", "ahead", "ahead", "ahead"]);
    expect(states("15:58")).toEqual(["done", "done", "done", "done", "now"]);
    expect(states("16:00")).toEqual(["done", "done", "done", "done", "done"]);
  });

  it("places a trade by its gross, clamped to the line, and draws none without both ends", () => {
    const x: EarningsHeldTrade = { ...busy.open!.trades[0]!, entryCash: 100, closeNow: -75, stop: -50, target: 50, maxLoss: 400 };
    expect(trackOf(x)).toEqual({ floor: -50, isStop: true, target: 50, at: 75, zero: 50 });
    expect(trackOf({ ...x, closeNow: -300 })!.at).toBe(0);
    expect(trackOf({ ...x, closeNow: null })!.at).toBeNull();
    expect(trackOf({ ...x, stop: null })).toMatchObject({ floor: -400, isStop: false });
    expect(trackOf({ ...x, target: null })).toBeNull();
  });

  it("has a cost share only of a gain, and spreads dates end to end", () => {
    expect(costShare({ ...busy.money, gross: 100, costs: 120 })).toBe(120);
    expect(costShare({ ...busy.money, gross: -100, costs: 20 })).toBeNull();
    expect(spread(16, 4)).toEqual([0, 5, 10, 15]);
    expect(spread(2, 4)).toEqual([0, 1]);
    expect(waitingWords({ reason: "new_rule", gate: "new_gate" })).toBe("new rule, new gate");
  });
});
