/**
 * Which form each jade lizard is read in, and which names the filters leave. The builder prices both forms
 * (`jadelizards.py`) and manage says which one the account takes; this picks among them and works out no money.
 */
import type { JadeLizardForm, JadeLizardFormName, JadeLizardRow } from "@console/shared";
import type { SortOption } from "../../components/FilterSort";

/** One contract, after the opening fee where the list carries it. */
export const creditOf = (f: JadeLizardForm): number => f.trade?.netCredit ?? f.grossCredit;
export const lossOf = (f: JadeLizardForm): number => f.trade?.maxLoss ?? f.maxLoss;
/** What is left with the share over both calls, signed. */
export const aboveOf = (f: JadeLizardForm): number => f.trade?.keptAbove ?? f.grossAbove;
/** Known only after fees: before them every credit covers its calls. */
export const losesAbove = (f: JadeLizardForm): boolean => f.trade !== null && f.trade.keptAbove < 0;

export const nameOf = (f: JadeLizardForm): JadeLizardFormName => (f.putLong === null ? "classic" : "defined");

/** The buying power one contract uses. */
export const holdOf = (r: JadeLizardRow, f: JadeLizardForm): number =>
  f.trade?.hold ?? (f.putLong !== null ? f.maxLoss : (f.cashRequired ?? r.accountBp ?? f.cashSecured ?? f.maxLoss));

/** A name and the form the list reads it in. */
export interface Lizard {
  row: JadeLizardRow;
  form: JadeLizardForm;
}

/** The account takes the put spread and the list has none, or the form it takes uses more buying power than it has
 *  free: manage picks the form, and never checks a put spread against what is free. */
export const noFormFits = ({ row, form }: Lizard, available: number | null): boolean =>
  row.accountForm !== null && (nameOf(form) !== row.accountForm || (available !== null && holdOf(row, form) > available));

export type FormFilter = "all" | JadeLizardFormName;

/** Each name once, in the form the account takes. One it takes no form of, or was never judged on, is read
 *  cash-secured; asked for put spreads, one never judged is read as its put spread. */
export function readAs(rows: JadeLizardRow[], want: FormFilter): Lizard[] {
  return rows.flatMap((row) => {
    const spread = row.accountForm === "defined" || (row.accountForm === null && want === "defined");
    const form = spread && row.defined !== null ? row.defined : row.classic;
    return want === "all" || nameOf(form) === want ? [{ row, form }] : [];
  });
}

export interface LizardFilters {
  /** The account's free buying power, dollars; null when not known. */
  available: number | null;
  /** Show a name no form of which fits the account. */
  allSizes: boolean;
  allEarnings: boolean;
  allTrades: boolean;
  /** Show one that loses money above the calls. */
  allAbove: boolean;
  hideLeveraged: boolean;
  /** The least kept above the calls, dollars per contract; 0 is off. */
  least: number;
  /** Upper-cased; "" is off. */
  q: string;
}

export type Miss = "fit" | "earnings" | "thin" | "above" | "leveraged" | "least" | "search";

/** Every reason that hides it, in the order the switches sit in. */
export function misses(l: Lizard, on: LizardFilters): Miss[] {
  const { row: r, form: f } = l;
  const out: Miss[] = [];
  if (!on.allSizes && noFormFits(l, on.available)) out.push("fit");
  if (!on.allEarnings && r.earnings === "in-trade") out.push("earnings");
  if (!on.allTrades && f.passes === false) out.push("thin");
  if (!on.allAbove && losesAbove(f)) out.push("above");
  if (on.hideLeveraged && r.leveraged !== null) out.push("leveraged");
  if (on.least > 0 && aboveOf(f) < on.least && !out.includes("above")) out.push("least");
  if (on.q !== "" && !r.symbol.includes(on.q)) out.push("search");
  return out;
}

/** Every test as the page opens: what a name has to pass to be said to fit. */
const STRICT: Omit<LizardFilters, "available"> = {
  allSizes: false,
  allEarnings: false,
  allTrades: false,
  allAbove: false,
  hideLeveraged: false,
  least: 0,
  q: "",
};
/** Read against the account, and past every test. */
export const fitsAll = (l: Lizard, available: number | null): boolean =>
  l.row.accountForm !== null && misses(l, { ...STRICT, available }).length === 0;

/** The names shown, and how many each reason hides: one failing several is counted once, under the first. */
export function applyFilters(all: Lizard[], on: LizardFilters) {
  const hidden: Record<Miss, number> = { fit: 0, earnings: 0, thin: 0, above: 0, leveraged: 0, least: 0, search: 0 };
  const shown: Lizard[] = [];
  for (const l of all) {
    const first = misses(l, on)[0];
    if (first === undefined) shown.push(l);
    else hidden[first] += 1;
  }
  return { shown, hidden };
}

const NEAREST: readonly Miss[] = ["above", "least", "thin", "earnings", "fit"];

/** With nothing left, the name one reason alone hides: the first such reason in `NEAREST`, and under it the
 *  smallest miss (the least lost above, the smallest hold), else by name. Null when every name fails two. */
export function closest(all: Lizard[], on: LizardFilters): { lizard: Lizard; miss: Miss } | null {
  const single = all.flatMap((lizard) => {
    const why = misses(lizard, on);
    return why.length === 1 && NEAREST.includes(why[0]!) ? [{ lizard, miss: why[0]! }] : [];
  });
  const by = ({ lizard: { row, form }, miss }: (typeof single)[number]) =>
    miss === "above" || miss === "least" ? -aboveOf(form) : miss === "fit" ? holdOf(row, form) : 0;
  single.sort(
    (a, b) => NEAREST.indexOf(a.miss) - NEAREST.indexOf(b.miss) || by(a) - by(b) || a.lizard.row.symbol.localeCompare(b.lizard.row.symbol),
  );
  return single[0] ?? null;
}

/** What to set in the address so the name one test hides comes back. One that loses above also keeps less than any
 *  least in force, so both open. */
export function opens({ form }: Lizard, miss: Miss, least: number): Record<string, string | null> {
  if (miss === "fit") return { size: "all" };
  if (miss === "earnings") return { earnings: "all" };
  if (miss === "thin") return { trade: "all" };
  if (miss === "above") return { above: "all", ...(aboveOf(form) < least ? { least: null } : {}) };
  return { least: null };
}

/** The orders: name (the default), then size and expiry; never credit or what it returns. */
export const LIZARD_SORTS: SortOption<Lizard>[] = [
  { id: "symbol", label: "A to Z", hint: "", key: (l) => l.row.symbol },
  { id: "max-loss", label: "Smallest loss", hint: "", key: (l) => lossOf(l.form) },
  { id: "capital", label: "Least buying power", hint: "", key: (l) => holdOf(l.row, l.form) },
  { id: "expiry", label: "Soonest expiry", hint: "", key: (l) => l.row.dte },
];

/** The slider's stops, dollars kept above the calls per contract. 0 is off. */
export const LEAST_STEPS: readonly number[] = [0, 5, 10, 15, 20, 25, 50, 75, 100];

/** The least in force, on a stop: a value between two takes the one below. */
export function leastKept(param: string | null): number {
  const v = Number(param ?? 0);
  return Number.isFinite(v) ? (LEAST_STEPS.filter((s) => s <= v).pop() ?? 0) : 0;
}
