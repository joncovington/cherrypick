import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import type { MeicTradeRow } from "@console/shared";
import { historyColumns } from "../src/pages/Meic/MeicTables";
import { modelledFlagText } from "../src/components/ModelledMark";

/** A live MEIC row on the fee schedule's fee carries "⚑ est. fee" in its fees cell (#1858); no other row does. */
const ROW = {
  mode: "live",
  id: 1,
  tradeDate: "2026-12-11",
  entryTime: null,
  symbol: "SPX",
  putStrike: 6740,
  callStrike: 6885,
  wingWidth: 10,
  netCredit: 1.85,
  quantity: 1,
  status: "expired",
  entryCash: 185,
  exitCash: 0,
  exitKind: "expired",
  gross: 185,
  fees: 6.89,
  settlementFees: 0,
  slippage: null,
  net: 178.11,
  feeEstimated: true,
  exitReason: "expired",
  ivRankAtEntry: null,
} as unknown as MeicTradeRow;

const feesCell = (r: MeicTradeRow) =>
  renderToStaticMarkup(
    <>
      {historyColumns(true)
        .find((c) => c.id === "fees")!
        .render(r)}
    </>,
  );

describe("the estimated fee mark", () => {
  it("chips the fees cell of a row on an estimated fee", () => {
    const html = feesCell(ROW);
    expect(html).toContain("-$6.89");
    expect(html).toContain("modelled-chip");
    expect(html).toContain("est. fee");
  });

  it("leaves a recorded or silently filled fee unmarked", () => {
    expect(feesCell({ ...ROW, feeEstimated: false })).not.toContain("modelled-chip");
  });

  it("flags a card that counts one", () => {
    expect(modelledFlagText({ fee_estimated: 1 })).toBe("⚑ 1 est. fee");
  });
});
