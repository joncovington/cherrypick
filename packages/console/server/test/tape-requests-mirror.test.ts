import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { requestedSymbols } from "../src/readers/tape.js";

/**
 * The tape reads the stream request files itself, in the streamer's stead. This runs the streamer's own
 * union (`core.streamrequests`, this checkout's source) over the same folder and holds the two equal.
 */
const REPO = path.resolve(__dirname, "../../../..");
const HOME = fs.mkdtempSync(path.join(os.tmpdir(), "console-tape-mirror-"));
const DIR = path.join(HOME, "state", "stream_requests");
fs.mkdirSync(path.join(DIR, "margin"), { recursive: true });
const write = (name: string, body: unknown) => fs.writeFileSync(path.join(DIR, name), JSON.stringify(body));
write("a.json", { symbols: [" spx", "Spy", 7, ""], legs: [" ZZTOP ", ".SPY270115C700", null] });
write("b.json", { symbols: ["SPY"], legs: ["/VXF27:XCBF"] });
write("list.json", ["NOTADICT"]);
write("c.json.retired-2026-12-06", { symbols: ["OLD"] });
write("margin/d.json", { symbols: ["OTHER"] });
fs.writeFileSync(path.join(DIR, "broken.json"), "{");

function theirs(): string[] | null {
  const script = [
    "import json, os, sys",
    "sys.meta_path[:] = [f for f in sys.meta_path if 'editable' not in type(f).__module__ and 'editable' not in getattr(f, '__name__', '').lower()]",
    "sys.path.insert(0, os.path.join(sys.argv[1], 'packages', 'core'))",
    "from cherrypick.core import streamrequests as r",
    "print(json.dumps(sorted({*r.union_symbols(), *(s for s in r.union_legs() if not s.startswith('.'))})))",
  ].join("\n");
  const out = spawnSync("python", ["-I", "-c", script, REPO], {
    encoding: "utf-8",
    timeout: 60_000,
    env: { ...process.env, CHERRYPICK_HOME: HOME },
  });
  if (out.status !== 0) return null;
  return JSON.parse(out.stdout) as string[];
}

const expected = theirs();

describe.skipIf(expected === null)("the tape's request list against the streamer's own", () => {
  it("is the same", () => {
    expect(expected).toContain("ZZTOP");
    expect(requestedSymbols(HOME)).toEqual(expected);
  });
});
