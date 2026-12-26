/**
 * Loading a page before it is opened: pointing at a page's link for a moment asks for the page's code
 * and for the reads it made last time, so a click finds them on their way (`hoverLoad.ts` is the links'
 * side, `getJson` the reads').
 *
 * Nothing here knows which page reads what. Each visit's first reads are remembered against its path in
 * this browser, so the list is the page's own and cannot go out of date when a page changes. A page
 * never opened in this browser loads its code early and nothing else. The frame around the pages reads and
 * polls too, so a read counts as a page's own only when it is new to the tab: the page a tab opens on
 * teaches nothing, and neither does a read an earlier page already made.
 *
 * A read made early is handed over once, to the page it was made for, within `WARM_MS`. Never made early:
 * anything about real money or arming (`NEVER`), and a read that names a date, which is another day's by
 * the next visit. A write drops every waiting read, so a page never opens on an answer from before it.
 */

/** The reads made this soon after a page opens are its first ones. */
export const OPENING_MS = 3_000;
/** How long an early read may wait for its page. */
export const WARM_MS = 10_000;
/** A read answered this recently is not worth making again. */
const RECENT_MS = 10_000;
/** A browser holds six connections to the console, and the page on screen needs some of them. */
const MAX_READS = 4;
const MAX_PAGES = 150;

/** The live loops, the arm switches, the halt flag and the lock (System's reads carry them too), and the pages' own poll-only endpoints. */
const NEVER = /^\/api\/(live|manage|config|csrf|notify|features|status|system|logs)\b|\/live\b|[?&]mode=live\b|\d{4}-\d{2}-\d{2}/;

export type Learned = Record<string, string[]>;

export class PageReads {
  private visit = { key: "", path: "", since: 0 };
  private visits = 0;
  private readonly recent = new Map<string, number>();
  private readonly warm = new Map<string, { path: string; at: number; read: Promise<unknown> }>();

  constructor(
    private readonly learned: Learned = {},
    private readonly save: (learned: Learned) => void = () => undefined,
  ) {}

  /** The page now asking for `url`; `scoped` when its address carries a query. The early read to use, if one is waiting. */
  take(url: string, path: string, scoped: boolean, now: number): Promise<unknown> | null {
    if (path !== this.visit.path) {
      // A module's bare address (`/meic`) is rewritten to its first tab as it opens: still one visit.
      const landed = this.visit.key !== "" && path.startsWith(`${this.visit.key}/`) && now - this.visit.since <= OPENING_MS;
      if (landed && this.visit.key.split("/").length === 2) this.visit = { ...this.visit, path };
      else {
        this.visit = { key: path, path, since: now };
        this.visits += 1;
      }
    }
    const own = this.visits > 1 && !this.recent.has(url);
    if (own && !scoped && now - this.visit.since <= OPENING_MS && !NEVER.test(url)) this.learn(this.visit.key, url);
    this.recent.set(url, now);
    const w = this.warm.get(url);
    if (w === undefined || w.path !== this.visit.key) return null;
    this.warm.delete(url);
    return now - w.at <= WARM_MS ? w.read : null;
  }

  /** Makes a page's first reads before it is opened. */
  start(path: string, now: number, read: (url: string) => Promise<unknown>): void {
    for (const url of this.learned[path] ?? []) {
      const w = this.warm.get(url);
      if (NEVER.test(url) || now - (this.recent.get(url) ?? -Infinity) < RECENT_MS || (w !== undefined && now - w.at < WARM_MS)) continue;
      const made = read(url);
      // The page reports a failed read when it asks; one it never asks for is no one's error.
      void made.catch(() => undefined);
      this.warm.set(url, { path, at: now, read: made });
    }
  }

  /** After a write: whatever was read before it is not for a page opened after it. */
  drop(): void {
    this.warm.clear();
  }

  private learn(key: string, url: string): void {
    const known = this.learned[key] ?? [];
    if (known.includes(url) || known.length >= MAX_READS) return;
    this.learned[key] = [...known, url];
    const keys = Object.keys(this.learned);
    if (keys.length > MAX_PAGES) delete this.learned[keys[0]!];
    this.save(this.learned);
  }
}

const STORE = "cherrypick-page-reads";

function stored(): Learned {
  try {
    const raw: unknown = JSON.parse(window.localStorage.getItem(STORE) ?? "{}");
    if (typeof raw !== "object" || raw === null) return {};
    return Object.fromEntries(
      Object.entries(raw).filter(
        (e): e is [string, string[]] => Array.isArray(e[1]) && e[1].every((u) => typeof u === "string" && u.startsWith("/api/")),
      ),
    );
  } catch {
    return {};
  }
}

/** The browser's one copy. */
export const pageReads = new PageReads(typeof window === "undefined" ? {} : stored(), (learned) => {
  try {
    window.localStorage.setItem(STORE, JSON.stringify(learned));
  } catch {
    // Storage full or refused: hovering then loads what this tab has seen.
  }
});
