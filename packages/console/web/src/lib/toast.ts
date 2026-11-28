import { useSyncExternalStore } from "react";

/**
 * The console's toast queue -- a module-level singleton store, same shape as `prefs.ts`'s own
 * external store (a version-bumping listener set `useSyncExternalStore` subscribes to), so a toast
 * can be pushed from anywhere (an action's onSuccess, a background poll) without threading a
 * dispatcher through props.
 *
 * At most `MAX_TOASTS` show at once. A new one past that pushes out the oldest that isn't a warning,
 * so a burst of trade events can't bury "Arming did not finish cleanly". While the pointer is over
 * the stack or focus is in it, every timer stops (`pauseToasts`), and each one resumes with the time
 * it had left, so no toast runs out while it is being read. The cap still holds while paused: a
 * fifth arriving then pushes one out.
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
const timers = new Map<number, ReturnType<typeof setTimeout>>();
/** Each toast's time left: while running, measured from `started`; while paused, as it stands. */
const left = new Map<number, { ms: number; started: number }>();

function notify(): void {
  for (const l of listeners) l();
}

function start(id: number): void {
  const t = left.get(id);
  if (t === undefined) return;
  t.started = Date.now();
  timers.set(
    id,
    setTimeout(() => dismissToast(id), t.ms),
  );
}

function stop(id: number): void {
  const timer = timers.get(id);
  if (timer !== undefined) clearTimeout(timer);
  timers.delete(id);
}

export function dismissToast(id: number): void {
  stop(id);
  left.delete(id);
  toasts = toasts.filter((x) => x.id !== id);
  // The stack unmounts when the last toast goes, so no mouseleave or blur will come to resume it.
  if (toasts.length === 0) paused = false;
  notify();
}

/** Default 6s -- long enough to actually read a P&L line, matching what a trade event carries. */
export function pushToast(t: { tone: ToastTone; title: string; message?: string; ttlMs?: number }): void {
  const toast: Toast = { id: nextId++, message: "", ttlMs: 6000, ...t };
  if (toasts.length >= MAX_TOASTS) {
    const out = toasts.find((x) => x.tone !== "warn") ?? toasts[0];
    if (out !== undefined) {
      stop(out.id);
      left.delete(out.id);
      toasts = toasts.filter((x) => x.id !== out.id);
    }
  }
  toasts = [...toasts, toast];
  // Auto-dismiss regardless of prefers-reduced-motion -- that setting turns off the slide/fade
  // animation (styles.css), not the toast's own lifetime; a reduced-motion viewer still wants it
  // to go away on its own.
  left.set(toast.id, { ms: toast.ttlMs, started: Date.now() });
  if (!paused) start(toast.id);
  notify();
}

/** The pointer or focus came into the stack: hold every toast where it is. */
export function pauseToasts(): void {
  if (paused) return;
  paused = true;
  const now = Date.now();
  for (const [id, t] of left) {
    if (!timers.has(id)) continue;
    stop(id);
    t.ms = Math.max(0, t.ms - (now - t.started));
  }
}

/** The pointer and focus left the stack: each toast runs out the time it had left. */
export function resumeToasts(): void {
  if (!paused) return;
  paused = false;
  for (const id of left.keys()) start(id);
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
