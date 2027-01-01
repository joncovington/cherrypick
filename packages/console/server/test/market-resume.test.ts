import { beforeEach, describe, expect, it, vi } from "vitest";

const streamer = vi.hoisted(() => ({
  connect: vi.fn(async () => undefined),
  subscribe: vi.fn(),
  unsubscribe: vi.fn(),
  addEventListener: vi.fn(() => () => undefined),
  dxLinkFeed: { configure: vi.fn(), addSubscriptions: vi.fn() },
}));
vi.mock("@tastytrade/api", () => ({
  default: class {
    static ProdConfig = {};
    quoteStreamer = streamer;
  },
}));

import type { ConsoleConfig } from "../src/config.js";
import { resetCredentialCache, setCredentials } from "../src/auth/credentials.js";
import { CandleService } from "../src/market/candles.js";
import { MarketDataService } from "../src/market/marketData.js";
import { resetClient } from "../src/market/session.js";

const LOGIN = { clientSecret: "cs", refreshToken: "rt" };
const settle = (): Promise<void> => new Promise((r) => setTimeout(r, 10));

describe("a login that arrives after the pages did", () => {
  beforeEach(() => {
    resetCredentialCache();
    resetClient();
    vi.clearAllMocks();
  });

  it("starts the quotes already asked for, over one connection", async () => {
    const market = new MarketDataService({} as ConsoleConfig);
    market.subscribe("SPY");
    market.subscribe("QQQ");
    await settle();
    expect(streamer.connect).not.toHaveBeenCalled();
    setCredentials(LOGIN);
    market.resume();
    await settle();
    expect(streamer.connect).toHaveBeenCalledTimes(1);
    expect(streamer.subscribe).toHaveBeenCalledWith(["SPY"]);
    expect(streamer.subscribe).toHaveBeenCalledWith(["QQQ"]);
  });

  it("starts a live chart already asked for", async () => {
    const market = new MarketDataService({} as ConsoleConfig);
    new CandleService(market).acquire("SPY", "1m");
    await settle();
    setCredentials(LOGIN);
    market.resume();
    await settle();
    expect(streamer.dxLinkFeed.addSubscriptions).toHaveBeenCalledTimes(1);
  });

  it("opens no connection when nobody is waiting", async () => {
    const market = new MarketDataService({} as ConsoleConfig);
    setCredentials(LOGIN);
    market.resume();
    await settle();
    expect(streamer.connect).not.toHaveBeenCalled();
  });
});
