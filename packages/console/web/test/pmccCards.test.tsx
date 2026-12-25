import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { ManageAccount, ManagePmcc, ManagePmccPosition, ManageTrade } from "@console/shared";
import {
  NO_PMCC,
  WidthLine,
  assignedWords,
  pmccBoxId,
  pmccHasContent,
  pmccNet,
  splitLeg,
  PmccBody,
  PmccCards,
  chainWords,
  entryWords,
  intentWords,
  kindOf,
  longDeltaFloor,
  pmccActions,
  proposedRoll,
  pmccTabs,
  rollWords,
  splitPmccs,
  notPmccBox,
  twoOrderRollWords,
} from "../src/pages/Live/PmccCards";
import { aligned, inView, tables } from "./viewTables";
import { writePref } from "../src/lib/prefs";

/**
 * Live → pmcc draws packages/manage's PMCC view and decides nothing. The guards: an account with no
 * PMCC says how one is recognised (and why there is no view, when there is an error); an unreconciled
 * PMCC lists its problems and shows no rule; an unknown delta at entry says so; and the width check
 * and the assignment exposure are manage's flags, never worked out from the figures beside them.
 */

function text(html: string): string {
  return html
    .replace(/<!-- -->/g, "")
    .replace(/<[^>]+>/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/&#x27;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/\s+/g, " ")
    .trim();
}

/** The PMCC packages/manage's own test (test_pmcc) evaluates: a 45 short over a 40 long whose net
 *  cost is 7.62 a share, so the width fails, with one quoted roll. As the reader shapes it. */
function position(over: Partial<ManagePmccPosition> = {}): ManagePmccPosition {
  return {
    underlying: "XYZ",
    recognized: true,
    recognition: "pmcc",
    structure: "diagonal",
    recognizedBy: "entered at 0.82 delta (at least 0.80)",
    intent: null,
    intentSource: null,
    intentKey: "XYZ 280121C00040000",
    reconciled: true,
    problems: [],
    spot: 43,
    long: {
      symbol: "XYZ 280121C00040000",
      leg: "2028-01-21 40C",
      strike: 40,
      expiration: "2028-01-21",
      dte: 465,
      quantity: 1,
      mid: 8,
      opened: "2026-04-01",
      daysAtEntry: 660,
      deltaAtEntry: 0.8248,
      deltaAtEntryWhy: null,
      entryFills: [],
      delta: 0.7075,
      intrinsic: 3,
      extrinsic: 5,
      extrinsicShare: 0.625,
      roll: [],
      rollDeltaUnknown: false,
    },
    short: {
      symbol: "XYZ 261120C00045000",
      leg: "2026-11-20 45C",
      strike: 45,
      expiration: "2026-11-20",
      dte: 38,
      quantity: -1,
      mid: 0.8,
      openPrice: 6,
      tested: false,
      intrinsic: 0,
      extrinsic: 0.8,
      probItm: 0.3038,
      band: null,
      bandMissing: "band not in the snapshot",
      beyondBand: null,
      assignment: { nearZero: false, dividend: false, exposed: false, why: null, exDividendDate: null, dividendAmount: null },
      earnings: { date: null, inside: null, past: null, why: "no report date in the snapshot" },
    },
    width: {
      width: 5,
      netCost: 762,
      netCostPerShare: 7.62,
      basis: "linked orders",
      passes: false,
      costShare: 1.524,
      warnShare: 0.75,
      thin: false,
      pnlIfAssigned: -262,
      pnlIfAssignedNet: -265.3,
      assumes: "the long exercised to deliver the shares; selling it instead also keeps its time value",
    },
    shorts: [
      {
        symbol: "XYZ 260515C00055000",
        leg: "2026-05-15 55C",
        sold: "2026-04-01",
        soldPrice: 1.5,
        cash: 150,
        fees: -1.1,
        status: "expiration",
      },
      { symbol: "XYZ 261120C00045000", leg: "2026-11-20 45C", sold: "2026-09-25", soldPrice: 6, cash: 600, fees: -1.1, status: "open" },
    ],
    orders: ["1", "2"],
    chainSince: "2026-04-01",
    continued: [],
    possibleRoll: null,
    netCash: -762,
    fees: -3.3,
    longCost: 1512,
    premiums: 750,
    skateYield: { value: 0.829, capped: false, basis: "comparison figure: the shorts' P&L to date / the long's cost x 365 / days held" },
    rolls: {
      candidates: [
        {
          expiration: "2026-12-18",
          open: { strike: 48, bid: 0.75, ask: 0.85, mid: 0.8 },
          delta: 0.246,
          closePrice: 0.8,
          net: 0,
          legs: ["BTC 1 2026-11-20 45C @ 0.80", "STO 1 2026-12-18 48C @ 0.80 (quoted 0.75/0.85)"],
          check: {
            verdict: "ok",
            credit: 0,
            maxLossBefore: 762,
            maxLossAfter: 762,
            shapeBefore: "diagonal",
            shapeAfter: "diagonal",
            problems: [],
            notes: [],
            after: [],
          },
          checkError: null,
        },
      ],
      why: null,
      quotedExpiries: ["2026-12-18"],
      quotedAt: "2026-10-12T18:45:00Z",
      chainsTakenAt: null,
    },
    tradeIds: ["XYZ#2"],
    ...over,
  };
}

function trade(over: Partial<ManageTrade> = {}): ManageTrade {
  return {
    tradeId: "XYZ#2",
    tradeIdProvisional: false,
    mergedIds: [],
    underlying: "XYZ",
    spot: 43,
    kind: "credit",
    shape: "diagonal",
    intent: null,
    note: null,
    cost: null,
    value: null,
    pnlGross: null,
    pnlNet: null,
    fees: null,
    basis: "order_chain",
    chain: null,
    capture: null,
    nearestShortExpiry: "2026-11-20",
    nearestShortDte: 38,
    action: "ROLL_OR_CLOSE",
    confidence: 65,
    rule: "pmcc.width",
    reason: "",
    explanation: null,
    agreeing: [],
    conflicts: [],
    replaces: [],
    roll: null,
    fired: [
      {
        rule: "pmcc.width",
        action: "ROLL_OR_CLOSE",
        confidence: 65,
        reason: "the 2026-11-20 45C is 5 over the 2028-01-21 40C: an assignment there loses $262",
        legs: null,
      },
      { rule: "credit.take_profit", action: "TAKE_PROFIT", confidence: 70, reason: "not a PMCC rule", legs: null },
    ],
    legs: [],
    opening: null,
    order: null,
    takeProfit: null,
    stop: null,
    timeExit: null,
    earnings: null,
    exDividend: null,
    profile: null,
    earningsTrade: null,
    heldForEarnings: [],
    wheel: null,
    pmcc: null,
    ...over,
  };
}

function view(over: Partial<ManagePmcc> = {}): ManagePmcc {
  return {
    positions: [position()],
    underlyingHistoryError: null,
    bandsMissing: "band not in the snapshot",
    error: null,
    recognize: { entryMinDelta: 0.8, minLongDays: 180, maxShortDays: 60 },
    ...over,
  };
}

function account(v: ManagePmcc | null, trades: ManageTrade[] = [trade()]): ManageAccount {
  return {
    account: "****1234",
    netLiq: 100000,
    maintenance: null,
    buyingPower: null,
    riskBudget: null,
    pnlGross: null,
    counts: {},
    trades,
    excluded: [],
    portfolio: null,
    wheel: null,
    pmcc: v,
  };
}

/** The page and every lightbox tab of every PMCC: what the cards hold now sits in the boxes they open. */
function everything(a: ManageAccount): string {
  const page = renderToString(
    <MemoryRouter>
      <PmccCards a={a} />
    </MemoryRouter>,
  );
  const boxes = (a.pmcc?.positions ?? []).flatMap((p) =>
    pmccTabs(p).map((t) => renderToString(<PmccBody p={p} trades={a.trades} tab={t.id} />)),
  );
  return [page, ...boxes].join("\n");
}

function render(a: ManageAccount): string {
  return text(everything(a));
}

describe("the pmcc tab", () => {
  it("puts what needs action first, then the diagonals manage still asks about, then the rest", () => {
    const asked = {
      tradeId: "XYZ-261001-1",
      underlying: "XYZ",
      kind: "pmcc" as const,
      shape: "diagonal",
      legs: ["+1 2028-01-21 40C", "-1 2026-12-18 55C"],
      scope: "contract" as const,
      suggested: null,
      evidence: [],
      note: null,
    };
    const a = {
      ...account(view({ positions: [position()] })),
      attention: { nearPct: 0.03, expiringDays: 7, items: [], expiring: [], intent: [asked] },
    };
    const out = render(a);
    expect(out).toContain("XYZ 2028-01-21 40C no intent yet diagonal, short 2026-12-18 55C, no suggestion Answer");
    // One that needs action first, then the question, then the rest.
    const calm = { ...position({ tradeIds: ["XYZ#9"] }), underlying: "CALM" };
    const both = render({ ...a, pmcc: view({ positions: [calm, position()] }) });
    expect(both.indexOf("Proposed roll")).toBeLessThan(both.indexOf("Is it a PMCC?"));
    expect(both.indexOf("Is it a PMCC?")).toBeLessThan(both.indexOf("Is each PMCC healthy?"));
    expect(both.indexOf("Is each PMCC healthy?")).toBeLessThan(both.indexOf("CALM"));
    expect(render(account(view({ positions: [position()] })))).not.toContain("Is it a PMCC?");
  });

  it("says how a PMCC is recognised when there is none, and why when the view has an error", () => {
    const empty = render(account(view({ positions: [] })));
    expect(empty).toContain(NO_PMCC);
    expect(empty).toContain("0.80 delta or more");
    expect(empty).toContain('intent: "pmcc"');
    expect(empty).not.toContain("No PMCC view for this account");
    const failed = render(account(view({ positions: [], error: "no trade history in this snapshot" })));
    expect(failed).toContain("No PMCC view for this account: no trade history in this snapshot");
  });

  it("an evaluation from before the PMCC view says so, rather than claiming there is no PMCC", () => {
    const out = render(account(null));
    expect(out).toContain("written before the PMCC view");
    expect(out).not.toContain(NO_PMCC);
  });

  it("a recognised PMCC shows the long, the width check, the shorts sold, the yield and its rules", () => {
    const out = render(account(view()));
    expect(out).toContain("recognised yes");
    expect(out).toContain("delta at entry 0.82");
    expect(out).toContain("delta today 0.71");
    expect(out).toContain("extrinsic 5.00 a share (63% of its price)");
    expect(out).toContain("days left 465");
    expect(out).toContain("no roll due");
    expect(out).toContain("strike width 5.00 a share");
    expect(out).toContain("long's net cost after premiums $762.00 (7.62 a share)");
    expect(out).toContain("P&L if assigned, gross -$262.00");
    expect(out).toContain("P&L if assigned, net of fees -$265.30");
    expect(out).toContain("premiums, net +$750.00");
    expect(out).toContain("fees paid $3.30");
    expect(out).toContain("comparison figure");
    expect(out).toContain("82.9%");
    // Today's check on the short, the wheel's columns and the PMCC's own.
    expect(out).toContain("band not in the snapshot");
    expect(out).not.toContain("band not in the snapshot (band not in the snapshot)");
    expect(out).toContain("30%");
    expect(out).toContain("no report date in the snapshot");
    // Every short sold against the long.
    expect(out).toContain("2026-05-15 55C 2026-04-01 1.50 +$150.00 $1.10 expiration");
    // Only the PMCC rules, with the roll and its verdict.
    expect(out).toContain("pmcc.width");
    expect(out).not.toContain("credit.take_profit");
    expect(out).toContain("2026-12-18 48C at 0.25 delta");
    expect(out).toContain("check-roll ok");
  });

  it("the chain row says where the money runs from, and a possible two-order roll is flagged on the width check", () => {
    expect(chainWords(position())).toBe("this long only");
    expect(chainWords(position({ chainSince: "2025-11-03" }))).toBe("since 2025-11-03, through its rolls");
    expect(chainWords(position({ chainSince: "2025-11-03", continued: ["XYZ 270115C00038000"] }))).toBe(
      "since 2025-11-03, through its rolls; continues XYZ 270115C00038000 (two-order roll, confirmed)",
    );

    expect(twoOrderRollWords(position())).toBeNull();
    const maybe = position({ possibleRoll: { symbol: "XYZ 270115C00038000", leg: "2027-01-15 38C", closed: "2026-03-30" } });
    const words =
      "possibly rolled in two orders: the 2027-01-15 38C was sold on 2026-03-30 and nothing links it to this long, " +
      'so its cash is left out of the cost above. If it was a roll, set trades "XYZ 280121C00040000": ' +
      '{"continues": "XYZ 270115C00038000"} in manage\'s config.';
    expect(twoOrderRollWords(maybe)).toBe(words);
    const out = render(account(view({ positions: [maybe] })));
    expect(out).toContain(`check the roll ${words}`);
    expect(render(account(view()))).not.toContain("check the roll");
  });

  it("the intent row says what is set and where, and gives the key that sets it on this PMCC alone", () => {
    expect(intentWords(position())).toBe('none set · trades key "XYZ 280121C00040000"');
    expect(intentWords(position({ intent: "pmcc", intentSource: "contract" }))).toBe(
      'pmcc, set on this long · trades key "XYZ 280121C00040000"',
    );
    expect(intentWords(position({ intent: "diagonal", intentSource: "symbol" }))).toBe(
      'diagonal, set on XYZ (every PMCC on the name) · trades key "XYZ 280121C00040000"',
    );
    // An evaluation written before the key: no key offered, never a guessed one.
    expect(intentWords(position({ intentKey: null }))).toBe("none set");
    expect(render(account(view()))).toContain('intent none set · trades key "XYZ 280121C00040000"');
  });

  it("the card names what manage decided: PMCC, diagonal, or not decided yet", () => {
    const unknown = position({
      recognized: false,
      recognition: "unknown",
      recognizedBy: "delta at entry unknown (no close for 2026-04-01 in the snapshot)",
    });
    const diagonal = position({
      recognized: false,
      recognition: "diagonal",
      recognizedBy: "entered at 0.40 delta (under 0.70): a diagonal",
    });
    const out = render(account(view({ positions: [position(), diagonal, unknown] })));
    expect(out).toContain("not decided yet");
    // A decided diagonal is a time spread: no card here, named in the box the evaluation's head opens.
    const cards = renderToString(
      <MemoryRouter>
        <PmccCards a={account(view({ positions: [diagonal, unknown] }), [])} />
      </MemoryRouter>,
    );
    expect(cards.match(/<h2>XYZ<\/h2>/g)?.length).toBe(1);
    expect(notPmccBox([account(view({ positions: [position(), diagonal, unknown] }))])?.title).toBe("1 call time spread is not a PMCC");
    // An undecided candidate is never called a diagonal, on the row or in the card.
    expect(kindOf(unknown)).toEqual({
      kind: "PMCC? not yet decided",
      chipClass: "chip muted",
      recognised: "not yet: the delta at entry is unknown",
    });
    expect(kindOf(diagonal).recognised).toBe("no, a diagonal");
    expect(rollWords(unknown).row).toBe("not raised, not yet a PMCC");
    // An evaluation written before `recognition` cannot tell the two apart, so it says only "not a PMCC".
    expect(kindOf(position({ recognized: false, recognition: null }))).toMatchObject({ kind: "not a PMCC", recognised: "no" });
    expect(kindOf(position({ recognition: null })).kind).toBe("PMCC");
  });

  it("the delta at entry says where it came from: recorded after the fill, or the entry day's close", () => {
    const base = { price: 10.0, close: null, divYield: 0, iv: 0.3 };
    const recorded = position();
    recorded.long = {
      ...recorded.long,
      deltaAtEntry: 0.84,
      entryFills: [{ ...base, date: "2026-10-13", delta: 0.84, basis: "recorded", gapSeconds: 61.4, deltaLow: 0.833, deltaHigh: 0.846 }],
    };
    expect(entryWords(recorded)).toBe("0.84 (recorded 61 s after the fill, 0.83-0.85 at the likely move)");
    expect(render(account(view({ positions: [recorded] })))).toContain("delta at entry 0.84 (recorded 61 s after the fill");

    const fromClose = position();
    fromClose.long = {
      ...fromClose.long,
      deltaAtEntry: 0.82,
      entryFills: [
        { ...base, close: 50, date: "2026-04-01", delta: 0.82, basis: "close", gapSeconds: null, deltaLow: null, deltaHigh: null },
      ],
    };
    expect(entryWords(fromClose)).toBe("0.82 (from the 2026-04-01 close)");
    // An evaluation written before the record: the bare figure, never a guessed source.
    expect(entryWords(position())).toBe("0.82");
  });

  it("an unknown delta at entry says so, never a number", () => {
    const p = position({
      recognized: false,
      recognition: "unknown",
      recognizedBy: "delta at entry unknown (no close for 2026-04-01 in the snapshot)",
    });
    p.long = { ...p.long, deltaAtEntry: null, deltaAtEntryWhy: "no close for 2026-04-01 in the snapshot" };
    const out = render(account(view({ positions: [p] })));
    expect(out).toContain("delta at entry unknown (no close for 2026-04-01 in the snapshot)");
    expect(out).toContain("not recognised as a PMCC: its diagonal rules stand");
    expect(out).not.toContain("pmcc.width");
  });

  it("the roll warning shows only on a recognised PMCC; elsewhere the crossed thresholds are information", () => {
    const due = ["40 days left (roll at 120)", "0.60 delta (under 0.70)"];
    const pmcc = position();
    pmcc.long = { ...pmcc.long, roll: due };
    expect(rollWords(pmcc)).toEqual({
      chip: "roll the long",
      chipClass: "chip chip-warn",
      row: "40 days left (roll at 120); 0.60 delta (under 0.70)",
    });
    expect(render(account(view({ positions: [pmcc] })))).toContain("the long roll the long leg");

    const diagonal = position({
      recognized: false,
      recognition: "diagonal",
      recognizedBy: "entered at 0.40 delta (under 0.70): a diagonal",
    });
    diagonal.long = { ...diagonal.long, roll: due };
    expect(rollWords(diagonal).chipClass).toBe("chip muted");
    const out = render(account(view({ positions: [diagonal] })));
    expect(out).not.toContain("roll the long");
    expect(out).toContain("the long no roll rule leg");
    expect(out).toContain("not raised, not a PMCC (40 days left (roll at 120); 0.60 delta (under 0.70))");

    const unknown = position({ recognized: null, recognizedBy: null });
    expect(rollWords(unknown).row).toBe("not raised, not a PMCC");
  });

  it("an unreconciled PMCC lists its problems and shows no rule", () => {
    const p = position({ reconciled: false, problems: ["the long's opening predates the history"], rolls: null });
    p.width = { ...p.width, basis: "open_legs", pnlIfAssignedNet: null };
    const t = trade({
      fired: [{ rule: "pmcc_data", action: "REVIEW", confidence: null, reason: "the PMCC's orders do not reconcile", legs: null }],
    });
    const out = render(account(view({ positions: [p] }), [t]));
    expect(out).toContain("unreconciled");
    expect(out).toContain("the long's opening predates the history");
    expect(out).toContain("no PMCC rule judged");
    expect(out).toContain("n/r: the orders do not reconcile");
    expect(out).not.toContain("pmcc_data");
    expect(out).not.toContain("pmcc.width");
    expect(out).not.toContain("check-roll");
  });

  it("the width check and the assignment exposure are manage's flags, never worked out from the figures", () => {
    // 5 of width against a 7.62 net cost fails by arithmetic; manage's flag says it passes.
    const p = position();
    p.width = { ...p.width, passes: true };
    // In the money with a cent of time value is exposed by arithmetic; manage's flag says not.
    p.short = { ...p.short, intrinsic: 2, extrinsic: 0.01, assignment: { ...p.short.assignment, exposed: false } };
    const out = render(account(view({ positions: [p] })));
    expect(out).toMatch(/width check passes /);
    expect(out).not.toMatch(/width check fails /);
    expect(out).toMatch(/ not exposed /);

    // And the other way: a width that passes by arithmetic, flagged as failing; an out-of-the-money
    // short with plenty of time value, flagged as exposed.
    const q = position();
    q.width = { ...q.width, width: 10, netCostPerShare: 2, passes: false };
    q.short = {
      ...q.short,
      intrinsic: 0,
      extrinsic: 3,
      assignment: { ...q.short.assignment, exposed: true, why: "in the money over the ex-date" },
    };
    const out2 = render(account(view({ positions: [q] })));
    expect(out2).toMatch(/width check fails /);
    expect(out2).toMatch(/ exposed in the money over the ex-date/);
    expect(out2).not.toMatch(/ not exposed /);
  });

  it("says a pass manage flags thin, with the cost's share of the width, and only on manage's flag", () => {
    const p = position();
    p.width = { ...p.width, width: 15, netCostPerShare: 12.6, costShare: 0.84, passes: true, thin: true };
    const out = render(account(view({ positions: [p] })));
    expect(out).toMatch(/width check passes, thin /);
    expect(out).toContain("cost as a share of the width 84% (thin over 75%)");
    // The same 84%, not flagged by manage: a plain pass.
    p.width = { ...p.width, thin: false };
    const plain = render(account(view({ positions: [p] })));
    expect(plain).toMatch(/width check passes /);
    expect(plain).not.toMatch(/passes, thin/);
    // An evaluation from before the flag: no share row, a plain chip.
    p.width = { ...p.width, costShare: null, warnShare: null, thin: null };
    expect(render(account(view({ positions: [p] })))).not.toContain("cost as a share of the width");
  });

  it("names the standard definition's one limit, and an older evaluation's day limits in its own numbers", () => {
    const now = render(account(view({ positions: [], recognize: { entryMinDelta: 0.7, minLongDays: null, maxShortDays: null } })));
    expect(now).toContain("a long call entered at 0.70 delta or more (or a name given intent");
    expect(now).toContain("one shorter-dated call of the same size sold against it, at or above");
    expect(now).not.toMatch(/\d+ days/);
    const empty = render(account(view({ positions: [], recognize: { entryMinDelta: 0.8, minLongDays: 180, maxShortDays: 60 } })));
    expect(empty).toContain("at least 180 days left when it was bought");
    expect(empty).toContain("at most 60 days left");
    const tuned = render(account(view({ positions: [], recognize: { entryMinDelta: 0.75, minLongDays: 200, maxShortDays: 45 } })));
    expect(tuned).toContain("0.75 delta or more");
    expect(tuned).toContain("at least 200 days");
    expect(tuned).toContain("at most 45 days");
    const none = render(account(view({ positions: [], recognize: null })));
    expect(none).toContain(NO_PMCC);
    expect(none).not.toMatch(/\d+ days/);
  });

  it("says whose quotes the rolls are priced on, in ET", () => {
    const income = render(account(view()));
    expect(income).toContain("priced on the income reading (taken 2026-10-12 14:45 ET)");
    const p = position();
    p.rolls = { ...p.rolls!, chainsTakenAt: "2026-10-21T14:35:47-0600" };
    const chains = render(account(view({ positions: [p] })));
    expect(chains).toContain(
      "priced on this session's roll-out chains (read 2026-10-21 16:35 ET), and the income reading (taken 2026-10-12 14:45 ET) for any expiry they lack",
    );
  });

  it("labels an older evaluation's gross skate yield as gross, and states a net one as manage wrote it", () => {
    const old = render(account(view()));
    expect(old).toContain("(gross: the shorts' fees not subtracted)");
    const p = position({
      skateYield: {
        value: 0.81,
        capped: false,
        basis: "comparison figure: the shorts' net P&L to date (their fees subtracted) / the long's cost x 365 / days held",
      },
    });
    const now = render(account(view({ positions: [p] })));
    expect(now).toContain("the shorts' net P&L to date (their fees subtracted)");
    expect(now).not.toContain("(gross:");
  });

  it("labels the check's underlying column as the facts card does", () => {
    const html = everything(account(view()));
    expect(html).toContain("<th>underlying</th>");
    expect(html).not.toContain("<th>price</th>");
  });
});

/** Live → pmcc in the simple and detail views (2026-10-21). */
describe("the pmcc check, simple and detail", () => {
  const shape = (mode: "simple" | "detail") =>
    tables(inView(mode, () => everything(account(view())))).find((t) => t.headers.includes("assignment"))!;

  it("has no intrinsic column in either view, and keeps the band and N(d2) to detail", () => {
    const simple = shape("simple");
    const detail = shape("detail");
    expect(simple.headers).not.toContain("intrinsic (a share)");
    expect(detail.headers).not.toContain("intrinsic (a share)");
    for (const h of ["skate band", "strike vs band", "N(d2)"]) {
      expect(simple.headers).not.toContain(h);
      expect(detail.headers).toContain(h);
    }
    expect(simple.headers).toContain("underlying");
    expect(aligned(simple)).toBe(true);
    expect(aligned(detail)).toBe(true);
  });
});

/** Live → pmcc, the redesign (2026-11-06): a PMCC that needs action is listed first, with its action. */
describe("the pmcc tab, what needs action", () => {
  const page = (a: ManageAccount): string =>
    renderToString(
      <MemoryRouter>
        <PmccCards a={a} />
      </MemoryRouter>,
    );

  it("lists a PMCC with a fired PMCC rule under its own heading first, with an amber chip, the rule, why and the proposed roll", () => {
    const html = page(account(view()));
    const out = text(html);
    expect(out).toContain("What needs a look?");
    // The action is a chip at the card's top right; the rule, why and evidence are in its hover card.
    expect(html).toContain('class="card-warns"');
    expect(html).toContain("chip chip-warn warn-chip-btn");
    expect(out).toContain("roll or close, width");
    expect(out).toContain("pmcc.width");
    expect(out).toContain("confidence 65");
    expect(out).toContain("an assignment there loses $262");
    // The roll is drawn as an order chain: BTC the old short, STO the new, at manage's prices.
    expect(out).toContain("Proposed roll check-roll ok 0.00 a share");
    expect(html).toContain('aria-label="the proposed roll"');
    expect(out).toContain("BTC 1 2026-11-20 45C 0.80");
    expect(out).toContain("STO 1 2026-12-18 48C quoted 0.75 / 0.85 0.80");
    // Roll candidates open from the block, and the rules a PMCC fired do not sit on the page.
    expect(html).not.toContain("pmcc.roll_long");
    // The one PMCC is there and not again under the healthy heading.
    expect(out).not.toContain("Is each PMCC healthy?");
  });

  it("with nothing fired the PMCC goes under the healthy heading, with no action block and no account tiles", () => {
    const quiet = trade({ fired: [], action: "HOLD", confidence: null, rule: "none" });
    const html = page(account(view({ bandsMissing: null }), [quiet]));
    const out = text(html);
    expect(html).not.toContain("warn-chip");
    expect(out).not.toContain("What needs a look?");
    expect(out).toContain("Is each PMCC healthy?");
    expect(out).not.toContain("net liq");
  });

  it("only a PMCC rule counts: another rule's action on the trade does not put the PMCC in the first section", () => {
    const other = trade({
      fired: [{ rule: "credit.take_profit", action: "TAKE_PROFIT", confidence: 70, reason: "not a PMCC rule", legs: null }],
    });
    expect(pmccActions(position(), [other])).toEqual([]);
    expect(pmccActions(position({ recognized: false }), [trade()])).toEqual([]);
    expect(pmccActions(position(), [trade()]).map((x) => x.f.rule)).toEqual(["pmcc.width"]);
  });

  it("draws the proposal from the candidate check-roll passes, and nothing when none is priced", () => {
    const p = position();
    expect(proposedRoll(p)?.expiration).toBe("2026-12-18");
    expect(proposedRoll(position({ rolls: null }))).toBeNull();
    // The chip still carries the rule and why with no roll to draw.
    const html = page(account(view({ positions: [position({ rolls: null })] })));
    expect(html).toContain("warn-chip");
    expect(html).not.toContain("the proposed roll");
  });

  it("the roll candidates and the rest are in the lightbox, not on the page", () => {
    const html = page(account(view()));
    expect(html).not.toContain("<table");
    expect(text(renderToString(<PmccBody p={position()} trades={[trade()]} tab="rolls" />))).toContain("roll to");
    expect(pmccTabs(position()).map((t) => t.id)).toEqual(["shorts", "rolls", "long", "rules", "recognised"]);
    expect(pmccTabs(position({ rolls: null })).map((t) => t.id)).not.toContain("rolls");
  });

  it("leads with the net of every linked order, not of the open trades alone", () => {
    // -762 cash, -3.30 fees, and the legs worth (8 - 0.80) x 100. The expired May short is in the cash.
    expect(pmccNet(position())).toBeCloseTo(-45.3, 6);
    expect(text(page(account(view(), [trade({ pnlNet: 999 })])))).toContain("-$45.30 net Called away at 45");
    const two = position({ netCash: -1524, fees: -6.6 });
    two.long = { ...two.long, quantity: 2 };
    expect(pmccNet(two)).toBeCloseTo(-90.6, 6);
  });

  it("says the net is unknown where the orders do not reconcile or a figure is missing", () => {
    const p = position();
    expect(pmccNet(position({ reconciled: false }))).toBeNull();
    expect(pmccNet(position({ netCash: null }))).toBeNull();
    expect(pmccNet(position({ fees: null }))).toBeNull();
    expect(pmccNet({ ...p, long: { ...p.long, mid: null } })).toBeNull();
    const noShort = { ...p, short: { ...p.short, mid: null } };
    expect(pmccNet(noShort)).toBeNull();
    expect(text(page(account(view({ positions: [noShort] }))))).toContain("— net unknown");
  });

  it("an undecided PMCC links to its recognition, where its question is answered", () => {
    const html = page(account(view({ positions: [position({ recognized: null, recognition: "unknown", rolls: null })] }), []));
    expect(text(html)).toContain("Recognition");
  });

  it("leaves the thin label off where a cost of several widths would push it into the 0", () => {
    const p = position();
    expect(text(renderToString(<WidthLine p={p} />))).toContain("thin at 75%");
    expect(text(renderToString(<WidthLine p={{ ...p, width: { ...p.width, costShare: 5 } }} />))).not.toContain("thin at 75%");
  });

  it("says what being called away would lock in, in manage's net figure, never the gross one", () => {
    expect(assignedWords(position())).toBe("Called away at 45, it would lock in -$265.30 net");
    const p = position();
    p.width = { ...p.width, pnlIfAssignedNet: null };
    expect(assignedWords(p)).toBe("Called away at 45, what it would lock in is not known");
  });

  it("marks the cost on the width's line, amber on manage's verdict alone", () => {
    const line = (over: Partial<ManagePmccPosition["width"]>) => {
      const p = position();
      p.width = { ...p.width, ...over };
      return renderToString(<WidthLine p={p} />);
    };
    // Over the width by the figures but passed by manage, then under it and failed: the flag decides.
    expect(line({ costShare: 1.2, passes: true, thin: false })).not.toContain("is-out");
    expect(line({ costShare: 0.4, passes: false, thin: false })).toContain("pa-line-mark is-out");
    expect(line({ costShare: 0.8, passes: true, thin: true })).toContain("pa-line-mark is-out");
    // Past the whole width the line grows to hold the marker, and marks where the width ends.
    expect(line({ costShare: 1.2 })).toContain("100%");
    expect(line({ costShare: 0.8 })).not.toContain(">100%<");
    // No cost to judge: no line.
    expect(line({ costShare: null })).toBe("");
  });

  it("chips a width that fails or is thin where no rule fired, so the color is not the only sign", () => {
    const p = position();
    const quiet = [trade({ fired: [], action: "HOLD" })];
    expect(text(page(account(view({ positions: [p] }), quiet)))).toContain("width fails");
    p.width = { ...p.width, passes: true, thin: true };
    expect(text(page(account(view({ positions: [p] }), quiet)))).toContain("thin hold");
  });

  it("reads a leg line's parts, and keeps one it cannot read whole", () => {
    expect(splitLeg("1 2026-12-18 48C @ 0.80 (quoted 0.75/0.85)")).toEqual({
      leg: "1 2026-12-18 48C",
      price: "0.80",
      quote: "0.75 / 0.85",
    });
    expect(splitLeg("1 2026-11-20 45C @ 1.54")).toEqual({ leg: "1 2026-11-20 45C", price: "1.54", quote: null });
    expect(splitLeg("1 2026-11-20 45C at market")).toEqual({ leg: "1 2026-11-20 45C at market", price: null, quote: null });
  });

  it("gives each lightbox tab its own address, the first tab the PMCC's alone", () => {
    expect(pmccBoxId(position(), "shorts")).toBe("XYZ-XYZ 280121C00040000");
    expect(pmccBoxId(position(), "long")).toBe("XYZ-XYZ 280121C00040000:long");
    const html = (pm: string) =>
      text(
        renderToString(
          <MemoryRouter initialEntries={[`/live/pmcc?pm=${encodeURIComponent(pm)}`]}>
            <PmccCards a={account(view())} />
          </MemoryRouter>,
        ),
      );
    expect(html("")).toContain("Shorts sold › Long and width › Rules › Recognition ›");
    expect(html("")).toContain("Roll candidates 1 ›");
  });

  it("leaves an account with nothing to say out of several, and heads the others by name", () => {
    expect(pmccHasContent(account(view()))).toBe(true);
    expect(pmccHasContent(account(null))).toBe(true);
    const none = view({ positions: [], bandsMissing: null });
    expect(pmccHasContent(account(none))).toBe(false);
    expect(pmccHasContent(account({ ...none, bandsMissing: "no bands" }))).toBe(false);
    expect(pmccHasContent(account({ ...none, error: "no history" }))).toBe(true);
    const named = (on: boolean) =>
      renderToString(
        <MemoryRouter>
          <PmccCards a={account(view())} named={on} />
        </MemoryRouter>,
      );
    expect(named(true)).toContain('class="wh-account"');
    expect(named(false)).not.toContain('class="wh-account"');
  });

  it("reads the long's delta floor from the ruleset, and none when the evaluation embeds none", () => {
    expect(longDeltaFloor({ pmcc: { roll_long: { min_delta: 0.7 } } })).toBe(0.7);
    expect(longDeltaFloor({ pmcc: {} })).toBeNull();
    expect(longDeltaFloor(null)).toBeNull();
  });
});

describe("the pmcc tab holds PMCCs; time spreads go to positions", () => {
  const calendar = position({
    underlying: "CAL",
    recognized: false,
    recognition: "diagonal",
    structure: "calendar",
    recognizedBy: "entered at 0.40 delta (under 0.70): a diagonal",
  });
  const diagonal = position({
    underlying: "DIA",
    recognized: false,
    recognition: "diagonal",
    structure: "diagonal",
    recognizedBy: "entered at 0.45 delta (under 0.70): a diagonal",
  });
  const undecided = position({ underlying: "UND", recognized: false, recognition: "unknown", recognizedBy: "delta at entry unknown" });

  it("keeps PMCCs and undecided ones, and names the rest by structure", () => {
    const { pmccs, spreads } = splitPmccs([position(), calendar, diagonal, undecided]);
    expect(pmccs.map((p) => p.underlying)).toEqual(["XYZ", "UND"]);
    expect(spreads.map((p) => p.underlying)).toEqual(["CAL", "DIA"]);
    const html = renderToString(
      <MemoryRouter>
        <PmccCards a={account(view({ positions: [position(), calendar, diagonal] }))} />
      </MemoryRouter>,
    );
    const out = text(html);
    // The tab names them nowhere on the page: the evaluation's head opens them in a box.
    expect(out).not.toContain("not PMCCs");
    expect(out).not.toContain("CAL · ");
    const box = notPmccBox([account(view({ positions: [position(), calendar, diagonal] }))])!;
    expect(box.title).toBe("2 call time spreads are not PMCCs");
    const body = renderToString(<MemoryRouter>{box.body("list")}</MemoryRouter>);
    expect(text(body)).toContain("CAL calendar");
    expect(text(body)).toContain("DIA diagonal");
    expect(body).toContain('href="/live/positions?show=spreads"');
    expect(notPmccBox([account(view({ positions: [position()] }))])).toBeNull();
  });

  it("with only time spreads, says there is no PMCC and still names them", () => {
    const out = text(
      renderToString(
        <MemoryRouter>
          <PmccCards a={account(view({ positions: [calendar] }))} />
        </MemoryRouter>,
      ),
    );
    expect(out).toContain(NO_PMCC);
    expect(notPmccBox([account(view({ positions: [calendar] }))])?.title).toBe("1 call time spread is not a PMCC");
  });

  it("draws one line a PMCC in rows", () => {
    void writePref("view.pmcc", "rows");
    try {
      const html = renderToString(
        <MemoryRouter>
          <PmccCards a={account(view({ positions: [position(), undecided] }), [])} />
        </MemoryRouter>,
      );
      expect(html.match(/class="tr-row"/g)?.length).toBe(2);
      // Short enough to fit the row: a figure cut off mid-number reads as another figure.
      expect(text(html)).toContain("if called: -$265.30");
      expect(text(html)).toContain("not decided yet");
    } finally {
      void writePref("view.pmcc", "cards");
    }
  });
});
