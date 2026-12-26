import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import type { AttributionTrade, PnlExcursion } from "@console/shared";
import { PathChart, moneyRows, runWords } from "../src/pages/Meic/MeicTradeDetail";

/** What a closed condor opens to on MEIC's history. */

describe("where the money came from", () => {
  it("lists every part of the attribution, so the rows add up to the gross", () => {
    const t = { delta: -50, gamma: -160, thetaVega: 240, vannaCharm: -110, residual: -5, unmarked: -100, gross: -185 };
    const rows = moneyRows(t as unknown as AttributionTrade);
    expect(rows.reduce((n, r) => n + r.v, 0)).toBe(t.gross);
  });
});

describe("how it got in", () => {
  it("names the gate that refused, else the reason in plain words", () => {
    expect(runWords({ outcome: "gate_blocked", block_detail: "credit_below_floor" })).toBe("Credit below floor");
    expect(runWords({ outcome: null, block_detail: null })).toBe("Not recorded");
    expect(runWords({ outcome: "some_new_word", block_detail: null })).toBe("Some new word");
  });
});

describe("how far it went", () => {
  const x = {
    path: [
      ["2026-10-14T10:00:00", 0],
      ["2026-10-14T11:00:00", 40],
      ["2026-10-14T13:00:00", -120],
      ["2026-10-14T16:00:00", -100],
    ],
    best: { pnl: 40, at: "2026-10-14T11:00:00" },
    worst: { pnl: -120, at: "2026-10-14T13:00:00" },
  } as unknown as PnlExcursion;

  it("draws the path with its best and worst, and the stop where it has room", () => {
    const html = renderToStaticMarkup(<PathChart x={x} stop="2026-10-14T13:00:00" />);
    expect(html.match(/<circle/g)).toHaveLength(2);
    expect(html).toContain("13:00 stop");
    expect(html).toContain("-$120");
    expect(html).toContain("best +$40.00, worst -$120.00");
  });

  it("leaves the stop's time out where it would run into an end", () => {
    expect(renderToStaticMarkup(<PathChart x={x} stop="2026-10-14T10:05:00" />)).not.toContain("stop");
  });

  it("says so when there is no path to draw", () => {
    expect(renderToStaticMarkup(<PathChart x={{ ...x, path: [] }} stop={null} />)).toContain("too few quotes to draw");
  });
});
