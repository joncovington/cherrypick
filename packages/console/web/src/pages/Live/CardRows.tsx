import { useState, type ReactNode } from "react";
import { fmtCash } from "../../lib/format";
import { tone } from "./manageParts";

/**
 * Rows for a tab whose items are parent cards (a PMCC, a wheel cycle): one line each, drawn in the
 * trade rows' classes so every rows view in the suite reads alike, and a row opens its full card in
 * place. Every figure is the caller's, taken from what its card shows.
 */
export interface CardRow {
  key: string;
  symbol: string;
  shape: string;
  /** Whole-position cash, signed; null draws a dash. */
  cash: number | null;
  label: string;
  after: string;
  chips: ReactNode;
  card: ReactNode;
}

/**
 * One rows-view line: the caret is the toggle, a button whose hit area stretches over the whole line,
 * and the cells and chips are its siblings, so a chip's own button never sits inside another.
 */
export function TrRow({
  open,
  onToggle,
  label,
  chips,
  children,
}: {
  open: boolean;
  onToggle: () => void;
  label: string;
  chips: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="tr-row" data-open={open ? "true" : undefined}>
      <button type="button" className="tr-caret" aria-expanded={open} aria-label={`${open ? "Close" : "Open"} ${label}`} onClick={onToggle}>
        <span className="tr-caret-glyph" aria-hidden="true">
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.5">
            <path d="M4.5 2.5L8 6l-3.5 3.5" />
          </svg>
        </span>
      </button>
      {children}
      <span className="tr-chips">{chips}</span>
    </div>
  );
}

export function CardRows({ rows }: { rows: CardRow[] }) {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const toggle = (k: string) => {
    const next = new Set(open);
    if (next.has(k)) next.delete(k);
    else next.add(k);
    setOpen(next);
  };
  return (
    <div className="tr-list" role="list">
      {rows.map((r) => (
        <div key={r.key} role="listitem" className="tr-item">
          <TrRow open={open.has(r.key)} onToggle={() => toggle(r.key)} label={r.symbol} chips={r.chips}>
            <span className="tr-sym">{r.symbol}</span>
            <span className="tr-shape">{r.shape}</span>
            <span className={`tr-cash ${tone(r.cash)}`}>{fmtCash(r.cash)}</span>
            <span className="tr-cap">
              <span className="tr-cap-label">{r.label}</span>
            </span>
            <span className="tr-after">{r.after}</span>
          </TrRow>
          {open.has(r.key) ? <div className="tr-open">{r.card}</div> : null}
        </div>
      ))}
    </div>
  );
}
