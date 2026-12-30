import type { LadderLiveStatus } from "@console/shared";

/**
 * The badge the ladder's frame shows under Live on the one tab with no header of its own. READ ONLY: the mode is the
 * module's own (`live_loop --status`), and nothing here can arm, disarm, halt or place an order. LIVE and dry-run are
 * told apart and never merged.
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
