/**
 * What the Groups tab has staged and what it sends. Pure: nothing here asks the module or writes. Every start and
 * state in words is the module's own (`cli groups-view`, and its check of a staged change), never derived here.
 */
import type { AutomationState, GroupSpec, GroupsChange, GroupsCheckResult, GroupsEditMember, GroupsEditView } from "@console/shared";
import { shortDay } from "../Earnings/EarningsParts";
import { LIMIT_KEYS, limitLabel, limitValue, money, type LimitWords } from "./groupLimits";

/** The later of a start the page holds and the one the module gives a switch on (ISO dates compare as text). */
export function laterOf(start: string | undefined, onFrom: string): string {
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

const day = (iso: string | null | undefined): string => (iso ? shortDay(iso) : "none");

/** One staged change: where, what, from and to in words, and how to undo it alone. */
export interface ChangeItem {
  key: string;
  where: string;
  what: string;
  was: string;
  becomes: string;
  undo: (draft: GroupsChange) => GroupsChange;
}

export function withoutKey<T>(o: Record<string, T>, k: string): Record<string, T> {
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
  // One that has run keeps its old start, so a day gone by reads as today.
  const groupFrom = (name: string, start: string | undefined) =>
    laterOf(
      after?.groups.find((x) => x.name === name)?.start ??
        laterOf(start, view.groups.find((x) => x.name === name)?.on_from ?? view.next_session),
      view.today,
    );
  const ownFrom = (m: GroupsEditMember) =>
    laterOf(
      (after === null
        ? undefined
        : [...after.groups.flatMap((g) => g.members), ...after.ungrouped].find((x) => x.name === m.name)?.start) ??
        m.on_from ??
        view.next_session,
      view.today,
    );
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
    // Once the group has run, a budget or a limit starts on the next trading day.
    const later = view.groups.find((x) => x.name === name)?.budget?.dated ? ` from ${shortDay(view.next_session)}` : "";
    if (a.enabled !== b.enabled)
      out.push({
        key: `sw-${name}`,
        where: name,
        what: "group switch",
        was: a.enabled ? "on" : "off",
        becomes: b.enabled ? `on from ${shortDay(groupFrom(name, b.start))}` : "off",
        undo: (d) => restore(d, "enabled"),
      });
    if (a.start !== b.start && !(a.enabled !== b.enabled))
      out.push({
        key: `st-${name}`,
        where: name,
        what: "first day",
        was: day(a.start),
        becomes: day(b.start),
        undo: (d) => restore(d, "start"),
      });
    if (a.allocation !== b.allocation)
      out.push({
        key: `al-${name}`,
        where: name,
        what: "money",
        was: money(a.allocation),
        becomes: money(b.allocation) + later,
        undo: (d) => restore(d, "allocation"),
      });
    if (a.max_risk !== b.max_risk)
      out.push({
        key: `mr-${name}`,
        where: name,
        what: "risk cap",
        was: money(a.max_risk),
        becomes: money(b.max_risk) + later,
        undo: (d) => restore(d, "max_risk"),
      });
    if (JSON.stringify(a.shares ?? {}) !== JSON.stringify(b.shares ?? {}))
      out.push({
        key: `sh-${name}`,
        where: name,
        what: "shares",
        was: shareWords(a.shares),
        becomes: shareWords(b.shares) + later,
        undo: (d) => restore(d, "shares"),
      });
    for (const k of LIMIT_KEYS)
      if (a[k] !== b[k])
        out.push({
          key: `lim-${k}-${name}`,
          where: name,
          what: limitLabel(k, limitWords),
          was: limitValue(k, a[k], limitWords),
          becomes: limitValue(k, b[k], limitWords) + later,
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
        becomes: r.on ? `on from ${shortDay(ownFrom(r.m))}` : "off",
        undo: (d) => ({ ...d, switches: withoutKey(d.switches, n) }),
      });
    const set = draft.starts?.[n];
    if (set !== undefined && set !== r.m.start)
      out.push({
        key: `start-${n}`,
        where: n,
        what: "its first day",
        was: day(r.m.start),
        becomes: day(set),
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

/** What a group's add list offers: every automation placed elsewhere, less the retired, which stay off wherever
 *  they sit. One the draft put here stays listed, so it can be taken back. */
export function addable(rows: Placed[], target: string | null): Placed[] {
  return rows.filter((r) => !r.m.retired && (r.now !== target || r.was !== target));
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

/**
 * Whether the staged change may be saved: something is staged, no group is on with nothing in it, and
 * the module's check passed with no problem. An automation's readiness is not an argument: it warns in
 * the bar and never holds a save.
 */
export function saveReady(staged: number, emptyOn: number, check: GroupsCheckResult | null): boolean {
  return staged > 0 && emptyOn === 0 && check !== null && check.ok && (check.problems ?? []).length === 0;
}

/** The draft with an automation's own switch set; set back to what is saved, it is no change. */
export function switchOwn(draft: GroupsChange, m: GroupsEditMember, on: boolean): GroupsChange {
  return { ...draft, switches: on === m.enabled ? withoutKey(draft.switches, m.name) : { ...draft.switches, [m.name]: on } };
}

/** The draft with an automation back where it is saved: its group, its own switch, and the share that left with it. */
export function keepIn(view: GroupsEditView, draft: GroupsChange, r: Placed): GroupsChange {
  const back: GroupsChange = {
    ...moveTo(draft, r.m.name, r.was, r.now, r.was),
    switches: withoutKey(draft.switches, r.m.name),
  };
  const share = r.was === null ? undefined : startDraft(view).groups[r.was]?.shares?.[r.m.name];
  const spec = r.was === null ? undefined : back.groups[r.was];
  if (r.was === null || share === undefined || spec === undefined) return back;
  return { ...back, groups: { ...back.groups, [r.was]: { ...spec, shares: { ...spec.shares, [r.m.name]: share } } } };
}

/** The draft with one member's share of its group's budget set, or taken away. */
export function setShare(draft: GroupsChange, group: string, name: string, pct: number | undefined): GroupsChange {
  const spec = draft.groups[group];
  if (spec === undefined) return draft;
  const shares = pct === undefined ? withoutKey(spec.shares ?? {}, name) : { ...spec.shares, [name]: pct };
  const next: GroupSpec = { ...spec, shares };
  if (Object.keys(shares).length === 0) delete next.shares;
  return { ...draft, groups: { ...draft.groups, [group]: next } };
}

/** Each automation as the module's check says it would be after the staged change; empty with none staged. */
export type After = Map<string, GroupsEditMember>;

export function afterMap(check: GroupsCheckResult | null): After {
  const a = check?.after;
  return new Map(a ? [...a.groups.flatMap((g) => g.members), ...a.ungrouped].map((m) => [m.name, m]) : []);
}

/** Why an automation's state after a staged change is not known: the check is out, or it answered that the
 *  change cannot be saved. */
export type Unknown = "asking" | "refused" | null;

/** What happens to an automation, from the module's state; nothing is guessed while that is not known. */
export function whatHappens(m: Pick<GroupsEditMember, "state" | "from">, unknown: Unknown = null): string {
  if (unknown !== null) return unknown === "asking" ? "asking…" : "cannot be saved yet";
  if (m.state === "on") return "trades";
  if (m.state === "waiting") return m.from === null ? "waits for its first day" : `starts ${shortDay(m.from)}`;
  if (m.state === "off_group") return "its group is off";
  if (m.state === "retired") return "retired";
  return "its own switch is off";
}

/** Whether it may open a trade, now or from its first day. */
export const mayTrade = (s: AutomationState): boolean => s === "on" || s === "waiting";
