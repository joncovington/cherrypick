import type { SkateBand, SkateRow, SkateSide } from "@console/shared";
import { Link } from "react-router-dom";
import { fmtFrac } from "../../lib/format";
import { dayMonth } from "../Live/TradeCard";
import { BOTH_SIDES_TITLE, SKATE_BAND_LABEL, SOFT_PASS_TITLE, otherBand, skateDollars, skatePoints, type SkateLens } from "./skateRows";

/**
 * The income list's skate line (#994): what the same session's skate run found for a name the list
 * carries, under the list's own row. Every figure, the pick and both verdicts are the run file's
 * (`technicals.skate`, through `skateRows.skateLens`); this only words them. The list's trade, its
 * filters and its order are untouched, and the Skate tab keeps everything else: the names the list
 * does not carry, its own filters and the forward record. The line links there.
 */

/** The Skate tab, opened on this name, side, band and session. */
function skateHref(symbol: string, side: SkateSide, band: SkateBand, day: string | null): string {
  const p = new URLSearchParams();
  if (day !== null) p.set("day", day);
  if (side === "P") p.set("side", "puts");
  if (band === "byExpiry") p.set("band", "by-expiry");
  // The Skate tab's own remembered premium floor could hide the very name the line names.
  p.set("premium", "0");
  p.set("q", symbol);
  return `/screeners/skate?${p.toString()}`;
}

/** One band's read in words: the strike, its best expiry, the bid per day and the skate rate. */
function bandWords(row: SkateRow, band: SkateBand): string | null {
  const read = row.bands[band];
  if (read.best === null || read.pick === null || !read.pick.hard) return null;
  const p = read.pick;
  // A rate the run did not record is left out of the sentence, never printed as a dash in it.
  return [
    `${p.strike}${row.side}`,
    dayMonth(read.best.expiry),
    `${p.days} d`,
    p.perDayBid === null ? null : `${skateDollars(p.perDayBid)} per day on the bid`,
    p.skate === null ? null : `skated ${fmtFrac(p.skate, 1)} of past days`,
    p.impliedSkate === null ? null : `${fmtFrac(p.impliedSkate, 1)} implied`,
    p.gap === null ? null : skatePoints(p.gap),
  ]
    .filter((s): s is string => s !== null)
    .join(" · ");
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
        <span className="chip chip-ok" title={SOFT_PASS_TITLE}>
          passes
        </span>
      ) : (
        <span className="chip chip-warn" title="Misses a soft threshold: a marker, not a filter">
          soft miss
        </span>
      )}
      {/* The run's own flag (`both_sides`), never worked out here from the name's other side. */}
      {v.bothSides ? (
        <span className="chip chip-ok" title={BOTH_SIDES_TITLE}>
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
