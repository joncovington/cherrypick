import { useSearchParams } from "react-router-dom";
import { useMode } from "./useMode";

/** The query key that names the real account the ladder's live tabs read, by its broker login. Absent is the
 *  main account. */
export const LOGIN_PARAM = "login";

/** The further account the address names, or null on the main one. Paper has no accounts, so a login left in
 *  the address by the live view says nothing there. */
export function useLadderLogin(): string | null {
  const [mode] = useMode();
  const login = useSearchParams()[0].get(LOGIN_PARAM);
  return mode !== "live" || login === null || login === "" || login === "main" ? null : login;
}

/** The address on another account: the login set, or dropped for the main one. A fund filter goes with the account
 *  it was picked on, since no two real accounts trade one fund. */
export function onAccount(params: URLSearchParams, login: string): URLSearchParams {
  const out = new URLSearchParams(params);
  if (login === "main") out.delete(LOGIN_PARAM);
  else out.set(LOGIN_PARAM, login);
  out.delete("fund");
  return out;
}

/** A read's address for one account. */
export function ofLogin(url: string, login: string | null): string {
  return login === null ? url : `${url}${url.includes("?") ? "&" : "?"}${LOGIN_PARAM}=${encodeURIComponent(login)}`;
}

/** A read's cache key for one account: the main account's is the read's own, and no two accounts share one. */
export function loginKey(key: readonly unknown[], login: string | null): readonly unknown[] {
  return login === null ? key : [...key, { login }];
}

/** Whether a cached read belongs to this account: only then may it stand in while the next one loads. */
export function sameLogin(key: readonly unknown[] | undefined, login: string | null): boolean {
  const last = key?.[key.length - 1];
  const of = typeof last === "object" && last !== null && "login" in last ? (last as { login: unknown }).login : null;
  return of === login;
}
