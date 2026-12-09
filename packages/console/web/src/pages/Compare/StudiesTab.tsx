import { useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import {
  STUDY_COMPARE_MAX,
  isStudyCompareFill,
  isStudySlug,
  type StudyCompare,
  type StudyCompareBar,
  type StudyCompareCell,
  type StudyCompareColumn,
  type StudyCompareFill,
  type StudyCompareStudy,
} from "@console/shared";
import { Card } from "../../components/DataTable";
import { useBridged } from "../../lib/bridged";
import { useBacktestResultsOn, Withheld } from "../../lib/backtestResults";
import { fmtMoney } from "../../lib/format";
import { STUDY_COMPARE_LIST_KEY } from "./CompareStudyLink";
import { DetailCards, Facts } from "./StudiesDetail";
import { LICENCE_LINE, PrintHead, PrintRule } from "./StudiesPrint";

/**
 * Compare › studies: picked research studies side by side, window by window (orchestrator
 * `study-compare`, over the backtest's `read study-compare`). Each study's own judged window on the
 * fill its verdict was judged on shows the recorded verdict, marked VERDICT; every other figure is a
 * reading by the study's own rule, marked so, and never a verdict. A cell with no figure says why in
 * words. The page draws what it is given and works nothing out: every figure, bar and word is the
 * bridge's. Under the table, `StudiesDetail` draws the readings from each pick's rows and the counted
 * facts, none of them a verdict. Picks ride in `?s=`, the fill in `?fill=`. Fails closed on the backtest feature
 * (`FAIL_CLOSED_SLIDES`); the server refuses on its own too.
 */

const BAR_LABEL: Record<string, string> = { capital: "cap", tail: "tail", delta: "Δ" };

export function parsePicks(raw: string | null): string[] {
  const out: string[] = [];
  for (const x of (raw ?? "").split(",")) {
    if (isStudySlug(x) && !out.includes(x) && out.length < STUDY_COMPARE_MAX) out.push(x);
  }
  return out;
}

function year(d: string): string {
  return d.slice(0, 4);
}

/** "2020 – 2022", or one year when the span is inside one. */
export function spanLabel(c: { from: string; through: string }): string {
  return year(c.from) === year(c.through) ? year(c.from) : `${year(c.from)} – ${year(c.through)}`;
}

function days(c: { from: string; through: string }): number {
  return Math.max(1, (Date.parse(`${c.through}T00:00:00Z`) - Date.parse(`${c.from}T00:00:00Z`)) / 86_400_000 + 1);
}

/** What a column is, in the strip's words. */
export function columnRole(c: StudyCompareColumn, studies: StudyCompareStudy[]): { role: string; who: string } {
  const name = (s: string) => studies.find((x) => x.study === s)?.study.replace(/^item/, "item ") ?? s;
  if (c.whole) return { role: "whole span", who: "every pick, read whole" };
  if (c.judged.length > 0) {
    const read = c.reported.length > 0 ? `; read by ${c.reported.map(name).join(", ")}` : "";
    return { role: "judged", who: `${c.judged.map(name).join(", ")} judged here${read}` };
  }
  return { role: "read", who: `${c.reported.map(name).join(", ")} replayed here, never judged` };
}

function word(v: string | null): string {
  return (v ?? "no verdict").replace(/_/g, " ");
}

function verdictClass(v: string | null): string {
  if (v === "pass") return "verdict-pass";
  if (v === "fail") return "verdict-fail";
  return "verdict-none";
}

function fmtT(v: number | null): string {
  return v === null ? "—" : v.toFixed(2);
}

function fmtSigned(v: number | null): string {
  if (v === null) return "—";
  return v > 0 ? `+${fmtMoney(v)}` : fmtMoney(v);
}

function BarTags({ bars }: { bars: Record<string, StudyCompareBar> }) {
  return (
    <span className="scs-bars">
      {Object.entries(bars).map(([k, b]) =>
        b.verdict === "not applicable" ? null : (
          <span key={k} className={`scs-tag ${verdictClass(b.verdict)}`} title={b.why ?? `${k}: ${word(b.verdict)}`}>
            {BAR_LABEL[k] ?? k}
          </span>
        ),
      )}
    </span>
  );
}

function Cell({ c }: { c: StudyCompareCell | undefined }) {
  if (c === undefined) return <td colSpan={4} className="scs-words muted" />;
  if (c.kind === "empty") {
    return (
      <td colSpan={4} className="scs-words muted">
        {c.words}
      </td>
    );
  }
  return (
    <>
      <td className="num">{fmtSigned(c.meanNet)}</td>
      <td className="num">{fmtT(c.capitalT)}</td>
      <td className="num">{fmtT(c.deltaT)}</td>
      <td className="scs-barcell" title={`${c.rows ?? 0} trades, ${c.first ?? "?"} to ${c.last ?? "?"}`}>
        <BarTags bars={c.bars} />
        {c.kind === "verdict" ? <b className="scs-mark scs-verdict">VERDICT</b> : <span className="scs-mark scs-reading">reading</span>}
      </td>
    </>
  );
}

function Picker({
  picks,
  list,
  shown,
  setPicks,
}: {
  picks: string[];
  list: StudyCompareStudy[];
  shown: StudyCompareStudy[];
  setPicks: (p: string[]) => void;
}) {
  const byStudy = new Map([...list, ...shown].map((s) => [s.study, s]));
  const addable = list.filter((s) => !picks.includes(s.study));
  return (
    <div className="scs-picks">
      {picks.map((p) => {
        const s = byStudy.get(p);
        const verdicts = [...new Set((s?.arms ?? []).map((a) => word(a.verdict)))];
        return (
          <span key={p} className="scs-pick">
            <span className="scs-pick-name">
              {p.replace(/^item/, "item ")}
              {s?.title ? <span className="muted"> · {s.title}</span> : null}
            </span>
            {verdicts.length === 1 ? <span className={`scs-tag ${verdictClass(s?.arms[0]?.verdict ?? null)}`}>{verdicts[0]}</span> : null}
            <button type="button" className="scs-x" aria-label={`remove ${p}`} onClick={() => setPicks(picks.filter((x) => x !== p))}>
              ×
            </button>
          </span>
        );
      })}
      {picks.length < STUDY_COMPARE_MAX ? (
        <label className="scs-add">
          <select
            aria-label="Add a study"
            value=""
            onChange={(e) => {
              if (e.target.value) setPicks([...picks, e.target.value]);
            }}
          >
            <option value="">+ add a study</option>
            {addable.map((s) => (
              <option key={s.study} value={s.study} disabled={!s.comparable}>
                {`${s.study}${s.title ? ` · ${s.title}` : ""}${s.comparable ? "" : ` (${s.why ?? "cannot be compared"})`}`}
              </option>
            ))}
          </select>
        </label>
      ) : null}
    </div>
  );
}

export function WindowStrip({ columns, studies }: { columns: StudyCompareColumn[]; studies: StudyCompareStudy[] }) {
  const parts = columns.filter((c) => !c.whole);
  if (parts.length === 0) return null;
  return (
    <div className="scs-strip" aria-label="The windows compared">
      {parts.map((c) => {
        const { role, who } = columnRole(c, studies);
        return (
          <div key={c.key} className={`scs-window scs-${role}`} style={{ flexGrow: days(c) }}>
            <b>
              {spanLabel(c)} · {role}
            </b>{" "}
            <span className="scs-who">{who}</span>
            <span className="scs-dates muted">
              {c.from} to {c.through}
            </span>
          </div>
        );
      })}
    </div>
  );
}

function VerdictBox({ studies }: { studies: StudyCompareStudy[] }) {
  return (
    <div className="scs-verdicts">
      {studies.map((s) => (
        <div key={s.study} className="scs-verdict-line">
          <b>{s.study.replace(/^item/, "Item ")}</b>
          {s.status ? <span className="muted"> · {s.status}</span> : null}
          {s.provisional ? <span className="chip chip-warn">provisional</span> : null}
          {s.stale ? (
            <span className="chip chip-warn" title="its code changed since the result was written">
              stale
            </span>
          ) : null}
          {s.holdoutSeen ? <span className="muted"> · its holdout was seen: its design part only</span> : null}
          {!s.comparable ? <span className="muted"> · cannot be compared: {s.why ?? "no reason given"}</span> : null}
          <ul>
            {s.arms.map((a) => (
              <li key={a.arm}>
                {a.arm}: <span className={`scs-tag ${verdictClass(a.verdict)}`}>{word(a.verdict)}</span>
                {a.why ? <span className="muted"> {a.why}</span> : null}
              </li>
            ))}
          </ul>
        </div>
      ))}
      <p className="scs-reading-note">Everything else here is a reading, never a verdict.</p>
    </div>
  );
}

function Table({ data }: { data: StudyCompare }) {
  const shown = data.studies.filter((s) => s.comparable);
  if (shown.length === 0 || data.columns.length === 0) return null;
  return (
    <div className="scs-table-wrap">
      <table className="scs-table">
        <thead>
          <tr>
            <th rowSpan={2}>Structure</th>
            {data.columns.map((c) => (
              <th key={c.key} colSpan={4} className="scs-colhead">
                {spanLabel(c)} · {columnRole(c, data.studies).role}
              </th>
            ))}
          </tr>
          <tr>
            {data.columns.map((c) => (
              <ColumnHeads key={c.key} fill={data.fill} />
            ))}
          </tr>
        </thead>
        {shown.map((s) => (
          <tbody key={s.study}>
            <tr className="scs-study">
              <td colSpan={1 + data.columns.length * 4}>
                <b>{s.study.replace(/^item/, "Item ")}</b>
                {s.title ? <span className="muted"> · {s.title}</span> : null}
              </td>
            </tr>
            {s.arms.map((a) => (
              <tr key={a.arm}>
                <td>{a.arm}</td>
                {data.columns.map((c) => (
                  <Cell key={c.key} c={a.cells.find((x) => x.column === c.key)} />
                ))}
              </tr>
            ))}
          </tbody>
        ))}
      </table>
    </div>
  );
}

function ColumnHeads({ fill }: { fill: StudyCompareFill }) {
  return (
    <>
      <th
        className="num"
        title={fill === "mid" ? "mean net a trade at mid, after fees, no slippage" : "mean net a trade, after fees and slippage"}
      >
        {fill === "mid" ? "Mean at mid" : "Mean"}
      </th>
      <th className="num">Cap t</th>
      <th className="num">Δ t</th>
      <th>Bars</th>
    </>
  );
}

/** Everything below the picker: the verdicts, the table and the definitions, from the bridge's data. */
export function ComparisonView({ data }: { data: StudyCompare }) {
  const studies = data.studies;
  return (
    <>
      <PrintHead picks={studies.map((s) => s.study)} fill={data.fill} />
      <VerdictBox studies={studies} />
      {/* The counted facts on page 1 of the paper; on screen they stay under the table. */}
      <div className="scs-print-only">
        <Facts data={data} />
      </div>
      {studies.some((s) => s.comparable) ? (
        <Card title="Every structure, each window" className="scs-table-card" printOpen>
          <Table data={data} />
        </Card>
      ) : (
        <p className="muted">None of these studies has rows beside its result yet, so only their verdicts are shown.</p>
      )}
      <DetailCards data={data} />
      <Card title="Definitions" printOpen>
        <dl className="scs-defs">
          {data.definitions.map((d) => (
            <div key={d.term}>
              <dt>{d.term}</dt>
              <dd>{d.text}</dd>
            </div>
          ))}
        </dl>
      </Card>
    </>
  );
}

export function StudiesTab() {
  const on = useBacktestResultsOn();
  const [params, setParams] = useSearchParams();
  const picks = useMemo(() => parsePicks(params.get("s")), [params]);
  const rawFill = params.get("fill") ?? "model";
  const fill: StudyCompareFill = isStudyCompareFill(rawFill) ? rawFill : "model";
  const set = (next: { s?: string[]; fill?: StudyCompareFill }) =>
    setParams(
      (p) => {
        const q = new URLSearchParams(p);
        const s = next.s ?? picks;
        if (s.length > 0) q.set("s", s.join(","));
        else q.delete("s");
        const f = next.fill ?? fill;
        if (f === "model") q.delete("fill");
        else q.set("fill", f);
        return q;
      },
      { replace: true },
    );
  const list = useBridged<StudyCompare>(STUDY_COMPARE_LIST_KEY, "/api/compare/studies", 300_000, on);
  const read = useBridged<StudyCompare>(
    ["study-compare", picks.join(","), fill],
    `/api/compare/studies?s=${encodeURIComponent(picks.join(","))}&fill=${fill}`,
    300_000,
    on && picks.length > 0,
  );
  if (!on) return <Withheld />;
  const listed = list.data?.ok && list.data.data ? list.data.data.studies : [];
  const data = read.data?.ok && read.data.data ? read.data.data : null;
  const studies = data?.studies ?? [];
  return (
    <div className="study-compare">
      <PrintRule picks={picks} fill={fill} />
      <p className="cs-q">How do these studies compare, window by window?</p>
      <Card title="Set side by side" printOpen>
        <Picker picks={picks} list={listed} shown={studies} setPicks={(s) => set({ s })} />
        <div className="scs-fill" role="group" aria-label="Fill">
          <span className="muted">fill</span>
          {(["model", "mid"] as const).map((f) => (
            <button
              key={f}
              type="button"
              className={f === fill ? "scs-on" : undefined}
              aria-pressed={f === fill}
              onClick={() => set({ fill: f })}
            >
              {f}
            </button>
          ))}
          {fill === "mid" ? (
            <span className="muted scs-sm">every figure at mid is a reading; the verdicts stand on the model fill</span>
          ) : null}
        </div>
        {list.data && !list.data.ok ? <p className="pnl-neg">{list.data.error}</p> : null}
        {picks.length === 0 ? (
          <p className="muted">
            Pick studies to set side by side. A study can be compared once it has written its rows beside its result (a run after this page
            arrived).
          </p>
        ) : null}
        {data ? <WindowStrip columns={data.columns} studies={studies} /> : null}
      </Card>
      {picks.length > 0 && read.isLoading ? (
        <p className="muted">Reading the studies… a reading runs each study’s own rule, so this takes a while.</p>
      ) : null}
      {read.data && !read.data.ok ? <p className="pnl-neg">{read.data.error}</p> : null}
      {data ? <ComparisonView data={data} /> : null}
      <p className="muted scs-sm scs-licence">{LICENCE_LINE}</p>
    </div>
  );
}
