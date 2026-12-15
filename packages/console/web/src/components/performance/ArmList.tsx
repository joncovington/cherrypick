import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import type { ArmStanding, PerformanceModuleId, TradingMode } from "@console/shared";
import { fmtMoney } from "../../lib/format";
import { useModulePerformance } from "../../lib/api";

/** Each arm's standing in `module`, by tag. A standing does not depend on the window (it is the
 *  module's registry and config), so this reads every era: an arm with no trade in the current one,
 *  shown under an older era, still has its standing. */
export function useArmStandings(module: PerformanceModuleId, mode: TradingMode = "paper"): Map<string, ArmStanding | undefined> {
  return new Map((useModulePerformance(module, "ALL", mode).data?.groups ?? []).map((g) => [g.tag, g.standing]));
}

/** One arm's row: where it stands and what says how it went. Every figure is the server's. */
export interface ArmListRow {
  tag: string;
  standing?: ArmStanding;
  sessions: number | null;
  trades: number | null;
  net: number | null;
  /** Its deepest fall below a previous high, as a loss (zero or below). */
  fall: number | null;
  /** The row's worst single figure (a session or a trade, as `worstHead` says), as signed net. */
  worst: number | null;
}

type Kind = ArmStanding["kind"];

/** What each standing means, in the list's order: the list's group notes and the arm page's line. */
export const STANDING_NOTE: Record<Kind, string> = {
  trading: "enters on today’s rule",
  retired: "still configured, opens nothing new; its record stays",
  history: "no longer in the config: kept as a record, never pooled with any arm",
};

const KINDS = Object.keys(STANDING_NOTE) as Kind[];

const kindOf = (r: { standing?: ArmStanding }): Kind => r.standing?.kind ?? "trading";

/** The arm a picker opens on: the address's, else the first still trading, else the first not
 *  history, else the first listed. */
export function openingArm(rows: ReadonlyArray<{ tag: string; standing?: ArmStanding }>, asked: string | null): string | null {
  if (asked !== null && rows.some((r) => r.tag === asked)) return asked;
  return (rows.find((r) => kindOf(r) === "trading") ?? rows.find((r) => kindOf(r) !== "history") ?? rows[0])?.tag ?? null;
}

const tone = (v: number | null) => (v === null ? "" : v >= 0 ? "pnl-pos" : "pnl-neg");
const num = (v: number | null) => (v === null ? "—" : String(v));

/** The history fold's button: "▸ Show 1 history arm", "▸ Show 3 history arms", or "▾ Hide history arms". */
export function historyFoldLabel(open: boolean, count: number): string {
  if (open) return "▾ Hide history arms";
  return `▸ Show ${String(count)} history arm${count === 1 ? "" : "s"}`;
}

/** A tag broken after its last colon, so a long one wraps there rather than mid-word. */
function TagName({ tag }: { tag: string }) {
  const cut = tag.lastIndexOf(":") + 1;
  return (
    <span className="al-tag">
      {tag.slice(0, cut)}
      <wbr />
      {tag.slice(cut)}
    </span>
  );
}

/** A standing in a word or two: "retired" with its date where known; trading says nothing. */
export function standingLabel(s: ArmStanding | undefined): string | null {
  if (s === undefined || s.kind === "trading") return null;
  if (s.kind === "history") return "history";
  return s.since === null ? "retired" : `retired ${s.since}`;
}

/**
 * Every arm under where it stands: trading, retired (still configured, opens nothing new) and history
 * (no longer in the config, folded until asked for). Each row says how the arm went: sessions, trades,
 * net, its deepest fall and its worst figure. A row is a link to the arm's page (`href`), or picks the
 * arm the page shows below (`onPick`). Fits 768 and 390: the name wraps at its last colon, and on a
 * phone the figures sit under the name.
 */
export function ArmList({
  rows,
  worstHead,
  href,
  picked = null,
  onPick,
}: {
  rows: ArmListRow[];
  /** What `worst` is: "worst session" or "worst trade". */
  worstHead: string;
  href?: (tag: string) => string;
  picked?: string | null;
  onPick?: (tag: string) => void;
}) {
  const pickedKind = rows.find((r) => r.tag === picked)?.standing?.kind;
  const [showHistory, setShowHistory] = useState(pickedKind === "history");
  // Picking a history arm later (the address moved) opens the fold, so the picked row shows.
  useEffect(() => {
    if (pickedKind === "history") setShowHistory(true);
  }, [pickedKind]);
  const groups = KINDS.map((kind) => ({ kind, note: STANDING_NOTE[kind], rows: rows.filter((r) => kindOf(r) === kind) })).filter(
    (g) => g.rows.length > 0,
  );
  return (
    <div className="al">
      {groups.length > 1 && (
        <p className="al-counts">
          {groups.map((g, i) => (
            <span key={g.kind}>
              {i > 0 && " · "}
              <b>{g.rows.length}</b> {g.kind}
            </span>
          ))}
        </p>
      )}
      <div className="al-grid" role="group" aria-label={href ? "Arms: each opens its own page" : "Arms: pick one to show it below"}>
        <div className="al-hdr" aria-hidden="true">
          <span>arm</span>
          <span>
            <span className="al-long">sessions with a close</span>
            <span className="al-short">sessions</span>
          </span>
          <span>trades</span>
          <span>net</span>
          <span>
            <span className="al-long">deepest fall</span>
            <span className="al-short">fall</span>
          </span>
          <span>
            <span className="al-long">{worstHead}</span>
            <span className="al-short">worst</span>
          </span>
          <span />
        </div>
        {groups.map((g) => {
          const folded = g.kind === "history" && !showHistory;
          return (
            <div key={g.kind} className="al-group">
              <div className="al-gh">
                <span className="al-gname">
                  {g.kind} · {g.rows.length}
                </span>
                <span className="al-gnote">{g.note}</span>
              </div>
              {g.kind === "history" && (
                <button type="button" className="al-fold" aria-expanded={showHistory} onClick={() => setShowHistory((v) => !v)}>
                  {historyFoldLabel(showHistory, g.rows.length)}
                </button>
              )}
              {!folded &&
                g.rows.map((r) => {
                  const status = standingLabel(r.standing);
                  const fallCls = r.fall === null || r.fall === 0 ? "" : "pnl-neg";
                  const worstCls = tone(r.worst);
                  const cells = (
                    <>
                      <span className="al-nm">
                        <TagName tag={r.tag} />
                        {status !== null && <span className="al-st">{status}</span>}
                      </span>
                      <span className="al-c num">{num(r.sessions)}</span>
                      <span className="al-c num">{num(r.trades)}</span>
                      <span className={`al-c al-net num ${tone(r.net)}`}>{fmtMoney(r.net)}</span>
                      <span className={`al-c num ${fallCls}`}>{fmtMoney(r.fall)}</span>
                      <span className={`al-c num ${worstCls}`}>{fmtMoney(r.worst)}</span>
                      <span className="al-m">
                        <span>
                          <span className="num">{num(r.sessions)}</span> sessions with a close ·{" "}
                          <span className="num">{num(r.trades)}</span> trades
                        </span>
                        <span>
                          fall <span className={`num ${fallCls}`}>{fmtMoney(r.fall)}</span>
                        </span>
                        <span>
                          worst <span className={`num ${worstCls}`}>{fmtMoney(r.worst)}</span>
                        </span>
                      </span>
                      <span className="al-go" aria-hidden="true">
                        {href ? "›" : ""}
                      </span>
                    </>
                  );
                  const cls = `al-row${g.kind === "trading" ? "" : " al-faint"}${r.tag === picked ? " is-picked" : ""}`;
                  return href ? (
                    <Link key={r.tag} className={cls} to={href(r.tag)} aria-label={`Open ${r.tag}'s page`}>
                      {cells}
                    </Link>
                  ) : (
                    <button
                      key={r.tag}
                      type="button"
                      className={cls}
                      aria-pressed={r.tag === picked}
                      onClick={() => onPick?.(r.tag)}
                      title={`Show ${r.tag} below`}
                    >
                      {cells}
                    </button>
                  );
                })}
            </div>
          );
        })}
      </div>
    </div>
  );
}
