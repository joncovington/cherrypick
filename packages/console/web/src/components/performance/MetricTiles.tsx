import type { OnPeakRisk } from "@console/shared";
import { fmtMoney, fmtNum, fmtPct, plural } from "../../lib/format";
import { Tile } from "./Tile";
import { TileGrid, tileCount } from "./TileGrid";

/**
 * The core calibration-reading tile row -- one `reading` object (a group's `calibration_reading`
 * dict, snake_case field names verbatim per `lib/api.ts::ModulePerformanceResult`'s own
 * convention). This is the suite-wide half every module's performance slide shares; a module's
 * own bespoke extras (MEIC's per-arm table, flies' completion/roll cards, ...) stay in that
 * module's own tab and are not reproduced here.
 *
 * Every accessor tolerates a missing/mistyped key rather than throwing -- an older reading (from a
 * console build that predates a metric) or a differently-shaped one must degrade to an em-dash,
 * never crash the slide.
 */

function num(reading: Record<string, unknown>, key: string): number | null {
  const v = reading[key];
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

/** The arms a reading was read among and the sessions they traded (`core.metrics.with_trials`, #996),
 *  as the PSR tile's second line: picking the best of several and reading its Sharpe at face value is
 *  the selection-bias case, so the count sits beside the probability. Null for a reading from before
 *  the field. */
export function trialsNote(reading: Record<string, unknown>): string[] | undefined {
  const t = reading["trials"];
  if (t === null || typeof t !== "object") return undefined;
  const arms = (t as Record<string, unknown>)["arms"];
  const sessions = (t as Record<string, unknown>)["sessions"];
  const scored = (t as Record<string, unknown>)["scored"];
  if (typeof arms !== "number" || typeof sessions !== "number") return undefined;
  const dsr = num(reading, "dsr");
  // The trials are the arms with a per-session Sharpe: a shorter one was read, but no Sharpe picked it.
  const trials = typeof scored === "number" ? scored : arms;
  const short = arms - trials;
  const over = `over ${plural(sessions, "session")}${short > 0 ? `, ${String(short)} more too short to count` : ""}`;
  // No arm has a Sharpe yet: none was picked by one, so none is "the only arm with a Sharpe".
  if (trials === 0)
    return [
      arms <= 1
        ? `no Sharpe yet, over ${plural(sessions, "session")}`
        : `none of the ${String(arms)} arms has a Sharpe yet, over ${plural(sessions, "session")} across them`,
    ];
  if (trials <= 1) return [`${arms <= 1 ? "the only arm read" : "the only arm with a Sharpe"}, ${over}`];
  return [`picked from ${String(trials)} arms ${over}`, `deflated for them ${dsr === null ? "—" : fmtPct(pctFraction(dsr), 1)}`];
}

function count(reading: Record<string, unknown>, key: string): number | null {
  const v = reading[key];
  return typeof v === "number" && Number.isInteger(v) ? v : null;
}

/** A nested `{value, n}` or `{median, n}` reading -- `capture_rate`, `max_profit_pct`,
 * `max_loss_pct`'s own shape (core.metrics.py). */
function nested(reading: Record<string, unknown>, key: string, valueKey: "value" | "median"): { v: number | null; n: number | null } {
  const raw = reading[key];
  if (typeof raw !== "object" || raw === null) return { v: null, n: null };
  const obj = raw as Record<string, unknown>;
  const v = typeof obj[valueKey] === "number" ? (obj[valueKey] as number) : null;
  const n = typeof obj["n"] === "number" ? (obj["n"] as number) : null;
  return { v, n };
}

/** `worst_session`'s `{session, net}` (core.metrics), or null when absent or misshapen. */
function worstSession(reading: Record<string, unknown>): { session: string; net: number } | null {
  const raw = reading["worst_session"];
  if (typeof raw !== "object" || raw === null) return null;
  const obj = raw as Record<string, unknown>;
  return typeof obj["session"] === "string" && typeof obj["net"] === "number" ? { session: obj["session"], net: obj["net"] } : null;
}

function tone(v: number | null): "pos" | "neg" | "dim" | undefined {
  if (v === null) return "dim";
  return v >= 0 ? "pos" : "neg";
}

/** calibration_reading's win_rate/return_on_capital/capture_rate are FRACTIONS (0.0567, not 5.67)
 * -- fmtPct expects an already-scaled percent, so every fraction-shaped reading is scaled here
 * rather than at the call site, where it would be one easy digit to drop. */
function pctFraction(v: number | null): number | null {
  return v === null ? null : v * 100;
}

/** The win-rate tile's second line: the rate the payoff needs, from `core.metrics.payoff`. */
export function payoffNote(breakeven: number | null): string | null {
  return breakeven === null ? null : `break-even ${fmtPct(breakeven * 100, 1)}`;
}

/**
 * The tiles under the strip as one line, for a page that folds them (an arm's page): each figure the
 * reading carries, once, in the tiles' order. A figure the reading lacks is left out; the Sharpe pair
 * stays a pair, its missing half a dash.
 */
export function statisticsLine(reading: Record<string, unknown>, unit: string): string {
  const winRate = num(reading, "win_rate");
  const breakeven = num(reading, "breakeven_win_rate");
  const expectancy = num(reading, "expectancy");
  const profitFactor = num(reading, "profit_factor");
  const noLosses = profitFactor === null && num(reading, "avg_loss") === null && num(reading, "avg_win") !== null;
  const roc = num(reading, "return_on_capital");
  const capture = nested(reading, "capture_rate", "value").v;
  const sharpe = num(reading, "sharpe");
  const sessionSharpe = num(reading, "session_sharpe");
  const psr = num(reading, "psr");
  const worst = worstSession(reading);
  const maxDrawdown = num(reading, "max_drawdown");
  // The arms the PSR was picked among sit beside it, as on its tile: read alone it is the selection-bias case.
  const trials = trialsNote(reading);
  const parts = [
    winRate === null ? null : `win rate ${fmtPct(winRate * 100, 1)}${breakeven === null ? "" : ` (${payoffNote(breakeven) ?? ""})`}`,
    expectancy === null ? null : `expectancy ${fmtMoney(expectancy)} per ${unit}`,
    noLosses ? "profit factor: no losses" : profitFactor === null ? null : `profit factor ${fmtNum(profitFactor)}`,
    roc === null ? null : `return on capital traded ${fmtPct(roc * 100, 1)}`,
    capture === null ? null : `capture ${fmtPct(capture * 100, 1)}`,
    sharpe === null && sessionSharpe === null ? null : `Sharpe ${fmtNum(sharpe)} per trade, ${fmtNum(sessionSharpe)} per session`,
    psr === null ? null : `P(Sharpe > 0) ${fmtPct(psr * 100, 1)}${trials === undefined ? "" : ` (${trials.join(", ")})`}`,
    worst === null ? null : `worst session ${fmtMoney(worst.net)}`,
    maxDrawdown === null ? null : `max drawdown per trade ${fmtMoney(-maxDrawdown)}`,
  ];
  return parts.filter((p): p is string => p !== null).join(" · ");
}

/**
 * `peakRisk` is flies' stand-in for return on capital traded, which its ledger cannot carry (a legged
 * book's risk depends on completion): Σ net over Σ session peak risk. Passed, it takes that tile's
 * place; every other module passes nothing and keeps return on capital traded.
 */
/** The tiles an arm's page may leave out (`omit`): said elsewhere on it, or waiting on data. */
export type MetricTileKey = "capture" | "maxDrawdown" | "sessionSharpe" | "psr";

export function MetricTiles({
  reading,
  peakRisk,
  underStrip = false,
  omit,
}: {
  reading: Record<string, unknown>;
  peakRisk?: OnPeakRisk;
  /** Drawn under the arm's strip (`ArmStrip`), which carries the closed net and its count: those two
   *  tiles are left out, so each figure appears once, and the ten left step 2 / 5. */
  underStrip?: boolean;
  /** Tiles to leave out (an arm's page: `armTileOmissions`). The rest then run in two rows, edge and
   *  risk, each sized to its own count so neither ends ragged. */
  omit?: ReadonlySet<MetricTileKey>;
}) {
  const shown = (k: MetricTileKey) => omit?.has(k) !== true;
  const sample = count(reading, "sample");
  const netPnl = num(reading, "net_pnl");
  const winRate = num(reading, "win_rate");
  const expectancy = num(reading, "expectancy");
  const profitFactor = num(reading, "profit_factor");
  const sharpe = num(reading, "sharpe");
  const sessionSharpe = num(reading, "session_sharpe");
  const psr = num(reading, "psr");
  const sessions = count(reading, "sessions");
  const worst = worstSession(reading);
  const maxDrawdown = num(reading, "max_drawdown");
  const returnOnCapital = num(reading, "return_on_capital");
  const captureRate = nested(reading, "capture_rate", "value");
  const avgWin = num(reading, "avg_win");
  const avgLoss = num(reading, "avg_loss");
  const breakeven = num(reading, "breakeven_win_rate");

  // Twelve tiles, so TileGrid's 2/3/4/6 columns always come out even. The first six are edge, the
  // second six shape and risk; the per-session pair sits beside the per-trade Sharpe it corrects.
  // Win rate and profit factor carry no tone: green above 50% or above 1.0 would be a verdict
  // threshold chosen here (a 40% win rate can be the design), and a tone comes only from a sign.
  const lead = !underStrip && [
    <Tile key="sample" label="sample" value={sample === null ? "—" : String(sample)} tone="dim" />,
    <Tile key="net" label="net P&L" value={fmtMoney(netPnl)} tone={tone(netPnl)} afterFees n={sample} />,
  ];
  const edge = [
    <Tile
      key="win"
      label="win rate"
      value={fmtPct(pctFraction(winRate), 1)}
      n={sample}
      note={payoffNote(breakeven) ?? undefined}
      title={
        breakeven !== null
          ? "the win rate the average win and average loss need for the net to be zero. A win rate under it loses money however high it is"
          : "no break-even win rate until the arm has both a winning and a losing trade"
      }
    />,
    <Tile key="expectancy" label="expectancy" value={fmtMoney(expectancy)} tone={tone(expectancy)} afterFees n={sample} />,
    <Tile
      key="pf"
      label="profit factor"
      value={profitFactor === null && avgLoss === null && avgWin !== null ? "no losses" : fmtNum(profitFactor)}
      n={sample}
      note={avgWin !== null || avgLoss !== null ? [`avg win ${fmtMoney(avgWin)}`, `avg loss ${fmtMoney(avgLoss)}`] : undefined}
      title="gross wins over gross losses; under it, the average winning and losing trade after fees"
    />,
    peakRisk !== undefined ? (
      <Tile
        key="return"
        label="return on peak risk"
        value={fmtPct(pctFraction(peakRisk.ratio), 1)}
        tone={tone(peakRisk.ratio)}
        n={peakRisk.sessions}
        nUnit="sessions"
        afterFees
        title={
          `settled net ${fmtMoney(peakRisk.net)} over the sum of each session's peak worst-case exposure ` +
          `${fmtMoney(peakRisk.peakRisk)}; ${String(peakRisk.sessions)} of ${String(peakRisk.of)} sessions ` +
          `(a session counts once finished and once it carried risk)` +
          `; ${String(peakRisk.booked)} recorded on the settled book, ${String(peakRisk.replayed)} replayed here from positions, ` +
          `${String(peakRisk.sessions - peakRisk.booked - peakRisk.replayed)} from the live loop's tick record`
        }
      />
    ) : (
      <Tile
        key="return"
        label="return on capital traded"
        value={fmtPct(pctFraction(returnOnCapital), 1)}
        tone={tone(returnOnCapital)}
        n={sample}
        title={
          "net over the capital recorded on each trade, summed over every trade: capital traded, not the most held at once. " +
          `The capital card's "net / largest peak" divides by the peak instead`
        }
      />
    ),
    shown("capture") && (
      <Tile key="capture" label="capture rate" value={fmtPct(pctFraction(captureRate.v), 1)} tone={tone(captureRate.v)} n={captureRate.n} />
    ),
  ].filter((t) => t !== false);
  const risk = [
    shown("maxDrawdown") && (
      <Tile
        key="maxDrawdown"
        label="max drawdown (per trade)"
        value={fmtMoney(maxDrawdown === null ? null : -maxDrawdown)}
        tone={maxDrawdown === null || maxDrawdown === 0 ? "dim" : "neg"}
        afterFees
        title="peak-to-trough of the running net, trade by trade in session order"
      />
    ),
    <Tile
      key="worst"
      label="worst session"
      value={fmtMoney(worst?.net ?? null)}
      tone={tone(worst?.net ?? null)}
      n={sessions}
      nUnit="sessions with a close"
      afterFees
      title={`the single worst day's net${worst !== null ? `, ${worst.session}` : ""}, over the sessions in which a trade closed: a session that closed nothing is not counted`}
    />,
    <Tile
      key="sharpe"
      label="sharpe / trade"
      value={fmtNum(sharpe)}
      tone={tone(sharpe)}
      n={sample}
      title="mean over stdev of per-trade net. Entries on one day are not independent, so this reads steadier than the book; the per-session figure is the risk the arm ran"
    />,
    shown("sessionSharpe") && (
      <Tile
        key="sessionSharpe"
        label="sharpe / session"
        value={fmtNum(sessionSharpe)}
        tone={tone(sessionSharpe)}
        n={sessions}
        nUnit="sessions with a close"
        title="mean over stdev of per-session net, over the sessions in which a trade closed, not annualised (×√252 for a daily book, ×√52 for a weekly one). Refused below the suite's minimum effective sample of sessions"
      />
    ),
    shown("psr") && (
      <Tile
        key="psr"
        label="P(sharpe > 0)"
        value={fmtPct(pctFraction(psr), 1)}
        tone={psr === null ? "dim" : tone(sessionSharpe)}
        n={sessions}
        nUnit="sessions with a close"
        note={trialsNote(reading)}
        title="probabilistic Sharpe ratio: the chance the true per-session Sharpe is above zero, given how many sessions there are and how skewed and fat-tailed they were. Short premium's rare large loss lowers it below what the Sharpe alone suggests. Beneath, the arms this reading was read beside, and the same chance deflated for picking the best of that many (the deflated Sharpe ratio): the figure to read when this arm is chosen because it looks best"
      />
    ),
  ].filter((t) => t !== false);
  const leading = lead === false ? [] : lead;
  if (omit === undefined) {
    return (
      <TileGrid count={underStrip ? 10 : 12}>
        {lead}
        {edge}
        {risk}
      </TileGrid>
    );
  }
  return (
    <>
      <TileGrid count={tileCount(edge.length + leading.length)}>
        {leading}
        {edge}
      </TileGrid>
      <TileGrid count={tileCount(risk.length)}>{risk}</TileGrid>
    </>
  );
}
