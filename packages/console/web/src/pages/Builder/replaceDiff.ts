/**
 * What saving an edit over a saved automation of the same name would change, for the Builder to show
 * before it does. A save under an existing name replaces that entry and switches it off, so the person
 * is told which parts differ, and that it was on, before they confirm. Both specs are the editable ones
 * (`editableSpec`), which already leave out the name, the register label and `enabled`.
 */
type Spec = Record<string, unknown>;

const LONGEST = 90;

/** Sorted-key JSON, so two specs that differ only in key order compare equal. */
function stable(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(stable).join(",")}]`;
  if (typeof v === "object" && v !== null) {
    const o = v as Spec;
    return `{${Object.keys(o)
      .sort()
      .map((k) => `${JSON.stringify(k)}:${stable(o[k])}`)
      .join(",")}}`;
  }
  return JSON.stringify(v) ?? "none";
}

function short(v: unknown): string {
  const t = v === undefined ? "none" : stable(v);
  return t.length > LONGEST ? `${t.slice(0, LONGEST - 1)}…` : t;
}

/** What a confirmation covers: the name and the whole spec as it stood, not the cut text it was shown, so
 *  any later edit asks again. */
export function replaceKey(name: string, next: Spec): string {
  return `${name}\n${stable(next)}`;
}

/** One line per top-level part that differs, `size: {…} → {…}`; none when the edit changes nothing. */
export function changedParts(saved: Spec, next: Spec): string[] {
  const keys = [...new Set([...Object.keys(saved), ...Object.keys(next)])].sort();
  return keys.filter((k) => stable(saved[k]) !== stable(next[k])).map((k) => `${k}: ${short(saved[k])} → ${short(next[k])}`);
}
