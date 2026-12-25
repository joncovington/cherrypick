import type { FastifyInstance } from "fastify";
import type { FuturesTickerPayload, MorningPayload, TapePayload } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { readMorning } from "../readers/overview.js";
import { readFuturesTicker } from "../readers/futures.js";
import { readTape } from "../readers/tape.js";

export function registerMorningRoutes(app: FastifyInstance, config: ConsoleConfig): void {
  app.get<{ Querystring: { session?: string } }>("/api/morning", async (req): Promise<MorningPayload> =>
    readMorning(config, req.query.session),
  );
  // Which contract each ticker product is today. The prices themselves ride the quote socket.
  app.get("/api/futures-ticker", async (): Promise<FuturesTickerPayload> => readFuturesTicker(config));
  // The footer's scrolling tape: the streamer's symbols, priced from its cache, and the tape's speed.
  app.get("/api/tape", async (): Promise<TapePayload> => readTape(config));
}
