import { useEffect, useRef, useState } from "react";
import type { AlertDaemonHealth, DeskLiveness, MorningPhase, WatchdogSnapshot } from "@console/shared";
import { useAlertDaemon, useDesk, useMorningReport, useOverview, useStatus, useUniverseAge } from "../../lib/api";
import { ageLabel } from "../../lib/format";
import { useFeaturesFailure } from "../../lib/useFeatures";
import { usePopover } from "../../lib/useModalDialog";
import { useWsState } from "../../lib/useQuote";
import { ModuleChipLink } from "../ModuleLink";

/**
 * The left of the top bar, on every page: the systems and jobs in error or warning, errors first, and
 * nothing at all for one that is well, idle or still loading. So an empty space here is the good reading,
 * and anything in it is worth a look. The bar shows as many as it has room for (styles.css: three, two on
 * a tablet, one on a phone) and folds the rest behind a count that opens the whole list.
 */
export interface Problem {
  key: string;
  tone: "error" | "warn";
  text: string;
  /** What it means and what to do: the hover, and the list's second line. */
  detail: string | null;
  /** The producer whose page it links to, where it has one. */
  module?: string;
}

export interface ProblemInput {
  apiUnreachable: boolean;
  dxlink: string;
  readOnlyCredential: boolean;
  liveness: DeskLiveness[];
  featuresFailure: string | null;
  watchdog: Pick<WatchdogSnapshot, "overall" | "ageSeconds"> | undefined;
  morning: MorningPhase | null;
  universe: string[];
  alertDaemon: AlertDaemonHealth | null;
}

const RESTART =
  "restart: python -m cherrypick.flies.alert_daemon --stop, then pythonw -m cherrypick.flies.alert_daemon (or re-run /live-flies-start)";

function ago(seconds: number | null): string {
  if (seconds === null) return "never";
  if (seconds < 90) return `${String(seconds)}s ago`;
  if (seconds < 5400) return `${String(Math.round(seconds / 60))}m ago`;
  return `${String(Math.round(seconds / 3600))}h ago`;
}

/**
 * The flies order-alert daemon, when it is stale or down. Never an error: it only makes fills get noticed
 * sooner, and without it the loop still confirms them on its own poll. Off is the usual state and no
 * problem: nothing expects it unless flies is armed.
 */
function daemonProblem(health: AlertDaemonHealth | null): Problem[] {
  if (health === null || (health.state !== "stale" && health.state !== "down")) return [];
  const beat = ago(health.ageSeconds);
  const late = `Fills are still confirmed by the loop's own poll, just later. ${RESTART}`;
  const stale = health.state === "stale";
  return [
    {
      key: "alert-daemon",
      tone: "warn",
      text: stale ? `alert daemon stale, ${beat}` : "alert daemon down",
      detail: stale
        ? `the process is alive but its last heartbeat was ${beat}: the broker websocket may have died silently. ${late}`
        : `not running while flies is armed for today (last heartbeat ${beat}). ${late}`,
    },
  ];
}

function morningProblem(phase: MorningPhase | null): Problem[] {
  if (phase === null || (phase.phase !== "red" && phase.phase !== "yellow")) return [];
  const gates =
    phase.gatesMeasured !== null && phase.gatesTotal !== null
      ? `, ${String(phase.gatesMet ?? 0)} of ${String(phase.gatesTotal)} measured gates met`
      : "";
  return [
    {
      key: "morning",
      tone: phase.phase === "red" ? "error" : "warn",
      text: `morning ${phase.phase.toUpperCase()}${gates}`,
      detail: phase.reason,
    },
  ];
}

/** Every reading in error or warning, errors first, each kind in the order written here. */
export function listProblems(p: ProblemInput): Problem[] {
  const all: Problem[] = [];
  if (p.apiUnreachable) all.push({ key: "api", tone: "error", text: "console API unreachable", detail: null });
  if (p.dxlink === "error") {
    all.push({
      key: "dxlink",
      tone: "error",
      text: "dxlink error",
      detail: "The console's own live-quote session failed. Pages fall back to the shared stream cache.",
    });
  }
  if (p.readOnlyCredential) {
    all.push({
      key: "credential",
      tone: "warn",
      text: "read-only credential",
      detail:
        "the suite credential's refresh token is read-only — broker dry-run validation is disabled; re-run credentials set with a trade-scoped token to enable it",
    });
  }
  for (const l of p.liveness) {
    if (l.overBy === null || l.ageSeconds === null) continue;
    all.push({
      key: `producer-${l.id}`,
      tone: "error",
      text: `${l.label} ${ageLabel(l.ageSeconds, true)}`,
      detail: `${l.kind} · quiet ${ageLabel(l.overBy)} past its limit while the market is open`,
      module: l.id,
    });
  }
  if (p.featuresFailure !== null) {
    all.push({
      key: "features",
      tone: "warn",
      text: "module switches unknown",
      detail: `The suite's on/off answer could not be read, so every module is shown, including any that are off. ${p.featuresFailure}`,
    });
  }
  if (p.watchdog?.overall && p.watchdog.overall !== "OK") {
    // The System page's own split: these two are its red findings.
    const bad = p.watchdog.overall === "CRITICAL" || p.watchdog.overall === "ERROR";
    const min = p.watchdog.ageSeconds !== null ? String(Math.round(p.watchdog.ageSeconds / 60)) : null;
    all.push({
      key: "watchdog",
      tone: bad ? "error" : "warn",
      text: `watchdog ${p.watchdog.overall}${min !== null ? `, ${min}m` : ""}`,
      detail: min !== null ? `the watchdog last ran ${min} min ago` : null,
    });
  }
  all.push(...morningProblem(p.morning));
  if (p.universe.length > 0) {
    const more = p.universe.length > 1 ? ` +${String(p.universe.length - 1)}` : "";
    all.push({ key: "universe", tone: "warn", text: `${p.universe[0]!}${more}`, detail: p.universe.join(" · ") });
  }
  all.push(...daemonProblem(p.alertDaemon));
  return [...all.filter((x) => x.tone === "error"), ...all.filter((x) => x.tone === "warn")];
}

/** How many the bar shows at each width; the stylesheet hides the rest by the same counts. */
export const SHOWN = { wide: 3, tablet: 2, phone: 1 } as const;

function ProblemText({ p }: { p: Problem }) {
  return (
    <>
      <span className="header-problem-text">{p.text}</span>
      {p.tone === "error" && " ⚠"}
    </>
  );
}

function ProblemItem({ p, title }: { p: Problem; title?: string }) {
  const cls = `header-problem header-problem-${p.tone}`;
  return p.module !== undefined ? (
    <ModuleChipLink id={p.module} className={cls} title={title}>
      <ProblemText p={p} />
    </ModuleChipLink>
  ) : (
    <span className={cls} title={title}>
      <ProblemText p={p} />
    </span>
  );
}

export function ProblemList({ problems, initiallyOpen = false }: { problems: Problem[]; initiallyOpen?: boolean }) {
  const [open, setOpen] = useState(initiallyOpen);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const n = problems.length;
  // Closed the moment nothing is left to fold, so the list neither holds the keyboard shortcuts after it is
  // gone nor opens by itself when a problem comes back.
  const folds = n > SHOWN.phone;
  usePopover(box, open && folds, () => setOpen(false), { returnTo: button });
  useEffect(() => {
    if (!folds) setOpen(false);
  }, [folds]);
  if (n === 0) return null;
  // One count for each width's own remainder; the stylesheet shows the one that applies.
  const counts = (Object.keys(SHOWN) as (keyof typeof SHOWN)[]).filter((w) => n > SHOWN[w]);
  return (
    <div className="header-problems" role="group" aria-label="problems" ref={box}>
      {problems.slice(0, SHOWN.wide).map((p) => (
        <ProblemItem key={p.key} p={p} title={p.detail ?? undefined} />
      ))}
      {counts.length > 0 && (
        <button
          ref={button}
          type="button"
          className={`header-problems-more ${counts.map((w) => `more-${w}`).join(" ")}`}
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          {counts.map((w) => (
            <span key={w} className={`more-count-${w}`}>
              +{n - SHOWN[w]} more
            </span>
          ))}
        </button>
      )}
      {open && counts.length > 0 && (
        <div
          className="header-problems-list"
          role="group"
          aria-label="needs a look"
          onClick={(e) => {
            if (e.target instanceof Element && e.target.closest("a") !== null) setOpen(false);
          }}
        >
          <strong>Needs a look</strong>
          <ul>
            {problems.map((p) => (
              <li key={p.key}>
                <ProblemItem p={p} />
                {p.detail !== null && <p>{p.detail}</p>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function HeaderProblems() {
  const ws = useWsState();
  const { data: status, isError } = useStatus();
  const problems = listProblems({
    apiUnreachable: isError,
    // The socket's own heartbeat is the fresher signal while it is open.
    dxlink: ws.socket === "open" ? ws.dxlink : (status?.dxlink ?? "disconnected"),
    readOnlyCredential: status?.credentialScope === "read",
    liveness: useDesk().data?.liveness ?? [],
    featuresFailure: useFeaturesFailure(),
    watchdog: useOverview().data?.watchdog,
    morning: useMorningReport().data?.current?.phase ?? null,
    universe: useUniverseAge().data?.problems ?? [],
    alertDaemon: useAlertDaemon().data ?? null,
  });
  return <ProblemList problems={problems} />;
}
