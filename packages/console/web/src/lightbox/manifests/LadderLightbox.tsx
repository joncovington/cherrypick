import { Navigate, useParams, useSearchParams } from "react-router-dom";
import { ModeToggle } from "../../components/ModeToggle";
import { useMode } from "../../lib/useMode";
import { useLadder, useLadderLive, useLadderLiveStatus } from "../../lib/api";
import { PaperLiveBadge } from "../../components/shell/PaperLiveBadge";
import { useEffect, useState } from "react";
import { LoopPill } from "../../components/ScopeBar";
import { LadderSoldHead, LadderSoldTab } from "../../pages/Ladder/LadderSold";
import { LiveModeBadge } from "../../pages/Ladder/LadderLive";
import { LadderHelp, LadderHelpHead } from "../../pages/Ladder/LadderHelp";
import { armWords } from "../../lib/ladderWords";
import { LOGIN_PARAM, ofLogin, useLadderLogin } from "../../lib/ladderLogin";
import { UnknownAccount } from "../../pages/Ladder/LadderHead";
import { LadderArmHead, LadderArmPage } from "../../pages/Ladder/LadderArmPage";
import { LadderArmsHead, LadderArmsTab } from "../../pages/Ladder/LadderArmsTab";
import { LadderChangesHead, LadderChangesTab } from "../../pages/Ladder/LadderChangesTab";
import { LadderCostsHead, LadderCostsTab } from "../../pages/Ladder/LadderCostsTab";
import { LadderDecisionsHead, LadderDecisionsTab } from "../../pages/Ladder/LadderDecisionsTab";
import { LadderPerformanceHead, LadderPerformanceTab } from "../../pages/Ladder/LadderPerformanceTab";
import { LadderLotsHead, LadderLotsTab } from "../../pages/Ladder/LadderLots";
import { LadderTodayHead, LadderTodayTab } from "../../pages/Ladder/LadderToday";
import { ModuleFrame } from "../ModuleFrame";
import { LADDER_SLIDES, type LadderSlideId } from "../navGroups";
import type { SlideDef } from "../types";

const LABEL = Object.fromEntries(LADDER_SLIDES.map((s) => [s.id, s.label])) as Record<LadderSlideId, string>;

/** The paper loop ticks about once per minute inside its hours; a few minutes without one is idle. */
const LIVE_WITHIN_SECONDS = 300;

/**
 * ladder (the share dip ladder on leveraged index funds: a paper book, and a live view that only reads), on the module frame. The ledger read
 * (`/api/ladder`) feeds the loop's last tick; the module's own CLI answers feed each tab. The loop gates its own hours, so an idle
 * loop pill overnight is the design.
 *
 * Paper by default, with the live path behind the page's paper/live selector (`?mode=live`), as on the
 * other modules that have one. Live swaps every tab but help, which is the same in either mode, for the live loop's own cards and ledger;
 * the selector changes what is shown and nothing else. The old `live` tab is today in live mode.
 */
export function LadderLightbox({ slide }: { slide: string }) {
  if (slide === "live") return <ToLiveToday />;
  return <LadderFrame slide={slide} />;
}

/** Today in live mode, on the account the old address named. */
export const liveTodayAddress = (login: string | null): string => ofLogin("/ladder/summary?mode=live", login);

function ToLiveToday() {
  return <Navigate to={liveTodayAddress(useSearchParams()[0].get(LOGIN_PARAM))} replace />;
}

function LadderFrame({ slide }: { slide: string }) {
  const [mode, setMode] = useMode();
  // `/<module>/arm/<name>`: the arm's own page.
  const armPage = useParams()["name"] ?? null;
  const { data } = useLadder();
  // The arm picked on today, open lots, history, decisions, performance and changes: null, the default, is live's paper twin.
  const [arm, setArm] = useState<string | null>(null);
  useEffect(() => {
    if (arm !== null && data !== undefined && !data.arms.some((a) => a.arm === arm)) setArm(null);
  }, [arm, data]);
  // An arm's own page picks its arm, so a tab opened from there opens on it.
  useEffect(() => {
    if (armPage !== null) setArm(armPage);
  }, [armPage]);
  const live = useLadderLive();
  const liveStatus = useLadderLiveStatus();
  // The pill follows the selector: live shows the LIVE loop's last tick (its own ledger), never the paper loop's.
  const onLive = mode === "live";
  // An account that has never answered draws nothing: its tabs would wait for ever.
  const login = useLadderLogin();
  const unread = onLive && login !== null && live.isError && live.data === undefined ? live.error.message : null;
  const pillSource = onLive ? live.data : data;
  const iteration = pillSource?.lastIteration ?? null;
  const loopState = iteration === null ? "no-data" : iteration.ageSeconds < LIVE_WITHIN_SECONDS ? "live" : "idle";

  const slides: Array<SlideDef & { id: LadderSlideId }> = [
    {
      id: "summary",
      label: LABEL.summary,
      head: () => <LadderTodayHead mode={mode} onMode={setMode} arm={arm} />,
      render: () => <LadderTodayTab mode={mode} arm={arm} onArm={setArm} />,
    },
    {
      id: "positions",
      label: LABEL.positions,
      head: () => <LadderLotsHead mode={mode} onMode={setMode} />,
      render: () => <LadderLotsTab mode={mode} arm={arm} onArm={setArm} />,
    },
    {
      id: "history",
      label: LABEL.history,
      head: () => <LadderSoldHead mode={mode} onMode={setMode} />,
      render: () => <LadderSoldTab mode={mode} arm={arm} onArm={setArm} />,
    },
    {
      id: "arms",
      label: LABEL.arms,
      head: () => (armPage !== null ? <LadderArmHead name={armPage} /> : <LadderArmsHead mode={mode} onMode={setMode} />),
      render: () => (armPage !== null ? <LadderArmPage key={armPage} name={armPage} /> : <LadderArmsTab mode={mode} />),
    },
    {
      id: "decisions",
      label: LABEL.decisions,
      head: () => <LadderDecisionsHead mode={mode} onMode={setMode} arm={arm} />,
      render: () => <LadderDecisionsTab mode={mode} arm={arm} onArm={setArm} />,
    },
    {
      id: "performance",
      label: LABEL.performance,
      head: () => <LadderPerformanceHead mode={mode} onMode={setMode} />,
      render: () => <LadderPerformanceTab mode={mode} arm={arm} onArm={setArm} />,
    },
    {
      id: "costs",
      label: LABEL.costs,
      head: () => <LadderCostsHead mode={mode} onMode={setMode} />,
      render: () => <LadderCostsTab mode={mode} />,
    },
    {
      id: "changes",
      label: LABEL.changes,
      head: () => <LadderChangesHead mode={mode} onMode={setMode} />,
      render: () => <LadderChangesTab mode={mode} arm={arm} onArm={setArm} />,
    },
    {
      id: "guide",
      label: LABEL.guide,
      head: () => <LadderHelpHead mode={mode} onMode={setMode} />,
      render: () => <LadderHelp />,
    },
  ];

  return (
    <ModuleFrame
      module="ladder"
      slide={slide}
      slides={
        unread === null
          ? slides
          : slides.map((s) => (s.id === "guide" ? s : { ...s, render: () => <UnknownAccount login={login!} error={unread} /> }))
      }
      leaf={armPage === null ? undefined : { name: armWords(armPage), back: "/ladder/arms?mode=paper" }}
      headerControls={<ModeToggle mode={mode} onChange={setMode} />}
      badge={onLive ? <LiveModeBadge status={liveStatus.data} /> : <PaperLiveBadge mode="paper" />}
      loopPill={
        <LoopPill
          state={pillSource === undefined ? undefined : loopState}
          ageSeconds={iteration?.ageSeconds ?? null}
          detail={
            iteration === null
              ? onLive
                ? "no live loop iterations recorded"
                : "no loop iterations recorded"
              : `${onLive ? "live loop · " : ""}${iteration.phase} · ${iteration.status}`
          }
        />
      }
      session={onLive ? null : (data?.session ?? null)}
      integrityAttention={(data?.measurementBreaks.length ?? 0) > 0}
    />
  );
}
