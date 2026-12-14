/**
 * Every server test starts with no fee fills: core's command is never spawned from a test, and a
 * fee-less row reads n/r unless the test sets its own source (`readers/meicFeeFill.ts`).
 */
import { beforeEach } from "vitest";
import { setFeeFillSource } from "../src/readers/meicFeeFill.js";

beforeEach(() => {
  setFeeFillSource(async () => ({}));
});
