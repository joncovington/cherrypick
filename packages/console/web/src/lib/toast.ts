import { useSyncExternalStore } from "react";

/**
 * The console's toast queue -- a module-level singleton store, same shape as `prefs.ts`'s own
 * external store (a version-bumping listener set `useSyncExternalStore` subscribes to), so a toast
 * can be pushed from anywhere (an action's onSuccess, a background poll) without threading a
 * dispatcher through props.
 *
 * At most `MAX_TOASTS` show; a new one past that pushes out the oldest that isn't a warning, so a burst
 * of trade events can't bury "Arming did not finish cleanly".
 */

export type ToastTone = "entry" | "exit" | "warn" | "info";

export interface Toast {
  id: number;
  tone: ToastTone;
  title: string;
  message: string;
  ttlMs: number;
}

export const MAX_TOASTS = 4;

let toasts: Toast[] = [];
let nextId = 1;
let paused = false;
const listeners = new Set<() => void>();
/** Each toast's time left, measured from `started` while its timer runs. */
const clocks = new Map<number, { ms: number; started: number; timer?: ReturnType<typeof setTimeout> }>();

function notify(): void {
  for (const l of listeners) l();
}

function remove(id: number): void {
  clearTimeout(clocks.get(id)?.timer);
  clocks.delete(id);
  toasts = toasts.filter((x) => x.id !== id);
}

function run(id: number, c: { ms: number; started: number; timer?: ReturnType<typeof setTimeout> }): void {
  c.started = Date.now();
  c.timer = setTimeout(() => dismissToast(id), c.ms);
}

export function dismissToast(id: number): void {
  remove(id);
  // The stack unmounts when the last toast goes, so no mouseleave or blur will come to resume it.
  if (toasts.length === 0) paused = false;
  notify();
}

/** Default 6s -- long enough to actually read a P&L line, matching what a trade event carries. */
export function pushToast(t: { tone: ToastTone; title: string; message?: string; ttlMs?: number }): void {
  const toast: Toast = { id: nextId++, message: "", ttlMs: 6000, ...t };
  if (toasts.length >= MAX_TOASTS) remove((toasts.find((x) => x.tone !== "warn") ?? toasts[0]!).id);
  toasts = [...toasts, toast];
  // Auto-dismiss regardless of prefers-reduced-motion -- that setting turns off the slide/fade
  // animation (styles.css), not the toast's own lifetime; a reduced-motion viewer still wants it
  // to go away on its own.
  const c = { ms: toast.ttlMs, started: Date.now() };
  clocks.set(toast.id, c);
  if (!paused) run(toast.id, c);
  notify();
}

/** The pointer or focus came into the stack: hold every toast where it is. The cap still holds. */
export function pauseToasts(): void {
  if (paused) return;
  paused = true;
  const now = Date.now();
  for (const c of clocks.values()) {
    clearTimeout(c.timer);
    c.timer = undefined;
    c.ms = Math.max(0, c.ms - (now - c.started));
  }
}

/** The pointer and focus left the stack: each toast runs out the time it had left. */
export function resumeToasts(): void {
  if (!paused) return;
  paused = false;
  for (const [id, c] of clocks) run(id, c);
}

const EMPTY: Toast[] = [];

export function useToasts(): Toast[] {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => toasts,
    // Server snapshot: no toast fires until a client-side poll or action runs, so an empty list
    // is the only correct answer under SSR (renderToString has no getServerSnapshot by default,
    // which React treats as a hard error rather than a warning).
    () => EMPTY,
  );
}
