import type { FastifyInstance, FastifyReply } from "fastify";
import { LIBRARY_POINT, LIBRARY_RESULT, type LibraryBoard, type LibraryResult, type LibraryRow } from "@console/shared";
import { callConfigCli, statusForCode, type BridgeResult } from "../services/configBridge.js";
import { backtestResultsOn, getFeatures } from "../services/featuresBridge.js";
import { invalidateAutomationsBuilder } from "../services/automationsBuilderBridge.js";
import { ARM_NAME } from "./configOps.js";

/**
 * `GET /api/backtest/library`, `POST /api/backtest/library/declare` and
 * `POST /api/backtest/library/save`: the Backtest page's library tab (#1733).
 *
 * The read is the backtest package's own (`backtest library results`), asked through the
 * orchestrator's config CLI as every other request-path question is. **A licensed result is shown,
 * declared from or saved from only while licensed results may be shown** (`backtestResultsOn`), fail
 * closed: withheld, the result, its rows and its place in the ranking never leave the server, and
 * only their count does.
 *
 * Declare drafts one passing point's register row into its result; the backtest package decides
 * whether the point may be declared and its refusal is passed on as worded. Save as automation takes
 * the point's automation from the library's own read, never from the request, has the module check
 * it, refuses a name already taken, and saves it off through the orchestrator's editor
 * (`automation_save`), the Builder's own write. Neither turns anything on.
 */

function fail(reply: FastifyReply, result: BridgeResult): FastifyReply {
  if (result.ok) return reply;
  return reply.code(statusForCode(result.code)).send({ error: result.error, code: result.code });
}

/** The library as this reader may see it, or the reply already sent. */
async function board(reply: FastifyReply): Promise<LibraryBoard | null> {
  const [result, features] = await Promise.all([callConfigCli({ op: "library_results" }), getFeatures()]);
  if (!result.ok) {
    fail(reply, result);
    return null;
  }
  const all = (result["results"] ?? []) as LibraryResult[];
  const shown = backtestResultsOn(features) ? all : all.filter((r) => r.licensed === false);
  const names = new Set(shown.map((r) => r.name));
  const ranking = ((result["ranking"] ?? []) as LibraryBoard["ranking"]).filter((p) => names.has(p.result));
  return { results: shown, library_trials: Number(result["library_trials"] ?? 0), ranking, withheld: all.length - shown.length };
}

/** One point of a result this reader may see, by a request's `id` and `point`; or the reply already sent. */
async function point(reply: FastifyReply, body: Record<string, unknown>): Promise<{ id: string; row: LibraryRow } | null> {
  const id = body["id"];
  const pid = body["point"];
  if (typeof id !== "string" || !LIBRARY_RESULT.test(id) || typeof pid !== "string" || !LIBRARY_POINT.test(pid)) {
    void reply.code(400).send({ error: "id is a library result and point one point in it" });
    return null;
  }
  const all = await callConfigCli({ op: "library_results" });
  if (!all.ok) {
    fail(reply, all);
    return null;
  }
  const found = ((all["results"] ?? []) as LibraryResult[]).find((r) => r.name === id);
  const row = found?.rows.find((r) => r.id === pid);
  if (found === undefined || row === undefined) {
    void reply.code(404).send({ error: "no such point in the library", code: "not_found" });
    return null;
  }
  if (found.licensed !== false && !backtestResultsOn(await getFeatures())) {
    void reply.code(403).send({ error: "a licensed result, not shown while licensed results are withheld", code: "withheld" });
    return null;
  }
  return { id, row };
}

export function registerLibraryRoutes(app: FastifyInstance): void {
  app.get("/api/backtest/library", async (_req, reply): Promise<LibraryBoard | FastifyReply> => (await board(reply)) ?? reply);

  app.post("/api/backtest/library/declare", async (req, reply) => {
    const at = await point(reply, (req.body ?? {}) as Record<string, unknown>);
    if (at === null) return reply;
    const result = await callConfigCli({ op: "library_declare", id: at.id, point: at.row.id });
    if (!result.ok) return fail(reply, result);
    app.log.info(`library point declared: ${at.id} ${at.row.id}`);
    const { ok: _ok, ...out } = result;
    return { ok: true, ...out };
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
    const check = await callConfigCli({ op: "automation_draft", name, automation });
    if (!check.ok) return fail(reply, check);
    const problems = check["problems"];
    if (Array.isArray(problems) && problems.length > 0) {
      return reply.code(400).send({ error: "the module's check refuses it", code: "invalid", problems });
    }
    if (check["new"] !== true) {
      return reply.code(409).send({ error: `an automation named ${name} exists already: choose another name`, code: "conflict" });
    }
    const result = await callConfigCli({ op: "automation_save", name, automation });
    if (!result.ok) return fail(reply, result);
    invalidateAutomationsBuilder();
    app.log.info(`automation saved from the library: ${name} (${at.id} ${at.row.id}, off)`);
    return { ok: true, name, added: true, enabled: false, backup: result["backup"] ?? null };
  });
}
