/** The "by automation / by group" switch on performance and costs, and their rows by group. Every figure is the
 *  automations package's (`cli groups-read`). */
import { useSearchParams } from "react-router-dom";
import type { AutomationsGroupsRead, AutomationsLine } from "@console/shared";

export type By = "automation" | "group";

/** The performance and costs pages' switch, kept in the address (`?by=group`). */
export function useBy(): [By, (b: By) => void] {
  const [params, setParams] = useSearchParams();
  const by: By = params.get("by") === "group" ? "group" : "automation";
  const set = (b: By) =>
    setParams(
      (p) => {
        const next = new URLSearchParams(p);
        if (b === "group") next.set("by", "group");
        else next.delete("by");
        return next;
      },
      { replace: true },
    );
  return [by, set];
}

export function ByToggle({ by, onChange }: { by: By; onChange: (b: By) => void }) {
  return (
    <div className="grp-by">
      <span className="mode-toggle" role="group" aria-label="Rows by automation or by group">
        {(["automation", "group"] as const).map((b) => (
          <button
            key={b}
            type="button"
            className={by === b ? "mode-btn active" : "mode-btn"}
            aria-pressed={by === b}
            onClick={() => onChange(b)}
          >
            by {b}
          </button>
        ))}
      </span>
    </div>
  );
}

export const NO_GROUP_LABEL = "no group";

/** Each group's line (the module's, unchanged) and its members, and the automations in none, as the pages' rows. */
export function groupRows(read: AutomationsGroupsRead | undefined): Array<[string, AutomationsLine, string[]]> {
  if (read === undefined) return [];
  const rows: Array<[string, AutomationsLine, string[]]> = read.groups.map((g) => [g.name, g.line, g.members]);
  if (read.ungrouped.members.length > 0) rows.push([NO_GROUP_LABEL, read.ungrouped.line, read.ungrouped.members]);
  return rows;
}

/** Where a group's name leads: its own view in Groups. */
export function groupHref(name: string): string {
  return name === NO_GROUP_LABEL ? "/automations/groups?group=_none" : `/automations/groups?group=${encodeURIComponent(name)}`;
}
