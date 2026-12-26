import { Link } from "react-router-dom";
import { earningsArmName, type ModulePerformanceGroup } from "@console/shared";
import { armHref } from "../../components/armpage/ModuleArmPage";
import { Spark } from "../../components/chart/Spark";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { beforeUnscored } from "../../components/performance/unscored";
import { useModulePerformance } from "../../lib/api";
import { fmtCash, fmtMoney, plural } from "../../lib/format";
import { CardWait } from "../../components/CardWait";

const num = (g: ModulePerformanceGroup, k: string) => (typeof g.reading[k] === "number" ? (g.reading[k] as number) : null);
const tone = (v: number | null) => (v === null || v === 0 ? "" : v > 0 ? "pnl-pos" : "pnl-neg");

/** An arm's per-session nets to draw: stopped before a session with no recorded net (#1848). */
const drawn = (g: ModulePerformanceGroup) => beforeUnscored(g.sessionNets, g.firstUnscored).map(([, v]) => v);

/** One y-extent for a grid of running nets, zero included, so the cards' lines compare honestly (`Spark`'s `domain`). */
export function sharedDomain(groups: ModulePerformanceGroup[]): [number, number] {
  let lo = 0;
  let hi = 0;
  for (const g of groups) {
    let run = 0;
    for (const v of drawn(g)) {
      run += v;
      lo = Math.min(lo, run);
      hi = Math.max(hi, run);
    }
  }
  return [lo, hi];
}

/** One arm's card: name and standing, net and trades, its running net, per trade, won and deepest fall. */
export function ArmCard({ g, domain }: { g: ModulePerformanceGroup; domain?: [number, number] }) {
  const { name, twinOf } = earningsArmName(g.tag);
  const net = num(g, "net_pnl");
  const trades = num(g, "sample");
  const sessions = num(g, "sessions") ?? g.sessionNets.length;
  const won = num(g, "win_rate");
  const per = net !== null && trades !== null && trades > 0 ? net / trades : null;
  const fall = g.underwater?.max ?? null;
  const standing = g.standing;
  const isFiltered = g.setApart === "filtered";
  const isExit = g.setApart === "exit";
  const chip = isFiltered
    ? { text: "filtered arm", cls: "ea-chip-twin" }
    : isExit
      ? { text: "exit arm", cls: "ea-chip-twin" }
      : twinOf !== null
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
      {twinOf !== null && (
        <span className="muted ea-small">
          {isFiltered ? `filters on ${twinOf}` : isExit ? `${name} on ${twinOf}` : `twin of ${twinOf}`}
        </span>
      )}
      <div className="ea-net">
        <span className={tone(net)}>{fmtCash(net)}</span>
        <span className="muted ea-small">{trades === null ? "" : plural(trades, "trade")}</span>
      </div>
      <Spark
        values={drawn(g)}
        mode="cumulative"
        domain={domain}
        width={220}
        height={44}
        title={`${g.tag} running net over ${plural(drawn(g).length, "session")} with a close, on the grid's shared scale`}
      />
      <div className="pf-legend pf-legend-small">
        <span>
          <span
            className="pf-swatch"
            style={{ background: drawn(g).reduce((s, v) => s + v, 0) >= 0 ? "var(--pos)" : "var(--neg)" }}
            aria-hidden="true"
          />
          running net, by session
        </span>
      </div>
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

/** The groups as the reader split them: the strategy arms, less any the registry no longer lists
 *  (history); the advised twins (`setApart: "advised"`), every one kept, since a twin is never in
 *  the registry; the filtered arm (`setApart: "filtered"`, #2110); and the exit arm (`setApart: "exit"`). */
export function splitArms(groups: ModulePerformanceGroup[]): {
  arms: ModulePerformanceGroup[];
  twins: ModulePerformanceGroup[];
  filteredArms: ModulePerformanceGroup[];
  exitArms: ModulePerformanceGroup[];
} {
  const arms: ModulePerformanceGroup[] = [];
  const twins: ModulePerformanceGroup[] = [];
  const filteredArms: ModulePerformanceGroup[] = [];
  const exitArms: ModulePerformanceGroup[] = [];
  for (const g of groups) {
    if (g.setApart === "filtered") filteredArms.push(g);
    else if (g.setApart === "exit") exitArms.push(g);
    else if (g.setApart !== undefined) twins.push(g);
    else if (g.standing?.kind !== "history") arms.push(g);
  }
  return { arms, twins, filteredArms, exitArms };
}

/**
 * earnings' performance tab below the edge chart (#1744): one concise card per strategy arm, then the
 * advised twins on cards of their own, set apart and never added in (owner's call, 2026-12-06), then
 * one line of what still waits on data. In place of the 13-line cumulative chart and the pooled
 * excursions: an arm's chart, calendar and swings are on its own page. No pooled deepest fall.
 */
export function EarningsArmCards() {
  const { data, isLoading, dataUpdatedAt } = useModulePerformance("earnings");
  if (isLoading || data === undefined || !data.ok) {
    return (
      <Section concept="stand" tag="the arms" question="How has each strategy arm done?">
        <Card title="the arms" isError={data !== undefined && !data.ok}>
          {data === undefined || data.ok ? (
            <CardWait shape="tiles" />
          ) : (
            <p className="muted">{data.error ?? "the performance reading is unavailable"}</p>
          )}
        </Card>
      </Section>
    );
  }
  const { arms, twins, filteredArms, exitArms } = splitArms(data.groups);
  const exitScale = sharedDomain(exitArms);
  const exitNet = exitArms.reduce((s, g) => s + (num(g, "net_pnl") ?? 0), 0);
  const exitTrades = exitArms.reduce((s, g) => s + (num(g, "sample") ?? 0), 0);
  const filteredScale = sharedDomain(filteredArms);
  const filteredNet = filteredArms.reduce((s, g) => s + (num(g, "net_pnl") ?? 0), 0);
  const filteredTrades = filteredArms.reduce((s, g) => s + (num(g, "sample") ?? 0), 0);
  const armScale = sharedDomain(arms);
  const twinScale = sharedDomain(twins);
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
              <ArmCard key={g.tag} g={g} domain={armScale} />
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
                <ArmCard key={g.tag} g={g} domain={twinScale} />
              ))}
            </div>
          </Card>
        </Section>
      )}
      {filteredArms.length > 0 && (
        <Section
          concept="dir"
          tag="set apart"
          question="The filtered arm: the season review's entry filters, never in the strategy arms' figures"
        >
          <Card
            title={`filtered arm · ${plural(filteredArms.length, "arm")} · ${plural(filteredTrades, "trade")} · ${fmtMoney(Math.round(filteredNet * 100) / 100)} together`}
            className="lv-12"
            collapseKey="earnings-filtered-cards"
            updatedAt={dataUpdatedAt}
          >
            <div className="ea-grid">
              {filteredArms.map((g) => (
                <ArmCard key={g.tag} g={g} domain={filteredScale} />
              ))}
            </div>
          </Card>
        </Section>
      )}
      {exitArms.length > 0 && (
        <Section
          concept="dir"
          tag="set apart"
          question="The exit arm: every entry of its strategy, one exit added, never in the strategy arms' figures"
        >
          <Card
            title={`exit arm · ${plural(exitArms.length, "arm")} · ${plural(exitTrades, "trade")} · ${fmtMoney(Math.round(exitNet * 100) / 100)} together`}
            className="lv-12"
            collapseKey="earnings-exit-cards"
            updatedAt={dataUpdatedAt}
          >
            <div className="ea-grid">
              {exitArms.map((g) => (
                <ArmCard key={g.tag} g={g} domain={exitScale} />
              ))}
            </div>
          </Card>
        </Section>
      )}
    </>
  );
}
