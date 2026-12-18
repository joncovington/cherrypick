import { Link } from "react-router-dom";
import { BarChart } from "../../components/Charts";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { Tile } from "../../components/performance/Tile";
import { TileGrid } from "../../components/performance/TileGrid";
import { fmtCash, fmtMoney, plural } from "../../lib/format";

export interface EarningsAnalytics {
  /** The strategy arms' alone, split by the server: the advised twins are in `setApart`, the
   *  filtered arm (#2110) in `filtered`, the exit arm in `exitArm`. */
  kpis: {
    totalNet: number;
    closedTrades: number;
    expectancy: number | null;
    strategiesActive: number;
    sessions: number;
    held: number;
    arms: number;
  };
  openPositions: Array<{
    strategy: string;
    symbol: string;
    quantity: number | null;
    price: number | null;
    credit: number | null;
    netOfCost: number | null;
    maxLoss: number | null;
    entryCost: number | null;
    expiration: string | null;
  }>;
  weekly: Array<{ week: string; net: number }>;
  setApart: { arms: number; trades: number; net: number };
  filtered?: { arms: number; trades: number; net: number };
  exitArm?: { arms: number; trades: number; net: number };
}

/** The weeks the weekly-net chart draws. */
const WEEKS = 16;

const tone = (v: number | null): "pos" | "neg" | "dim" => (v === null || v === 0 ? "dim" : v > 0 ? "pos" : "neg");

/** The pooled scope, named on every tile that adds arms together. */
export function scopeWords(arms: number): string {
  return plural(arms, "arm");
}

/**
 * The five figures that lead earnings' today, over the strategy arms alone: closed net, what they hold
 * at its mark, the two together, the sessions with a close and the expectancy. Earnings has no reader
 * that marks a held position whole yet (#1737), so a position held now reads open as "—" and the marked
 * net with it, never a partial number. No pooled deepest fall: an arm's fall is on its own page.
 */
export function EarningsStrip({ a }: { a: EarningsAnalytics }) {
  const scope = scopeWords(a.kpis.arms);
  const held = a.kpis.held;
  const net = a.kpis.totalNet;
  return (
    <TileGrid count={5}>
      <Tile
        label={`closed net · ${scope}`}
        value={fmtCash(net)}
        tone={tone(net)}
        note={`${plural(a.kpis.closedTrades, "trade")} · after every cost`}
      />
      <Tile
        label="open, marked"
        value={held === 0 ? "none held" : "—"}
        tone="dim"
        note={held === 0 ? "nothing carrying risk" : `${plural(held, "position")} held · not marked yet`}
      />
      <Tile
        label={`marked net · ${scope}`}
        value={held === 0 ? fmtCash(net) : "—"}
        tone={held === 0 ? tone(net) : "dim"}
        note={held === 0 ? "closed: nothing open" : "waits on the open mark"}
      />
      <Tile label={`sessions · ${scope}`} value={String(a.kpis.sessions)} tone="dim" note="with a close" />
      <Tile
        label="expectancy / trade"
        value={a.kpis.expectancy === null ? "—" : fmtCash(a.kpis.expectancy)}
        tone={tone(a.kpis.expectancy)}
        note={`${scope}, net of costs`}
      />
    </TileGrid>
  );
}

/** A set-apart group on a line of its own (the advised twins, or the filtered arm): in no figure
 *  above, each with its card in performance. */
export function SetApartLine({ s, label = "advised twins" }: { s: EarningsAnalytics["setApart"]; label?: string }) {
  if (s.trades === 0) return null;
  return (
    <section className="card lv-12 ar-waiting" aria-label="set apart">
      <span>
        Set apart · {label}, {plural(s.arms, "arm")}
      </span>
      <span className={s.net >= 0 ? "pnl-pos" : "pnl-neg"}>{fmtMoney(s.net)}</span>
      <span className="muted">
        {plural(s.trades, "trade")} · in no figure above · each on its own card in <Link to="/earnings/performance">performance</Link>
      </span>
    </section>
  );
}

/**
 * earnings' today, above the day's numbers: where the strategy arms stand over the era, the weekly
 * net beside the strip, and the advised twins and the filtered arm each set apart on a line of
 * their own (owner's calls, 2026-12-06 and #2110, as #1738 for MEIC). earnings holds positions across sessions (a winner up to three, a
 * loser closes on the first morning), so the era's figures lead and the day follows. Tones are
 * signs, never verdicts.
 */
export function EarningsSession({ analytics, loading }: { analytics: EarningsAnalytics | undefined; loading: boolean }) {
  const a = analytics;
  const scope = a === undefined ? "the strategy arms" : scopeWords(a.kpis.arms);
  return (
    <div className="pf-layout">
      <Section concept="stand" tag="the era" question="Where do the strategy arms stand?">
        <Card title={`weekly net · ${scope}`} collapseKey="earnings-today-weekly">
          {a !== undefined && a.weekly.length > 0 ? (
            <>
              <BarChart bars={a.weekly.slice(-WEEKS).map((w) => ({ x: w.week, y: w.net }))} height={220} />
              <div className="pf-legend pf-legend-small">
                <span>
                  <span className="pf-swatch" style={{ background: "var(--pos)" }} aria-hidden="true" />
                  week net, up
                </span>
                <span>
                  <span className="pf-swatch" style={{ background: "var(--neg)" }} aria-hidden="true" />
                  week net, down
                </span>
                <span className="muted">last {Math.min(WEEKS, a.weekly.length)} weeks · net of costs</span>
              </div>
            </>
          ) : (
            <p className="muted">{loading ? "reading…" : "nothing closed in this era yet"}</p>
          )}
        </Card>
        <Card title={`where it stands · ${scope}`} collapseKey="earnings-today-strip">
          {a === undefined ? <p className="muted">{loading ? "reading…" : "—"}</p> : <EarningsStrip a={a} />}
        </Card>
        {a !== undefined && <SetApartLine s={a.setApart} />}
        {a?.filtered !== undefined && <SetApartLine s={a.filtered} label="filtered arm" />}
        {a?.exitArm !== undefined && <SetApartLine s={a.exitArm} label="exit arm" />}
      </Section>
    </div>
  );
}
