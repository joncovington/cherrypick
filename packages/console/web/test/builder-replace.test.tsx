import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { BuilderSchema } from "@console/shared";
import FIXTURE from "./fixtures/builderSchema.json";
import { BuilderForm, compoundText, compoundValue, type OpenSections } from "../src/pages/Builder/BuilderForm";
import { changedParts, replaceKey } from "../src/pages/Builder/replaceDiff";

const html = (el: React.ReactElement) => renderToString(el).replace(/<!--\s*-->/g, "");
const BASE = FIXTURE as unknown as BuilderSchema;
const ALLOC = BASE.words!.sizes["allocation_pct"]!;
// The fixture predates the compound switch, so give its allocation size the words the module now sends.
const SCHEMA = {
  ...BASE,
  words: {
    ...BASE.words!,
    sizes: {
      ...BASE.words!.sizes,
      allocation_pct: {
        ...ALLOC,
        more: { ...ALLOC.more, compound: "{compound}" },
        values: { compound: { true: "its own results", false: "a fixed allocation" } },
      },
    },
  },
} as BuilderSchema;

const SAVED = {
  symbol: "SPX",
  entry: { kind: "time", at: "15:55" },
  size: { contracts: 1 },
  limits: { max_open: 1, per_day: 1 },
  group: "testing",
  enabled: true,
};

describe("changedParts: what a save over a saved name changes", () => {
  it("names each part that differs, before and after", () => {
    const next = { ...SAVED, size: { allocation_pct: 10, allocation: 10000, compound: true } };
    expect(changedParts(SAVED, next)).toEqual(['size: {"contracts":1} → {"allocation":10000,"allocation_pct":10,"compound":true}']);
  });
  it("reports nothing for an edit that changes nothing, whatever the key order", () => {
    expect(
      changedParts(SAVED, {
        enabled: true,
        group: "testing",
        limits: { per_day: 1, max_open: 1 },
        size: { contracts: 1 },
        entry: { at: "15:55", kind: "time" },
        symbol: "SPX",
      }),
    ).toEqual([]);
  });
  it("shows a removed part and an added one", () => {
    expect(changedParts(SAVED, { ...SAVED, group: undefined, weekdays: [0] })).toEqual(['group: "testing" → none', "weekdays: none → [0]"]);
  });
  it("cuts a long value", () => {
    const [line] = changedParts({ legs: [] }, { legs: Array.from({ length: 40 }, (_, i) => ({ strike: i })) });
    expect(line!.endsWith("…")).toBe(true);
  });
});

describe("replaceKey: a confirmation covers only what was shown", () => {
  it("differs when the name or any part of the spec differs, even past what the note cuts off", () => {
    const long = (n: number) => ({ legs: Array.from({ length: 40 }, (_, i) => ({ strike: i === 39 ? n : i })) });
    const shown = replaceKey("a", long(1));
    expect(replaceKey("a", { legs: long(1).legs })).toBe(shown);
    expect(replaceKey("b", long(1))).not.toBe(shown);
    expect(replaceKey("a", long(2))).not.toBe(shown);
  });
});

describe("the Compound choice has three states", () => {
  const CLOSED: OpenSections = { trade: false, entry: false, filters: false, exits: false, size: true };
  const form = (size: Record<string, unknown>) =>
    html(
      <BuilderForm
        groupAllocation={null}
        schema={SCHEMA}
        spec={{ ...SAVED, size }}
        labels={{}}
        onChange={() => {}}
        open={CLOSED}
        onOpen={() => {}}
        strategy={null}
        setStrategy={() => {}}
        preset={null}
        setPreset={() => {}}
        payoff={{ name: "x", symbol: "SPX", state: "not_placed", entry_kind: null } as never}
      />,
    );
  const select = (out: string) => out.match(/<select[^>]*id="s-compound"[\s\S]*?<\/select>/)?.[0] ?? "";

  it("offers own results and fixed, nothing about a group", () => {
    const sel = select(form({ allocation_pct: 10, allocation: 1000 }));
    expect(sel).toContain("its own results");
    expect(sel).toContain("a fixed allocation");
    expect(sel).not.toContain("group");
  });
  it("shows the chosen state, and an unstated one as fixed", () => {
    expect(select(form({ allocation_pct: 10, allocation: 1000, compound: false }))).toMatch(/<option value="false" selected/);
    expect(select(form({ allocation_pct: 10, allocation: 1000 }))).toMatch(/<option value="false" selected/);
    expect(select(form({ allocation_pct: 10, allocation: 1000, compound: true }))).toMatch(/<option value="true" selected/);
  });
  it("maps the choice to a boolean", () => {
    expect(["true", "false"].map(compoundValue)).toEqual([true, false]);
    expect([undefined, true, false].map(compoundText)).toEqual(["false", "true", "false"]);
  });
  it("is not offered for a size that cannot compound", () => {
    expect(select(form({ contracts: 1 }))).toBe("");
  });
});
