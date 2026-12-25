import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import type { ManageAttention, ManageAttentionItem, ManageCostCallRow } from "@console/shared";
import { NeedsLookCard, costCallRows, distanceWords, levelLabel, meterFill } from "../src/pages/Live/AttentionCard";

/**
 * Live → wheel's "needs a look" draws manage's `attention` and decides nothing: the level and the why
 * are manage's (a level its distance would not give is still shown as manage wrote it), the meter is
 * full at or through the strike and empty at the alert distance, and an empty list draws nothing.
 * Synthetic names and figures.
 */

function text(html: string): string {
  return html
    .replace(/<!-- -->/g, "")
    .replace(/<[^>]+>/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ")
    .trim();
}

function item(over: Partial<ManageAttentionItem> = {}): ManageAttentionItem {
  return {
    underlying: "AAA",
    symbol: "AAA   261218P00049000",
    leg: "2026-12-18 49P",
    right: "P",
    strike: 49,
    expiration: "2026-12-18",
    dte: 44,
    quantity: -1,
    spot: 50,
    distance: 0.0204,
    mid: 0.9,
    extrinsic: 0.9,
    level: "near",
    why: "2.0% from the strike (alert at 3%)",
    ...over,
  };
}

function attention(over: Partial<ManageAttention> = {}): ManageAttention {
  return { nearPct: 0.03, expiringDays: 7, items: [item()], expiring: [], ...over };
}

function list(a: ManageAttention, scope: string[] | null = null): string {
  return text(renderToString(<NeedsLookCard a={a} scope={scope} />));
}

describe("needs a look", () => {
  it("lists manage's items, worst first as manage ordered them; a breach reads breached", () => {
    const out = list(
      attention({ items: [item({ underlying: "BBB", level: "in the money", why: "3.0% through the strike", distance: -0.03 }), item()] }),
    );
    expect(out).toContain("BBB 2026-12-18 49P in the money 50.00 now, 3.0% in the money, time value 0.90 breached");
    expect(out).toContain("AAA 2026-12-18 49P near its strike 50.00 now, 2.0% away, time value 0.90 near");
    expect(out.indexOf("BBB")).toBeLessThan(out.indexOf("AAA"));
    // The chip never says "through": that word was the old label.
    expect(out).not.toContain("through");
    expect(levelLabel("in the money")).toBe("breached");
    expect(levelLabel("near")).toBe("near");
    expect(distanceWords(0)).toBe("at the strike");
    expect(distanceWords(0.012)).toBe("1.2% away");
    expect(distanceWords(null)).toBe("no price");
  });

  it("on the wheel tab keeps only the wheel's names", () => {
    const a = attention({
      items: [item({ underlying: "BBB" }), item()],
      expiring: [
        item({ underlying: "CCC", symbol: "CCC   261106P00030000", leg: "2026-11-06 30P", dte: 1 }),
        item({ symbol: "AAA   261106P00047000", leg: "2026-11-06 47P", dte: 1 }),
      ],
    });
    const out = list(a, ["AAA"]);
    expect(out).not.toContain("BBB");
    expect(out).not.toContain("CCC");
    expect(out).toContain("AAA 2026-12-18 49P");
    expect(out).toContain("AAA 2026-11-06 47P expires in 1 day");
    expect(list(a, [])).toBe("");
  });

  it("says both on one line for a short that is near its strike and expiring", () => {
    const leg = item({ dte: 0 });
    const out = list(attention({ items: [leg], expiring: [leg] }));
    expect(out.match(/AAA 2026-12-18 49P/g)).toHaveLength(1);
    expect(out).toContain("near its strike, expires today");
  });

  it("shows manage's level even where its distance would say otherwise, with its why", () => {
    const out = list(attention({ items: [item({ distance: 0.2, level: "early exercise", why: "manage says so" })] }));
    expect(out).toContain("early exercise");
    expect(out).toContain("manage says so");
  });

  it("fills the meter at the strike and empties it at the alert distance", () => {
    expect(meterFill(-0.01, 0.03)).toBe(100);
    expect(meterFill(0, 0.03)).toBe(100);
    expect(meterFill(0.015, 0.03)).toBeCloseTo(50);
    expect(meterFill(0.03, 0.03)).toBe(0);
    expect(meterFill(null, 0.03)).toBe(0);
  });

  it("draws no breach bar for an option held long that expires in the money", () => {
    const { spot: _s, extrinsic: _e, level: _l, why: _w, ...leg } = item({ quantity: 1, distance: -0.1, dte: 3 });
    const draw = (quantity: number) =>
      renderToString(<NeedsLookCard a={attention({ items: [], expiring: [{ ...leg, quantity }] })} scope={null} />);
    expect(draw(1)).toContain("held long, expires in 3 days");
    expect(draw(1)).not.toContain("wh-meter");
    expect(draw(-1)).toContain("wh-meter");
  });

  it("draws nothing when nothing needs a look, and lists what expires with no level of its own", () => {
    expect(list(attention({ items: [] }))).toBe("");
    const leg = { ...item(), leg: "2026-11-06 45P", expiration: "2026-11-06", dte: 2, quantity: -2, distance: 0.08 };
    const out = list(attention({ items: [], expiring: [leg] }));
    expect(out).toContain("AAA 2026-11-06 45P ×2 expires in 2 days");
    expect(out).toContain("8.0% away");
    expect(out).not.toMatch(/breached|near its/);
  });
});

function costRow(over: Partial<ManageCostCallRow> = {}): ManageCostCallRow {
  return {
    underlying: "AAA",
    shares: 100,
    contracts: 1,
    effectiveCost: 49.06,
    spot: 49,
    minBidPct: 0.02,
    expiration: "2026-11-20",
    dte: 38,
    window: "standard",
    strike: 50,
    bid: 1.2,
    ask: 1.3,
    bidPct: 1.2 / 49,
    credit: 120,
    source: "stream cache",
    status: "pays",
    why: "the 2026-11-20 50 call bids 1.20, 2.4% of 49.00 (at or over the 2% bar)",
    ...over,
  };
}

function costCard(rows: ManageCostCallRow[], scope: string[] | null = null, enabled = true): string {
  const a = attention({ costCall: { enabled, minBidPct: 0.02, rows, takenAt: null } });
  return text(renderToString(<NeedsLookCard a={{ ...a, items: [] }} scope={scope} />));
}

describe("the cost-strike call", () => {
  it("flags a call that bids the bar, with its strike, expiry, bid and bid as a share of the price", () => {
    const out = costCard([costRow()]);
    expect(out).toContain("AAA 100 shares no call written, cost 49.06 a share");
    expect(out).toContain("2026-11-20 50C, 38 days: bid 1.20 on 49.00, 2.4% of a 2% bar, +$120.00 for 1 contract, stream cache bids 2.4%");
  });

  it("shows a bid under the bar quietly, and a missing quote as no quote with why, never as under the bar", () => {
    const out = costCard([
      costRow({ underlying: "BBB", status: "below", bid: 0.4, bidPct: 0.0082, credit: 40 }),
      costRow({
        underlying: "CCC",
        status: "no quote",
        bid: null,
        bidPct: null,
        credit: null,
        source: null,
        why: "no bid for the 2026-11-20 50C",
      }),
    ]);
    expect(out).toMatch(/BBB 100 shares .* below CCC/);
    expect(out).toMatch(/CCC 100 shares .* no quote$/);
    expect(out).toContain("no bid for the 2026-11-20 50C");
    expect(out).not.toMatch(/CCC[^]*(doesn't pay|does not pay|below)/);
  });

  it("names a nearest-monthly fallback, keeps to the wheel's names, and draws nothing when there is none", () => {
    expect(costCard([costRow({ window: "fallback", dte: 54 })])).toContain(", 54 days (nearest monthly)");
    expect(costCard([costRow({ underlying: "ZZZ" })], ["AAA"])).toBe("");
    expect(costCallRows(attention({ costCall: { enabled: false, minBidPct: 0.02, rows: [costRow()], takenAt: null } }))).toEqual([]);
    expect(costCallRows(attention())).toEqual([]);
  });
});
