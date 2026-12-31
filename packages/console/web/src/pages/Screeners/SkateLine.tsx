import type { SkateBand, SkateSide } from "@console/shared";
import { fmtFrac, plural } from "../../lib/format";
import { shortDay } from "../Earnings/EarningsParts";
import { BOTH_SIDES_TITLE, SKATE_BAND_LABEL, SOFT_PASS_TITLE, skateDollars, type SkateLens } from "./skateRows";

/**
 * What the same session's skate run found for the name picked on an income list (#994). Every figure, the
 * pick and both verdicts are the run file's (`technicals.skate`, through `skateRows.skateLens`); this only
 * words them. The list's trade, its filters and its order are untouched, and the Skate tab keeps the rest.
 */

/** The Skate tab, opened on this name, side, band and session. */
export function skateHref(symbol: string, side: SkateSide, band: SkateBand, day: string | null): string {
  const p = new URLSearchParams();
  if (day !== null) p.set("day", day);
  if (side === "P") p.set("side", "puts");
  if (band === "byExpiry") p.set("band", "by-expiry");
  // The Skate tab's own remembered premium floor could hide the very name the line names.
  p.set("premium", "0");
  p.set("q", symbol);
  return `/screeners/skate?${p.toString()}`;
}

export function SkateBlock({
  lens,
  band,
  run,
  cut,
  failed,
  waiting,
  onBand,
}: {
  /** Undefined where the run did not measure the name. */
  lens: SkateLens | undefined;
  band: SkateBand;
  /** Whether the list's own session has a run that reads. */
  run: boolean;
  /** That run stopped before the end, so a name it lacks may only not have been reached. */
  cut: boolean;
  failed: boolean;
  waiting: boolean;
  onBand: (b: SkateBand) => void;
}) {
  if (!run)
    return waiting && !failed ? null : (
      <p className="pk-skate-none">{failed && waiting ? "The skate run could not be read." : "No skate run reads for this day."}</p>
    );
  if (lens === undefined)
    return (
      <p className="pk-skate-none">
        {cut ? "That day’s skate run was cut short and has no reading for this name." : "Skate did not measure this name."}
      </p>
    );
  const v = lens.kind === "pick" ? lens.view : null;
  return (
    <div className="pk-skate">
      <div className="pk-skate-head">
        <b>Same name on skate</b>
        <span className="mode-toggle" role="group" aria-label="skate band">
          {(["fixed", "byExpiry"] as const).map((b) => (
            <button
              key={b}
              type="button"
              className={b === band ? "mode-btn active" : "mode-btn"}
              aria-pressed={b === band}
              title={b === "fixed" ? "The band is one distance at every expiry" : "The band widens with the expiry"}
              onClick={() => onBand(b)}
            >
              {SKATE_BAND_LABEL[b]}
            </button>
          ))}
        </span>
      </div>
      {v === null ? (
        <p>No strike on this band passes the skate screen’s hard limits.</p>
      ) : (
        <>
          <dl>
            <div>
              <dt>
                {shortDay(v.best.expiry)}, {plural(v.pick.days, "day")}
              </dt>
              <dd>
                {v.pick.strike}
                {v.row.side}
              </dd>
            </div>
            {v.pick.skate === null ? null : (
              <div>
                <dt>of past days held</dt>
                <dd>{fmtFrac(v.pick.skate, 0)}</dd>
              </div>
            )}
            {v.pick.impliedSkate === null ? null : (
              <div>
                <dt>priced in</dt>
                <dd>{fmtFrac(v.pick.impliedSkate, 0)}</dd>
              </div>
            )}
            {v.pick.perDayBid === null ? null : (
              <div>
                <dt>per day, on the bid</dt>
                <dd>{skateDollars(v.pick.perDayBid)}</dd>
              </div>
            )}
          </dl>
          <div className="pk-skate-chips">
            {v.pick.soft.all ? (
              <span className="chip chip-ok" title={`${SOFT_PASS_TITLE}. Not a tested edge.`}>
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
          </div>
        </>
      )}
    </div>
  );
}
