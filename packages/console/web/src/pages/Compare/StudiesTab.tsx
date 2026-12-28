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
import { DetailCards, Facts, isObservation } from "./StudiesDetail";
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
 *
 * An observation (a study declared and run, never judged) carries the dashed "observation" mark where a
 * verdict would stand, never "no verdict"; each of its figures is a reading. A replay's reading that
 * fills a replayed arm's "not replayed here" cell is marked "via N".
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

/** Where a verdict would stand on an observation: the mark, never "no verdict". */
function ObservationMark() {
  return <span className="scs-tag scs-obs">observation</span>;
}

/** What a column is, in the strip's words: who judged it, and who read it, observations included. */
export function columnRole(c: StudyCompareColumn, studies: StudyCompareStudy[]): { role: string; who: string } {
  const name = (s: string) => studies.find((x) => x.study === s)?.study.replace(/^item/, "item ") ?? s;
  if (c.whole) return { role: "whole span", who: "every pick, read whole" };
  const readers = [...c.reported, ...c.observed.filter((x) => !c.reported.includes(x))].map(name).join(", ");
  if (c.judged.length > 0) {
    const read = readers !== "" ? `; read by ${readers}` : "";
    return { role: "judged", who: `${c.judged.map(name).join(", ")} judged here${read}` };
  }
  return { role: "read", who: `read by ${readers}` };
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

function Cell({ c, observation }: { c: StudyCompareCell | undefined; observation: boolean }) {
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
        {c.kind === "verdict" && !observation ? (
          <b className="scs-mark scs-verdict">VERDICT</b>
        ) : (
          <span className="scs-mark scs-reading">reading</span>
        )}
        {c.via !== null ? (
          <span className="scs-via" title={`${c.via.replace(/^item/, "item ")}\u2019s replay, read on its own reading bars`}>
            via {c.via.replace(/^item/, "")}
          </span>
        ) : null}
      </td>
    </>
  );
}

export function Picker({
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
        const obs = s !== undefined && isObservation(s);
        const verdicts = obs ? [] : [...new Set((s?.arms ?? []).map((a) => word(a.verdict)))];
        return (
          <span key={p} className="scs-pick">
            <span className="scs-pick-name">
              {p.replace(/^item/, "item ")}
              {s?.title ? <span className="muted"> · {s.title}</span> : null}
            </span>
            {obs ? <ObservationMark /> : null}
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
                {[
                  s.study,
                  s.title,
                  s.status?.replace(/_/g, " ") ?? null,
                  s.comparable ? null : `not comparable: ${s.why ?? "no reason given"}`,
                ]
                  .filter((x) => x !== null && x !== "")
                  .join(" · ")}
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

/** "item 122's" or "item 122's and item 123's". */
function possessives(studies: string[]): string {
  const ns = studies.map((s) => `${s.replace(/^item/, "item ")}'s`);
  return ns.length <= 1 ? (ns[0] ?? "") : `${ns.slice(0, -1).join(", ")} and ${ns[ns.length - 1]!}`;
}

/** An observation's entry: the mark, no verdict and no arms, what it replays or that it is new, and
 *  its words on sessions already read, as declared. */
function ObservationLine({ s }: { s: StudyCompareStudy }) {
  const replayed = [...new Set(Object.values(s.observation?.replays ?? {}).map((r) => r.study))];
  return (
    <div className="scs-verdict-line scs-obs-line">
      <b>{s.study.replace(/^item/, "Item ")}</b> <ObservationMark />
      <span className="muted"> · no rule, so no verdict. </span>
      {s.stale ? (
        <span className="chip chip-warn" title="its code changed since the result was written">
          stale
        </span>
      ) : null}
      {!s.comparable ? (
        <span className="muted">cannot be compared: {s.why ?? "no reason given"}</span>
      ) : replayed.length > 0 ? (
        <span>
          It replays {possessives(replayed)} arms; its figures fill those arms' “not replayed here” cells, marked via{" "}
          {s.study.replace(/^item/, "")}.
        </span>
      ) : (
        <span>A structure no study judged: its rows are readings on its declared reading bars, every window.</span>
      )}
      {s.observation?.alreadyRead ? <span> {s.observation.alreadyRead}</span> : null}
    </div>
  );
}

function VerdictBox({ studies }: { studies: StudyCompareStudy[] }) {
  const judged = studies.some((s) => s.comparable && !isObservation(s));
  return (
    <div className="scs-verdicts">
      {studies.map((s) =>
        isObservation(s) ? (
          <ObservationLine key={s.study} s={s} />
        ) : (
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
        ),
      )}
      <p className="scs-reading-note">
        {judged || !studies.some((s) => s.comparable)
          ? "Everything else here is a reading, never a verdict."
          : "No pick here carries a verdict: every figure on this page is a reading."}
      </p>
      <ObservationsOnPaper studies={studies} />
    </div>
  );
}

/** On paper, with both kinds picked: one sentence naming the observations. */
function ObservationsOnPaper({ studies }: { studies: StudyCompareStudy[] }) {
  const obs = studies.filter((s) => s.comparable && isObservation(s)).map((s) => s.study.replace(/^item/, ""));
  if (obs.length === 0 || !studies.some((s) => s.comparable && !isObservation(s))) return null;
  const text =
    obs.length === 1
      ? `Item ${obs[0]!} is an observation: every figure of it is a reading.`
      : `Items ${obs.slice(0, -1).join(", ")} and ${obs[obs.length - 1]!} are observations: every figure of theirs is a reading.`;
  return <p className="scs-print-only scs-obs-paper">{text}</p>;
}

function Table({ data }: { data: StudyCompare }) {
  // An observation whose every arm moved under the arms it replays has no rows of its own left to show.
  const shown = data.studies.filter((s) => s.comparable && (s.arms.length > 0 || !isObservation(s)));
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
                {isObservation(s) ? (
                  <>
                    {" "}
                    <ObservationMark />
                  </>
                ) : null}
                {s.title ? <span className="muted"> · {s.title}</span> : null}
              </td>
            </tr>
            {s.arms.map((a) => (
              <tr key={a.arm}>
                <td>{a.arm}</td>
                {data.columns.map((c) => (
                  <Cell key={c.key} c={a.cells.find((x) => x.column === c.key)} observation={isObservation(s)} />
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
        title={fill === "mid" ? "mean net per trade at mid, after fees, no slippage" : "mean net per trade, after fees and slippage"}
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
      <PrintHead picks={picks} fill={fill} />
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
