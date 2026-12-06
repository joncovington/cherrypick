/**
 * What an arm's page is still waiting on, in one dashed card at its foot: each figure or card short of
 * data, said once with when it will show (`At 20 sessions (14 now)`), in place of a card of dashes.
 * The thresholds are core's, passed in by the caller; this only groups and draws them.
 */

export interface WaitingItem {
  /** When it shows, as the group's lead (`At 20 sessions (14 now)`, `Not set`); null stands alone. */
  when: string | null;
  what: string;
}

/** The items grouped by `when`, in the order each `when` is first named; a null `when` is one group. */
export function waitingGroups(items: WaitingItem[]): Array<{ when: string | null; what: string[] }> {
  const groups: Array<{ when: string | null; what: string[] }> = [];
  for (const item of items) {
    const g = groups.find((x) => x.when === item.when);
    if (g === undefined) groups.push({ when: item.when, what: [item.what] });
    else g.what.push(item.what);
  }
  return groups;
}

export function WaitingLine({ items }: { items: WaitingItem[] }) {
  if (items.length === 0) return null;
  return (
    <section className="card lv-12 ar-waiting" aria-label="waiting on data">
      <span>Waiting on data</span>
      {waitingGroups(items).map((g) => (
        <span key={g.when ?? ""} className="muted">
          {g.when === null ? g.what.join(" · ") : `${g.when}: ${g.what.join(", ")}.`}
        </span>
      ))}
    </section>
  );
}
