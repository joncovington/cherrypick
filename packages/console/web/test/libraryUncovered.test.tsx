import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { LibraryFix, LibraryUncoveredBoard } from "@console/shared";
import { UncoveredList, fixWords } from "../src/pages/Backtest/LibraryUncovered";

/** Library › Not covered: each refused candidate as it stands now, each need with its fixes. Read only.
 * Every name, span and count here is invented. */

const html = (board: LibraryUncoveredBoard) => renderToString(<UncoveredList board={board} />).replace(/<!--\s*-->/g, "");

const FIXES: LibraryFix[] = [
  {
    kind: "add_to_full_set",
    symbol: "ZZZ",
    spends_vendor: true,
    estimate: { from: "2025-12-08", requests: { sessions: 250, near: 500, zero: 250 }, cap_sessions: 300, within_cap: true },
  },
  { kind: "nearest_store", source: "own-intraday", first: "2026-10-01", last: "2026-12-07", why: "recording began" },
  { kind: "monthly_candidate", source: "store-m", first: "2020-01-02", through: "2026-12-07", why: "monthlies are covered" },
  { kind: "no_store", why: "none of our stores holds its expiries at 1m" },
  { kind: "none_known" },
];

const BOARD: LibraryUncoveredBoard = {
  candidates: [
    {
      batch: "2612080306",
      candidate: "c15",
      task: 811,
      failure: "open",
      state: "not_covered",
      title: "Weekly straddle",
      symbol: "ZZZ",
      window: ["2025-12-08", "2026-12-07"],
      needs: [{ field: "chain", expiry: "all", cadence: "1m", why: null, nearest: null, monthly: null, fixes: FIXES }],
    },
    { batch: "2612080242", candidate: "c1", task: 790, failure: "dismissed", state: "covered", title: "Morning condor" },
  ],
  errors: [],
};

describe("the not-covered review", () => {
  it("renders one line per fix, each kind in its own words", () => {
    const out = html(BOARD);
    for (const f of FIXES) expect(out).toContain(`data-fix="${f.kind}"`);
    expect(out).toContain("about 750 vendor requests over 250 sessions from 2025-12-08, within one click");
    expect(out).toContain("Nearest store: own-intraday holds 2026-10-01 to 2026-12-07 (recording began)");
    expect(out).toContain("a monthly-expiry version would be a new candidate");
    expect(out).toContain("No store holds it: none of our stores holds its expiries at 1m");
    expect(out).toContain("No fix known");
    expect(out).toContain("chain (all) at 1m");
  });

  it("names a licensed store that holds the monthlies as licensed", () => {
    const licensed = fixWords({ kind: "monthly_candidate", source: "vendor-mid-spy", first: null, through: null, licensed: true, why: "" });
    expect(licensed).toContain("covered by the licensed store vendor-mid-spy");
    const own = fixWords({ kind: "monthly_candidate", source: "dolt-chains", first: null, through: null, why: "" });
    expect(own).toContain("covered by dolt-chains");
  });

  it("says a covered candidate is queued again at the next requeue, and offers no button", () => {
    const out = html(BOARD);
    expect(out).toContain("covered now: queued again at the next requeue");
    expect(out).toContain("dismissed");
    expect(out).not.toContain("<button");
  });

  it("lists an add-to-full-set fix without an estimate when none could be had", () => {
    expect(fixWords({ kind: "add_to_full_set", symbol: "ZZZ", spends_vendor: true })).toBe(
      "Add ZZZ to the full set: a vendor fetch, from the Hand-built tab or by hand.",
    );
  });

  it("names a batch it could not check", () => {
    const out = html({ candidates: [], errors: [{ batch: "2612070101", error: "the backtest package could not be asked" }] });
    expect(out).toContain("Batch 2612070101 could not be checked");
    expect(out).toContain("No candidate is waiting on data");
  });
});
