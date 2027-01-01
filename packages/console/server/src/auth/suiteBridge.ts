import { spawnModuleCliAsync } from "../services/moduleCli.js";
import type { ConsoleCredentials } from "./credentials.js";

/** What one read of the login found. `absent` is an answer: the store was read and holds no login.
 *  `failed` is not one (a timeout, an unreadable store, no Python), so a caller may ask again. */
export type LoginRead = { kind: "found"; credentials: ConsoleCredentials } | { kind: "absent" } | { kind: "failed"; reason: string };

const SCRIPT = [
  "import keyring, json",
  "cs = keyring.get_password('cherrypick-broker', 'production:client_secret')",
  "rt = keyring.get_password('cherrypick-broker', 'production:refresh_token')",
  "print(json.dumps({'cs': cs, 'rt': rt}))",
].join("\n");

/**
 * Read the suite's canonical broker OAuth entries — the ones the Python side
 * owns (`production:client_secret` / `production:refresh_token` under the
 * `cherrypick-broker` service). It goes through Python, a suite prerequisite
 * already, so one library owns how the entries are named on every system.
 * Read-only: this module NEVER writes or deletes those entries — they belong
 * to the suite. Never rejects, and a `reason` never carries the child's output
 * on stdout, which is where the values are.
 */
export async function readSuiteLogin(argv: string[] = ["-c", SCRIPT], timeoutMs = 30_000): Promise<LoginRead> {
  const out = await spawnModuleCliAsync(argv, "login read failed", [0], timeoutMs);
  if (!out.ok || out.json === null) return { kind: "failed", reason: out.error ?? "login read failed" };
  const { cs, rt } = out.json;
  if (typeof cs !== "string" || cs === "" || typeof rt !== "string" || rt === "") return { kind: "absent" };
  return { kind: "found", credentials: { clientSecret: cs, refreshToken: rt } };
}
