import { useWsState } from "../../lib/useQuote";
import { useMorningReport, useOverview, useStatus, useUniverseAge } from "../../lib/api";
import { LivenessChips } from "./LivenessChips";
import { VersionChip } from "./VersionChip";
import { useFeaturesFailure } from "../../lib/useFeatures";

const DXLINK_LABEL: Record<string, string> = {
  connected: "● dxlink connected",
  connecting: "dxlink connecting…",
  disconnected: "○ dxlink idle",
  error: "⚠ dxlink error",
};

/**
 * The status bar along the bottom of every page: the suite's health (the console's DXLink session,
 * a read-only credential, each producer's liveness against its own cadence) and the watchdog's
 * verdict, and the morning pack's phase. The session chip (market open / trading day, closed) sits
 * in the top bar beside the clock. (The SPX/XSP/QQQ/IWM quotes, the
 * module/service counts and the logs drawer went on 2026-10-01: the futures ticker carries the
 * market, and the System page the logs.)
 *
 * It began as the Overview's own bar in the no-scroll redesign (2026-09); since 2026-10-01 it is
 * the shell's, on every page, and the health chips moved down into it from the header so the top
 * bar could carry the menu and the futures ticker. The halt flag is not here: it is on the Live
 * page's header with what is armed, the two facts about live trading read together. The morning
 * phase moved here from the Overview's title row when that page was removed (2026-10-16).
 */
function phaseChipClass(phase: string): string {
  if (phase === "green") return "chip-ok";
  if (phase === "yellow") return "chip-warn";
  if (phase === "red") return "chip-missing";
  return "chip";
}

/** The morning pack's phase: the day's first verdict on the market. */
function MorningChip() {
  const phase = useMorningReport().data?.current?.phase ?? null;
  if (phase === null) return null;
  return (
    <span className={`chip ${phaseChipClass(phase.phase)}`}>
      morning {phase.phase.toUpperCase()}
      {phase.gatesMeasured !== null &&
        phase.gatesTotal !== null &&
        ` · ${String(phase.gatesMet ?? 0)} of ${String(phase.gatesTotal)} measured gates met`}
    </span>
  );
}

/** The stock universe's nightly build and its watchlist sync: shown only when one of them missed a
 *  night or the sync was refused or did not read back as sent. Quiet otherwise. */
export function UniverseAgeChip() {
  const problems = useUniverseAge().data?.problems ?? [];
  if (problems.length === 0) return null;
  return (
    <span className="chip chip-warn" title={problems.join(" · ")}>
      {problems[0]}
      {problems.length > 1 && ` +${String(problems.length - 1)}`} ⚠
    </span>
  );
}

export function StatusBar() {
  const ws = useWsState();
  const { data: status, isError: statusError } = useStatus();
  // The WS heartbeat is the fresher signal when the socket is open.
  const dxlink = ws.socket === "open" ? ws.dxlink : (status?.dxlink ?? "disconnected");
  const { data: overview } = useOverview();
  const wd = overview?.watchdog;
  const featuresFailure = useFeaturesFailure();

  return (
    <div className="statusbar-wrap">
      <div className="statusbar">
        {statusError && <span className="chip chip-missing">console API unreachable</span>}
        {status !== undefined && (
          <>
            {/* The console's OWN DXLink websocket -- separate from the shared stream cache's
                freshness (the streamer chip beside it). "idle" is the normal state when no
                browser client is watching live quotes; it connects lazily, ref-counted, and is
                not itself a fault the way "error" is. */}
            <span
              className={`chip ${dxlink === "connected" ? "chip-ok" : dxlink === "error" ? "chip-warn" : ""}`}
              title="The console opens its own DXLink session only while a page is watching live quotes. Otherwise it reads the shared stream cache (see the streamer chip) -- idle here does not mean the data is stale."
            >
              {DXLINK_LABEL[dxlink] ?? dxlink}
            </span>
            {status.credentialScope === "read" && (
              <span
                className="chip chip-warn"
                title="the suite credential's refresh token is read-only — broker dry-run validation is disabled; re-run credentials set with a trade-scoped token to enable it"
              >
                read-only credential
              </span>
            )}
          </>
        )}
        <LivenessChips />
        {featuresFailure !== null && (
          <span
            className="chip chip-warn"
            title={`The suite's on/off answer could not be read, so every module is shown, including any that are off. ${featuresFailure}`}
          >
            module switches unknown
          </span>
        )}
        {wd?.overall && (
          <span
            className={`chip ${wd.overall === "OK" ? "chip-ok" : "chip-warn"}`}
            title={wd.ageSeconds !== null ? `the watchdog last ran ${String(Math.round(wd.ageSeconds / 60))} min ago` : undefined}
          >
            watchdog {wd.overall}
            {wd.ageSeconds !== null && ` · ${Math.round(wd.ageSeconds / 60)}m`}
          </span>
        )}
        <MorningChip />
        <UniverseAgeChip />
        <VersionChip />
      </div>
    </div>
  );
}
