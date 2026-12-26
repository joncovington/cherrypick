import { useEffect, useState, type ReactNode } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import type {
  AutomationState,
  AutomationsOpenMark,
  GroupSpec,
  GroupsChange,
  GroupsCheckResult,
  GroupsEditGroup,
  GroupsEditMember,
  GroupsEditView,
  ModelledCounts,
  ModelledKind,
} from "@console/shared";
import { Card } from "../../components/DataTable";
import { ReadinessFor, StartsReadinessFor } from "./Readiness";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Section } from "../../components/Section";
import { FliesTile } from "../Flies/FliesSession";
import {
  groupsCheck,
  groupsSave,
  useAutomations,
  useAutomationsPerformance,
  useAutomationsReadings,
  useGroupBudget,
  useGroupsEdit,
} from "../../lib/api";
import { ReadingChip } from "./AutomationsVsBacktest";
import { fmtMoney } from "../../lib/format";
import { ModelledChip, ModelledNote, lineCounts, lineKinds } from "../../components/ModelledMark";
import { AutomationRecordPage } from "./AutomationRecord";
import { automationHref, netOrOpen, sumOpen } from "./automationsModels";
import { GroupUnitSection } from "./GroupUnit";
import { ShapeIcon } from "./ShapeIcon";
import { LockedSwitch, Toggle } from "./Toggle";
import {
  LIMIT_KEYS,
  limitLabel,
  limitSentences,
  limitsMoved,
  limitCount,
  limitValue,
  money,
  pendingWords,
  type LimitKey,
  type LimitWords,
  useGroupWords,
} from "./groupLimits";
import { CardWait } from "../../components/CardWait";

/**
 * Automations › Groups, a drill-down: every group (`?` none), one group (`?group=`), one automation
 * (`?group=&automation=`). Each level reads, adds and switches what it shows; every change is staged in
 * the save bar along the bottom, carried as you drill in and out, and written only from there.
 *
 * Everything shown comes from the module (`cli groups-view`): each automation's own switch, its start, its
 * shape and the STATE it is in (`on`, `waiting` on its start, `off_group`, `off_own`, `retired`), which the
 * page shows in words and never derives. While anything is staged the page asks the module's check (`cli
 * groups-check`, the same load the paper loop runs), which returns the view as it would be after the
 * change: a staged row's words are that answer, and the save bar lists who starts and who stops by it.
 * Saving goes through the orchestrator's config editor, which writes only what that check returned. A
 * switch turned on starts today while its entry is still ahead, else the next trading day (the module sets
 * it and gives each date as `on_from`), so a paper record never begins after an entry it missed.
 * A retired automation's switch is locked here: it is reinstated on its own page. Once a group has run, its
 * budget is read-only until "Change from next session": the module dates the change, so the sessions
 * before keep the budget they ran on. The module is paper only: nothing here places an order.
 */

const NONE = "_none";
const VERDICT_CHIP: Record<string, string> = { passed: "chip chip-ok", failed: "chip chip-warn", no_verdict: "chip" };
const VERDICT_WORDS: Record<string, string> = { passed: "passed", failed: "failed", no_verdict: "no verdict" };

/** A state in words, for the chip beside each automation. */
export function stateWords(state: AutomationState, from: string | null): string {
  if (state === "on") return "on";
  if (state === "waiting") return `from ${from ?? "its start"}`;
  if (state === "off_group") return "off · its group";
  if (state === "retired") return "retired";
  return "off · its own switch";
}

/** What happens to an automation, in words, from the module's state and verdict. */
export function outcomeWords(m: Pick<GroupsEditMember, "state" | "from" | "verdict">): { cls: string; words: string } {
  if (m.state === "on") return { cls: "trades", words: "Trades" };
  if (m.state === "waiting") return { cls: "trades", words: `Trades from ${m.from ?? "its start"}` };
  if (m.state === "off_group") return { cls: "held", words: "Held: its group is off" };
  if (m.state === "retired") return { cls: "retired", words: m.verdict === "failed" ? "Retired: backtest failed" : "Retired" };
  return { cls: "off", words: "Off by its own switch" };
}

function Outcome({ m }: { m: Pick<GroupsEditMember, "state" | "from" | "verdict"> }) {
  const o = outcomeWords(m);
  return (
    <span className={`grp-out is-${o.cls}`}>
      <span className="grp-dot" aria-hidden="true" />
      {o.words}
    </span>
  );
}

function Verdict({ v }: { v: string | null }) {
  return v === null ? <span className="muted">—</span> : <span className={VERDICT_CHIP[v] ?? "chip"}>{VERDICT_WORDS[v] ?? v}</span>;
}

// ---------------------------------------------------------------------------------------------------
// The draft: what the page has staged, and what it sends
// ---------------------------------------------------------------------------------------------------

/** The later of a start the page holds and the one the module gives a switch on (ISO dates compare as text). */
function laterOf(start: string | undefined, onFrom: string): string {
  return start !== undefined && start > onFrom ? start : onFrom;
}

/** The page's starting draft: every group's spec as it stands, nothing moved or switched. */
export function startDraft(view: GroupsEditView): GroupsChange {
  const groups: Record<string, GroupSpec> = {};
  for (const g of view.groups) {
    const spec: GroupSpec = { enabled: g.enabled };
    if (g.start !== undefined) spec.start = g.start;
    if (g.allocation !== undefined) spec.allocation = g.allocation;
    if (g.max_risk !== undefined) spec.max_risk = g.max_risk;
    if (g.shares !== undefined) spec.shares = { ...g.shares };
    // The limits the page does not edit yet, carried through so a save keeps them.
    if (g.per_day !== undefined) spec.per_day = g.per_day;
    if (g.max_open !== undefined) spec.max_open = g.max_open;
    if (g.exclude !== undefined) spec.exclude = g.exclude;
    groups[g.name] = spec;
  }
  return { groups, members: {}, switches: {} };
}

export interface Placed {
  m: GroupsEditMember;
  was: string | null;
  now: string | null;
  /** Its own switch under the draft. */
  on: boolean;
}

/** Each automation with the group it is in and its own switch under the draft. */
export function placement(view: GroupsEditView, draft: GroupsChange): Placed[] {
  const rows = [
    ...view.groups.flatMap((g) => g.members.map((m) => ({ m, was: g.name as string | null }))),
    ...view.ungrouped.map((m) => ({ m, was: null })),
  ];
  return rows.map(({ m, was }) => ({
    m,
    was,
    now: m.name in draft.members ? (draft.members[m.name] ?? null) : was,
    on: m.name in draft.switches ? draft.switches[m.name]! : m.enabled,
  }));
}

/** One staged change: where, what, from and to in words, and how to undo it alone. */
export interface ChangeItem {
  key: string;
  where: string;
  what: string;
  was: string;
  becomes: string;
  undo: (draft: GroupsChange) => GroupsChange;
}

function withoutKey<T>(o: Record<string, T>, k: string): Record<string, T> {
  const { [k]: _gone, ...rest } = o;
  return rest;
}

/** Every staged change, one item each; empty when nothing is staged. */
export function changeItems(
  view: GroupsEditView,
  draft: GroupsChange,
  after: GroupsEditView | null = null,
  limitWords?: LimitWords,
): ChangeItem[] {
  // The start a switch on gets is the module's: its check's answer (`after`) once it has one, else the view's `on_from`.
  const groupFrom = (name: string, start: string | undefined) =>
    after?.groups.find((x) => x.name === name)?.start ??
    laterOf(start, view.groups.find((x) => x.name === name)?.on_from ?? view.next_session);
  const ownFrom = (m: GroupsEditMember) =>
    (after === null ? undefined : [...after.groups.flatMap((g) => g.members), ...after.ungrouped].find((x) => x.name === m.name)?.start) ??
    m.on_from ??
    view.next_session;
  const out: ChangeItem[] = [];
  const before = startDraft(view).groups;
  for (const name of Object.keys(draft.groups).sort()) {
    const a = before[name];
    const b = draft.groups[name]!;
    const restore = (d: GroupsChange, key: keyof GroupSpec): GroupsChange => {
      const spec: GroupSpec = { ...d.groups[name]! };
      if (a === undefined || a[key] === undefined) delete spec[key];
      else (spec as unknown as Record<string, unknown>)[key] = a[key];
      return { ...d, groups: { ...d.groups, [name]: spec } };
    };
    if (a === undefined) {
      out.push({
        key: `new-${name}`,
        where: name,
        what: "new group",
        was: "—",
        becomes: b.enabled ? "on" : "off",
        undo: (d) => ({ ...d, groups: withoutKey(d.groups, name) }),
      });
      continue;
    }
    if (a.enabled !== b.enabled)
      out.push({
        key: `sw-${name}`,
        where: name,
        what: "group switch",
        was: a.enabled ? "on" : "off",
        becomes: b.enabled ? `on from ${groupFrom(name, b.start)}` : "off",
        undo: (d) => restore(d, "enabled"),
      });
    if (a.start !== b.start && !(a.enabled !== b.enabled))
      out.push({
        key: `st-${name}`,
        where: name,
        what: "start",
        was: a.start ?? "none",
        becomes: b.start ?? "none",
        undo: (d) => restore(d, "start"),
      });
    if (a.allocation !== b.allocation)
      out.push({
        key: `al-${name}`,
        where: name,
        what: "allocation",
        was: money(a.allocation),
        becomes: money(b.allocation),
        undo: (d) => restore(d, "allocation"),
      });
    if (a.max_risk !== b.max_risk)
      out.push({
        key: `mr-${name}`,
        where: name,
        what: "max risk",
        was: money(a.max_risk),
        becomes: money(b.max_risk),
        undo: (d) => restore(d, "max_risk"),
      });
    if (JSON.stringify(a.shares ?? {}) !== JSON.stringify(b.shares ?? {}))
      out.push({
        key: `sh-${name}`,
        where: name,
        what: "shares",
        was: shareWords(a.shares),
        becomes: shareWords(b.shares),
        undo: (d) => restore(d, "shares"),
      });
    for (const k of LIMIT_KEYS)
      if (a[k] !== b[k])
        out.push({
          key: `lim-${k}-${name}`,
          where: name,
          what: limitLabel(k, limitWords),
          was: limitValue(k, a[k], limitWords),
          becomes: limitValue(k, b[k], limitWords),
          undo: (d) => restore(d, k),
        });
  }
  for (const g of view.groups) {
    if (g.name in draft.groups) continue;
    const spec = startDraft(view).groups[g.name]!;
    out.push({
      key: `del-${g.name}`,
      where: g.name,
      what: "group",
      was: "kept",
      becomes: "deleted",
      undo: (d) => ({ ...d, groups: { ...d.groups, [g.name]: spec } }),
    });
  }
  for (const r of placement(view, draft)) {
    const n = r.m.name;
    if (r.was !== r.now)
      out.push({
        key: `mv-${n}`,
        where: n,
        what: "group",
        was: r.was ?? "no group",
        becomes: r.now ?? "no group",
        undo: (d) => ({ ...d, members: withoutKey(d.members, n) }),
      });
    if (r.on !== r.m.enabled)
      out.push({
        key: `own-${n}`,
        where: n,
        what: "its own switch",
        was: r.m.enabled ? "on" : "off",
        becomes: r.on ? `on from ${ownFrom(r.m)}` : "off",
        undo: (d) => ({ ...d, switches: withoutKey(d.switches, n) }),
      });
    const set = draft.starts?.[n];
    if (set !== undefined && set !== r.m.start)
      out.push({
        key: `start-${n}`,
        where: n,
        what: "its own start",
        was: r.m.start ?? "none",
        becomes: set,
        undo: (d) => withoutStart(d, n),
      });
  }
  return out;
}

function shareWords(s: Record<string, number> | undefined): string {
  const e = Object.entries(s ?? {});
  return e.length === 0 ? "none" : e.map(([k, v]) => `${k} ${v}%`).join(", ");
}

/** The change to send: every group the draft keeps (one with no automation included: it must be off), the
 *  moves and the switches. A saved group the draft no longer holds is deleted by the save. */
export function changeToSend(view: GroupsEditView, draft: GroupsChange): GroupsChange {
  const rows = placement(view, draft);
  const used = new Set(rows.map((r) => r.now).filter((g): g is string => g !== null));
  const groups: Record<string, GroupSpec> = { ...draft.groups };
  for (const g of used) if (!(g in groups)) groups[g] = { enabled: false };
  const members: Record<string, string | null> = {};
  const switches: Record<string, boolean> = {};
  for (const r of rows) {
    if (r.was !== r.now) members[r.m.name] = r.now;
    if (r.on !== r.m.enabled) switches[r.m.name] = r.on;
  }
  const starts = Object.fromEntries(Object.entries(draft.starts ?? {}).filter(([n, d]) => d !== rows.find((r) => r.m.name === n)?.m.start));
  return Object.keys(starts).length > 0 ? { groups, members, switches, starts } : { groups, members, switches };
}

/** The draft with `name`'s own start no longer set. */
export function withoutStart(draft: GroupsChange, name: string): GroupsChange {
  const starts = withoutKey(draft.starts ?? {}, name);
  const { starts: _drop, ...rest } = draft;
  return Object.keys(starts).length > 0 ? { ...rest, starts } : rest;
}

/** The draft with automation `r` out of its group and its own switch off with it: in no group an automation
 *  answers to its own switch alone, so one switched on would otherwise start trading by itself at the next
 *  session. Both wait in the save bar, where its switch can be turned back on. A retired or already-off
 *  one keeps its switch as it is. */
export function removeFromGroup(draft: GroupsChange, r: Placed): GroupsChange {
  return {
    ...dropShare(draft, r.m.name, r.now),
    members: r.was === null ? withoutKey(draft.members, r.m.name) : { ...draft.members, [r.m.name]: null },
    switches: r.m.retired || !r.m.enabled ? withoutKey(draft.switches, r.m.name) : { ...draft.switches, [r.m.name]: false },
  };
}

/** The draft with automation `name` placed in group `to` (null for none), from the group `from` it is in
 *  under the draft, and its share of `from` dropped: a share is a member's, so it leaves with it (the
 *  module drops it from the group's dated budgets too). The drop is its own line in the save bar. */
export function moveTo(draft: GroupsChange, name: string, original: string | null, from: string | null, to: string | null): GroupsChange {
  const d = from === to ? draft : dropShare(draft, name, from);
  return { ...d, members: to === original ? withoutKey(d.members, name) : { ...d.members, [name]: to } };
}

function dropShare(draft: GroupsChange, name: string, from: string | null): GroupsChange {
  const spec = from === null ? undefined : draft.groups[from];
  if (from === null || spec?.shares === undefined || !(name in spec.shares)) return draft;
  const next: GroupSpec = { ...spec, shares: withoutKey(spec.shares, name) };
  if (Object.keys(next.shares!).length === 0) delete next.shares;
  return { ...draft, groups: { ...draft.groups, [from]: next } };
}

/** What a group's add list offers: every automation placed elsewhere, less the retired, which stay off
 *  wherever they sit. */
export function addable(rows: Placed[], target: string | null): Placed[] {
  return rows.filter((r) => r.now !== target && !r.m.retired);
}

/** The groups the draft leaves with no automation, and those of them switched on: a group with no
 *  automation is kept, but only off (the module refuses one on), so `on` holds the save until it is off
 *  or has a member. */
export function emptyGroups(view: GroupsEditView, draft: GroupsChange): { empty: string[]; on: string[] } {
  const used = new Set(placement(view, draft).map((r) => r.now));
  const empty = Object.keys(draft.groups)
    .filter((g) => !used.has(g))
    .sort();
  return { empty, on: empty.filter((g) => draft.groups[g]!.enabled) };
}

/** What a change does to trading: who starts and who stops, from the view now and the module's after. */
export function impact(view: GroupsEditView, after: GroupsEditView): { starts: GroupsEditMember[]; stops: GroupsEditMember[] } {
  const live = (s: AutomationState) => s === "on" || s === "waiting";
  const now = new Map([...view.groups.flatMap((g) => g.members), ...view.ungrouped].map((m) => [m.name, m]));
  const then = [...after.groups.flatMap((g) => g.members), ...after.ungrouped];
  return {
    starts: then.filter((m) => live(m.state) && !live(now.get(m.name)?.state ?? "off_own")),
    stops: then.filter((m) => !live(m.state) && live(now.get(m.name)?.state ?? "off_own")),
  };
}

// ---------------------------------------------------------------------------------------------------
// Shared pieces
// ---------------------------------------------------------------------------------------------------

const HELP: CardHelpContent = {
  title: "Automation groups",
  body: (
    <>
      <HelpSection title="When an automation trades">
        <p>
          Three things, all needed: its own switch is on, its group is on (an automation in no group answers to its own switch alone), and
          its start has come. Each automation's chip names the one that is missing.
        </p>
      </HelpSection>
      <HelpSection title="Switching on">
        <p>
          An automation switched on starts today while its entry is more than ten minutes away (the stream lead), so its chain is asked for
          in time and it has missed nothing that day; otherwise it starts the next trading day. A group switched on starts today only when
          every automation it switches on would. One with a forward rule keeps the start its rule reads from. A group switched off enters
          nothing; what its automations hold is still managed and settled.
        </p>
      </HelpSection>
      <HelpSection title="Allocation, max risk, shares">
        <p>
          Allocation is the group's capital, which a member sized by a percent of its allocation reads (its slice, or the whole for one
          sized by a percent of the group's allocation); max risk caps the group's open risk at once. A share gives one member its own slice
          of both, at most 100 percent in all, and needs an allocation or a max risk.
        </p>
      </HelpSection>
      <HelpSection title="A budget once a group has run">
        <p>
          Once a group has run, its budget is read-only: "Change from next session" makes the change start at the next session, and the
          sessions before keep the budget they ran on, so its record reads each trade against the budget its session carried. The suggested
          allocation is the most its members can have at risk at once, from their own sizes and strikes.
        </p>
      </HelpSection>
      <HelpSection title="Retired">
        <p>
          A retired automation's switch is locked here. Reinstate it at the foot of its own page; it then stays off until you switch it on.
        </p>
      </HelpSection>
      <HelpSection title="Saving">
        <p>
          Changes wait in the bar along the bottom with a blue dot on each switch you moved. The bar says what they do to trading by the
          automations module's own check, and Save writes them together to the automations config, with a backup. Paper only: nothing here
          places an order.
        </p>
      </HelpSection>
    </>
  ),
};

function numberOrUndefined(text: string): number | undefined {
  const t = text.trim().replace(/,/g, "");
  if (t === "") return undefined;
  const n = Number(t);
  return Number.isFinite(n) ? n : undefined;
}

function Crumbs({ group, automation }: { group?: string; automation?: string }) {
  return (
    <nav className="grp-crumbs" aria-label="Where you are">
      <Link to="/automations/groups">groups</Link>
      {group !== undefined && (
        <>
          {" / "}
          {automation === undefined ? (
            <b>{group === NONE ? "in no group" : group}</b>
          ) : (
            <Link to={`/automations/groups?group=${encodeURIComponent(group)}`}>{group === NONE ? "in no group" : group}</Link>
          )}
        </>
      )}
      {automation !== undefined && (
        <>
          {" / "}
          <b>{automation}</b>
        </>
      )}
    </nav>
  );
}

function OwnSwitch({ m, on, staged, onChange }: { m: GroupsEditMember; on: boolean; staged: boolean; onChange: (on: boolean) => void }) {
  if (m.retired) return <LockedSwitch />;
  return <Toggle on={on} label={`${m.name}: its own switch`} pending={staged} onChange={onChange} />;
}

type Paper = {
  trades: Record<string, number>;
  net: Record<string, number | null>;
  open: Record<string, number>;
  /** What each automation holds open, at its mark: stands where a net would while nothing has closed. */
  marked: Record<string, AutomationsOpenMark>;
  /** Its closed trades settled at a floor, and its net without them (null when none is measured). */
  floor: Record<string, number>;
  priced: Record<string, number | null>;
  /** Its closed trades by modelled kind, the floor among them. */
  kinds: Record<string, ModelledCounts>;
};

/**
 * Over a set of automations: the floor count and the net without those trades (`priced` null when none
 * is measured), and the closed trades by modelled kind (`counts`), with `any` how many carry a kind.
 */
function floorOf(paper: Paper, names: readonly string[]): { n: number; priced: number | null; counts: ModelledCounts; any: number } {
  let n = 0;
  let priced: number | null = null;
  const counts: ModelledCounts = {};
  for (const a of names) {
    n += paper.floor[a] ?? 0;
    const p = paper.priced[a];
    if (typeof p === "number") priced = (priced ?? 0) + p;
    for (const [k, c] of Object.entries(paper.kinds[a] ?? {}) as Array<[ModelledKind, number]>) counts[k] = (counts[k] ?? 0) + c;
  }
  const any = Object.values(counts).reduce((t, c) => t + c, 0);
  return { n, priced: priced === null ? null : Math.round(priced * 100) / 100, counts, any };
}

function usePaper(): Paper {
  const perf = useAutomationsPerformance();
  const book = useAutomations();
  const trades: Record<string, number> = {};
  const net: Record<string, number | null> = {};
  const floor: Record<string, number> = {};
  const priced: Record<string, number | null> = {};
  const kinds: Record<string, ModelledCounts> = {};
  for (const [arm, line] of Object.entries(perf.data?.arms ?? {})) {
    trades[arm] = line.trades;
    net[arm] = line.net;
    floor[arm] = line.floorSettled ?? 0;
    priced[arm] = line.netPriced ?? null;
    kinds[arm] = lineCounts(line);
  }
  const open: Record<string, number> = {};
  for (const p of book.data?.positions ?? []) if (p.status === "open") open[p.arm] = (open[p.arm] ?? 0) + 1;
  return { trades, net, open, marked: perf.data?.open ?? {}, floor, priced, kinds };
}

/**
 * The index's note: how many closed trades across the groups were modelled, by kind, and each group's
 * net without its floor closes, since the table has no total row and a touch screen has no hover.
 */
function IndexFloorNote({ view, draft, paper }: { view: GroupsEditView; draft: GroupsChange; paper: Paper }) {
  const rows = placement(view, draft);
  const byGroup = [...Object.keys(draft.groups).sort(), null]
    .map((g) => ({
      g,
      f: floorOf(
        paper,
        rows.filter((r) => r.now === g).map((r) => r.m.name),
      ),
    }))
    .filter(({ f }) => f.any > 0);
  if (byGroup.length === 0) return null;
  const counts: ModelledCounts = {};
  for (const { f } of byGroup)
    for (const [k, c] of Object.entries(f.counts) as Array<[ModelledKind, number]>) counts[k] = (counts[k] ?? 0) + c;
  const detail = byGroup
    .filter(({ f }) => f.n > 0)
    .map(({ g, f }) => {
      const it = f.n === 1 ? "it" : "them";
      return `${g ?? "In no group"}: ${f.priced === null ? `no measured trade without ${it}` : `${fmtMoney(f.priced)} without ${it}`}.`;
    })
    .join(" ");
  return <ModelledNote counts={counts} noun="trade" detail={detail || undefined} />;
}

/** A group's members table note: the count, and the members' net without them. */
function MembersFloorNote({ names, paper }: { names: readonly string[]; paper: Paper }) {
  const f = floorOf(paper, names);
  if (f.any === 0) return null;
  const who = names.filter((a) => lineKinds({ modelled: paper.kinds[a] }).length > 0);
  return <ModelledNote counts={f.counts} noun="trade" scope={`of ${who.join(", ")}`} withoutFloor={f.priced} />;
}

// ---------------------------------------------------------------------------------------------------
// Level 1: every group
// ---------------------------------------------------------------------------------------------------

function GroupsIndex({
  view,
  draft,
  edit,
  paper,
}: {
  view: GroupsEditView;
  draft: GroupsChange;
  edit: (d: GroupsChange) => void;
  paper: Paper;
}) {
  const [newName, setNewName] = useState("");
  const rows = placement(view, draft);
  const nameOk = /^[A-Za-z0-9][A-Za-z0-9._-]{0,46}$/.test(newName) && !(newName in draft.groups);
  const groupRow = (name: string | null) => {
    const members = rows.filter((r) => r.now === name);
    const live = members.filter((r) => r.m.state === "on" || r.m.state === "waiting").length;
    const spec = name === null ? undefined : draft.groups[name];
    const was = name === null ? undefined : view.groups.find((g) => g.name === name);
    const verdicts = { passed: 0, failed: 0, no_verdict: 0 } as Record<string, number>;
    for (const r of members) if (r.m.verdict !== null) verdicts[r.m.verdict] = (verdicts[r.m.verdict] ?? 0) + 1;
    const open = members.reduce((s, r) => s + (paper.open[r.m.name] ?? 0), 0);
    const nets = members.map((r) => paper.net[r.m.name]).filter((v): v is number => typeof v === "number");
    const closedTrades = members.reduce((s, r) => s + (paper.trades[r.m.name] ?? 0), 0);
    const floor = floorOf(
      paper,
      members.map((r) => r.m.name),
    );
    const key = name ?? NONE;
    return (
      <tr key={key}>
        <td>
          <Link to={`/automations/groups?group=${encodeURIComponent(key)}`}>{name ?? "in no group"}</Link>
          {floor.any > 0 && (
            <>
              {" "}
              <ModelledChip kinds={lineKinds({ modelled: floor.counts })} />
            </>
          )}
        </td>
        <td>
          {spec === undefined ? (
            <span className="muted">—</span>
          ) : (
            <span
              title={members.length === 0 && !spec.enabled ? "Add an automation to it first: a group with none cannot be on." : undefined}
            >
              <Toggle
                on={spec.enabled}
                label={`${name}: group switch`}
                pending={was !== undefined && was.enabled !== spec.enabled}
                disabled={members.length === 0 && !spec.enabled}
                onChange={(on) => edit({ ...draft, groups: { ...draft.groups, [name!]: { ...spec, enabled: on } } })}
              />
            </span>
          )}
        </td>
        <td className="num">{members.length}</td>
        <td className="num">
          {live} of {members.length}
        </td>
        <td className="muted">
          {spec === undefined
            ? "—"
            : spec.allocation !== undefined || spec.max_risk !== undefined
              ? `${money(spec.allocation)} · cap ${money(spec.max_risk)}`
              : "none"}
        </td>
        <td>
          <span className="grp-cell">
            {verdicts["passed"]! > 0 && <span className="chip chip-ok">passed {verdicts["passed"]}</span>}
            {verdicts["failed"]! > 0 && <span className="chip chip-warn">failed {verdicts["failed"]}</span>}
            {verdicts["no_verdict"]! > 0 && <span className="chip">no verdict {verdicts["no_verdict"]}</span>}
          </span>
        </td>
        <td className="num">{open}</td>
        <td className="num">
          {netOrOpen(
            closedTrades,
            nets.length ? fmtMoney(nets.reduce((a, b) => a + b, 0)) : "—",
            sumOpen(members.map((r) => paper.marked[r.m.name])),
          )}
        </td>
        <td className="grp-actions">
          {spec !== undefined && members.length === 0 && (
            <button
              type="button"
              className="btn"
              aria-label={`Delete ${name}`}
              onClick={() => edit({ ...draft, groups: withoutKey(draft.groups, name!) })}
            >
              Delete group
            </button>
          )}
          <Link className="btn" to={`/automations/groups?group=${encodeURIComponent(key)}`}>
            Open ›
          </Link>
        </td>
      </tr>
    );
  };
  return (
    <>
      <Section concept="stand" tag="the groups" question="What is trading now, and what stops the rest?">
        <FliesTile title="on" value={String(view.counts.on)} tone="dim" foot="its group on, its own switch on, its start come" />
        <FliesTile title="waiting on a start" value={String(view.counts.waiting)} tone="dim" foot="switched on, joining at their start" />
        <FliesTile title="off by its group" value={String(view.counts.off_group)} tone="dim" foot="its own switch on, its group off" />
        <FliesTile
          title="off by its own switch"
          value={String(view.counts.off_own)}
          tone="dim"
          foot={`a Builder save is off until switched on${view.counts.retired ? ` · ${view.counts.retired} more retired, locked off` : ""}`}
        />
      </Section>
      <Section concept="room" tag="the sets" question="Which sets are switched on, and how is each doing?">
        <Card title="groups" collapseKey="automations-groups-index" className="lv-12" help={HELP}>
          <div className="table-scroll">
            <table className="data-table grp-table">
              <thead>
                <tr>
                  <th>group</th>
                  <th>switch</th>
                  <th className="num">members</th>
                  <th className="num">on or waiting</th>
                  <th>budget</th>
                  <th>research verdicts</th>
                  <th className="num">open</th>
                  <th className="num">net, all</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {Object.keys(draft.groups)
                  .sort()
                  .map((g) => groupRow(g))}
                {groupRow(null)}
              </tbody>
            </table>
          </div>
          <IndexFloorNote view={view} draft={draft} paper={paper} />
          <div className="grp-new">
            <label className="builder-lbl" htmlFor="grp-new-name">
              new group
            </label>
            <input
              id="grp-new-name"
              className="builder-input"
              value={newName}
              placeholder="name"
              onChange={(e) => setNewName(e.currentTarget.value)}
            />
            <button
              type="button"
              className="btn"
              disabled={!nameOk}
              onClick={() => {
                edit({ ...draft, groups: { ...draft.groups, [newName]: { enabled: false } } });
                setNewName("");
              }}
            >
              + New group
            </button>
            <span className="muted">
              A new group is saved off. Open it to add its automations; it can be switched on once one is in it.
            </span>
          </div>
        </Card>
      </Section>
    </>
  );
}

// ---------------------------------------------------------------------------------------------------
// Level 2: one group
// ---------------------------------------------------------------------------------------------------

/** What each budget field means, behind the ? beside it. */
export const GROUP_TIPS: Record<"allocation" | "max_risk" | "share" | "budget" | "limits", string> = {
  limits:
    "What the group's members may hold together: the most entries it makes in a session, the most it holds at once, and one bet per symbol and side. An entry one of them stops is skipped and counted under the rule that stopped it. Like the budget, they are read-only once the group has run: a change starts at the next session.",
  allocation:
    "The group's money. It is what the group's % net and % drawdown are read against, and the pot an automation sized as a percent of its allocation sizes from. It changes no trade of an automation with a fixed size.",
  max_risk:
    "The most all the group's automations together may have at risk at once: each open trade's maximum loss, added up. An entry that would go over is cut to the contracts that fit, or refused when not one fits.",
  share:
    "One automation's slice of the group's max risk and allocation, at most 100 percent across the group. It caps that automation's own risk at once, and is the money it sizes from if it is sized by a percent of its allocation (one sized by a percent of the group's allocation sizes from the whole). Without one, it has only the group's cap, shared first come, first served.",
  budget:
    "The allocation, max risk and shares together. Once the group has run they are read-only, so its record keeps the budget each session ran on: a change starts at the next session.",
};

/** A ? beside a field that opens what it means; `left` opens it leftwards, for a column near the right edge. */
export function FieldTip({
  id,
  label,
  left = false,
  text,
}: {
  id: keyof typeof GROUP_TIPS;
  label: string;
  left?: boolean;
  /** The module's own words, where it has them; else the page's. */
  text?: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <span className="grp-tipwrap">
      <button
        type="button"
        className={open ? "wiz-q is-open" : "wiz-q"}
        aria-label={label}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        ?
      </button>
      {open && (
        <span className={left ? "grp-tip-pop is-left" : "grp-tip-pop"} role="note">
          {text ?? GROUP_TIPS[id]}
        </span>
      )}
    </span>
  );
}

/** The group's budget as its members' pinned backtests read it: a suggestion for the max risk and the
 *  shares, and the worst fall an allocation would have had to absorb. The backtest package's reading,
 *  shown; nothing is applied until a Use button is pressed. */
function FromBacktest({ name, spec, onChange }: { name: string; spec: GroupSpec; onChange: (next: GroupSpec) => void }) {
  const q = useGroupBudget(name);
  const d = q.data;
  const head = <b>From the backtest:</b>;
  if (q.isLoading) return <CardWait shape="lines" rows={2} />;
  if (q.error || !d)
    return (
      <p className="muted grp-hint">
        {head} could not be read{q.error ? `: ${String(q.error)}` : "."}
      </p>
    );
  if (d.error !== null)
    return (
      <p className="muted grp-hint">
        {head} could not be read: {d.error}
      </p>
    );
  if (d.missing.length > 0)
    return (
      <p className="muted grp-hint grp-suggest">
        {head} not yet. {d.missing.join(", ")} {d.missing.length === 1 ? "has" : "have"} no pinned backtest run; pin one on each
        automation's Builder page.
      </p>
    );
  if (d.withheld) return <p className="muted grp-hint">{head} withheld while results built on licensed data are hidden.</p>;
  const r = d.reading;
  if (r === null) return null;
  if (r.max_risk === undefined || r.shares === undefined)
    return (
      <p className="muted grp-hint">
        {head} none: {r.why ?? "no figure"}.
      </p>
    );
  const shares = r.shares;
  const cut = Object.entries(r.cut ?? {});
  return (
    <div className="grp-hint grp-from-bt">
      <p className="muted grp-suggest">
        {head} max risk {money(r.max_risk)}, the most its members held at once over {r.sessions} sessions ({r.overlap?.[0]} to{" "}
        {r.overlap?.[1]}), so it would have refused nothing they entered.
        {spec.max_risk !== r.max_risk && (
          <button type="button" className="btn" onClick={() => onChange({ ...spec, max_risk: r.max_risk! })}>
            Use {money(r.max_risk)}
          </button>
        )}
      </p>
      <p className="muted grp-suggest">
        Shares, each one's own most at once as a percent of {money(r.max_risk)}:{" "}
        {Object.entries(shares)
          .map(([n, v]) => `${n} ${v}%`)
          .join(", ")}
        .
        {JSON.stringify(spec.shares ?? {}) !== JSON.stringify(shares) && (
          <button type="button" className="btn" onClick={() => onChange({ ...spec, max_risk: spec.max_risk ?? r.max_risk!, shares })}>
            Use these shares
          </button>
        )}
      </p>
      {r.scaled && (
        <p className="grp-warn">
          Their peaks fell on different sessions, so the shares are scaled to fit 100 percent.
          {cut.length > 0 &&
            ` At these shares ${cut.map(([n, c]) => `${n} would have been cut on ${c} session${c === 1 ? "" : "s"}`).join(", ")}.`}
        </p>
      )}
      {(r.unshared ?? []).length > 0 && (
        <p className="muted">
          No share for {(r.unshared ?? []).join(", ")}: {(r.unshared ?? []).length === 1 ? "it" : "they"} held nothing in{" "}
          {(r.unshared ?? []).length === 1 ? "its run" : "their runs"}, so only the group&apos;s cap applies.
        </p>
      )}
      {r.drawdown !== undefined && (
        <p className="muted">Its worst fall over those sessions: {money(r.drawdown)}, what an allocation would have had to absorb.</p>
      )}
      <p className="muted">
        Runs: {(r.members ?? []).map((m) => `${m.name} ${m.run.slice(-10)} (${m.trades} trade${m.trades === 1 ? "" : "s"})`).join(", ")}
        {r.licensed ? ", built on licensed data" : ""}.
        {(r.members ?? []).some((m) => m.trades < 20) &&
          " Fewer than 20 trades in a run is a thin read: treat these figures as a starting point."}
      </p>
    </div>
  );
}

function budgetWords(b: { allocation?: number; max_risk?: number; shares?: Record<string, number> } | undefined): string {
  if (b === undefined || (b.allocation === undefined && b.max_risk === undefined)) return "no budget";
  const parts = [
    b.allocation !== undefined ? `allocation ${money(b.allocation)}` : null,
    b.max_risk !== undefined ? `max risk ${money(b.max_risk)}` : null,
  ];
  const shares = Object.keys(b.shares ?? {}).length;
  return parts.filter(Boolean).join(" · ") + (shares ? ` · ${shares} share${shares === 1 ? "" : "s"}` : "");
}

/** A limit's hint: the module's own words for it, then when a change starts once the group has run. */
function limitHint(k: LimitKey, words: LimitWords, starts: string | null): string {
  const about = words?.[k]?.about ?? "Blank: any.";
  return starts === null ? about : `${about} Starts ${starts}, the next session.`;
}

/** The limits a group runs on today, one sentence each; "none" where it sets none. */
function LimitList({ today, words }: { today: Partial<GroupSpec> | undefined; words: LimitWords }) {
  const said = limitSentences(today, words);
  if (said.length === 0) return <span className="num">none</span>;
  return (
    <ul className="grp-limits">
      {said.map((s) => (
        <li key={s}>{s}</li>
      ))}
    </ul>
  );
}

function GroupControls({
  name,
  spec,
  was,
  info,
  empty = false,
  nextSession,
  onFrom,
  onChange,
}: {
  name: string;
  spec: GroupSpec;
  was: GroupSpec | undefined;
  info: GroupsEditGroup | undefined;
  /** It has no automation under the draft: it cannot be switched on. */
  empty?: boolean;
  nextSession: string;
  /** The start switching it on now gives it (the module's `on_from`). */
  onFrom: string;
  onChange: (next: GroupSpec) => void;
}) {
  const [unlocked, setUnlocked] = useState(false);
  const words = useGroupWords().limits;
  const set = (key: "allocation" | "max_risk" | "per_day" | "max_open", text: string) => {
    const v = key === "per_day" || key === "max_open" ? limitCount(text) : numberOrUndefined(text);
    if (v === null) return false;
    const next: GroupSpec = { ...spec };
    if (v === undefined) delete next[key];
    else next[key] = v;
    if (next.allocation === undefined && next.max_risk === undefined) delete next.shares;
    onChange(next);
    return true;
  };
  const setExclude = (v: string) => {
    const next: GroupSpec = { ...spec };
    if (v === "") delete next.exclude;
    else next.exclude = v as NonNullable<GroupSpec["exclude"]>;
    onChange(next);
  };
  const switchingOn = spec.enabled && was !== undefined && !was.enabled;
  const dated = info?.budget?.dated === true;
  const pending = info?.budget?.pending ?? null;
  const budgetMoved =
    was !== undefined &&
    (was.allocation !== spec.allocation ||
      was.max_risk !== spec.max_risk ||
      JSON.stringify(was.shares ?? {}) !== JSON.stringify(spec.shares ?? {}) ||
      limitsMoved(was, spec));
  const readOnly = dated && !unlocked && !budgetMoved;
  const suggested = info?.suggested;
  const unknown = (suggested?.members ?? []).filter((m) => m.risk === null);
  return (
    <div className="grp-controls-wrap">
      <div className="grp-head-row">
        <span className="builder-lbl">group</span>
        <Toggle
          on={spec.enabled}
          label={`${name}: group switch`}
          big
          pending={was !== undefined && was.enabled !== spec.enabled}
          disabled={empty && !spec.enabled}
          onChange={(on) => onChange({ ...spec, enabled: on })}
        />
        <span className="muted grp-hint">
          {empty
            ? spec.enabled
              ? "No automation is left in it, so it cannot stay on: switch it off, or keep one in it."
              : "No automation in it yet: it can be switched on once one is added."
            : spec.enabled
              ? switchingOn
                ? `On from ${laterOf(spec.start, onFrom)}: today only while every automation it switches on has its entry still ahead.`
                : "On: its switched-on automations trade."
              : "Off: nothing in this group enters. What it holds is still managed."}
        </span>
      </div>
      <div className={readOnly ? "builder-grid grp-controls grp-ro" : "builder-grid grp-controls"}>
        <div className="builder-f">
          <label className="builder-lbl" htmlFor={`grp-${name}-start`}>
            start
          </label>
          <input
            id={`grp-${name}-start`}
            className="builder-input"
            type="date"
            value={spec.start ?? ""}
            onChange={(e) => {
              const v = e.currentTarget.value;
              const next = { ...spec };
              if (v === "") delete next.start;
              else next.start = v;
              onChange(next);
            }}
          />
          <span className="muted grp-hint">First session; blank: none.</span>
        </div>
        {readOnly ? (
          <>
            <div className="builder-f grp-budget-ro">
              <span className="builder-lbl">
                budget
                <FieldTip id="budget" label="What is the budget?" />
              </span>
              <span className="num">{budgetWords(info?.budget?.today)}</span>
              <span className="muted grp-hint">
                Read-only while it runs, so its record keeps the budget and limits each session ran on.
              </span>
            </div>
            <div className="builder-f grp-budget-ro">
              <span className="builder-lbl">
                limits
                <FieldTip id="limits" label="What are the limits?" />
              </span>
              <LimitList today={info?.budget?.today} words={words} />
              {pending !== null && (
                <span className="grp-hint grp-pending">
                  Changes to {pendingWords(info?.budget?.today, pending, words)} from {pending.from}.
                </span>
              )}
            </div>
            <div className="builder-f grp-change">
              <button type="button" className="btn" onClick={() => setUnlocked(true)}>
                Change from next session
              </button>
              <span className="muted grp-hint">The budget and the limits change together, from the next session.</span>
            </div>
          </>
        ) : (
          <>
            {(["allocation", "max_risk"] as const).map((k) => (
              <div className="builder-f" key={k}>
                <span className="builder-lbl">
                  <label htmlFor={`grp-${name}-${k}`}>{k === "allocation" ? "allocation" : "max risk"}</label>
                  <FieldTip id={k} label={k === "allocation" ? "What is the allocation?" : "What is the max risk?"} />
                </span>
                <input
                  key={`${k}-${String(spec[k] ?? "")}`}
                  id={`grp-${name}-${k}`}
                  className="builder-input"
                  type="number"
                  inputMode="decimal"
                  step="any"
                  min={0}
                  placeholder="none"
                  defaultValue={spec[k] ?? ""}
                  onBlur={(e) => set(k, e.currentTarget.value)}
                />
                <span className="muted grp-hint">
                  {dated ? `Dollars; starts ${nextSession}, the next session.` : "Dollars, above 0; blank: none."}
                </span>
              </div>
            ))}
            {(["per_day", "max_open"] as const).map((k) => (
              <div className="builder-f" key={k}>
                <span className="builder-lbl">
                  <label htmlFor={`grp-${name}-${k}`}>{limitLabel(k, words)}</label>
                  <FieldTip id="limits" label={`What is ${limitLabel(k, words)}?`} text={words?.[k]?.about} />
                </span>
                <input
                  key={`${k}-${String(spec[k] ?? "")}`}
                  id={`grp-${name}-${k}`}
                  className="builder-input"
                  type="number"
                  inputMode="numeric"
                  step={1}
                  min={1}
                  placeholder="any"
                  defaultValue={spec[k] ?? ""}
                  onBlur={(e) => {
                    // Not a whole number above 0: nothing is staged, and the field shows the limit again.
                    if (!set(k, e.currentTarget.value)) e.currentTarget.value = String(spec[k] ?? "");
                  }}
                />
                <span className="muted grp-hint">{limitHint(k, words, dated ? nextSession : null)}</span>
              </div>
            ))}
            <div className="builder-f">
              <span className="builder-lbl">
                <label htmlFor={`grp-${name}-exclude`}>{limitLabel("exclude", words)}</label>
                <FieldTip id="limits" label={`What is ${limitLabel("exclude", words)}?`} text={words?.exclude?.about} />
              </span>
              <select
                id={`grp-${name}-exclude`}
                className="builder-input"
                value={spec.exclude ?? ""}
                onChange={(e) => setExclude(e.currentTarget.value)}
              >
                {Object.keys(words?.exclude?.choices ?? { "": "", same_side: "", same_side_expiry: "" }).map((v) => (
                  <option key={v} value={v}>
                    {limitValue("exclude", v === "" ? undefined : v, words)}
                  </option>
                ))}
              </select>
              <span className="muted grp-hint">{dated ? `Starts ${nextSession}, the next session.` : "Blank: allowed."}</span>
            </div>
          </>
        )}
      </div>
      {suggested !== undefined && (
        <p className="muted grp-hint grp-suggest">
          {suggested.allocation !== null ? (
            <>
              Suggested allocation {money(suggested.allocation)}: the most its {suggested.members.length} member
              {suggested.members.length === 1 ? "" : "s"} can have at risk at once, from their own sizes and strikes.{" "}
              {spec.allocation !== suggested.allocation && !readOnly && (
                <button type="button" className="btn" onClick={() => onChange({ ...spec, allocation: suggested.allocation! })}>
                  Use {money(suggested.allocation)}
                </button>
              )}
            </>
          ) : unknown.length > 0 ? (
            `No suggested allocation: ${unknown.map((m) => `${m.name} (${m.why ?? "no bound"})`).join(", ")}.`
          ) : (
            "No suggested allocation: no member to count."
          )}
        </p>
      )}
      {info !== undefined && <FromBacktest name={name} spec={spec} onChange={onChange} />}
    </div>
  );
}

/** Each automation as the module's check says it would be after the staged change; empty with none staged. */
type After = Map<string, GroupsEditMember>;

function afterMap(check: GroupsCheckResult | null): After {
  const a = check?.after;
  return new Map(a ? [...a.groups.flatMap((g) => g.members), ...a.ungrouped].map((m) => [m.name, m]) : []);
}

function GroupPage({
  view,
  draft,
  edit,
  paper,
  group,
  after,
}: {
  view: GroupsEditView;
  draft: GroupsChange;
  edit: (d: GroupsChange) => void;
  paper: Paper;
  group: string;
  after: After;
}) {
  const [adding, setAdding] = useState(false);
  const [showRetired, setShowRetired] = useState(true);
  const readings = useAutomationsReadings();
  const readingOf = (name: string) => readings.data?.automations.find((a) => a.name === name);
  const none = group === NONE;
  const target: string | null = none ? null : group;
  const rows = placement(view, draft);
  // A member staged to leave stays listed, marked, until the save, so Keep can bring it back.
  const leaving = (r: Placed) => !none && r.was === target && r.now === null;
  const inGroup = rows.filter((r) => r.now === target || leaving(r));
  const members = inGroup.filter((r) => !r.m.retired);
  const retiredRows = inGroup.filter((r) => r.m.retired);
  const others = addable(rows, target);
  const info = none ? undefined : view.groups.find((g) => g.name === group);
  const spec = none ? undefined : draft.groups[group];
  const was = none ? undefined : startDraft(view).groups[group];
  const groupNames = Object.keys(draft.groups).sort();
  if (!none && spec === undefined) return <p className="muted">No group named {group}.</p>;
  const budget = spec !== undefined && (spec.allocation !== undefined || spec.max_risk !== undefined);
  const shareTotal = Object.values(spec?.shares ?? {}).reduce((a, b) => a + b, 0);
  const move = (name: string, to: string | null) => {
    const r = rows.find((x) => x.m.name === name);
    edit(moveTo(draft, name, r?.was ?? null, r?.now ?? null, to));
  };
  const flip = (r: Placed, on: boolean) =>
    edit({ ...draft, switches: on === r.m.enabled ? withoutKey(draft.switches, r.m.name) : { ...draft.switches, [r.m.name]: on } });
  const keep = (r: Placed) =>
    edit({ ...draft, members: withoutKey(draft.members, r.m.name), switches: withoutKey(draft.switches, r.m.name) });
  const remove = (r: Placed) => edit(removeFromGroup(draft, r));
  const share = (name: string, pct: number | undefined) => {
    const s = draft.groups[group]!;
    const shares = { ...(s.shares ?? {}) };
    if (pct === undefined) delete shares[name];
    else shares[name] = pct;
    const next: GroupSpec = { ...s, shares };
    if (Object.keys(shares).length === 0) delete next.shares;
    edit({ ...draft, groups: { ...draft.groups, [group]: next } });
  };
  return (
    <>
      <Crumbs group={group} />
      {spec !== undefined && (
        <Section concept="room" tag="the group" question={`Is ${group} on, from when, and with what budget and limits?`}>
          <Card title={`group ${group}`} collapseKey={`automations-group-${group}`} className="lv-12" help={HELP}>
            <GroupControls
              name={group}
              spec={spec}
              was={was}
              info={info}
              empty={!rows.some((r) => r.now === group)}
              nextSession={view.next_session}
              onFrom={info?.on_from ?? view.next_session}
              onChange={(s) => edit({ ...draft, groups: { ...draft.groups, [group]: s } })}
            />
          </Card>
        </Section>
      )}
      <Section
        concept="stand"
        tag="the members"
        question={
          none ? "Which automations are in no group, and are they on?" : "Which of its automations would trade, and why not the others?"
        }
      >
        <Card
          title={none ? "in no group" : "members"}
          collapseKey={`automations-group-${group}-members`}
          className="lv-12"
          help={HELP}
          controls={
            <span className="grp-cell">
              {members.some((r) => !r.on) && (
                <button
                  type="button"
                  className="btn"
                  onClick={() =>
                    edit(
                      members.reduce(
                        (d, r) =>
                          r.on
                            ? d
                            : { ...d, switches: r.m.enabled ? withoutKey(d.switches, r.m.name) : { ...d.switches, [r.m.name]: true } },
                        draft,
                      ),
                    )
                  }
                >
                  Switch all on
                </button>
              )}
            </span>
          }
        >
          {inGroup.length === 0 ? (
            <p className="muted">No members yet. The group is kept, off; add an automation to be able to switch it on.</p>
          ) : (
            <div className="table-scroll">
              <table className="data-table grp-table">
                <thead>
                  <tr>
                    <th aria-label="shape"></th>
                    <th>automation</th>
                    <th>underlying</th>
                    <th>its own switch</th>
                    <th>what happens</th>
                    <th>research verdict</th>
                    <th>vs backtest</th>
                    <th>readiness</th>
                    {!none && (
                      <th>
                        share %
                        <FieldTip id="share" label="What is a share?" left />
                      </th>
                    )}
                    <th className="num">open</th>
                    <th className="num">net, all</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {[...members, ...(showRetired ? retiredRows : [])].map((r, i) => {
                    const staged = r.was !== r.now || r.on !== r.m.enabled;
                    // With anything staged, every row says what the module's check says it would be.
                    const shown = after.get(r.m.name) ?? r.m;
                    const fold =
                      i === members.length && retiredRows.length > 0 ? (
                        <tr key="retired-fold" className="grp-fold">
                          <td colSpan={none ? 11 : 12}>
                            <button
                              type="button"
                              className="grp-fold-btn"
                              aria-expanded={showRetired}
                              onClick={() => setShowRetired(!showRetired)}
                            >
                              {showRetired ? "▾" : "▸"} Retired ({retiredRows.length})
                            </button>
                          </td>
                        </tr>
                      ) : null;
                    const row = (
                      <tr
                        key={r.m.name}
                        className={
                          [
                            staged ? "grp-staged" : "",
                            r.m.retired ? "grp-retired" : "",
                            shown.state === "on" || shown.state === "waiting" ? "" : "grp-dim",
                          ]
                            .filter(Boolean)
                            .join(" ") || undefined
                        }
                      >
                        <td className="grp-shape">
                          <ShapeIcon shape={r.m.shape} label={r.m.name} />
                        </td>
                        <td>
                          <Link to={automationHref(r.m.name)} className="num">
                            {r.m.name}
                          </Link>
                          {lineKinds({ modelled: paper.kinds[r.m.name] }).length > 0 && (
                            <>
                              {" "}
                              <ModelledChip kinds={lineKinds({ modelled: paper.kinds[r.m.name] })} />
                            </>
                          )}
                          {leaving(r) ? (
                            <span className="chip chip-warn grp-moved">leaving</span>
                          ) : (
                            r.was !== r.now && <span className="chip chip-info grp-moved">moved here</span>
                          )}
                        </td>
                        <td>{r.m.symbol ?? "—"}</td>
                        <td>
                          <OwnSwitch m={r.m} on={r.on} staged={r.on !== r.m.enabled} onChange={(on) => flip(r, on)} />
                        </td>
                        <td>
                          {staged && !after.has(r.m.name) ? <span className="muted">Asking the module…</span> : <Outcome m={shown} />}
                          {r.m.retired && (
                            <>
                              {" "}
                              <Link className="grp-why" to={`${automationHref(r.m.name)}#automation-retired`}>
                                why ›
                              </Link>
                            </>
                          )}
                        </td>
                        <td>
                          <Verdict v={r.m.verdict} />
                        </td>
                        <td>
                          <ReadingChip row={readingOf(r.m.name)} />
                        </td>
                        <td>{!r.m.retired && <ReadinessFor name={r.m.name} fold />}</td>
                        {!none && (
                          <td>
                            {budget ? (
                              <input
                                key={`${r.m.name}-${String(spec?.shares?.[r.m.name] ?? "")}`}
                                className="builder-input grp-num"
                                type="number"
                                inputMode="decimal"
                                step="any"
                                min={0}
                                max={100}
                                aria-label={`${r.m.name} share percent`}
                                placeholder="none"
                                defaultValue={spec?.shares?.[r.m.name] ?? ""}
                                onBlur={(e) => share(r.m.name, numberOrUndefined(e.currentTarget.value))}
                              />
                            ) : (
                              <span className="muted">needs a budget</span>
                            )}
                          </td>
                        )}
                        <td className="num">{paper.open[r.m.name] ?? 0}</td>
                        <td className="num">
                          {netOrOpen(paper.trades[r.m.name] ?? 0, fmtMoney(paper.net[r.m.name] ?? null), paper.marked[r.m.name])}
                        </td>
                        <td className="grp-actions">
                          <Link
                            className="btn"
                            to={`/automations/groups?group=${encodeURIComponent(group)}&automation=${encodeURIComponent(r.m.name)}`}
                          >
                            Open ›
                          </Link>
                          {!none && r.now === target && (
                            <button
                              type="button"
                              className="btn"
                              title="Take it out of this group. Its own switch goes off with it, so it does not start trading on its own."
                              aria-label={`Remove ${r.m.name} from ${group}`}
                              onClick={() => remove(r)}
                            >
                              Remove
                            </button>
                          )}
                          {leaving(r) && (
                            <button type="button" className="btn" aria-label={`Keep ${r.m.name} in ${group}`} onClick={() => keep(r)}>
                              Keep
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                    return fold ? [fold, row] : row;
                  })}
                  {!showRetired && retiredRows.length > 0 && (
                    <tr className="grp-fold">
                      <td colSpan={none ? 11 : 12}>
                        <button type="button" className="grp-fold-btn" aria-expanded={false} onClick={() => setShowRetired(true)}>
                          ▸ Retired ({retiredRows.length})
                        </button>
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
          <MembersFloorNote names={inGroup.map((r) => r.m.name)} paper={paper} />
          {!none && (
            <div className="grp-add-bar">
              <button type="button" className="btn" aria-expanded={adding} onClick={() => setAdding(!adding)}>
                {adding ? "Done adding" : "+ Add automations"}
              </button>
            </div>
          )}
          {adding && !none && (
            <div className="grp-add" role="group" aria-label="Add automations">
              <span className="builder-lbl">add to {group}</span>
              {others.length === 0 ? (
                <span className="muted">Every automation not retired is in this group.</span>
              ) : (
                others.map((r) => (
                  <label key={r.m.name} className="grp-add-row">
                    <input type="checkbox" checked={false} onChange={() => move(r.m.name, group)} />
                    <span className="num">{r.m.name}</span>
                    <span className="muted">{r.now ?? "no group"}</span>
                    <Verdict v={r.m.verdict} />
                  </label>
                ))
              )}
            </div>
          )}
          {budget && (
            <p className="muted grp-hint">
              Shares: {shareTotal} of 100 percent given. A member without one has no slice of its own, only the group's cap.
            </p>
          )}
        </Card>
      </Section>
      {!none && <GroupUnitSection group={group} />}
    </>
  );
}

// ---------------------------------------------------------------------------------------------------
// Level 3: one automation
// ---------------------------------------------------------------------------------------------------

function Check({ ok, wait, children }: { ok: boolean; wait?: boolean; children: ReactNode }) {
  return (
    <li className={ok ? "grp-check is-ok" : wait ? "grp-check is-wait" : "grp-check is-no"}>
      <span aria-hidden="true">{ok ? "✓" : wait ? "◷" : "✕"}</span>
      <span>{children}</span>
    </li>
  );
}

function AutomationPage({
  view,
  draft,
  edit,
  paper,
  group,
  name,
}: {
  view: GroupsEditView;
  draft: GroupsChange;
  edit: (d: GroupsChange) => void;
  paper: Paper;
  group: string;
  name: string;
}) {
  const r = placement(view, draft).find((x) => x.m.name === name);
  if (r === undefined) return <p className="muted">No automation named {name}.</p>;
  const g = r.now;
  const gspec = g === null ? undefined : draft.groups[g];
  const gWas = g === null ? undefined : startDraft(view).groups[g];
  const groupOn = g === null || gspec?.enabled === true;
  const staged = draft.starts?.[name];
  const start = staged ?? (r.on !== r.m.enabled && r.on ? (r.m.on_from ?? view.next_session) : (r.m.from ?? r.m.start));
  const startLocked =
    r.m.retired !== null && r.m.retired !== undefined
      ? "Retired: reinstate it first."
      : r.m.forward && r.m.start !== null && r.m.start <= view.today
        ? `Its forward rule reads from ${r.m.start}, which has come, so it stays.`
        : null;
  const earliest = r.m.earliest ?? view.next_session;
  const gOn = view.groups.find((x) => x.name === g)?.on_from ?? view.next_session;
  const groupStart = gspec?.enabled && gWas && !gWas.enabled ? laterOf(gspec.start, gOn) : gspec?.start;
  const first =
    [start, groupStart]
      .filter((d): d is string => typeof d === "string")
      .sort()
      .pop() ?? null;
  const startCome = first === null || first <= view.today;
  const groupNames = Object.keys(draft.groups).sort();
  const budget = gspec !== undefined && (gspec.allocation !== undefined || gspec.max_risk !== undefined);
  return (
    <>
      <Crumbs group={group} automation={name} />
      <Section concept="stand" tag="the switches" question="Will it trade, and if not, what stops it?">
        <Card
          title="three things, all needed"
          collapseKey="automations-automation-switches"
          className="lv-8"
          help={HELP}
          warnings={r.m.retired ? undefined : <ReadinessFor name={name} />}
        >
          <ul className="grp-checks">
            <Check ok={groupOn}>
              {g === null ? (
                "In no group: it answers to its own switch alone"
              ) : (
                <>
                  Its group <Link to={`/automations/groups?group=${encodeURIComponent(g)}`}>{g}</Link> is {gspec?.enabled ? "on" : "off"}
                  {gWas !== undefined && gspec !== undefined && gWas.enabled !== gspec.enabled && (
                    <span className="chip chip-info">staged</span>
                  )}
                </>
              )}
            </Check>
            <Check ok={r.on && !r.m.retired}>
              <span className="grp-cell">
                {r.m.retired ? (
                  <>
                    Retired: <Link to={`${automationHref(name)}#automation-retired`}>reinstate it on its own page</Link> to switch it on
                  </>
                ) : (
                  "Its own switch"
                )}
                <OwnSwitch
                  m={r.m}
                  on={r.on}
                  staged={r.on !== r.m.enabled}
                  onChange={(on) =>
                    edit({ ...draft, switches: on === r.m.enabled ? withoutKey(draft.switches, name) : { ...draft.switches, [name]: on } })
                  }
                />
              </span>
            </Check>
            <Check ok={startCome} wait={!startCome}>
              {first === null
                ? "No start: it may enter on its next day"
                : startCome
                  ? `Its start, ${first}, has come`
                  : `It starts ${first}${first === view.next_session ? ", the next session" : ""}`}
            </Check>
          </ul>
          {r.m.forward && <p className="muted grp-hint">It has a forward rule, so switching it on keeps the start its rule reads from.</p>}
        </Card>
        <Card title="where it sits" collapseKey="automations-automation-group" className="lv-4" help={HELP}>
          <div className="builder-grid">
            <div className="builder-f">
              <label className="builder-lbl" htmlFor="auto-group">
                group
              </label>
              <select
                id="auto-group"
                className="builder-input"
                value={g ?? NONE}
                onChange={(e) => {
                  const to = e.currentTarget.value === NONE ? null : e.currentTarget.value;
                  edit(moveTo(draft, name, r.was, r.now, to));
                }}
              >
                <option value={NONE}>no group</option>
                {groupNames.map((x) => (
                  <option key={x} value={x}>
                    {x}
                  </option>
                ))}
              </select>
            </div>
            <div className="builder-f">
              <label className="builder-lbl" htmlFor="auto-start">
                its own start
              </label>
              <input
                id="auto-start"
                className="builder-input"
                type="date"
                min={earliest}
                disabled={startLocked !== null}
                value={staged ?? r.m.start ?? ""}
                onChange={(e) => {
                  const v = e.currentTarget.value;
                  edit(
                    v === "" || v === r.m.start ? withoutStart(draft, name) : { ...draft, starts: { ...(draft.starts ?? {}), [name]: v } },
                  );
                }}
              />
              <span className="muted grp-hint">{startLocked ?? `The first session it may enter; the earliest is ${earliest}.`}</span>
            </div>
            <div className="builder-f">
              <span className="builder-lbl">share of the group</span>
              <span className="num">
                {budget
                  ? gspec?.shares?.[name] !== undefined
                    ? `${gspec.shares[name]}%`
                    : "none: only the group's cap"
                  : "the group has no budget"}
              </span>
            </div>
          </div>
        </Card>
      </Section>
      <Section concept="add" tag="its page" question="What does it do, and what has it done?">
        <Card title="the rule and the record" collapseKey="automations-automation-page" className="lv-12" help={HELP}>
          <p className="muted">
            Its rule in plain words, its research verdict, what it has done on paper and what it decided are on its own page.
          </p>
          <Link className="btn" to={automationHref(name)}>
            Open {name} ›
          </Link>
        </Card>
      </Section>
    </>
  );
}

// ---------------------------------------------------------------------------------------------------
// The staged-changes bar and Review
// ---------------------------------------------------------------------------------------------------

type Saved = { kind: "idle" } | { kind: "saved"; text: string } | { kind: "error"; text: string; problems?: string[] };

/** The module's check of the staged change, asked again a moment after each edit; null while it is asked. */
function useLiveCheck(view: GroupsEditView, draft: GroupsChange, staged: boolean): GroupsCheckResult | null {
  const send = JSON.stringify(changeToSend(view, draft));
  const [check, setCheck] = useState<{ send: string; r: GroupsCheckResult } | null>(null);
  useEffect(() => {
    if (!staged) return;
    let live = true;
    const t = setTimeout(() => {
      void groupsCheck(JSON.parse(send) as GroupsChange).then((r) => live && setCheck({ send, r }));
    }, 300);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [send, staged]);
  return staged && check?.send === send ? check.r : null;
}

/**
 * Whether the staged change may be saved: something is staged, no group is on with nothing in it, and
 * the module's check passed with no problem. An automation's readiness is not an argument: it warns in
 * the bar and never holds a save.
 */
export function saveReady(staged: number, emptyOn: number, check: GroupsCheckResult | null): boolean {
  return staged > 0 && emptyOn === 0 && check !== null && check.ok && (check.problems ?? []).length === 0;
}

function SaveBar({
  view,
  draft,
  edit,
  check,
  saved,
  onSaved,
}: {
  view: GroupsEditView;
  draft: GroupsChange;
  edit: (d: GroupsChange) => void;
  check: GroupsCheckResult | null;
  saved: string | null;
  onSaved: (text: string) => void;
}) {
  const items = changeItems(view, draft, check?.after ?? null, useGroupWords().limits);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<Saved>({ kind: "idle" });
  const problems = check?.problems ?? [];
  const moved = check?.after ? impact(view, check.after) : null;
  const failedStarting = moved?.starts.filter((m) => m.verdict === "failed") ?? [];
  const empty = emptyGroups(view, draft);
  const ready = saveReady(items.length, empty.on.length, check);
  const save = async () => {
    setBusy(true);
    const r = await groupsSave(changeToSend(view, draft));
    setBusy(false);
    if (!r.ok)
      setOutcome({
        kind: "error",
        text: r.problems?.length ? "Not saved as it stands:" : (r.error ?? "the save failed"),
        problems: r.problems,
      });
    else {
      setOutcome({ kind: "idle" });
      onSaved(
        `Saved ${items.length} change${items.length === 1 ? "" : "s"}; the previous file is backed up. Anything switched on starts on the date shown.`,
      );
    }
  };
  if (items.length === 0) {
    return (
      <div className="grp-bar" role="status">
        <span className="grp-bar-text">{saved ?? "Flip a switch or change a budget or a limit: it waits here until you save."}</span>
      </div>
    );
  }
  return (
    <div className="grp-bar is-staged" role="region" aria-label="Unsaved changes">
      <div className="grp-bar-row">
        <b>
          {items.length} unsaved change{items.length === 1 ? "" : "s"}
        </b>
        <span className="grp-bar-text">
          {items
            .slice(0, 3)
            .map((c) => `${c.where} ${c.what} ${c.becomes}`)
            .join(" · ") + (items.length > 3 ? ` · and ${items.length - 3} more` : "")}
        </span>
        <span className="grp-spacer" />
        <StartsReadinessFor starts={(moved?.starts ?? []).map((m) => m.name)} />
        <span className="grp-bar-check">
          {check === null
            ? "Asking the automations module…"
            : !check.ok
              ? (check.error ?? "the check failed")
              : problems.length > 0
                ? `${problems.length} problem${problems.length === 1 ? "" : "s"}: not saved as it stands`
                : `${moved?.starts.length ?? 0} start · ${moved?.stops.length ?? 0} stop`}
        </span>
        <button type="button" className="btn" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Hide details" : "Details"}
        </button>
        <button type="button" className="btn" onClick={() => edit(startDraft(view))}>
          Undo all
        </button>
        <button type="button" className="btn btn-primary" disabled={busy || !ready} onClick={() => void save()}>
          {busy ? "Saving…" : "Save"}
        </button>
      </div>
      {(check?.cautions ?? []).length > 0 && problems.length === 0 && (
        <ul className="grp-warn grp-cautions" aria-label="What the moves carry">
          {check!.cautions!.map((c) => (
            <li key={c}>{c}.</li>
          ))}
        </ul>
      )}
      {empty.on.length > 0 && (
        <p className="grp-warn">
          {empty.on.join(", ")} {empty.on.length === 1 ? "has" : "have"} no automations, so {empty.on.length === 1 ? "it" : "they"} cannot
          be on: switch {empty.on.length === 1 ? "it" : "them"} off, or add an automation, before saving.
        </p>
      )}
      {(open || problems.length > 0 || outcome.kind === "error") && (
        <div className="grp-bar-details">
          {problems.length > 0 && (
            <div className="error" role="alert">
              Not saved as it stands:
              <ul>
                {problems.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
            </div>
          )}
          {open && (
            <>
              <div className="table-scroll">
                <table className="data-table grp-table">
                  <thead>
                    <tr>
                      <th>where</th>
                      <th>what</th>
                      <th>was</th>
                      <th>becomes</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((c) => (
                      <tr key={c.key}>
                        <td className="grp-where">{c.where}</td>
                        <td>{c.what}</td>
                        <td className="muted grp-was">{c.was}</td>
                        <td>{c.becomes}</td>
                        <td>
                          <button type="button" className="btn" onClick={() => edit(c.undo(draft))}>
                            Undo
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <StartsReadinessFor starts={(moved?.starts ?? []).map((m) => m.name)} detail />
              {moved && (
                <p className="muted">
                  Starts: {moved.starts.map((m) => m.name).join(", ") || "none"}. Stops:{" "}
                  {moved.stops.map((m) => m.name).join(", ") || "nothing that trades now stops"}.
                </p>
              )}
              {(check?.notes ?? []).map((n) => (
                <p key={n} className="muted">
                  {n}
                </p>
              ))}
            </>
          )}
          {failedStarting.length > 0 && (
            <p className="grp-warn">
              {failedStarting.length} of those starting failed their backtest ({failedStarting.map((m) => m.name).join(", ")}). They would
              trade on paper as a forward read; switch them off if that is not meant.
            </p>
          )}
          {outcome.kind === "error" && (
            <div className="error" role="alert">
              {outcome.text}
              {outcome.problems && (
                <ul>
                  {outcome.problems.map((p) => (
                    <li key={p}>{p}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------------
// The tab
// ---------------------------------------------------------------------------------------------------

export function GroupsFlow({ view, onSaved }: { view: GroupsEditView; onSaved?: () => void }) {
  const [params] = useSearchParams();
  const group = params.get("group") ?? undefined;
  const automation = params.get("automation") ?? undefined;
  const [draft, setDraft] = useState<GroupsChange>(() => startDraft(view));
  const [saved, setSaved] = useState<string | null>(null);
  const paper = usePaper();
  useEffect(() => setDraft(startDraft(view)), [view]);
  const edit = (d: GroupsChange) => {
    setDraft(d);
    setSaved(null);
  };
  const items = changeItems(view, draft, null, useGroupWords().limits);
  const check = useLiveCheck(view, draft, items.length > 0);
  const props = { view, draft, edit, paper };
  return (
    <div className="pf-layout grp-flow">
      {group === undefined ? (
        <GroupsIndex {...props} />
      ) : automation === undefined ? (
        <GroupPage {...props} group={group} after={afterMap(check)} />
      ) : (
        <AutomationPage {...props} group={group} name={automation} />
      )}
      <SaveBar
        view={view}
        draft={draft}
        edit={edit}
        check={check}
        saved={saved}
        onSaved={(text) => {
          setSaved(text);
          onSaved?.();
        }}
      />
    </div>
  );
}

/** The Groups tab: the module's view, drilled into, staged, reviewed and saved through the orchestrator. */
export function AutomationsGroupsPage() {
  const { name } = useParams();
  const q = useGroupsEdit();
  const qc = useQueryClient();
  if (name !== undefined) return <AutomationRecordPage name={name} />;
  if (q.isLoading) return <CardWait shape="page" />;
  if (q.error || !q.data) return <div className="error">Could not read the groups{q.error ? `: ${String(q.error)}` : "."}</div>;
  return (
    <GroupsFlow
      view={q.data}
      onSaved={() => {
        void qc.invalidateQueries({ queryKey: ["automations-groups-edit"] });
        void qc.invalidateQueries({ queryKey: ["automations-groups"] });
        void qc.invalidateQueries({ queryKey: ["automations-builder"] });
        void qc.invalidateQueries({ queryKey: ["automations-readiness"] });
      }}
    />
  );
}
