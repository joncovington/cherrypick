/**
 * The ladder's performance tab: which arm is ahead with its open lots counted, how far each one fell and what
 * money it tied up, and live beside its paper twin. Paper opens on the twin; live is the live ledger as one
 * book. Every dollar, place and fall is the module's (`cli performance`); the page places and words them.
 */
import { useState, type PointerEvent, type ReactNode } from "react";
import type {
  BridgedResult,
  LadderBook,
  LadderFall,
  LadderLivePerformance,
  LadderPairSide,
  LadderPathPoint,
  LadderPerformance,
  LadderPerformanceArm,
  TradingMode,
} from "@console/shared";
import { LADDER_HOSPITAL_DAYS } from "@console/shared";
import { useLadderLive, useLadderLivePerformance, useLadderPerformance } from "../../lib/api";
import { useLadderLogin } from "../../lib/ladderLogin";
import { clock12 } from "../../lib/earningsToday";
import { fmtCash, plural } from "../../lib/format";
import { armWords, byArmOrder } from "../../lib/ladderWords";
import { tickWord, ticksOf } from "../../lib/meicRecord";
import { Card } from "../../components/DataTable";
import { CardWait } from "../../components/CardWait";
import { MeasurementBreaks } from "../../components/MeasurementBreaks";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { fmtUsd, fmtUsdPlain } from "../../components/summary/kit";
import { Lead } from "../Live/PortfolioCards";
import { Legend, NR, Rows, help, shortDay, type Row } from "../Earnings/EarningsParts";
import { Cash, Foot, IntegrityChip, More } from "../Meic/SummarySlide";
import { besideHelp, leftOut } from "./LadderArmsTab";
import { LadderHead, Unread } from "./LadderHead";
import { Meter } from "./LadderLots";
import { FeeChip } from "./LadderSold";

type Window = Pick<LadderPerformance, "since" | "sessions" | "starts" | "at" | "breaks">;

const PAGE_HELP = help("Ladder performance", [
  [
    "Everything counted",
    "A lot is sold only once its price is reached, so sold lots nearly always show a gain. Every total here also counts the open lots, at the price they would sell for.",
  ],
  [
    "Paper and Live",
    "Paper is the practice record of every arm. Live is the real account, which follows one arm's rule. The two are never added together.",
  ],
]);

export function LadderPerformanceHead({ mode, onMode }: { mode: TradingMode; onMode: (m: TradingMode) => void }) {
  return <LadderHead title="Ladder performance" help={PAGE_HELP} mode={mode} onMode={onMode} />;
}

const Layout = ({ children }: { children: ReactNode }) => (
  <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">{children}</div>
);

export const dollars = (v: number) => fmtUsdPlain(Math.round(v)).replace(/\.00$/, "");
const tied = (v: number | null) => (v === null ? NR : dollars(v));

/* ---------------------------------------------------------------- the days counted */

/** A first day in the list's words: the day, and what makes it one. */
export function startWords({ date, arms, breaks }: Window["starts"][number], first: boolean): string {
  const day = `since ${shortDay(date)}`;
  if (first) return day;
  if (arms.length > 0) return `${day}, ${arms.length === 1 ? armWords(arms[0]!) : plural(arms.length, "arm")} joined`;
  return breaks.length > 0 ? `${day}, a rule changed` : day;
}

function Since({ w, onSince, more }: { w: Window; onSince: (since: string | null) => void; more?: ReactNode }) {
  const known = w.starts.some((s) => s.date === w.since);
  return (
    <div className="lp-since">
      {w.starts.length > 0 && (
        <select
          className={`chip review-session-select ${w.starts[0]!.date === w.since ? "" : "scope-select-off-default"}`}
          aria-label="count from"
          value={w.since}
          onChange={(e) => onSince(e.target.value === w.starts[0]!.date ? null : e.target.value)}
        >
          {!known && <option value={w.since}>since {shortDay(w.since)}</option>}
          {w.starts.map((s, i) => (
            <option key={s.date} value={s.date}>
              {startWords(s, i === 0)}
            </option>
          ))}
        </select>
      )}
      <span>
        {plural(w.sessions, "session")}
        {more}
        {w.at !== null && `, to ${shortDay(w.at.date)}${w.at.time === "" ? "" : ` at ${clock12(w.at.time)}`}`}
      </span>
    </div>
  );
}

/** The changes on record inside the days counted: the two sides of one are not the same rule. */
export function useBreaks(w: Pick<Window, "breaks" | "since">) {
  const [open, setOpen] = useState(false);
  const inside = w.breaks.filter((b) => b.break_date > w.since);
  const shown = inside.map((b) => ({ date: b.break_date, key: b.key, note: b.note }));
  const p = { integrity: inside.length === 0 ? undefined : <MeasurementBreaks breaks={shown} />, integrityAttention: true };
  return {
    chip: <IntegrityChip p={p} open={open} onToggle={() => setOpen((v) => !v)} />,
    body: open && p.integrity !== undefined ? <div className="mt-integrity-body">{p.integrity}</div> : null,
  };
}

export function UnpricedChip({ n, whose }: { n: number; whose?: string }) {
  return n === 0 ? null : (
    <WarnChip label={`${plural(n, "session")} n/r`} title="No price that session">
      <p>
        {whose === undefined ? "An open lot" : `${whose}: an open lot`} had no price at {n === 1 ? "that close" : "those closes"}, so there
        is no total for {n === 1 ? "it" : "them"}. A fall in {n === 1 ? "it" : "one"} is not seen.
      </p>
    </WarnChip>
  );
}

/* ---------------------------------------------------------------- the path to the total */

/** Unbroken stretches of points that have a total, as positions in the list. Pure. */
export function stretches(points: ReadonlyArray<Pick<LadderPathPoint, "total">>): number[][] {
  const out: number[][] = [[]];
  points.forEach((p, i) => (p.total === null ? out.push([]) : out.at(-1)!.push(i)));
  return out.filter((r) => r.length > 0);
}

/** The space between the lots sold and the total, one shape for each side, cut where the two lines cross. Pure. */
export function between(
  run: ReadonlyArray<{ x: number; sold: number; total: number }>,
): Array<{ gain: boolean; at: Array<[number, number, number]> }> {
  const out: Array<{ gain: boolean; at: Array<[number, number, number]> }> = [];
  run.slice(1).forEach((b, i) => {
    const a = run[i]!;
    const [da, db] = [a.total - a.sold, b.total - b.sold];
    const mid = da * db < 0 ? da / (da - db) : null;
    const start: [number, number, number] = [a.x, a.sold, a.total];
    const end: [number, number, number] = [b.x, b.sold, b.total];
    const parts: Array<Array<[number, number, number]>> = [[start, end]];
    if (mid !== null) {
      const v = a.sold + (b.sold - a.sold) * mid;
      const cross: [number, number, number] = [a.x + (b.x - a.x) * mid, v, v];
      parts.splice(0, 1, [start, cross], [cross, end]);
    }
    for (const at of parts) {
      const d = at[0]![2] - at[0]![1] || at[1]![2] - at[1]![1];
      if (d !== 0) out.push({ gain: d > 0, at });
    }
  });
  return out;
}

const readAt = (p: Pick<LadderPathPoint, "session" | "now">) => (p.now ? "now" : `${shortDay(p.session)} close`);

/** A stretch of one session, twice over: a line of no length still draws its round end as a dot. */
const ends = (r: number[]) => (r.length === 1 ? [r[0]!, r[0]!] : r);

export function PathChart({ points, label }: { points: LadderPathPoint[]; label: string }) {
  const [over, setOver] = useState<number | null>(null);
  const n = points.length;
  const at = Math.min(over ?? n - 1, n - 1);
  const p = points[at];
  if (p === undefined) return null;
  const x = (i: number) => (n === 1 ? 50 : (i / (n - 1)) * 100);
  const values = points.flatMap((q) => (q.total === null ? [q.sold] : [q.sold, q.total])).filter((v): v is number => v !== null);
  const ticks = ticksOf(Math.min(0, ...values), Math.max(0, ...values));
  const [lo, hi] = [ticks[0]!, ticks.at(-1)!];
  const y = (v: number) => ((hi - v) / (hi - lo)) * 100;
  const xy = (i: number, v: number) => `${x(i).toFixed(2)},${y(v).toFixed(2)}`;
  const runs = stretches(points);
  const gaps = runs.flatMap((r) => between(r.map((i) => ({ x: x(i), sold: points[i]!.sold!, total: points[i]!.total! }))));
  const months = points.flatMap((q, i) => (i === 0 || q.session.slice(0, 7) !== points[i - 1]!.session.slice(0, 7) ? [i] : []));
  // Both ends are always dated; a month between them only where its label has room.
  const kept = months.reduce<number[]>((out, i) => (x(i) - x(out.at(-1)!) > 24 && 100 - x(i) > 24 ? [...out, i] : out), [0]);
  if (n > 1) kept.push(n - 1);
  const move = (e: PointerEvent<HTMLElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    if (box.width > 0) setOver(Math.min(n - 1, Math.max(0, Math.round(((e.clientX - box.left) / box.width) * (n - 1)))));
  };
  return (
    <div className="lp-path">
      <p className="at-read rc-read">
        <b>{readAt(p)}</b>
        <span>
          sold{" "}
          <b>
            <Cash v={p.sold} />
          </b>
        </span>
        <span>
          open lots{" "}
          <b>
            <Cash v={p.open} />
          </b>
        </span>
        <span>
          total{" "}
          <b>
            <Cash v={p.total} />
          </b>
        </span>
      </p>
      <div className="rc-plot">
        <div className="rc-y" aria-hidden="true">
          {ticks.map((t) => (
            <span key={t} style={{ top: `${y(t)}%` }}>
              {tickWord(t)}
            </span>
          ))}
        </div>
        <div
          className="rc-area lp-area"
          role="img"
          aria-label={label}
          onPointerMove={move}
          onPointerDown={move}
          onPointerLeave={(e) => e.pointerType === "mouse" && setOver(null)}
        >
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {ticks.map((t) => (
              <line key={t} className={t === 0 ? "is-zero" : undefined} x1="0" x2="100" y1={y(t)} y2={y(t)} />
            ))}
            {gaps.map((g) => (
              <polygon
                key={`${g.at[0]![0]}-${g.at[1]![0]}`}
                className={g.gain ? "is-gain" : undefined}
                points={[...g.at.map(([px, s]) => [px, s]), ...[...g.at].reverse().map(([px, , t]) => [px, t])]
                  .map(([px, v]) => `${px!.toFixed(2)},${y(v!).toFixed(2)}`)
                  .join(" ")}
              />
            ))}
            {stretches(points.map((q) => ({ total: q.sold }))).map((r) => (
              <polyline
                key={r[0]}
                className="lp-sold"
                points={ends(r)
                  .map((i) => xy(i, points[i]!.sold!))
                  .join(" ")}
              />
            ))}
            {runs.map((r) => (
              <polyline
                key={r[0]}
                className="lp-total"
                points={ends(r)
                  .map((i) => xy(i, points[i]!.total!))
                  .join(" ")}
              />
            ))}
          </svg>
          <i className="rc-cursor" style={{ left: `${x(at)}%` }} />
          {p.total !== null && <i className="rc-dot lp-dot" style={{ left: `${x(at)}%`, top: `${y(p.total)}%` }} />}
        </div>
      </div>
      <div className="rc-x" aria-hidden="true">
        {kept.map((i) => (
          <span key={i} style={{ left: `${x(i)}%` }} className={x(i) < 4 ? "is-first" : x(i) > 95 ? "is-last" : undefined}>
            {shortDay(points[i]!.session)}
          </span>
        ))}
      </div>
      <Legend
        items={[
          ["lp-key-total", "total, sold and open"],
          ["lp-key-sold", "lots sold alone"],
          ...(gaps.some((g) => !g.gain) ? [["lp-key-loss", "open lots, down"] as [string, string]] : []),
          ...(gaps.some((g) => g.gain) ? [["lp-key-gain", "open lots, up"] as [string, string]] : []),
        ]}
      />
    </div>
  );
}

export const pathLabel = (who: string, b: LadderBook) =>
  `${who}: total, sold and open, against lots sold alone, by session; ${b.total === null ? "no total now" : `${fmtUsd(b.total)} now`}`;

/** From the gross of the lots sold to the total, each cost on its own line; both halves add up. */
export function bridge({ sold, open, total }: Pick<LadderBook, "sold" | "open" | "total">): [Row[], Row[]] {
  const part = open.unmarked > 0;
  return [
    [
      { label: "Gross on lots sold", value: <Cash v={sold.gross} /> },
      { label: "Fees", value: <Cash v={sold.fees} /> },
      { label: "Settlement fees", value: <Cash v={sold.settlement} /> },
      { label: "Slippage", value: <Cash v={sold.slippage} /> },
      { label: "Net of lots sold", value: <Cash v={sold.net} />, total: true },
    ],
    [
      { label: "Open lots at the bid", value: <Cash v={part ? null : open.mark} /> },
      { label: "Buying and selling them, estimated", value: <Cash v={part ? null : open.fees} /> },
      { label: "Total, sold and open", value: <Cash v={total} />, total: true },
    ],
  ];
}

export function NoPrice({ b }: { b: Pick<LadderBook, "open"> }) {
  const n = b.open.unmarked;
  return n === 0 ? null : (
    <WarnChip label={`${plural(n, "open lot")} n/r`} title="No price">
      <p>
        {plural(n, "open lot")}, cost {fmtUsdPlain(-b.open.unmarked_cost)}, {n === 1 ? "has" : "have"} no bid on record, so the total is
        n/r.
      </p>
    </WarnChip>
  );
}

export const TOTAL_HELP: Array<[string, ReactNode]> = [
  [
    "Total, sold and open",
    "What the sold lots made plus what the open lots would make sold at the bid now, all after fees. It is the history tab's own total.",
  ],
  [
    "The chart",
    "The solid line is that total at each session's last price, up to 8 PM. The dashed line is the lots sold alone. The shading between them is the open lots. Move along it to read a session.",
  ],
  ["Counting from a later day", "Only lots sold from that day on count, and every lot open now, whenever it was bought."],
];

/* ---------------------------------------------------------------- paper: every arm */

/** The arm the page reads: the one picked, else live's twin, else the first. */
export function pathArm(t: LadderPerformance, picked: string | null): LadderPerformanceArm | null {
  const at = (name: string | null) => t.arms.find((a) => a.arm === name);
  return at(picked) ?? at(t.twin_arm) ?? t.arms[0] ?? null;
}

/** Why an arm has no place, after its lots. */
export const apartWords = (a: LadderPerformanceArm): string =>
  a.apart === "late"
    ? `from ${shortDay(a.since!)}`
    : a.apart === "off"
      ? "switched off"
      : a.apart === "not_begun"
        ? "no lot yet"
        : a.apart === "no_price"
          ? "no price, not ranked"
          : "not ranked";

/** Live's twin, then the arms with a place in order, then the rest. */
export function listed(arms: readonly LadderPerformanceArm[]): {
  twin: LadderPerformanceArm[];
  placed: LadderPerformanceArm[];
  rest: LadderPerformanceArm[];
} {
  const all = byArmOrder(arms);
  return {
    twin: all.filter((a) => a.apart === "twin"),
    placed: all.filter((a) => a.rank !== null).sort((a, b) => a.rank! - b.rank!),
    rest: all.filter((a) => a.rank === null && a.apart !== "twin"),
  };
}

function ArmRow({ a, on, last, onArm }: { a: LadderPerformanceArm; on: boolean; last: boolean; onArm: (arm: string) => void }) {
  return (
    <li className={`${on ? "is-on" : ""} ${last ? "is-last-apart" : ""}`}>
      <span className="ey-n muted">{a.rank}</span>
      <span>
        <button type="button" aria-pressed={on} onClick={() => onArm(a.arm)}>
          {armWords(a.arm)}
        </button>
        <small>
          {a.sold.lots} sold, {a.open.open} open{a.apart !== null && `, ${apartWords(a)}`}
        </small>
      </span>
      <span className="ey-n lp-net">
        <em>sold </em>
        <Cash v={a.sold.net} />
      </span>
      <b className="ey-n">
        <Cash v={a.total} />
      </b>
    </li>
  );
}

function Ahead({ t, placed }: { t: LadderPerformance; placed: LadderPerformanceArm[] }) {
  // Arms that tie share a place: the one named is the module's own, so it is never "level with" itself.
  const first = placed.find((a) => a.arm === t.lead?.arm) ?? placed[0];
  if (first === undefined)
    return (
      <div className="ey-none">
        <b>No arm can be ranked over these days</b>
        <p>An arm takes a place once it has run since the first day counted and every open lot has a price.</p>
      </div>
    );
  return (
    <Lead
      value={<Cash v={first.total} />}
      unit={`${armWords(first.arm)}: ${t.lead === null ? "the only arm over all these days" : "the highest total"}`}
    >
      {t.lead !== null &&
        (t.lead.ahead === 0
          ? `Level with “${armWords(t.lead.next)}”.`
          : `${fmtUsdPlain(t.lead.ahead)} ahead of “${armWords(t.lead.next)}”. That does not show it is the better rule.`)}
    </Lead>
  );
}

function EveryArm({
  t,
  arm,
  onArm,
  onSince,
}: {
  t: LadderPerformance;
  arm: string | null;
  onArm: (arm: string) => void;
  onSince: (since: string | null) => void;
}) {
  const breaks = useBreaks(t);
  const { twin, placed, rest } = listed(t.arms);
  const a = pathArm(t, arm);
  const moved = placed.filter((x) => x.rank !== x.rank_sold).length;
  const late = rest.filter((x) => x.apart === "late").length;
  const row = (x: LadderPerformanceArm, last = false) => <ArmRow key={x.arm} a={x} on={x.arm === a?.arm} last={last} onArm={onArm} />;
  return (
    <Card
      title="Every arm, sold and open"
      collapseKey="ladder-performance-arms"
      className="lv-12 pf-cq"
      help={help("Every arm, sold and open", [
        ["The order", "By total, sold and open, among the arms that ran every day counted. Press an arm to read its path."],
        ...TOTAL_HELP,
      ])}
      warnings={
        <>
          <WarnChip label="too little to tell" title="No arm is shown to be better">
            <p>
              {plural(t.sessions, "session")} of one market, and arms that mostly buy the same fills. The order can change with one lot.
            </p>
          </WarnChip>
          {moved > 0 && (
            <WarnChip
              tone="plain"
              label={`${plural(moved, "arm")} change${moved === 1 ? "s" : ""} places`}
              title="Lots sold alone would mislead"
            >
              <p>
                Ranked by lots sold alone, the order differs. Nothing is stopped out, so a losing lot stays open and lots sold alone only
                climb.
              </p>
            </WarnChip>
          )}
          {late > 0 && (
            <WarnChip tone="plain" label={`${late} joined later`} title="Not the same days">
              <p>
                {late === 1 ? "One arm" : `${late} arms`} started after {shortDay(t.since)}, so {late === 1 ? "it has" : "they have"} no
                place. Count from a later day to rank {late === 1 ? "it" : "them"}.
              </p>
            </WarnChip>
          )}
          <WarnChip tone="plain" label="arms never added" title="Arms share fills">
            <p>Two arms often buy and sell the same shares at the same price, so no figure here sums arms.</p>
          </WarnChip>
          {a !== null && <NoPrice b={a} />}
          {a !== null && <UnpricedChip n={a.unpriced} whose={armWords(a.arm)} />}
          {breaks.chip}
        </>
      }
    >
      {breaks.body}
      <Since w={t} onSince={onSince} />
      <Ahead t={t} placed={placed} />
      <div className="lp-two">
        <div>
          <div className="ly-arms-cols lp-arms-cols" aria-hidden="true">
            <span />
            <span>Arm</span>
            <span>Sold only, net</span>
            <span>Total, sold and open</span>
          </div>
          <ul className="ey-rows ly-arms lp-arms">
            {twin.map((x) => row(x, true))}
            {placed.map((x) => row(x))}
            {rest.map((x) => row(x))}
          </ul>
        </div>
        {a !== null && (
          <div className="lp-picked">
            <p className="lp-name">
              <b>{armWords(a.arm)}</b>
              <strong className="ey-n">
                <Cash v={a.total} />
              </strong>
              <small>total, sold and open</small>
            </p>
            {a.since === null ? (
              <div className="ey-none">
                <b>No lot yet</b>
                <p>Its path starts with the first lot it buys.</p>
              </div>
            ) : (
              <PathChart points={a.points} label={pathLabel(armWords(a.arm), a)} />
            )}
            <div className="lp-bridge">
              {bridge(a).map((rows) => (
                <Rows key={rows[0]!.label} rows={rows} />
              ))}
            </div>
          </div>
        )}
      </div>
      <Foot>
        <More to="/ladder/history">Every lot sold</More>
        <More to="/ladder/arms">How the arms differ</More>
        <More to="/ladder/changes">Rule changes</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- falls and money */

export const FALL_HELP: Array<[string, ReactNode]> = [
  [
    "Deepest fall",
    "The furthest the total dropped below the best it had reached before. It counts the open lots, so it is what holding on through it took.",
  ],
  [
    "When it is read",
    "At each session's last price, up to 8 PM, and at the newest price now. A dip inside a session and back is not seen, so the real low was deeper.",
  ],
];
export const TIED_HELP: Array<[string, ReactNode]> = [
  ["Money tied up", "What the lots open at each close cost. A lot bought and sold inside one session is not counted."],
  [`Over ${LADDER_HOSPITAL_DAYS} days`, "The mark of the group whose rule this is. Nothing acts on it."],
];

export const CLOSES = (
  <WarnChip label="session closes and now" title="The real low was deeper">
    <p>The fall is read at each session&apos;s last price and at the newest one. A dip inside a session and back is not seen.</p>
  </WarnChip>
);

const AT_CLOSES = (
  <WarnChip tone="plain" label="money at closes" title="What the open lots cost">
    <p>What the lots held at each close cost. A lot bought and sold inside one session is not counted.</p>
  </WarnChip>
);

/** Every reading of any arm, in order, so each fall is drawn over the same days. Pure. */
export function readings(books: ReadonlyArray<Pick<LadderBook, "points">>): string[] {
  return [...new Set(books.flatMap((b) => b.points.map(keyOf)))].sort();
}
/** A session's close sorts before the reading now of the same day. */
const keyOf = (p: Pick<LadderPathPoint, "session" | "now">) => `${p.session}${p.now ? "~" : ""}`;

export function FallLine({ b, axis, lowest, tall = false }: { b: LadderBook; axis: string[]; lowest: number; tall?: boolean }) {
  const x = (p: LadderPathPoint) => (axis.length < 2 ? 50 : (axis.indexOf(keyOf(p)) / (axis.length - 1)) * 100);
  const y = (v: number) => (lowest === 0 ? 0 : (v / lowest) * 96);
  const f = b.fall;
  const said =
    f === null
      ? "no price to read a fall from"
      : f.deepest === 0
        ? "never below its best at a close"
        : `deepest ${fmtUsd(f.deepest)}, ${dayWords(f)}`;
  return (
    <span className={`lp-fall ${tall ? "is-tall" : ""}`} role="img" aria-label={`below its best total at each close and now: ${said}`}>
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        {stretches(b.points).map((r) => {
          const at = ends(r).map((i) => `${x(b.points[i]!).toFixed(2)},${y(b.points[i]!.below!).toFixed(2)}`);
          return (
            <g key={r[0]}>
              <polygon points={`${x(b.points[r[0]!]!).toFixed(2)},0 ${at.join(" ")} ${x(b.points[r.at(-1)!]!).toFixed(2)},0`} />
              <polyline points={at.join(" ")} />
            </g>
          );
        })}
      </svg>
    </span>
  );
}

export const dayWords = (f: LadderFall) => (f.now ? "now" : f.session === null ? "" : shortDay(f.session));
const onDay = (f: Pick<LadderFall, "session" | "now">) => (f.now ? "now" : `on the ${shortDay(f.session!)} close`);
const below = (f: LadderFall | null) => (f === null || f.below_now === null ? NR : f.below_now === 0 ? "none" : <Cash v={f.below_now} />);
const ageWords = (b: LadderBook) =>
  b.open.oldest_days === null ? "none open" : b.open.oldest_days === 0 ? "today" : plural(b.open.oldest_days, "day");
const oldWords = (b: LadderBook) => (b.open.open === 0 ? "none open" : `${b.open.bands[3]} of ${b.open.open}`);
const limitWords = (b: LadderBook) =>
  b.room === null
    ? "switched off"
    : b.room.dollars === null
      ? `${plural(b.room.lots, "lot")} at most`
      : `${dollars(b.room.dollars)} ceiling`;

function TookRow({ a, axis, lowest, last }: { a: LadderPerformanceArm; axis: string[]; lowest: number; last: boolean }) {
  const f = a.fall;
  return (
    <li className={last ? "is-last-apart" : undefined}>
      <span>
        <b>{armWords(a.arm)}</b>
        <small>
          {a.since === null ? "no lot yet" : a.apart === "late" ? `from ${shortDay(a.since)}, ${limitWords(a)}` : limitWords(a)}
        </small>
      </span>
      <FallLine b={a} axis={axis} lowest={lowest} />
      <span className="ey-n">
        <em>deepest fall</em>
        {f === null ? NR : f.deepest === 0 ? "none" : <Cash v={f.deepest} />}
        {f !== null && f.deepest < 0 && <small>{dayWords(f)}</small>}
      </span>
      <span className="ey-n">
        <em>below its best now</em>
        {below(f)}
      </span>
      <span className="ey-n">
        <em>tied up, average</em>
        {a.since === null ? "none" : tied(a.tied_up.average)}
      </span>
      <span className="ey-n">
        <em>most tied up</em>
        {a.since === null ? "none" : tied(a.tied_up.most)}
      </span>
      <span className="ey-n">
        <em>oldest open</em>
        {ageWords(a)}
      </span>
      <span className="ey-n">
        <em>over {LADDER_HOSPITAL_DAYS} days</em>
        {oldWords(a)}
      </span>
    </li>
  );
}

function Took({ t }: { t: LadderPerformance }) {
  const { twin, placed, rest } = listed(t.arms);
  const others = [...placed, ...rest];
  const axis = readings(t.arms);
  // The scale every row shares, live's twin too.
  const lowest = Math.min(0, ...t.arms.map((a) => a.fall?.deepest ?? 0));
  const worst = t.deepest;
  const unpriced = Math.max(0, ...t.arms.map((a) => a.unpriced));
  return (
    <Card
      title="Deepest fall and money tied up"
      collapseKey="ladder-performance-falls"
      className="lv-12 pf-cq"
      help={help("Deepest fall and money tied up", [
        ...FALL_HELP,
        [
          "One scale",
          "Each arm's fall is drawn over the same days and the same dollars, so the shapes compare. Live's twin buys far smaller lots, so its own is small.",
        ],
        ...TIED_HELP,
      ])}
      warnings={
        <>
          {CLOSES}
          {AT_CLOSES}
          <UnpricedChip n={unpriced} />
        </>
      }
    >
      {worst === null ? (
        <div className="ey-none">
          <b>No arm has a fall to read yet{twin.length > 0 && ", live's twin aside"}</b>
          <p>An arm has one once it has bought a lot and its open lots have a price.</p>
        </div>
      ) : worst.deepest === 0 ? (
        <Lead value={fmtUsdPlain(0)} unit={`no arm stood below its best at a close${twin.length > 0 ? ", live's twin aside" : ""}`} />
      ) : (
        <Lead
          value={<Cash v={worst.deepest} />}
          unit={`the deepest fall, ${armWords(worst.arms[0]!)}${worst.arms.length > 1 ? ` and ${worst.arms.length - 1} more` : ""}`}
        >
          {onDay(worst)}, open lots counted{twin.length > 0 && "; live's twin aside"}
        </Lead>
      )}
      <div className="lp-took-cols" aria-hidden="true">
        <span>Arm</span>
        <span>Fall by session, one scale</span>
        <span>Deepest fall</span>
        <span>Below its best now</span>
        <span>Tied up, average</span>
        <span>Most</span>
        <span>Oldest open</span>
        <span>Over {LADDER_HOSPITAL_DAYS} days</span>
      </div>
      <ul className="ey-rows lp-took">
        {twin.map((a) => (
          <TookRow key={a.arm} a={a} axis={axis} lowest={lowest} last />
        ))}
        {others.map((a) => (
          <TookRow key={a.arm} a={a} axis={axis} lowest={lowest} last={false} />
        ))}
      </ul>
      <Legend items={[["lp-key-fall", "below the best total it had reached"]]} />
      <Foot>
        <More to="/ladder/history">Days to sell, in history</More>
        <More to="/ladder/positions">Open lots</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- live beside its twin */

export function PairCard({ res, absent, live }: { res: BridgedResult<LadderLivePerformance> | undefined; absent: boolean; live: boolean }) {
  const pair = res?.data?.beside ?? null;
  const follows = pair?.follows ?? null;
  const failed = !absent && res !== undefined && res.data === null;
  const foot = (
    <Foot>
      <More to="/ladder/costs?mode=live">Fills lot by lot, in costs</More>
      {live ? <More to="/ladder/performance?mode=paper">Paper view</More> : <More to="/ladder/performance?mode=live">Live view</More>}
    </Foot>
  );
  const frame = (body: ReactNode, chips?: ReactNode) => (
    <Card
      title="Live and its paper twin"
      collapseKey="ladder-performance-twin"
      className="lv-12 pf-cq"
      help={besideHelp(follows)}
      warnings={
        <>
          {chips}
          <WarnChip tone="plain" label="two books, never added" title="Real money and practice">
            <p>Live is real fills. The twin is paper, filled from one quote a minute. Nothing here adds the two.</p>
          </WarnChip>
        </>
      }
    >
      {body}
      {foot}
    </Card>
  );
  if (!absent && res === undefined) return frame(<CardWait />);
  if (failed)
    return frame(
      <div className="lp-failed">
        <WarnChip tone="bad" label="live could not be read" title="The ladder did not answer">
          <p>{res?.error ?? "It gave no reason."}</p>
        </WarnChip>
      </div>,
    );
  if (pair === null)
    return frame(
      <div className="ey-none">
        <b>Nothing to compare yet</b>
        <p>It starts once live has sent an order and its paper twin has run.</p>
      </div>,
    );
  const sides = [pair.live, pair.twin];
  const bare = (s: LadderPairSide) => s.open.unmarked > 0;
  const line = (label: string, of: (s: LadderPairSide) => ReactNode, cls?: string) => (
    <li className={cls}>
      <span>{label}</span>
      <b className="ey-n">{of(pair.live)}</b>
      <b className="ey-n">{of(pair.twin)}</b>
    </li>
  );
  const first = pair.from === pair.live.since ? "live" : "its twin";
  return frame(
    <div className="lp-pair">
      <div>
        <Lead
          value={<Cash v={pair.apart} />}
          unit={pair.apart === 0 ? "apart in total, live and its twin" : "live's total less its twin's"}
        >
          Both from {shortDay(pair.from)}, the day {first} started.
        </Lead>
        {leftOut("the twin's", pair.twin)}
        {leftOut("live's", pair.live)}
      </div>
      <div className="lr-beside">
        <div className="lr-beside-cols" aria-hidden="true">
          <span />
          <span>Live, real</span>
          <span>Paper twin</span>
        </div>
        <ul className="ey-rows">
          {line("Lots sold", (s) => s.sold.lots)}
          {line("Net of lots sold", (s) => (
            <Cash v={s.sold.net} />
          ))}
          {line("Open lots, after fees", (s) => (
            <Cash v={bare(s) ? null : s.open.net} />
          ))}
          {line(
            "Total, sold and open",
            (s) => (
              <Cash v={s.total} />
            ),
            "is-total",
          )}
          {line("Deepest fall", (s) => (s.fall === null ? NR : s.fall.deepest === 0 ? "none" : <Cash v={s.fall.deepest} />))}
        </ul>
      </div>
    </div>,
    <>
      {sides.some(bare) && (
        <WarnChip label="a lot n/r" title="No price">
          <p>An open lot has no bid on record, so its book&apos;s total is n/r.</p>
        </WarnChip>
      )}
      {!pair.follows && (
        <WarnChip label="sizes differ" title="Not live's lot size">
          <p>No paper arm follows live&apos;s sizes, so this one buys its own. Compare the lots, not the dollars.</p>
        </WarnChip>
      )}
    </>,
  );
}

/* ---------------------------------------------------------------- live */

/** The sold lots and the open ones in a sentence: "7 lots sold made +$61.38; 2 open lots take $2.46 off." */
function madeWords({ sold, open }: LadderBook): ReactNode {
  const made = (
    <>
      {plural(sold.lots, "lot")} sold made <Cash v={sold.net} />
    </>
  );
  if (open.open === 0) return <>{made}; no lot is open.</>;
  if (open.unmarked > 0 || open.net === null) return <>{made}; the open lots have no price.</>;
  const lots = `${plural(open.open, "open lot")} ${open.open === 1 ? (open.net < 0 ? "takes" : "adds") : open.net < 0 ? "take" : "add"}`;
  return (
    <>
      {made}; {lots} {fmtUsdPlain(Math.abs(open.net))}
      {open.net < 0 ? " off." : "."}
    </>
  );
}

function LiveMade({ t, onSince }: { t: LadderLivePerformance; onSince: (since: string | null) => void }) {
  const breaks = useBreaks(t);
  const b = t.book;
  const [sold, open] = bridge(b);
  return (
    <Card
      title="Live, sold and open"
      collapseKey="ladder-performance-live"
      className="lv-12 pf-cq"
      help={help("Live, sold and open", TOTAL_HELP)}
      warnings={
        <>
          <WarnChip label="too little to tell" title="A few sales are not an edge">
            <p>
              {plural(b.sold.lots, "sale")} in {plural(t.sessions, "session")}. Each sold because it reached its target. A lot that has not
              recovered has not been sold.
            </p>
          </WarnChip>
          <FeeChip a={b} />
          <NoPrice b={b} />
          <UnpricedChip n={b.unpriced} />
          {breaks.chip}
        </>
      }
    >
      {breaks.body}
      <Since w={t} onSince={onSince} more={t.first_buy === null ? ", no lot bought yet" : `, first buy ${shortDay(t.first_buy)}`} />
      <div className="lp-two is-live">
        <div>
          <Lead value={<Cash v={b.total} />} unit="total, sold and open">
            {madeWords(b)}
          </Lead>
          <Rows rows={[...sold, ...open]} />
        </div>
        <div className="lp-picked">
          {b.since === null ? (
            <div className="ey-none">
              <b>No live order yet</b>
              <p>The path starts with live&apos;s first order.</p>
            </div>
          ) : (
            <PathChart points={b.points} label={pathLabel("Live, real money", b)} />
          )}
        </div>
      </div>
      <Foot>
        <More to="/ladder/history?mode=live">Every lot sold</More>
        <More to="/ladder/positions?mode=live">Open lots</More>
        <More to="/ladder/changes">Rule changes</More>
      </Foot>
    </Card>
  );
}

function LiveFall({ b }: { b: LadderBook }) {
  const f = b.fall;
  const axis = readings([b]);
  const now = f?.below_now ?? null;
  return (
    <Card
      title="Deepest fall"
      collapseKey="ladder-performance-live-fall"
      className="fl-w6 pf-cq"
      help={help("Deepest fall", FALL_HELP)}
      warnings={
        <>
          {CLOSES}
          <UnpricedChip n={b.unpriced} />
        </>
      }
    >
      {f === null ? (
        <div className="ey-none">
          <b>No fall to read</b>
          <p>No close has a price for every open lot.</p>
        </div>
      ) : (
        <>
          <Lead
            value={f.deepest === 0 ? fmtUsdPlain(0) : <Cash v={f.deepest} />}
            unit={f.deepest === 0 ? "never below its best at a close" : onDay(f)}
          >
            {now === null
              ? "No total now: an open lot has no price."
              : now === 0
                ? "At its best now, open lots counted."
                : `${fmtUsdPlain(-now)} below its best now, open lots counted.`}
          </Lead>
          <FallLine b={b} axis={axis} lowest={f.deepest} tall />
          <div className="ey-x ey-n" aria-hidden="true">
            <span>{shortDay(b.points[0]!.session)}</span>
            {b.points.length > 1 && <span>{shortDay(b.points.at(-1)!.session)}</span>}
          </div>
          <Legend items={[["lp-key-fall", "below the best total it had reached"]]} />
        </>
      )}
      <Foot>
        <More to="/ladder/history?mode=live">History</More>
      </Foot>
    </Card>
  );
}

function LiveTied({ b }: { b: LadderBook }) {
  const { tied_up: m, room } = b;
  const full = room !== null && room.open >= room.lots;
  const cap = room?.dollars ?? null;
  return (
    <Card
      title="Money tied up"
      collapseKey="ladder-performance-live-tied"
      className="fl-w6 pf-cq"
      help={help("Money tied up", TIED_HELP)}
      warnings={
        <>
          {full && (
            <WarnChip label="at its cap" title="Every lot place is held">
              <p>No new buy rests until a lot sells.</p>
            </WarnChip>
          )}
          {AT_CLOSES}
        </>
      }
    >
      <Lead value={fmtUsdPlain(m.now)} unit={b.open.open === 0 ? "now: no lot is open" : `in ${plural(b.open.open, "open lot")} now`}>
        {cap !== null && `Of a ${dollars(cap)} ceiling.`}
      </Lead>
      {cap !== null && (
        <>
          <div className="lr-meter">
            <Meter label="Dollar ceiling" used={m.now} of={cap} words={`${fmtUsdPlain(m.now)} of ${dollars(cap)}`} />
          </div>
          <div className="ey-x ey-n" aria-hidden="true">
            <span>$0</span>
            <span>{dollars(cap)}</span>
          </div>
        </>
      )}
      <Rows
        rows={[
          { label: "Average at a close", value: m.average === null ? NR : fmtUsdPlain(m.average) },
          { label: "Most at a close", value: m.most === null ? NR : fmtUsdPlain(m.most) },
          { label: "Oldest open lot", value: ageWords(b) },
          { label: `Open over ${LADDER_HOSPITAL_DAYS} days`, value: oldWords(b) },
        ]}
      />
      <Foot>
        <More to="/ladder/history?mode=live">Days to sell, in history</More>
        <More to="/ladder/positions?mode=live">Open lots</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- the tab */

export function LadderPaperPerformance({
  res,
  live,
  liveAbsent,
  arm,
  onArm,
  onSince,
}: {
  res: BridgedResult<LadderPerformance> | undefined;
  live: BridgedResult<LadderLivePerformance> | undefined;
  liveAbsent: boolean;
  arm: string | null;
  onArm: (arm: string) => void;
  onSince: (since: string | null) => void;
}) {
  if (res === undefined) return <CardWait shape="page" />;
  if (!res.ok || res.data === null) return <Unread error={res.error} what="performance" />;
  const t = res.data;
  return (
    <Layout>
      <Section concept="edge" tag={null} question="Which arm is ahead, with everything counted?">
        <EveryArm t={t} arm={arm} onArm={onArm} onSince={onSince} />
      </Section>
      <Section concept="risk" tag={null} question="How deep did each one fall, and what did it take?">
        <Took t={t} />
      </Section>
      <Section concept="live" tag={null} question="Is live doing what its paper twin did?">
        <PairCard res={live} absent={liveAbsent} live={false} />
      </Section>
    </Layout>
  );
}

export function LadderLivePerformanceView({
  res,
  absent,
  onSince,
}: {
  res: BridgedResult<LadderLivePerformance> | undefined;
  absent: boolean;
  onSince: (since: string | null) => void;
}) {
  if (absent)
    return (
      <Layout>
        <div className="ey-none">
          <b>Live has not run on this machine</b>
          <p>Its record starts the first time the live loop runs.</p>
        </div>
      </Layout>
    );
  if (res === undefined) return <CardWait shape="page" />;
  if (!res.ok || res.data === null) return <Unread error={res.error} what="live's performance" />;
  const t = res.data;
  return (
    <Layout>
      <Section concept="edge" tag={null} question="What has live made, and how did it get there?">
        <LiveMade t={t} onSince={onSince} />
      </Section>
      <Section concept="risk" tag={null} question="How deep did it fall, and what did it take?">
        <LiveFall b={t.book} />
        <LiveTied b={t.book} />
      </Section>
      <Section concept="live" tag={null} question="Is it doing what its paper twin did?">
        <PairCard res={res} absent={false} live />
      </Section>
    </Layout>
  );
}

export function LadderPerformanceTab({ mode, arm, onArm }: { mode: TradingMode; arm: string | null; onArm: (arm: string) => void }) {
  const login = useLadderLogin();
  // The day counted from is one account's: another starts from its own first buy.
  return mode === "live" ? <LiveTab key={login ?? "main"} /> : <PaperTab arm={arm} onArm={onArm} />;
}

export const useLiveAbsent = () => useLadderLive().data?.ledger === "absent";

function PaperTab({ arm, onArm }: { arm: string | null; onArm: (arm: string) => void }) {
  const [since, setSince] = useState<string | null>(null);
  return (
    <LadderPaperPerformance
      res={useLadderPerformance(since).data}
      live={useLadderLivePerformance(null).data}
      liveAbsent={useLiveAbsent()}
      arm={arm}
      onArm={onArm}
      onSince={setSince}
    />
  );
}

function LiveTab() {
  const [since, setSince] = useState<string | null>(null);
  return <LadderLivePerformanceView res={useLadderLivePerformance(since).data} absent={useLiveAbsent()} onSince={setSince} />;
}
