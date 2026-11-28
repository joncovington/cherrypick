import { describe, it, expect } from "vitest";
import { LayerStack } from "../src/lib/layerStack";

describe("what is open over the page", () => {
  it("nothing open: no one answers", () => {
    const s = new LayerStack<string>();
    expect(s.top()).toBeUndefined();
    expect(s.topModal()).toBeUndefined();
  });

  it("a ? opened inside the lightbox takes Esc and Tab alone", () => {
    const s = new LayerStack<string>();
    s.push("lightbox", true);
    s.push("help", true);
    expect(s.top()).toBe("help");
    expect(s.topModal()).toBe("help");
    s.remove("help");
    expect(s.top()).toBe("lightbox");
    expect(s.topModal()).toBe("lightbox");
  });

  it("a columns menu inside the filter panel takes Esc, and the panel keeps Tab", () => {
    const s = new LayerStack<string>();
    s.push("filter", true);
    s.push("columns", false);
    expect(s.top()).toBe("columns");
    expect(s.topModal()).toBe("filter");
    s.remove("columns");
    expect(s.top()).toBe("filter");
  });

  it("a popover on the page alone traps nothing", () => {
    const s = new LayerStack<string>();
    s.push("dates", false);
    expect(s.top()).toBe("dates");
    expect(s.topModal()).toBeUndefined();
  });

  it("a layer closing out of order leaves the rest in place", () => {
    const s = new LayerStack<string>();
    s.push("a", true);
    s.push("b", false);
    s.push("c", true);
    s.remove("b");
    expect(s.top()).toBe("c");
    s.remove("c");
    expect(s.top()).toBe("a");
    s.remove("missing");
    expect(s.top()).toBe("a");
  });
});
