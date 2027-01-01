import { readSuiteOauthEntries } from "./suiteBridge.js";

/**
 * SINGLE SOURCE of broker auth: the suite's canonical keyring entries
 * (`production:client_secret` / `production:refresh_token` under the
 * `cherrypick-broker` service) — the same entries every Python module reads
 * through and onboarding writes. The console reads them via the Python
 * bridge and never writes them: `credentials set` only prints a pointer to
 * `python -m cherrypick.core.auth setup`, which is the suite's one setting
 * path. So there is one credential set, and exactly one thing that writes it.
 * With none stored the console has no credential; there is no other place it
 * looks.
 *
 * Scope ("read" | "trade") is detected by a live probe and cached in memory
 * per process — never persisted, so it can't go stale against a rotated
 * refresh token.
 */
export interface ConsoleCredentials {
  clientSecret: string;
  refreshToken: string;
}

let cached: ConsoleCredentials | null | undefined;
let currentScope: "read" | "trade" | null = null;
let scopeValidatedAt: string | null = null;

export function getScope(): { scope: "read" | "trade" | null; validatedAt: string | null } {
  return { scope: currentScope, validatedAt: scopeValidatedAt };
}

export function setScope(scope: "read" | "trade"): void {
  currentScope = scope;
  scopeValidatedAt = new Date().toISOString();
}

/** Drop the per-process caches (after `credentials set` rotates the entries). */
export function resetCredentialCache(): void {
  cached = undefined;
  currentScope = null;
  scopeValidatedAt = null;
}

export function loadCredentials(): ConsoleCredentials | null {
  if (cached !== undefined) return cached;
  cached = readSuiteOauthEntries();
  return cached;
}

/** "abcd…wxyz" — enough to recognize a value without revealing it. */
export function mask(value: string): string {
  if (value.length <= 8) return "•".repeat(value.length);
  return `${value.slice(0, 4)}…${value.slice(-4)}`;
}
