import { describe, it, expect } from "vitest";
import type { GroupsEditView } from "@console/shared";
import {
  limitCount,
  limitSentences,
  limitsMoved,
  limitValue,
  pendingWords,
  refusedFoot,
  refusedTotal,
  refusedRow,
} from "../src/pages/Automations/groupLimits";
import { changeItems, startDraft } from "../src/pages/Automations/AutomationsGroups";

/** A group's limits on the Groups page (#1732), in the module's own words (`words.GROUP_LIMITS`). */
const W = {
  per_day: {
    label: "Entries a day",
    about: "Most entries the whole group makes in a session; blank: any.",
    sentence: "at most {per_day} entries a day",
  },
  max_open: {
    label: "Most open",
    about: "Most positions the group holds at once; blank: any.",
    sentence: "at most {max_open} open at once",
  },
  exclude: {
    label: "Same bet",
    sentence: "{exclude}",
    choices: { "": "allowed", same_side: "one per symbol and side", same_side_expiry: "one per symbol, side and expiry" },
    values: { exclude: { same_side: "one bet per symbol and side", same_side_expiry: "one bet per symbol, side and expiry" } },
  },
};
const R = {
  cap: "the group's cap",
  share: "its share",
  unknown: "the group's risk (which cap was not recorded)",
  per_day: "the group's entries a day",
  max_open: "the group's most open",
  same_side: "the same bet",
};

describe("a group's limits", () => {
  it("reads each limit set as its sentence, and none as nothing", () => {
    expect(limitSentences({ per_day: 2, max_open: 3, exclude: "same_side" }, W)).toEqual([
      "at most 2 entries a day",
      "at most 3 open at once",
      "one bet per symbol and side",
    ]);
    expect(limitSentences({ allocation: 9300 }, W)).toEqual([]);
    expect(limitSentences(undefined, W)).toEqual([]);
  });

  it("words a limit's value for the change list, blank as any and no rule as allowed", () => {
    expect(limitValue("per_day", 3, W)).toBe("3");
    expect(limitValue("max_open", undefined, W)).toBe("any");
    expect(limitValue("exclude", undefined, W)).toBe("allowed");
    expect(limitValue("exclude", "same_side_expiry", W)).toBe("one per symbol, side and expiry");
    // Before the module's words load: no rule still reads "allowed", a rule its own key.
    expect(limitValue("exclude", undefined, undefined)).toBe("allowed");
    expect(limitValue("exclude", "same_side", undefined)).toBe("same_side");
  });

  it("knows when a limit moved", () => {
    expect(limitsMoved({ per_day: 2 }, { per_day: 2 })).toBe(false);
    expect(limitsMoved({ per_day: 2 }, { per_day: 3 })).toBe(true);
    expect(limitsMoved({ exclude: "same_side" }, {})).toBe(true);
    expect(limitsMoved({ allocation: 1 }, { allocation: 2 })).toBe(false);
  });

  it("says what a waiting change changes, and only that", () => {
    const today = { allocation: 9300, max_risk: 4000, per_day: 2, exclude: "same_side" as const };
    expect(pendingWords(today, { ...today, per_day: 3 }, W)).toBe("at most 3 entries a day");
    expect(pendingWords(today, { allocation: 9300, max_risk: 4000, per_day: 2 }, W)).toBe("same bet allowed");
    expect(pendingWords(today, { ...today, max_risk: 5000, max_open: 4 }, W)).toBe("max risk $5,000 · at most 4 open at once");
    expect(pendingWords(today, { max_risk: 4000, exclude: "same_side" }, W)).toBe("no allocation · entries a day any");
  });

  it("counts every rule's refusals and names the ones that bound", () => {
    const r = { cap: 2, share: 1, unknown: 0, per_day: 3, max_open: 0, same_side: 1, latest: [] };
    expect(refusedTotal(r)).toBe(7);
    expect(refusedFoot(r, R)).toBe("2 by the group's cap · 1 by its share · 3 by the group's entries a day · 1 by the same bet");
    // An older module counts the cap and the shares only.
    expect(refusedTotal({ cap: 2, share: 1, unknown: 1, latest: [] })).toBe(4);
    expect(refusedFoot({ cap: 0, share: 0, unknown: 0, latest: [] }, R)).toBe("none");
  });

  it("reads a refusal in the module's words, or names its rule where they are missing", () => {
    expect(refusedRow({ session: "s", automation: "a", by: "same_side", words: "the same bet: SPX already held leaning bullish" }, R)).toBe(
      "the same bet: SPX already held leaning bullish",
    );
    expect(refusedRow({ session: "s", automation: "a", by: "per_day" }, R)).toBe("the group's entries a day");
    // Before the module's words load, each rule still reads by its name.
    expect(refusedRow({ session: "s", automation: "a", by: "share" }, undefined)).toBe("its share");
    expect(refusedFoot({ cap: 1, share: 0, unknown: 0, per_day: 2, latest: [] }, undefined)).toBe(
      "1 by the group's cap · 2 by the group's entries a day",
    );
  });

  it("takes a count limit as a whole number above 0, blank as none, anything else as not one", () => {
    expect(limitCount(" 3 ")).toBe(3);
    expect(limitCount("")).toBeUndefined();
    for (const bad of ["0", "-1", "2.5", "two"]) expect(limitCount(bad)).toBeNull();
  });

  it("lists a limit's change with the others, and undoes it alone", () => {
    const view = {
      today: "2026-12-06",
      next_session: "2026-12-08",
      counts: {},
      groups: [{ name: "g", enabled: true, per_day: 2, members: [] }],
      ungrouped: [],
    } as unknown as GroupsEditView;
    const draft = startDraft(view);
    const changed = { ...draft, groups: { g: { ...draft.groups.g!, per_day: 3, exclude: "same_side" as const } } };
    const items = changeItems(view, changed, null, W);
    expect(items.map((i) => [i.what, i.was, i.becomes])).toEqual([
      ["entries a day", "2", "3"],
      ["same bet", "allowed", "one per symbol and side"],
    ]);
    expect(items[0]!.undo(changed).groups.g!.per_day).toBe(2);
    expect(items[1]!.undo(changed).groups.g!.exclude).toBeUndefined();
  });
});
