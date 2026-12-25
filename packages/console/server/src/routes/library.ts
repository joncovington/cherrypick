import type { FastifyInstance, FastifyReply } from "fastify";
import {
  LIBRARY_POINT,
  LIBRARY_RESULT,
  type LibraryBoard,
  type LibraryResult,
  type LibraryRow,
  type LibraryUncoveredBoard,
} from "@console/shared";
import { AsyncMemo } from "../services/asyncMemo.js";
import { callConfigCli, statusForCode, type BridgeResult } from "../services/configBridge.js";
import { backtestResultsOn, getFeatures } from "../services/featuresBridge.js";
import { invalidateAutomationsBuilder } from "../services/automationsBuilderBridge.js";
import { invalidateAutomationReadiness } from "../readers/automationReadiness.js";
import { ARM_NAME, WITHHELD, mechanismOf, sendBridgeFailure } from "./configOps.js";

/**
 * `GET /api/backtest/library`, `POST /api/backtest/library/declare` and
 * `POST /api/backtest/library/save`: the Backtest page's library tab (#1733).
 *
 * The read is the backtest package's own (`backtest library results`), asked through the
 * orchestrator's config CLI as every other request-path question is, and kept (`kept`): a
 * page may get a copy up to an hour old while a new one is read, a Declare or a Save one at most ~30 s
 * old (`TTL_MS`); a Declare drops it. **A licensed result is shown,
 * declared from or saved from only while licensed results may be shown** (`backtestResultsOn`), fail
 * closed: withheld, the result, its rows and its place in the ranking never leave the server, and only
 * their count does.
 *
 * Declare drafts one passing point's register row into its result and the orchestrator writes it into
 * the register (the scout's mechanism, unless one is typed); the backtest package decides whether the
 * point may be declared and its refusal is passed on as worded. Save as automation takes
 * the point's automation from the library's own read, never from the request, and saves it off through
 * the orchestrator's editor (`automation_save` with `create_only`, the Builder's own write): the
 * module checks it, and a name already taken is refused in the same step as the write. Neither turns
 * anything on.
 *
 * `GET /api/backtest/library/uncovered` is the review of candidates refused because our data did not
 * cover them (`library_uncovered`): each uncovered need with its possible fixes, store names and spans
 * only, never a figure. Read only: there is no route that queues a fetch or a requeue from here; the
 * orchestrator's `library-requeue` job requeues a candidate once it is covered.
 */

export const TTL_MS = 30_000;
const memo = new AsyncMemo<BridgeResult>();

/** Drop the kept reads: after a Declare, and in tests. */
export function resetLibraryCache(): void {
  memo.clear();
}

/** A bridge's refusal, thrown so the memo never keeps it: the next request asks again. */
class Refused extends Error {
  constructor(readonly result: BridgeResult) {
    super("the library read was refused");
  }
}

/** A library read, kept `TTL_MS` and then served stale while it refreshes (`AsyncMemo`), unless it is
 *  to be acted on (`fresh`: a Declare or a Save), which waits for the new one. */
async function kept(op: "library_results" | "library_uncovered", fresh = false): Promise<BridgeResult> {
  const load = async () => {
    const result = await callConfigCli({ op });
    if (!result.ok) throw new Refused(result);
    return result;
  };
  try {
    return await memo.get(op, TTL_MS, Date.now(), load, fresh ? 0 : undefined);
  } catch (err) {
    if (err instanceof Refused) return err.result;
    throw err;
  }
}

/** Whether a result may leave the server: plainly unlicensed, or licensed results may be shown. */
const visible = (r: LibraryResult, resultsOn: boolean) => r.licensed === false || resultsOn;

/** The library as asked, and whether licensed results may be shown; or the reply already sent. */
async function library(
  reply: FastifyReply,
  fresh = false,
): Promise<{ all: LibraryResult[]; raw: BridgeResult; resultsOn: boolean } | null> {
  const [raw, features] = await Promise.all([kept("library_results", fresh), getFeatures()]);
  if (sendBridgeFailure(reply, raw) === null) return null;
  return { all: ((raw as Record<string, unknown>)["results"] ?? []) as LibraryResult[], raw, resultsOn: backtestResultsOn(features) };
}

/** One point of a result this reader may see, by a request's `id` and `point`; or the reply already sent. */
async function point(reply: FastifyReply, body: Record<string, unknown>): Promise<{ id: string; row: LibraryRow } | null> {
  const id = body["id"];
  const pid = body["point"];
  if (typeof id !== "string" || !LIBRARY_RESULT.test(id) || typeof pid !== "string" || !LIBRARY_POINT.test(pid)) {
    void reply.code(400).send({ error: "id is a library result and point one point in it" });
    return null;
  }
  const lib = await library(reply, true);
  if (lib === null) return null;
  const found = lib.all.find((r) => r.name === id);
  const row = found?.rows.find((r) => r.id === pid);
  if (found === undefined || row === undefined) {
    void reply.code(404).send({ error: "no such point in the library", code: "not_found" });
    return null;
  }
  if (!visible(found, lib.resultsOn)) {
    void reply.code(403).send(WITHHELD);
    return null;
  }
  return { id, row };
}

export function registerLibraryRoutes(app: FastifyInstance): void {
  app.get("/api/backtest/library", async (_req, reply): Promise<LibraryBoard | FastifyReply> => {
    const lib = await library(reply);
    if (lib === null) return reply;
    const shown = lib.all.filter((r) => visible(r, lib.resultsOn));
    const names = new Set(shown.map((r) => r.name));
    const raw = lib.raw as Record<string, unknown>;
    const ranking = ((raw["ranking"] ?? []) as LibraryBoard["ranking"]).filter((p) => names.has(p.result));
    return { results: shown, library_trials: Number(raw["library_trials"] ?? 0), ranking, withheld: lib.all.length - shown.length };
  });

  app.get("/api/backtest/library/uncovered", async (_req, reply): Promise<LibraryUncoveredBoard | FastifyReply> => {
    const raw = sendBridgeFailure(reply, await kept("library_uncovered"));
    if (raw === null) return reply;
    const r = raw as Record<string, unknown>;
    return {
      candidates: (r["candidates"] ?? []) as LibraryUncoveredBoard["candidates"],
      errors: (r["errors"] ?? []) as LibraryUncoveredBoard["errors"],
    };
  });

  app.post("/api/backtest/library/declare", async (req, reply) => {
    const body = (req.body ?? {}) as Record<string, unknown>;
    const mechanism = mechanismOf(body);
    if (typeof mechanism === "string") return reply.code(400).send({ error: mechanism });
    const at = await point(reply, body);
    if (at === null) return reply;
    const result = sendBridgeFailure(reply, await callConfigCli({ op: "library_declare", id: at.id, point: at.row.id, ...mechanism }));
    if (result === null) return reply;
    resetLibraryCache();
    app.log.info(`library point declared: ${at.id} ${at.row.id}`);
    return { ...result, ok: true };
  });

  app.post("/api/backtest/library/save", async (req, reply) => {
    const body = (req.body ?? {}) as Record<string, unknown>;
    const name = body["name"];
    if (typeof name !== "string" || name.length > 48 || !ARM_NAME.test(name)) {
      return reply.code(400).send({ error: "name (up to 48 characters: letters, digits, - _ . :) required" });
    }
    const at = await point(reply, body);
    if (at === null) return reply;
    const automation = at.row.automation;
    if (automation === null) return reply.code(409).send({ error: "this point's automation could not be read", code: "conflict" });
    const result = await callConfigCli({ op: "automation_save", name, automation, create_only: true });
    if (!result.ok) {
      const problems = (result as unknown as Record<string, unknown>)["problems"];
      return reply
        .code(statusForCode(result.code))
        .send({ error: result.error, code: result.code, ...(Array.isArray(problems) ? { problems } : {}) });
    }
    invalidateAutomationsBuilder();
    invalidateAutomationReadiness();
    app.log.info(`automation saved from the library: ${name} (${at.id} ${at.row.id}, off)`);
    return { ok: true, name, added: result["added"] === true, enabled: false, backup: result["backup"] ?? null };
  });
}
