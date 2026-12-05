import { afterEach, describe, expect, it } from "vitest";
import { isArmSettingModule } from "@console/shared";
import { readArmSettings, setArmSettingsCaller } from "../src/readers/armSettings.js";

/** A module's arms in words (#1798): the module's own wording passed through, a row not of that shape dropped. */

const ROW = { section: "FILTERS", key: "meic:min_iv_rank", label: "Least IV rank", value: "30%" };

afterEach(() => setArmSettingsCaller());

describe("a module's arms in words", () => {
  it("passes each arm through, dropping a row or an arm that is not the shape", async () => {
    setArmSettingsCaller(() => ({
      ok: true,
      error: null,
      json: {
        ok: true,
        arms: [
          {
            name: "control",
            spec: { size: { contracts: 1 } },
            rows: [ROW, { ...ROW, section: "NOWHERE" }, { ...ROW, key: 1 }, { ...ROW, label: null }, { ...ROW, value: 30 }, "row"],
          },
          { name: "no-rows", spec: {} },
          { rows: [ROW] },
          { name: "tight", spec: "no", rows: [ROW] },
        ],
      },
    }));
    const out = await readArmSettings("meic", 1);
    expect(out.error).toBeNull();
    expect(out.arms).toEqual([
      { name: "control", spec: { size: { contracts: 1 } }, rows: [ROW] },
      { name: "tight", spec: {}, rows: [ROW] },
    ]);
  });

  it("says why when the module refuses or cannot run", async () => {
    setArmSettingsCaller(() => ({ ok: true, error: null, json: { ok: false, error: "no registry" } }));
    expect((await readArmSettings("meic", 2)).error).toBe("no registry");
    setArmSettingsCaller(() => ({ ok: false, error: "not installed", json: null }));
    expect(await readArmSettings("meic", 3)).toEqual({ module: "meic", arms: [], error: "not installed" });
  });

  it("offers only the modules that word their arms", () => {
    expect(isArmSettingModule("meic")).toBe(true);
    for (const m of ["flies", "../meic", "MEIC", ""]) expect(isArmSettingModule(m)).toBe(false);
  });
});
