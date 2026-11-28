import { useEffect, useRef, type RefObject } from "react";
import { nextFocus, TABBABLE } from "./dialogFocus";

/**
 * The keyboard side of every hand-built modal (the card help box, the filter-and-sort panel, the card
 * lightbox, the Live arm sheets). While `active`:
 *
 * - the box takes focus when it opens, unless a control inside it already took it (the arm sheet's
 *   typed YES field focuses itself);
 * - Tab and Shift+Tab stay inside it (`nextFocus`), so a keyboard user can't tab out to the page
 *   behind the scrim, and focus that gets out anyway is pulled back in;
 * - Esc calls `onClose`;
 * - on close, focus goes back to `returnTo` when given, else to whatever had it when the box opened.
 *
 * Only the top dialog answers keys. A box opened from inside another (a card's ? inside the lightbox)
 * takes Esc and Tab, and closing it hands them back to the one below.
 *
 * A box that replaces another in the same render (the arm dialog's "Reading the loop" sheet giving way
 * to the confirm sheet) takes over the closing box's return point, so focus ends on the switch that
 * opened the first one and not on a box that no longer exists.
 *
 * `onClose` is read through a ref, so a caller that passes a new function each render doesn't
 * re-run the effect and pull focus back to the box mid-use.
 *
 * Native `<dialog>` elements opened with `showModal()` (the Builder's trade shape, the guide's
 * images) don't need this: the browser already does all of it.
 */

const open: HTMLElement[] = [];

/** The box's controls Tab can land on, in order: drawn, and not taken out of the tab order. */
function tabbable(el: HTMLElement): HTMLElement[] {
  return Array.from(el.querySelectorAll<HTMLElement>(TABBABLE)).filter((n) => n.tabIndex >= 0 && n.getClientRects().length > 0);
}
/** The return point of a box that just closed, until the microtask that restores it runs. */
let handoff: HTMLElement | null = null;

export function useModalDialog(
  box: RefObject<HTMLElement | null>,
  onClose: () => void,
  { active = true, returnTo }: { active?: boolean; returnTo?: RefObject<HTMLElement | null> } = {},
): void {
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const el = box.current;
    if (!active || !el) return;
    const focused = document.activeElement as HTMLElement | null;
    const inside = focused !== null && el.contains(focused);
    const before = returnTo?.current ?? handoff ?? (inside ? null : focused);
    handoff = null;
    open.push(el);
    // A box drawn hidden on its first frame (the filter panel, while it measures where to sit) can't
    // take focus yet; try again on the next frame.
    let retry = 0;
    if (!inside) {
      el.focus({ preventScroll: true });
      if (document.activeElement !== el) retry = requestAnimationFrame(() => el.focus({ preventScroll: true }));
    }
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
    // The backstop: whatever the list above gets wrong (a radio group, where the browser tabs to the
    // checked one only), focus that lands outside the top box is pulled back to its near edge.
    const onFocusIn = (e: FocusEvent) => {
      if (open[open.length - 1] !== el) return;
      if (e.target instanceof Node && el.contains(e.target)) return;
      const items = tabbable(el);
      (items.length === 0 ? el : backwards ? items[items.length - 1] : items[0])?.focus({ preventScroll: true });
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("focusin", onFocusIn);
    return () => {
      cancelAnimationFrame(retry);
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
