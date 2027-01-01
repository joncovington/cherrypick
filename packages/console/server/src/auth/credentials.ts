/**
 * SINGLE SOURCE of broker auth: the suite's canonical keyring entries
 * (`production:client_secret` / `production:refresh_token` under the
 * `cherrypick-broker` service) — the same entries every Python module reads
 * through and onboarding writes. The console reads them via the Python
 * bridge and never writes them: `credentials set` only prints a pointer to
 * `python -m cherrypick.core.auth setup`, which is the suite's one setting
 * path. So there is one credential set, and exactly one thing that writes it.
 * With none stored the console has no credential; there is no other place it
 * looks. `login.ts` does the reading, at startup; this module only holds the
 * answer, so asking for it never starts a process.
 *
 * Scope ("read" | "trade") is detected by a live probe and cached in memory
 * per process — never persisted, so it can't go stale against a rotated
 * refresh token.
 */
export interface ConsoleCredentials {
  clientSecret: string;
  refreshToken: string;
}

/** undefined until the store has been read; null when it holds no login. */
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

/** Forget the login and its scope (tests). */
export function resetCredentialCache(): void {
  cached = undefined;
  currentScope = null;
  scopeValidatedAt = null;
}

export function setCredentials(creds: ConsoleCredentials | null): void {
  cached = creds;
}

/** The login, null when there is none, undefined while it has not been read yet. */
export function loadCredentials(): ConsoleCredentials | null | undefined {
  return cached;
}

/** "abcd…wxyz" — enough to recognize a value without revealing it. */
export function mask(value: string): string {
  if (value.length <= 8) return "•".repeat(value.length);
  return `${value.slice(0, 4)}…${value.slice(-4)}`;
}
