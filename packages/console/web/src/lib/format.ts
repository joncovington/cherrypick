/**
 * How the console renders a number. One home, so a dash means the same thing everywhere.
 *
 * These lived in `components/DataTable.tsx`, which meant anything that wanted to format a number
 * imported a TABLE component to do it — and 35 files did. DataTable re-exports them, so that
 * coupling is gone without touching a single call site.
 *
 * **A null is an em dash, never a zero.** That is the suite's recording rule surfacing in the UI:
 * "not recorded" and "was zero" are different facts, and a 0.00 where a measurement is missing is
 * the misleadingly-precise zero the ledgers already refuse to write.
 */

/** One formatter per precision, built once: `toLocaleString` builds a new one on every call, ~60x slower. */
const GROUPED = new Map<number, Intl.NumberFormat>();
function grouped(v: number, digits: number): string {
  let f = GROUPED.get(digits);
  if (f === undefined) {
    f = new Intl.NumberFormat("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
    GROUPED.set(digits, f);
  }
  return f.format(v);
}

/** Dollars and cents with thousands grouped, unsigned: `1,234.56`. Every dollar figure reads this way. */
export function dollars(v: number): string {
  return grouped(Math.abs(v), 2);
}

/** `-$1,234.50`, with the sign OUTSIDE the currency symbol. */
export function fmtMoney(v: number | null): string {
  if (v === null) return "—";
  const sign = v < 0 ? "-" : "";
  return `${sign}$${dollars(v)}`;
}

/**
 * A signed cash flow in whole-position dollars: `+$178.75` received, `-$1,050.00` paid. The trade table
 * standard (packages/console/docs/tables.md) signs every entry/exit this way so a row adds up left to right.
 */
export function fmtCash(v: number | null): string {
  if (v === null) return "—";
  if (v === 0) return "$0.00";
  return `${v > 0 ? "+" : "-"}$${dollars(v)}`;
}

/**
 * A per-share net price, `1.79 cr` / `0.50 db` — the one per-share column in a trade table, marked
 * so it cannot be read as dollars. Positive is a credit, the same sign as `fmtCash`.
 */
export function fmtPrice(v: number | null, digits = 2): string {
  if (v === null) return "—";
  if (v === 0) return (0).toFixed(digits);
  return `${Math.abs(v).toFixed(digits)} ${v > 0 ? "cr" : "db"}`;
}

export function fmtNum(v: number | null, digits = 2): string {
  return v === null ? "—" : v.toFixed(digits);
}

/**
 * IV rank, stored as a 0-1 fraction, shown on its own scale: `45/100`. Never a percentage -- that is
 * how IV itself is shown, and a rank of 45 beside an IV of 45% reads as the same number.
 */
export function fmtIvr(v: number | null | undefined): string {
  return v === null || v === undefined ? "—" : `${Math.round(v * 100)}/100`;
}

/** Whole dollars, short: `$1.51M`, `$646K`, `$920`. For market flow (other people's premium), where
 *  the size is the point and cents would be noise. Unsigned: a flow figure's side is shown in words. */
export function fmtDollarsShort(v: number | null): string {
  if (v === null) return "—";
  const a = Math.abs(v);
  if (a >= 1e9) return `$${(a / 1e9).toFixed(2)}B`;
  if (a >= 1e6) return `$${(a / 1e6).toFixed(2)}M`;
  if (a >= 1e3) return `$${(a / 1e3).toFixed(a >= 1e5 ? 0 : 1)}K`;
  return `$${a.toFixed(0)}`;
}

/** A chart axis label: whole dollars, short, signed (`-$100`, `$0`, `$1.2K`). */
export function fmtAxisDollars(v: number): string {
  return `${v < 0 ? "-" : ""}${fmtDollarsShort(v)}`;
}

/** A whole count with separators, `40,900`. */
export function fmtCount(v: number | null): string {
  return v === null ? "—" : Math.round(v).toLocaleString("en-US");
}

/** Nouns whose singular is the same word. */
const SAME_SINGULAR = new Set(["series", "species"]);

/** The singular of a plural unit or noun for a "per one" reading: "studies" → "study", "sessions" →
 *  "session", "symbol-days" → "symbol-day", "batches" → "batch"; a word ending in "ss", "us" or "is",
 *  or already singular, is kept. The last word of a phrase is the one changed ("finished weeks" →
 *  "finished week"). Plain rules for the suite's units, not a dictionary. */
export function singular(noun: string): string {
  const cut = noun.lastIndexOf(" ") + 1;
  const head = noun.slice(0, cut);
  const word = noun.slice(cut);
  const lower = word.toLowerCase();
  const done = ["ss", "us", "is"].some((e) => lower.endsWith(e));
  if (SAME_SINGULAR.has(lower) || done || !lower.endsWith("s")) return noun;
  if (lower.endsWith("ies") && word.length > 4) return `${head}${word.slice(0, -3)}${word.endsWith("IES") ? "Y" : "y"}`;
  if (["sses", "xes", "ches", "shes"].some((e) => lower.endsWith(e))) return `${head}${word.slice(0, -2)}`;
  return `${head}${word.slice(0, -1)}`;
}

export function fmtPct(v: number | null, digits = 0): string {
  return v === null ? "—" : `${v.toFixed(digits)}%`;
}

/** A plain number with thousands separators and fixed decimals: `1,234.50`. No currency sign: for a figure that
 *  is not a cash flow (a price level, a dollar-denominated stat in a table whose header carries the unit). */
export function fmtGrouped(v: number | null | undefined, digits = 2): string {
  return v === null || v === undefined ? "—" : grouped(v, digits);
}

/** The current run of sessions, `3 down`; a dash when there is none. */
export function fmtRun(current: { kind: "win" | "loss"; length: number } | null): string {
  return current === null ? "—" : `${String(current.length)} ${current.kind === "win" ? "up" : "down"}`;
}

/** A 0-1 fraction shown as a percentage: `0.452` at one digit is `45.2%`. A null or an undefined is a dash. */
export function fmtFrac(v: number | null | undefined, digits = 0): string {
  return v === null || v === undefined ? "—" : `${(v * 100).toFixed(digits)}%`;
}

/** A signed percentage: `+1.20%` / `-1.20%`, for a change against a reference. */
export function fmtPctSigned(v: number | null, digits = 2): string {
  if (v === null) return "—";
  return `${v >= 0 ? "+" : ""}${v.toFixed(digits)}%`;
}

/** "12s", "4m 12s", "—" — an age in seconds, rendered compactly. */
/** An age as hours, minutes and seconds, naming only the units it needs: `45s`, `3m 12s`,
 *  `12h 11m 7s`. Minutes alone read "731m 22s" for a half-day-old mark. `compact` drops the
 *  seconds once an age reaches an hour (`12h 11m`), for chips where width is short. */
export function ageLabel(seconds: number | null, compact = false): string {
  if (seconds === null) return "—";
  const total = Math.max(0, Math.round(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return compact ? `${String(h)}h ${String(m)}m` : `${String(h)}h ${String(m)}m ${String(s)}s`;
  if (m > 0) return `${String(m)}m ${String(s)}s`;
  return `${String(s)}s`;
}

/** "1 session", "3 sessions": a count with its word, plural by adding an s. */
export function plural(n: number, word: string): string {
  return `${String(n)} ${word}${n === 1 ? "" : "s"}`;
}

/** `1st`, `2nd`, `11th`, `23rd`: a whole number's place. */
export function ordinal(n: number): string {
  const r = Math.round(n);
  const t = r % 100;
  if (t >= 11 && t <= 13) return `${String(r)}th`;
  return `${String(r)}${["th", "st", "nd", "rd"][r % 10] ?? "th"}`;
}
