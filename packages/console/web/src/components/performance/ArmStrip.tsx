import type { ArmMarked, ModulePerformanceGroup, PerformanceModuleId } from "@console/shared";
import { fmtCash, plural } from "../../lib/format";
import { dayMonth } from "./SessionCalendar";
import { Tile } from "./Tile";
import { TileGrid } from "./TileGrid";

/** What one closed record is, per module, for the tiles' counts. */
const UNIT: Partial<Record<PerformanceModuleId, string>> = { ladder: "lot", meic: "condor" };

/** A module's word for one closed record: `condor`, `lot`, else `trade`. */
export function recordUnit(module: PerformanceModuleId): string {
  return UNIT[module] ?? "trade";
}

/** `25 Nov 11:44` from an ISO time with its offset, read in the offset's own clock (ET). */
function when(iso: string): string {
  return `${dayMonth(iso.slice(0, 10))} ${iso.slice(11, 16)}`;
}

/** A group's closed net and its sessions with a close, as its reading states them (the sessions
 *  falling back to the days it has nets for). */
export function armNetAndSessions(g: ModulePerformanceGroup): { net: number | null; sessions: number } {
  return {
    net: typeof g.reading["net_pnl"] === "number" ? g.reading["net_pnl"] : null,
    sessions: typeof g.reading["sessions"] === "number" ? g.reading["sessions"] : g.sessionNets.length,
  };
}

/** A group for an arm that holds positions and closed nothing in the read (`core.metrics read`'s
 *  `held`): no reading of its own, only its holdings at their marks. */
export function heldGroup(tag: string, marked: ArmMarked): ModulePerformanceGroup {
  return { tag, reading: { sample: 0, net_pnl: 0, sessions: 0 }, sessionNets: [], tradeNets: [], strip: "marked", marked };
}

/**
 * The deepest an arm fell below its high, as the strip and the arm list both read it: marked whole
 * where its module marks its arms (`marked.deepest`, 0 when never below its high), else its closed
 * fall by session (`underwater.max`).
 */
export function armFall(g: ModulePerformanceGroup): { value: number | null; note: string } {
  const m = g.marked;
  if (m === undefined) return { value: g.underwater?.max ?? null, note: "closed, by session" };
  if (m.deepest === null) return { value: 0, note: "marked: never below its high" };
  return { value: m.deepest.depth, note: `marked · ${when(m.deepest.at)}, from ${fmtCash(m.deepest.high)}` };
}

export function tone(v: number | null): "pos" | "neg" | "dim" {
  return v === null || v === 0 ? "dim" : v > 0 ? "pos" : "neg";
}

/**
 * The five figures that lead an arm's record: closed net, what it holds at its mark, the two
 * together, the deepest the two fell below their high, and its sessions. The marked three and the
 * fall come from one replay (`core.excursions.armmarked`), so they reconcile; a module that holds
 * nothing past the close has nothing to mark and its fall is by session (`underwater`). Which strip an
 * arm draws is `g.strip` (`core.metrics read`): none for a module that holds positions and does not yet
 * mark its arms whole, since a fall by session alone reads $0 for an arm that sank between closes.
 */
export function ArmStrip({
  module,
  g,
  until = null,
  ruled = true,
}: {
  module: PerformanceModuleId;
  g: ModulePerformanceGroup;
  until?: string | null;
  /** False where the strip is a card of its own (MEIC's arm page), not the head of the arm's card. */
  ruled?: boolean;
}) {
  const unit = recordUnit(module);
  const sample = typeof g.reading["sample"] === "number" ? g.reading["sample"] : null;
  const { net: closedNet, sessions: withClose } = armNetAndSessions(g);
  // Every session the loop ran, where its log says so (a quiet one is in the calendar); else the closes.
  const days = (g.calendar ?? []).filter((d) => until === null || d.date <= until);
  const sessions = days.some((d) => d.quiet === true)
    ? { count: days.filter((d) => d.net !== undefined).length, note: `${String(withClose)} with a close` }
    : { count: withClose, note: "with a close" };
  const m = g.marked;
  const open =
    m === undefined
      ? { value: "none", tone: "dim" as const, note: "nothing held past the close" }
      : m.open_n === 0
        ? { value: "none", tone: "dim" as const, note: "nothing held" }
        : {
            value: fmtCash(m.open),
            tone: tone(m.open),
            // A position held now with no usable mark leaves the open figure unknown, never partial.
            note: `${plural(m.open_n, unit)} held · ${
              m.open === null ? "not every one marked" : `${m.at} ${m.as_of?.slice(11, 16) ?? ""}`.trim()
            }`,
          };
  const markedNet = m === undefined ? closedNet : m.marked;
  const fall = armFall(g);
  // A position never marked while held adds nothing to the fall until it closes: say how many.
  const blind = m?.unmarked ? ` · leaves out ${plural(m.unmarked, unit)} with no mark` : "";
  return (
    <TileGrid count={5} style={ruled ? { marginBottom: 12, paddingBottom: 12, borderBottom: "1px solid var(--border)" } : undefined}>
      <Tile
        label="closed net"
        value={fmtCash(closedNet)}
        tone={tone(closedNet)}
        note={sample === null ? undefined : sample === 0 ? "nothing closed in this read" : `${plural(sample, unit)} · after every cost`}
      />
      <Tile label="open, marked" value={open.value} tone={open.tone} note={open.note} />
      <Tile
        label="marked net"
        value={fmtCash(markedNet)}
        tone={tone(markedNet)}
        note={m === undefined ? "closed: nothing open" : "closed + open, before closing costs"}
      />
      <Tile
        label="deepest below its high"
        value={fall.value === null ? "—" : fall.value === 0 ? "$0.00" : fmtCash(fall.value)}
        tone={fall.value === null || fall.value === 0 ? "dim" : "neg"}
        note={`${fall.note}${blind}`}
      />
      <Tile label="sessions" value={String(sessions.count)} tone="dim" note={sessions.note} />
    </TileGrid>
  );
}
