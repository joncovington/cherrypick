import { useState, type ReactNode } from "react";
import type { SystemFinding, SystemLevel, SupervisorJob } from "@console/shared";
import {
  useLogs,
  useLogSources,
  useSystemData,
  useSystemEnvironment,
  useSystemHealth,
  useSystemModules,
  useSystemSupervisor,
} from "../../lib/api";
import { ModuleCellLink } from "../../components/ModuleLink";
import { Card, SortTh, sortRows, useSort } from "../../components/DataTable";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { FilterGroup } from "../../components/FilterSort";
import { Section } from "../../components/Section";
import { useFilterPanel } from "../useFilterPanel";
import { GuideLink } from "../../components/GuideLink";
import { CardWait } from "../../components/CardWait";

/**
 * The System page's tabs. Every figure is the server's reading of a file the suite wrote, and every
 * colour is a level the server attached from the suite's own verdict (see `readers/system.ts`) —
 * this file decides layout, never health.
 *
 * Built from the console's own primitives (`card`, `stats-grid`/`stat-tile`, `data-table`, `chip`,
 * `mode-toggle`) so it reads like every other page.
 */

// --------------------------------------------------------------------------- formatting

function ago(s: number | null | undefined): string {
  if (s === null || s === undefined) return "—";
  if (s < 90) return `${String(Math.round(s))}s`;
  if (s < 5400) return `${String(Math.round(s / 60))}m`;
  if (s < 172_800) return `${String(Math.round(s / 3600))}h`;
  return `${String(Math.round(s / 86_400))}d`;
}

function agoIso(iso: string | null | undefined): string {
  if (iso === null || iso === undefined) return "—";
  const t = Date.parse(iso);
  return Number.isNaN(t) ? "—" : ago(Math.max(0, (Date.now() - t) / 1000));
}

/** "in 4m" for a time ahead, "2m ago" for one behind. */
function relative(iso: string | null | undefined): string {
  if (iso === null || iso === undefined) return "—";
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return "—";
  const d = (t - Date.now()) / 1000;
  return d >= 0 ? `in ${ago(d)}` : `${ago(-d)} ago`;
}

/** What every time the suite prints means: ET. */
function et(iso: string | null | undefined): string {
  if (iso === null || iso === undefined) return "—";
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return iso;
  return `${new Date(t).toLocaleString("en-US", {
    timeZone: "America/New_York",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  })} ET`;
}

function bytes(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  if (n < 1024) return `${String(n)} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let v = n / 1024;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(v < 10 ? 1 : 0)} ${units[i]!}`;
}

const LEVEL_CHIP: Record<SystemLevel, string> = {
  ok: "chip chip-ok",
  warn: "chip chip-warn",
  critical: "chip chip-missing",
  unknown: "chip",
};

/** A level as a sort key: worst first on the first click, so a state column ranks by severity, not
 *  alphabetically. Unknown sits above ok — a job the server could not read is not a healthy one. */
const LEVEL_RANK: Record<SystemLevel, number> = { critical: 3, warn: 2, unknown: 1, ok: 0 };

function statusLevel(status: string | null | undefined): SystemLevel {
  if (status === "OK") return "ok";
  if (status === "WARN") return "warn";
  if (status === "CRITICAL" || status === "ERROR") return "critical";
  return "unknown";
}

function Loading({ isError }: { isError: boolean }) {
  return isError ? <p className="muted">Could not read this from the console server.</p> : <CardWait shape="page" />;
}

function Toggle<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: readonly T[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div className="mode-toggle" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o} type="button" className={value === o ? "mode-btn active" : "mode-btn"} onClick={() => onChange(o)}>
          {o}
        </button>
      ))}
    </div>
  );
}

/** One system card: the page's own explanation (`note`) sits behind the card's ?, and a `filter` (the card's
 *  local toggles behind filter & sort) puts its button in the head and its summary at the top of the body. */
function SysCard({
  title,
  controls,
  children,
  note,
  filter,
  flag,
  wide = false,
}: {
  title: string;
  controls?: ReactNode;
  children: ReactNode;
  note?: ReactNode;
  filter?: { button: ReactNode; body: ReactNode };
  flag?: string;
  /** A table too wide for half a row takes the whole row. */
  wide?: boolean;
}) {
  const help: CardHelpContent | undefined =
    note === undefined
      ? undefined
      : {
          title: "About this card",
          body: (
            <HelpSection title="Where it comes from">
              <p>{note}</p>
            </HelpSection>
          ),
        };
  return (
    <Card
      title={title}
      className={wide ? "lv-12" : undefined}
      help={help}
      flag={flag}
      controls={
        <>
          {controls}
          {filter?.button}
        </>
      }
    >
      {filter?.body}
      {children}
    </Card>
  );
}

// --------------------------------------------------------------------------- health

/**
 * The supervisor's own findings and its jobs': the daemon (`supervisor.*`), each job it runs
 * (`<module>.task`, `console.task`), the services it keeps up (`service.*`), holds on them, and
 * duplicate processes. Everything else -- freshness, the streamer, live orders, notifications --
 * is about what those jobs produce, and reads in the second section.
 */
function isSupervisorFinding(key: string): boolean {
  return key.startsWith("supervisor.") || key.endsWith(".task") || key.startsWith("service.") || key === "holds" || key === "duplicates";
}

function supervisorRank(key: string): number {
  if (key.startsWith("supervisor.")) return 0;
  if (key === "console.task" || key.startsWith("service.")) return 1;
  if (key === "holds" || key === "duplicates") return 2;
  return 3;
}

function FindingsCard({ title, findings: all, note }: { title: string; findings: SystemFinding[]; note?: string }) {
  const [scope, setScope] = useState<"not OK" | "all">("not OK");
  const notOk = all.filter((f) => f.status !== "OK");
  const findings = scope === "all" || notOk.length === 0 ? all : notOk;
  const filter = useFilterPanel({
    parts: [scope === "all" ? "every finding" : "findings not OK"],
    note: `${String(findings.length)} of ${String(all.length)}`,
    changed: scope === "all" ? 1 : 0,
    reset: () => setScope("not OK"),
    children: (
      <FilterGroup title="show">
        <Toggle value={scope} options={["not OK", "all"] as const} onChange={setScope} label={`${title} scope`} />
      </FilterGroup>
    ),
  });
  return (
    <SysCard title={`${title} · ${String(notOk.length)} not OK of ${String(all.length)}`} filter={filter} note={note}>
      {notOk.length === 0 && scope === "not OK" && <p className="muted">Every finding is OK; showing all of them.</p>}
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>status</th>
              <th>check</th>
              <th>message</th>
              <th>since</th>
            </tr>
          </thead>
          <tbody>
            {findings.map((f) => (
              <tr key={f.key}>
                <td>
                  <span className={LEVEL_CHIP[statusLevel(f.status)]}>{f.status}</span>
                </td>
                <td title={f.key}>{f.title}</td>
                <td className="system-wrap">{f.message}</td>
                <td className="muted" title={f.since ?? undefined}>
                  {f.since !== null ? agoIso(f.since) : ""}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </SysCard>
  );
}

export function HealthTab() {
  const { data, isError } = useSystemHealth();
  if (data === undefined) return <Loading isError={isError} />;
  // Problems first (the server's order), then the daemon itself ahead of what it runs.
  const supervisorFindings = data.watchdog.findings
    .filter((f) => isSupervisorFinding(f.key))
    .map((f, i) => ({ f, i }))
    .sort((a, b) =>
      (a.f.status === "OK") === (b.f.status === "OK") ? supervisorRank(a.f.key) - supervisorRank(b.f.key) || a.i - b.i : a.i - b.i,
    )
    .map(({ f }) => f);
  const otherFindings = data.watchdog.findings.filter((f) => !isSupervisorFinding(f.key));

  return (
    <div className="pf-layout">
      <Section concept="stand" tag="the verdict" question="Is the suite healthy?">
        <Card title="subsystems" help={CHECKS_HELP}>
          <div className="system-checks">
            {data.checks.map((c) => (
              <div key={c.key} className={`stat-tile system-check system-${c.level}`} title={`level from: ${c.source}`}>
                <span className="stat-label">{c.label}</span>
                <span className="system-check-value">{c.value}</span>
                {c.lines.map((l, i) => (
                  <span key={i} className="system-check-line muted">
                    {l}
                  </span>
                ))}
              </div>
            ))}
          </div>
        </Card>
      </Section>

      <ModulesSection
        armDates={Object.fromEntries(data.live.modules.map((m) => [m.id, m.armDate]))}
        posture={
          <p>
            <span className={data.live.halted ? "chip chip-missing" : "chip chip-ok"}>
              {data.live.halted ? "LIVE HALTED (flag present)" : "halt flag clear"}
            </span>{" "}
            {data.live.alertDaemon !== null && <span className="chip">alert daemon {data.live.alertDaemon.state}</span>}
          </p>
        }
      />

      <Section concept="risk" tag="the watchdog" question="What is the watchdog flagging?">
        <FindingsCard title="supervisor & jobs" findings={supervisorFindings} />
        <FindingsCard
          title="everything else"
          findings={otherFindings}
          note={`The watchdog last ran ${ago(data.watchdog.ageSeconds)} ago (${et(data.watchdog.at)}), every ${String(data.watchdog.intervalMinutes ?? "?")} min, overall ${data.watchdog.overall ?? "no report"}; a problem renotifies every ${String(data.watchdog.renotifyMinutes ?? "?")} min. "Since" is how long a finding has held that status.`}
        />
      </Section>

      <Section concept="room" tag="notices" question="Who is told, and what is held?">
        <SysCard title="notifications" note={data.notify.webhookNote}>
          <dl className="system-dl">
            <dt>channels</dt>
            <dd>{data.notify.channels.join(" · ") || "none"}</dd>
            <dt>trade channels</dt>
            <dd>{data.notify.tradeChannels.join(" · ") || "none"}</dd>
            <dt>last sent</dt>
            <dd>
              {data.notify.last === null ? (
                "nothing in notify.log"
              ) : (
                <>
                  <span className={`log-level lvl-${data.notify.last.level}`}>{data.notify.last.level}</span> {data.notify.last.title}{" "}
                  <span className="muted">({agoIso(data.notify.last.at)} ago)</span>
                </>
              )}
            </dd>
          </dl>
        </SysCard>
      </Section>
    </div>
  );
}

const CHECKS_HELP: CardHelpContent = {
  title: "The subsystem checks",
  body: (
    <>
      <HelpSection title="Where the levels come from">
        <p>
          Every figure is the server's reading of a file the suite wrote, and every colour is a level the server attached from the suite's
          own verdict. Hover a tile for the source its level came from. This page decides layout, never health.
        </p>
      </HelpSection>
      <GuideLink to="/help/troubleshooting#ask-the-suite-first" />
    </>
  ),
};

// --------------------------------------------------------------------------- supervisor

const JOB_FILTERS = ["problems", "running", "all"] as const;
/** The jobs table opens on the jobs that need attention (#994): about a hundred rows are otherwise
 *  read to find the one or two that matter. Every job is one click away on the filter. */
const JOB_FILTER_DEFAULT: (typeof JOB_FILTERS)[number] = "problems";

function jobMatches(j: SupervisorJob, f: (typeof JOB_FILTERS)[number]): boolean {
  if (f === "all") return true;
  if (f === "running") return j.runningPid !== null;
  return j.level === "warn" || j.level === "critical";
}

function lastExit(j: SupervisorJob): ReactNode {
  if (j.lastExitCode === null) return <span className="muted">—</span>;
  const code = `exit ${String(j.lastExitCode)}`;
  const about = [j.lastExitStep, j.lastExitClass !== null ? code : null, et(j.lastExitAt)].filter((x) => x !== null).join(" · ");
  return (
    <span className={j.lastExitFailed ? "pnl-neg" : "muted"} title={about}>
      {j.lastExitRequested ? "requested" : (j.lastExitClass ?? code)} · {agoIso(j.lastExitAt)} ago
    </span>
  );
}

export function SupervisorTab() {
  const { data, isError } = useSystemSupervisor();
  const problems = data?.jobs.filter((j) => jobMatches(j, "problems")).length ?? 0;
  const [filter, setFilter] = useState<(typeof JOB_FILTERS)[number]>(JOB_FILTER_DEFAULT);
  const jobSort = useSort();
  const jobFilter = useFilterPanel({
    parts: [filter === "all" ? "every job" : filter === "running" ? "running jobs" : "jobs needing attention"],
    note: data === undefined ? null : `${String(data.jobs.filter((j) => jobMatches(j, filter)).length)} of ${String(data.jobs.length)}`,
    changed: filter !== JOB_FILTER_DEFAULT ? 1 : 0,
    reset: () => setFilter(JOB_FILTER_DEFAULT),
    children: (
      <FilterGroup title="show">
        <Toggle value={filter} options={JOB_FILTERS} onChange={setFilter} label="job filter" />
      </FilterGroup>
    ),
  });
  if (data === undefined) return <Loading isError={isError} />;
  const hb = data.heartbeat;
  // State ranks by the level its chip is coloured with; next sorts only an enabled job's real next run.
  const jobs = sortRows(
    data.jobs.filter((j) => jobMatches(j, filter)),
    jobSort,
    {
      job: (j) => j.id,
      state: (j) => LEVEL_RANK[j.level],
      pid: (j) => j.runningPid,
      start: (j) => j.lastStart,
      exit: (j) => j.lastExitAt,
      fails: (j) => j.consecutiveFailures,
      next: (j) => (j.enabled ? j.nextRun : null),
    },
  );
  const deriveErrors = Object.entries(data.registry.deriveErrors);

  return (
    <div className="pf-layout">
      <Section concept="stand" tag="the daemon" question="Is the supervisor alive?">
        <Card title="supervisor" help={SUPERVISOR_HELP}>
          <div className="stats-grid">
            <div className={`stat-tile system-check system-${hb.alive ? "ok" : "critical"}`}>
              <span className="stat-label">supervisor</span>
              <span className="system-check-value">{hb.alive ? "alive" : hb.present ? "NOT alive" : "no heartbeat"}</span>
              <span className="system-check-line muted">
                heartbeat {ago(hb.ageSeconds)} ago · pid {String(hb.pid ?? "—")}
                {hb.pidAlive === false && " (gone)"}
              </span>
            </div>
            <div className="stat-tile">
              <span className="stat-label">up since</span>
              <span className="system-check-value">{et(hb.startedAt)}</span>
              <span className="system-check-line muted">
                {agoIso(hb.startedAt)} · loop {String(hb.loopSeq ?? "—")}
              </span>
            </div>
            <div className="stat-tile">
              <span className="stat-label">jobs</span>
              <span className="system-check-value">
                {String(data.jobs.length)} · {String(data.jobs.filter((j) => j.runningPid !== null).length)} running
              </span>
              <span className="system-check-line muted">
                {String(hb.residentChildren ?? "—")} resident · {String(hb.rssMb ?? "—")} MB
              </span>
            </div>
            <div className={`stat-tile system-check system-${statusLevel(data.anchor.status)}`}>
              <span className="stat-label">anchor task</span>
              <span className="system-check-value">{data.anchor.message ?? "no watchdog report"}</span>
              <span className="system-check-line muted">
                relaunches the supervisor every 2 min · probe failures {String(data.anchor.probeFailures ?? "n/r")}
              </span>
            </div>
            <div className="stat-tile">
              <span className="stat-label">job registry</span>
              <span className="system-check-value">written {ago(data.registry.ageSeconds)} ago</span>
              <span className="system-check-line muted">
                {deriveErrors.length === 0 ? "no derive errors" : `${String(deriveErrors.length)} derive error(s)`}
              </span>
            </div>
          </div>
        </Card>

        {(deriveErrors.length > 0 || data.holds.length > 0 || data.restartRequests.length > 0) && (
          <SysCard title="needs attention">
            <ul className="system-list">
              {deriveErrors.map(([k, v]) => (
                <li key={k}>
                  <span className="chip chip-missing">derive error</span> {k}: {v}
                </li>
              ))}
              {data.holds.map((h) => (
                <li key={h.name}>
                  <span className="chip chip-warn">held</span> {h.name} — by {h.by ?? "?"} {h.at !== null ? `${agoIso(h.at)} ago` : ""} ·{" "}
                  <code>run.py start {h.name}</code> releases it
                </li>
              ))}
              {data.restartRequests.map((r) => (
                <li key={r.job}>
                  <span className="chip">restart pending</span> {r.job} — requested {agoIso(r.requestedAt)} ago by {r.by ?? "?"}
                </li>
              ))}
            </ul>
          </SysCard>
        )}
      </Section>

      <Section concept="live" tag="running" question="What is running?">
        <SysCard title="daemons" wide>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>daemon</th>
                  <th>pid</th>
                  <th>launched</th>
                  <th>heartbeat</th>
                  <th>watchdog</th>
                </tr>
              </thead>
              <tbody>
                {data.daemons.map((d) => (
                  <tr key={d.id}>
                    <td>{d.id}</td>
                    <td className={d.alive === false ? "pnl-neg" : ""}>
                      {d.pid ?? "—"}
                      {d.alive === false && " (gone)"}
                    </td>
                    <td className="muted" title={et(d.launchedAt)}>
                      {d.launchedAt !== null ? `${agoIso(d.launchedAt)} ago` : "—"}
                    </td>
                    <td className="muted">{d.heartbeatAgeSeconds !== null ? `${ago(d.heartbeatAgeSeconds)} ago` : "—"}</td>
                    <td>
                      {d.watchdog !== null ? (
                        <span className={LEVEL_CHIP[statusLevel(d.watchdog.status)]} title={d.watchdog.note}>
                          {d.watchdog.note.split(" [")[0]}
                        </span>
                      ) : (
                        <span className="muted">no report</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SysCard>

        <SysCard
          title={`jobs · ${String(problems)} need attention`}
          wide
          filter={jobFilter}
          note="The supervisor's own registry, rewritten every pass. A daily or monthly job's next fire is not recorded, only its schedule and the last day it fired. A job waiting for a source that is down is not a failure: it tries again until its window ends. Hover a state for why a job is disabled, a last exit for its code and step, an error for its full text."
        >
          <div className="table-scroll">
            <table className="data-table system-jobs">
              <thead>
                <tr>
                  <SortTh label="job" k="job" sort={jobSort} />
                  <SortTh label="state" k="state" sort={jobSort} title="sorts by severity" />
                  <th>schedule</th>
                  <SortTh label="pid" k="pid" sort={jobSort} />
                  <SortTh label="last start" k="start" sort={jobSort} />
                  <SortTh label="last exit" k="exit" sort={jobSort} />
                  <SortTh label="fails" k="fails" sort={jobSort} />
                  <SortTh label="next" k="next" sort={jobSort} />
                  <th>last error</th>
                </tr>
              </thead>
              <tbody>
                {jobs.length === 0 && (
                  <tr>
                    <td colSpan={9} className="muted">
                      {data.jobs.length === 0
                        ? "The supervisor's registry holds no job."
                        : filter === "problems"
                          ? `No job needs attention. All ${String(data.jobs.length)} are under "all" on the filter.`
                          : "No job matches this filter."}
                    </td>
                  </tr>
                )}
                {jobs.map((j) => (
                  <tr key={j.id}>
                    <td>{j.id}</td>
                    <td>
                      <span
                        className={LEVEL_CHIP[j.level]}
                        title={
                          j.enabledReason ??
                          (j.backoffUntil === null
                            ? undefined
                            : `${j.state === "waiting" ? "tries again at" : "backoff until"} ${et(j.backoffUntil)}`)
                        }
                      >
                        {j.state}
                      </span>
                    </td>
                    <td className="muted">{j.schedule ?? j.kind ?? "—"}</td>
                    <td title={j.pidStartedAt !== null ? `started ${et(j.pidStartedAt)}` : undefined}>
                      {j.runningPid ?? <span className="muted">—</span>}
                    </td>
                    <td className="muted" title={et(j.lastStart)}>
                      {j.lastStart !== null ? `${agoIso(j.lastStart)} ago` : "never"}
                    </td>
                    <td>{lastExit(j)}</td>
                    <td className={j.consecutiveFailures > 0 ? "pnl-neg" : "muted"}>{j.consecutiveFailures}</td>
                    {/* A disabled job's recorded next run is the one it would have had: not a schedule. */}
                    <td className="muted">
                      {!j.enabled
                        ? "—"
                        : j.nextRun !== null
                          ? relative(j.nextRun)
                          : j.lastFireDay !== null
                            ? `fired ${j.lastFireDay.slice(5)}`
                            : "—"}
                    </td>
                    <td className="system-error" title={j.lastError ?? undefined}>
                      {j.lastError ?? ""}
                      {j.stderrLog !== null && j.lastError !== null && <span className="muted"> · {j.stderrLog}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SysCard>
      </Section>
    </div>
  );
}

const SUPERVISOR_HELP: CardHelpContent = {
  title: "The supervisor",
  body: (
    <>
      <HelpSection title="What the tiles say">
        <p>
          The supervisor's heartbeat, how long it has been up, how many jobs it runs, whether its anchor task is relaunching it, and when
          the job registry was last written. A derive error, a held job or a pending restart appears under them.
        </p>
      </HelpSection>
      <GuideLink to="/help/troubleshooting#the-supervisor-is-down" />
    </>
  ),
};

// --------------------------------------------------------------------------- modules

/**
 * Every module's state in one table, on health (2026-10-30: it was its own tab, and health carried a
 * second, smaller table of the same modules' live gates). `posture` is the suite-wide halt flag and
 * alert daemon, which sit above it.
 */
export function ModulesSection({ posture, armDates = {} }: { posture?: ReactNode; armDates?: Record<string, string | null> }) {
  const { data, isError } = useSystemModules();
  if (data === undefined) return <Loading isError={isError} />;
  return (
    <Section concept="live" tag="the modules" question="What is each module doing?">
      <SysCard
        title="modules and live posture"
        wide
        note="Live gate and arming are each module's own; heartbeat is its state/<module>.heartbeat; the ledger is its paper_trades.db; the stream request is what it asked the streamer for (state/stream_requests). Watchdog chips are its task and freshness findings."
      >
        {posture}
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>module</th>
                <th>enabled</th>
                <th>live gate</th>
                <th>jobs</th>
                <th>heartbeat</th>
                <th>ledger</th>
                <th>stream request</th>
                <th>watchdog</th>
              </tr>
            </thead>
            <tbody>
              {data.modules.map((m) => (
                <tr key={m.id}>
                  <td>
                    <ModuleCellLink id={m.id}>{m.id}</ModuleCellLink>
                    {m.kind !== null && <span className="muted"> · {m.kind}</span>}
                  </td>
                  <td className={m.enabled ? "" : "muted"}>{m.enabled ? "yes" : "no"}</td>
                  <td className={m.liveEnabled === true ? "pnl-neg" : "muted"}>
                    {m.liveEnabled === true
                      ? m.armedToday
                        ? "ENABLED · ARMED"
                        : "ENABLED"
                      : !m.livePath
                        ? "no live path"
                        : m.liveEnabled === null
                          ? "unknown"
                          : "live switch off"}
                    {!m.armedToday && armDates[m.id] != null && <span className="muted"> · last armed {armDates[m.id]}</span>}
                  </td>
                  <td>
                    {m.jobs.length === 0 ? (
                      <span className="muted">—</span>
                    ) : (
                      m.jobs.map((j) => (
                        <span key={j.id} className={`${LEVEL_CHIP[j.level]} system-mini`} title={j.id}>
                          {j.id.slice(m.id.length + 1) || j.id} {j.state}
                        </span>
                      ))
                    )}
                  </td>
                  <td className="muted">{m.heartbeatAgeSeconds !== null ? `${ago(m.heartbeatAgeSeconds)} ago` : "—"}</td>
                  <td className="muted" title={m.ledger?.path}>
                    {m.ledger !== null ? `${bytes(m.ledger.sizeBytes)} · ${ago(m.ledger.ageSeconds)} ago` : "—"}
                  </td>
                  <td className="muted">
                    {m.streamRequest !== null
                      ? `${String(m.streamRequest.symbols)} sym · ${String(m.streamRequest.legs)} legs · ${ago(m.streamRequest.ageSeconds)} ago`
                      : "none"}
                  </td>
                  <td>
                    {m.findings.map((f) => (
                      <span key={f.key} className={`${LEVEL_CHIP[statusLevel(f.status)]} system-mini`} title={f.message}>
                        {f.key.slice(m.id.length + 1)}
                      </span>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </SysCard>
    </Section>
  );
}

// --------------------------------------------------------------------------- data

export function DataTab() {
  const { data, isError } = useSystemData();
  const artifactSort = useSort();
  const streamSort = useSort();
  const storeSort = useSort();
  const failureSort = useSort();
  if (data === undefined) return <Loading isError={isError} />;
  const totalStores = data.stores.reduce((s, x) => s + (x.sizeBytes ?? 0), 0);
  // Landed sorts by age (stalest first on the first click); a failed run ranks above an ok one.
  const artifacts = sortRows(data.artifacts, artifactSort, {
    artifact: (a) => a.label,
    landed: (a) => a.ageSeconds,
    result: (a) => (a.ok === null ? null : a.ok ? 0 : 1),
  });
  const streamTables = sortRows(data.stream?.tables ?? [], streamSort, {
    table: (t) => t.table,
    rows: (t) => t.rows,
    newest: (t) => t.newestAgeSeconds,
  });
  // Share is size over the total, so both headers sort by size.
  const stores = sortRows(data.stores, storeSort, {
    store: (s) => s.label,
    size: (s) => s.sizeBytes,
  });
  const failures = sortRows(data.readerFailures, failureSort, {
    store: (f) => f.path,
    count: (f) => f.count,
    last: (f) => f.lastAt,
  });
  return (
    <div className="pf-layout">
      <Section concept="live" tag="freshness" question="Is the data arriving?">
        <SysCard title="freshness" wide note="When each scheduled artifact last landed, and whether its own run said ok.">
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <SortTh label="artifact" k="artifact" sort={artifactSort} />
                  <SortTh label="landed" k="landed" sort={artifactSort} title="sorts by age" />
                  <SortTh label="result" k="result" sort={artifactSort} />
                  <th>detail</th>
                </tr>
              </thead>
              <tbody>
                {artifacts.map((a) => (
                  <tr key={a.key}>
                    <td>{a.label}</td>
                    <td className="muted" title={et(a.at)}>
                      {a.at !== null ? `${ago(a.ageSeconds)} ago` : "never"}
                    </td>
                    <td>
                      {a.ok === null ? (
                        <span className="muted">—</span>
                      ) : (
                        <span className={a.ok ? "chip chip-ok" : "chip chip-missing"}>{a.ok ? "ok" : "failed"}</span>
                      )}
                    </td>
                    <td className="muted system-wrap">{a.detail ?? ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SysCard>

        {data.stream !== null && (
          <SysCard
            wide
            title="stream cache"
            note="The shared cache every module reads, written by the streamer alone. Row counts and the newest write per table."
          >
            <div className="stats-grid">
              <div className="stat-tile">
                <span className="stat-label">last event</span>
                <span className="system-check-value">{ago(data.stream.lastEventAgeSeconds)} ago</span>
                <span className="system-check-line muted">pid {String(data.stream.pid ?? "—")}</span>
              </div>
              <div className="stat-tile">
                <span className="stat-label">connected since</span>
                <span className="system-check-value">{et(data.stream.connectedSince)}</span>
                <span className="system-check-line muted">{String(data.stream.reconnects ?? "—")} reconnects</span>
              </div>
              <div className="stat-tile">
                <span className="stat-label">subscribed</span>
                <span className="system-check-value">{(data.stream.subscribedSymbols ?? 0).toLocaleString()} symbols</span>
              </div>
            </div>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <SortTh label="table" k="table" sort={streamSort} />
                    <SortTh label="rows" k="rows" sort={streamSort} />
                    <SortTh label="newest write" k="newest" sort={streamSort} title="sorts by age" />
                  </tr>
                </thead>
                <tbody>
                  {streamTables.map((t) => (
                    <tr key={t.table}>
                      <td>{t.table}</td>
                      <td>{t.rows.toLocaleString()}</td>
                      <td className="muted">{t.newestAgeSeconds !== null ? `${ago(t.newestAgeSeconds)} ago` : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </SysCard>
        )}
      </Section>
      <Section concept="room" tag="storage" question="How much room is left?">
        <SysCard
          title="storage"
          note={
            data.storesMeasuredAt !== null
              ? `Sizes measured ${agoIso(data.storesMeasuredAt)} ago; opening this page re-measures them once they are 15 minutes old.`
              : "Measuring sizes in the background after the console started; the walk takes a few minutes."
          }
        >
          {data.disk !== null && (
            <div className="system-disk">
              <div className="system-disk-bar">
                <div style={{ width: `${String(Math.round((1 - data.disk.freeBytes / data.disk.totalBytes) * 100))}%` }} />
              </div>
              <span className="muted">
                {bytes(data.disk.freeBytes)} free of {bytes(data.disk.totalBytes)} on the volume holding ~/.cherrypick
              </span>
            </div>
          )}
          {stores.length === 0 ? (
            <p className="muted">{data.storesMeasuredAt !== null ? "No store under ~/.cherrypick/data." : "Not measured yet."}</p>
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <SortTh label="store" k="store" sort={storeSort} />
                    <SortTh label="size" k="size" sort={storeSort} />
                    <SortTh label="share" k="size" sort={storeSort} />
                  </tr>
                </thead>
                <tbody>
                  {stores.map((s) => (
                    <tr key={s.label}>
                      <td>{s.label}</td>
                      <td>{bytes(s.sizeBytes)}</td>
                      <td className="muted">
                        {totalStores > 0 && s.sizeBytes !== null ? `${((s.sizeBytes / totalStores) * 100).toFixed(1)}%` : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </SysCard>
        <SysCard
          title="reader failures"
          note="Stores whose reads have thrown since the console started. A failing store is served as empty, so this is the only place it shows."
        >
          {data.readerFailures.length === 0 ? (
            <p className="muted">None since the console started.</p>
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <SortTh label="store" k="store" sort={failureSort} />
                    <th>error</th>
                    <SortTh label="count" k="count" sort={failureSort} />
                    <SortTh label="last" k="last" sort={failureSort} />
                  </tr>
                </thead>
                <tbody>
                  {failures.map((f) => (
                    <tr key={f.path}>
                      <td className="system-wrap">{f.path}</td>
                      <td className="pnl-neg system-wrap">{f.error}</td>
                      <td>{f.count}</td>
                      <td className="muted">{agoIso(f.lastAt)} ago</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </SysCard>
      </Section>
    </div>
  );
}

// --------------------------------------------------------------------------- environment

export function EnvironmentTab() {
  const { data, isError } = useSystemEnvironment();
  if (data === undefined) return <Loading isError={isError} />;
  const m = data.machine;
  const r = data.runtime;
  const g = data.git;
  const stale = data.processes.filter((p) => p.stale === true);
  return (
    <div className="pf-layout">
      <Section concept="stand" tag="the machine" question="What is this running on?">
        <Card title="machine and runtime">
          <div className="stats-grid">
            <div className="stat-tile">
              <span className="stat-label">machine</span>
              <span className="system-check-value">{m.hostname}</span>
              <span className="system-check-line muted">
                {m.platform} · {m.release}
              </span>
              <span className="system-check-line muted">
                up {ago(m.uptimeSeconds)} · {String(m.cpus)} cpus · {bytes(m.freeMemBytes)} free of {bytes(m.totalMemBytes)}
              </span>
            </div>
            <div className={`stat-tile system-check system-${r.python.error !== null ? "warn" : "ok"}`}>
              <span className="stat-label">python</span>
              <span className="system-check-value">{r.python.version ?? "unavailable"}</span>
              <span className="system-check-line muted system-wrap">{r.python.executable ?? r.python.error ?? ""}</span>
            </div>
            <div className="stat-tile">
              <span className="stat-label">console</span>
              <span className="system-check-value">node {r.node}</span>
              <span className="system-check-line muted">
                started {agoIso(r.consoleStartedAt)} ago · built {r.consoleBuiltAt !== null ? `${agoIso(r.consoleBuiltAt)} ago` : "—"}
              </span>
            </div>
            <div
              className="stat-tile"
              title="Local receive time minus the exchange's event time over live futures prints in the last five minutes: clock skew, network latency and the streamer's ~1s flush, together."
            >
              <span className="stat-label">feed lag</span>
              <span className="system-check-value">
                {data.feedLag?.medianMs != null ? `${(data.feedLag.medianMs / 1000).toFixed(2)}s` : "—"}
              </span>
              <span className="system-check-line muted">
                {data.feedLag !== null && data.feedLag.samples > 0
                  ? `median of ${String(data.feedLag.samples)} futures prints`
                  : "no live futures prints in 5 min"}
              </span>
            </div>
          </div>
        </Card>
      </Section>

      <Section concept="dir" tag="code" question="What code is it running?">
        <SysCard
          title="code"
          note={
            g.lastFetchAt !== null
              ? `Ahead/behind is against the last fetch (${agoIso(g.lastFetchAt)} ago); nothing here asks the network.`
              : "Ahead/behind is against the last fetch; nothing here asks the network."
          }
        >
          {g.error !== null ? (
            <p className="pnl-neg">{g.error}</p>
          ) : (
            <dl className="system-dl">
              <dt>branch</dt>
              <dd>
                {g.branch}
                {g.upstream !== null && <span className="muted"> → {g.upstream}</span>}
              </dd>
              <dt>head</dt>
              <dd>
                <code>{g.head}</code> {g.headSubject} <span className="muted">({agoIso(g.headAt)} ago)</span>
              </dd>
              <dt>sync</dt>
              <dd className={g.ahead !== null && g.ahead > 0 ? "pnl-neg" : ""}>
                {g.ahead === null ? "no upstream" : `${String(g.ahead)} ahead · ${String(g.behind)} behind`}
                {g.ahead !== null && g.ahead > 0 && " (unpushed)"}
              </dd>
              <dt>working tree</dt>
              <dd className={g.dirtyFiles !== null && g.dirtyFiles > 0 ? "pnl-neg" : ""}>
                {g.dirtyFiles === 0 ? "clean" : `${String(g.dirtyFiles)} uncommitted file(s)`}
              </dd>
            </dl>
          )}
        </SysCard>
        <SysCard title="python packages">
          <div className="table-scroll">
            <table className="data-table">
              <tbody>
                {Object.entries(r.python.packages).map(([k, v]) => (
                  <tr key={k}>
                    <td>{k}</td>
                    <td className={v === null ? "muted" : ""}>{v ?? "not installed"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SysCard>
      </Section>

      <Section concept="risk" tag="processes" question="Is anything running older code?">
        <SysCard
          wide
          title={`processes · ${stale.length === 0 ? "all current" : `${String(stale.length)} running older code`}`}
          note="A process loads its code when it starts, so one whose packages' source changed on disk after that runs the older code until it restarts. Judged by the files, not by commits: committing after a restart changes nothing. The console runs its build, so for it the comparison is with the build it started on."
        >
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>process</th>
                  <th>started</th>
                  <th>code</th>
                  <th>code last changed</th>
                  <th>newest commit</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {data.processes.map((p) => (
                  <tr key={p.name}>
                    <td>{p.name}</td>
                    <td className="muted" title={et(p.startedAt)}>
                      {p.startedAt !== null ? `${agoIso(p.startedAt)} ago` : "—"}
                    </td>
                    <td className="muted">{p.packages.map((x) => x.replace("packages/", "")).join(" + ")}</td>
                    <td className="muted" title={p.codeChangedFile ?? undefined}>
                      {p.codeChangedAt !== null ? `${agoIso(p.codeChangedAt)} ago` : "—"}
                    </td>
                    <td className="muted">
                      {p.latestCommit !== null ? (
                        <>
                          <code>{p.latestCommit}</code> {agoIso(p.latestCommitAt)} ago
                        </>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td>
                      {p.stale === null ? (
                        <span className="muted">—</span>
                      ) : p.stale ? (
                        <span className="chip chip-warn">restart to update</span>
                      ) : (
                        <span className="chip chip-ok">current</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SysCard>
      </Section>
    </div>
  );
}

// --------------------------------------------------------------------------- logs

const LOG_LEVELS = ["ALL", "CRITICAL", "WARN", "INFO", "NOTIFY", "OK"] as const;
const LOG_LIMITS = ["100", "250", "1000"] as const;

export function LogsTab() {
  const [source, setSource] = useState<string>("");
  const [level, setLevel] = useState<(typeof LOG_LEVELS)[number]>("ALL");
  const [limit, setLimit] = useState<(typeof LOG_LIMITS)[number]>("250");
  const { data: sources } = useLogSources();
  const { data } = useLogs(source === "" ? null : source, Number(limit));
  const lines = (data?.lines ?? []).filter((l) => {
    if (level === "ALL") return true;
    if (level === "CRITICAL") return l.level === "CRITICAL" || l.level === "ERROR";
    if (level === "WARN") return l.level === "WARN" || l.level === "WARNING";
    return l.level === level;
  });
  const filter = useFilterPanel({
    parts: [source === "" ? "merged logs" : source, `last ${limit}`, level === "ALL" ? "every level" : level.toLowerCase()],
    note: `${String(lines.length)} lines`,
    changed: (source !== "" ? 1 : 0) + (limit !== "250" ? 1 : 0) + (level !== "ALL" ? 1 : 0),
    reset: () => {
      setSource("");
      setLimit("250");
      setLevel("ALL");
    },
    children: (
      <>
        <FilterGroup title="source">
          <select className="chip review-session-select" value={source} onChange={(e) => setSource(e.target.value)} aria-label="log source">
            <option value="">merged: watchdog · notify · trading loops</option>
            {sources?.sources.map((s) => (
              <option key={s.id} value={s.id} disabled={!s.exists}>
                {s.id}
                {s.exists ? "" : " (no file)"}
              </option>
            ))}
          </select>
        </FilterGroup>
        <FilterGroup title="lines">
          <Toggle value={limit} options={LOG_LIMITS} onChange={setLimit} label="line count" />
        </FilterGroup>
        <FilterGroup title="level">
          <Toggle value={level} options={LOG_LEVELS} onChange={setLevel} label="log level filter" />
        </FilterGroup>
      </>
    ),
  });
  return (
    <div className="pf-layout">
      <Section concept="live" tag="log" question="What has the suite logged?">
        <SysCard
          title="logs"
          wide
          filter={filter}
          note="Newest first. Times are converted to ET from whatever each writer used (UTC, ET, or this machine's local time)."
        >
          {data === undefined ? (
            <CardWait shape="lines" rows={8} />
          ) : lines.length === 0 ? (
            <p className="muted">no log lines found</p>
          ) : (
            <div className="system-log">
              {[...lines].reverse().map((l, i) => (
                <div key={i} className="log-line">
                  <span className={`log-level lvl-${l.level}`}>{l.level}</span>
                  <span className="log-source">{l.source}</span>
                  <span className="log-text" title={l.text}>
                    <span className="muted">{l.ts !== null ? `${et(l.ts).replace(" ET", "")} ` : ""}</span>
                    {l.text}
                  </span>
                </div>
              ))}
            </div>
          )}
        </SysCard>
      </Section>
    </div>
  );
}
