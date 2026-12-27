/**
 * What a closed condor opens to on MEIC's history: how far it went, where its money came from and how it
 * got in, side by side. Each part has its own read, started when the row opens, and says so when it has no
 * answer. The money rows are the row's own, so the opened trade cannot disagree with the line above it.
 */
import { useState, type ReactNode } from "react";
import type { AttributionTrade, MeicTradeRow, PnlExcursion, PnlTrace, PnlTraceRun, TradingMode } from "@console/shared";
import { usePnlExcursion, usePnlTrace, useTradeAttribution } from "../../lib/api";
import { clockOf, coverageWords, factorsSum, pct } from "../../lib/attribution";
import { parseSuiteTs } from "../../lib/etTime";
import { fmtCash, fmtIvr, fmtPrice } from "../../lib/format";
import { fmtUsdPlain } from "../../components/summary/kit";
import { TradeAttribution } from "../../components/attribution/TradeAttribution";
import { WarnChip } from "../../components/WarnChip";
import { TradeTrace } from "../Compare/TradeTrace";
import { Cash, Cost, REFUSAL_WORDS, ZeroBar, plain } from "./SummarySlide";
import { CardWait } from "../../components/CardWait";

/** `HH:MM` of an ISO stamp the ledger wrote in New York time. */
const hm = (t: string | null | undefined): string => (t == null || t.length < 16 ? "—" : t.slice(11, 16));

export function Part({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="ct-part">
      <h3>
        {title}
        {aside ? <span className="card-warns">{aside}</span> : null}
      </h3>
      {children}
    </section>
  );
}

export function Rows({ rows }: { rows: Array<{ label: ReactNode; value: ReactNode; narrow?: boolean } | null> }) {
  return (
    <dl className="lt-sums ct-sums">
      {rows.map((r, i) =>
        r === null ? null : (
          <div key={i} className={r.narrow === true ? "is-narrow" : undefined}>
            <dt>{r.label}</dt>
            <dd>{r.value}</dd>
          </div>
        ),
      )}
    </dl>
  );
}

const Wait = () => <CardWait shape="lines" rows={2} />;
const None = ({ children }: { children: ReactNode }) => <p className="muted ct-none">{children}</p>;

const W = 360;
const H = 212;
const LEFT = 52;

/** The condor's gross at mid over its life, from the recorded quotes. */
export function PathChart({ x, stop }: { x: PnlExcursion; stop: string | null }) {
  const points = (x.path ?? []).flatMap(([t, v]) => {
    const at = parseSuiteTs(t);
    return at === null ? [] : [{ at, v }];
  });
  const first = points[0];
  const last = points[points.length - 1];
  if (first === undefined || last === undefined || points.length < 2) return <None>too few quotes to draw</None>;
  const lo = Math.min(0, ...points.map((p) => p.v));
  const hi = Math.max(0, ...points.map((p) => p.v));
  const X = (t: number) => LEFT + ((t - first.at) / (last.at - first.at || 1)) * (W - LEFT - 8);
  const Y = (v: number) => 12 + ((hi - v) / (hi - lo || 1)) * (H - 44);
  const mark = (p: { pnl: number; at: string } | null | undefined, cls: string) => {
    const at = p == null ? null : parseSuiteTs(p.at);
    return p == null || at === null ? null : <circle cx={X(at)} cy={Y(p.pnl)} r={3.5} className={cls} />;
  };
  // The two levels worth reading off the axis: zero, and how deep it went. A near-flat path has only zero.
  const floor = Y(lo) - Y(0) > 16 ? lo : null;
  const stopAt = stop === null ? null : parseSuiteTs(stop);
  const stopX = stopAt === null ? null : X(stopAt);
  const whole = (v: number) => `${v < 0 ? "-" : ""}$${Math.round(Math.abs(v)).toLocaleString("en-US")}`;
  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      className="ct-path"
      role="img"
      aria-label={`gross at mid from ${hm(x.path?.[0]?.[0])}: best ${fmtCash(x.best?.pnl ?? null)}, worst ${fmtCash(x.worst?.pnl ?? null)}`}
    >
      <line x1={LEFT} x2={W - 8} y1={Y(0)} y2={Y(0)} />
      <text x={0} y={Y(0) + 4}>
        $0
      </text>
      {floor !== null && (
        <text x={0} y={Y(floor) + 4}>
          {whole(floor)}
        </text>
      )}
      <polyline points={points.map((p) => `${X(p.at).toFixed(1)},${Y(p.v).toFixed(1)}`).join(" ")} />
      {mark(x.best, "is-best")}
      {mark(x.worst, "is-worst")}
      <text x={LEFT} y={H - 4}>
        {hm(x.path?.[0]?.[0])}
      </text>
      {/* Printed only where it clears the two ends. */}
      {stop !== null && stopX !== null && stopX > LEFT + 80 && stopX < W - 90 && (
        <text x={stopX} y={H - 4} textAnchor="middle">
          {hm(stop)} stop
        </text>
      )}
      <text x={W - 8} y={H - 4} textAnchor="end">
        {hm(x.path?.[x.path.length - 1]?.[0])}
      </text>
    </svg>
  );
}

function HowFar({ id, mode, stop }: { id: string; mode: TradingMode; stop: string | null }) {
  const { data: x, isLoading, isError } = usePnlExcursion("meic", id, mode);
  const body = () => {
    if (isLoading) return <Wait />;
    if (isError || x === undefined || !x.ok) return <None>could not be read{x?.error ? `: ${x.error}` : ""}</None>;
    if (x.recorded !== true) return <None>{x.reason ?? "not recorded"}</None>;
    return (
      <>
        <PathChart x={x} stop={stop} />
        <Rows
          rows={[
            {
              label: (
                <>
                  <i className="ct-dot is-worthless" />
                  Best gross, {hm(x.best?.at)}
                </>
              ),
              value: <Cash v={x.best?.pnl ?? null} />,
            },
            {
              label: (
                <>
                  <i className="ct-dot is-stopped" />
                  Worst gross, {hm(x.worst?.at)}
                </>
              ),
              value: <Cash v={x.worst?.pnl ?? null} />,
            },
            { label: "Gross at the exit", value: <Cash v={x.endpoint ?? null} /> },
          ]}
        />
      </>
    );
  };
  const refused = x?.refused_ticks ?? 0;
  return (
    <Part
      title="How far it went"
      aside={
        x?.reconciles === false || refused > 0 ? (
          <>
            {x?.reconciles === false && (
              <WarnChip tone="bad" label="does not reconcile" title="The path's exit is not the recorded gross">
                <p>
                  The path ends at {fmtCash(x.endpoint ?? null)}; the ledger recorded {fmtCash(x.gross ?? null)}.
                </p>
              </WarnChip>
            )}
            {refused > 0 && (
              <WarnChip label={`${String(refused)} not priced`} title="Some quotes are missing">
                <p>
                  {String(refused)} of {String(refused + (x?.ticks ?? 0))} readings had a leg with no price and are left out of the line.
                </p>
              </WarnChip>
            )}
          </>
        ) : undefined
      }
    >
      {body()}
    </Part>
  );
}

/** The attribution's rows in the order they are read; they add up to the gross. */
export function moneyRows(t: AttributionTrade): Array<{ label: string; v: number }> {
  return [
    { label: "Delta", v: t.delta },
    { label: "Gamma", v: t.gamma },
    { label: "Theta + vega", v: t.thetaVega },
    { label: "Vanna + charm", v: t.vannaCharm },
    { label: "Residual", v: t.residual },
    { label: "Off the quotes", v: t.unmarked },
  ];
}

function MoneyWarnings({ t, gross }: { t: AttributionTrade; gross: number | null }) {
  const cents = (v: number) => Math.round(v * 100);
  const adds = cents(factorsSum(t)) + cents(t.unmarked) === cents(t.gross) && (gross === null || cents(gross) === cents(t.gross));
  return (
    <>
      {!adds && (
        <WarnChip tone="bad" label="does not reconcile" title="The parts do not add up to the gross">
          <p>
            The parts were read against a gross of {fmtCash(t.gross)}; the row says {fmtCash(gross)}.
          </p>
        </WarnChip>
      )}
      {t.overBound && (
        <WarnChip label="large residual" title="Residual over the bound">
          <p>
            {fmtCash(t.residual)} of the {fmtCash(t.marked)} on the quotes is unexplained, more than the bound allows. The full attribution
            names the step it came from.
          </p>
        </WarnChip>
      )}
      {t.coverage !== null && t.coverage < t.coverageFloor && (
        <WarnChip label="thin quotes" title="The quotes miss part of this trade">
          <p>
            Recorded quotes cover {pct(t.coverage, 1)} of the time it was held{coverageWords(t) === null ? "" : ` (${coverageWords(t)!})`},
            from {clockOf(t.firstMark)} to {clockOf(t.lastMark)}. The rest of its gross is in Off the quotes.
          </p>
        </WarnChip>
      )}
      {t.unpricedLegSteps > 0 && (
        <WarnChip label={`${String(t.unpricedLegSteps)} leg steps not priced`} title="Steps the model could not price">
          <p>What moved in those steps is in Residual.</p>
        </WarnChip>
      )}
    </>
  );
}

function MoneyFrom({
  row,
  id,
  mode,
  q,
  full,
  onFull,
}: {
  row: MeicTradeRow;
  id: string;
  mode: TradingMode;
  q: ReturnType<typeof useTradeAttribution>;
  full: boolean;
  onFull: () => void;
}) {
  const t = q.data?.trade ?? null;
  const read = q.data?.ok === true && q.data.attributed && t !== null;
  const bars = read ? moneyRows(t) : [];
  const max = Math.max(...bars.map((b) => Math.abs(b.v)), 1);
  return (
    <Part title="Where the money came from" aside={read ? <MoneyWarnings t={t} gross={row.gross} /> : undefined}>
      {q.isLoading && <Wait />}
      {!q.isLoading && !read && <None>{q.data?.error ?? q.data?.reason ?? "attribution could not be read"}</None>}
      {read && (
        <ul className="ct-factors">
          {bars.map((b) => (
            <li key={b.label}>
              <span>{b.label}</span>
              <ZeroBar v={b.v} max={max} />
              <b>{fmtCash(b.v)}</b>
            </li>
          ))}
        </ul>
      )}
      <Rows
        rows={[
          // The columns a narrow table leaves out.
          { label: "Entry", value: <Cash v={row.entryCash} />, narrow: true },
          { label: "Exit", value: <Cash v={row.exitCash} />, narrow: true },
          { label: "Gross", value: <Cash v={row.gross} /> },
          { label: row.settlementFees === null && row.fees !== null ? "Fees, settlement included" : "Fees", value: <Cost v={row.fees} /> },
          { label: "Settlement fees", value: <Cost v={row.settlementFees} /> },
          { label: "Net", value: <Cash v={row.net} /> },
        ]}
      />
      {read && (
        <button type="button" className="link-button ct-more" aria-expanded={full} aria-controls={`ct-full-${id}`} onClick={onFull}>
          {full ? "Hide the full attribution" : "Full attribution ›"}
        </button>
      )}
      {mode === "live" && row.feeEstimated && <None>The fee is the schedule&apos;s until the broker&apos;s is recorded.</None>}
    </Part>
  );
}

const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** What a run of refused checks was refused for: the gate's own name where one gate stopped it. */
export function runWords(r: Pick<PnlTraceRun, "outcome" | "block_detail">): string {
  const outcome = r.outcome ?? "";
  if (outcome === "gate_blocked" && r.block_detail) return capital(plain(r.block_detail));
  return REFUSAL_WORDS[outcome] ?? (outcome === "" ? "Not recorded" : capital(plain(outcome)));
}

const span = (r: PnlTraceRun) => (hm(r.first) === hm(r.last) ? hm(r.first) : `${hm(r.first)} to ${hm(r.last)}`);

function Attempts({ entry }: { entry: NonNullable<PnlTrace["entry"]> }) {
  return (
    <ul className="ct-got">
      {(entry.runs ?? []).map((r, i) => (
        <li key={i}>
          <span>{span(r)}</span>
          <span>{runWords(r)}</span>
          <b>
            {String(r.count)} {r.count === 1 ? "try" : "tries"}
          </b>
        </li>
      ))}
      {(entry.runs_omitted ?? 0) > 0 && (
        <li>
          <span />
          <span className="muted">{String(entry.runs_omitted)} more runs in between</span>
        </li>
      )}
      {entry.filled !== undefined && (
        <li className="is-filled">
          <span>{hm(entry.filled.at)}</span>
          <span>Filled</span>
        </li>
      )}
    </ul>
  );
}

function HowIn({ row, id, mode, full, onFull }: { row: MeicTradeRow; id: string; mode: TradingMode; full: boolean; onFull: () => void }) {
  const { data: t, isLoading, isError } = usePnlTrace("meic", id, mode);
  const entry = t?.ok === true && t.found === true && t.entry?.recorded === true ? t.entry : null;
  const gamma = entry?.filled?.detail["gex_positive"];
  return (
    <Part title="How it got in">
      {isLoading && <Wait />}
      {!isLoading && entry === null && (
        <None>{isError || t?.ok !== true ? "could not be read" : (t.entry?.reason ?? t.reason ?? "attempts not recorded")}</None>
      )}
      {entry !== null && <Attempts entry={entry} />}
      <Rows
        rows={[
          { label: "Price", value: fmtPrice(row.netCredit) },
          {
            label: "Quantity and wings",
            value: `${row.quantity === null ? "—" : String(row.quantity)}, ${row.wingWidth === null ? "—" : String(row.wingWidth)} wide`,
          },
          { label: "IV rank at entry", value: fmtIvr(row.ivRankAtEntry) },
          gamma === undefined || gamma === null ? null : { label: "Dealer gamma", value: Number(gamma) === 1 ? "positive" : "negative" },
          { label: "Slippage, in the fills", value: row.slippage === null ? "n/r" : fmtUsdPlain(row.slippage) },
        ]}
      />
      {t?.found === true && (
        <button type="button" className="link-button ct-more" aria-expanded={full} aria-controls={`ct-full-${id}`} onClick={onFull}>
          {full ? "Hide the full record" : t.orders?.recorded === true ? "Orders and full record ›" : "Full record ›"}
        </button>
      )}
    </Part>
  );
}

export function MeicTradeDetail({ row, id, mode }: { row: MeicTradeRow; id: string; mode: TradingMode }) {
  const [full, setFull] = useState<"attribution" | "record" | null>(null);
  const flip = (k: "attribution" | "record") => () => setFull((now) => (now === k ? null : k));
  const q = useTradeAttribution("meic", id, mode);
  const stop = q.data?.trade?.exits.find((e) => e.reason === "per_side_stop")?.time ?? null;
  return (
    <div className="trade-drill ct-drill">
      <div className="ct-parts">
        <HowFar id={id} mode={mode} stop={stop} />
        <MoneyFrom row={row} id={id} mode={mode} q={q} full={full === "attribution"} onFull={flip("attribution")} />
        <HowIn row={row} id={id} mode={mode} full={full === "record"} onFull={flip("record")} />
      </div>
      <div id={`ct-full-${id}`} hidden={full === null}>
        {full === "attribution" && <TradeAttribution module="meic" position={id} mode={mode} />}
        {full === "record" && <TradeTrace module="meic" position={id} mode={mode} />}
      </div>
    </div>
  );
}
