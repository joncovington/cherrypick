import { meicArmHref } from "./MeicArmPage";
import { Link, Navigate, useLocation, useSearchParams } from "react-router-dom";
import type { ModulePerformanceGroup, ModulePerformanceResult, TradingMode } from "@console/shared";
import { armParamTarget } from "../../components/armpage/ModuleArmPage";
import { useAttempts, type ArmRailEntry, type AttemptsScope } from "../../components/Attempts";
import { ARM_COLORS, OUTCOME_LABEL_OF } from "../../components/chart/tokens";
import { fmtCash, plural } from "../../lib/format";
import { armNetAndSessions } from "../../components/performance/ArmStrip";
import { useModulePerformance } from "../../lib/api";
import { dayMonth } from "../../components/performance/SessionCalendar";
import { controlScaleOf } from "../Backtest/StudyCards";
import { useMeicForest, type ForestArm } from "./MeicForestCard";
import type { MeicScope } from "./MeicTables";

/**
 * MEIC's arms board: a full-width tile with every arm's book drawn together (it opens the forest tab),
 * then one tile per arm. A tile is the arm's realised net this session, its payoff at expiry in small,
 * what it entered, stopped and holds, its last ten sessions with a close as a strip with its record
 * since the window opens under it, and its entry checks: fills of attempts and the refusal that turned
 * most of them away, as counts. A tile opens the arm's page; an old `?arm=` link goes there too.
 *
 * Three reads other tabs already make: the forest (`/api/meic/forest`) and the attempts
 * (`/api/meic/attempts`), both under the page's own scope, and the performance read
 * (`/api/performance/meic`), which takes the mode only: the suite's evidence window, every symbol, so
 * the record says "since" its start rather than the header's era. Payoff is at expiry, never a mark.
 * After the close no book is open, so the tiles draw the day's book as entered, the forest card's rule.
 *
 * MEIC's control is a sampling arm (#829): it enters on most checks, hundreds of condors a session.
 * While it trades on another scale (`controlScaleOf`, the Backtest tiles' rule) its tile is dashed and
 * says so, it sorts after the arms, and the large tile leaves it out of both the drawing and the net.
 */

export interface ArmTile {
  arm: string;
  colour: string;
  /** Realised today; null when the forest has no outcome for the arm. */
  realised: number | null;
  entered: number;
  stopped: number;
  open: number;
  prices: number[];
  pnl: number[];
  attempts: number | null;
  fills: number | null;
  /** The refusal that turned away the most checks: how many, of the arm's checks. */
  refusal: { reason: string; count: number; of: number } | null;
  /** The arm's record since the window opens; null with no close in it (or no record read). */
  record: ArmRecord | null;
  /** True for control while it trades on another scale. */
  otherScale: boolean;
}

function dominantRefusal(r: ArmRailEntry | undefined): ArmTile["refusal"] {
  if (r === undefined || r.attempts === 0) return null;
  const top = Object.entries(r.refusals).sort((a, b) => b[1] - a[1])[0];
  if (top === undefined || top[1] === 0) return null;
  return { reason: OUTCOME_LABEL_OF[top[0]] ?? top[0].replace(/_/g, " "), count: top[1], of: r.attempts };
}

/** Sessions on an arm's strip. */
const STRIP = 10;

export interface ArmRecord {
  /** The reading's closed net and its sessions with a close, as the arm page's strip reads them. */
  net: number | null;
  sessions: number;
  /** Its last sessions with a close, oldest first, ending at the page's session when one is picked. */
  last: Array<[string, number]>;
}

/** An arm's record from the performance read; null when it closed nothing in the window by the page's session. */
export function armRecord(g: ModulePerformanceGroup | undefined, until: string | null): ArmRecord | null {
  if (g === undefined) return null;
  const upTo = until === null ? g.sessionNets : g.sessionNets.filter(([d]) => d <= until);
  if (upTo.length === 0) return null;
  // A past session cuts the record there too: its net is the closes up to it, its sessions those closes.
  const whole = upTo.length === g.sessionNets.length;
  const record = whole ? armNetAndSessions(g) : { net: upTo.reduce((n, [, v]) => n + v, 0), sessions: upTo.length };
  return { ...record, last: upTo.slice(-STRIP) };
}

/** The performance read as the board takes it: the arms' records, or why there are none. */
export type ArmPerf =
  { status: "loading" | "failed" | "unsplit" } | { status: "ok"; groups: ModulePerformanceGroup[]; from: string | null };

/** The board's record state. In live it is "unsplit": the performance read groups every live close
 *  under one tag, not the arm that took it (#1805), so no tile can be given its own record. */
export function perfStatus(mode: TradingMode, q: { data?: ModulePerformanceResult; isError: boolean }): ArmPerf {
  if (mode === "live") return { status: "unsplit" };
  if (q.data === undefined) return { status: q.isError ? "failed" : "loading" };
  return q.data.ok ? { status: "ok", groups: q.data.groups, from: q.data.era.from } : { status: "failed" };
}

/**
 * One tile per arm the forest or the attempts name, in the forest's order for colour (the forest
 * card's own colours), ordered by realised net high to low; control on another scale goes last.
 */
export function armTiles(
  forest: ForestArm[],
  rail: ArmRailEntry[],
  perf: ArmPerf = { status: "loading" },
  /** The session the page reads, where the strips end; null for the latest. */
  until: string | null = null,
): ArmTile[] {
  const names = [...forest.map((a) => a.arm), ...rail.map((r) => r.arm).filter((a) => !forest.some((f) => f.arm === a))];
  const entered = Object.fromEntries(
    names.map((n) => [n, forest.find((f) => f.arm === n)?.outcome?.entered ?? rail.find((r) => r.arm === n)?.fills ?? null]),
  );
  const scaled = controlScaleOf(entered) !== null;
  const tiles = names.map((arm, i): ArmTile => {
    const f = forest.find((a) => a.arm === arm);
    const r = rail.find((x) => x.arm === arm);
    return {
      arm,
      colour: ARM_COLORS[i % ARM_COLORS.length]!,
      realised: f?.outcome?.realisedNet ?? null,
      entered: f?.outcome?.entered ?? r?.fills ?? 0,
      stopped: f?.outcome?.stopped ?? 0,
      open: f?.outcome?.open ?? 0,
      prices: f?.prices ?? [],
      pnl: f?.pnl ?? [],
      attempts: r?.attempts ?? null,
      fills: r?.fills ?? null,
      refusal: dominantRefusal(r),
      record:
        perf.status === "ok"
          ? armRecord(
              perf.groups.find((g) => g.tag === arm),
              until,
            )
          : null,
      otherScale: scaled && arm === "control",
    };
  });
  return tiles.sort((a, b) => {
    if (a.otherScale !== b.otherScale) return a.otherScale ? 1 : -1;
    return (b.realised ?? -Infinity) - (a.realised ?? -Infinity);
  });
}

/** Payoff lines on one small chart: a shared y scale, zero dashed, spot marked. */
function Payoff({
  lines,
  prices,
  spot,
  tall,
}: {
  lines: Array<{ arm: string; colour: string; pnl: number[]; dashed?: boolean }>;
  prices: number[];
  spot: number | null;
  tall?: boolean;
}) {
  const drawn = lines.filter((l) => l.pnl.length === prices.length && l.pnl.length > 1);
  if (drawn.length === 0 || prices.length < 2) return <div className="meic-arm-nochart muted">no book to draw</div>;
  const W = 200;
  const H = 48;
  const xMin = prices[0]!;
  const xMax = prices[prices.length - 1]!;
  const values = drawn.flatMap((l) => l.pnl);
  const top = Math.max(0, ...values);
  const bottom = Math.min(0, ...values);
  const span = top - bottom || 1;
  const x = (p: number) => ((p - xMin) / (xMax - xMin || 1)) * W;
  const y = (v: number) => 2 + ((top - v) / span) * (H - 4);
  return (
    <svg
      className={tall ? "meic-arm-payoff is-tall" : "meic-arm-payoff"}
      viewBox={`0 0 ${String(W)} ${String(H)}`}
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <line x1={0} x2={W} y1={y(0)} y2={y(0)} className="study-spark-zero" vectorEffect="non-scaling-stroke" />
      {spot !== null && spot >= xMin && spot <= xMax ? (
        <line x1={x(spot)} x2={x(spot)} y1={0} y2={H} className="meic-arm-spot" vectorEffect="non-scaling-stroke" />
      ) : null}
      {drawn.map((l) => (
        <polyline
          key={l.arm}
          points={l.pnl.map((v, i) => `${x(prices[i]!).toFixed(1)},${y(v).toFixed(1)}`).join(" ")}
          fill="none"
          stroke={l.colour}
          strokeWidth={1.75}
          strokeDasharray={l.dashed ? "4 3" : undefined}
          vectorEffect="non-scaling-stroke"
        />
      ))}
    </svg>
  );
}

function money(v: number | null): string {
  return v === null ? "—" : fmtCash(v);
}

function toneOf(v: number | null): string {
  return v === null ? "muted" : v < 0 ? "pnl-neg" : v > 0 ? "pnl-pos" : "";
}

/** The arm's last sessions with a close, a bar each above or below zero, scaled to the largest. */
function SessionStrip({ arm, r, from }: { arm: string; r: ArmRecord; from: string | null }) {
  const max = Math.max(...r.last.map(([, v]) => Math.abs(v)), 1);
  // A non-zero session keeps a sliver, so it does not read as a flat one.
  const pct = (v: number) => `${String(Math.max(1, Math.round((Math.abs(v) / max) * 100)))}%`;
  return (
    <span className="meic-arm-record">
      <span className="meic-arm-label">last {r.last.length} sessions with a close</span>
      <span
        className="meic-arm-strip"
        role="img"
        aria-label={`${arm}, last ${String(r.last.length)} sessions with a close: ${r.last.map(([d, v]) => `${dayMonth(d)} ${fmtCash(v)}`).join(", ")}`}
      >
        {r.last.map(([d, v]) => (
          <span key={d} className="meic-arm-day">
            <span className="meic-arm-up">{v > 0 && <span style={{ height: pct(v) }} />}</span>
            <span className="meic-arm-down">{v < 0 && <span style={{ height: pct(v) }} />}</span>
          </span>
        ))}
      </span>
      <span className="meic-arm-record-foot">
        <span>{dayMonth(r.last[0]![0])}</span>
        <span>
          {from === null ? "all time" : `since ${dayMonth(from)}`} <span className={toneOf(r.net)}>{money(r.net)}</span> over{" "}
          {plural(r.sessions, "session")}
        </span>
        <span>{dayMonth(r.last.at(-1)![0])}</span>
      </span>
    </span>
  );
}

/** What a tile says in place of its record while the board has none to give. */
const NO_RECORD = {
  loading: "reading its record…",
  failed: "its record could not be read",
  unsplit: "live closes are not split by arm here",
} as const;

function RecordLine({ t, perf }: { t: ArmTile; perf: ArmPerf }) {
  const say = (words: string) => <span className="meic-arm-label">{words}</span>;
  if (perf.status !== "ok") return say(NO_RECORD[perf.status]);
  if (t.record === null) return say(`no close ${perf.from === null ? "on record" : `since ${dayMonth(perf.from)}`}`);
  return <SessionStrip arm={t.arm} r={t.record} from={perf.from} />;
}

export function ArmTileView({ t, spot, to, perf }: { t: ArmTile; spot: number | null; to: string; perf: ArmPerf }) {
  const refusal = t.otherScale ? null : t.refusal;
  const cls = ["study-tile", "meic-arm-tile", t.realised !== null && t.realised < 0 ? "is-neg" : "", t.otherScale ? "is-other-scale" : ""]
    .filter(Boolean)
    .join(" ");
  return (
    <Link to={to} className={cls} aria-label={`${t.arm}: this session ${money(t.realised)}`}>
      <span className="meic-arm-top">
        <span className="meic-arm-name">{t.arm}</span>
        <span className="meic-arm-session">
          <span className="meic-arm-label">this session </span>
          <span className={`meic-arm-net ${toneOf(t.realised)}`}>{money(t.realised)}</span>
        </span>
      </span>
      <Payoff lines={[{ arm: t.arm, colour: t.colour, pnl: t.pnl, dashed: t.otherScale }]} prices={t.prices} spot={spot} />
      <span className="meic-arm-counts">
        {t.otherScale
          ? `sampling arm · entered ${t.entered} · another scale`
          : `entered ${t.entered} · stopped ${t.stopped} · open ${t.open}`}
      </span>
      <RecordLine t={t} perf={perf} />
      <span className="meic-arm-checks">
        <span className="meic-arm-checks-line">
          <span>{t.attempts === null ? "no checks recorded" : `${t.fills ?? 0} filled of ${t.attempts} checks`}</span>
          <span>
            {t.otherScale ? "not ranked" : refusal === null ? "" : `${refusal.count} of ${refusal.of} refused: ${refusal.reason}`}
          </span>
        </span>
        <span className="meic-arm-bar" aria-hidden="true">
          <span style={{ width: `${refusal === null ? 0 : ((refusal.count / refusal.of) * 100).toFixed(1)}%` }} />
        </span>
      </span>
    </Link>
  );
}

/** The arms tab: an old `?arm=` link goes to that arm's page before the board reads anything. */
export function MeicArmCards(props: { mode: TradingMode; scope: MeicScope; attemptsScope: AttemptsScope }) {
  const [params] = useSearchParams();
  const target = armParamTarget(params, meicArmHref);
  return target !== null ? <Navigate to={target} replace /> : <ArmBoard {...props} />;
}

/** The board: the whole book large, then a tile per arm; a tile opens the arm's page. */
function ArmBoard({ mode, scope, attemptsScope }: { mode: TradingMode; scope: MeicScope; attemptsScope: AttemptsScope }) {
  const { search } = useLocation();
  const forest = useMeicForest(mode, scope, null);
  const attempts = useAttempts("meic", mode, scope.day, attemptsScope);
  const perf = perfStatus(mode, useModulePerformance("meic", "current", mode, mode !== "live"));
  const live = (forest.data?.arms.length ?? 0) > 0;
  const forestArms = live ? (forest.data?.arms ?? []) : (forest.data?.asEntered ?? []);
  const tiles = armTiles(forestArms, attempts.data?.arms ?? [], perf, scope.day);
  const spot = forest.data?.lastSpot ?? null;
  if (forest.isLoading || attempts.isLoading) {
    return (
      <div className="study-tiles">
        <div className="study-tile study-hero study-tile-skeleton" />
        <div className="study-tile study-tile-skeleton" />
        <div className="study-tile study-tile-skeleton" />
      </div>
    );
  }
  if (tiles.length === 0) return <p className="muted">No MEIC arm entered or checked an entry on this session.</p>;
  const book = tiles.filter((t) => !t.otherScale);
  const prices = book.find((t) => t.prices.length > 1)?.prices ?? [];
  const realised = book.reduce<number | null>((s, t) => (t.realised === null ? s : (s ?? 0) + t.realised), null);
  const left = tiles.find((t) => t.otherScale);
  return (
    <div className="study-tiles meic-arm-tiles">
      <Link to="/meic/forest" className="study-tile study-hero meic-arm-hero">
        <span className="meic-arm-top">
          <span className="meic-arm-name">Every arm's book</span>
          <span className="meic-arm-session">
            <span className="meic-arm-label">this session </span>
            <span className={`meic-arm-net ${toneOf(realised)}`}>{money(realised)}</span>
          </span>
        </span>
        <span className="meic-arm-counts">
          this session{forest.data?.tradeDate ? `, ${dayMonth(forest.data.tradeDate)}` : ""} · {book.reduce((n, t) => n + t.entered, 0)}{" "}
          condors over {book.length} arm{book.length === 1 ? "" : "s"} · {book.reduce((n, t) => n + t.open, 0)} open ·{" "}
          {book.reduce((n, t) => n + t.stopped, 0)} stopped · realised
          {left ? `, ${left.arm} left out (another scale)` : ""} · payoff at {live ? "expiry" : "expiry, the day's book as entered"}
        </span>
        <Payoff lines={book.map((t) => ({ arm: t.arm, colour: t.colour, pnl: t.pnl }))} prices={prices} spot={spot} tall />
        <span className="meic-arm-legend">
          {book.map((t) => (
            <span key={t.arm}>
              <span className="meic-arm-swatch" style={{ background: t.colour }} />
              {t.arm}
            </span>
          ))}
          <span className="muted">opens the forest</span>
        </span>
      </Link>
      {tiles.map((t) => (
        <ArmTileView key={t.arm} t={t} spot={spot} to={`${meicArmHref(t.arm)}${search}`} perf={perf} />
      ))}
    </div>
  );
}
