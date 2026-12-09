import { useEffect, useRef } from "react";
import type { StudyCompareFill } from "@console/shared";
import { etTimeOfDay, etToday } from "../../lib/etTime";

/**
 * Compare › studies on paper. The Print button opens the browser's own print and nothing else; the
 * console writes no file, and a PDF is the browser's "Save as PDF". The paper rule (`@page`: landscape
 * Letter and a footer on every page) is rendered by the tab while it is mounted, since a static
 * stylesheet cannot carry the picks, the fill or the time, and `@page` cannot be scoped to one page.
 * Everything else about the paper is the `@media print` block in styles.css.
 */

/** The licence line, on screen and at the foot of every printed page. */
export const LICENCE_LINE = "Derived from licensed vendor data: for the account holder's own use on this machine, not to be shared.";

/** The numbers of the picks, in order: `item122` → `122`. Digits only, so nothing else reaches the paper rule. */
function numbers(picks: string[]): string[] {
  return picks.map((p) => p.replace(/\D/g, "")).filter((n) => n !== "");
}

function joined(ns: string[]): string {
  return ns.length <= 1 ? (ns[0] ?? "") : `${ns.slice(0, -1).join(", ")} and ${ns[ns.length - 1]!}`;
}

/** The printed page's title: "Items 122, 123 and 124, compared"; one pick reads "Item 122, compared". */
export function printTitle(picks: string[]): string {
  const ns = numbers(picks);
  if (ns.length === 0) return "No studies picked";
  return `${ns.length === 1 ? "Item" : "Items"} ${joined(ns)}, compared`;
}

/** The `@page` rule: landscape Letter, and on every page the licence line, the picks, the fill, the
 *  time printed and "page n of N". */
export function printPageRule(picks: string[], fill: StudyCompareFill, at: string): string {
  const ns = numbers(picks);
  const who = ns.length === 0 ? "no picks" : `${ns.length === 1 ? "item" : "items"} ${ns.join(", ")}`;
  const safe = (s: string) => s.replace(/["\\\n\r{}<>]/g, "");
  const box = "font: 8px 'Segoe UI', system-ui, sans-serif; color: #444;";
  return [
    "@page {",
    "  size: letter landscape;",
    "  margin: 0.45in 0.5in 0.6in;",
    `  @bottom-left { content: "${safe(LICENCE_LINE)}"; ${box} }`,
    `  @bottom-center { content: "${safe(who)} \\00B7  ${safe(fill)} fill \\00B7  printed ${safe(at)}"; ${box} }`,
    `  @bottom-right { content: "page " counter(page) " of " counter(pages); ${box} }`,
    "}",
  ].join("\n");
}

/** Now, in New York: `2026-12-08 20:02:05 ET`. */
function printedAt(): string {
  return `${etToday()} ${etTimeOfDay(Date.now())} ET`;
}

/** The paper rule while the tab is mounted. The time is stamped again on `beforeprint`, straight into
 *  the style element, so the paper says when it was printed rather than when the page was drawn. */
export function PrintRule({ picks, fill }: { picks: string[]; fill: StudyCompareFill }) {
  const ref = useRef<HTMLStyleElement>(null);
  useEffect(() => {
    const stamp = () => {
      if (ref.current !== null) ref.current.textContent = printPageRule(picks, fill, printedAt());
    };
    window.addEventListener("beforeprint", stamp);
    return () => window.removeEventListener("beforeprint", stamp);
  }, [picks, fill]);
  return <style ref={ref}>{printPageRule(picks, fill, printedAt())}</style>;
}

/** The header's Print button: the browser's print of the page as it stands. */
export function StudiesPrintButton() {
  return (
    <button
      type="button"
      className="btn scs-print"
      onClick={() => window.print()}
      title="Print this comparison, or save it as a PDF from the print dialog"
    >
      {/* A printer, drawn like the rail's icons: stroke only, currentColor, the 24px grid. */}
      <svg
        width="15"
        height="15"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="M6 9V3h12v6" />
        <path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2" />
        <path d="M6 14h12v7H6z" />
      </svg>
      Print
    </button>
  );
}

/** The head of the printed page: the picks, in order, and the fill. Hidden on screen. */
export function PrintHead({ picks, fill }: { picks: string[]; fill: StudyCompareFill }) {
  return (
    <div className="scs-print-only scs-print-head">
      <h1>{printTitle(picks)}</h1>
      <p>
        How do these studies compare, window by window? {fill === "mid" ? "Mid fill" : "Model fill"}: whole-position dollars, one contract a
        trade,{" "}
        {fill === "mid"
          ? "at mid after fees with no slippage; every figure at mid is a reading; the verdicts stand on the model fill."
          : "after fees and the suite's slippage."}
      </p>
    </div>
  );
}
