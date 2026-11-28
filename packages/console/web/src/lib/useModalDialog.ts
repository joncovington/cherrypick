import { useEffect, useRef, type RefObject } from "react";
import { nextFocus } from "./dialogFocus";

/**
 * The keyboard side of every hand-built modal (the card help box, the filter-and-sort panel, the card
 * lightbox, the Live arm sheets). While `active`:
 *
 * - the box takes focus when it opens;
 * - Tab and Shift+Tab stay inside it (`nextFocus`), and focus that gets out anyway is pulled back in;
 * - Esc calls `onClose`;
 * - on close, focus goes back to `returnTo` when given, else to whatever had it when the box opened.
 *
 * Only the top dialog answers keys, so a card's ? opened inside the lightbox takes Esc and Tab alone.
 * A box that replaces another in the same commit (the arm dialog's reading sheet giving way to the
 * confirm sheet) takes over the closing box's return point.
 *
 * Native `<dialog>` elements opened with `showModal()` (the Builder's trade shape, the guide's images)
 * don't need this: the browser does all of it.
 */

const open: HTMLElement[] = [];
/** The return point of a box that just closed, until the microtask that restores it runs. */
let handoff: HTMLElement | null = null;

const TABBABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]';

/** The box's controls Tab can land on, in order: drawn, and not taken out of the tab order. */
function tabbable(el: HTMLElement): HTMLElement[] {
  return Array.from(el.querySelectorAll<HTMLElement>(TABBABLE)).filter((n) => n.tabIndex >= 0 && n.getClientRects().length > 0);
}

export function useModalDialog(
  box: RefObject<HTMLElement | null>,
  onClose: () => void,
  { active = true, returnTo }: { active?: boolean; returnTo?: RefObject<HTMLElement | null> } = {},
): void {
  // Read through a ref, so a caller passing a new function each render doesn't re-run the effect.
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const el = box.current;
    if (!active || !el) return;
    const before = returnTo?.current ?? handoff ?? (document.activeElement as HTMLElement | null);
    handoff = null;
    open.push(el);
    el.focus({ preventScroll: true });
    let backwards = false;
    const onKey = (e: KeyboardEvent) => {
      if (open[open.length - 1] !== el) return;
      if (e.key === "Escape") {
        e.preventDefault();
        close.current();
      } else if (e.key === "Tab") {
        backwards = e.shiftKey;
        const items = tabbable(el);
        const to = nextFocus(items.length, items.indexOf(document.activeElement as HTMLElement), e.shiftKey);
        if (to === null) return;
        e.preventDefault();
        (to === "box" ? el : items[to])?.focus();
      }
    };
    // The backstop for what the list gets wrong (a radio group, where Tab lands on the checked one only).
    const onFocusIn = (e: FocusEvent) => {
      if (open[open.length - 1] !== el) return;
      if (e.target instanceof Node && el.contains(e.target)) return;
      const items = tabbable(el);
      (items.length === 0 ? el : backwards ? items[items.length - 1] : items[0])?.focus({ preventScroll: true });
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("focusin", onFocusIn);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("focusin", onFocusIn);
      const at = open.lastIndexOf(el);
      if (at >= 0) open.splice(at, 1);
      if (before === null) return;
      // Restore after this commit's new effects have run, so a box mounting in its place can claim it.
      handoff = before;
      queueMicrotask(() => {
        if (handoff !== before) return;
        handoff = null;
        before.focus({ preventScroll: true });
      });
    };
  }, [box, active, returnTo]);
}
