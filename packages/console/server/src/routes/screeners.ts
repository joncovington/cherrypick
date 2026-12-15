import type { FastifyInstance } from "fastify";
import type {
  EarningsHistoryPayload,
  CreditSpreadPayload,
  JadeLizardPayload,
  EarningsCalendarPayload,
  IncomeList,
  IncomeListPayload,
  EarningsRecordPayload,
  SignalBoardPayload,
  SkatePayload,
  SkateRecordPayload,
  TimeSpreadsPayload,
  ValuationPayload,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { readEarningsCalendar } from "../readers/earningsCalendar.js";
import { readEarningsRecord } from "../readers/earningsRecord.js";
import { readEarningsHistory } from "../readers/earningsHistory.js";
import {
  CREDIT_SPREADS,
  INCOME_LISTS,
  JADE_LIZARDS,
  readCreditSpreadList,
  readIncomeList,
  readJadeLizardList,
} from "../readers/incomeLists.js";
import { readSignalBoard } from "../readers/signalBoard.js";
import { readSkate } from "../readers/skate.js";
import { readSkateRecord } from "../readers/skateRecord.js";
import { readTimeSpreads } from "../readers/timeSpreads.js";
import { readValuation } from "../readers/valuation.js";

export function registerScreenerRoutes(app: FastifyInstance, config: ConsoleConfig): void {
  // The time-spread scanner's file (scripts/fetch_time_spreads.py): no tested edge, ordered by the
  // untested front/back IV ratio.
  app.get<{ Querystring: { day?: string } }>("/api/screeners/time-spreads", async (req): Promise<TimeSpreadsPayload> =>
    readTimeSpreads(config, req.query.day ?? null),
  );
  // The fair-value file (technicals valuation): one DCF estimate a name a session; tested 2018-26, no edge.
  app.get<{ Querystring: { day?: string } }>("/api/screeners/valuation", async (req): Promise<ValuationPayload> =>
    readValuation(config, req.query.day ?? null),
  );
  // Our own lists (technicals income-lists). The vendor's saved lists are no longer served: its
  // subscription ended 2026-10-24.
  app.get<{ Params: { list: string }; Querystring: { day?: string } }>(
    "/api/screeners/own/:list",
    async (req, reply): Promise<IncomeListPayload | CreditSpreadPayload | JadeLizardPayload | undefined> => {
      if (req.params.list === CREDIT_SPREADS) return readCreditSpreadList(config, req.query.day ?? null);
      if (req.params.list === JADE_LIZARDS) return readJadeLizardList(config, req.query.day ?? null);
      const which = req.params.list as IncomeList;
      if (!INCOME_LISTS.includes(which)) {
        await reply.code(404).send({ error: `no list of ours named ${req.params.list}` });
        return undefined;
      }
      return readIncomeList(config, which, req.query.day ?? null);
    },
  );
  app.get<{ Querystring: { day?: string } }>("/api/screeners/board", async (req): Promise<SignalBoardPayload> =>
    readSignalBoard(config, req.query.day ?? null),
  );
  app.get<{ Querystring: { day?: string } }>("/api/screeners/skate", async (req): Promise<SkatePayload> =>
    readSkate(config, req.query.day ?? null),
  );
  // The forward record: one file for the whole screen, not a session's.
  app.get("/api/screeners/skate/record", async (): Promise<SkateRecordPayload> => readSkateRecord(config));
  app.get("/api/screeners/earnings-record", async (): Promise<EarningsRecordPayload> => readEarningsRecord(config));
  // One calendar name's past reports, for the earnings tab's opened row. An unknown symbol is an empty
  // payload (present: false), never an error: the name may simply be off the calendar's window.
  app.get<{ Params: { symbol: string } }>("/api/screeners/earnings-history/:symbol", async (req): Promise<EarningsHistoryPayload> =>
    readEarningsHistory(config, req.params.symbol.toUpperCase()),
  );
  app.get<{ Querystring: { day?: string } }>("/api/screeners/earnings", async (req): Promise<EarningsCalendarPayload> =>
    readEarningsCalendar(config, req.query.day ?? null),
  );
}
