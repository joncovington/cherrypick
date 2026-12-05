import { ARM_NAME, ARM_SETTING_MODULES, LIBRARY_POINT, LIBRARY_RESULT } from "@console/shared";

/**
 * A run as Compare › settings names it in its address (#1733): a library setting, a saved automation,
 * one of its Builder explore runs, or a module's arm (#1798). One contract, shared by the library's
 * selection bar and the tab.
 */

/** One run set side by side: a library setting, a saved automation, one of its Builder runs, or a module's arm. */
export type RunRef =
  | { kind: "library"; result: string; point: string }
  | { kind: "automation"; name: string }
  | { kind: "run"; name: string; run: string }
  | { kind: "arm"; module: string; name: string };

/** The most runs set side by side, A to F. */
export const MAX_RUNS = 6;

/** A Builder explore run's name: `builder-<automation>-<yymmddHHMM>`. */
const BUILDER_RUN = /^builder-(.+)-(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})$/;

/** "26-11-15 17:30" from a Builder run's name. */
export function runWhen(run: string): string {
  const d = BUILDER_RUN.exec(run);
  return d ? `${d[2]}-${d[3]}-${d[4]} ${d[5]}:${d[6]}` : run;
}

/** A run as the address carries it: `library:<result>:<point>`, `automation:<name>`, `run:<run>`, `arm:<module>:<arm>`. */
export function runParam(r: RunRef): string {
  if (r.kind === "library") return `library:${r.result}:${r.point}`;
  if (r.kind === "arm") return `arm:${r.module}:${r.name}`;
  return r.kind === "automation" ? `automation:${r.name}` : `run:${r.run}`;
}

function parseRun(v: string): RunRef | null {
  const i = v.indexOf(":");
  const kind = v.slice(0, i);
  const rest = v.slice(i + 1);
  if (kind === "library") {
    const j = rest.indexOf(":");
    const result = rest.slice(0, j);
    const point = rest.slice(j + 1);
    return j > 0 && LIBRARY_RESULT.test(result) && LIBRARY_POINT.test(point) ? { kind, result, point } : null;
  }
  if (kind === "automation") return ARM_NAME.test(rest) ? { kind, name: rest } : null;
  if (kind === "arm") {
    // The module is a known one and ends at the first colon; an arm's own name may hold colons.
    const j = rest.indexOf(":");
    const module = rest.slice(0, j);
    const name = rest.slice(j + 1);
    return j > 0 && (ARM_SETTING_MODULES as readonly string[]).includes(module) && ARM_NAME.test(name) ? { kind, module, name } : null;
  }
  if (kind === "run") {
    const name = BUILDER_RUN.exec(rest)?.[1];
    return name !== undefined && ARM_NAME.test(name) ? { kind, name, run: rest } : null;
  }
  return null;
}

/** The runs named, each checked by shape; a malformed one or a repeat is dropped, and at most `MAX_RUNS`. */
export function parseRuns(values: string[]): RunRef[] {
  const out: RunRef[] = [];
  const seen = new Set<string>();
  for (const v of values) {
    const r = parseRun(v);
    if (r === null || seen.has(runParam(r))) continue;
    seen.add(runParam(r));
    out.push(r);
    if (out.length === MAX_RUNS) break;
  }
  return out;
}
