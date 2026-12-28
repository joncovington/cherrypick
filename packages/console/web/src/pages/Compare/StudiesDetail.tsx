import { useMemo, useState } from "react";
import type {
  StudyCompare,
  StudyCompareArmRef,
  StudyCompareCurve,
  StudyCompareDetail,
  StudyCompareFill,
  StudyCompareStudy,
} from "@console/shared";
import { Card } from "../../components/DataTable";
import { LineChart, SERIES_COLORS } from "../../components/Charts";
import { TimeLineChart } from "../../components/chart/TimeLineChart";
import { fmtMoney } from "../../lib/format";

/**
 * Compare › studies, under the table: the readings the backtest read from each pick's rows (its
 * `detail` block) and the facts the orchestrator counted. Every card here is a reading and says so; none
 * shows VERDICT. Every figure, word and pair is the bridge's: the page picks which lines to draw and
 * formats, and works nothing out. Money is labelled by the fill read. An observation's lines and swatches
 * are dashed, and it has no row in the judged-window strip: it judged nothing.
 */

/** Whether a study is an observation: its result says so, or the register does where there is no result read. */
export function isObservation(s: StudyCompareStudy): boolean {
  return s.observation !== null || s.status === "observation";
}

function name(s: string): string {
  return s.replace(/^item/, "");
}

function ref(r: StudyCompareArmRef): string {
  return `${name(r.study)} ${r.arm}`;
}

function signed(v: number | null): string {
  if (v === null) return "—";
  return v > 0 ? `+${fmtMoney(v)}` : fmtMoney(v);
}

function fixed(v: number | null): string {
  return v === null ? "—" : v.toFixed(2);
}

function moneyNote(fill: StudyCompareFill): string {
  return fill === "mid"
    ? "Whole-position dollars, one contract a trade, at mid after fees with no slippage."
    : "Whole-position dollars, one contract a trade, after fees and the suite's slippage (model fill).";
}

function Reading() {
  return <span className="scs-reading-chip">reading</span>;
}

function Words({ children }: { children: string }) {
  return <span className="scs-words-inline">{children}</span>;
}

export function Facts({ data, className }: { data: StudyCompare; className?: string }) {
  if (data.facts.length === 0) return null;
  return (
    <Card
      title="What the record says"
      className={className}
      printOpen
      controls={<span className="scs-reading-chip">counted, not judged</span>}
    >
      <div className="scs-facts">
        {data.facts.map((f) => (
          <div key={f.key} className="scs-fact">
            {/* Nothing to count (no recorded verdict among the picks): the words stand in the count's
                place, and the delta tile, a count of verdicts too, shows a dash above them. */}
            <span className="scs-fact-count">
              {f.count === null || f.of === null ? (f.key === "delta_only" ? "—" : f.words) : `${f.count} of ${f.of}`}
            </span>
            {f.count === null && f.key !== "delta_only" ? null : <span className="scs-fact-words">{f.words}</span>}
            <span className="scs-fact-rule muted">rule: {f.rule}</span>
          </div>
        ))}
      </div>
    </Card>
  );
}

/** The last point of each date: a day's running net once its trades are in. */
function byDay(points: [string, number][]): { x: string; y: number }[] {
  const out: { x: string; y: number }[] = [];
  for (const [x, y] of points) {
    if (out.length > 0 && out[out.length - 1]!.x === x) out[out.length - 1] = { x, y };
    else out.push({ x, y });
  }
  return out;
}

function key(c: StudyCompareArmRef): string {
  return `${c.study}:${c.arm}`;
}

/** The arms a chart draws before anyone picks: each study's baseline arm, and each arm of an
 *  observation that sits under a picked study's baseline arm (its replay of that arm). */
export function defaultLines(studies: StudyCompareStudy[]): string[] {
  return studies.flatMap((s) => {
    const own = s.arms.filter((a) => a.baseline).map((a) => key({ study: s.study, arm: a.arm }));
    const merged = Object.entries(s.observation?.replays ?? {})
      .filter(
        ([arm, r]) =>
          !s.arms.some((a) => a.arm === arm) &&
          studies.some((t) => t.study === r.study && t.arms.some((a) => a.arm === r.arm && a.baseline)),
      )
      .map(([arm]) => key({ study: s.study, arm }));
    return [...own, ...merged];
  });
}

/** Each study's judged windows on a calendar-date track of its own. The chart above spaces trading
 *  days evenly, so the strip is not drawn as if aligned to the plot; it carries its own end dates. */
function JudgedBands({ curves, studies }: { curves: StudyCompareCurve[]; studies: StudyCompareStudy[] }) {
  const all = curves.flatMap((c) => c.points.map((p) => p[0]));
  const judging = studies.filter((s) => !isObservation(s));
  if (all.length === 0 || judging.length === 0) return null;
  const first = all.reduce((a, b) => (a < b ? a : b));
  const last = all.reduce((a, b) => (a > b ? a : b));
  const lo = Date.parse(first);
  const span = Math.max(1, Date.parse(last) - lo);
  const pct = (d: string) => Math.min(100, Math.max(0, ((Date.parse(d) - lo) / span) * 100));
  return (
    <div className="scs-bands" aria-label="Each study's judged windows">
      <p className="muted scs-sm">Judged windows by calendar date</p>
      <div className="scs-band-row muted">
        <span className="scs-band-label" />
        <span className="scs-band-ends">
          <span>{first}</span>
          <span>{last}</span>
        </span>
      </div>
      {judging.map((s) => {
        const c = curves.find((x) => x.study === s.study);
        return (
          <div key={s.study} className="scs-band-row">
            <span className="scs-band-label">{name(s.study)} judged</span>
            <span className="scs-band-track">
              {(c?.judged ?? []).map((w) => (
                <span
                  key={`${w.from}-${w.through}`}
                  className="scs-band"
                  style={{ left: `${pct(w.from)}%`, width: `${Math.max(0.5, pct(w.through) - pct(w.from))}%` }}
                  title={`${w.from} to ${w.through}`}
                />
              ))}
            </span>
          </div>
        );
      })}
    </div>
  );
}

/** A line's key in a chip or the paper legend: solid, or dashed for an observation's line. */
function Swatch({ color, dashed }: { color: string; dashed: boolean }) {
  return dashed ? (
    <span className="scs-swatch scs-dashed" style={{ color }} />
  ) : (
    <span className="scs-swatch" style={{ background: color }} />
  );
}

export function Cumulative({
  detail,
  studies,
  fill,
}: {
  detail: StudyCompareDetail;
  studies: StudyCompareStudy[];
  fill: StudyCompareFill;
}) {
  const [on, setOn] = useState<string[]>(() => defaultLines(studies));
  const colour = (c: StudyCompareCurve) => SERIES_COLORS[detail.cumulative.indexOf(c) % SERIES_COLORS.length]!;
  const observations = new Set(studies.filter(isObservation).map((s) => s.study));
  // Memoized: the paper twin spaces the union of dates with an indexOf per point.
  const series = useMemo(
    () =>
      detail.cumulative
        .filter((c) => on.includes(key(c)) && c.points.length > 0)
        .map((c) => ({
          label: ref(c),
          color: SERIES_COLORS[detail.cumulative.indexOf(c) % SERIES_COLORS.length]!,
          points: byDay(c.points),
          dashed: observations.has(c.study),
        })),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `observations` is derived from `studies`
    [detail, on, studies],
  );
  const cents = (v: number) => fmtMoney(v / 100);
  // The zero line reads "$0": a figure shown as $0.00 on this page means a figure, never an axis.
  const axis = (v: number) => (v === 0 ? "$0" : cents(v));
  return (
    <Card title="Cumulative net, every pick" className="scs-chart-card" printOpen controls={<Reading />}>
      <p className="muted scs-sm">Each pick's baseline arm is drawn to begin with; add any other arm below.</p>
      {series.length > 0 ? (
        <>
          <div className="scs-screen-chart">
            <TimeLineChart series={series} height={260} yFormat={cents} />
          </div>
          {/* On paper: the same lines, drawn in the page's colours, with a legend where the chips were. */}
          <div className="scs-print-only scs-print-chart">
            <LineChart series={series} height={300} yFormat={axis} />
            <div className="scs-print-legend">
              {series.map((s) => (
                <span key={s.label}>
                  <Swatch color={s.color} dashed={s.dashed} />
                  {s.label}
                </span>
              ))}
            </div>
          </div>
        </>
      ) : (
        <p className="muted">No arm picked.</p>
      )}
      <p className="muted scs-sm">{moneyNote(fill)}</p>
      <div className="scs-lines">
        {studies.map((s) => (
          <div key={s.study} className="scs-line-group" role="group" aria-label={`${s.study} arms`}>
            <span className="scs-line-study">{s.study.replace(/^item/, "item ")}</span>
            {detail.cumulative.find((c) => c.study === s.study && c.words !== null) !== undefined && (
              <Words>{detail.cumulative.find((c) => c.study === s.study && c.words !== null)!.words!}</Words>
            )}
            {detail.cumulative
              .filter((c) => c.study === s.study)
              .map((c) => {
                const k = key(c);
                const pressed = on.includes(k);
                return (
                  <button
                    key={k}
                    type="button"
                    className={`scs-line${pressed ? " scs-on" : ""}`}
                    aria-pressed={pressed}
                    disabled={c.words !== null}
                    title={c.words ?? undefined}
                    onClick={() => setOn(pressed ? on.filter((x) => x !== k) : [...on, k])}
                  >
                    <Swatch color={colour(c)} dashed={observations.has(c.study)} />
                    {c.arm}
                  </button>
                );
              })}
          </div>
        ))}
      </div>
      <JudgedBands curves={detail.cumulative} studies={studies} />
    </Card>
  );
}

function Pairs({ data, detail }: { data: StudyCompare; detail: StudyCompareDetail }) {
  if (detail.pairs.length === 0) return null;
  return (
    <Card title="What each change did" printOpen controls={<Reading />}>
      <p className="muted scs-sm">
        Pairs are derived, never picked: each arm against its own study's baseline, and the same arm in two picks. Sessions both traded
        only; t on the paired differences.
      </p>
      <div className="scs-table-wrap">
        <table className="scs-table">
          <thead>
            <tr>
              <th>Pair, same sessions</th>
              {data.columns.map((c) => (
                <th key={c.key} className="num scs-colhead">
                  {c.from.slice(0, 4)}–{c.through.slice(2, 4)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {detail.pairs.map((p) => (
              <tr key={`${key(p.a)}-${key(p.b)}`}>
                <td>
                  {ref(p.a)} − {ref(p.b)}
                </td>
                {data.columns.map((c) => {
                  const x = p.cells.find((y) => y.column === c.key);
                  if (x === undefined) return <td key={c.key} />;
                  if (x.t === null)
                    return (
                      <td key={c.key} className="scs-words">
                        {x.meanDiff !== null ? `${signed(x.meanDiff)} · ` : ""}
                        {x.words ?? "—"}
                      </td>
                    );
                  return (
                    <td key={c.key} className="num">
                      {signed(x.meanDiff)}{" "}
                      <span className="muted">
                        t {fixed(x.t)} · {x.sessions}
                      </span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function Filters({ detail, fill }: { detail: StudyCompareDetail; fill: StudyCompareFill }) {
  return (
    <>
      {detail.filters.map((f) => (
        <Card key={`${f.child}-${f.parent}`} title="What the filter did" printOpen controls={<Reading />}>
          <p className="muted scs-sm">
            {f.child.replace(/^item/, "Item ")} declares {f.parent.replace(/^item/, "item ")} as its parent and one filter: {f.words}.{" "}
            {f.parent.replace(/^item/, "Item ")}'s trades over its whole span, split by that filter; Welch t on kept against set aside.
          </p>
          {f.note !== null ? (
            <p className="scs-words">{f.note}</p>
          ) : (
            <div className="scs-table-wrap">
              <table className="scs-table">
                <thead>
                  <tr>
                    <th>Arm</th>
                    <th className="num">kept n</th>
                    <th className="num">kept mean</th>
                    <th className="num">set aside n</th>
                    <th className="num">set aside mean</th>
                    <th className="num">difference</th>
                    <th className="num">Welch t</th>
                    <th className="num">no prior close</th>
                  </tr>
                </thead>
                <tbody>
                  {f.arms.map((a) => (
                    <tr key={a.arm}>
                      <td>{a.arm}</td>
                      <td className="num">{a.kept.n}</td>
                      <td className="num">{signed(a.kept.meanNet)}</td>
                      <td className="num">{a.setAside.n}</td>
                      <td className="num">{signed(a.setAside.meanNet)}</td>
                      <td className="num">{signed(a.diff)}</td>
                      <td className="num">{fixed(a.t)}</td>
                      <td className="num">{a.noPrior}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="muted scs-sm">Means are per trade. {moneyNote(fill)}</p>
        </Card>
      ))}
    </>
  );
}

function bandHead(b: { name: string; top: number | null }, prev: number | null): string {
  if (b.top === null) return `${b.name} (above ${prev ?? "—"})`;
  return prev === null ? `${b.name} (to ${b.top})` : `${b.name} (${prev}–${b.top})`;
}

function Bands({ detail, fill }: { detail: StudyCompareDetail; fill: StudyCompareFill }) {
  const b = detail.bands;
  const heads = [...b.bands.map((x, i) => bandHead(x, i > 0 ? (b.bands[i - 1]!.top ?? null) : null)), "no prior close"];
  return (
    <Card title="By VIX band" printOpen controls={<Reading />}>
      <p className="muted scs-sm">
        MEIC's bands on the prior session's Cboe VIX close, each band holding up to and including its top. Mean net per trade · trades.
      </p>
      {b.words !== null ? (
        <p className="scs-words">{b.words}</p>
      ) : (
        <div className="scs-table-wrap">
          <table className="scs-table">
            <thead>
              <tr>
                <th>Arm</th>
                {heads.map((h) => (
                  <th key={h} className="num">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {b.arms.map((a) => (
                <tr key={key(a)}>
                  <td>{ref(a)}</td>
                  {a.words !== null ? (
                    <td colSpan={heads.length} className="scs-words">
                      {a.words}
                    </td>
                  ) : (
                    a.groups.map((g) => (
                      <td key={g.band} className={g.words !== null ? "scs-words" : "num"}>
                        {g.words !== null ? (
                          g.words
                        ) : (
                          <>
                            {signed(g.meanNet)} <span className="muted">· {g.n}</span>
                          </>
                        )}
                      </td>
                    ))
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="muted scs-sm">{moneyNote(fill)}</p>
    </Card>
  );
}

function Years({ detail, fill }: { detail: StudyCompareDetail; fill: StudyCompareFill }) {
  const y = detail.years;
  if (y.years.length === 0) return null;
  return (
    <Card title="By year" printOpen controls={<Reading />}>
      <p className="muted scs-sm">Mean net per trade · trades.</p>
      <div className="scs-table-wrap">
        <table className="scs-table">
          <thead>
            <tr>
              <th>Arm</th>
              {y.years.map((yr) => (
                <th key={yr} className="num">
                  {yr}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {y.arms.map((a) => (
              <tr key={key(a)}>
                <td>{ref(a)}</td>
                {a.words !== null ? (
                  <td colSpan={y.years.length} className="scs-words">
                    {a.words}
                  </td>
                ) : (
                  a.cells.map((c) => (
                    <td key={c.year} className={c.words !== null ? "scs-words" : "num"}>
                      {c.words !== null ? (
                        c.words
                      ) : (
                        <>
                          {signed(c.meanNet)} <span className="muted">· {c.n}</span>
                        </>
                      )}
                    </td>
                  ))
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted scs-sm">{moneyNote(fill)}</p>
    </Card>
  );
}

function Whole({ detail, fill }: { detail: StudyCompareDetail; fill: StudyCompareFill }) {
  return (
    <Card title="Whole span in detail" printOpen controls={<Reading />}>
      <p className="muted scs-sm">
        Each arm over its own span. Trades a year are the tail bar's own count. The tail figures are the recorded part's where the span is
        one judged part on the verdict's fill, and a reading's otherwise.
      </p>
      <div className="scs-table-wrap">
        <table className="scs-table">
          <thead>
            <tr>
              <th>Arm</th>
              <th>span</th>
              <th className="num">trades</th>
              <th className="num">trades a year</th>
              <th className="num">net a year</th>
              <th className="num">p99 yearly drawdown</th>
              <th className="num">worst trade</th>
              <th>figures from</th>
            </tr>
          </thead>
          <tbody>
            {detail.whole.map((w) => (
              <tr key={key(w)}>
                <td>{ref(w)}</td>
                {w.from === null ? (
                  <td colSpan={7} className="scs-words">
                    {w.words ?? "—"}
                  </td>
                ) : (
                  <>
                    <td>
                      {w.from.slice(0, 7)} → {(w.through ?? "").slice(0, 7)}
                    </td>
                    <td className="num">{w.trades ?? "—"}</td>
                    {w.yearNet === null ? (
                      <td colSpan={3} className="scs-words">
                        {w.words ?? "—"}
                      </td>
                    ) : (
                      <>
                        <td className="num">{w.perYear ?? "—"}</td>
                        <td className="num">{signed(w.yearNet)}</td>
                        <td className="num">{w.drawdownP99Year === null ? "—" : fmtMoney(w.drawdownP99Year)}</td>
                      </>
                    )}
                    <td className="num">{signed(w.worst)}</td>
                    <td className="muted">{w.source === "record" ? "the record" : "a reading"}</td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted scs-sm">{moneyNote(fill)}</p>
    </Card>
  );
}

/** Every card under the table, in order. Nothing when the reply carries no detail block. */
export function DetailCards({ data }: { data: StudyCompare }) {
  const detail = data.detail;
  const studies = data.studies.filter((s) => s.comparable);
  if (detail === null || studies.length === 0) return null;
  return (
    <>
      <p className="scs-detail-head">
        <span className="scs-reading-chip">readings</span> Everything below is a reading on the {data.fill} fill, never a verdict.
      </p>
      <Facts data={data} className="scs-screen-only" />
      {/* Keyed on the picks, so a new pick's baseline is drawn rather than the old picks' choice kept. */}
      <Cumulative key={studies.map((s) => s.study).join(",")} detail={detail} studies={studies} fill={data.fill} />
      <Pairs data={data} detail={detail} />
      <Filters detail={detail} fill={data.fill} />
      <Bands detail={detail} fill={data.fill} />
      <Years detail={detail} fill={data.fill} />
      <Whole detail={detail} fill={data.fill} />
    </>
  );
}
