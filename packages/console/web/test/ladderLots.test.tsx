import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import type { ManageLadderHolding, ManageTrade } from "@console/shared";
import { LadderLots, PositionRows, RowOpen } from "../src/pages/Live/PositionCards";

/**
 * The ladder's shares on Live › positions (the approved canvas, 12-12): one row and card per name, read
 * from the ladder's own lots, marked at the bid before fees, with a blue `ladder` chip in place of a
 * verdict. The lots add up to the row's figure.
 */

const LADDER: ManageLadderHolding = {
  lots: [
    {
      positionId: "session:SOXL:2026-12-07:1",
      bought: "2026-12-07T08:15:13-05:00",
      shares: 7,
      cost: 34.18,
      target: 35.55,
      sell: { limitPrice: 35.55, state: "received" },
      pnl: -1.96,
      toTarget: 1.65 / 33.9,
    },
    {
      positionId: "session:SOXL:2026-12-07:2",
      bought: "2026-12-07T10:46:59-05:00",
      shares: 7,
      cost: 33.03,
      target: 34.36,
      sell: null,
      pnl: 6.09,
      toTarget: 0.46 / 33.9,
    },
  ],
  shares: 14,
  cost: 470.47,
  pnl: 4.13,
  mark: 33.9,
  markSource: "bid",
  markAt: null,
  nextTarget: 34.36,
  toNext: 0.46 / 33.9,
  brokerShares: 14,
  mismatch: null,
};

const ladderTrade = (ladder: ManageLadderHolding): ManageTrade =>
  ({
    tradeId: "SOXL-ladder",
    underlying: "SOXL",
    shape: "ladder lots",
    intent: null,
    pnlNet: null,
    pnlGross: ladder.pnl,
    cost: ladder.cost,
    capture: 4.13 / 470.47,
    nearestShortDte: null,
    nearestShortExpiry: null,
    action: "LADDER",
    intentAsk: null,
    basis: "ladder",
    ladder,
    ladderMismatch: null,
  }) as unknown as ManageTrade;

describe("the ladder's row", () => {
  const html = renderToString(<PositionRows trades={[ladderTrade(LADDER)]} inSession={true} onOpen={() => undefined} />);

  it("names the holding and carries the ladder chip, not a verdict", () => {
    expect(html).toContain("SOXL · ladder");
    expect(html).toContain("2 lots · 14 shares");
    expect(html).toContain(">ladder<");
    expect(html).not.toContain(">hold<");
  });

  it("shows the lots' mark P&L before fees and the next target from the bid", () => {
    expect(html).toContain("$4.13");
    expect(html).toContain("+0.9% on $470.47 paid, before fees");
    expect(html).toContain("next target $34.36 · 1.4% away");
  });
});

describe("the ladder's lots", () => {
  const html = renderToString(<LadderLots l={LADDER} />);

  it("list each lot with its cost, its working sell and its mark P&L, and a total that adds up", () => {
    const body = html.split("<tbody>")[1]!.split("</tbody>")[0]!;
    expect(body.split("<tr").length - 1).toBe(2);
    expect(html).toContain("mark P&amp;L, before fees");
    expect(html).toContain("$34.18");
    expect(html).toContain("$35.55");
    expect(html).toContain("working");
    expect(html).toContain("+4.9%");
    expect(html).toContain("+1.4%");
    expect(html).toContain("1.96");
    expect(html).toContain("6.09");
    expect(html.split("<tfoot>")[1]).toContain("4.13");
  });

  it("say the broker's count matches, or that it does not", () => {
    expect(html).toContain("broker 14 sh = ladder 14 sh");
    const off = renderToString(<LadderLots l={{ ...LADDER, brokerShares: 17, mismatch: "broker 17 ≠ ladder 14" }} />);
    expect(off).toContain("broker 17 ≠ ladder 14");
    expect(off).toContain("chip-warn");
  });
});

describe("shares beside a ladder holding", () => {
  it("carry the mismatch on their own row", () => {
    const other = {
      ...ladderTrade(LADDER),
      tradeId: "SOXL-261210-1",
      shape: "shares",
      action: "HOLD",
      basis: "order_chain",
      ladder: null,
      ladderMismatch: "broker 17 ≠ ladder 14",
      pnlNet: -2.1,
    } as unknown as ManageTrade;
    const html = renderToString(<PositionRows trades={[other]} inSession={true} onOpen={() => undefined} />);
    expect(html).toContain("broker 17 ≠ ladder 14");
  });
});

describe("lots marked at the closing bid", () => {
  it("name the closing bid and its time, never a plain bid", () => {
    const html = renderToString(<LadderLots l={{ ...LADDER, markSource: "closing bid", markAt: "2026-12-11T15:59:21-05:00" }} />);
    expect(html).toContain("mark $33.90 closing bid · 12-11 15:59");
    expect(html).not.toContain("mark $33.90 bid<");
  });
});

describe("an opened ladder row", () => {
  it("shows the lots' full table under the row, as the mockup's row mode does, not a card", () => {
    const html = renderToString(<RowOpen t={ladderTrade(LADDER)} inSession={true} onOpen={() => undefined} />);
    expect(html).toContain("mark P&amp;L, before fees");
    expect(html).toContain("to target");
    expect(html).not.toContain("pos-card");
  });
});
