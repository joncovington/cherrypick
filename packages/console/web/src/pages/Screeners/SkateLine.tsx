import type { SkateBand, SkateRow, SkateSide } from "@console/shared";
import { Link } from "react-router-dom";
import { fmtFrac } from "../../lib/format";
import { otherBand, type SkateLens } from "./skateRows";

/**
 * The income list's skate line (#994): what the same session's skate run found for a name the list
 * carries, under the list's own row. Every figure, the pick and both verdicts are the run file's
 * (`technicals.skate`, through `skateRows.skateLens`); this only words them. The list's trade, its
 * filters and its order are untouched, and the Skate tab keeps everything else: the names the list
 * does not carry, its own filters and the forward record. The line links there.
 */

export const SKATE_BAND_LABEL: Record<SkateBand, string> = { fixed: "fixed", byExpiry: "by expiry" };

const DASH = "—";

/** "2026-12-04" -> "4 Dec". */
function dayMonth(iso: string | null): string {
  if (iso === null) return DASH;
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
}

function dollars(v: number | null): string {
  return v === null ? DASH : `$${v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

/** A rate difference in points: +4.2 pts. */
function points(v: number | null): string {
  if (v === null) return DASH;
  const p = v * 100;
  return `${p > 0 ? "+" : p < 0 ? "−" : ""}${Math.abs(p).toFixed(1)} pts`;
}

/** The Skate tab, opened on this name, side, band and session. */
export function skateHref(symbol: string, side: SkateSide, band: SkateBand, day: string | null): string {
  const p = new URLSearchParams();
  if (day !== null) p.set("day", day);
  if (side === "P") p.set("side", "puts");
  if (band === "byExpiry") p.set("band", "by-expiry");
  p.set("q", symbol);
  return `/screeners/skate?${p.toString()}`;
}

/** One band's read in words: the strike, its best expiry, the bid a day and the skate rate. */
function bandWords(row: SkateRow, band: SkateBand): string | null {
  const read = row.bands[band];
  if (read.best === null || read.pick === null || !read.pick.hard) return null;
  const p = read.pick;
  return `${p.strike}${row.side} · ${dayMonth(read.best.expiry)} · ${p.days} d · ${dollars(p.perDayBid)} a day on the bid · skated ${fmtFrac(p.skate, 1)} of past days · ${fmtFrac(p.impliedSkate, 1)} implied · ${points(p.gap)}`;
}

/** The line under a list row: the chosen band's pick with its verdicts, or why there is none. */
export function SkateNote({ lens, band, day }: { lens: SkateLens; band: SkateBand; day: string | null }) {
  if (lens.kind === "none") {
    return (
      <div className="sk-note is-none">
        <span>
          skate measured {lens.row.symbol} · no strike in the {SKATE_BAND_LABEL[band]} band passes its hard filters
        </span>
        <Link className="sk-note-link" to={skateHref(lens.row.symbol, lens.row.side, band, day)}>
          in skate ↗
        </Link>
      </div>
    );
  }
  const v = lens.view;
  return (
    <div className="sk-note">
      <b className="sk-note-head">skate</b>
      <span>{bandWords(v.row, band)}</span>
      {v.pick.soft.all ? (
        <span className="chip chip-ok" title="Passes every soft threshold">
          passes
        </span>
      ) : (
        <span className="chip chip-warn" title="Misses a soft threshold: a marker, not a filter">
          soft miss
        </span>
      )}
      {/* The run's own flag (`both_sides`), never worked out here from the name's other side. */}
      {v.bothSides ? (
        <span className="chip chip-ok" title="The run marks this name: its best call and its best put both pass every soft threshold on this band">
          both sides
        </span>
      ) : null}
      <Link className="sk-note-link" to={skateHref(v.row.symbol, v.row.side, band, day)}>
        in skate ↗
      </Link>
    </div>
  );
}

/** An opened row: the other band's read, beside the line's (which already shows the chosen one). */
export function SkateOtherBand({ lens, band }: { lens: SkateLens; band: SkateBand }) {
  const row = lens.kind === "pick" ? lens.view.row : lens.row;
  const other = otherBand(band);
  return (
    <div className="sk-band">
      <span className="sk-band-name">skate · {SKATE_BAND_LABEL[other]} band</span>
      <span>{bandWords(row, other) ?? "no strike passes the hard filters"}</span>
    </div>
  );
}
