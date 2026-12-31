import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import { statusArgv } from "../src/services/ladderLiveBridge.js";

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
// The today tab's session stepper: two links plus a page-local calendar toggle that sends nothing (the one
// control it is allowed; see the check below).
const DAY_PAGE = read(path.join(WEB, "pages", "Ladder", "LadderDay.tsx"));
// The today tab, live and paper, and the parts it draws with.
const TODAY_PAGE = read(path.join(WEB, "pages", "Ladder", "LadderToday.tsx"));
const TODAY_PARTS = read(path.join(WEB, "pages", "Ladder", "LadderParts.tsx"));
// The open lots tab, live and paper, and the header every redrawn tab shares.
const LOTS_PAGE = read(path.join(WEB, "pages", "Ladder", "LadderLots.tsx"));
const HEAD_PARTS = read(path.join(WEB, "pages", "Ladder", "LadderHead.tsx"));
// The history tab, live and paper.
const HISTORY_PAGE = read(path.join(WEB, "pages", "Ladder", "LadderSold.tsx"));
// The arms tab, live and paper.
const ARMS_PAGE = read(path.join(WEB, "pages", "Ladder", "LadderArmsTab.tsx"));
// The decisions tab, live and paper.
const DECISIONS_PAGE = read(path.join(WEB, "pages", "Ladder", "LadderDecisionsTab.tsx"));
// The performance tab, live and paper.
const PERFORMANCE_PAGE = read(path.join(WEB, "pages", "Ladder", "LadderPerformanceTab.tsx"));
// The costs tab, live and paper.
const COSTS_PAGE = read(path.join(WEB, "pages", "Ladder", "LadderCostsTab.tsx"));
// The changes tab, live and paper.
const CHANGES_PAGE = read(path.join(WEB, "pages", "Ladder", "LadderChangesTab.tsx"));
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
    const spawned = [...code(BRIDGE).matchAll(/spawnModuleCliAsync\(([^,]*),/g)].map((m) => m[1]!.trim());
    expect(spawned).toEqual(["statusArgv(login)"]);
    expect(statusArgv(null)).toEqual(["-m", "cherrypick.ladder.live_loop", "--status"]);
    expect(statusArgv("margin")).toEqual(["-m", "cherrypick.ladder.live_loop", "--status", "--login", "margin"]);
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
    const text = code(ROUTES);
    const named = [...text.matchAll(/["'`]\/api\/ladder\/live[^"'`]*["'`]/g)];
    expect(named.length).toBeGreaterThanOrEqual(10);
    // Each is the first word of an `app.get(`, so none can hide behind a name or another verb.
    for (const m of named) expect(text.slice(0, m.index), m[0]).toMatch(/app\.get(<[^>]*>+)?\(\s*$/);
    // And each asks which account through the one check that refuses a login the config does not name.
    expect([...text.matchAll(/["'`]\/api\/ladder\/live[^"'`]*["'`],\s*ofAccount\(/g)]).toHaveLength(named.length);
  });

  it("gives the live pages no control: no button, form, input, fetch, mutation or handler", () => {
    // The stepper's one control: its date button, which opens the session calendar and sends
    // nothing, and the calendar's own close button in the same popover. Both are matched whole, attribute
    // for attribute, so any other button or handler (or a change to these) still trips the checks below.
    const day = code(DAY_PAGE)
      .replace(
        /<button\s+type="button"\s+ref=\{trigger\}\s+className="ld-step-day"\s+aria-expanded=\{open\}\s+aria-haspopup="dialog"\s+aria-label="Pick a session"\s+onClick=\{\(\) => setOpen\(\(o\) => !o\)\}\s*>/,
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

  it("holds the redrawn tabs to the same line, bar the buttons and the switch that only change what is shown", () => {
    // Pick a paper arm to read, open and close the orders dialog, unfold the checks, switch paper or live. Each
    // is matched whole, so another button or handler (or a change to these) trips the checks below.
    const PICK_ARM = /<button type="button" aria-pressed=\{a\.arm === shown\} onClick=\{\(\) => onArm\(a\.arm\)\}>/;
    const TOGGLE = /<ModeToggle mode=\{mode\} onChange=\{onMode\} underlined \/>/;
    const pages: Array<[string, string, RegExp[]]> = [
      [
        "the today tab",
        TODAY_PAGE,
        [
          PICK_ARM,
          /<button type="button" className="help-x" aria-label="Close" onClick=\{onClose\}>/,
          /<button type="button" className="pf-more" aria-haspopup="dialog" onClick=\{\(\) => setOrders\(true\)\}>/,
          /<button type="button" className="pf-more" aria-expanded=\{all\} onClick=\{\(\) => setAll\(\(v\) => !v\)\}>/,
        ],
      ],
      ["its parts", TODAY_PARTS, []],
      ["the open lots tab", LOTS_PAGE, [PICK_ARM]],
      [
        "the history tab",
        HISTORY_PAGE,
        [
          PICK_ARM,
          /<button type="button" aria-pressed=\{shown === null\} onClick=\{onAll\}>/,
          /<DateRangePicker from=\{from\} to=\{to\} today=\{t\.date\} onChange=\{setRange\} \/>/,
          // The fund filter, which only rewrites the page's own address.
          /<select\s+className=\{[^}]*\{[^}]*\}`\}\s+aria-label="fund"\s+value=\{t\.fund \?\? ""\}\s+onChange=\{\(e\) => onFund\(e\.target\.value === "" \? null : e\.target\.value\)\}\s*>/,
          /<button type="button" aria-expanded=\{open\} aria-controls=\{open \? id : undefined\} onClick=\{onToggle\}>/,
          /<button key=\{a\.arm\} type="button" className="link-button" onClick=\{\(\) => onArm\(a\.arm\)\}>/,
        ],
      ],
      ["the arms tab", ARMS_PAGE, []],
      [
        "the decisions tab",
        DECISIONS_PAGE,
        [
          PICK_ARM,
          /<button type="button" className="help-x" aria-label="Close" onClick=\{onClose\}>/,
          /<button type="button" className="pf-more" aria-haspopup="dialog" onClick=\{onOpen\}>/,
          /<button type="button" className=\{`chip chip-\$\{tone\} lc-chip`\} aria-haspopup="dialog" onClick=\{onOpen\}>/,
        ],
      ],
      [
        "the performance tab",
        PERFORMANCE_PAGE,
        [
          /<button type="button" aria-pressed=\{on\} onClick=\{\(\) => onArm\(a\.arm\)\}>/,
          // The first day counted, which only changes what is read.
          /<select\s+className=\{[^}]*\}`\}\s+aria-label="count from"\s+value=\{w\.since\}\s+onChange=\{\(e\) => onSince\(e\.target\.value === w\.starts\[0\]!\.date \? null : e\.target\.value\)\}\s*>/,
        ],
      ],
      // It opens the decisions tab's own dialogs and has no control of its own.
      ["the costs tab", COSTS_PAGE, []],
      // Pick the change to read.
      ["the changes tab", CHANGES_PAGE, [/<button type="button" className="ldc-row" aria-pressed=\{on\} onClick=\{onPick\}>/]],
      [
        "the shared header",
        HEAD_PARTS,
        [
          TOGGLE,
          // Which account to read, and the way back to the main one: both only rewrite the page's own address.
          /<button\s+key=\{a\}\s+type="button"\s+className=\{a === current \? "mode-btn active" : "mode-btn"\}\s+aria-pressed=\{a === current\}\s+title=\{[^}]*\$\{a\} login`\}\s+onClick=\{\(\) => pick\(a\)\}\s*>/,
          /<button type="button" className="lt-link ly-back" onClick=\{toMain\}>/,
        ],
      ],
    ];
    for (const [name, page, allowed] of pages) {
      let text = code(page);
      for (const a of allowed) {
        expect(a.test(text), `${name} no longer has ${String(a)}`).toBe(true);
        text = text.replace(a, "");
      }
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
      ])
        expect(bad.test(text), `${name} matches ${String(bad)}`).toBe(false);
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
    expect(TODAY_PAGE).toContain("Nothing on this page arms or disarms.");
    expect(ARMS_PAGE).toContain("Nothing on this page arms or disarms.");
    expect(TODAY_PAGE).toContain('to="/live"');
    // There `arm={...}` names the paper arm a card reads, and `arm ===` compares one.
    const today = code(TODAY_PAGE).replace(/\barm(=\{| ===)/g, "");
    for (const bad of [/\barm(ing)?\s*=/, /setHalt|clearHalt|RESUME LIVE/, /enable_live_trading/]) {
      expect(bad.test(code(PAGE)), String(bad)).toBe(false);
      expect(bad.test(today), String(bad)).toBe(false);
      expect(bad.test(code(LOTS_PAGE).replace(/\barm(=\{| ===)/g, "")), String(bad)).toBe(false);
      expect(bad.test(code(HISTORY_PAGE).replace(/\barm(=\{| ===)/g, "")), String(bad)).toBe(false);
      expect(bad.test(code(ARMS_PAGE).replace(/\barm(=\{| ===)/g, "")), String(bad)).toBe(false);
      expect(bad.test(code(DECISIONS_PAGE).replace(/\barm(=\{| ===)/g, "")), String(bad)).toBe(false);
      expect(bad.test(code(HEAD_PARTS)), String(bad)).toBe(false);
    }
  });
});
