import { describe, expect, it } from "vitest";
import { resetsToOpeningView } from "../src/pages/Intraday/IntradayPage";

const frame = (sessions: number, profile: boolean, symbol = "SPY", period = "5m") => ({ symbol, period, sessions, profile });

describe("resetsToOpeningView", () => {
  it("keeps the view when the profile is turned off", () => {
    expect(resetsToOpeningView(frame(5, true), frame(5, false))).toBe(false);
  });
  it("resets when the sessions go back to one", () => {
    expect(resetsToOpeningView(frame(5, true), frame(1, true))).toBe(true);
  });
  it("resets on a new symbol or candle width", () => {
    expect(resetsToOpeningView(frame(5, false), frame(5, false, "QQQ"))).toBe(true);
    expect(resetsToOpeningView(frame(5, false), frame(5, false, "SPY", "15m"))).toBe(true);
  });
  it("does nothing on the first draw or an unchanged frame", () => {
    expect(resetsToOpeningView(null, frame(1, true))).toBe(false);
    expect(resetsToOpeningView(frame(1, true), frame(1, true))).toBe(false);
  });
});
