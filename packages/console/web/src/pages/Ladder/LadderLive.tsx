import type { LadderLiveStatus } from "@console/shared";
import { Link } from "react-router-dom";

/**
 * What the ladder's frame shows under Live on the tabs with no header of their own: the badge, and one line where
 * a tab has no live read. READ ONLY: the mode is the module's own (`live_loop --status`), and nothing here can arm,
 * disarm, halt or place an order. LIVE and dry-run are told apart and never merged.
 */

/** The badge the ladder frame wears under Live: LIVE only on an explicit `live.dry_run: false`. */
export function LiveModeBadge({ status }: { status: LadderLiveStatus | undefined }) {
  const mode = status?.ok === true ? status.mode : null;
  return (
    <span className={mode === "live" ? "badge badge-live" : "badge badge-dryrun"}>
      {mode === "live" ? "LIVE" : mode === null ? "MODE ?" : "DRY-RUN"}
    </span>
  );
}

/** Any tab with no live read yet: one line and a way back to today, never the paper book's figures under a live label. */
export function LadderNoLiveRead() {
  return (
    <div className="pf-layout">
      <p className="muted" role="note">
        No live read for this tab. <Link to="/ladder/summary?mode=live">Back to today</Link>
      </p>
    </div>
  );
}
