import { useSyncExternalStore } from "react";

const has = () => typeof window !== "undefined" && typeof window.matchMedia === "function";

/** Whether the window matches a media query, followed while the page is open. */
export function useMedia(query: string): boolean {
  return useSyncExternalStore(
    (cb) => {
      if (!has()) return () => {};
      const m = window.matchMedia(query);
      m.addEventListener("change", cb);
      return () => m.removeEventListener("change", cb);
    },
    () => has() && window.matchMedia(query).matches,
    () => false,
  );
}
