/** Freshness of one data source, shown in the StatusHeader. */
export interface SourceFreshness {
  /** Stable identifier, e.g. "streamer", "meic.paper", "gex". */
  key: string;
  label: string;
  /** Seconds since the source last wrote; null when the source is absent. */
  ageSeconds: number | null;
  present: boolean;
}

export type MarketDataState = "live" | "cached" | "disconnected";

export interface StatusPayload {
  /** Server clock, ISO-8601 with offset. */
  now: string;
  /** Eastern-time wall clock string the market clock renders from. */
  nowEt: string;
  marketData: MarketDataState;
  /** The console's OWN DXLink websocket state -- separate from `marketData`, which also folds in
   *  the shared stream cache's freshness. "disconnected" here is the normal idle state when no
   *  browser client is subscribed to live quotes (the console connects lazily, ref-counted), not
   *  necessarily a fault -- see `LivenessChips`' own "streamer" chip for the shared cache's health. */
  dxlink: "disconnected" | "connecting" | "connected" | "error";
  /** The suite credential's detected scope; null = no credential or never probed. */
  credentialScope: "read" | "trade" | null;
  sources: SourceFreshness[];
}

export type TradingMode = "live" | "paper";

/** The flies order-alert daemon, as `server/src/services/alertDaemon.ts` reads it off its own files. */
export interface AlertDaemonHealth {
  /** ok: running, fresh heartbeat. stale: running, no heartbeat for three 30 s slices. down: not
   *  running while flies is armed today. off: not running and not armed -- its normal idle state. */
  state: "ok" | "stale" | "down" | "off";
  armed: boolean;
  pid: number | null;
  heartbeatAt: string | null;
  ageSeconds: number | null;
  alertsSeen: number | null;
  lastAlertAt: string | null;
}

/** The stock universe's build and its watchlist sync, judged for the status bar. `problems` is empty
 *  when both ran the night the liquidity verdict did; the chip shows only when it is not. */
export interface UniverseAgePayload {
  problems: string[];
  /** The New York day of the last build and the last sync, or null when there is none. */
  builtDay: string | null;
  syncDay: string | null;
}
