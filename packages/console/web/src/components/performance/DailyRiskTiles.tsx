import { fmtMoney } from "../../lib/format";
import { HelpSection, HelpWarn } from "../CardHelp";
import { Tile } from "./Tile";
import { TileGrid } from "./TileGrid";

/** `analytics/riskMetrics.ts`'s RiskSummary, as the flies and MEIC performance endpoints serve it. */
export interface DailyRisk {
  sharpe: number | null;
  sortino: number | null;
  calmar: number | null;
  recoveryFactor: number | null;
  sampleSize: number;
  undersampledFlag: boolean;
  sharpeOverfitFlag: boolean;
}

/** Settled condors without recorded fees in the window, and the first day holding one: the daily
 *  series has no net from that day, so the ratios and the drawdown over it are n/r. */
export interface UnrecordedFees {
  condors: number;
  from: string | null;
}

/** True when the window holds a day whose net is unknown for want of fees. */
export function feesGap(fees: UnrecordedFees | undefined): fees is UnrecordedFees & { from: string } {
  return fees !== undefined && fees.from !== null;
}

/** "n/r from 2026-06-29: 1 condor's fees are not recorded" */
export function feesGapWords(fees: UnrecordedFees & { from: string }): string {
  const who = fees.condors === 1 ? "1 condor's fees are" : `${String(fees.condors)} condors' fees are`;
  return `n/r from ${fees.from}: ${who} not recorded`;
}

function ratio(v: number | null, nr = false): string {
  if (nr) return "n/r";
  return v === null ? "—" : v.toFixed(2);
}

function tone(v: number | null): "pos" | "neg" | "dim" {
  if (v === null) return "dim";
  return v >= 0 ? "pos" : "neg";
}

/**
 * The daily-series risk row both 0DTE performance tabs carry, from the one `riskSummary` — so the
 * flies and MEIC pages show the same six tiles in the same order and say the same thing about them.
 * They had drifted: flies showed sessions and max drawdown but no recovery factor, MEIC the reverse,
 * and only MEIC said when the sample was too thin to read.
 *
 * `maxDrawdown` is the page's own curve figure (peak-to-trough of cumulative DAILY net), passed in
 * rather than recomputed so the tile and the underwater chart beside it cannot disagree.
 */
export function DailyRiskTiles({
  risk,
  maxDrawdown,
  fees,
}: {
  risk: DailyRisk | undefined;
  maxDrawdown: number | null;
  /** MEIC's: where the daily series stops for unrecorded fees. Every tile but the sessions is then n/r. */
  fees?: UnrecordedFees;
}) {
  const n = risk?.sampleSize ?? 0;
  const nr = feesGap(fees);
  return (
    <>
      <TileGrid count={6}>
        <Tile
          label="sharpe (daily, ann.)"
          value={ratio(risk?.sharpe ?? null, nr)}
          tone={tone(risk?.sharpe ?? null)}
          n={n}
          nUnit="sessions"
        />
        <Tile
          label="sortino (daily, ann.)"
          value={ratio(risk?.sortino ?? null, nr)}
          tone={tone(risk?.sortino ?? null)}
          n={n}
          nUnit="sessions"
        />
        <Tile label="calmar" value={ratio(risk?.calmar ?? null, nr)} tone={tone(risk?.calmar ?? null)} />
        <Tile
          label="recovery factor"
          value={ratio(risk?.recoveryFactor ?? null, nr)}
          tone={tone(risk?.recoveryFactor ?? null)}
          title="net P&L over the largest daily drawdown"
        />
        <Tile
          label="max drawdown (daily)"
          value={nr ? "n/r" : fmtMoney(maxDrawdown === null ? null : -maxDrawdown)}
          tone={nr || maxDrawdown === null || maxDrawdown === 0 ? "dim" : "neg"}
          afterFees
        />
        <Tile label="sessions" value={risk === undefined ? "—" : String(n)} tone="dim" />
      </TileGrid>
    </>
  );
}

/** The flag a card holding these tiles wears: a thin sample leads, then an implausible Sharpe. */
export function dailyRiskFlag(risk: DailyRisk | undefined, fees?: UnrecordedFees): string | undefined {
  if (feesGap(fees)) return "fees not recorded";
  if (risk?.undersampledFlag === true) return "too few sessions";
  if (risk?.sharpeOverfitFlag === true) return "sharpe on a small sample";
  return undefined;
}

/** What the tiles are, for the card's ?: the warnings first when they apply, then how they are read. */
export function dailyRiskNote(risk: DailyRisk | undefined, fees?: UnrecordedFees) {
  const n = risk?.sampleSize ?? 0;
  return (
    <>
      {feesGap(fees) && (
        <HelpWarn title="Fees not recorded">
          <p>
            {feesGapWords(fees)}, so that day has no net and the daily series stops before it. Ratios and a drawdown over part of the window
            would read as the whole, so they are n/r until the fees are recorded.
          </p>
        </HelpWarn>
      )}
      {risk?.undersampledFlag === true && (
        <HelpWarn title="Too few sessions">
          <p>Too few sessions for these ratios to mean anything yet; they describe this stretch, not the strategy.</p>
        </HelpWarn>
      )}
      {risk?.sharpeOverfitFlag === true && (
        <HelpWarn title="Sharpe on a small sample">
          <p>Sharpe above 3 on a sample this small is a warning about the sample, not a stronger pass.</p>
        </HelpWarn>
      )}
      <HelpSection title="The ratios">
        <p>
          Annualised on 252 sessions from {n} of them, against a $100k drawing base the books do not trade. Recovery factor is net P&amp;L
          over the largest daily drawdown.
        </p>
      </HelpSection>
    </>
  );
}
