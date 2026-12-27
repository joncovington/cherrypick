import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { oncePerSet, readCheckout } from "../src/readers/systemEnv.js";

/**
 * The environment tab's git reads. The branch, its upstream, the counts and the changed files come from one
 * `git status`; each is held here to the plain command that names it, on real checkouts.
 */

let tmp: string;
let work: string;
const git = (cwd: string, ...args: string[]): string =>
  execFileSync("git", ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", ...args], {
    cwd,
    encoding: "utf-8",
    stdio: ["ignore", "pipe", "ignore"],
  }).trim();
const commit = (cwd: string, file: string, subject: string) => {
  fs.writeFileSync(path.join(cwd, file), subject);
  git(cwd, "add", "-A");
  git(cwd, "commit", "-q", "-m", subject);
};

beforeAll(() => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "console-envgit-"));
  const origin = path.join(tmp, "origin");
  work = path.join(tmp, "work");
  fs.mkdirSync(origin);
  git(origin, "init", "-q", "-b", "main");
  commit(origin, "a.txt", "first");
  git(tmp, "clone", "-q", origin, work);
  commit(origin, "b.txt", "theirs");
  commit(origin, "c.txt", "theirs too");
  git(work, "fetch", "-q");
  commit(work, "d.txt", "ours\twith a tab");
}, 60_000);

afterAll(() => fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 5 }));

describe("what the checkout holds", () => {
  it("reads the branch, the counts each way, the last commit and every changed file", async () => {
    git(work, "mv", "a.txt", "renamed.txt");
    fs.writeFileSync(path.join(work, "d.txt"), "edited");
    fs.writeFileSync(path.join(work, "new.txt"), "untracked");
    const out = await readCheckout(work);
    expect(out).toMatchObject({
      error: null,
      branch: "main",
      upstream: "origin/main",
      ahead: 1,
      behind: 2,
      headSubject: "ours\twith a tab",
    });
    expect(out.dirtyFiles).toBe(3);
    expect(out.dirtyFiles).toBe(git(work, "status", "--porcelain").split("\n").length);
    expect(out.head).toBe(git(work, "rev-parse", "HEAD").slice(0, 8));
    expect(out.headAt).toBe(git(work, "log", "-1", "--format=%cI"));
    expect(out.lastFetchAt).not.toBeNull();
    git(work, "reset", "-q", "--hard");
    fs.rmSync(path.join(work, "new.txt"));
    expect((await readCheckout(work)).dirtyFiles).toBe(0);
  });

  it("counts against nothing with no upstream, or one whose branch is gone, and names a detached head as git does", async () => {
    git(work, "checkout", "-q", "-b", "local");
    expect(await readCheckout(work)).toMatchObject({ branch: "local", upstream: null, ahead: null, behind: null, error: null });
    git(work, "config", "branch.local.remote", "origin");
    git(work, "config", "branch.local.merge", "refs/heads/gone");
    expect(await readCheckout(work)).toMatchObject({ branch: "local", upstream: null, ahead: null, behind: null });
    git(work, "checkout", "-q", "--detach");
    expect((await readCheckout(work)).branch).toBe(git(work, "rev-parse", "--abbrev-ref", "HEAD"));
  });

  it("says git failed where there is no checkout", async () => {
    const out = await readCheckout(path.join(tmp, "nowhere"));
    expect(out.error).not.toBeNull();
    expect(out.branch).toBeNull();
  });
});

describe("the package sets the running processes load", () => {
  it("reads each distinct set once, all at the same time, and answers in the order asked", async () => {
    const asked: string[] = [];
    let release = (): void => undefined;
    const held = new Promise<void>((r) => (release = r));
    const out = oncePerSet([["a", "core"], ["b"], ["a", "core"]], async (p) => {
      asked.push(p.join("+"));
      await held;
      return p.length;
    });
    expect(asked).toEqual(["a+core", "b"]);
    release();
    expect(await out).toEqual([2, 1, 2]);
  });
});
