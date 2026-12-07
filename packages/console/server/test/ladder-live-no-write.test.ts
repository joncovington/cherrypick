import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";

/**
 * The ladder's live view reads and never acts. Arming is `/live-ladder-start` (a human's YES in a
 * terminal), so nothing the console serves for the live ladder may arm, disarm, halt, place or change
 * anything: the one process it spawns is `live_loop --status`, the one store it opens is read only, the
 * routes are GETs, and the pages have no control. `dry-run-only.test.ts` holds the SDK order calls out of
 * the whole package; this holds the ladder's live surface to its own narrower line.
 */

const SERVER = path.resolve(__dirname, "..");
const SRC = path.join(SERVER, "src");
const WEB = path.resolve(SERVER, "..", "web", "src");

const read = (p: string) => fs.readFileSync(p, "utf-8");
const READER = read(path.join(SRC, "readers", "ladderLive.ts"));
const BRIDGE = read(path.join(SRC, "services", "ladderLiveBridge.ts"));
const PAGE = read(path.join(WEB, "pages", "Ladder", "LadderLive.tsx"));
// The live today tab's day view (shared with paper's): its stepper is two links plus a page-local calendar
// toggle that sends nothing (the one control the day view is allowed; see the check below).
const DAY_PAGE = read(path.join(WEB, "pages", "Ladder", "LadderDay.tsx"));
const HISTORY_PAGE = read(path.join(WEB, "pages", "Ladder", "LadderLiveHistory.tsx"));
const LIGHTBOX = read(path.join(WEB, "lightbox", "manifests", "LadderLightbox.tsx"));
const ROUTES = read(path.join(SRC, "routes", "modules.ts"));

function allTs(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    return e.isDirectory() ? allTs(p) : e.name.endsWith(".ts") || e.name.endsWith(".tsx") ? [p] : [];
  });
}

/** Source with its comments blanked, so a sentence that names a verb is not mistaken for code that runs it. */
function code(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
}

describe("the ladder's live surface has no write path", () => {
  it("spawns live_loop with --status and with nothing else", () => {
    const argvs = [...code(BRIDGE).matchAll(/spawnModuleCliAsync\(\s*\[([^\]]*)\]/g)].map((m) => m[1]!.replace(/\s+/g, " ").trim());
    expect(argvs).toEqual(['"-m", "cherrypick.ladder.live_loop", "--status"']);
    for (const verb of ["--arm", "--disarm", "--install-task", "--uninstall-task", "--once", "--confirm", "--halt"]) {
      expect(code(BRIDGE).includes(verb), `the bridge names ${verb}`).toBe(false);
    }
  });

  it("is the only place, bar the arm switches' bridge, that runs the ladder's live loop", () => {
    const offenders = allTs(SRC)
      .filter((f) => code(read(f)).includes("ladder.live_loop"))
      .map((f) => path.relative(SRC, f).replace(/\\/g, "/"));
    // The Live page's arm switches (`services/liveArmingBridge.ts`) run it too, for its status and its two arming
    // verbs; `live-arming-surface.test.ts` holds that file to its own line.
    expect(offenders).toEqual(["services/ladderLiveBridge.ts", "services/liveArmingBridge.ts"]);
  });

  it("opens the live ledger read only and issues no statement that changes it", () => {
    expect(READER).toContain("readOnlyDb(");
    for (const bad of [
      /\bINSERT\b/i,
      /\bUPDATE\s+\w+\s+SET\b/i,
      /\bDELETE\s+FROM\b/i,
      /\bDROP\b/i,
      /\bALTER\b/i,
      /\.exec\(/,
      /writeFile/,
      /unlink/,
      /new Database\(/,
      /readonly:\s*false/,
    ]) {
      expect(bad.test(code(READER)), `the reader matches ${String(bad)}`).toBe(false);
    }
    expect(/writeFile|appendFile|unlink|rename|spawn|execFile/.test(code(READER))).toBe(false);
  });

  it("serves every live-ladder route as a GET", () => {
    const lines = ROUTES.split("\n").filter((l) => l.includes("/api/ladder/live"));
    expect(lines.length).toBeGreaterThanOrEqual(2);
    for (const l of lines.filter((x) => /app\.(get|post|put|patch|delete)\(/.test(x))) {
      expect(l, l).toMatch(/app\.get\(/);
    }
  });

  it("gives the live pages no control: no button, form, input, fetch, mutation or handler", () => {
    // The day view's one control: the stepper's date button, which opens the session calendar and sends
    // nothing, and the calendar's own close button in the same popover. Both are matched whole, attribute
    // for attribute, so any other button or handler (or a change to these) still trips the checks below.
    const day = code(DAY_PAGE)
      .replace(
        /<button\s+type="button"\s+ref=\{trigger\}\s+className="ld-step-day ld-step-pick"\s+aria-expanded=\{open\}\s+aria-haspopup="dialog"\s+aria-label="Pick a session"\s+onClick=\{\(\) => setOpen\(\(o\) => !o\)\}\s*>/,
        "",
      )
      .replace(/<button\s+type="button"\s+className="btn btn-quiet ld-cal-close"\s+aria-label="Close"\s+onClick=\{close\}\s*>/, "");
    for (const bad of [
      /<button/i,
      /<form/i,
      /<input/i,
      /<select/i,
      /<textarea/i,
      /\bfetch\(/,
      /useMutation/,
      /postJson|putJson|deleteJson|sendJson/,
      /\bonClick\b/,
      /\bonSubmit\b/,
      /\bonChange\b/,
      /method:\s*["'](POST|PUT|PATCH|DELETE)/i,
    ]) {
      expect(bad.test(code(PAGE)), `the live page matches ${String(bad)}`).toBe(false);
      expect(bad.test(day), `the day view matches ${String(bad)}`).toBe(false);
    }
  });

  it("holds the live history to the same line, with the row's expand toggle as its one handler", () => {
    // The sold-lot table opens a row into the lot's trade card: a page-local toggle that sends nothing.
    const src = code(HISTORY_PAGE).replace(/onClick:\s*\(\)\s*=>\s*setOpen\(open === r\.positionId \? null : r\.positionId\)/, "");
    for (const bad of [
      /<button/i,
      /<form/i,
      /<input/i,
      /<select/i,
      /<textarea/i,
      /\bfetch\(/,
      /useMutation/,
      /postJson|putJson|deleteJson|sendJson/,
      /\bonClick\b/,
      /\bonSubmit\b/,
      /\bonChange\b/,
      /method:\s*["'](POST|PUT|PATCH|DELETE)/i,
    ]) {
      expect(bad.test(src), `the live history matches ${String(bad)}`).toBe(false);
    }
  });

  it("adds nothing to the frame but the mode selector: no fetch, mutation or write call", () => {
    for (const bad of [
      /\bfetch\(/,
      /useMutation/,
      /postJson|putJson|deleteJson|sendJson/,
      /method:\s*["'](POST|PUT|PATCH|DELETE)/i,
      /<form/i,
      /<input/i,
      /<textarea/i,
      /<button/i,
    ]) {
      expect(bad.test(code(LIGHTBOX)), `the ladder frame matches ${String(bad)}`).toBe(false);
    }
    expect(LIGHTBOX).toContain("<ModeToggle");
  });

  it("says where arming is done and never offers it", () => {
    expect(PAGE).toContain("Arm it for today from the Live page. Nothing here arms.");
    for (const bad of [/\barm(ing)?\s*=/, /setHalt|clearHalt|RESUME LIVE/, /enable_live_trading/]) {
      expect(bad.test(code(PAGE)), String(bad)).toBe(false);
    }
  });
});
