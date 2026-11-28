import { useEffect, useRef, type RefObject } from "react";
import { nextFocus } from "./dialogFocus";
import { LayerStack } from "./layerStack";

/**
 * The keyboard side of every hand-built modal (the card help box, the filter-and-sort panel, the card
 * lightbox, the Live arm sheets). While `active`:
 *
 * - the box takes focus when it opens;
 * - Tab and Shift+Tab stay inside it (`nextFocus`), and focus that gets out anyway is pulled back in;
 * - Esc calls `onClose`;
 * - on close, focus goes back to `returnTo` when given, else to whatever had it when the box opened.
 *
 * Esc goes to the top layer (`LayerStack`), so a card's ? opened inside the lightbox, or a columns menu
 * open inside the filter panel, closes alone. Tab stays inside the top modal.
 * A box that replaces another in the same commit (the arm dialog's reading sheet giving way to the
 * confirm sheet) takes over the closing box's return point.
 *
 * Native `<dialog>` elements opened with `showModal()` (the Builder's trade shape, the guide's images)
 * don't need this: the browser does all of it.
 */

const layers = new LayerStack<HTMLElement>();
/** The return point of a box that just closed, until the microtask that restores it runs. */
let handoff: HTMLElement | null = null;

const TABBABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), summary, iframe, audio[controls], video[controls], [contenteditable], [tabindex]';

/** The box's controls Tab can land on, in order: drawn, visible, not inert, and in the tab order. */
function tabbable(el: HTMLElement): HTMLElement[] {
  return Array.from(el.querySelectorAll<HTMLElement>(TABBABLE)).filter(
    (n) => n.tabIndex >= 0 && n.getClientRects().length > 0 && n.closest("[inert]") === null && getComputedStyle(n).visibility !== "hidden",
  );
}

/** Inside a native modal `<dialog>` opened over ours: the browser owns its focus and Esc. */
function inNativeModal(n: EventTarget | null): boolean {
  return n instanceof Element && n.closest("dialog[open]") !== null;
}

/**
 * The caller's latest `onClose` and `returnTo`, read through refs: a caller passing a new function or
 * ref each render doesn't re-run the effect, which would take its layer out and push it back on top.
 */
function useLatest(onClose: () => void, returnTo: RefObject<HTMLElement | null> | undefined) {
  const close = useRef(onClose);
  close.current = onClose;
  const back = useRef(returnTo);
  back.current = returnTo;
  return { close, back };
}

/**
 * Is anything open over the page: a dialog or popover on the stack, or a native modal `<dialog>`? The
 * global shortcuts (`useKeyboardNav`) stand aside while one is, so j/k don't step the tabs behind a
 * lightbox.
 */
export function layerOpen(): boolean {
  // `:modal` and not `[open]`: a <dialog> shown inline with show() is part of the page, not over it.
  return layers.top() !== undefined || document.querySelector("dialog:modal") !== null;
}

export function useModalDialog(
  box: RefObject<HTMLElement | null>,
  onClose: () => void,
  { active = true, returnTo }: { active?: boolean; returnTo?: RefObject<HTMLElement | null> } = {},
): void {
  const { close, back } = useLatest(onClose, returnTo);
  useEffect(() => {
    const el = box.current;
    if (!active || !el) return;
    const before = back.current?.current ?? handoff ?? (document.activeElement as HTMLElement | null);
    handoff = null;
    layers.push(el, true);
    el.focus({ preventScroll: true });
    let backwards = false;
    const onKey = (e: KeyboardEvent) => {
      if (inNativeModal(document.activeElement)) return;
      if (e.key === "Escape") {
        if (layers.top() !== el || e.defaultPrevented) return;
        e.preventDefault();
        close.current();
      } else if (e.key === "Tab") {
        if (layers.topModal() !== el) return;
        backwards = e.shiftKey;
        const items = tabbable(el);
        const active = document.activeElement as HTMLElement | null;
        const current = active === null ? -1 : items.indexOf(active);
        // Focus on something inside the box the list doesn't know: the browser's own step is right.
        if (current < 0 && active !== el && active !== null && el.contains(active)) return;
        const to = nextFocus(items.length, current, e.shiftKey);
        if (to === null) return;
        e.preventDefault();
        (to === "box" ? el : items[to])?.focus();
      }
    };
    // The backstop for what the list gets wrong (a radio group, where Tab lands on the checked one only).
    const onFocusIn = (e: FocusEvent) => {
      if (layers.topModal() !== el || inNativeModal(e.target)) return;
      if (e.target instanceof Node && el.contains(e.target)) return;
      const items = tabbable(el);
      (items.length === 0 ? el : backwards ? items[items.length - 1] : items[0])?.focus({ preventScroll: true });
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("focusin", onFocusIn);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("focusin", onFocusIn);
      layers.remove(el);
      // A return point gone with the page (a ? inside a lightbox closing with it) would drop focus to
      // the body; leave whatever an outer box's cleanup set.
      if (before === null || !before.isConnected) return;
      // Restore after this commit's new effects have run, so a box mounting in its place can claim it.
      handoff = before;
      queueMicrotask(() => {
        if (handoff !== before) return;
        handoff = null;
        before.focus({ preventScroll: true });
      });
    };
  }, [box, active, close, back]);
}

/**
 * A popover's dismissal (the columns menu, the date picker, the needs-attention list): a panel dropped
 * from a button, not a dialog, so the page stays live behind it and Tab is not trapped. While `open`:
 *
 * - Esc closes it when it is the top layer, and puts focus back on `returnTo` (its button), so a
 *   keyboard user isn't dropped at the top of the page;
 * - a press outside `box` closes it, and focus stays where the press put it.
 *
 * `box` holds the button and the panel both, so a press on the button toggles rather than closing and
 * reopening.
 */
export function usePopover(
  box: RefObject<HTMLElement | null>,
  open: boolean,
  onClose: () => void,
  { returnTo }: { returnTo?: RefObject<HTMLElement | null> } = {},
): void {
  const { close, back } = useLatest(onClose, returnTo);
  useEffect(() => {
    const el = box.current;
    if (!open || !el) return;
    layers.push(el, false);
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || layers.top() !== el || inNativeModal(document.activeElement)) return;
      e.preventDefault();
      close.current();
      back.current?.current?.focus({ preventScroll: true });
    };
    // A press inside a layer opened over this one (a dialog it led to) belongs to that layer.
    const onDown = (e: MouseEvent) => {
      if (layers.top() !== el) return;
      if (!(e.target instanceof Node) || !el.contains(e.target)) close.current();
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
      layers.remove(el);
    };
  }, [box, open, close, back]);
}
