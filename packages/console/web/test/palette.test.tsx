import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { SuiteFeatures } from "@console/shared";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { marked, openingGroups, pageEntries, searchEntries, type Entry } from "../src/lib/palette";
import { reduceKey } from "../src/lib/keyboardNav";
import { ShortcutList, shortcutGroups } from "../src/components/shell/ShortcutList";

// The search box finds only pages the rail would show, and the shortcut list names only keys that work.

const features = (over: object = {}) =>
  ({ ok: true, features: {}, modules: {}, services: {}, capabilities: {}, live: {}, ...over }) as unknown as SuiteFeatures;
const pages = pageEntries(features({ features: { backtest_results: true } }), null);
const names = (g: { entries: Entry[] }[]) => g.flatMap((x) => x.entries.map((e) => e.name));

describe("the pages it knows", () => {
  it("lists a page and each of its tabs, with the shortcut where one exists", () => {
    expect(pages.find((e) => e.to === "/meic")).toMatchObject({ name: "MEIC", keys: ["1"] });
    expect(pages.find((e) => e.to === "/live")?.keys).toEqual(["g", "l"]);
    expect(pages.find((e) => e.to === "/automations/builder")?.keys).toEqual(["g", "u"]);
    expect(pages.some((e) => e.to === "/meic/performance")).toBe(true);
  });

  it("guard: leaves out an off module, and the licensed tabs until they may be shown", () => {
    const off = pageEntries(features({ modules: { meic: { enabled: false } } }), null).map((e) => e.to);
    expect(off.some((to) => to === "/meic" || to.startsWith("/meic/"))).toBe(false);
    expect(off).not.toContain("/backtest/runs");
    expect(pageEntries(undefined, null).map((e) => e.to)).not.toContain("/compare/studies");
    expect(pages.map((e) => e.to)).toContain("/backtest/runs");
  });
});

describe("searching", () => {
  const entries: Entry[] = [
    ...pages,
    { kind: "Arms", name: "noon-n2", detail: "MEIC arm", to: "/meic/arm/noon-n2" },
    { kind: "Symbols", name: "NVDA", detail: "daily chart", to: "/charts/chart?symbol=NVDA&tf=1d" },
  ];

  it("needs every word, in any order, in the name or beside it", () => {
    expect(names(searchEntries(entries, "costs meic"))).toEqual(["MEIC › costs"]);
    expect(names(searchEntries(entries, "meic noon"))).toEqual(["noon-n2"]);
    expect(searchEntries(entries, "zzqq")).toEqual([]);
  });

  it("puts an exact name first, and the kind that holds it", () => {
    const g = searchEntries(entries, "nvda");
    expect(g[0]).toMatchObject({ title: "Symbols" });
    expect(names(searchEntries(entries, "meic"))[0]).toBe("MEIC");
  });

  it("marks what matched", () => {
    expect(marked("MEIC › costs", ["cost"])).toEqual([
      { text: "MEIC › ", hit: false },
      { text: "cost", hit: true },
      { text: "s", hit: false },
    ]);
  });

  it("opens on the last pages, without the one on screen, then the rail's pages", () => {
    const g = openingGroups(pages, ["/meic/costs", "/gone/tab", "/live/today"], "/live/today");
    expect(names([g[0]!])).toEqual(["MEIC › costs"]);
    expect(g[1]!.entries.every((e) => e.to.split("/").length === 2)).toBe(true);
  });
});

describe("the keys", () => {
  const press = (key: string, over: object = {}) =>
    reduceKey({ pendingG: null }, { key, now: 0, editable: false, modified: false, slides: ["a", "b"], slide: "a", ...over }).action;

  it("Ctrl+K opens the search, from a text field too, but not over an open box", () => {
    const ctrl = { modified: true, command: true };
    expect(press("k", ctrl)).toEqual({ kind: "open", box: "search" });
    expect(press("k", { ...ctrl, editable: true })).toEqual({ kind: "open", box: "search" });
    expect(press("k", { ...ctrl, layerOpen: true })).toBeNull();
    expect(press("k", { modified: true })).toBeNull();
  });

  it("? opens the list, but not while typing", () => {
    expect(press("?")).toEqual({ kind: "open", box: "shortcuts" });
    expect(press("?", { editable: true })).toBeNull();
  });

  it("guard: every listed key does what the list says", () => {
    const f = features();
    const label = new Map(pageEntries(f, null).map((e) => [e.to, e.name]));
    const [suite, modules, anywhere] = shortcutGroups(f);
    for (const r of [...suite!.rows, ...modules!.rows]) {
      const state =
        r.keys.length === 2
          ? reduceKey(
              { pendingG: null },
              { key: r.keys[0]!, now: 0, editable: false, modified: false, slides: [], slide: null, features: f },
            ).state
          : { pendingG: null };
      const { action } = reduceKey(state, {
        key: r.keys.at(-1)!,
        now: 1,
        editable: false,
        modified: false,
        slides: [],
        slide: null,
        features: f,
      });
      expect(action, r.label).toMatchObject({ kind: "navigate" });
      expect(label.get((action as { to: string }).to), r.label).toBe(r.label);
    }
    expect(anywhere!.rows.map((r) => r.keys.join("+"))).toEqual(["Ctrl+K", "?", "j", "k", "Esc"]);
  });

  it("draws the list as a labelled dialog", () => {
    const html = renderToString(
      <QueryClientProvider client={new QueryClient()}>
        <ShortcutList onClose={() => undefined} />
      </QueryClientProvider>,
    );
    expect(html).toContain('aria-labelledby="shortcuts-title"');
    expect(html).toContain('<kbd class="key">g</kbd>');
  });
});
