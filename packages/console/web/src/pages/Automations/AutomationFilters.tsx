/** The row of filters over Automations › history and decisions: the dates, each page's own lists, and its chips.
 *  Every choice is in the address, so a link to a page is a link to what it shows. */
import { useState, type ReactNode } from "react";
import type { AutomationsPayload } from "@console/shared";
import { MeasurementBreaks } from "../../components/MeasurementBreaks";
import { DateRangePicker } from "../../components/table/DatePicker";
import { presetRange, useUrlDateRange } from "../../components/table/DateRange";
import { IntegrityChip, Pick } from "../Meic/SummarySlide";

const SPANS = ["week", "month", "30 days", "all"] as const;
type Span = (typeof SPANS)[number];
const spanRange = (s: Span, today: string): [string | null, string | null] =>
  s === "all" ? [null, null] : presetRange(s === "30 days" ? "30d" : s, today);
const spanOf = (from: string | null, to: string | null, today: string): Span | null =>
  SPANS.find((s) => {
    const [f, t] = spanRange(s, today);
    return f === from && t === to;
  }) ?? null;

export interface Filter<K extends string> {
  key: K;
  name: string;
  all: string;
  choices: string[];
  of?: (v: string) => string;
}

export function AutomationFilters<K extends string>({
  label,
  today,
  filters,
  picked,
  onFilter,
  chips,
  breaks,
}: {
  label: string;
  today: string;
  filters: Array<Filter<K>>;
  picked: Record<K, string | null>;
  onFilter: (changes: Partial<Record<K, string | null>>) => void;
  chips: ReactNode;
  breaks: AutomationsPayload["measurementBreaks"];
}) {
  const [open, setOpen] = useState(false);
  const { from, to, setRange } = useUrlDateRange();
  return (
    <div className="card mt-head ac-filters" role="group" aria-label={label}>
      <div className="ac-filter-row">
        <Pick label="range" options={SPANS} value={spanOf(from, to, today)} onPick={(s) => setRange(...spanRange(s, today))} />
        <DateRangePicker from={from} to={to} today={today} onChange={setRange} />
        {filters.map((f) => {
          const value = picked[f.key];
          // A choice from the address stays listed when the range holds none of it.
          const list = value === null || f.choices.includes(value) ? f.choices : [value, ...f.choices];
          return (
            <select
              key={f.key}
              className={`review-session-select ${value === null ? "" : "scope-select-off-default"}`}
              aria-label={f.name}
              value={value ?? ""}
              onChange={(e) => onFilter({ [f.key]: e.target.value === "" ? null : e.target.value } as Partial<Record<K, string | null>>)}
            >
              <option value="">{f.all}</option>
              {list.map((v) => (
                <option key={v} value={v}>
                  {f.of?.(v) ?? v}
                </option>
              ))}
            </select>
          );
        })}
        {filters.some((f) => picked[f.key] !== null) && (
          <button
            type="button"
            className="link-button"
            onClick={() => onFilter(Object.fromEntries(filters.map((f) => [f.key, null])) as Record<K, null>)}
          >
            Clear filters
          </button>
        )}
        <span className="ac-filter-chips">
          {chips}
          {breaks.length > 0 ? <IntegrityChip p={{ integrity: true }} open={open} onToggle={() => setOpen((v) => !v)} /> : null}
        </span>
      </div>
      {open ? (
        <div className="mt-integrity-body">
          <MeasurementBreaks breaks={breaks} />
        </div>
      ) : null}
    </div>
  );
}
