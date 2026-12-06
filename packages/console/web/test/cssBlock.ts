import { expect } from "vitest";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

/** The web app's stylesheet, line endings normalized, for a test that pins the CSS a browser
 *  measurement was taken against. */
export const css = fs
  .readFileSync(path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "src", "styles.css"), "utf8")
  .replace(/\r\n/g, "\n");

/** The web app's source folder, for a test that reads a source file beside the stylesheet. */
export const SRC = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "src");

/** The body of the first rule block in the stylesheet whose header matches `header`, braces balanced. */
export function block(header: RegExp): string {
  const m = header.exec(css);
  expect(m, `no ${header} in styles.css`).not.toBeNull();
  const open = css.indexOf("{", m!.index);
  let depth = 0;
  for (let i = open; i < css.length; i++) {
    if (css[i] === "{") depth++;
    if (css[i] === "}" && --depth === 0) return css.slice(open + 1, i);
  }
  throw new Error(`unbalanced ${header}`);
}
