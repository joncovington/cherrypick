import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import type { ReactElement } from "react";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { EarningsChange, EarningsChanges as Changes } from "@console/shared";
import { fmtUsd } from "../src/components/summary/kit";
import { inOrder, leadWords, ruleRows, stateOf, trialWords } from "../src/lib/earningsChanges";
import { EarningsChanges, EveryCard, OneCard, PairsCard, TrialsCard } from "../src/pages/Earnings/EarningsChanges";

/** Earnings' changes tab on the made-up states `pnpm state-preview` draws. */
const state = (name: string) =>
  (
    JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "tools", "states", `earnings-changes-${name}.json`), "utf-8")) as {
      api: Record<string, unknown>;
    }
  ).api["/api/earnings/changes"] as Changes;
const judged = state("judged");
const early = state("early");
const arm = (x: Changes, name: string) => x.changes.find((c) => c.arm === name)!;
const FILTER = "filtered:iron_condor";
const BREAKEVEN = "exit:protect-breakeven:iron_condor";
const HOLD = "exit:hold-3:expected_move_butterfly";

const html = (el: ReactElement, client = new QueryClient(), at = "/earnings/changes") =>
  renderToString(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[at]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
const text = (s: string) =>
  s
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");
const nothing = () => {};
const every = (x: Changes) => html(<EveryCard x={x} picked={null} onPick={nothing} />);
const none: EarningsChange = {
  ...arm(early, FILTER),
  difference: null,
  interval: null,
  originals: null,
  changed: { pairs: 0, difference: 0 },
  same: { pairs: 0, difference: 0 },
  rest: { pairs: 0, difference: 0 },
  perHundred: { original: null, copy: null },
  tests: { effect: null, return: null },
  reports: 0,
  pairs: [],
};

describe("every change", () => {
  it("counts what is ready to judge, and lists it first", () => {
    expect(text(every(judged))).toContain("2 of 4 ready to judge");
    expect(inOrder(judged.changes).map((c) => c.status !== "pending")).toEqual([true, true, false, false]);
    expect(leadWords({ needed: 70, changes: [{ ...none, status: "fail" }, { ...none, status: "pass" }, none] })).toContain(
      "1 passed, 1 did not",
    );
    expect(leadWords(early)).toBe("Each is judged from 70 reports on. The furthest has 6.");
    expect(leadWords({ needed: 70, changes: [none] })).toContain("None has seen one yet.");
  });

  it("colors a range only once it is judged and clear of zero", () => {
    const only = (over: Partial<EarningsChange>) => every({ ...judged, changes: [{ ...arm(judged, FILTER), ...over }] });
    const tone = (s: string) => /rg-range ([a-z-]*)/.exec(s)![1];
    expect(tone(only({ interval: [5, 90], status: "pass" }))).toBe("is-worthless");
    expect(tone(only({ interval: [-90, -5], status: "fail" }))).toBe("is-stopped");
    expect(tone(only({ interval: [-5, 90], status: "pass" }))).toBe("");
    expect(tone(only({ interval: [5, 90], status: "pending" }))).toBe("");
  });

  it("draws no range and no figure before a pair has closed", () => {
    const out = every({ ...early, changes: [none] });
    expect(text(out)).toContain("no closed pair");
    expect(text(out)).toContain("0 pairs");
    expect(out).not.toContain("rg-range");
    expect(text(out)).not.toContain("$0.00");
  });

  it("says why when the module could not be read", () => {
    expect(text(every({ ...early, changes: [], error: "not installed" }))).toContain("not installed");
  });

  it("names each state", () => {
    const word = (over: Partial<EarningsChange>) => stateOf({ ...none, ...over }).word;
    expect([word({}), word({ reports: 9 }), word({ reports: 10 }), word({ status: "pass" }), word({ status: "fail" })]).toEqual([
      "no report yet",
      "too early",
      "collecting",
      "passed",
      "did not pass",
    ]);
  });
});

describe("one change", () => {
  it("adds the changed and the same pairs to the difference", () => {
    const c = arm(judged, FILTER);
    const out = text(html(<OneCard c={c} needed={70} />));
    expect(out).toContain(
      `Trades it left out (${c.changed.pairs}) ${fmtUsd(c.changed.difference)} Trades both took (${c.same.pairs}) ${fmtUsd(c.same.difference)} All closed pairs (${c.pairs.length}) ${fmtUsd(c.difference!)}`,
    );
    expect(out).toContain(`the iron condor netted ${fmtUsd(c.originals!)} on all ${c.changed.pairs}`);
  });

  it("answers yes or no only once judged", () => {
    const c = { ...arm(judged, BREAKEVEN), tests: { effect: true, return: false } };
    const answers = (s: string) => [...s.matchAll(/>(yes|no|judged at 70)</g)].map((m) => m[1]);
    expect(answers(html(<OneCard c={{ ...c, status: "fail" }} needed={70} />))).toEqual(["yes", "no"]);
    expect(answers(html(<OneCard c={{ ...c, status: "pending" }} needed={70} />))).toEqual(["judged at 70", "judged at 70"]);
  });

  it("claims no result before a pair has closed", () => {
    const out = text(html(<OneCard c={none} needed={70} />));
    expect(out).toContain("None closed yet");
    expect(out).toContain("it has changed none yet");
    expect(out).toContain("n/r here, n/r for the iron condor");
  });

  it("lists the rules from the settings, the one that differs marked, n/r where they do not say", () => {
    const differ = (name: string) =>
      ruleRows(arm(judged, name))
        .filter((r) => r.differs)
        .map((r) => r.label);
    expect([differ(FILTER), differ(BREAKEVEN), differ(HOLD)]).toEqual([["Who is entered"], ["Falls back to breakeven"], ["Held at most"]]);
    const c = { ...arm(judged, FILTER), rules: { targetPct: 35, stopPct: null, widthPct: null, sessions: 4, firstMorning: false } };
    const out = text(html(<OneCard c={c} needed={70} />));
    expect(out).toContain("Takes profit at 35% of the credit the same");
    expect(out).toContain("Stops at n/r the same");
    expect(out).not.toContain("first morning");
    expect(text(html(<OneCard c={arm(judged, FILTER)} needed={70} />))).toContain("Losing on the first morning closes the same");
    expect(out).toContain("Held at most 4 sessions the same");
    expect(ruleRows(arm(judged, HOLD)).at(-1)).toMatchObject({ original: "to its expiration day", copy: "3 sessions" });
  });
});

describe("the pairs", () => {
  const c = arm(judged, BREAKEVEN);
  const out = html(<PairsCard c={c} />);

  it("lists the first six it changed, then the rest, the same ones and the total", () => {
    expect(out.match(/ec-name/g)).toHaveLength(6);
    expect(text(out)).toContain(
      `${c.rest.pairs} more it changed › ${fmtUsd(c.rest.difference)} ${c.same.pairs} pairs its rule did not act on ${fmtUsd(c.same.difference)} All ${c.pairs.length} closed pairs ${fmtUsd(c.difference!)}`,
    );
  });

  it("gives a left-out trade no reason and nothing made", () => {
    expect(text(html(<PairsCard c={arm(judged, FILTER)} />))).toContain("not entered $0.00");
    expect(text(out)).toContain("at breakeven");
  });

  it("says when there is none", () => {
    expect(text(html(<PairsCard c={none} />))).toContain("no pair has closed on both sides yet");
  });
});

describe("the ended trials", () => {
  it("are named in words, with their own net and a retired strategy marked", () => {
    expect(trialWords({ arm: "advised:pead-gate-off:iron_fly", strategy: "iron_fly" })).toBe("No first-morning loss exit, iron fly");
    expect(trialWords({ arm: "advised:other-idea:iron_fly", strategy: "iron_fly" })).toBe("Other idea, iron fly");
    const [t] = judged.trials;
    const out = text(html(<TrialsCard x={{ ...judged, trials: [{ ...t!, retired: true }] }} />));
    expect(out).toContain(fmtUsd(t!.net));
    expect(out).toContain("retired");
    expect(text(html(<TrialsCard x={{ ...judged, trials: [] }} />))).toContain("no trial has ended");
  });
});

describe("the page", () => {
  const page = (at: string) => {
    const client = new QueryClient();
    client.setQueryData(["earnings-changes"], judged);
    return text(html(<EarningsChanges />, client, at));
  };
  it("opens on a judged change, or the one the address names", () => {
    expect(page("/earnings/changes")).toContain("What does the filter change, and did it help?");
    expect(page(`/earnings/changes?change=${HOLD}`)).toContain("What does the 3-session rule change, and has it helped so far?");
    expect(page("/earnings/changes?change=gone")).toContain("What does the filter change");
  });
});
