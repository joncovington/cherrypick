import { useState, type ReactNode } from "react";
import { etTimeOfDay } from "../lib/etTime";

// The formatters live in lib/format.ts now -- nothing should import a TABLE component to render a
// number. Re-exported here so the 35 existing call sites keep working unchanged.
export { fmtMoney, fmtNum, fmtPct, fmtPctSigned } from "../lib/format";
import { fmtMoney } from "../lib/format";
import { CardHelpButton, type CardHelpContent } from "./CardHelp";

export function PnlCell({ v }: { v: number | null }) {
  if (v === null) return <span className="muted">—</span>;
  return <span className={v >= 0 ? "pnl-pos" : "pnl-neg"}>{fmtMoney(v)}</span>;
}

export function SkeletonRows({ n, cols }: { n: number; cols: number }) {
  return (
    <>
      {Array.from({ length: n }, (_, i) => (
        <tr key={i}>
          {Array.from({ length: cols }, (_c, c) => (
            <td key={c}>
              <span
                className="skeleton skeleton-cell"
                style={{ width: `${String(c === 0 ? 70 - ((i * 19) % 30) : 45 + ((i * 17 + c * 11) % 30))}%` }}
              />
            </td>
          ))}
        </tr>
      ))}
    </>
  );
}

/** "14:32:05" in ET — the per-card freshness stamp. */
export function asOfLabel(updatedAt: number | undefined): string | null {
  if (updatedAt === undefined || updatedAt === 0) return null;
  return etTimeOfDay(updatedAt);
}

export type SortDir = "asc" | "desc";

export interface SortState {
  key: string | null;
  dir: SortDir;
  toggle: (key: string) => void;
}

/** Column-sort state: first click sorts desc (numbers read best big-first), second flips, third clears. */
export function useSort(): SortState {
  const [key, setKey] = useState<string | null>(null);
  const [dir, setDir] = useState<SortDir>("desc");
  const toggle = (k: string) => {
    if (key !== k) {
      setKey(k);
      setDir("desc");
    } else if (dir === "desc") {
      setDir("asc");
    } else {
      setKey(null);
    }
  };
  return { key, dir, toggle };
}

/** Sort rows by the active column's accessor; nulls always sink to the bottom. */
export function sortRows<T>(rows: T[], sort: SortState, accessors: Record<string, (r: T) => number | string | null>): T[] {
  if (sort.key === null) return rows;
  const get = accessors[sort.key];
  if (get === undefined) return rows;
  const mul = sort.dir === "asc" ? 1 : -1;
  return [...rows].sort((a, b) => {
    const va = get(a);
    const vb = get(b);
    if (va === null && vb === null) return 0;
    if (va === null) return 1;
    if (vb === null) return -1;
    if (typeof va === "string" || typeof vb === "string") {
      return mul * String(va).localeCompare(String(vb));
    }
    return mul * (va - vb);
  });
}

/**
 * A header cell wired to a useSort state. The label is a button, so the sort is reachable from the
 * keyboard; ▴/▾ marks the active column. For a table whose rows are all in hand -- a server-paged
 * table sorts on the server instead (`usePage().toggleSort`, `HistoryTable`'s `sortKey`).
 */
export function SortTh({
  label,
  k,
  sort,
  className,
  title,
}: {
  label: ReactNode;
  k: string;
  sort: SortState;
  className?: string;
  title?: string;
}) {
  const active = sort.key === k;
  return (
    <th className={className} title={title} aria-sort={active ? (sort.dir === "asc" ? "ascending" : "descending") : undefined}>
      <button type="button" className="th-sort" onClick={() => sort.toggle(k)}>
        {label}
        {active ? (sort.dir === "asc" ? " ▴" : " ▾") : ""}
      </button>
    </th>
  );
}

/** A DataCard header that sorts: its label and the accessor key it sorts by. */
export interface SortHeader {
  label: string;
  k: string;
  title?: string;
}

const COLLAPSE_KEY = "cherrypick-console-collapsed-v1";

function readCollapsed(): Record<string, boolean> {
  try {
    return JSON.parse(localStorage.getItem(COLLAPSE_KEY) ?? "{}") as Record<string, boolean>;
  } catch {
    return {};
  }
}

/**
 * Collapse state persisted per card title, like the old dashboards remembered layout.
 *
 * `defaultCollapsed` only applies the FIRST time a key is ever seen — once a viewer has toggled a
 * card, that explicit choice (open or closed) is what persists, never the page's default. Both
 * states are stored explicitly (not just `true`) so "I opened this on purpose" survives a reload
 * even for a card whose page-level default is collapsed.
 */
export function useCollapsed(key: string, defaultCollapsed = false): [boolean, () => void] {
  const [collapsed, setCollapsed] = useState(() => {
    const stored = readCollapsed()[key];
    return stored === undefined ? defaultCollapsed : stored;
  });
  const toggle = () => {
    const next = !collapsed;
    setCollapsed(next);
    const all = readCollapsed();
    all[key] = next;
    try {
      localStorage.setItem(COLLAPSE_KEY, JSON.stringify(all));
    } catch {
      /* storage unavailable — collapse still works for the session */
    }
  };
  return [collapsed, toggle];
}

interface CardProps {
  title: ReactNode;
  /** Stable key for persisted collapse; defaults to the title when it's a string. */
  collapseKey?: string;
  /** Query dataUpdatedAt — renders an "as of" stamp so staleness is never invisible. */
  updatedAt?: number;
  isError?: boolean;
  controls?: ReactNode;
  /** Warning chips (`WarnChip`), grouped at the head's top right beside the "as of". */
  warnings?: ReactNode;
  /** The outer section's id, where something on the page links to the card. */
  id?: string;
  /** Extra class on the outer section — e.g. "view-fade" for a tab body that should fade in. */
  className?: string;
  /** Collapsed the first time this key is seen (e.g. the guide/help slide, read once then
   *  skimmed) -- an explicit later toggle always wins over this. */
  defaultCollapsed?: boolean;
  /** Pointer over the card, e.g. to hold a rotating card still while it is being read. */
  onHoverChange?: (hovered: boolean) => void;
  /** The card's explanation, behind a ? beside its title (components/CardHelp.tsx). */
  help?: CardHelpContent;
  /** A caveat that must not be missed, as a small amber flag beside the ?; needs help. */
  flag?: ReactNode;
  /** Print the card open even when it is collapsed on screen: its children stay mounted, hidden on
   *  screen (`card-print-body`) and shown by the page's print rule. */
  printOpen?: boolean;
  children: ReactNode;
}

/** Card shell with the house header: collapse caret, title, its help, controls, freshness stamp. */
export function Card({
  id,
  title,
  collapseKey,
  updatedAt,
  isError = false,
  controls,
  warnings,
  className,
  defaultCollapsed,
  onHoverChange,
  help,
  flag,
  printOpen = false,
  children,
}: CardProps) {
  const key = collapseKey ?? (typeof title === "string" ? title : "card");
  const [collapsed, toggle] = useCollapsed(key, defaultCollapsed);
  const asOf = asOfLabel(updatedAt);
  return (
    <section
      id={id}
      className={`card ${className ?? ""} ${isError ? "card-stale" : ""}`}
      onMouseEnter={onHoverChange !== undefined ? () => onHoverChange(true) : undefined}
      onMouseLeave={onHoverChange !== undefined ? () => onHoverChange(false) : undefined}
    >
      <div className="card-head">
        <button
          type="button"
          className={`btn btn-quiet collapse-toggle ${collapsed ? "" : "collapse-toggle-open"}`}
          onClick={toggle}
          aria-expanded={!collapsed}
          aria-label={collapsed ? "expand" : "collapse"}
        >
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
            <path d="M4.5 2.5L8 6l-3.5 3.5" />
          </svg>
        </button>
        <h2>{title}</h2>
        {help ? <CardHelpButton cardTitle={typeof title === "string" ? title : key} help={help} flag={flag} /> : null}
        {controls}
        {(Array.isArray(warnings) ? warnings.length > 0 : warnings) ? <span className="card-warns">{warnings}</span> : null}
        {asOf !== null && (
          <span className="card-asof" title="last refreshed (ET)">
            as of {asOf}
          </span>
        )}
      </div>
      {!collapsed ? <div className="view-fade">{children}</div> : printOpen ? <div className="card-print-body">{children}</div> : null}
    </section>
  );
}

interface DataCardProps {
  title: string;
  /** A plain string is a fixed header; a `SortHeader` sorts by its key, given `sort`. */
  headers: Array<string | SortHeader>;
  /** The sort state for the `SortHeader`s; the caller orders its rows with `sortRows`. */
  sort?: SortState;
  loading: boolean;
  isError?: boolean;
  empty?: string;
  rowCount: number;
  skeletonRows?: number;
  /** Right-align every column from this index on — numbers read down a column. */
  numFrom?: number;
  /** Extra class on the table itself, for per-table column behavior. */
  tableClass?: string;
  /** Rendered under the table — pagers and per-table notes. */
  footer?: ReactNode;
  /** Dim the rows while a new page loads, without collapsing the card. */
  busy?: boolean;
  updatedAt?: number;
  controls?: ReactNode;
  /** Extra class on the outer card — e.g. "view-fade" for a tab body that should fade in. */
  className?: string;
  /** The card's explanation and its amber flag, as on `Card`. */
  help?: CardHelpContent;
  flag?: ReactNode;
  children: ReactNode;
}

/**
 * Card + table with the house loading behavior: renders at final size with
 * skeleton rows on first load, keeps stale data visible on refetch errors.
 */
export function DataCard({
  title,
  headers,
  loading,
  isError = false,
  empty = "no rows",
  rowCount,
  skeletonRows = 6,
  numFrom,
  tableClass = "",
  footer,
  busy = false,
  updatedAt,
  controls,
  className,
  sort,
  help,
  flag,
  children,
}: DataCardProps) {
  return (
    <Card title={title} updatedAt={updatedAt} isError={isError} controls={controls} className={className} help={help} flag={flag}>
      <div className={`table-scroll ${busy ? "table-busy" : ""}`}>
        <table className={`data-table ${numFrom !== undefined ? `num-from-${Math.min(numFrom, 6)}` : ""} ${tableClass}`}>
          <thead>
            <tr>
              {headers.map((h, i) =>
                typeof h === "string" || sort === undefined ? (
                  <th key={`${typeof h === "string" ? h : h.label}-${i}`} title={typeof h === "string" ? undefined : h.title}>
                    {typeof h === "string" ? h : h.label}
                  </th>
                ) : (
                  <SortTh key={`${h.k}-${i}`} label={h.label} k={h.k} sort={sort} title={h.title} />
                ),
              )}
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <SkeletonRows n={skeletonRows} cols={headers.length} />
            ) : rowCount === 0 ? (
              <tr>
                <td colSpan={headers.length} className="muted">
                  {empty}
                </td>
              </tr>
            ) : (
              children
            )}
          </tbody>
        </table>
      </div>
      {footer !== undefined && footer !== false && <div className="card-footer">{footer}</div>}
    </Card>
  );
}
