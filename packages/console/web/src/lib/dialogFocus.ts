/**
 * Where Tab goes inside an open modal dialog (`useModalDialog`). Tab stays inside the box: off its last
 * control it wraps to the first, and Shift+Tab off the first wraps to the last.
 *
 * Pure on purpose, like `keyboardNav.ts`: the decision is the part worth testing, and this package's
 * tests have no DOM. The hook only lists the box's controls, asks this, and moves focus.
 *
 * `current` is the focused control's place in the list, or -1 when focus is on the box itself or has
 * left it. The answer is the index to focus, "box" when there is nothing to tab to, or null to leave
 * the key to the browser (an ordinary step between two controls inside the box).
 */
export function nextFocus(count: number, current: number, shift: boolean): number | "box" | null {
  if (count === 0) return "box";
  if (current < 0) return shift ? count - 1 : 0;
  if (shift && current === 0) return count - 1;
  if (!shift && current === count - 1) return 0;
  return null;
}

/**
 * What counts as a control Tab can land on. The hook also leaves out one with no layout box or a
 * negative tabIndex (a `tabindex="-1"` button matches this selector but is skipped by the browser).
 */
export const TABBABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
