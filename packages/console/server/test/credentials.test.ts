import { beforeEach, describe, expect, it, vi } from "vitest";

const readSuiteOauthEntries = vi.hoisted(() => vi.fn());
vi.mock("../src/auth/suiteBridge.js", () => ({ readSuiteOauthEntries }));

import { loadCredentials, resetCredentialCache } from "../src/auth/credentials.js";

describe("the console's broker credential", () => {
  beforeEach(() => {
    resetCredentialCache();
    readSuiteOauthEntries.mockReset();
  });

  it("is the suite's shared login and is read once", () => {
    readSuiteOauthEntries.mockReturnValue({ clientSecret: "cs", refreshToken: "rt" });
    expect(loadCredentials()).toEqual({ clientSecret: "cs", refreshToken: "rt" });
    loadCredentials();
    expect(readSuiteOauthEntries).toHaveBeenCalledTimes(1);
  });

  it("is absent when the suite's login is, with no other place to look", () => {
    readSuiteOauthEntries.mockReturnValue(null);
    expect(loadCredentials()).toBeNull();
  });
});
