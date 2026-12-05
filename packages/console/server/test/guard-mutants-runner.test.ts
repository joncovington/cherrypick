import { describe, expect, it } from "vitest";
import { check, killedByAnAssertion } from "../../tools/guard-mutants.mjs";
import { MUTANTS } from "../../tools/guard-mutants/mutants.mjs";

/**
 * tools/guard-mutants.mjs's verdicts (#1523), against a fake vitest so they are shown without a run:
 * only a failure ON AN ASSERTION kills a mutant, a pass is a survivor, and a clean run that fails
 * vouches for nothing.
 */
type Run = (workspace: string, tests: string[], mutantId?: string | null) => { code: number; out: string };

const m = (id: string, workspace = "server") => ({ id, breaks: id, workspace, tests: ["test/a.test.ts"] });

const fake =
  (byId: Record<string, { code: number; out: string }>, clean = { code: 0, out: "ok" }): Run =>
  (_w, _t, id) =>
    id ? byId[id] : clean;

describe("the guard mutant runner", () => {
  it("kills a mutant only on an assertion", () => {
    expect(killedByAnAssertion("AssertionError: expected 202 to be 409")).toBe(true);
    expect(killedByAnAssertion("Error: cannot apply x: src/a.ts does not hold its text exactly once")).toBe(false);
  });

  it("reports a killed, a survived and a crashed mutant, and fails the run unless every one is killed", () => {
    const report = check(
      [m("dies"), m("lives"), m("crashes")],
      fake({
        dies: { code: 1, out: "FAIL x\nAssertionError: expected true to be false" },
        lives: { code: 0, out: "Tests 3 passed" },
        crashes: { code: 1, out: "Error: cannot apply crashes" },
      }),
    );
    expect(report.mutants.map((r: { verdict: string }) => r.verdict)).toEqual(["killed", "survived", "error"]);
    expect(report.ok).toBe(false);
    expect(check([m("dies")], fake({ dies: { code: 1, out: "AssertionError" } })).ok).toBe(true);
    expect(check([], fake({})).ok).toBe(false); // nothing run vouches for nothing
  });

  it("vouches for no mutant when the clean run already fails", () => {
    const report = check([m("dies")], fake({ dies: { code: 1, out: "AssertionError" } }, { code: 1, out: "FAIL" }));
    expect(report.baseline.server.ok).toBe(false);
    expect(report.mutants[0].verdict).toBe("error");
    expect(report.ok).toBe(false);
  });

  it("has a table whose ids are unique, whose workspaces exist, and whose text changes something", () => {
    const ids = MUTANTS.map((x: { id: string }) => x.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const x of MUTANTS as Array<{ workspace: string; tests: string[]; find: string; replace: string }>) {
      expect(["server", "web"]).toContain(x.workspace);
      expect(x.tests.length).toBeGreaterThan(0);
      expect(x.find).not.toBe(x.replace);
    }
  });
});
