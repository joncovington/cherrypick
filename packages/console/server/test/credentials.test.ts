import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getScope, loadCredentials, resetCredentialCache } from "../src/auth/credentials.js";
import { RETRY_DELAYS_MS, startLogin } from "../src/auth/login.js";
import type { ProbeResult } from "../src/auth/probe.js";
import { readSuiteLogin, type LoginRead } from "../src/auth/suiteBridge.js";

const LOGIN = { clientSecret: "cs", refreshToken: "rt" };
const FOUND: LoginRead = { kind: "found", credentials: LOGIN };
const FAILED: LoginRead = { kind: "failed", reason: "timed out" };

function setup(...reads: LoginRead[]) {
  const read = vi.fn<() => Promise<LoginRead>>();
  for (const r of reads.slice(0, -1)) read.mockResolvedValueOnce(r);
  read.mockResolvedValue(reads.at(-1)!);
  return {
    read,
    probe: vi.fn(async (): Promise<ProbeResult> => ({ ok: true, scope: "trade" })),
    onReady: vi.fn(),
    log: { info: vi.fn(), warn: vi.fn() },
  };
}

beforeEach(() => {
  resetCredentialCache();
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
});

describe("the console's login at startup", () => {
  it("is read once when the read works", async () => {
    const deps = setup(FOUND);
    await startLogin(deps);
    expect(loadCredentials()).toEqual(LOGIN);
    expect(getScope().scope).toBe("trade");
    expect(deps.read).toHaveBeenCalledTimes(1);
    expect(deps.onReady).toHaveBeenCalledTimes(1);
  });

  it("is asked for again after a failed read, and warns once", async () => {
    const deps = setup(FAILED, FAILED, FOUND);
    const done = startLogin(deps);
    await vi.advanceTimersByTimeAsync(0);
    expect(loadCredentials()).toBeUndefined();
    expect(deps.onReady).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(RETRY_DELAYS_MS[0] + RETRY_DELAYS_MS[1]);
    await done;
    expect(loadCredentials()).toEqual(LOGIN);
    expect(deps.onReady).toHaveBeenCalledTimes(1);
    expect(deps.log.warn).toHaveBeenCalledTimes(1);
  });

  it("keeps asking at the longest wait", async () => {
    const deps = setup(FAILED);
    void startLogin(deps);
    await vi.advanceTimersByTimeAsync(RETRY_DELAYS_MS.reduce((a, b) => a + b, 0));
    const before = deps.read.mock.calls.length;
    await vi.advanceTimersByTimeAsync(RETRY_DELAYS_MS.at(-1)!);
    expect(deps.read).toHaveBeenCalledTimes(before + 1);
  });

  it("is not asked for again when the store holds none", async () => {
    const deps = setup({ kind: "absent" });
    await startLogin(deps);
    await vi.advanceTimersByTimeAsync(600_000);
    expect(loadCredentials()).toBeNull();
    expect(deps.read).toHaveBeenCalledTimes(1);
    expect(deps.onReady).not.toHaveBeenCalled();
  });

  it("is handed over only once the scope is known, and still when the probe hangs", async () => {
    const deps = setup(FOUND);
    deps.probe.mockReturnValue(new Promise<ProbeResult>(() => undefined));
    const done = startLogin(deps);
    await vi.advanceTimersByTimeAsync(1_000);
    expect(loadCredentials()).toBeUndefined();
    await vi.advanceTimersByTimeAsync(30_000);
    await done;
    expect(loadCredentials()).toEqual(LOGIN);
    expect(getScope().scope).toBeNull();
  });
});

describe("one read of the store", () => {
  // Node stands in for Python: what is under test is how the child's end is read.
  const node = (code: string, timeoutMs?: number): Promise<LoginRead> => {
    vi.useRealTimers();
    vi.stubEnv("CHERRYPICK_PYTHON", process.execPath);
    return readSuiteLogin(["-e", code], timeoutMs);
  };

  it("finds the login", async () => {
    expect(await node(`console.log('{"cs":"cs","rt":"rt"}')`)).toEqual(FOUND);
  });

  it("says absent when a value is missing", async () => {
    expect(await node(`console.log('{"cs":"cs","rt":null}')`)).toEqual({ kind: "absent" });
  });

  it("says failed, not absent, when it runs out of time", async () => {
    const got = await node("setTimeout(() => undefined, 20000)", 300);
    expect(got).toMatchObject({ kind: "failed", reason: expect.stringContaining("timed out") as string });
  });

  it("says failed when the store errors, without the child's output", async () => {
    const got = await node("console.log('a-secret'); process.exit(1)");
    expect(got.kind).toBe("failed");
    expect(JSON.stringify(got)).not.toContain("a-secret");
  });
});
