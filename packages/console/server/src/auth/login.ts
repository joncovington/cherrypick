import { setCredentials, setScope, type ConsoleCredentials } from "./credentials.js";
import type { ProbeResult } from "./probe.js";
import type { LoginRead } from "./suiteBridge.js";

/** Waits between reads that failed; the last one repeats. */
export const RETRY_DELAYS_MS = [5_000, 15_000, 30_000, 60_000, 300_000] as const;
const PROBE_LIMIT_MS = 30_000;

export interface LoginDeps {
  read: () => Promise<LoginRead>;
  probe: (creds: ConsoleCredentials) => Promise<ProbeResult>;
  /** Called once, when the login is in place: quotes asked for before it can start. */
  onReady: () => void;
  log: { info: (msg: string) => void; warn: (msg: string) => void };
}

const wait = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms).unref());

/**
 * Get the suite login at startup, asking again for as long as the read itself fails. A store that
 * was read and holds no login is an answer, and ends it.
 *
 * The scope is probed (once per process, never persisted, so a rotated refresh token can't carry a
 * stale one) BEFORE the login is handed to the rest of the console: the market-data client is built
 * for a scope, and one built before the probe would be replaced under its own subscriptions. A
 * probe that fails or hangs holds nothing back for long; the scope just stays unknown.
 */
export async function startLogin({ read, probe, onReady, log }: LoginDeps): Promise<void> {
  let got = await read();
  for (let tries = 0; got.kind === "failed"; tries += 1) {
    if (tries === 0) log.warn(`suite broker credential could not be read, will keep trying: ${got.reason}`);
    await wait(RETRY_DELAYS_MS[Math.min(tries, RETRY_DELAYS_MS.length - 1)]!);
    got = await read();
  }
  if (got.kind === "absent") {
    setCredentials(null);
    log.warn("no suite broker credential found — market data and dry-run validation unavailable");
    return;
  }
  try {
    const late = wait(PROBE_LIMIT_MS).then((): ProbeResult => ({ ok: false, error: "timed out" }));
    const result = await Promise.race([probe(got.credentials), late]);
    if (result.ok && result.scope !== undefined) {
      setScope(result.scope);
      log.info(`suite credential scope: ${result.scope}${result.scope === "read" ? " — write-oriented functions disabled" : ""}`);
    } else {
      log.warn(`credential probe failed: ${result.error ?? "unknown"}`);
    }
  } catch (err) {
    log.warn(`credential scope probe failed: ${(err as Error).message}`);
  }
  setCredentials(got.credentials);
  onReady();
}
