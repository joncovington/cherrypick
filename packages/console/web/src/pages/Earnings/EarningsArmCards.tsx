import { Link } from "react-router-dom";
import { earningsSetApartGroup, type ModulePerformanceGroup } from "@console/shared";
import { armHref } from "../../components/armpage/ModuleArmPage";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { beforeUnscored } from "../../components/performance/unscored";
import { useModulePerformance } from "../../lib/api";
import { fmtCash, fmtMoney, plural } from "../../lib/format";

/** An arm's name on its card: the strategy for a `strat_test:` book; the experiment for an advised twin,
 *  with the strategy it twins (`advised:<experiment>:<strategy>`). */
export function armTitle(tag: string): { name: string; twinOf: string | null } {
  if (tag.startsWith("strat_test:")) return { name: tag.slice("strat_test:".length), twinOf: null };
  if (earningsSetApartGroup(tag) !== null) {
    const parts = tag.split(":");
    return { name: parts.slice(1, -1).join(":") || tag, twinOf: parts.length > 2 ? parts.at(-1)! : null };
  }
  return { name: tag, twinOf: null };
}

const num = (g: ModulePerformanceGroup, k: string) => (typeof g.reading[k] === "number" ? (g.reading[k] as number) : null);
const tone = (v: number | null) => (v === null || v === 0 ? "" : v > 0 ? "pnl-pos" : "pnl-neg");

/** The arm's running net as a sparkline, stopped before a session with no recorded net (#1848). */
function Sparkline({ g }: { g: ModulePerformanceGroup }) {
  const series = beforeUnscored(g.sessionNets, g.firstUnscored);
  if (series.length < 2) return null;
  let run = 0;
  const ys = series.map(([, v]) => (run += v));
  const lo = Math.min(0, ...ys);
  const hi = Math.max(0, ...ys);
  const W = 220;
  const H = 44;
  const y = (v: number) => (hi === lo ? H / 2 : 2 + ((hi - v) / (hi - lo)) * (H - 4));
  const x = (i: number) => 2 + (i / (ys.length - 1)) * (W - 4);
  const end = ys.at(-1)!;
  return (
    <svg
      className="ea-spark"
      viewBox={`0 0 ${W} ${H}`}
      preserveAspectRatio="none"
      role="img"
      aria-label={`${g.tag} running net over ${plural(series.length, "session")} with a close, ending ${fmtMoney(end)}`}
    >
      <line x1={0} x2={W} y1={y(0)} y2={y(0)} stroke="var(--border-strong)" strokeDasharray="2 3" />
      <polyline
        fill="none"
        stroke={end >= 0 ? "var(--pos)" : "var(--neg)"}
        strokeWidth={1.6}
        points={ys.map((v, i) => `${x(i)},${y(v)}`).join(" ")}
      />
    </svg>
  );
}

/** One arm's card: name and standing, net and trades, its running net, per trade, won and deepest fall. */
export function ArmCard({ g }: { g: ModulePerformanceGroup }) {
  const { name, twinOf } = armTitle(g.tag);
  const net = num(g, "net_pnl");
  const trades = num(g, "sample");
  const sessions = num(g, "sessions") ?? g.sessionNets.length;
  const won = num(g, "win_rate");
  const per = net !== null && trades !== null && trades > 0 ? net / trades : null;
  const fall = g.underwater?.max ?? null;
  const standing = g.standing;
  const chip =
    twinOf !== null
      ? { text: "advised twin", cls: "ea-chip-twin" }
      : standing === undefined || standing.kind === "trading"
        ? { text: "trading", cls: "ea-chip-on" }
        : { text: standing.kind === "history" ? "history" : `retired${standing.since === null ? "" : ` ${standing.since}`}`, cls: "" };
  return (
    <section className="ea-card" aria-label={g.tag}>
      <div className="ea-head">
        <Link to={armHref("earnings", g.tag)} className="ea-name">
          {name}
        </Link>
        <span className={`chip ${chip.cls}`}>{chip.text}</span>
      </div>
      {twinOf !== null && <span className="muted ea-small">twin of {twinOf}</span>}
      <div className="ea-net">
        <span className={tone(net)}>{fmtCash(net)}</span>
        <span className="muted ea-small">{trades === null ? "" : plural(trades, "trade")}</span>
      </div>
      <Sparkline g={g} />
      <div className="ea-figs">
        <span>
          <span className="stat-label">per trade</span>
          <span className={tone(per)}>{per === null ? "—" : fmtCash(per)}</span>
        </span>
        <span>
          <span className="stat-label">won</span>
          {won === null ? "—" : `${Math.round(won * 100)}%`}
        </span>
        <span>
          <span className="stat-label">deepest</span>
          <span className={fall !== null && fall < 0 ? "pnl-neg" : "muted"}>{fall === null ? "—" : fmtCash(fall)}</span>
        </span>
      </div>
      <span className="muted ea-small">{plural(sessions, "session")} with a close · fall closed, by session</span>
    </section>
  );
}

/** Split the groups into the strategy arms and the advised twins set apart (`earningsSetApartGroup`). A
 *  strategy arm the registry no longer lists (history) is left out; a twin is never in the registry, so
 *  every twin stays. */
export function splitArms(groups: ModulePerformanceGroup[]): { arms: ModulePerformanceGroup[]; twins: ModulePerformanceGroup[] } {
  return {
    arms: groups.filter((g) => earningsSetApartGroup(g.tag) === null && g.standing?.kind !== "history"),
    twins: groups.filter((g) => earningsSetApartGroup(g.tag) !== null),
  };
}

/**
 * earnings' performance tab below the edge chart (#1744): one concise card per strategy arm, then the
 * advised twins on cards of their own, set apart and never added in (owner's call, 2026-12-06), then
 * one line of what still waits on data. In place of the 13-line cumulative chart and the pooled
 * excursions: an arm's chart, calendar and swings are on its own page. No pooled deepest fall.
 */
export function EarningsArmCards() {
  const { data, isLoading, dataUpdatedAt } = useModulePerformance("earnings");
  if (isLoading || data === undefined) {
    return (
      <Section concept="stand" tag="the arms" question="How has each strategy arm done?">
        <Card title="the arms">
          <span className="skeleton skeleton-text" style={{ width: "50%" }} />
        </Card>
      </Section>
    );
  }
  if (!data.ok) {
    return (
      <Section concept="stand" tag="the arms" question="How has each strategy arm done?">
        <Card title="the arms" isError>
          <p className="muted">{data.error ?? "the performance reading is unavailable"}</p>
        </Card>
      </Section>
    );
  }
  const { arms, twins } = splitArms(data.groups);
  const twinNet = twins.reduce((s, g) => s + (num(g, "net_pnl") ?? 0), 0);
  const twinTrades = twins.reduce((s, g) => s + (num(g, "sample") ?? 0), 0);
  return (
    <>
      <Section concept="stand" tag="the arms" question="How has each strategy arm done?">
        <Card
          title={`one card per arm · ${plural(arms.length, "arm")}`}
          className="lv-12"
          collapseKey="earnings-arm-cards"
          updatedAt={dataUpdatedAt}
        >
          <div className="ea-grid">
            {arms.map((g) => (
              <ArmCard key={g.tag} g={g} />
            ))}
          </div>
        </Card>
        <section className="card lv-12 ar-waiting" aria-label="waiting on data">
          <span>Waiting on data</span>
          <span className="muted">
            the marked fall, which waits on the earnings mark (#1737) · best and worst quarter, excursions and the running chart · on each
            arm&apos;s own page
          </span>
        </section>
      </Section>
      {twins.length > 0 && (
        <Section concept="dir" tag="set apart" question="Advised twins: each on its own, never in the strategy arms' figures">
          <Card
            title={`advised twins · ${plural(twins.length, "arm")} · ${plural(twinTrades, "trade")} · ${fmtMoney(Math.round(twinNet * 100) / 100)} together`}
            className="lv-12"
            collapseKey="earnings-twin-cards"
            updatedAt={dataUpdatedAt}
          >
            <div className="ea-grid">
              {twins.map((g) => (
                <ArmCard key={g.tag} g={g} />
              ))}
            </div>
          </Card>
        </Section>
      )}
    </>
  );
}
