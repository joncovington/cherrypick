import { useState } from "react";
import { Link } from "react-router-dom";
import type { AttributionArm, AttributionArmResult, AttributionOverBound, TradingMode } from "@console/shared";
import { useArmAttribution } from "../../lib/api";
import { causeWords, fmtCashGrouped, hhmm, perTrade, pct, toneOf, tileTone } from "../../lib/attribution";
import { Card } from "../DataTable";
import { Section } from "../Section";
import { Tile } from "../performance/Tile";
import { TileGrid } from "../performance/TileGrid";
import type { CardHelpContent } from "../CardHelp";
import { HelpSection } from "../CardHelp";
import { ClockNote, MODEL_NOTE } from "./ClockNote";
import { Ladder } from "./Ladder";

const QUESTION = "Where did its money come from?";

const HELP: CardHelpContent = {
  title: "Where the money came from",
  body: (
    <>
      <HelpSection title="Reading the ladder">
        <p>
          Each closed condor is revalued along its recorded quote path, about every 15 seconds. Each step reprices every leg at the new
          time, then the new implied vol, then the new spot; what each of those moved is theta, vega and delta, and the cross terms are
          gamma and vanna + charm. The marked path is those five figures plus the residual, which is model error plus rounding.
        </p>
        <p>
          Marked path plus what sits off the path is the ledger&apos;s gross; gross less fees less settlement is net. Slippage is already
          inside gross. A model, never a fill: nothing here is a price anyone traded at.
        </p>
      </HelpSection>
      <HelpSection title="What is counted, not drawn">
        <p>
          A condor the nightly job has not priced yet is counted as that, never drawn as zero. One that cannot be read (a session before the
          quote history, a symbol with none, fewer than two samples) is counted under its reason. A trade is listed when its residual passes
          the stated bound.
        </p>
      </HelpSection>
    </>
  ),
};

/**
 * MEIC's Greek attribution on an arm's page: where the arm's money came from, over the header's era,
 * from the store the nightly job fills. Other modules say they are not read; with the header on Live
 * the section says it reads the paper ledger only.
 */
export function AttributionSection({ module, mode, arm, era }: { module: string; mode: TradingMode; arm: string; era: string | null }) {
  const { data, isLoading, isError } = useArmAttribution(module, arm, era, mode);
  return (
    <Section concept="live" tag="greeks" question={QUESTION}>
      <AttributionBody result={isError ? undefined : data} loading={isLoading} failed={isError} arm={arm} era={era} />
    </Section>
  );
}

/** The section's cards for one answer. Exported for its tests. */
export function AttributionBody({
  result,
  loading,
  failed,
  arm,
  era,
}: {
  result: AttributionArmResult | undefined;
  loading: boolean;
  failed: boolean;
  arm: string;
  era: string | null;
}) {
  const title = "where the money came from";
  if (loading || (result === undefined && !failed)) {
    return (
      <Card title={title} collapseKey="meic-greeks">
        <span className="skeleton skeleton-text" style={{ width: "40%" }} />
      </Card>
    );
  }
  if (failed || result === undefined || !result.ok) {
    return (
      <Card title={title} collapseKey="meic-greeks" isError>
        <p className="muted">attribution could not be read{result?.error != null ? ` — ${result.error}` : ""}</p>
      </Card>
    );
  }
  if (!result.read || result.data === null) {
    return (
      <Card title={title} collapseKey="meic-greeks">
        <p className="ga-line">
          <span className={`chip ${result.paperOnly === true ? "chip-warn" : ""}`}>
            {result.paperOnly === true ? "paper only for now" : (result.reason ?? "not read for this module")}
          </span>{" "}
          <span className="muted">
            {result.paperOnly === true
              ? "With the header on Live, the attribution is read from the paper ledger only, and nothing is drawn."
              : "Attribution is read for MEIC's SPX and XSP condors only."}
          </span>
        </p>
      </Card>
    );
  }
  return <ArmCards a={result.data} arm={arm} era={era} />;
}

function windowWords(a: AttributionArm, arm: string, era: string | null): string {
  const t = a.totals;
  const span = t.firstSession === null ? "no priced session" : `${t.firstSession} to ${t.lastSession ?? t.firstSession}`;
  const sessions = `${t.sessions.toLocaleString()} session${t.sessions === 1 ? "" : "s"}`;
  const from = a.window.from === null ? "every era" : `era ${era ?? "current"} from ${a.window.from}`;
  return `${arm} · ${span} · ${sessions} priced · ${from} · paper`;
}

function ArmCards({ a, arm, era }: { a: AttributionArm; arm: string; era: string | null }) {
  const t = a.totals;
  const notRead = Object.entries(t.notRead).sort((x, y) => y[1] - x[1]);
  const notReadTotal = notRead.reduce((s, [, n]) => s + n, 0);
  const asOf = a.pricedAt === null ? undefined : Date.parse(a.pricedAt) || undefined;
  return (
    <>
      <Card title="where the money came from" collapseKey="meic-greeks" help={HELP} updatedAt={asOf} className="lv-12">
        <div className="ga">
          <p className="ga-line muted">{windowWords(a, arm, era)}</p>
          {t.trades > 0 ? (
            <TileGrid count={5}>
              <Tile
                label="theta + vega"
                value={fmtCashGrouped(t.thetaVega)}
                tone={tileTone(t.thetaVega)}
                note="one figure: the part the clock does not move"
              />
              <Tile
                label="net, after fees"
                value={fmtCashGrouped(t.net)}
                tone={tileTone(t.net)}
                note={`${fmtCashGrouped(perTrade(t.net, t.trades))} per trade`}
              />
              <Tile
                label="condors read"
                value={t.trades.toLocaleString()}
                note={`${String(notReadTotal)} not read · ${String(t.overBound)} over the bound`}
              />
              <Tile
                label="quote coverage"
                value={t.lowCoverage === 0 ? "full" : `${pct(t.lowCoverage, t.trades)} thin`}
                tone={t.lowCoverage === 0 ? "pos" : undefined}
                note={
                  t.lowCoverage === 0
                    ? `every trade over ${String(a.coverageFloor)}`
                    : `${t.lowCoverage.toLocaleString()} of ${t.trades.toLocaleString()} trades have coverage under ${String(a.coverageFloor)}`
                }
              />
              <Tile
                label="steps across a close"
                value={t.crossingThetaVega === 0 ? "none" : fmtCashGrouped(t.crossingThetaVega)}
                note="0DTE: every trade opens and ends in one session"
              />
            </TileGrid>
          ) : (
            <p className="ga-line">
              <span className="chip">nothing priced for {arm} yet</span>{" "}
              <span className="muted">
                {t.notPricedYet > 0
                  ? "its closed condors are waiting for the nightly job"
                  : notReadTotal > 0
                    ? "every closed condor in this era could not be read"
                    : "it has no closed condor in this era"}
              </span>
            </p>
          )}
          {t.notPricedYet > 0 && (
            <p className="ga-line">
              <span className="chip chip-warn">{t.notPricedYet.toLocaleString()} condors not read yet</span>{" "}
              <span className="muted">
                closed since the nightly job last priced, or still waiting in its backfill: counted, and never drawn as zero
              </span>
            </p>
          )}
          {t.lowCoverage > 0 && (
            <p className="ga-warn" role="note">
              <b>
                {t.lowCoverage.toLocaleString()} of {t.trades.toLocaleString()} trades ({pct(t.lowCoverage, t.trades)}) have quote coverage
                under {String(a.coverageFloor)}.
              </b>{" "}
              Their marked path covers part of the time they were held; what the quotes do not reach is in &ldquo;off the path&rdquo;.
            </p>
          )}
          {t.unpricedLegSteps > 0 && (
            <p className="ga-line">
              <span className="chip chip-warn">{t.unpricedLegSteps.toLocaleString()} leg steps not priced</span>{" "}
              <span className="muted">
                a leg with no usable quote holds its last mark; the change since goes to the residual, and the steps are counted here
              </span>
            </p>
          )}
          {notRead.length > 0 && (
            <p className="ga-line muted">
              not read, so left out of the figures: {notRead.map(([reason, n]) => `${n.toLocaleString()} — ${reason}`).join("; ")}
            </p>
          )}
          {t.trades > 0 && (
            <>
              <Ladder money={t} trades={t.trades} settlementNotRecorded={t.settlementNotRecorded} />
              <p className="ga-caveat">{MODEL_NOTE}</p>
              <ClockNote clock={a.clock} />
            </>
          )}
        </div>
      </Card>
      {a.overBound.length > 0 && <OverBoundCard a={a} arm={arm} />}
    </>
  );
}

const SHOWN = 25;

function OverBoundCard({ a, arm }: { a: AttributionArm; arm: string }) {
  const [all, setAll] = useState(false);
  const rows = [...a.overBound].sort((x, y) =>
    `${y.session ?? ""}${y.entryTime ?? ""}`.localeCompare(`${x.session ?? ""}${x.entryTime ?? ""}`),
  );
  const shown = all ? rows : rows.slice(0, SHOWN);
  const bound = a.residualBound;
  return (
    <Card
      title={`trades over the residual bound · ${String(rows.length)} of ${a.totals.trades.toLocaleString()}`}
      collapseKey="meic-greeks-over"
      className="lv-12"
    >
      <div className="ga">
        <p className="ga-line">
          A trade is listed when its residual passes the larger of <b>{fmtCashGrouped(bound.floor).replace("+", "")}</b> or{" "}
          <b>{String(Math.round(bound.fraction * 100))}%</b> of the money its factors moved. They stay in the totals above; they are listed
          so nobody has to trust them blind. Each opens its trade.
        </p>
        <div className="ga-over" role="table" aria-label="trades over the residual bound">
          <div className="ga-over-row ga-head" role="row">
            <span>trade</span>
            <span>residual</span>
            <span className="ga-hide-p">marked</span>
            <span />
          </div>
          {shown.map((r) => (
            <OverRow key={r.positionId} r={r} a={a} arm={arm} />
          ))}
        </div>
        {rows.length > shown.length && (
          <div className="ga-more">
            <button type="button" className="btn" onClick={() => setAll(true)}>
              all {String(rows.length)}
            </button>
            <span className="muted">newest {String(SHOWN)} shown</span>
          </div>
        )}
      </div>
    </Card>
  );
}

/** Where a listed trade opens: the arm's history over its session, with that row open. */
export function overBoundHref(arm: string, r: AttributionOverBound): string {
  const q = new URLSearchParams({ from: r.session ?? "", to: r.session ?? "", trade: r.positionId });
  return `/meic/arm/${encodeURIComponent(arm)}?${q.toString()}#meic-arm-history`;
}

function OverRow({ r, a, arm }: { r: AttributionOverBound; a: AttributionArm; arm: string }) {
  return (
    <Link
      className="ga-over-row"
      role="row"
      to={overBoundHref(arm, r)}
      title={r.cause === null ? undefined : causeWords(r.cause.reason, a.reasons)}
    >
      <span>
        <b>{r.session ?? "—"}</b> <span className="mono muted">{r.entryTime === null ? "" : hhmm(r.entryTime)}</span>
      </span>
      <span className={`num ${toneOf(r.residual)}`}>{fmtCashGrouped(r.residual)}</span>
      <span className={`num ga-hide-p ${toneOf(r.marked)}`}>{fmtCashGrouped(r.marked)}</span>
      <span className="ga-go" aria-hidden="true">
        ›
      </span>
    </Link>
  );
}
