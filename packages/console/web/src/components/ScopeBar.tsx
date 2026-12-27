import { useRef, useState, type ReactNode } from "react";
import { FIRST_PAGE, PAGE_SIZES, type PageState } from "../lib/api";

/** Page-wide scope selectors — the shape every module dashboard leads with. */
export function ScopeSelect({
  label,
  value,
  options,
  onChange,
  allLabel = "all",
}: {
  label: string;
  value: string | null;
  options: string[] | undefined;
  onChange: (v: string | null) => void;
  /** null drops the all option: the page then always reads one value (live MEIC, read per arm and symbol). */
  allLabel?: string | null;
}) {
  return (
    <select
      className="chip review-session-select"
      value={value ?? ""}
      onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)}
      aria-label={label}
      title={label}
    >
      {allLabel !== null && <option value="">{allLabel}</option>}
      {options?.map((o) => (
        <option key={o} value={o}>
          {o}
        </option>
      ))}
    </select>
  );
}

/**
 * Era selector. Unlike the other scope selects, its default is not "everything"
 * — it is the module's current era, matching what the module's own analytics
 * count as evidence. Earlier eras stay reachable, and picking one says so out
 * loud rather than quietly mixing shakedown rows into the numbers.
 */
/**
 * The era scope control, shared by every module that has eras.
 *
 * Flies carried a second copy of this. The two differed in exactly the parts that SHOULD differ
 * per module — a human label for each era, and a tooltip explaining what pooling that module's
 * eras would distort — so both are parameters rather than something to flatten. The suite is
 * deliberate about each module's own vocabulary; a shared control should not make the console
 * speak a language none of them use.
 *
 * `label` falls back to `era <key>`, which is what MEIC always rendered.
 */
export function EraSelect({
  value,
  eras,
  currentEra,
  onChange,
  title = "Everything on this page is scoped to this era. Pooling eras reads as one book when it is really two.",
  pooledLabel,
}: {
  value: string | null;
  eras: Array<{ era: string; trades: number; label?: string }> | undefined;
  currentEra: string | undefined;
  onChange: (v: string | null) => void;
  title?: string;
  pooledLabel?: string;
}) {
  if (eras === undefined || eras.length < 2) return null;
  const total = eras.reduce((s, e) => s + e.trades, 0);
  const current = eras.find((e) => e.era === currentEra);
  const name = (e: { era: string; label?: string }): string => e.label ?? `era ${e.era}`;
  return (
    <select
      className={`chip review-session-select ${value === null ? "" : "scope-select-off-default"}`}
      value={value ?? ""}
      onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)}
      aria-label="era"
      title={title}
    >
      <option value="">
        {current === undefined ? `era ${currentEra ?? ""}` : name(current)} · {current?.trades ?? 0}
      </option>
      {eras
        .filter((e) => e.era !== currentEra)
        .map((e) => (
          <option key={e.era} value={e.era}>
            {name(e)} · {e.trades}
          </option>
        ))}
      <option value="ALL">
        {pooledLabel ?? "every era"} · {total}
      </option>
    </select>
  );
}

/** A tab strip in the page title row, styled like the mode toggle. */
export function TabStrip<T extends string>({
  tabs,
  value,
  onChange,
  labels,
  ariaLabel = "tabs",
}: {
  tabs: readonly T[];
  value: T;
  onChange: (t: T) => void;
  /** Optional per-tab display override (e.g. a name plus a count badge) -- a tab with no entry
      here just renders its own key. */
  labels?: Partial<Record<T, ReactNode>>;
  ariaLabel?: string;
}) {
  return (
    <div className="mode-toggle" style={{ marginLeft: 0 }} role="tablist" aria-label={ariaLabel}>
      {tabs.map((t) => (
        <button
          key={t}
          type="button"
          role="tab"
          aria-selected={value === t}
          className={value === t ? "mode-btn active" : "mode-btn"}
          onClick={() => onChange(t)}
        >
          {labels?.[t] ?? t}
        </button>
      ))}
    </div>
  );
}

/** The sort after a click on `key`: desc, then asc, then none -- the cycle `useSort` uses. */
export function nextSort(cur: { sort?: string; dir?: "asc" | "desc" }, key: string): { sort?: string; dir?: "asc" | "desc" } {
  if (cur.sort !== key) return { sort: key, dir: "desc" };
  if (cur.dir !== "asc") return { sort: key, dir: "asc" };
  return {};
}

/**
 * One table's page state, with the reset every filter change needs: an offset
 * into a result set that no longer exists points nowhere.
 */
export function usePage(
  resetKeys: unknown[] = [],
  initialLimit: number = FIRST_PAGE.limit,
  /** The sort a link asked for; a press of a column after it stands. */
  initialSort: Pick<PageState, "sort" | "dir"> = {},
): {
  page: PageState;
  setOffset: (v: number) => void;
  setLimit: (v: number) => void;
  /** Cycle a column's sort: largest first, then smallest first, then the table's own order. Back
   *  to the first page, since the old offset points into a different ordering. */
  toggleSort: (key: string) => void;
  /** Set the sort outright (a panel's radio), or clear it with no key. Back to the first page. */
  setSort: (key?: string, dir?: "asc" | "desc") => void;
} {
  const [page, setPage] = useState<PageState>({ ...FIRST_PAGE, limit: initialLimit, ...initialSort });
  const key = JSON.stringify(resetKeys);
  const seen = useRef(key);
  if (seen.current !== key) {
    seen.current = key;
    if (page.offset !== 0) setPage((p) => ({ ...p, offset: 0 }));
  }
  return {
    page,
    setOffset: (offset: number) => setPage((p) => ({ ...p, offset })),
    setLimit: (limit: number) => setPage((p) => ({ ...p, limit, offset: Math.floor(p.offset / limit) * limit })),
    toggleSort: (key: string) => setPage((p) => ({ limit: p.limit, offset: 0, ...nextSort(p, key) })),
    setSort: (key, dir) => setPage((p) => ({ limit: p.limit, offset: 0, ...(key === undefined ? {} : { sort: key, dir: dir ?? "desc" }) })),
  };
}

/**
 * Pager for a server-paged table. Reports the window against the true match
 * count, so the reader always knows how much sits outside the page — a table
 * that quietly stops at its page size is the thing this exists to prevent.
 */
export function Pager({
  offset,
  limit,
  total,
  pageSizes = PAGE_SIZES,
  onOffset,
  onLimit,
}: {
  offset: number;
  limit: number;
  total: number;
  pageSizes?: readonly number[];
  onOffset: (v: number) => void;
  onLimit: (v: number) => void;
}) {
  const first = total === 0 ? 0 : offset + 1;
  const last = Math.min(offset + limit, total);
  const atStart = offset <= 0;
  const atEnd = last >= total;
  return (
    <div className="pager">
      <button type="button" className="pager-btn" disabled={atStart} onClick={() => onOffset(0)} title="first page">
        ⏮
      </button>
      <button
        type="button"
        className="pager-btn"
        disabled={atStart}
        onClick={() => onOffset(Math.max(0, offset - limit))}
        title="previous page"
      >
        ◀
      </button>
      <span className="pager-range">
        {first.toLocaleString()}–{last.toLocaleString()} of {total.toLocaleString()}
      </span>
      <button type="button" className="pager-btn" disabled={atEnd} onClick={() => onOffset(offset + limit)} title="next page">
        ▶
      </button>
      <button
        type="button"
        className="pager-btn"
        disabled={atEnd}
        onClick={() => onOffset(Math.max(0, (Math.ceil(total / limit) - 1) * limit))}
        title="last page"
      >
        ⏭
      </button>
      <select
        className="text-input pager-size"
        value={limit}
        onChange={(e) => {
          // Keep the first visible row visible across a page-size change.
          const next = Number(e.target.value);
          onLimit(next);
          onOffset(Math.floor(offset / next) * next);
        }}
        aria-label="rows per page"
        title="rows per page"
      >
        {pageSizes.map((n) => (
          <option key={n} value={n}>
            {n} / page
          </option>
        ))}
      </select>
    </div>
  );
}

/** Loop freshness pill: LIVE when the module's loop wrote within its window. */
export function LoopPill({
  state,
  ageSeconds,
  detail,
  plain = false,
}: {
  state: "live" | "idle" | "no-data" | undefined;
  ageSeconds: number | null | undefined;
  detail?: string;
  /** In words and colored only when something is off, for a page in the plain look. */
  plain?: boolean;
}) {
  if (state === undefined) return null;
  const age =
    ageSeconds == null
      ? ""
      : ageSeconds < 90
        ? ` · ${Math.round(ageSeconds)}s ago`
        : ageSeconds < 5400
          ? ` · ${Math.round(ageSeconds / 60)}m ago`
          : ` · ${(ageSeconds / 3600).toFixed(1)}h ago`;
  if (plain) {
    const ran = age.replace(" · ", " ran ");
    return (
      <span className={`chip ${state === "live" ? "" : "chip-warn"}`} title={detail}>
        {state === "no-data" ? "no loop data" : state === "idle" ? `loop idle${ran && `, last${ran}`}` : `loop${ran || " live"}`}
      </span>
    );
  }
  const cls = state === "live" ? "chip-ok" : state === "idle" ? "chip-warn" : "chip-missing";
  return (
    <span className={`chip ${cls}`} title={detail}>
      {state === "live" ? "● loop live" : state === "idle" ? "◐ loop idle" : "○ no loop data"}
      {age}
    </span>
  );
}
