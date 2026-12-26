import type { FocusEvent, PointerEvent } from "react";
import { isModuleId } from "../lightbox/moduleOrder";
import { loadModuleFrame } from "../lightbox/registry";
import { readJson } from "./api";
import { pageReads } from "./pageReads";

/** A pointer passing over the rail is not a wish to open anything. */
export const HOVER_MS = 80;

let timer: ReturnType<typeof setTimeout> | undefined;
let loading = 0;

/** Whether a page's code is being fetched for a hover: its failure is not the open page's (`main.tsx`). */
export function hoverLoading(): boolean {
  return loading > 0;
}

/** Fetches a page's code and its first reads. A link that carries a scope loads its code alone: what
 *  was remembered is the unscoped page's. */
export function loadAhead(to: string): void {
  const [path = "", query] = to.split("?");
  const module = path.split("/")[1] ?? "";
  if (!isModuleId(module) || path === window.location.pathname) return;
  loading += 1;
  void loadModuleFrame(module)
    // A page rebuilt since this tab opened: the click that follows reloads the tab, as it always has.
    .catch(() => undefined)
    .finally(() => (loading -= 1));
  if (query === undefined) pageReads.start(path, Date.now(), readJson);
}

const stop = () => clearTimeout(timer);
const soon = (to: string) => {
  stop();
  timer = setTimeout(() => loadAhead(to), HOVER_MS);
};

/** The handlers a link to a page carries, so pointing at it or tabbing to it loads it ahead. */
export function aheadProps(to: string) {
  return {
    // A finger has no hover: its "enter" is the tap itself.
    onPointerEnter: (e: PointerEvent) => e.pointerType !== "touch" && soon(to),
    onPointerLeave: stop,
    onFocus: (e: FocusEvent) => e.target.matches(":focus-visible") && soon(to),
    onBlur: stop,
  };
}
