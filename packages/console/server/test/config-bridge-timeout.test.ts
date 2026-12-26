import { describe, it, expect } from "vitest";
import { spawnSync } from "node:child_process";
import { suitePython } from "@console/shared/paths";
import { limitFor, spawnBridge } from "../src/services/configBridge.js";

/**
 * A config-bridge call killed at its time limit says it timed out (#2207). It used to say the
 * orchestrator package "must be installed … exit null", which named the wrong fault for a read that
 * was there and merely slow: the library's, about 1.8 MB, under a busy CPU.
 */

const hasPython = spawnSync(suitePython(), ["-c", "print(1)"], { encoding: "utf-8" }).status === 0;

describe("the config bridge's limits", () => {
  it("gives the library's two reads their own limit and leaves every other op its own", () => {
    expect(limitFor("library_results")).toBe(45_000);
    expect(limitFor("library_uncovered")).toBe(45_000);
    expect(limitFor("fullset_add")).toBe(90_000);
    expect(limitFor("fullset_plan")).toBe(45_000);
    expect(limitFor("features")).toBe(20_000);
  });
});

describe.skipIf(!hasPython)("a config-bridge call at its limit", () => {
  it("says it timed out, not that the package is missing", async () => {
    const res = await spawnBridge({ op: "features" }, ["-c", "import time; time.sleep(20)"], 1_000);
    expect(res).toEqual({ ok: false, code: "unavailable", error: "config bridge unavailable — timed out after 1 s" });
  });

  it("keeps the install hint for a child that fails by itself", async () => {
    const res = await spawnBridge({ op: "features" }, ["-c", "import sys; sys.exit(3)"], 20_000);
    expect(res.ok).toBe(false);
    expect((res as { error: string }).error).toContain("must be installed");
    expect((res as { error: string }).error).toContain("exit 3");
  });

  it("lets a call inside its limit answer", async () => {
    const res = await spawnBridge({ op: "features" }, ["-c", "import json; print(json.dumps({'ok': True, 'n': 1}))"], 20_000);
    expect(res).toEqual({ ok: true, n: 1 });
  });
});
