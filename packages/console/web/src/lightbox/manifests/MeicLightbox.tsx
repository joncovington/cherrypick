import { ChangesSlide } from "../../components/changes/ChangesSlide";
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { MeicArmPage, meicArmHref } from "../../pages/Meic/MeicArmPage";
import { ModuleCosts } from "../../components/costs/ModuleCosts";
import { useQuery } from "@tanstack/react-query";
import { meicSetApartGroup, type MeicSummaryRow, type TradingMode } from "@console/shared";
import { useMeic, getJson } from "../../lib/api";
import { useMode } from "../../lib/useMode";
import { ModeToggle } from "../../components/ModeToggle";
import { PaperLiveBadge } from "../../components/shell/PaperLiveBadge";
import { Card, DataCard, PnlCell, fmtMoney, fmtNum, fmtPct, sortRows, useSort } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { Tile } from "../../components/performance/Tile";
import { TileGrid } from "../../components/performance/TileGrid";
import { ScopeSelect, EraSelect, LoopPill } from "../../components/ScopeBar";
import { ArmSelect } from "../../components/ArmSelect";
import { ModuleIntegrityStrip } from "../../components/ModuleIntegrityStrip";
import { MeicDeepCards } from "../../pages/Meic/MeicDeepCards";
import { MeicPeriodLine, type PeriodRow } from "../../pages/Meic/MeicPeriodLine";
import { MeicDivergenceCard } from "../../pages/Meic/MeicDivergenceCard";
import { ExperimentGuideView } from "../../components/ExperimentGuide";
import { AttemptsTab } from "../../components/AttemptsTab";
import { MeicForestCard } from "../../pages/Meic/MeicForestCard";
import { MeicArmCards } from "../../pages/Meic/MeicArmCards";
import { MeicPerformanceTab } from "../../pages/Meic/MeicPerformanceTab";
import { stepDay } from "../../lib/stepDay";
import { MeicSummary, type MeicHeadProps } from "../../pages/Meic/SummarySlide";
import { MeicClosedTrades } from "../../pages/Meic/MeicClosedTrades";
import { MeicPositionsTable, type MeicScope } from "../../pages/Meic/MeicTables";
import { PerformanceSlide } from "../../components/performance/PerformanceSlide";
import { RegimeCutsTab } from "../../components/RegimeCutsTab";
import { MeicTradeReportTab } from "../../pages/Meic/MeicTradeReport";
import { ModuleFrame } from "../ModuleFrame";
import { MEIC_SLIDES, type MeicSlideId } from "../navGroups";
import type { SlideDef } from "../types";
import { fmtIvr } from "../../lib/format";

interface MeicAnalytics {
  periods: PeriodRow[];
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

/** One session in the daily summaries: its win rate and net n/r while a condor that session has no fees recorded. */
export function SessionSummaryRow({ s }: { s: MeicSummaryRow }) {
  return (
    <tr>
      <td>{s.summaryDate}</td>
      <td>{s.symbol ?? "—"}</td>
      <td>{fmtNum(s.totalEntries, 0)}</td>
      <td>{fmtNum(s.entriesFilled, 0)}</td>
      <td>{fmtNum(s.entriesStopped, 0)}</td>
      <td>{s.netPnl === null ? <span className="muted">n/r</span> : fmtNum(s.winRatePct, 1)}</td>
      <td>{s.netPnl === null ? <span className="muted">n/r</span> : <PnlCell v={s.netPnl} />}</td>
    </tr>
  );
}

export function MeicLightbox({ slide }: { slide: string }) {
  const [mode, setMode] = useMode();
  const [symbolSel, setSymbol] = useState<string | null>(null);
  const [profileSel, setProfile] = useState<string | null>(null);
  const [era, setEra] = useState<string | null>(null);
  const [day, setDay] = useState<string | null>(null);
  // `/meic/arm/<name>`: the arms tab is that arm's page.
  const armPage = useParams()["name"] ?? null;
  const navigate = useNavigate();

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
  const profile = profileSel ?? liveDefaults?.arm ?? null;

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
  const { data, isLoading, isError, dataUpdatedAt } = useMeic(mode, {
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
  const totalExits = a?.exitReasons.reduce((s, r) => s + r.count, 0) ?? 0;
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
  // The daily summaries are the newest 20 the reader returns; a sort ranks those 20, and the
  // card's title says so.
  const summarySort = useSort();
  const summaries = sortRows(data?.summaries ?? [], summarySort, {
    date: (s) => s.summaryDate,
    sym: (s) => s.symbol,
    entries: (s) => s.totalEntries,
    filled: (s) => s.entriesFilled,
    stopped: (s) => s.entriesStopped,
    win: (s) => s.winRatePct,
    net: (s) => s.netPnl,
  });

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
      <ArmSelect
        module="meic"
        label="arm"
        value={armPage ?? profile}
        options={scope.data?.arms}
        allLabel={mode === "live" ? null : "all arms"}
        // On an arm's page the picker moves between arms' pages; elsewhere it narrows the tab.
        onChange={(v) => (armPage !== null ? navigate(v === null ? "/meic/arms" : meicArmHref(v)) : setProfile(v))}
      />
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
      render: () =>
        armPage !== null ? (
          <MeicArmPage
            name={armPage}
            mode={mode}
            era={era}
            resolvedEra={resolvedEra}
            ready={eraKnown}
            symbol={symbol}
            day={day}
            reasons={reasons}
          />
        ) : (
          <MeicArmCards mode={mode} scope={scopeArgs} attemptsScope={attemptsScope} />
        ),
    },
    {
      id: "forest",
      label: MEIC_LABEL.forest,
      render: () => (
        <div className="pf-layout">
          <Section concept="dir" tag="forest" question="What does each arm's book pay at expiry?">
            <MeicForestCard mode={mode} scope={scopeArgs} />
          </Section>
        </div>
      ),
    },
    {
      // Attempts and occupancy merged (2026-09): both are bounded snapshots regardless of session
      // activity -- AttemptTimeline's SVG height depends only on arm count, and OccupancyMap shows
      // only CURRENTLY open legs -- so combining them cannot outgrow the page on a busy session.
      id: "attempts",
      label: MEIC_LABEL.attempts,
      render: () => <AttemptsTab module="meic" mode={mode} date={day} scope={attemptsScope} />,
    },
    {
      id: "exits",
      label: MEIC_LABEL.exits,
      render: () => (
        <div className="pf-layout">
          <Section concept="hist" tag="exits" question="How do positions end, and what do fees take?">
            <DataCard
              title="Exit reasons"
              className="lv-4"
              headers={["reason", "count", "%"]}
              numFrom={1}
              tableClass="data-table-labelled"
              loading={analytics.isLoading}
              rowCount={a?.exitReasons.length ?? 0}
              updatedAt={analytics.dataUpdatedAt}
            >
              {a?.exitReasons.map((r) => (
                <tr key={r.reason}>
                  <td>{r.reason}</td>
                  <td>{r.count}</td>
                  <td className="muted">{totalExits > 0 ? `${((r.count / totalExits) * 100).toFixed(1)}%` : "—"}</td>
                </tr>
              ))}
            </DataCard>
            <Card title="Fee drag (this era)" className="lv-8" updatedAt={analytics.dataUpdatedAt}>
              <TileGrid count={4}>
                <Tile label="premium collected" value={a !== undefined ? fmtMoney(a.feeDrag.credit) : "—"} />
                <Tile
                  label="trading fees"
                  value={a !== undefined ? fmtMoney(a.feeDrag.fees) : "—"}
                  tone="neg"
                  title="commissions and exchange fees; settlement is its own figure and outside fee drag"
                />
                <Tile
                  label="settlement"
                  value={a === undefined ? "—" : a.feeDrag.settlementFees === null ? "n/r" : fmtMoney(a.feeDrag.settlementFees)}
                  title={
                    a?.feeDrag.settlementFees === null
                      ? "not recorded on every trade in this era; the unrecorded trades' settlement is inside trading fees"
                      : "exercise / assignment fees at settlement"
                  }
                />
                <Tile
                  label="fee drag"
                  value={fmtPct(a?.feeDrag.dragPct ?? null, 1)}
                  title="trading fees ÷ premium collected, settled trades"
                />
              </TileGrid>
            </Card>
          </Section>
          <Section concept="add" tag="arms" question="Do the arms reach different entry decisions?">
            <MeicDivergenceCard mode={mode} date={null} era={resolvedEra} className="lv-12" />
          </Section>
        </div>
      ),
    },
    { id: "regime", label: MEIC_LABEL.regime, render: () => <RegimeCutsTab module="meic" arm={profile} /> },
    // One tab since 2026-10-30: the suite's calibration reading
    // every module shares, then MEIC's own performance view, which was the `calibration` tab.
    {
      id: "performance",
      label: MEIC_LABEL.performance,
      render: () => (
        <>
          <PerformanceSlide module="meic" mode={mode} arm={profile} armCards={false} setApart={meicSetApartGroup} />
          <MeicPerformanceTab mode={mode} symbol={symbol} profile={profile} era={resolvedEra} ready={eraKnown} />
        </>
      ),
    },
    { id: "report", label: MEIC_LABEL.report, render: () => <MeicTradeReportTab mode={mode} arm={profile} symbol={symbol} /> },
    { id: "costs", label: MEIC_LABEL.costs, render: () => <ModuleCosts module="meic" mode={mode} era={era} arm={profile} /> },
    { id: "changes", label: MEIC_LABEL.changes, render: () => <ChangesSlide module="meic" /> },
    { id: "positions", label: MEIC_LABEL.positions, render: () => <MeicPositionsTable mode={mode} scope={scopeArgs} /> },
    {
      id: "history",
      label: MEIC_LABEL.history,
      ownControls: true,
      render: () => <MeicClosedTrades {...head} scope={scopeArgs} reasons={reasons} ready={eraKnown} />,
    },
    {
      id: "sessions",
      label: MEIC_LABEL.sessions,
      render: () => (
        <div className="pf-layout">
          <Section concept="hist" tag="periods" question="How did each calendar period go?">
            <Card title="Calendar periods (net of fees)" className="lv-12" updatedAt={analytics.dataUpdatedAt}>
              <MeicPeriodLine periods={a?.periods ?? []} />
              <p className="muted pf-pointer">
                {profile === null
                  ? "Every trade figure on this tab is the arms' alone (the NLV below is the whole account): control and the past advisor arms trade hundreds of condors a session and are left out. Pick one in the arm picker to read it alone."
                  : `Every trade figure on this tab is ${profile}'s alone, picked in the header (the NLV below is the whole account).`}
              </p>
            </Card>
          </Section>
          <MeicDeepCards
            mode={mode}
            symbol={symbol}
            profile={profile}
            era={resolvedEra}
            ready={eraKnown}
            onPickSession={(date) => {
              // The header's session select names the day; the today tab reads it.
              setDay(date);
              navigate("/meic/summary");
            }}
          />
          <Section concept="hist" tag="sessions" question="How did each recent session end?">
            <DataCard
              title="Daily summaries (the newest 20)"
              className="lv-12"
              headers={[
                { label: "date", k: "date" },
                { label: "sym", k: "sym" },
                { label: "entries", k: "entries" },
                { label: "filled", k: "filled" },
                { label: "stopped", k: "stopped" },
                { label: "win %", k: "win" },
                { label: "net P&L", k: "net" },
              ]}
              sort={summarySort}
              numFrom={2}
              loading={isLoading}
              isError={isError}
              rowCount={data?.summaries.length ?? 0}
              updatedAt={dataUpdatedAt}
            >
              {summaries.map((s) => (
                <SessionSummaryRow key={`${s.summaryDate}-${s.symbol}`} s={s} />
              ))}
            </DataCard>
          </Section>
        </div>
      ),
    },
    {
      id: "guide",
      label: MEIC_LABEL.guide,
      render: () => (
        <ExperimentGuideView
          url="/api/meic/profiles"
          mode={mode}
          intro="Every ENABLED arm is evaluated on every tick — they are parallel arms of one experiment, not a ladder you pick a rung from, and active_profile no longer selects between them. Each description below is the module's own, read from this machine's meic.risk.json (or the shipped example until that exists), and 'what makes it different' is derived from the arm's settings: the values it does not share with the module's base config or with most of its siblings."
        />
      ),
    },
  ];

  // The tabs whose head card holds the controls carry the mode there, so the header's chips are plain.
  const ownControls = slides.find((s) => s.id === slide)?.ownControls === true;

  return (
    <ModuleFrame
      module="meic"
      slide={slide}
      slides={slides}
      badge={ownControls && mode === "paper" ? <span className="chip">paper</span> : <PaperLiveBadge mode={mode} />}
      session={data?.session ?? null}
      loopPill={
        <LoopPill
          state={l?.state}
          ageSeconds={l?.ageSeconds}
          plain={ownControls}
          detail={l?.lastLoopAt !== null && l !== undefined ? `last loop ${l.lastLoopAt} · ${l.action ?? ""}` : undefined}
        />
      }
      headerControls={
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
