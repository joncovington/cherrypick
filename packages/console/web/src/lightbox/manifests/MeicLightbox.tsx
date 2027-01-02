import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { MeicArmPage } from "../../pages/Meic/MeicArmPage";
import { meicArmHref } from "../../lib/meicArms";
import { useQuery } from "@tanstack/react-query";
import { meicSetApartGroup, type TradingMode } from "@console/shared";
import { useMeic, getJson } from "../../lib/api";
import { useMode } from "../../lib/useMode";
import { ModeToggle } from "../../components/ModeToggle";
import { PaperLiveBadge } from "../../components/shell/PaperLiveBadge";
import { Card, DataCard, fmtMoney, fmtPct } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { Tile } from "../../components/performance/Tile";
import { TileGrid } from "../../components/performance/TileGrid";
import { ScopeSelect, EraSelect, LoopPill } from "../../components/ScopeBar";
import { ArmSelect } from "../../components/ArmSelect";
import { ModuleIntegrityStrip } from "../../components/ModuleIntegrityStrip";
import { MeicSessionsTab } from "../../pages/Meic/MeicSessions";
import { MeicRegimeTab } from "../../pages/Meic/MeicRegime";
import { MeicExitsTab } from "../../pages/Meic/MeicExitsTab";
import { MeicAttemptsTab } from "../../pages/Meic/MeicAttempts";
import { MeicForestTab } from "../../pages/Meic/MeicForest";
import { MeicArmsTab } from "../../pages/Meic/MeicArms";
import { MeicRecordTab } from "../../pages/Meic/MeicRecord";
import { stepDay } from "../../lib/stepDay";
import { MeicSummary, useMeicHref, type MeicHeadProps } from "../../pages/Meic/SummarySlide";
import { MeicClosedTrades } from "../../pages/Meic/MeicClosedTrades";
import { MeicPositionsTab } from "../../pages/Meic/MeicPositions";
import type { MeicScope } from "../../pages/Meic/MeicTables";
import { MeicChangesTab } from "../../pages/Meic/MeicChanges";
import { MeicHelpTab } from "../../pages/Meic/MeicHelp";
import { MeicCostsTab } from "../../pages/Meic/MeicCosts";
import { MeicReportTab } from "../../pages/Meic/MeicReport";
import { ModuleFrame } from "../ModuleFrame";
import { MEIC_SLIDES, type MeicSlideId } from "../navGroups";
import type { SlideDef } from "../types";
import { fmtIvr } from "../../lib/format";

interface MeicAnalytics {
  exitReasons: Array<{ reason: string; count: number }>;
  feeDrag: { credit: number; fees: number; settlementFees: number | null; netPnl: number | null; dragPct: number | null };
}

interface MeicScopeData {
  symbols: string[];
  arms: string[];
  liveArm: string | null;
  liveSymbol: string | null;
  armStats: Array<{ arm: string; trades: number; sessions: number }>;
  symbolStats: Array<{ symbol: string; trades: number; sessions: number }>;
  eras: Array<{ era: string; trades: number }>;
  currentEra: string;
}

interface LoopStatus {
  state: "live" | "idle" | "no-data";
  lastLoopAt: string | null;
  ageSeconds: number | null;
  action: string | null;
  ivRank: number | null;
  underlyingPrice: number | null;
  sessionQuality: string | null;
}

/** The live arm and symbol the page opens on: the configured ones where the ledger has them, else the
 *  busiest. Pure so the rule is pinned without a DOM. */
export function liveScopeDefaults(
  scope: Pick<MeicScopeData, "arms" | "symbols" | "liveArm" | "liveSymbol" | "armStats" | "symbolStats"> | undefined,
): { arm: string | null; symbol: string | null } {
  if (scope === undefined) return { arm: null, symbol: null };
  const pick = (cfg: string | null, all: string[], busiest: string | undefined) =>
    cfg !== null && all.includes(cfg) ? cfg : (busiest ?? all[0] ?? null);
  return {
    arm: pick(scope.liveArm, scope.arms, scope.armStats[0]?.arm),
    symbol: pick(scope.liveSymbol, scope.symbols, scope.symbolStats[0]?.symbol),
  };
}

/** Below this many sessions a live arm's figures are thin. */
const FEW_SESSIONS = 20;

function LiveScopeCounts({ scope, arm, symbol }: { scope: MeicScopeData | undefined; arm: string | null; symbol: string | null }) {
  const a = scope?.armStats.find((s) => s.arm === arm);
  const s = scope?.symbolStats.find((t) => t.symbol === symbol);
  if (a === undefined && s === undefined) return null;
  const text = (n: { trades: number; sessions: number }) => `${String(n.trades)} trades, ${String(n.sessions)} sessions`;
  return (
    <>
      {a !== undefined && (
        <span className="chip" title={`${arm ?? ""}: live trades and sessions in this era`}>
          {text(a)}
          {a.sessions < FEW_SESSIONS ? " (few sessions)" : ""}
        </span>
      )}
      {s !== undefined && a === undefined && <span className="chip">{text(s)}</span>}
    </>
  );
}

const MEIC_LABEL = Object.fromEntries(MEIC_SLIDES.map((s) => [s.id, s.label])) as Record<MeicSlideId, string>;

function scopeQuery(mode: TradingMode, symbol: string | null, profile: string | null, era: string | null): string {
  const p = new URLSearchParams({ mode });
  if (symbol !== null) p.set("symbol", symbol);
  if (profile !== null) p.set("profile", profile);
  if (era !== null) p.set("era", era);
  return p.toString();
}

function useMeicAnalytics(mode: TradingMode, symbol: string | null, profile: string | null, era: string | null) {
  return useQuery<MeicAnalytics>({
    queryKey: ["meic-analytics", mode, symbol, profile, era],
    queryFn: async () => {
      return getJson<MeicAnalytics>(`/api/meic/analytics?${scopeQuery(mode, symbol, profile, era)}`);
    },
    refetchInterval: 30_000,
  });
}

/**
 * MEIC on the module frame (2026-09-25): a left rail of pages rather than a carousel of slides, and
 * nothing on the surface opens an overlay — every card links to a page the rail also reaches. The
 * tab names and their groups are declared in `navGroups.ts` (`MEIC_SLIDES`), where the reasons for
 * the three renames are written down.
 */
/** The sessions the header's select offers: the newest 20 with a close, and ahead of them the day it
 *  names where that is not one of them (a day opened from the sessions calendar can be older, or one
 *  that closed nothing), so the select never reads a day it does not show. */
export function sessionChoices(day: string | null, newest: string[]): string[] {
  return day !== null && !newest.includes(day) ? [day, ...newest] : newest;
}

export function MeicLightbox({ slide }: { slide: string }) {
  const [pageMode, setMode] = useMode();
  // The changes and help tabs are about the paper arms alone, so they read paper whatever the page is on.
  const mode: TradingMode = slide === "changes" || slide === "guide" ? "paper" : pageMode;
  // The help tab reads no session and no filter, so its header holds none.
  const help = slide === "guide";
  const [symbolSel, setSymbol] = useState<string | null>(null);
  const [profileSel, setProfile] = useState<string | null>(null);
  const [era, setEra] = useState<string | null>(null);
  const [day, setDay] = useState<string | null>(null);
  // `/meic/arm/<name>`: the arms tab is that arm's page.
  const armPage = useParams()["name"] ?? null;
  const navigate = useNavigate();
  const meicHref = useMeicHref();
  // The arms board shows every arm of the paper ledger, so its arm picker opens an arm's page. Live is
  // read an arm at a time, there as everywhere.
  const board = slide === "arms" && armPage === null && mode === "paper";
  // These tabs list every paper arm themselves, which is where their arm is picked.
  const listed =
    ["forest", "attempts", "positions", "exits", "performance", "report", "costs", "changes"].includes(slide) && mode === "paper";

  const scope = useQuery<MeicScopeData>({
    queryKey: ["meic-scope", mode, era],
    queryFn: async () => (await fetch(`/api/meic/scope?mode=${mode}${era !== null ? `&era=${era}` : ""}`)).json() as Promise<MeicScopeData>,
    staleTime: 300_000,
  });
  useEffect(() => {
    const data = scope.data;
    if (data === undefined) return;
    if (symbolSel !== null && !data.symbols.includes(symbolSel)) setSymbol(null);
    if (profileSel !== null && !data.arms.includes(profileSel)) setProfile(null);
  }, [scope.data, symbolSel, profileSel]);
  // Live results are read per arm and per symbol, never pooled: the pick defaults to the configured live
  // arm and symbol (else the one with most trades), and there is no all option to widen it.
  const liveDefaults = mode === "live" ? liveScopeDefaults(scope.data) : null;
  const symbol = symbolSel ?? liveDefaults?.symbol ?? null;
  // An arm's page reads that arm, whatever the other tabs are on.
  const profile = armPage ?? profileSel ?? liveDefaults?.arm ?? null;

  const loop = useQuery<LoopStatus>({
    queryKey: ["meic-loop", mode, symbol],
    queryFn: async () => (await fetch(`/api/meic/loop?${scopeQuery(mode, symbol, null, null)}`)).json() as Promise<LoopStatus>,
    refetchInterval: 30_000,
  });

  const erasPresent = scope.data?.eras ?? [];
  const defaultEra =
    scope.data === undefined
      ? undefined
      : erasPresent.some((e) => e.era === scope.data?.currentEra)
        ? scope.data.currentEra
        : (erasPresent[erasPresent.length - 1]?.era ?? scope.data.currentEra);
  const activeEra = era ?? defaultEra;
  const resolvedEra = era ?? defaultEra ?? null;
  // The default era comes with the scope read: until it answers, a read would be for the wrong one. An
  // era picked in the header is known already, and a scope read that failed resolves none.
  const eraKnown = resolvedEra !== null || !scope.isPending;

  // The frame's own read: the session list for the day select and the integrity strip. One row of
  // the positions view -- the same query key the session tab's position count uses.
  const { data, dataUpdatedAt } = useMeic(mode, {
    day,
    symbol,
    profile,
    era: resolvedEra,
    view: "positions",
    outcome: "all",
    reason: null,
    search: "",
    limit: 1,
    offset: 0,
  });
  const analytics = useMeicAnalytics(mode, symbol, profile, era);
  const a = analytics.data;
  const l = loop.data;
  const eras = scope.data?.eras ?? [];
  const activeEraCount = eras.find((e) => e.era === activeEra)?.trades ?? 0;
  const otherEraCount = eras.reduce((s, e) => s + e.trades, 0) - activeEraCount;
  const emptyEra = era !== "ALL" && eras.length > 0 && activeEraCount === 0 && otherEraCount > 0;

  const scopeArgs: MeicScope = { day, symbol, profile, era: resolvedEra };
  // The attempts cards take the arm/symbol/era scope too, so the header's dropdowns narrow this page
  // the way they already narrow the session, forest, history and calibration slides. The shared
  // attempts transport spells the arm `arm` (MEIC's own scope calls it `profile`).
  const attemptsScope = { arm: profile, symbol, era: resolvedEra, ready: eraKnown };
  const reasons = (a?.exitReasons ?? []).map((r) => r.reason);
  const choices = sessionChoices(
    day,
    (data?.summaries ?? []).map((sm) => sm.summaryDate),
  );
  // The today tab's head card and the header of every other tab hold the same pickers.
  const pickers = (
    <>
      <ScopeSelect
        label="symbol"
        value={symbol}
        options={scope.data?.symbols}
        onChange={setSymbol}
        allLabel={mode === "live" ? null : "all symbols"}
      />
      {!listed && (
        <ArmSelect
          module="meic"
          label="arm"
          value={armPage ?? (board ? null : profile)}
          // An arm that has not traded yet is not in the ledger, and its page still names it.
          options={
            armPage !== null && scope.data !== undefined && !scope.data.arms.includes(armPage)
              ? [...scope.data.arms, armPage]
              : scope.data?.arms
          }
          allLabel={mode === "live" ? null : board ? "open an arm" : "all arms"}
          // On the board and an arm's page the picker opens an arm's page; elsewhere it narrows the tab.
          onChange={(v) => (armPage !== null || board ? navigate(meicHref(v === null ? "/meic/arms" : meicArmHref(v))) : setProfile(v))}
        />
      )}
      {mode === "live" && <LiveScopeCounts scope={scope.data} arm={profile} symbol={symbol} />}
      <EraSelect value={era} eras={scope.data?.eras} currentEra={scope.data?.currentEra} onChange={setEra} />
      {l?.ivRank != null && <span className="chip">IV rank {fmtIvr(l.ivRank)}</span>}
      {l?.underlyingPrice != null && <span className="chip">{l.underlyingPrice.toFixed(2)}</span>}
    </>
  );
  const integrity = <ModuleIntegrityStrip integrity={data?.integrity} collapseKey="meic-integrity" updatedAt={dataUpdatedAt} />;
  const integrityAttention = (data?.integrity?.measurementBreaks.length ?? 0) > 0 || (data?.integrity?.schemaDrift.length ?? 0) > 0;

  const head: MeicHeadProps = {
    mode,
    onMode: setMode,
    day,
    onDay: setDay,
    sessions: choices,
    session: data?.session ?? null,
    pickers,
    integrity,
    integrityAttention,
    onDayStep: (delta) => {
      // The walk lives in lib/stepDay.ts as a pure function — the summaries list cannot hold
      // the current day between the first entry and the roll-up, and the session sits one
      // past its newest end. A null return means "latest session", a value the header's
      // select actually offers.
      // The days the select offers, so a day opened from the sessions calendar keeps its place.
      if (choices.length === 0) return;
      const current = day ?? data?.session ?? null;
      if (current === null) return;
      const next = stepDay(choices, current, data?.session ?? null, delta);
      if (next !== current) setDay(next);
    },
  };

  // The page's session is every tab's, so the one opened reads this day, of the same ledger.
  const openDay = (date: string, tab: string) => {
    setDay(date);
    navigate(`/meic/${tab}?mode=${mode}`);
  };

  const slides: Array<SlideDef & { id: MeicSlideId }> = [
    {
      // Trade summary — the one-read slide (readers/meic.ts, "The summary slide's one read").
      // Scope, mode and session are the page's own state, set here from the slide's head card and on
      // every other tab from the header, so every tab still names one day.
      id: "summary",
      label: MEIC_LABEL.summary,
      ownControls: true,
      render: () => <MeicSummary {...head} scope={scopeArgs} />,
    },
    {
      id: "arms",
      label: MEIC_LABEL.arms,
      ownControls: true,
      render: () =>
        armPage !== null ? (
          <MeicArmPage
            key={`${mode}|${armPage}`}
            {...head}
            name={armPage}
            scope={scopeArgs}
            usualEra={era === null || era === defaultEra}
            ready={eraKnown}
            onArm={setProfile}
            onSymbol={setSymbol}
            onOpen={openDay}
          />
        ) : (
          <MeicArmsTab
            {...head}
            scope={board ? { ...scopeArgs, profile: null } : scopeArgs}
            attemptsScope={board ? { ...attemptsScope, arm: null } : attemptsScope}
          />
        ),
    },
    {
      id: "forest",
      label: MEIC_LABEL.forest,
      ownControls: true,
      render: () => (
        <MeicForestTab
          key={mode}
          {...head}
          scope={listed ? { ...scopeArgs, profile: null } : scopeArgs}
          attemptsScope={listed ? { ...attemptsScope, arm: null } : attemptsScope}
          arm={profile}
          onArm={setProfile}
        />
      ),
    },
    {
      id: "attempts",
      label: MEIC_LABEL.attempts,
      ownControls: true,
      render: () => (
        <MeicAttemptsTab
          key={mode}
          {...head}
          attemptsScope={listed ? { ...attemptsScope, arm: null } : attemptsScope}
          arm={profile}
          onArm={setProfile}
        />
      ),
    },
    {
      id: "exits",
      label: MEIC_LABEL.exits,
      ownControls: true,
      render: () => <MeicExitsTab key={mode} {...head} scope={scopeArgs} onArm={setProfile} ready={eraKnown} />,
    },
    {
      id: "regime",
      label: MEIC_LABEL.regime,
      ownControls: true,
      render: () => (
        <MeicRegimeTab key={mode} {...head} arm={mode === "paper" ? profile : null} onArm={mode === "paper" ? setProfile : null} />
      ),
    },
    {
      id: "performance",
      label: MEIC_LABEL.performance,
      ownControls: true,
      render: () => <MeicRecordTab key={mode} {...head} scope={scopeArgs} onArm={setProfile} ready={eraKnown} />,
    },
    {
      id: "report",
      label: MEIC_LABEL.report,
      ownControls: true,
      render: () => <MeicReportTab key={mode} {...head} scope={scopeArgs} onArm={setProfile} ready={eraKnown} />,
    },
    {
      id: "costs",
      label: MEIC_LABEL.costs,
      ownControls: true,
      render: () => <MeicCostsTab key={mode} {...head} scope={scopeArgs} onArm={setProfile} ready={eraKnown} />,
    },
    {
      id: "changes",
      label: MEIC_LABEL.changes,
      ownControls: true,
      render: () => <MeicChangesTab {...head} scope={scopeArgs} onArm={setProfile} ready={eraKnown} />,
    },
    {
      id: "positions",
      label: MEIC_LABEL.positions,
      ownControls: true,
      render: () => (
        <MeicPositionsTab
          key={mode}
          {...head}
          scope={listed ? { ...scopeArgs, profile: null } : scopeArgs}
          arm={listed ? profile : null}
          ready={eraKnown}
        />
      ),
    },
    {
      id: "history",
      label: MEIC_LABEL.history,
      ownControls: true,
      render: () => <MeicClosedTrades {...head} scope={scopeArgs} reasons={reasons} ready={eraKnown} />,
    },
    {
      id: "sessions",
      label: MEIC_LABEL.sessions,
      ownControls: true,
      render: () => (
        <MeicSessionsTab
          {...head}
          scope={scopeArgs}
          ready={eraKnown}
          apart={profile === null && (scope.data?.arms ?? []).some((arm) => meicSetApartGroup(arm) !== null)}
          onOpen={openDay}
        />
      ),
    },
    {
      id: "guide",
      label: MEIC_LABEL.guide,
      render: () => <MeicHelpTab arm={profile} onArm={setProfile} />,
    },
  ];

  // The tabs whose head card holds the controls carry the mode there, so the header's chips are plain.
  const ownControls = slides.find((s) => s.id === slide)?.ownControls === true;

  return (
    <ModuleFrame
      module="meic"
      slide={slide}
      slides={slides}
      leaf={armPage === null ? undefined : { name: armPage, back: meicHref("/meic/arms") }}
      badge={
        help || (ownControls && (mode === "paper" || slide === "regime")) ? (
          <span className="chip">paper</span>
        ) : (
          <PaperLiveBadge mode={mode} />
        )
      }
      session={help ? null : (data?.session ?? null)}
      loopPill={
        help ? undefined : (
          <LoopPill
            state={l?.state}
            ageSeconds={l?.ageSeconds}
            plain={ownControls}
            detail={l?.lastLoopAt !== null && l !== undefined ? `last loop ${l.lastLoopAt} · ${l.action ?? ""}` : undefined}
          />
        )
      }
      headerControls={
        help ? undefined : (
          <>
            {(data?.summaries.length ?? 0) > 0 && (
              <select
                className="chip review-session-select"
                value={day ?? ""}
                onChange={(e) => setDay(e.target.value === "" ? null : e.target.value)}
                aria-label="session"
                title="Governs every page with a session in it -- session, forest, attempts, positions and history -- so no two can describe different days side by side."
              >
                <option value="">latest session{day === null && data?.session != null ? ` (${data.session})` : ""}</option>
                {choices.map((d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))}
              </select>
            )}
            {pickers}
            <ModeToggle mode={mode} onChange={setMode} />
          </>
        )
      }
      persistentTop={
        emptyEra ? (
          <div className="lb-persistent">
            <p className="stale-note">
              No trades in era <strong>{activeEra}</strong> for this {mode} store — {otherEraCount} sit in earlier eras, which the module
              treats as shakedown data rather than evidence.{" "}
              <button type="button" className="link-button" onClick={() => setEra("ALL")}>
                show every era
              </button>
            </p>
          </div>
        ) : undefined
      }
      integrity={integrity}
      integrityAttention={integrityAttention}
    />
  );
}
