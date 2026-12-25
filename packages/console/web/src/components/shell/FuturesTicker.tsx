import { useRef } from "react";
import { Link } from "react-router-dom";
import type { FuturesTickerEntry } from "@console/shared";
import { useFuturesTicker } from "../../lib/api";
import { useQuote } from "../../lib/useQuote";
import { useTickFlash } from "../../lib/useTickFlash";
import type { QuoteState } from "../../lib/wsClient";
import { chartHref } from "../../pages/Chart/chartRoute";

/**
 * The fixed futures at the left of the status bar: /ES /NQ /CL /GC /ZB, each with its live price and its
 * change on the day in percent, green with an up arrow or red with a down one, flashing on every tick, and
 * a link to its chart; the change in points is on the hover. In a window under 1320px (styles.css) the
 * percent goes and the price takes the color beside its arrow; under 1100px /GC and /ZB move into the
 * scrolling tape (`TickerTape`), and on a phone the three left take a row of their own.
 *
 * The contract for each product comes from the server (`state/futures_contracts.json`, the broker's
 * own answer, never assembled here); the prices ride the ordinary quote socket, so a contract the
 * streamer does not carry still quotes through the console's own DXLink session. The change is
 * against the feed's own prior settle (DXLink's Summary event) and is only drawn for a live price:
 * a cached price (DXLink down) renders muted with no change, rather than a change measured between
 * two numbers from different sources. An unresolved contract renders a dash with the reason on hover.
 */

const REASONS: Record<string, string> = {
  no_map: "no contract map — scripts/refresh_futures_contracts.py has not run",
  map_stale: "contract map is over five days old and may name a rolled contract",
  not_in_map: "this product is not in the contract map yet — the next contract refresh adds it",
};

/** Treasury bond futures are quoted in 32nds: 115.5 prints as 115'16. */
function thirtySeconds(v: number): string {
  let whole = Math.floor(v);
  let ticks = Math.round((v - whole) * 32);
  if (ticks === 32) {
    whole += 1;
    ticks = 0;
  }
  return `${String(whole)}'${String(ticks).padStart(2, "0")}`;
}

/** The 10-year note trades in halves of a 32nd, written with a plus: 105.984375 prints as 105'31+. */
function halfThirtySeconds(v: number): string {
  const halves = Math.round(v * 64);
  return `${thirtySeconds(Math.floor(halves / 2) / 32)}${halves % 2 === 1 ? "+" : ""}`;
}

export function formatPrice(product: string, v: number): string {
  if (product === "ZB") return thirtySeconds(v);
  if (product === "ZN") return halfThirtySeconds(v);
  return v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function formatPct(v: number): string {
  return `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(2)}%`;
}

export function formatChange(product: string, v: number): string {
  const sign = v > 0 ? "+" : v < 0 ? "−" : "";
  return `${sign}${formatPrice(product, Math.abs(v))}`;
}

export interface ChipState {
  price: number | undefined;
  /** Against the feed's prior settle; undefined unless the price is the feed's own. */
  change: number | undefined;
  changePct: number | undefined;
  tone: "" | "futures-chip-up" | "futures-chip-down" | "futures-chip-cached";
}

/** What a chip shows for a quote. Pure, so the colour rule is testable without a socket. */
export function chipState(q: QuoteState | undefined): ChipState {
  const price = q?.last ?? (q?.bid !== undefined && q?.ask !== undefined ? (q.bid + q.ask) / 2 : undefined);
  const live = q?.source === "dxlink";
  const change = live && price !== undefined && q?.prevClose !== undefined ? price - q.prevClose : undefined;
  const changePct = change !== undefined && q?.prevClose !== undefined && q.prevClose !== 0 ? (change / q.prevClose) * 100 : undefined;
  const tone =
    q !== undefined && !live
      ? "futures-chip-cached"
      : change === undefined || change === 0
        ? ""
        : change > 0
          ? "futures-chip-up"
          : "futures-chip-down";
  return { price, change, changePct, tone };
}

/** What a contract's hover says, one fact a line. */
export function quoteTitle(entry: FuturesTickerEntry, q: QuoteState | undefined): string[] {
  if (entry.reason !== null) return [`${entry.name}: ${REASONS[entry.reason] ?? entry.reason}`];
  const { change } = chipState(q);
  return [
    `${entry.name} · ${entry.contract ?? entry.streamerSymbol ?? ""}`,
    entry.expiration !== null ? `expires ${entry.expiration}` : null,
    q?.prevClose !== undefined ? `prior settle ${formatPrice(entry.product, q.prevClose)}` : null,
    change !== undefined ? `${formatChange(entry.product, change)} points on the day` : null,
    q !== undefined && q.source !== "dxlink" ? "cached price (live feed down), no change shown" : null,
  ].filter((s) => s !== null);
}

function Tick({ entry }: { entry: FuturesTickerEntry }) {
  const q = useQuote(entry.streamerSymbol ?? "");
  const chipRef = useRef<HTMLAnchorElement>(null);
  useTickFlash(chipRef, q);

  const { price, change, changePct, tone } = chipState(q);
  return (
    <Link ref={chipRef} to={chartHref(entry.label, "5m")} className={`futures-chip ${tone}`} title={quoteTitle(entry, q).join(" · ")}>
      <span className="futures-chip-symbol">{entry.label}</span>
      <span className="futures-chip-price">{price !== undefined ? formatPrice(entry.product, price) : "—"}</span>
      {change !== undefined && changePct !== undefined && (
        <span className="futures-chip-change">
          {change > 0 ? "▲" : change < 0 ? "▼" : ""}
          <span className="futures-chip-pct">{Math.abs(changePct).toFixed(2)}%</span>
        </span>
      )}
    </Link>
  );
}

export function FuturesTicker() {
  const { data } = useFuturesTicker();
  if (data === undefined) return null;
  return (
    <div className="futures-ticker" role="group" aria-label="futures">
      {data.entries.map((e) => (
        <Tick key={e.product} entry={e} />
      ))}
    </div>
  );
}
