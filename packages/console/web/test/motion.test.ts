/**
 * The shared motion and the one focus ring. Each effect is written once in styles.css: a page that adds
 * its own ring, or a flash whose length differs from the gate that spaces flashes out, fails here.
 */
import { describe, expect, it } from "vitest";
import { FLASH_MS } from "../src/lib/useTickFlash";
import { block, css } from "./cssBlock";
import { screenRules } from "./scales.test";

/** The selectors that may set an outline for the keyboard: the shared ring, and a trade row, which
 *  draws its caret's ring round the whole row. */
const RING_RULES = [/^:focus-visible$/, /^:is\([^{]*\):focus-visible$/, /^\.tr-caret:focus-visible$/, /^\.tr-row:has\(/];

export function ownRings(sheet: string): string[] {
  return [...screenRules(sheet).matchAll(/([^{}]*:focus-visible[^{}]*)\{([^{}]*)\}/g)]
    .filter((m) => /outline/.test(m[2]!))
    .map((m) => m[1]!.trim())
    .filter((sel) => !RING_RULES.some((r) => r.test(sel)));
}

describe("the shared focus ring", () => {
  it("is the only one", () => {
    expect(ownRings(css)).toEqual([]);
  });

  it("catches a control that draws or removes its own", () => {
    expect(ownRings(".a:focus-visible { outline: none; } .b:focus-visible { color: red; }")).toEqual([".a:focus-visible"]);
  });

  it("appears at once: it has no transition", () => {
    expect(block(/^:focus-visible(?= \{)/m)).not.toMatch(/transition/);
  });
});

describe("the shared motion", () => {
  it("flashes for as long as the gate between two flashes", () => {
    expect(/--t-flash:\s*(\d+)ms/.exec(css)?.[1]).toBe(String(FLASH_MS));
  });

  it("turns the beam with a transform alone, so it costs no style pass a frame", () => {
    expect(
      block(/@keyframes beam-turn/)
        .replace(/\s+/g, " ")
        .trim(),
    ).toBe("to { rotate: 1turn; }");
    expect(block(/^\.beam(?= \{)/m)).not.toMatch(/offset-path/);
  });

  it("pulses a pair of dots in turn, by transform and opacity alone", () => {
    const moved = [...block(/@keyframes pulse-out/).matchAll(/([a-z-]+):/g)].map((m) => m[1]);
    expect([...new Set(moved)].sort()).toEqual(["opacity", "transform"]);
    expect(block(/^\.pulse-dot\.is-second::before(?= \{)/m)).toContain("calc(var(--t-pulse) * 0.5)");
  });

  it("stops for a reader who asked for less", () => {
    const reduced = css.split("@media (prefers-reduced-motion: reduce)").slice(1).join("");
    for (const sel of [".beam {", ".pulse-dot::before,", ".study-tab-line {", ".study-tile,", ".flash-up,"]) expect(reduced).toContain(sel);
    // Equal weight, so the later rule wins: the underline's stop has to come after its slide.
    expect(css.lastIndexOf(".study-tab-line {")).toBeGreaterThan(css.indexOf("transition: transform var(--t-slide)"));
  });
});
