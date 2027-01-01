import type { Preset, Spec, Strategy } from "./BuilderForm";

/**
 * The one unsaved draft the page keeps when it is left, so a click on another page or on All automations
 * does not lose it. It lives in this window only: a change to another draft takes its place, a reload drops
 * it, and its save clears it.
 */
export interface KeptDraft {
  name: string;
  /** The saved automation it is a copy of, or null for a new one. */
  from: string | null;
  spec: Spec;
  strategy: Strategy | null;
  preset: Preset | null;
}

let kept: KeptDraft | null = null;

export const keptDraft = (): KeptDraft | null => kept;

export function keepDraft(d: KeptDraft | null): void {
  kept = d;
}
