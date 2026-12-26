import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { ReactElement } from "react";
import type { MeicClosedTotals, MeicTradeRow, MeicTradeTotals } from "@console/shared";
import { EndedCard, MadeCard, spanOf } from "../src/pages/Meic/MeicClosedTrades";
import { endingWords, historyColumns } from "../src/pages/Meic/MeicTables";
import { defaultLayout } from "../src/components/table/columns";

/** MEIC's history tab: the two cards over the closed trades, and the words and columns of the table. */

const text = (el: ReactElement) =>
  renderToStaticMarkup(<MemoryRouter>{el}</MemoryRouter>)
    .replace(/<[^>]*>/g, "|")
    .replace(/&#x27;/g, "'")
    .replace(/\|+/g, "|");

const CLOSED: MeicClosedTotals = {
  entry: 400,
  exit: -150,
  wins: 2,
  endings: [
    { ending: "expired", trades: 2, net: 280 },
    { ending: "stopped", trades: 1, net: -58 },
  ],
  best: { icOrderId: "a", tradeDate: "2026-10-14", entryTime: "2026-10-14T10:24:00", arm: "bp-25k", net: 150 },
  worst: { icOrderId: "b", tradeDate: "2026-10-14", entryTime: "2026-10-14T11:02:00", arm: "bp-10k", net: -58 },
};
const TOTALS = {
  trades: 3,
  sessions: 1,
  gross: 250,
  fees: 23,
  settlementFees: 5,
  net: 222,
  slippage: 7.5,
  slippageTrades: 3,
  feesTrades: 3,
  settlementTrades: 3,
  settlementRecorded: 5,
  netRecorded: 222,
  closed: CLOSED,
} as unknown as MeicTradeTotals;
const ended = (t: MeicTradeTotals) => text(<EndedCard t={t} picked="stopped" onPick={() => {}} onShow={() => {}} />);

describe("what they made", () => {
  it("runs from entry to net with every cost signed", () => {
    const s = text(<MadeCard t={TOTALS} />);
    expect(s).toContain("2 of 3 condors won, after every cost");
    for (const part of ["Entry|+$400.00", "Exit|-$150.00", "Gross|+$250.00", "Fees|-$23.00", "Settlement fees|-$5.00", "Net|+$222.00"])
      expect(s).toContain(part);
    expect(s).toContain("slippage $7.50, in the fills");
  });

  it("says n/r, and on how many, when fees were not recorded", () => {
    const s = text(<MadeCard t={{ ...TOTALS, net: null, fees: null, feesTrades: 1 }} />);
    expect(s).toContain("fees not recorded on 2 of 3 condors");
    expect(s).toContain("Net|n/r");
    expect(s).not.toContain("won");
  });

  it("still adds up where some rows never split settlement out of their fees", () => {
    const s = text(<MadeCard t={{ ...TOTALS, settlementFees: null, settlementTrades: 1, settlementRecorded: 5 }} />);
    expect(s).toContain("Gross|+$250.00");
    expect(s).toContain("Fees, settlement included|-$28.00");
    expect(s).toContain("Net|+$222.00");
  });

  it("names the sessions of a range, and says when no slippage was recorded", () => {
    const s = text(<MadeCard t={{ ...TOTALS, sessions: 4, slippageTrades: 0, slippage: 0 }} />);
    expect(s).toContain("won over 4 sessions, after every cost");
    expect(s).toContain("slippage n/r");
  });
});

describe("how they ended", () => {
  it("counts each ending with its net, and names the two ends", () => {
    const s = ended(TOTALS);
    expect(s).toContain("Expired worthless|2|");
    expect(s).toContain("Stopped|1|");
    expect(s).toContain("Largest win, 10:24 bp-25k ›|+$150.00");
    expect(s).toContain("Largest loss, 11:02 bp-10k ›|-$58.00");
    expect(s).toContain("Average per condor|+$74.00");
  });

  it("calls the best of a losing set its smallest loss", () => {
    const s = ended({ ...TOTALS, sessions: 2, closed: { ...CLOSED, best: { ...CLOSED.best!, net: -10 } } });
    expect(s).toContain("Smallest loss, Oct 14 10:24 bp-25k ›|-$10.00");
  });

  it("marks the ending the table is narrowed to", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <EndedCard t={TOTALS} picked="stopped" onPick={() => {}} onShow={() => {}} />
      </MemoryRouter>,
    );
    expect(html.match(/aria-pressed="true"/g)).toHaveLength(1);
  });
});

describe("the closed-trades table", () => {
  const words = (ending: MeicTradeRow["ending"], stoppedSides: Array<"put" | "call"> = []) =>
    endingWords({ ending, stoppedSides, exitReason: "raw_reason" });

  it("says how a condor ended, side by side", () => {
    expect(words("expired")).toBe("expired worthless");
    expect(words("stopped", ["call"])).toBe("call side stopped");
    expect(words("stopped", ["put", "call"])).toBe("both sides stopped");
    expect(words("stopped")).toBe("stopped");
    expect(words("settled")).toBe("settled in the money");
    expect(words("settled", ["call"])).toBe("call stopped, put settled");
    expect(words("early")).toBe("closed early");
    expect(words(null)).toBe("raw_reason");
  });

  it("keeps price, quantity and IV rank in the columns menu until they are asked for", () => {
    expect(defaultLayout(historyColumns(true)).hidden).toEqual(["price", "qty", "ivr"]);
  });

  it("puts the day beside the clock only across sessions", () => {
    const row = { tradeDate: "2026-10-14", entryTime: "2026-10-14T10:24:00" } as MeicTradeRow;
    const cell = (one: boolean) => text(<>{historyColumns(one)[0]!.render(row)}</>);
    expect(cell(true)).toBe("|10:24|");
    expect(cell(false)).toBe("|Oct 14 |10:24|");
  });
});

describe("the head card's span", () => {
  it("lights the span the address's dates are, and none for dates picked by hand", () => {
    expect(spanOf(null, null, "2026-10-14")).toBe("day");
    expect(spanOf("2026-10-01", "2026-10-14", "2026-10-14")).toBe("this month");
    expect(spanOf("2026-10-02", "2026-10-05", "2026-10-14")).toBeNull();
  });
});
