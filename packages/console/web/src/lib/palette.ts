import type { SuiteFeatures } from "@console/shared";
import { ALL_NAV_LINKS, CONFIG_LINK, MODULE_LINKS, tabShortcut, visibleNavLinks, type NavLinkDef } from "../components/shell/navLinks";
import { isModuleId } from "../lightbox/moduleOrder";
import { NAV_DECL } from "../lightbox/navGroups";
import { isSlideVisible, type LiveInUse } from "./visibility";

/**
 * What the search box (Ctrl+K) finds and in what order, without a DOM. Every entry is an address: the box
 * goes places and does nothing else. Pages come from the rail's own lists, so an off module or a tab that
 * is not shown is not found here either.
 */

export type EntryKind = "Pages" | "Arms" | "Studies" | "Symbols";
export const KINDS: readonly EntryKind[] = ["Pages", "Arms", "Studies", "Symbols"];

export interface Entry {
  kind: EntryKind;
  name: string;
  /** What it is, beside the name: "MEIC arm", "failed", "daily chart". */
  detail?: string;
  to: string;
  /** The keyboard shortcut that opens it without the box. */
  keys?: string[];
}

export interface Group {
  title: string;
  entries: Entry[];
}

/** The keys a rail link is reached by: `g` and its letter, or a module's bare digit. */
export function linkKeys(l: NavLinkDef): string[] | undefined {
  if (l.key === undefined) return undefined;
  return MODULE_LINKS.includes(l) ? [l.key] : ["g", l.key];
}

/** Every page a reader can open now: each rail link, then its tabs. */
export function pageEntries(features: SuiteFeatures | undefined, inUse: LiveInUse): Entry[] {
  const v = visibleNavLinks(features);
  const shown = new Set([...v.suite, ...v.modules, ...v.experiments, CONFIG_LINK]);
  return ALL_NAV_LINKS.filter((l) => shown.has(l)).flatMap((l) => {
    const id = l.to.slice(1);
    const own: Entry = { kind: "Pages", name: l.label, to: l.to, keys: linkKeys(l) };
    if (!isModuleId(id)) return [own];
    const slides = NAV_DECL[id].slides.filter((s) => isSlideVisible(id, s.id, features, inUse));
    // One tab is the page itself.
    if (slides.length < 2) return [own];
    return [
      own,
      ...slides.map((s): Entry => {
        const chord = tabShortcut(id, s.id);
        return { kind: "Pages", name: `${l.label} › ${s.label}`, to: `/${id}/${s.id}`, keys: chord && ["g", chord.key] };
      }),
    ];
  });
}

export const wordsOf = (query: string): string[] =>
  query
    .toLowerCase()
    .split(/\s+/)
    .filter((w) => w !== "");

/** How well an entry answers the words, or -1 when one of them is nowhere in it. The start of the name
 *  beats the start of a word, which beats the middle of one; a shorter name breaks a tie. */
export function score(e: Entry, words: readonly string[]): number {
  const name = e.name.toLowerCase();
  const all = `${name} ${(e.detail ?? "").toLowerCase()}`;
  let s = 0;
  for (const w of words) {
    let i = all.indexOf(w);
    if (i < 0) return -1;
    let best = 0;
    for (; i >= 0; i = all.indexOf(w, i + 1))
      best = Math.max(best, i === 0 ? 3 : /[a-z0-9]/.test(all[i - 1]!) ? 0.5 : i < name.length ? 2 : 1);
    s += best;
  }
  return name === words.join(" ") ? s + 5 : s - Math.min(name.length, 90) / 100;
}

const PER_KIND = 6;

/** The entries for a query, grouped by kind, the kind with the best answer first. */
export function searchEntries(entries: readonly Entry[], query: string): Group[] {
  const words = wordsOf(query);
  if (words.length === 0) return [];
  return KINDS.map((kind) => {
    const hits = entries
      .filter((e) => e.kind === kind)
      .map((e) => ({ e, s: score(e, words) }))
      .filter((h) => h.s >= 0)
      .sort((a, b) => b.s - a.s);
    return { title: kind as string, best: hits[0]?.s ?? -1, entries: hits.slice(0, PER_KIND).map((h) => h.e) };
  })
    .filter((g) => g.entries.length > 0)
    .sort((a, b) => b.best - a.best)
    .map(({ title, entries: found }) => ({ title, entries: found }));
}

/** What the box lists before anything is typed: the last pages opened, then the rail's own pages. */
export function openingGroups(pages: readonly Entry[], recent: readonly string[], here: string): Group[] {
  const last = recent.filter((p) => p !== here).flatMap((p) => pages.find((e) => e.to === p) ?? []);
  const roots = pages.filter((e) => e.to.split("/").length === 2);
  return [
    { title: "Recent", entries: last.slice(0, 5) },
    { title: "Pages", entries: roots },
  ].filter((g) => g.entries.length > 0);
}

/** The name cut where the words match, for the marks. */
export function marked(name: string, words: readonly string[]): { text: string; hit: boolean }[] {
  const on = new Array<boolean>(name.length).fill(false);
  const lower = name.toLowerCase();
  for (const w of words) for (let i = lower.indexOf(w); i >= 0; i = lower.indexOf(w, i + 1)) on.fill(true, i, i + w.length);
  const out: { text: string; hit: boolean }[] = [];
  for (let i = 0; i < name.length; i++) {
    const end = out[out.length - 1];
    if (end !== undefined && end.hit === on[i]) end.text += name[i]!;
    else out.push({ text: name[i]!, hit: on[i]! });
  }
  return out;
}

const STORE = "cherrypick-recent-pages";

export function recentPages(): string[] {
  try {
    const raw: unknown = JSON.parse(window.localStorage.getItem(STORE) ?? "[]");
    return Array.isArray(raw) ? raw.filter((p): p is string => typeof p === "string") : [];
  } catch {
    return [];
  }
}

/** Remembers a page opened, newest first. A bare module address is on its way to a tab and is skipped. */
export function noteRecent(path: string): void {
  if (path.split("/").length !== 3) return;
  try {
    window.localStorage.setItem(STORE, JSON.stringify([path, ...recentPages().filter((p) => p !== path)].slice(0, 6)));
  } catch {
    // No storage: the box opens on the pages alone.
  }
}
