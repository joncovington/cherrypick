/**
 * The scale guard: a font size, a font weight, a corner radius or a gap in styles.css is a step of
 * the shared scale (the second `:root` block), never a number of its own. Without it each page adds
 * a size a half pixel from its neighbour's, which is how the sheet once held 68 font sizes.
 *
 * What may stand beside the steps: a size relative to the text it sits in (`em`), a round (50%) or
 * square (0) corner, and the regular weights 400 and 500. Print rules are left out: a printed table
 * is sized to the sheet of paper.
 */
import { describe, expect, it } from "vitest";
import { css } from "./cssBlock";

/** The sheet with its comments and its `@media print` blocks blanked out. */
export function screenRules(sheet: string): string {
  let out = sheet.replace(/\/\*[\s\S]*?\*\//g, "");
  for (let at = out.indexOf("@media print"); at !== -1; at = out.indexOf("@media print")) {
    let depth = 0;
    let end = out.indexOf("{", at);
    for (; end < out.length; end++) {
      if (out[end] === "{") depth++;
      if (out[end] === "}" && --depth === 0) break;
    }
    out = out.slice(0, at) + out.slice(end + 1);
  }
  return out;
}

const RULES: { property: RegExp; allowed: RegExp }[] = [
  { property: /(?<![\w-])font-size:\s*([^;}]+)/g, allowed: /^(var\(--fs-\d+\)|[\d.]+em|inherit)$/ },
  { property: /(?<![\w-])font-weight:\s*([^;}]+)/g, allowed: /^(var\(--fw-strong\)|400|500|normal|inherit)$/ },
  { property: /(?<![\w-])border-radius:\s*([^;}]+)/g, allowed: /^((var\(--r-[a-z]+\)|0|50%|inherit)( |$))+$/ },
  { property: /(?<![\w-])(?:row-|column-)?gap:\s*([^;}]+)/g, allowed: /^((var\(--sp-\d+\)|0|[\d.]+em)( |$))+$/ },
  // `inherit` cannot be the family in a shorthand: the browser drops the whole line.
  {
    property: /(?<![\w-])font:\s*([^;}]+)/g,
    allowed: /^(inherit|((var\(--fw-strong\)|400|500) )?var\(--fs-\d+\)(\/[\d.]+)? var\(--(text|num)-face\))$/,
  },
];

export function strays(sheet: string): string[] {
  const rules = screenRules(sheet);
  return RULES.flatMap(({ property, allowed }) =>
    [...rules.matchAll(property)].filter((m) => !allowed.test(m[1]!.trim())).map((m) => m[0].trim()),
  );
}

describe("the shared scales", () => {
  it("has no font size, weight, radius or gap outside them", () => {
    expect([...new Set(strays(css))]).toEqual([]);
  });

  it("catches a stray of each kind, and leaves print and comments alone", () => {
    const sheet = `.a { font-size: 12.5px; font-weight: 700; border-radius: 9px; gap: 0.45rem; font: 600 10px/1 inherit; }
      /* font-size: 3px */ @media print { .b { font-size: 7px; } }`;
    expect(strays(sheet)).toHaveLength(5);
  });

  it("declares every step it uses", () => {
    const used = new Set([...css.matchAll(/var\((--(?:fs|fw|r|sp)-[a-z0-9]+)/g)].map((m) => m[1]!));
    expect(used.size).toBeGreaterThan(0);
    for (const name of used) expect([name, new RegExp(`^\\s*${name}:`, "m").test(css)]).toEqual([name, true]);
  });
});
