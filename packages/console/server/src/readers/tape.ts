import fs from "node:fs";
import path from "node:path";
import type { TapeEntry, TapeGroup, TapePayload } from "@console/shared";
import { consoleConfigPath } from "@console/shared/paths";
import type { ConsoleConfig } from "../config.js";
import { num, obj, readOnlyDb } from "./db.js";
import { readContracts, TICKER_PRODUCTS } from "./futures.js";

/**
 * The footer's ticker tape: every symbol the streamer is asked for now, options left out, priced from
 * the stream cache in one keyed read.
 *
 * The list is the request files', never the cache's: the cache keeps a row for every symbol it ever
 * streamed, most of them long stale. The products the fixed futures ticker draws are left out here.
 */

export const DEFAULT_SPEED = 65;
const MIN_SPEED = 10;
const MAX_SPEED = 300;

/** A last trade older than this is not the market now: the streamer's own dead-spot bound. */
const FRESH_S = 900;

const INDEXES = ["SPX", "XSP", "NDX", "DJX", "RUT"];
const VOLATILITY = ["VIX1D", "VIX9D", "VIX", "VIX3M", "VIX6M", "VIX1Y", "VVIX", "SKEW"];
const SECTORS = ["XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY"];
/** Named because nothing local says which symbol is a fund: one not listed here reads as a stock. */
const ETFS = [
  ...["SPY", "QQQ", "IWM", "DIA", "RSP", "TQQQ", "SOXL", "UPRO", "TNA", "SMH", "KRE", "IBIT"],
  ...["GLD", "SLV", "GDX", "USO", "URA", "DRAM", "TLT", "IEF", "SHV", "LQD", "HYG", "EEM", "EFA", "FXI", "SVXY", "VXX"],
];
const FUTURES_ORDER = ["YM", "RTY", "BZ", "ZN", "VX"];

const MONTHS: Record<string, string> = {
  ...{ F: "Jan", G: "Feb", H: "Mar", J: "Apr", K: "May", M: "Jun" },
  ...{ N: "Jul", Q: "Aug", U: "Sep", V: "Oct", X: "Nov", Z: "Dec" },
};

/** The tape's speed: a finite number within the bounds, else the default. Out of range is not clamped. */
export function tapeSpeed(raw: unknown): number {
  const v = obj(obj(raw)["tape"])["speed_px_per_second"];
  return typeof v === "number" && Number.isFinite(v) && v >= MIN_SPEED && v <= MAX_SPEED ? v : DEFAULT_SPEED;
}

/** Read on every request, so an edit to console.json shows without a restart. */
function configuredSpeed(home: string): number {
  try {
    return tapeSpeed(JSON.parse(fs.readFileSync(consoleConfigPath(home), "utf-8")));
  } catch {
    return DEFAULT_SPEED;
  }
}

const strings = (v: unknown): string[] =>
  Array.isArray(v)
    ? v
        .filter((s): s is string => typeof s === "string")
        .map((s) => s.trim())
        .filter((s) => s !== "")
    : [];

/**
 * Every non-option symbol the main streamer's request files name: `symbols` uppercased and `legs` as
 * written, as `core.streamrequests` reads them (`union_symbols`, `union_legs`). Files ending `.json`
 * in the folder itself; another login's are in a subfolder. A `leg_sources` query is not run: it names
 * held option legs.
 */
export function requestedSymbols(home: string): string[] {
  const dir = path.join(home, "state", "stream_requests");
  let files: string[];
  try {
    files = fs.readdirSync(dir).filter((f) => f.endsWith(".json"));
  } catch {
    return [];
  }
  const out = new Set<string>();
  for (const f of files) {
    try {
      const doc = obj(JSON.parse(fs.readFileSync(path.join(dir, f), "utf-8")));
      for (const s of strings(doc["symbols"])) out.add(s.toUpperCase());
      for (const s of strings(doc["legs"])) out.add(s);
    } catch {
      // A file caught mid-write or corrupt adds nothing this time, as in the streamer.
    }
  }
  return [...out].filter((s) => !s.startsWith(".")).sort();
}

/** "/VXF27:XCBF" → root VX, month F. Null for anything that is not a dated future. */
function future(symbol: string): { root: string; month: string; year: string } | null {
  const m = /^\/([A-Z0-9]+?)([FGHJKMNQUVXZ])(\d{1,2})(?::|$)/.exec(symbol);
  return m ? { root: m[1]!, month: m[2]!, year: m[3]! } : null;
}

/** Listed names in their list's order, then the rest by name. */
function inOrder(order: string[]): (a: string, b: string) => number {
  const at = (s: string) => (order.includes(s) ? order.indexOf(s) : order.length);
  return (a, b) => at(a) - at(b) || a.localeCompare(b);
}

/** The request list as the tape's groups, in display order, the fixed futures left out. */
export function groupSymbols(symbols: string[]): { name: string; symbols: string[] }[] {
  const futures = symbols.filter((s) => s.startsWith("/") && !TICKER_PRODUCTS.includes(future(s)?.root ?? ""));
  const rest = symbols.filter((s) => !s.startsWith("/"));
  const listed = new Set([...INDEXES, ...VOLATILITY, ...ETFS, ...SECTORS]);
  const pick = (order: string[]) => rest.filter((s) => order.includes(s)).sort(inOrder(order));
  const byRoot = inOrder(FUTURES_ORDER);
  const byContract = (a: string, b: string) => {
    const [x, y] = [future(a), future(b)];
    if (x === null || y === null) return a.localeCompare(b);
    return byRoot(x.root, y.root) || Number(x.year) - Number(y.year) || x.month.localeCompare(y.month);
  };
  return [
    { name: "Futures", symbols: futures.sort(byContract) },
    { name: "Indexes", symbols: pick(INDEXES) },
    { name: "Volatility", symbols: pick(VOLATILITY) },
    { name: "ETFs", symbols: pick(ETFS) },
    { name: "Sectors", symbols: pick(SECTORS) },
    { name: "Stocks", symbols: rest.filter((s) => !listed.has(s)).sort() },
  ];
}

interface Row {
  price: number;
  change: number | null;
  changePct: number | null;
  fresh: boolean;
}

type Rec = Record<string, unknown>;

/**
 * A symbol's price and its change on the day. Fresh is judged on `event_at`, the trade's own time:
 * `updated_at` also moves when a reconnect replays the last trade, and when an index's change is reset
 * to 0 overnight, which would then read as an unchanged market.
 */
export function tradeRow(t: Rec, nowS: number): Row | null {
  const price = num(t["last"]);
  if (price === null) return null;
  const at = num(t["event_at"]);
  const fresh = at !== null && nowS - at <= FRESH_S;
  const change = num(t["change"]);
  const prior = change === null ? null : price - change;
  if (!fresh || change === null || prior === null || !Number.isFinite(prior) || prior === 0) {
    return { price, change: null, changePct: null, fresh };
  }
  return { price, change, changePct: (change / Math.abs(prior)) * 100, fresh };
}

export function readTape(config: ConsoleConfig, now: Date = new Date()): TapePayload {
  const home = config.paths.cherrypick;
  const speedPxPerSecond = configuredSpeed(home);
  const groups = groupSymbols(requestedSymbols(home));
  const symbols = groups.flatMap((g) => g.symbols);
  if (symbols.length === 0) return { speedPxPerSecond, groups: [] };

  const marks = symbols.map(() => "?").join(",");
  const read = readOnlyDb(config.paths.streamCacheDb, (db) => {
    const rows = new Map<string, Row>();
    for (const q of db.prepare(`SELECT symbol, bid, ask, mid FROM stream_quotes WHERE symbol IN (${marks})`).all(...symbols) as Rec[]) {
      const [bid, ask] = [num(q["bid"]), num(q["ask"])];
      const mid = num(q["mid"]) ?? (bid !== null && ask !== null ? (bid + ask) / 2 : null);
      if (mid !== null) rows.set(String(q["symbol"]), { price: mid, change: null, changePct: null, fresh: false });
    }
    const trades = db
      .prepare(`SELECT symbol, last, change, event_at FROM stream_trades WHERE symbol IN (${marks})`)
      .all(...symbols) as Rec[];
    for (const t of trades) {
      const row = tradeRow(t, now.getTime() / 1000);
      if (row !== null) rows.set(String(t["symbol"]), row);
    }
    return rows;
  });
  if (read.status !== "ok") {
    return { speedPxPerSecond, groups: [], ...(read.status === "failed" ? { degraded: { reason: read.error } } : {}) };
  }

  const contracts = new Map(readContracts(config).map((c) => [c.streamerSymbol, c]));
  const out: TapeGroup[] = [];
  for (const g of groups) {
    const roots = g.symbols.map((s) => future(s)?.root);
    const entries: TapeEntry[] = [];
    for (const symbol of g.symbols) {
      const row = read.value.get(symbol);
      if (row === undefined) continue;
      const f = future(symbol);
      const months = f === null ? 0 : roots.filter((r) => r === f.root).length;
      entries.push({
        symbol,
        label: f === null ? symbol : months > 1 ? `/${f.root} ${MONTHS[f.month]!}` : `/${f.root}`,
        product: f?.root ?? null,
        contract: contracts.get(symbol)?.contract ?? null,
        expiration: contracts.get(symbol)?.expiration ?? null,
        ...row,
      });
    }
    if (entries.length > 0) out.push({ name: g.name, entries });
  }
  return { speedPxPerSecond, groups: out };
}
