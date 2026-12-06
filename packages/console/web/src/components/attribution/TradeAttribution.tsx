import { useState } from "react";
import type { AttributionTrade, AttributionTradeResult, TradingMode } from "@console/shared";
import { useTradeAttribution } from "../../lib/api";
import {
  FACTORS,
  causeWords,
  clockOf,
  coverageWords,
  exitChip,
  fmtCashGrouped,
  hhmm,
  ladderAddsUp,
  pct,
  quarterRows,
  rowAddsUp,
  toneOf,
  tileTone,
} from "../../lib/attribution";
import { Card } from "../DataTable";
import { Tile } from "../performance/Tile";
import { TileGrid } from "../performance/TileGrid";
import { ClockNote, MODEL_NOTE } from "./ClockNote";
import { Ladder } from "./Ladder";
import { TradeChart } from "./TradeChart";

const TITLE = "where this trade's money came from";
const FIGURES = ["theta", "vega", "delta", "gamma", "vannaCharm", "residual"] as const;

/** One closed trade's attribution, read when its row is opened (`GET /api/attribution/trade`). */
export function TradeAttribution({ module, position, mode }: { module: string; position: string; mode: TradingMode }) {
  const { data, isLoading, isError } = useTradeAttribution(module, position, mode);
  if (isLoading) return <span className="skeleton skeleton-text" style={{ width: "40%" }} />;
  if (isError || data === undefined) return <p className="muted ga-line">attribution could not be read</p>;
  return <TradeAttributionView result={data} mode={mode} />;
}

/** What a trade's card says: the card, or the one line that is the whole answer. Exported for its tests. */
export function TradeAttributionView({ result, mode }: { result: AttributionTradeResult; mode: TradingMode }) {
  if (!result.ok) return <p className="muted ga-line">attribution could not be read — {result.error ?? "unknown"}</p>;
  if (!result.read) {
    return (
      <p className="ga-line">
        <span className="chip">{result.reason ?? "not read for this module"}</span>{" "}
        <span className="muted">Attribution is read for MEIC's SPX and XSP condors only.</span>
      </p>
    );
  }
  if (!result.attributed || result.trade === null) {
    return (
      <p className="ga-line">
        <span className="chip">no attribution</span> <span className="muted">{result.reason ?? "this trade cannot be read"}</span>
      </p>
    );
  }
  return <TradeCard trade={result.trade} mode={mode} />;
}

function Boxes({ trade }: { trade: AttributionTrade }) {
  const cause = trade.overBoundCause;
  const thin = trade.coverage !== null && trade.coverage < trade.coverageFloor;
  const words = coverageWords(trade);
  return (
    <>
      {trade.overBound && (
        <p className="ga-warn" role="note">
          <b>Residual over the bound.</b> {fmtCashGrouped(trade.residual)} of the {fmtCashGrouped(trade.marked)} marked is residual
          {cause !== null && (
            <>
              , {fmtCashGrouped(cause.residual)} of it in the step {clockOf(cause.t0)} to {clockOf(cause.t1)}:{" "}
              {causeWords(cause.reason, trade.reasons)}
            </>
          )}
          .
        </p>
      )}
      {thin && (
        <p className="ga-warn" role="note">
          <b>The recorded quotes cover {pct(trade.coverage ?? 0, 1)} of the time this trade was held.</b>{" "}
          {words !== null && (
            <>
              The marked path covers {words}, quotes {clockOf(trade.firstMark)} to {clockOf(trade.lastMark)} ({String(trade.samples)}{" "}
              samples).{" "}
            </>
          )}
          The figures above describe that stretch, not the whole trade. The ledger&apos;s gross is {fmtCashGrouped(trade.gross)}:{" "}
          {fmtCashGrouped(trade.marked)} on the path and {fmtCashGrouped(trade.unmarked)} off it.
        </p>
      )}
    </>
  );
}

/** Core reads a live close with no arm recorded under `live`, the account tag, not an arm's name. */
function armWords(arm: string | null, mode: TradingMode): string {
  if (arm === null) return "—";
  return mode === "live" && arm === "live" ? "not recorded" : arm;
}

function TradeCard({ trade, mode }: { trade: AttributionTrade; mode: TradingMode }) {
  const [all, setAll] = useState(false);
  const steps = trade.steps ?? [];
  const { rows, total } = quarterRows(steps);
  const adds = ladderAddsUp(trade);
  const crossing = steps.filter((s) => s.crossesClose).length;
  const exits = trade.exits.map(exitChip).filter((c): c is string => c !== null);
  const reconciles = adds.marked && adds.gross && adds.net !== false;
  const stepsMatch = steps.length === 0 || FIGURES.every((k) => Math.round(total[k] * 100) === Math.round(trade[k] * 100));
  return (
    <Card title={TITLE} collapseKey="attribution-trade" className="ga-card">
      <div className="ga">
        <div className="ga-chips">
          {trade.overBound && <span className="chip chip-bad">residual over the bound</span>}
          {trade.unpricedLegSteps > 0 && <span className="chip chip-warn">{String(trade.unpricedLegSteps)} leg steps not priced</span>}
          <span className="chip">
            {String(trade.samples)} quote samples · {hhmm(trade.firstMark)} to {clockOf(trade.lastMark)}
          </span>
          {exits.map((c) => (
            <span className="chip" key={c}>
              {c}
            </span>
          ))}
        </div>
        <p className="ga-kv">
          <span>
            arm <b>{armWords(trade.arm, mode)}</b>
          </span>
          <span>
            session <b>{trade.session ?? "—"}</b>
          </span>
          <span>
            clock <b>{trade.clock.clock === "trading" ? "trading minutes" : trade.clock.clock}</b>
            {trade.clock.overnightFraction !== null && (
              <>
                , night {String(trade.clock.overnightFraction)} · non-trading day {String(trade.clock.nonTradingDayFraction)}
              </>
            )}
          </span>
          <span>
            steps across a close <b>{crossing === 0 ? "none" : String(crossing)}</b>
          </span>
        </p>
        <Boxes trade={trade} />
        <TileGrid count={4}>
          <Tile
            label="theta + vega"
            value={fmtCashGrouped(trade.thetaVega)}
            tone={tileTone(trade.thetaVega)}
            note="one figure: the part the clock does not move"
          />
          <Tile
            label="marked path"
            value={fmtCashGrouped(trade.marked)}
            tone={tileTone(trade.marked)}
            note={`${String(Math.max(0, trade.samples - 1))} steps, quote to quote`}
          />
          <Tile
            label="off the path"
            value={fmtCashGrouped(trade.unmarked)}
            tone={tileTone(trade.unmarked)}
            note="not on any recorded quote"
          />
          <Tile
            label="net, after fees"
            value={fmtCashGrouped(trade.net)}
            tone={tileTone(trade.net)}
            note={`gross ${fmtCashGrouped(trade.gross)}`}
          />
        </TileGrid>
        <Ladder money={trade} />
        {!reconciles && (
          <p className="ga-warn">
            <b>does not reconcile:</b> the rows above do not add to the cent. Core rounds each figure so they do, so this is not expected.
          </p>
        )}
        {steps.length > 0 && (
          <>
            <p className="ga-sub-title">cumulative marked P&amp;L by factor, from entry to exit</p>
            <TradeChart trade={trade} steps={steps} />
            <p className="ga-caveat">Shaded: no recorded quote. Dashed red: a side&apos;s stop. {MODEL_NOTE}</p>
            <ClockNote clock={trade.clock} />
            <div className="table-scroll">
              <table className="data-table ga-table">
                <thead>
                  <tr>
                    <th>quarter hour</th>
                    <th className="num">steps</th>
                    {FACTORS.map((f) => (
                      <th className="num" key={f.key}>
                        {f.label}
                      </th>
                    ))}
                    <th className="num">marked</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.from} title={rowAddsUp(r) ? undefined : "does not add up"}>
                      <td className="mono">{r.from}</td>
                      <td className="num">{r.steps}</td>
                      {FIGURES.map((k) => (
                        <td className={`num ${toneOf(r[k])}`} key={k}>
                          {fmtCashGrouped(r[k])}
                        </td>
                      ))}
                      <td className={`num ${toneOf(r.net)}`}>{fmtCashGrouped(r.net)}</td>
                    </tr>
                  ))}
                  <tr className="ga-total">
                    <td>trade</td>
                    <td className="num">{total.steps}</td>
                    {FIGURES.map((k) => (
                      <td className={`num ${toneOf(total[k])}`} key={k}>
                        {fmtCashGrouped(total[k])}
                      </td>
                    ))}
                    <td className={`num ${toneOf(total.net)}`}>{fmtCashGrouped(total.net)}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            {!stepsMatch && (
              <p className="ga-warn">
                <b>does not reconcile:</b> the steps sum to {fmtCashGrouped(total.net)}, the trade says {fmtCashGrouped(trade.marked)}.
              </p>
            )}
            <div className="ga-more">
              <button type="button" className="btn" aria-expanded={all} onClick={() => setAll(!all)}>
                {all ? "hide the steps" : `all ${String(steps.length)} steps`}
              </button>
              <span className="muted">each quarter-hour row is the sum of its steps; the last row is the trade</span>
            </div>
            {all && <StepsTable steps={steps} />}
          </>
        )}
      </div>
    </Card>
  );
}

function StepsTable({ steps }: { steps: NonNullable<AttributionTrade["steps"]> }) {
  return (
    <div className="table-scroll ga-steps">
      <table className="data-table ga-table">
        <thead>
          <tr>
            <th>to</th>
            {FACTORS.map((f) => (
              <th className="num" key={f.key}>
                {f.label}
              </th>
            ))}
            <th className="num">marked</th>
            <th className="num" title="a leg with no usable quote on the step">
              unpriced
            </th>
          </tr>
        </thead>
        <tbody>
          {steps.map((s) => (
            <tr key={s.t1}>
              <td className="mono">{clockOf(s.t1)}</td>
              {FIGURES.map((k) => (
                <td className={`num ${toneOf(s[k])}`} key={k}>
                  {fmtCashGrouped(s[k])}
                </td>
              ))}
              <td className={`num ${toneOf(s.net)}`}>{fmtCashGrouped(s.net)}</td>
              <td className="num">{s.unpricedLegs > 0 ? String(s.unpricedLegs) : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
