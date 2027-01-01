import { EventEmitter } from "node:events";
import type { QuoteTick } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { getClient, hasCredential } from "./session.js";
import { cachedQuote } from "../readers/streamcache.js";

export type DxState = "disconnected" | "connecting" | "connected" | "error";

const LINGER_MS = 30_000;
const HEARTBEAT_INTERVAL_MS = 30_000;
const HEARTBEAT_SILENCE_MS = 60_000;
/** Always-on sentinel: SPX ticks continuously during RTH, so feed silence
 *  longer than HEARTBEAT_SILENCE_MS means the session died, not a quiet tape. */
const SENTINEL_SYMBOL = "SPX";
const TICK_MEMORY_MAX = 5_000;
/** The feed's acceptAggregationPeriod, in seconds. The SDK sets 10, which conflates every event
 *  type to one update per symbol per 10s; measured 2026-10-01 (`scripts/probe_candles.py
 *  --aggregation 10`) a live /ES candle then moved exactly every 10s, against ~1.5s at 0.1. One
 *  second keeps the live chart moving with the tape without flooding the quote socket. */
const FEED_AGGREGATION_S = 1;

type QuoteStreamer = ReturnType<typeof getClient>["quoteStreamer"];
type FeedSetup = Parameters<NonNullable<QuoteStreamer["dxLinkFeed"]>["configure"]>[0];

/** How recent a stream-cache quote must be to count as the tape moving right now. */
const STREAMER_FRESH_S = 30;

/**
 * Whether a "connected" session that has been silent is in fact dead. A minute of silence is only
 * evidence when something should have ticked:
 * - in regular hours on a weekday, the SPX sentinel ticks continuously;
 * - at any hour, a symbol a viewer holds here that the Python streamer, on its own session, quoted
 *   in the last 30 s. That is the overnight case: futures trade nearly around the clock, SPX does
 *   not, and a session that died after 16:00 used to stay dead until the next morning while the
 *   futures chips sat on a cached price.
 * The streamer check is a callback so it reads the cache only when the silence is already long.
 */
export function feedLooksDead(input: {
  silenceMs: number;
  etWeekday: string;
  etMinutes: number;
  streamerHasFreshViewedSymbol: () => boolean;
}): boolean {
  if (input.silenceMs < HEARTBEAT_SILENCE_MS) return false;
  const rth = !["Sat", "Sun"].includes(input.etWeekday) && input.etMinutes >= 9 * 60 + 30 && input.etMinutes < 16 * 60;
  return rth || input.streamerHasFreshViewedSymbol();
}

interface SymbolEntry {
  refs: number;
  lingerTimer: NodeJS.Timeout | null;
  subscribed: boolean;
}

/**
 * The console's own DXLink session, client-gated like scout's SSE poller:
 * a symbol is subscribed upstream only while at least one browser wants it,
 * and unsubscribed after a short linger once the last viewer detaches.
 * Emits "tick" (QuoteTick) and "state" (DxState).
 */
export class MarketDataService extends EventEmitter {
  private state: DxState = "disconnected";
  private symbols = new Map<string, SymbolEntry>();
  private connecting: Promise<void> | null = null;
  private detachFeedListener: (() => void) | null = null;
  private lastFeedEventAt = 0;
  private reconnecting = false;
  private ticks = new Map<string, { bid?: number; ask?: number; last?: number; prevClose?: number; ts: number }>();

  constructor(private readonly config: ConsoleConfig) {
    super();
  }

  get dxState(): DxState {
    return this.state;
  }

  private setState(s: DxState): void {
    if (this.state === s) return;
    this.state = s;
    this.emit("state", s);
  }

  /** Snapshot for instant paint: last cached values from the Python streamer, plus the prior
   *  close this process already holds. DXLink sends a Summary once per upstream subscription, so a
   *  second viewer of an already-subscribed symbol would otherwise wait for the next one. */
  snapshot(symbol: string): QuoteTick | null {
    const q = cachedQuote(this.config, symbol);
    const prevClose = this.ticks.get(symbol)?.prevClose;
    if (q === null && prevClose === undefined) return null;
    return {
      type: "tick",
      symbol,
      ...(q ?? {}),
      ...(prevClose !== undefined ? { prevClose } : {}),
      source: "cache",
      ts: Date.now(),
    };
  }

  /** Last tick this process saw for a symbol, if newer than maxAgeS — the
   *  console's own quote memory, fed by every subscription and sweep. */
  recent(symbol: string, maxAgeS: number): { bid?: number; ask?: number; last?: number } | null {
    const t = this.ticks.get(symbol);
    if (t === undefined || Date.now() - t.ts > maxAgeS * 1000) return null;
    const { ts: _ts, prevClose: _prevClose, ...q } = t;
    return q;
  }

  subscribe(symbol: string): void {
    let entry = this.symbols.get(symbol);
    if (entry === undefined) {
      entry = { refs: 0, lingerTimer: null, subscribed: false };
      this.symbols.set(symbol, entry);
    }
    entry.refs += 1;
    if (entry.lingerTimer !== null) {
      clearTimeout(entry.lingerTimer);
      entry.lingerTimer = null;
    }
    void this.ensureUpstream(symbol, entry);
  }

  unsubscribe(symbol: string): void {
    const entry = this.symbols.get(symbol);
    if (entry === undefined) return;
    entry.refs = Math.max(0, entry.refs - 1);
    if (entry.refs === 0 && entry.lingerTimer === null) {
      entry.lingerTimer = setTimeout(() => {
        entry.lingerTimer = null;
        if (entry.refs === 0 && entry.subscribed) {
          entry.subscribed = false;
          try {
            getClient().quoteStreamer.unsubscribe([symbol]);
          } catch {
            /* connection already gone */
          }
        }
      }, LINGER_MS);
    }
  }

  /**
   * Start what was asked for before the login was there. Those quotes returned early and nothing
   * asks for them again; candles are asked for again once the feed connects, and their refused
   * attempt is what left the state at "error". With nothing waiting, no connection is opened.
   */
  resume(): void {
    const waiting = [...this.symbols].filter(([, entry]) => entry.refs > 0 && !entry.subscribed);
    for (const [symbol, entry] of waiting) void this.ensureUpstream(symbol, entry);
    if (waiting.length === 0 && this.state === "error") void this.ensureConnected().catch(() => undefined);
  }

  private async ensureUpstream(symbol: string, entry: SymbolEntry): Promise<void> {
    if (!hasCredential()) return;
    try {
      await this.ensureConnected();
    } catch {
      return; // state already set to error; cache fallback still serves
    }
    if (!entry.subscribed && entry.refs > 0) {
      entry.subscribed = true;
      try {
        getClient().quoteStreamer.subscribe([symbol]);
      } catch (err) {
        entry.subscribed = false;
        this.noteFeedError(err);
        // A stale-connection failure resets state above; one reconnect+retry
        // (connecting is shared, so concurrent callers pile onto one attempt).
        if (this.state === "disconnected" && entry.refs > 0) {
          try {
            await this.ensureConnected();
            entry.subscribed = true;
            getClient().quoteStreamer.subscribe([symbol]);
          } catch {
            entry.subscribed = false;
          }
        }
      }
    }
  }

  /**
   * The SDK throws "not connected" when its websocket dropped underneath us
   * while our state machine still says connected. Reset so the next
   * ensureConnected rebuilds the session instead of trusting stale state.
   */
  private noteFeedError(err: unknown): void {
    if (!/not connected/i.test((err as Error)?.message ?? "")) return;
    this.teardownFeed();
  }

  private teardownFeed(): void {
    this.detachFeedListener?.();
    this.detachFeedListener = null;
    this.connecting = null;
    for (const entry of this.symbols.values()) entry.subscribed = false;
    this.setState("disconnected");
  }

  /**
   * Full session rebuild for bulk jobs whose feed went quiet WITHOUT throwing
   * (delivery just stops; the SDK's state never flips). Discards the cached
   * client — a fresh websocket, not a re-connect on the dead one — and
   * resubscribes everything a viewer still holds.
   */
  async reconnectFeed(): Promise<void> {
    this.teardownFeed();
    const { resetClient } = await import("./session.js");
    resetClient();
    await this.ensureConnected();
    for (const [symbol, entry] of this.symbols) {
      if (entry.refs > 0) void this.ensureUpstream(symbol, entry);
    }
  }

  /** Run a streamer call; on a stale-connection error reconnect once and retry. */
  private async withFeed<T>(fn: () => T): Promise<T> {
    await this.ensureConnected();
    try {
      return fn();
    } catch (err) {
      this.noteFeedError(err);
      if (this.state !== "disconnected") throw err;
      await this.ensureConnected();
      for (const [symbol, entry] of this.symbols) {
        if (entry.refs > 0) void this.ensureUpstream(symbol, entry);
      }
      return fn();
    }
  }

  private ensureConnected(): Promise<void> {
    if (this.state === "connected") return Promise.resolve();
    if (this.connecting !== null) return this.connecting;
    this.setState("connecting");
    this.connecting = (async () => {
      const streamer = getClient().quoteStreamer;
      await streamer.connect();
      // configure() replaces the whole accept config, so the SDK's COMPACT format is restated. The
      // enum is not re-exported by @tastytrade/api; its value is the wire string.
      streamer.dxLinkFeed?.configure({
        acceptAggregationPeriod: FEED_AGGREGATION_S,
        acceptDataFormat: "COMPACT" as FeedSetup["acceptDataFormat"],
      });
      this.detachFeedListener?.();
      this.detachFeedListener = streamer.addEventListener((events: unknown) => {
        this.handleEvents(events);
      });
      try {
        streamer.subscribe([SENTINEL_SYMBOL]);
      } catch {
        /* heartbeat degrades to no-op without the sentinel */
      }
      this.lastFeedEventAt = Date.now();
      this.setState("connected");
    })();
    return this.connecting.catch((err: unknown) => {
      this.connecting = null;
      this.setState("error");
      throw err;
    });
  }

  /**
   * A Candle subscription on the console's session, `candleSymbol` already carrying its `{=…}`
   * attributes. Talks to the feed directly: the SDK's `unsubscribe()` loops over every event type
   * EXCEPT Candle, so a candle subscribed through it can never be removed.
   */
  async addCandleSubscription(candleSymbol: string, fromTime: number): Promise<void> {
    await this.withFeed(() => {
      const feed = getClient().quoteStreamer.dxLinkFeed;
      if (feed === null) throw new Error("DxLink feed is not connected");
      feed.addSubscriptions({ type: "Candle", symbol: candleSymbol, fromTime });
    });
  }

  removeCandleSubscription(candleSymbol: string): void {
    try {
      getClient().quoteStreamer.dxLinkFeed?.removeSubscriptions({ type: "Candle", symbol: candleSymbol });
    } catch {
      /* connection already gone; a rebuilt feed starts with no subscriptions */
    }
  }

  /**
   * Bounded quote snapshot for a symbol batch — the screener's quote source
   * (there is no REST quote endpoint in the JS SDK). Subscribes, collects
   * conflated ticks until every symbol has a bid+ask or the timeout lapses,
   * then unsubscribes via the normal refcount path. Mirrors scout's
   * opened-on-demand, never-resident DXLink exception.
   */
  async snapshotQuotes(symbols: string[], timeoutMs = 5_000): Promise<Map<string, { bid?: number; ask?: number; last?: number }>> {
    const out = new Map<string, { bid?: number; ask?: number; last?: number }>();
    if (symbols.length === 0) return out;
    const pending = new Set(symbols);
    const listener = (tick: QuoteTick): void => {
      if (!pending.has(tick.symbol) && !out.has(tick.symbol)) return;
      const cur = out.get(tick.symbol) ?? {};
      if (tick.bid !== undefined) cur.bid = tick.bid;
      if (tick.ask !== undefined) cur.ask = tick.ask;
      if (tick.last !== undefined) cur.last = tick.last;
      out.set(tick.symbol, cur);
      if (cur.bid !== undefined && cur.ask !== undefined) pending.delete(tick.symbol);
    };
    this.on("tick", listener);
    for (const s of symbols) this.subscribe(s);
    try {
      const start = Date.now();
      while (pending.size > 0 && Date.now() - start < timeoutMs) {
        await new Promise((r) => setTimeout(r, 150));
      }
    } finally {
      this.off("tick", listener);
      for (const s of symbols) this.unsubscribe(s);
    }
    return out;
  }

  /**
   * Bounded quote+greeks snapshot for option symbols — the EOD chain
   * snapshot's data source. quoteStreamer.subscribe already covers Greeks
   * events, so this listens on the raw feed for Quote (bid/ask) and Greeks
   * (volatility/delta) per symbol until both arrived or the timeout lapses.
   */
  async snapshotOptionData(
    symbols: string[],
    timeoutMs = 8_000,
  ): Promise<Map<string, { bid?: number; ask?: number; iv?: number; delta?: number }>> {
    const out = new Map<string, { bid?: number; ask?: number; iv?: number; delta?: number }>();
    if (symbols.length === 0) return out;
    const wanted = new Set(symbols);
    const pending = new Set(symbols);
    const listener = (e: Record<string, unknown>): void => {
      const symbol = typeof e["eventSymbol"] === "string" ? e["eventSymbol"] : null;
      if (symbol === null || !wanted.has(symbol)) return;
      const n = (k: string): number | undefined => {
        const v = e[k];
        return typeof v === "number" && Number.isFinite(v) && v !== 0x7fffffff ? v : undefined;
      };
      const cur = out.get(symbol) ?? {};
      const bid = n("bidPrice");
      const ask = n("askPrice");
      const iv = n("volatility");
      const delta = n("delta");
      if (bid !== undefined) cur.bid = bid;
      if (ask !== undefined) cur.ask = ask;
      if (iv !== undefined) cur.iv = iv;
      if (delta !== undefined) cur.delta = delta;
      out.set(symbol, cur);
      if (cur.bid !== undefined && cur.ask !== undefined && cur.iv !== undefined) pending.delete(symbol);
    };
    this.on("feed", listener);
    for (const s of symbols) this.subscribe(s);
    try {
      const start = Date.now();
      while (pending.size > 0 && Date.now() - start < timeoutMs) {
        await new Promise((r) => setTimeout(r, 150));
      }
    } finally {
      this.off("feed", listener);
      for (const s of symbols) this.unsubscribe(s);
    }
    return out;
  }

  /**
   * Bounded daily-candle backfill via DXLink candle subscription — the
   * console's own chart-history source when scout's cache lacks a symbol.
   * Chart history only; never informs a decision. Collects until the feed
   * goes quiet or the hard cap lapses, then unsubscribes.
   */
  async backfillDailyCandles(
    symbol: string,
    days = 365,
    quietMs = 2_500,
    capMs = 25_000,
  ): Promise<Array<{ t: number; o: number; h: number; l: number; c: number; v: number }>> {
    await this.ensureConnected();
    const candleSymbol = `${symbol}{=d}`;
    const bars = new Map<number, { t: number; o: number; h: number; l: number; c: number; v: number }>();
    let lastEventAt = Date.now();
    const listener = (e: Record<string, unknown>): void => {
      if (e["eventSymbol"] !== candleSymbol) return;
      const n = (k: string): number | null => {
        const v = e[k];
        return typeof v === "number" && Number.isFinite(v) ? v : null;
      };
      const time = n("time");
      const o = n("open");
      const h = n("high");
      const l = n("low");
      const c = n("close");
      // A real value can still be zero/degenerate — a zero-filled placeholder
      // for the still-forming bar must not pass as genuine data (scout's rule).
      if (time === null || o === null || h === null || l === null || c === null || c <= 0 || o <= 0) return;
      lastEventAt = Date.now();
      bars.set(Math.floor(time / 1000), { t: Math.floor(time / 1000), o, h, l, c, v: n("volume") ?? 0 });
    };
    this.on("feed", listener);
    const { CandleType } = await import("@tastytrade/api");
    const fromTime = Date.now() - days * 86_400_000;
    try {
      await this.withFeed(() => getClient().quoteStreamer.subscribeCandles(symbol, fromTime, 1, CandleType.Day));
      const start = Date.now();
      while (Date.now() - start < capMs && (bars.size === 0 || Date.now() - lastEventAt < quietMs)) {
        await new Promise((r) => setTimeout(r, 250));
      }
    } finally {
      this.off("feed", listener);
      try {
        getClient().quoteStreamer.unsubscribe([candleSymbol]);
      } catch {
        /* candle unsubscribe is best-effort */
      }
    }
    return [...bars.values()].sort((a, b) => a.t - b.t);
  }

  /** dxfeed delivers event objects (sometimes batched in arrays); map defensively. */
  private handleEvents(events: unknown): void {
    const list = Array.isArray(events) ? events : [events];
    for (const raw of list.flat()) {
      if (typeof raw !== "object" || raw === null) continue;
      const e = raw as Record<string, unknown>;
      this.emit("feed", e);
      const symbol = typeof e["eventSymbol"] === "string" ? e["eventSymbol"] : null;
      if (symbol === null) continue;
      const tick: QuoteTick = { type: "tick", symbol, source: "dxlink", ts: Date.now() };
      let has = false;
      const numField = (k: string): number | undefined => {
        const v = e[k];
        return typeof v === "number" && Number.isFinite(v) && v !== 0x7fffffff ? v : undefined;
      };
      const bid = numField("bidPrice");
      const ask = numField("askPrice");
      const last = numField("price");
      const vol = numField("dayVolume");
      // Summary only. Its `prevDayClosePrice` is the prior session's close (a future's settle);
      // the same event's `dayClosePrice` is today's, unset until the close, and never read here.
      const prevClose = numField("prevDayClosePrice");
      if (bid !== undefined) {
        tick.bid = bid;
        has = true;
      }
      if (ask !== undefined) {
        tick.ask = ask;
        has = true;
      }
      if (last !== undefined) {
        tick.last = last;
        has = true;
      }
      if (vol !== undefined) {
        tick.dayVolume = vol;
        has = true;
      }
      if (prevClose !== undefined) {
        tick.prevClose = prevClose;
        has = true;
      }
      if (has) {
        this.lastFeedEventAt = tick.ts;
        // Bounded merge-memory; a full reset is fine — it refills from flow.
        if (this.ticks.size >= TICK_MEMORY_MAX && !this.ticks.has(symbol)) this.ticks.clear();
        const cur = this.ticks.get(symbol) ?? { ts: tick.ts };
        if (bid !== undefined) cur.bid = bid;
        if (ask !== undefined) cur.ask = ask;
        if (last !== undefined) cur.last = last;
        if (prevClose !== undefined) cur.prevClose = prevClose;
        cur.ts = tick.ts;
        this.ticks.set(symbol, cur);
        this.emit("tick", tick);
      }
    }
  }

  /** Whether the Python streamer's cache, on its own session, has a fresh quote for a symbol a
   *  viewer holds here: proof the tape is moving, whatever the hour. */
  private streamerHasFreshViewedSymbol(): boolean {
    for (const [symbol, entry] of this.symbols) {
      if (entry.refs > 0 && cachedQuote(this.config, symbol, STREAMER_FRESH_S) !== null) return true;
    }
    return false;
  }

  /**
   * Silent-death watchdog: the SDK never flips its own state when the websocket drops, so a
   * connected session can go quiet and stay "connected". It is rebuilt (fresh client, the path the
   * bulk jobs use) after a minute of silence when the tape is known to be moving — see
   * `feedLooksDead`.
   */
  startHeartbeat(log: (msg: string) => void): NodeJS.Timeout {
    const timer = setInterval(() => {
      if (this.state !== "connected" || this.reconnecting) return;
      const et = new Intl.DateTimeFormat("en-US", {
        timeZone: "America/New_York",
        hour: "2-digit",
        minute: "2-digit",
        weekday: "short",
        hour12: false,
      }).formatToParts(new Date());
      const get = (t: string): string => et.find((p) => p.type === t)?.value ?? "";
      const dead = feedLooksDead({
        silenceMs: Date.now() - this.lastFeedEventAt,
        etWeekday: get("weekday"),
        etMinutes: (Number(get("hour")) % 24) * 60 + Number(get("minute")),
        streamerHasFreshViewedSymbol: () => this.streamerHasFreshViewedSymbol(),
      });
      if (!dead) return;
      log(`dxlink heartbeat: no events for ${Math.round((Date.now() - this.lastFeedEventAt) / 1000)}s — rebuilding session`);
      this.reconnecting = true;
      void this.reconnectFeed()
        .catch((err: unknown) => log(`dxlink heartbeat reconnect failed: ${(err as Error).message}`))
        .finally(() => {
          this.reconnecting = false;
        });
    }, HEARTBEAT_INTERVAL_MS);
    timer.unref();
    return timer;
  }
}
