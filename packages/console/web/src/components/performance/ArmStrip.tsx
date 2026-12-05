import type { ModulePerformanceGroup, PerformanceModuleId } from "@console/shared";
import { fmtCash, plural } from "../../lib/format";
import { Tile } from "./Tile";
import { TileGrid } from "./TileGrid";

/** The modules that hold nothing past the close: nothing open to mark, so the fall is by session. */
const ZERO_DTE: ReadonlySet<PerformanceModuleId> = new Set(["meic", "flies"] as PerformanceModuleId[]);

/** What one closed record is, per module, for the tiles' counts. */
const UNIT: Partial<Record<PerformanceModuleId, string>> = { ladder: "lot", meic: "condor" };

/** What a mark basis reads at, in a footer. */
const AT: Record<string, string> = { gross_at_bid: "bid" };

/** `25 Nov 11:44` from an ISO time with its offset, read in the offset's own clock (ET). */
function when(iso: string | null): string {
  if (iso === null) return "—";
  const day = new Date(iso.slice(0, 10) + "T00:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
  return `${day} ${iso.slice(11, 16)}`;
}

function tone(v: number | null): "pos" | "neg" | "dim" {
  return v === null || v === 0 ? "dim" : v > 0 ? "pos" : "neg";
}

/** Whether a group draws the strip: its module marks its arms whole, or holds nothing overnight. */
export function hasStrip(module: PerformanceModuleId, g: ModulePerformanceGroup): boolean {
  return g.marked !== undefined || ZERO_DTE.has(module);
}

/**
 * The five figures that lead an arm's record: closed net, what it holds at its mark, the two
 * together, the deepest the two fell below their high, and its sessions. The marked three and the
 * fall come from one replay (`core.excursions.armmarked`), so they reconcile; a module that holds
 * nothing past the close has nothing to mark and its fall is by session (`underwater`). A module that
 * holds positions and does not yet mark its arms whole draws no strip: a fall by session alone would
 * read $0 for an arm that sank between closes.
 */
export function ArmStrip({ module, g, until = null }: { module: PerformanceModuleId; g: ModulePerformanceGroup; until?: string | null }) {
  const unit = UNIT[module] ?? "trade";
  const sample = typeof g.reading["sample"] === "number" ? g.reading["sample"] : null;
  const closedNet = typeof g.reading["net_pnl"] === "number" ? g.reading["net_pnl"] : null;
  const withClose = typeof g.reading["sessions"] === "number" ? g.reading["sessions"] : g.sessionNets.length;
  const days = (g.calendar ?? []).filter((d) => until === null || d.date <= until);
  const ran = days.some((d) => d.quiet === true) ? days.filter((d) => d.net !== undefined).length : null;
  const m = g.marked;
  const at = m === undefined ? null : (AT[m.basis] ?? m.basis);
  const fall = m !== undefined ? (m.deepest?.depth ?? 0) : (g.underwater?.max ?? null);
  return (
    <TileGrid count={5} style={{ marginBottom: 12, paddingBottom: 12, borderBottom: "1px solid var(--border)" }}>
      <Tile
        label="closed net"
        value={fmtCash(closedNet)}
        tone={tone(closedNet)}
        note={sample === null ? undefined : `${plural(sample, unit)} · after every cost`}
      />
      {m === undefined ? (
        <Tile label="open, marked" value="none" tone="dim" note="nothing held past the close" />
      ) : (
        <Tile
          label="open, marked"
          value={m.open_n === 0 ? "none" : fmtCash(m.open)}
          tone={m.open_n === 0 ? "dim" : tone(m.open)}
          note={m.open_n === 0 ? "nothing held" : `${plural(m.open_n, unit)} held · ${at ?? ""} ${when(m.as_of).split(" ")[2] ?? ""}`.trim()}
        />
      )}
      <Tile
        label="marked net"
        value={fmtCash(m === undefined ? closedNet : m.marked)}
        tone={tone(m === undefined ? closedNet : m.marked)}
        note={m === undefined ? "closed: nothing open" : `closed + open, before closing costs`}
      />
      <Tile
        label="deepest below its high"
        value={fall === null ? "—" : fall === 0 ? "$0.00" : fmtCash(fall)}
        tone={fall === null || fall === 0 ? "dim" : "neg"}
        note={
          m === undefined
            ? "closed, by session"
            : m.deepest === null
              ? `marked: never below its high`
              : `marked · ${when(m.deepest.at)}, from ${fmtCash(m.deepest.high)}`
        }
      />
      <Tile label="sessions" value={String(ran ?? withClose)} tone="dim" note={ran === null ? "with a close" : `${String(withClose)} with a close`} />
    </TileGrid>
  );
}
