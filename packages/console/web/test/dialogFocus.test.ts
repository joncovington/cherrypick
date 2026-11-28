import { describe, it, expect } from "vitest";
import { nextFocus } from "../src/lib/dialogFocus";

describe("Tab inside a modal dialog", () => {
  it("wraps from the last control to the first", () => {
    expect(nextFocus(3, 2, false)).toBe(0);
  });

  it("wraps from the first control to the last on Shift+Tab", () => {
    expect(nextFocus(3, 0, true)).toBe(2);
  });

  it("leaves an ordinary step between two controls to the browser", () => {
    expect(nextFocus(3, 0, false)).toBeNull();
    expect(nextFocus(3, 1, false)).toBeNull();
    expect(nextFocus(3, 2, true)).toBeNull();
  });

  it("enters at the first control from the box itself, or the last on Shift+Tab", () => {
    expect(nextFocus(3, -1, false)).toBe(0);
    expect(nextFocus(3, -1, true)).toBe(2);
  });

  it("keeps focus on the box when it has no control", () => {
    expect(nextFocus(0, -1, false)).toBe("box");
    expect(nextFocus(0, -1, true)).toBe("box");
  });

  it("a box with one control keeps Tab on it", () => {
    expect(nextFocus(1, 0, false)).toBe(0);
    expect(nextFocus(1, 0, true)).toBe(0);
  });
});
