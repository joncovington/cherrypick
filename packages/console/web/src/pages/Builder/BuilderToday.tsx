import type { BuilderToday, BuilderTodayCheck } from "@console/shared";
import { clock12 } from "../../lib/earningsToday";
import { plural } from "../../lib/format";

/**
 * "Would it enter now?": the engine's own decision of this automation now, as paper would make it, on a
 * read-only snapshot of the stream cache. Every check it read in order with its reading, the one that stops
 * it, and the rules behind that one, which it never reached. Nothing is placed from this page.
 */

function value(v: unknown): string {
  if (v === null || v === undefined) return "";
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : v.toFixed(3);
  return typeof v === "string" ? v : typeof v === "boolean" ? (v ? "yes" : "no") : JSON.stringify(v);
}

const WHY: Record<string, string> = {
  no_snapshot: "There are no prices to decide on",
  no_symbol: "Its symbol has no stream settings",
  no_ledger: "There is no paper ledger on this machine yet",
  invalid: "The automation as edited would not load",
  not_decided: "The engine took no decision",
};

/** One leg in the suite's order chain: a fixed-width STO/BTO tag, then "1 2026-12-18 585P". */
export function legText(l: { side: number; strike: number; right: string }, quantity: number, expiry: string): string {
  return `${l.side < 0 ? "STO" : "BTO"} ${Math.abs(l.side) * quantity} ${expiry} ${l.strike}${l.right}`;
}

/** What a check read and what it needs: "17.7, needs 25 or less". An older module sends the value alone. */
export function readWords(c: BuilderTodayCheck): string {
  const read = c.read ?? (c.label === undefined ? value(c.value) : "");
  return [read, c.needs ? `needs ${c.needs}` : ""].filter(Boolean).join(", ");
}

/** Why it cannot be decided, or what stops it, or that it would enter. */
function headline(t: BuilderToday): string {
  if (t.state === "would_enter") return "It would enter now.";
  if (t.state === "would_skip") return `It would not enter now. ${t.words ?? `${(t.reason ?? "").replaceAll("_", " ")}.`}`;
  const why = t.words ?? [t.reason, value(t.detail)].filter(Boolean).join(", ");
  return `${WHY[t.state] ?? t.state}${why ? `: ${why}` : ""}.`;
}

export function TodayView({ t }: { t: BuilderToday }) {
  const at = t.at?.slice(11, 16);
  const mid = t.entry?.prices["mid"];
  return (
    <div className="bld-now" data-state={t.state}>
      <p className="bld-now-say" role="status">
        <b>{headline(t)}</b>{" "}
        {at && t.window && (
          <span>
            Read at {clock12(at)}; it may enter from {clock12(t.window[0])} to {clock12(t.window[1])} ET.
          </span>
        )}
      </p>
      {t.problems && t.problems.length > 0 && (
        <ul className="builder-problems">
          {t.problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      )}
      {((t.checks ?? []).length > 0 || (t.rest ?? []).length > 0) && (
        <ul className="bld-checks" aria-label="The checks, in the order they are read">
          {(t.checks ?? []).map((c, i) => (
            <li key={`${c.check}-${i}`}>
              <span>
                {c.label ?? c.check.replaceAll("_", " ")}
                <small>{readWords(c)}</small>
              </span>
              <span className={c.passed ? "chip chip-ok" : "chip chip-warn"}>{c.passed ? "passes" : "stops it"}</span>
            </li>
          ))}
          {(t.rest ?? []).map((r, i) => (
            <li key={`rest-${r.label}-${i}`}>
              <span>
                {r.label}
                <small>{r.needs ? `needs ${r.needs}` : ""}</small>
              </span>
              <span className="chip" title="The engine stops at the first rule that says no, so it has not read this one.">
                not reached
              </span>
            </li>
          ))}
        </ul>
      )}
      {t.entry && (
        <>
          <p className="bld-now-say">
            <span>
              {plural(t.entry.quantity, "contract")}
              {mid === undefined ? "" : `, ${mid >= 0 ? "a credit" : "a debit"} of $${Math.abs(mid).toFixed(2)} a share in the middle`}
            </span>
          </p>
          <pre className="builder-chain">
            {t.entry.legs.map((l) => legText(l, t.entry!.quantity, l.expiry ?? t.entry!.expiry)).join("\n")}
          </pre>
        </>
      )}
    </div>
  );
}
