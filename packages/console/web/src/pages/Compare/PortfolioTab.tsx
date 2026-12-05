import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  BACKTEST_ARM_PREFIX,
  portfolioArmLabel,
  type PnlDay,
  type PortfolioOpenRisk,
  type PortfolioReading,
  type PortfolioSource,
  type PortfolioWindowRow,
} from "@console/shared";
import { Card, PnlCell } from "../../components/DataTable";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { FilterGroup } from "../../components/FilterSort";
import { ISO, etToday } from "../../components/table/DateRange";
import { Section } from "../../components/Section";
import { useFilterPanel } from "../useFilterPanel";
import { TileGrid } from "../../components/performance/TileGrid";
import { Tile } from "../../components/performance/Tile";
import { fmtMoney, fmtPct } from "../../lib/format";
import { usePnlCalendar, usePortfolio, usePortfolioSources, type PortfolioWindow } from "../../lib/api";
import { useMode } from "../../lib/useMode";
import { useFeatures } from "../../lib/useFeatures";
import { isModuleVisible } from "../../lib/visibility";

/**
 * Compare's portfolio tab (packages/core/docs/module-map.md): one chosen arm per module held
 * together, read by core.portfolio. The arms within a module are alternatives, not holdings, so the
 * picker takes one each. Its default -- `control`, else the module's first arm its config still
 * holds -- is a starting point, not a judgement of which arm is the strategy.
 *
 * Every figure says how many periods it rests on, and one under core's `min_periods` is marked thin.
 */

/** A module's arms in the calendar's window, and which of them its config no longer holds. */
export interface ModuleArms {
  tags: string[];
  history: Set<string>;
}

/** The arms each module traded in the calendar's window, by module. */
export function armsByModule(days: PnlDay[], visible: (m: string) => boolean): Map<string, ModuleArms> {
  const out = new Map<string, ModuleArms>();
  for (const d of days) {
    if (!visible(d.module)) continue;
    const arms = out.get(d.module) ?? { tags: [], history: new Set<string>() };
    if (!arms.tags.includes(d.tag)) arms.tags.push(d.tag);
    if (d.history) arms.history.add(d.tag);
    out.set(d.module, arms);
  }
  for (const arms of out.values()) arms.tags.sort();
  return new Map([...out.entries()].sort(([a], [b]) => a.localeCompare(b)));
}

/** `control` if the module runs one, else its first arm that is neither history nor an experiment's (`<arm>@<experiment>`). */
export function defaultArm({ tags, history }: ModuleArms): string | null {
  const current = tags.filter((t) => !history.has(t) && !t.includes("@"));
  return current.includes("control") ? "control" : (current[0] ?? null);
}

/** One backtest arm the picker offers: its key, what it reads as, and the run behind it. */
export interface BacktestOption {
  key: string;
  label: string;
  licensed: boolean;
  window: [string, string] | null;
}

/** Every study arm, and each Builder automation's arms from its newest run only (older runs of the
 *  same automation are its history, not another strategy). */
export function backtestOptions(sources: PortfolioSource[]): BacktestOption[] {
  const newest = new Map<string, PortfolioSource>();
  const out: BacktestOption[] = [];
  for (const s of sources) {
    if (s.kind !== "builder") continue;
    const name = s.arms.join(",");
    const held = newest.get(name);
    if (held === undefined || (s.generated_at ?? s.id) > (held.generated_at ?? held.id)) newest.set(name, s);
  }
  for (const s of [...newest.values(), ...sources.filter((x) => x.kind === "study")]) {
    for (const arm of s.arms) {
      const span = s.window === null ? "" : `, ${s.window[0]} → ${s.window[1]}`;
      out.push({
        key: `${BACKTEST_ARM_PREFIX}${s.id}#${arm}`,
        label: s.kind === "builder" ? `${arm} (Builder run${span})` : `${arm} (${s.label}${span})`,
        licensed: s.licensed,
        window: s.window,
      });
    }
  }
  return out.sort((a, b) => a.label.localeCompare(b.label));
}

/** The window presets: the suite window (core's default), while every chosen arm trades, the last
 *  `LAST_N` periods, or any from and to. */
export type WindowPreset = "suite" | "shared" | "last" | "custom";
export const LAST_N = 20;
/** The window's keys, the same in the page address and the request. */
const WINDOW_KEYS = ["from", "to", "last", "compare"] as const;
const PRESET_WINDOW: Record<Exclude<WindowPreset, "custom">, PortfolioWindow> = {
  suite: {},
  shared: { from: "shared" },
  last: { last: LAST_N },
};

/** A YYYY-MM-DD that is a real calendar day (2026-13-45 is not). */
function isRealDay(v: string): boolean {
  return ISO.test(v) && !Number.isNaN(Date.parse(`${v}T00:00:00Z`)) && new Date(`${v}T00:00:00Z`).toISOString().slice(0, 10) === v;
}

/** The window the page address holds (`?from=&to=&last=&compare=`), each field dropped unless well formed. */
export function readWindow(params: URLSearchParams): PortfolioWindow {
  const w: PortfolioWindow = {};
  const from = params.get("from");
  const to = params.get("to");
  if (from === "shared" || (from !== null && isRealDay(from))) w.from = from;
  if (to !== null && isRealDay(to)) w.to = to;
  if (params.get("last") === String(LAST_N)) w.last = LAST_N;
  const compare = params.get("compare");
  if (compare === "halves" || compare === "before") w.compare = compare;
  return w;
}

/** One choice of several as toggle chips (the console's `button.chip[aria-pressed]` group). */
function ChipGroup<T extends string>({
  label,
  options,
  value,
  onPick,
}: {
  label: string;
  options: ReadonlyArray<readonly [T, string]>;
  value: T;
  onPick: (v: T) => void;
}) {
  return (
    <div role="group" aria-label={label} style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
      {options.map(([k, text]) => (
        <button key={k} type="button" className="chip" aria-pressed={value === k} onClick={() => onPick(k)}>
          {text}
        </button>
      ))}
    </div>
  );
}

export function presetOf(w: PortfolioWindow): WindowPreset {
  if (w.from === "shared") return "shared";
  if (w.last !== undefined) return "last";
  if (w.from !== undefined || w.to !== undefined) return "custom";
  return "suite";
}

/** The window in words for the filter summary. */
export function windowWords(w: PortfolioWindow, unit: string): string {
  const p = presetOf(w);
  const base =
    p === "shared"
      ? "while every arm trades"
      : p === "last"
        ? `last ${String(LAST_N)} ${unit}`
        : p === "custom"
          ? `${w.from ?? "the start"} → ${w.to ?? "the latest close"}`
          : "suite window";
  return w.compare === "halves" ? `${base}, and its halves` : w.compare === "before" ? `${base}, and as long before` : base;
}

const ROW_WORDS: Record<PortfolioWindowRow["kind"], string> = {
  window: "the window",
  first_half: "first half",
  second_half: "second half",
  before: "as long before",
};

/** The same arms read again over other windows: one row each, the window itself first. */
export function WindowsCard({ p, onPick }: { p: PortfolioReading; onPick: (from: string, to: string) => void }) {
  if (p.compare === undefined) return null;
  const unit = p.period === "week" ? "weeks" : "sessions";
  return (
    <Card title="by window" help={WINDOWS_HELP}>
      <p className="muted" style={{ fontSize: 12 }}>
        The same arms, period and weighting, read again over each window. A row whose shared {unit} are under {String(p.min_periods)} is
        marked thin.
        {p.weights === "equal_risk" && " Equal risk sets each window's scales from that window alone, so the rows' nets do not add up."}
      </p>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>window</th>
              <th>{unit}</th>
              <th title="over the window every counted arm spans">effective arms</th>
              <th>drawdown, combined</th>
              <th>combining saves</th>
              <th>combined net</th>
              <th title="every period, a period an arm closed nothing counted as zero; only pairs with at least the minimum periods together">
                highest correlation
              </th>
              <th>no closes</th>
            </tr>
          </thead>
          <tbody>
            {p.compare.windows.map((r) =>
              r.start === null ? (
                <tr key={r.kind} className="muted">
                  <td>{ROW_WORDS[r.kind]}</td>
                  <td colSpan={7}>
                    {r.kind === "before"
                      ? `nothing to read: the window starts at the first session read (${p.floor ?? p.window.start})`
                      : `the window is too short to split`}
                  </td>
                </tr>
              ) : (
                <tr key={r.kind} className={r.thin ? "muted" : undefined}>
                  <td>
                    {r.kind === "window" ? (
                      ROW_WORDS[r.kind]
                    ) : (
                      <button
                        type="button"
                        className="link-button"
                        onClick={() => onPick(r.start, r.end)}
                        title="read every card over this window"
                      >
                        {ROW_WORDS[r.kind]}
                      </button>
                    )}
                    <div className="mono muted" style={{ fontSize: 11 }}>{`${r.start} → ${r.end}`}</div>
                  </td>
                  <td>
                    {String(r.periods)}
                    {r.thin && (
                      <span
                        className="chip"
                        style={{ marginLeft: 6, fontSize: 9 }}
                        title={`fewer than ${String(p.min_periods)} shared ${unit}`}
                      >
                        thin
                      </span>
                    )}
                  </td>
                  <td>{r.effective_arms === null ? "—" : `${r.effective_arms.toFixed(2)} of ${String(r.arms)}`}</td>
                  <td>{fmtMoney(r.drawdown)}</td>
                  <td>{r.benefit === null ? "—" : fmtPct(r.benefit * 100)}</td>
                  <td>
                    <PnlCell v={r.combined_net} />
                  </td>
                  <td className="mono">
                    {r.top_pair === null
                      ? "—"
                      : `${fmtR(r.top_pair.r)} ${portfolioArmLabel(r.top_pair.a)} · ${portfolioArmLabel(r.top_pair.b)} (${String(r.top_pair.periods)})`}
                  </td>
                  <td className="muted">{r.no_closes.length === 0 ? "—" : r.no_closes.map(portfolioArmLabel).join(", ")}</td>
                </tr>
              ),
            )}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

const WINDOWS_HELP: CardHelpContent = {
  title: "By window",
  body: (
    <HelpSection title="The same reading, over other windows">
      <p>
        Each row is the portfolio read again over one window: the window you chose, then its two halves or as many sessions again just
        before it. A row over a stretch before an arm's first close holds fewer arms. Choosing a row's name reads every card on the tab over
        that window.
      </p>
    </HelpSection>
  ),
};

function corrTone(r: number | null): string | undefined {
  if (r === null) return undefined;
  return r >= 0.5 ? "pnl-neg" : r <= -0.2 ? "pnl-pos" : undefined;
}

function fmtR(r: number | null): string {
  return r === null ? "—" : r.toFixed(2);
}

/** Max loss held at once: each session's peak of the summed open max loss, and the sessions it peaked. */
export function OpenRiskCard({ r }: { r: PortfolioOpenRisk }) {
  const unmeasured = Object.entries(r.unmeasured);
  const whole = Object.entries(r.whole_session);
  const share = (v: number | undefined) =>
    v === undefined ? "max loss open at once; give an account to read it as a share" : `${fmtPct(v * 100)} of the account`;
  return (
    <Card title="risk held at once" help={OPEN_RISK_HELP}>
      {r.floor && (
        <p style={{ fontSize: 12 }}>
          <span className="chip chip-warn" style={{ marginRight: 6 }}>
            a floor
          </span>
          trades with no recorded max loss are left out: {unmeasured.map(([k, n]) => `${portfolioArmLabel(k)} (${String(n)})`).join(", ")}
        </p>
      )}
      {whole.length > 0 && (
        <p className="muted" style={{ fontSize: 12 }}>
          no entry or exit time recorded, so held for their whole sessions:{" "}
          {whole.map(([k, n]) => `${portfolioArmLabel(k)} (${String(n)})`).join(", ")}
        </p>
      )}
      {r.sessions === 0 ? (
        <p className="muted">no trade with a recorded max loss in the window</p>
      ) : (
        <>
          <TileGrid count={3}>
            <Tile
              label="peak, median session"
              value={fmtMoney(r.peaks.median)}
              tone="dim"
              n={r.sessions}
              nUnit="sessions"
              title={share(r.of_account?.median)}
            />
            <Tile label="peak, 95th percentile" value={fmtMoney(r.peaks.p95)} tone="neg" title={share(r.of_account?.p95)} />
            <Tile label="peak, worst session" value={fmtMoney(r.peaks.max)} tone="neg" title={share(r.of_account?.max)} />
          </TileGrid>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>session</th>
                  <th title="the most max loss open at one moment that session">held at once</th>
                  <th>by arm, at that moment</th>
                </tr>
              </thead>
              <tbody>
                {r.worst_sessions.map((w) => (
                  <tr key={w.session}>
                    <td>{w.session}</td>
                    <td>{fmtMoney(w.peak)}</td>
                    <td className="muted">
                      {Object.entries(w.by_arm)
                        .sort((a, b) => b[1] - a[1])
                        .map(([k, v]) => `${portfolioArmLabel(k)} ${fmtMoney(v)}`)
                        .join(" · ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Card>
  );
}

const OPEN_RISK_HELP: CardHelpContent = {
  title: "Risk held at once",
  body: (
    <HelpSection title="The most the arms could lose together">
      <p>
        Each trade's defined maximum loss, held from its entry to its exit, summed across the chosen arms. Each session reads its peak, and
        the tiles are those peaks over the sessions anything was open. A position held overnight counts from every session it spans. A trade
        with no recorded maximum loss is named and left out, so the reading is then a floor; a trade whose source records no time is held
        for its whole sessions.
      </p>
    </HelpSection>
  ),
};

export function PortfolioView({
  p,
  onPickWindow = () => undefined,
}: {
  p: PortfolioReading;
  onPickWindow?: (from: string, to: string) => void;
}) {
  const n = p.shared.arms?.length ?? p.arms.filter((a) => a.periods_traded > 0).length;
  const tooNew = p.shared.too_new ?? [];
  const unit = p.period === "week" ? "weeks" : "sessions";
  const thin = (periods: number) => periods < p.min_periods;
  return (
    <>
      {p.compare !== undefined && (
        <Section concept="stand" tag="the window" question="Does the reading hold across windows?">
          <WindowsCard p={p} onPick={onPickWindow} />
        </Section>
      )}
      <Section concept="risk" question="Do the arms move together?">
        <Card title="held together" help={HELD_HELP}>
          {p.failures.length > 0 && (
            <p style={{ fontSize: 12 }}>
              {p.failures.map((f) => (
                <span key={f.key ?? f.error} className="chip chip-warn" style={{ marginRight: 6 }} title={f.error}>
                  {f.key} not read
                </span>
              ))}
            </p>
          )}
          {p.licensed === true && (
            <p className="muted" style={{ fontSize: 12 }}>
              <span className="chip chip-warn" style={{ marginRight: 6 }}>
                licensed
              </span>
              holds a backtest derived from licensed vendor data: this reading stays on this machine
            </p>
          )}
          {tooNew.length > 0 && (
            <p className="muted" style={{ fontSize: 12 }}>
              too new to count in effective arms (under {String(p.min_periods)} {p.period === "week" ? "weeks" : "sessions"} since their
              first close): {tooNew.join(", ")} — in every other figure
            </p>
          )}
          {p.no_closes.length > 0 && (
            <p className="muted" style={{ fontSize: 12 }}>
              no closes in the window, so nothing to hold together: {p.no_closes.join(", ")}
            </p>
          )}
          <TileGrid count={6}>
            <Tile
              label="effective arms"
              value={p.effective_arms === null ? "—" : `${p.effective_arms.toFixed(2)} of ${String(n)}`}
              n={p.shared.periods}
              nUnit={unit}
              underpowered={p.shared.thin}
              title="(Σ each arm's spread / the spread of their sum)²: N for independent arms of equal size, 1 for one bet; over the window every chosen arm spans"
            />
            <Tile
              label="drawdown, combined"
              value={fmtMoney(p.drawdown.combined)}
              tone="neg"
              n={p.window.combined_periods}
              nUnit={unit}
              title={p.drawdown.episode === null ? "" : `worst from ${p.drawdown.episode.from ?? "the start"} to ${p.drawdown.episode.to}`}
            />
            <Tile
              label="drawdown, arms summed"
              value={fmtMoney(p.drawdown.sum_of_arms)}
              tone="dim"
              title="each arm's own worst drawdown, added up"
            />
            <Tile
              label="combining saves"
              value={p.drawdown.benefit === null ? "—" : fmtPct(p.drawdown.benefit * 100)}
              tone={p.drawdown.benefit === null ? "dim" : "pos"}
              title="1 − combined drawdown / the arms' drawdowns summed"
            />
            <Tile label="combined net" value={fmtMoney(p.combined_net)} tone={p.combined_net >= 0 ? "pos" : "neg"} afterFees />
            <Tile
              label="weighting"
              value={p.weights === "equal_risk" ? "equal risk" : "as booked"}
              tone="dim"
              title={
                p.weights === "equal_risk"
                  ? "each arm scaled to the median arm's spread per period; see the scale column"
                  : "dollars as each book booked them"
              }
            />
          </TileGrid>
        </Card>

        <Card title="correlation, two ways" help={CORRELATION_HELP}>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>arm</th>
                  <th>arm</th>
                  <th title="every period inside both spans, a period an arm closed nothing counted as zero">every period</th>
                  <th>n</th>
                  <th title="only periods both arms closed something">when both traded</th>
                  <th>n</th>
                </tr>
              </thead>
              <tbody>
                {[...p.correlation]
                  .sort((x, y) => Math.abs(y.zero_filled ?? 0) - Math.abs(x.zero_filled ?? 0))
                  .map((c) => (
                    <tr key={`${c.a}|${c.b}`} className={thin(c.zero_filled_periods) ? "muted" : undefined}>
                      <td className="mono" title={c.a}>
                        {portfolioArmLabel(c.a)}
                      </td>
                      <td className="mono" title={c.b}>
                        {portfolioArmLabel(c.b)}
                      </td>
                      <td className={thin(c.zero_filled_periods) ? undefined : corrTone(c.zero_filled)}>{fmtR(c.zero_filled)}</td>
                      <td>{String(c.zero_filled_periods)}</td>
                      <td className={thin(c.similarity_periods) ? undefined : corrTone(c.similarity)}>{fmtR(c.similarity)}</td>
                      <td>
                        {String(c.similarity_periods)}
                        {c.thin && (
                          <span
                            className="chip"
                            style={{ marginLeft: 6, fontSize: 9 }}
                            title={`fewer than ${String(p.min_periods)} shared ${unit}`}
                          >
                            thin
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </Card>
        {p.open_risk !== undefined && <OpenRiskCard r={p.open_risk} />}
      </Section>

      <Section concept="stand" tag="contribution" question="What does each arm add?">
        <Card title="each arm" className="lv-12">
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>arm</th>
                  <th title="its first close; a backtest arm counts from its run's first session">from</th>
                  <th title={`${unit} with a close`}>traded</th>
                  <th>net, booked</th>
                  <th title="its net in the combined book, after weighting">in the book</th>
                  <th>share</th>
                  <th title="its net during the combined book's worst drawdown">in the worst drawdown</th>
                  <th title="the factor its nets were scaled by (1 = as booked)">scale</th>
                </tr>
              </thead>
              <tbody>
                {p.arms
                  .filter((a) => a.periods_traded > 0)
                  .map((a) => {
                    const c = p.contribution.find((x) => x.key === a.key);
                    return (
                      <tr key={a.key}>
                        <td className="mono" title={a.key}>
                          {portfolioArmLabel(a.key)}
                        </td>
                        <td>{a.span_from ?? a.first ?? "—"}</td>
                        <td>{String(a.periods_traded)}</td>
                        <td>
                          <PnlCell v={a.net} />
                        </td>
                        <td>
                          <PnlCell v={c?.net ?? null} />
                        </td>
                        <td>{c?.share === null || c?.share === undefined ? "—" : fmtPct(c.share * 100)}</td>
                        <td>
                          <PnlCell v={c?.in_worst_drawdown ?? null} />
                        </td>
                        <td className="mono">{a.scale === null ? "—" : `×${a.scale.toPrecision(3)}`}</td>
                      </tr>
                    );
                  })}
              </tbody>
            </table>
          </div>
        </Card>

        {p.worst_periods.length > 0 && (
          <Card title={`worst ${unit}`} className="lv-12">
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>{p.period === "week" ? "week of" : "session"}</th>
                    <th>combined</th>
                    <th>arms lost / closed</th>
                    <th>by arm</th>
                  </tr>
                </thead>
                <tbody>
                  {p.worst_periods.map((w) => (
                    <tr key={w.period}>
                      <td>{w.period}</td>
                      <td>
                        <PnlCell v={w.net} />
                      </td>
                      <td>{`${String(w.arms_lost)} / ${String(w.arms_traded)}`}</td>
                      <td className="muted">
                        {Object.entries(w.by_arm)
                          .sort((a, b) => a[1] - b[1])
                          .map(([k, v]) => `${portfolioArmLabel(k)} ${fmtMoney(v)}`)
                          .join(" · ")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        )}
      </Section>
    </>
  );
}

const HELD_HELP: CardHelpContent = {
  title: "Holding the arms together",
  body: (
    <HelpSection title="What the tiles say">
      <p>
        Effective arms is N for independent arms of equal size and 1 for one bet. Combining saves is how much smaller the combined drawdown
        is than the arms' own drawdowns added up. Every figure says how many periods it rests on, and one under the minimum is marked thin.
      </p>
    </HelpSection>
  ),
};

const CORRELATION_HELP: CardHelpContent = {
  title: "Correlation, two ways",
  body: (
    <HelpSection title="Every period, and when both traded">
      <p>
        The first counts every period inside both arms' spans, a period an arm closed nothing counted as zero: do they lose together. The
        second counts only periods both closed something: when both trade, do they move together.
      </p>
    </HelpSection>
  ),
};

const PICK_HELP: CardHelpContent = {
  title: "Which arms are held together",
  body: (
    <>
      <HelpSection title="One arm per module">
        <p>
          Each module's arms are alternatives, so pick one each (or none). The default is control, else the module's first arm its config
          still holds (an arm it no longer holds is marked history): a starting point, not a judgement of which arm is the strategy.
        </p>
      </HelpSection>
      <HelpSection title="Backtests beside paper">
        <p>
          Add any number of backtest arms: each Builder automation's newest run, and the arms of a study result. A backtest arm counts from
          its run's first session, so its quiet opening days read as zeros, and the window then starts at the earliest chosen run. Each arm
          is labelled backtest; it is never summed with a paper arm into one. A result derived from licensed vendor data is listed only
          while the results gate is open, and the reading says it holds one.
        </p>
      </HelpSection>
      <HelpSection title="The window">
        <p>
          Every figure rests on one window. The suite window is the default, reaching back to the earliest chosen backtest's first session.
          Choose instead the stretch while every chosen arm trades, the last {String(LAST_N)} sessions (weeks when weekly), or any from and
          to; a chosen window wins over a backtest's earlier start, which then counts only inside it. An arm that closed something before
          the window was running, so it counts from the window's start. Read it again over the window's halves, or as long before it, to see
          the same figures beside each other. The window is kept in the page address.
        </p>
      </HelpSection>
      <HelpSection title="How the correlation is read">
        <p>
          Correlation is shown two ways: over every session or week in both arms' spans with a no-close period counted as zero, and over
          periods both closed something. No ledger says whether an arm was running on a day it closed nothing, so zero is assumed only from
          its first close. Multi-day modules book P&amp;L on the close, so a daily figure partly measures their exit calendars; weekly
          mostly removes that.
        </p>
      </HelpSection>
    </>
  ),
};

export function PortfolioTab() {
  const [mode] = useMode();
  const calendar = usePnlCalendar(mode);
  const features = useFeatures();
  const visible = (module: string) => (features === undefined ? true : isModuleVisible(module, features));
  const modules = armsByModule(calendar.data?.days ?? [], visible);
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const [period, setPeriod] = useState<"day" | "week">("day");
  const [weights, setWeights] = useState<"equal_risk" | "booked">("equal_risk");
  const [backtests, setBacktests] = useState<string[]>([]);
  const [params, setParams] = useSearchParams();
  const win = readWindow(params);
  const preset = presetOf(win);
  const setWin = (next: PortfolioWindow) => {
    const out = new URLSearchParams(params);
    for (const k of WINDOW_KEYS) {
      const v = next[k];
      if (v === undefined) out.delete(k);
      else out.set(k, String(v));
    }
    setParams(out, { replace: true });
  };
  const sources = usePortfolioSources();
  const options = sources.data?.ok === true ? backtestOptions(sources.data.sources) : [];
  const pick = (module: string, arms: ModuleArms) => (module in chosen ? (chosen[module] ?? "") : (defaultArm(arms) ?? ""));
  const paperArms = [...modules.entries()]
    .map(([m, a]) => [m, pick(m, a)] as const)
    .filter(([, t]) => t !== "")
    .map(([m, t]) => `${m}:${t}`);
  const arms = [...paperArms, ...backtests];
  const { data, isLoading, isError, dataUpdatedAt } = usePortfolio(arms, period, weights, mode, win);
  const changedPicks = [...modules.entries()].filter(([m, a]) => pick(m, a) !== (defaultArm(a) ?? "")).length;
  const changed =
    changedPicks +
    backtests.length +
    (period !== "day" ? 1 : 0) +
    (weights !== "equal_risk" ? 1 : 0) +
    (preset !== "suite" ? 1 : 0) +
    (win.compare !== undefined ? 1 : 0);
  const unitWord = period === "week" ? "weeks" : "sessions";
  const choose = (next: WindowPreset) =>
    setWin({
      ...(next === "custom" ? { from: data?.ok === true ? data.window.start : etToday() } : PRESET_WINDOW[next]),
      compare: win.compare,
    });
  const filter = useFilterPanel({
    parts: [
      arms.length === 0 ? "no arm chosen" : arms.map(portfolioArmLabel).join(", "),
      period === "week" ? "weekly" : "daily",
      weights === "booked" ? "as booked" : "equal risk",
      windowWords(win, unitWord),
    ],
    changed,
    reset: () => {
      setChosen({});
      setBacktests([]);
      setPeriod("day");
      setWeights("equal_risk");
      setWin({});
    },
    children: (
      <>
        {modules.size > 0 && (
          <FilterGroup title="arms" note="one per module">
            {[...modules.entries()].map(([m, a]) => (
              <label key={m} style={{ fontSize: 12, display: "block", marginBottom: "0.35rem" }}>
                {m}{" "}
                <select
                  className="chip review-session-select"
                  aria-label={`${m} arm`}
                  value={pick(m, a)}
                  onChange={(e) => setChosen({ ...chosen, [m]: e.target.value })}
                >
                  <option value="">none</option>
                  {a.tags.map((t) => (
                    <option key={t} value={t}>
                      {a.history.has(t) ? `${t} (history)` : t}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </FilterGroup>
        )}
        <FilterGroup title="backtests" note="any number, beside the paper arms">
          {backtests.map((k) => (
            <span key={k} className="chip" style={{ fontSize: 11, marginRight: 6, display: "inline-block", marginBottom: 4 }} title={k}>
              {portfolioArmLabel(k)}{" "}
              <button
                type="button"
                className="link-button"
                aria-label={`remove ${portfolioArmLabel(k)}`}
                onClick={() => setBacktests(backtests.filter((x) => x !== k))}
              >
                ×
              </button>
            </span>
          ))}
          {sources.data !== undefined && !sources.data.ok ? (
            <p className="muted" style={{ fontSize: 12 }}>
              {sources.data.error ?? "backtest results unavailable"}
            </p>
          ) : (
            <select
              className="chip review-session-select"
              aria-label="add a backtest arm"
              value=""
              onChange={(e) => {
                if (e.target.value !== "") setBacktests([...backtests, e.target.value]);
              }}
            >
              <option value="">{options.length === 0 ? "no backtest results" : "add a backtest arm…"}</option>
              {options
                .filter((o) => !backtests.includes(o.key))
                .map((o) => (
                  <option key={o.key} value={o.key}>
                    {o.label}
                    {o.licensed ? " · licensed" : ""}
                  </option>
                ))}
            </select>
          )}
        </FilterGroup>
        <FilterGroup title="window" note="every figure rests on it">
          <ChipGroup
            label="window"
            value={preset}
            onPick={choose}
            options={[
              ["suite", "suite window"],
              ["shared", "while every arm trades"],
              ["last", `last ${String(LAST_N)} ${unitWord}`],
              ["custom", "from and to"],
            ]}
          />
          {preset === "custom" && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 8 }}>
              {(["from", "to"] as const).map((k) => (
                <label key={k} style={{ fontSize: 12 }}>
                  {k}{" "}
                  <input
                    type="date"
                    className="chip review-session-select"
                    aria-label={`window ${k}`}
                    value={win[k] ?? ""}
                    onChange={(e) => setWin({ ...win, [k]: e.target.value === "" ? undefined : e.target.value })}
                  />
                </label>
              ))}
            </div>
          )}
          <div className="muted" style={{ fontSize: 11, margin: "8px 0 4px" }}>
            read it again over
          </div>
          <ChipGroup
            label="read it again over"
            value={win.compare ?? "none"}
            onPick={(k) => setWin({ ...win, compare: k === "none" ? undefined : k })}
            options={[
              ["none", "nothing else"],
              ["halves", "its two halves"],
              ["before", "as long before"],
            ]}
          />
        </FilterGroup>
        <FilterGroup title="period">
          <select
            className="chip review-session-select"
            aria-label="period"
            value={period}
            onChange={(e) => setPeriod(e.target.value === "week" ? "week" : "day")}
          >
            <option value="day">daily</option>
            <option value="week">weekly</option>
          </select>
        </FilterGroup>
        <FilterGroup title="weighting">
          <select
            className="chip review-session-select"
            aria-label="weighting"
            value={weights}
            onChange={(e) => setWeights(e.target.value === "booked" ? "booked" : "equal_risk")}
          >
            <option value="equal_risk">equal risk</option>
            <option value="booked">as booked</option>
          </select>
        </FilterGroup>
      </>
    ),
  });
  const pickable = modules.size > 0 || options.length > 0;
  const ready = !calendar.isLoading && pickable && arms.length > 0 && !isLoading && data !== undefined && data.ok;
  return (
    <div className="pf-layout">
      <Section concept="stand" tag="the arms" question="Which arms am I holding together?">
        <Card
          title="one arm per module, and backtests"
          updatedAt={dataUpdatedAt}
          isError={isError}
          help={PICK_HELP}
          controls={pickable ? filter.button : null}
        >
          {pickable ? filter.body : null}
          {calendar.isLoading ? (
            <span className="skeleton skeleton-text" style={{ width: "50%" }} />
          ) : !pickable ? (
            <p className="muted">
              {calendar.isError ? "the arms could not be read" : `no arm has closed a ${mode} trade yet, and no backtest result is listed`}
            </p>
          ) : arms.length === 0 ? (
            <p className="muted">choose at least one arm</p>
          ) : isLoading || data === undefined ? (
            <span className="skeleton skeleton-text" style={{ width: "50%" }} />
          ) : !data.ok ? (
            <p className="muted">{data.error ?? "the portfolio read is unavailable"}</p>
          ) : (
            <p className="muted">
              {data.arms.filter((a) => a.periods_traded > 0).length} arms held together, {data.period === "week" ? "weekly" : "daily"}, over{" "}
              <span className="mono">{`${data.window.start} → ${data.window.end}`}</span>: {String(data.window.periods)} {unitWord}
              {data.window.periods < data.min_periods && (
                <span className="chip chip-warn" style={{ marginLeft: 6 }} title={`fewer than ${String(data.min_periods)} ${unitWord}`}>
                  thin
                </span>
              )}
            </p>
          )}
        </Card>
      </Section>
      {ready && data !== undefined ? (
        <PortfolioView p={data} onPickWindow={(from, to) => setWin({ from, to, compare: win.compare })} />
      ) : null}
    </div>
  );
}
