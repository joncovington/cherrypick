import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { BuilderSchema, BuilderToday } from "@console/shared";
import FIXTURE from "./fixtures/builderSchema.json";
import { numberProblem } from "../src/pages/Builder/BuilderField";
import { LegFields, parseValue, showValue, strikeTypes, withKey } from "../src/pages/Builder/BuilderFields";
import { BuilderForm, LegList, type Strategy } from "../src/pages/Builder/BuilderForm";
import { at, cut, plain, rangeTemplate, say, setAt, valueWords, without } from "../src/pages/Builder/sentence";
import { automationWords, blockWords, exitEntries } from "../src/pages/Builder/specWords";
import { filterItems, keptOnKindChange } from "../src/pages/Builder/lines";
import { legText, TodayView } from "../src/pages/Builder/BuilderToday";
import { SECTION_HELP } from "../src/pages/Builder/BuilderHelp";
import { holdsCloseSnapshot } from "../src/pages/Builder/builderTips";
import { presetSuits } from "../src/pages/Builder/presets";
import { exitFits, exitStart, readings, unshown } from "../src/pages/Builder/FiltersExits";

const html = (el: React.ReactElement) => renderToString(el).replace(/<!--\s*-->/g, "");

/** The automations module's own schema (`cli builder-schema` as of 2026-11-20). */
const SCHEMA = FIXTURE as unknown as BuilderSchema;
const W = SCHEMA.words!;

const IC = {
  symbol: "SPY",
  expiry: { kind: "between", min: 40, max: 50 },
  entry: {
    kind: "trigger",
    bar_minutes: 5,
    trigger: {
      signal: {
        kind: "cross",
        a: { name: "rsi", n: 2 },
        b: 10,
        direction: "below",
        seed: true,
        only_when: [{ kind: "cross", a: { name: "close" }, b: { name: "sma", n: 200 }, direction: "above", seed: true }],
      },
      window: { open: "15:50", close: "15:59" },
      within: null,
    },
  },
  weekdays: [0, 1, 2, 3, 4],
  skip_events: { labels: ["FOMC"] },
  legs: [
    { name: "L1", action: "STO", qty: 1, side: "put", strike: { rule: "delta", target: 0.16 } },
    { name: "L2", action: "STO", qty: 1, side: "call", strike: { rule: "delta", target: 0.16 } },
    { name: "L3", action: "BTO", qty: 1, side: "put", strike: { rule: "from_leg", leg: "L1", points: -10 } },
    { name: "L4", action: "BTO", qty: 1, side: "call", strike: { rule: "from_leg", leg: "L2", points: 10 } },
  ],
  gates: [{ gate: "vix_level", min: 14, max: 30 }],
  exit: { close_at_dte: 21, stop_credit_multiple: 1, profit_target_pct: 50 },
  size: { contracts: 1 },
  limits: { max_open: 3, per_day: 1 },
};
const STRATEGY: Strategy = {
  name: "iron_condor",
  settings: { direction: "short", dte: 45, expiries: "monthly", place_by: "delta", target: 0.16, width: 10 },
  legs: JSON.stringify(IC.legs),
};
const NO_PAYOFF = { empty: false, data: null, stale: false, last: null };

function form(p: {
  spec?: Record<string, unknown>;
  step?: "trade" | "entry" | "filters" | "exits" | "size";
  today?: BuilderToday;
  strategy?: Strategy | null;
  labels?: Record<string, "backtested" | "changed" | "not_backtested">;
  schema?: BuilderSchema;
  kind?: "credit" | "debit" | null;
}) {
  return html(
    <BuilderForm
      groupAllocation={null}
      schema={p.schema ?? SCHEMA}
      spec={p.spec ?? IC}
      labels={p.labels ?? {}}
      onChange={() => {}}
      step={p.step ?? "trade"}
      onStep={() => {}}
      today={p.today}
      strategy={p.strategy === undefined ? STRATEGY : p.strategy}
      setStrategy={() => {}}
      preset={null}
      setPreset={() => {}}
      payoff={
        p.kind === undefined ? NO_PAYOFF : { ...NO_PAYOFF, last: { name: "x", symbol: "SPY", state: "not_placed", entry_kind: p.kind } }
      }
    />,
  );
}

describe("a sentence", () => {
  it("cuts a template into its words and its slots", () => {
    expect(cut("at {at} ET, within {within} minutes")).toEqual([
      { text: "at " },
      { slot: "at" },
      { text: " ET, within " },
      { slot: "within" },
      { text: " minutes" },
    ]);
    expect(cut("{trailing_stop.dollars}")).toEqual([{ slot: "trailing_stop.dollars" }]);
  });

  it("drops a phrase the line already shows beside it, only at a word's end", () => {
    expect(without("Enter at {at} ET", "Enter")).toBe("at {at} ET");
    expect(without("Expiring between {min} and {max} days out", "Expiring", "Between")).toBe("{min} and {max} days out");
    expect(without("atleast {days}", "at")).toBe("atleast {days}");
    expect(without("when {signal}, between {window.open}", "when {signal},", "between")).toBe("{window.open}");
  });

  it("reads a value in its own words: a flag, a null, a number phrase, an option, a list", () => {
    const w = W.trigger["signal"];
    expect(valueWords(w, "within", null)).toBe("any time before the window closes");
    expect(valueWords(w, "within", 5)).toBe("within 5 minutes of the firing");
    expect(valueWords(W.limits["one_per_expiry"], "one_per_expiry", true)).toBe("one position per expiry");
    expect(valueWords(W.signals["change"], "from", "prior_close")).toBe("the previous close");
    expect(valueWords(undefined, "x", "first_bar_close")).toBe("first bar close");
  });

  it("reads a filter's min and max as one band, either side alone", () => {
    expect(rangeTemplate(W.range, { min: 1, max: 2 })).toBe(W.range.both);
    expect(rangeTemplate(W.range, { min: 1 })).toBe(W.range.min);
    expect(rangeTemplate(W.range, { max: 2 })).toBe(W.range.max);
    expect(rangeTemplate(W.range, {})).toBeNull();
    expect(plain(say(W.gates["vix_level"]!.sentence, { min: 14 }, W.gates["vix_level"], { range: W.range }))).toBe("VIX is at least 14");
  });

  it("marks a slot with no value, and reads and writes a nested key", () => {
    expect(say("at {at} ET", {}, undefined)).toEqual([{ t: "at " }, { t: "…", v: true }, { t: " ET" }]);
    expect(at({ window: { open: "09:45" } }, "window.open")).toBe("09:45");
    expect(setAt({ window: { open: "09:45" } }, "window.close", "10:00")).toEqual({ window: { open: "09:45", close: "10:00" } });
    expect(setAt({ window: { open: "09:45" } }, "window.open", undefined)).toEqual({});
  });
});

describe("the automation in words", () => {
  const said = automationWords(W, SCHEMA, IC, STRATEGY);
  const p = plain(said.paragraph);

  it("says the trade by its strategy, its expiry run on", () => {
    expect(
      p.startsWith(
        "Sell an iron condor on SPY with short strikes at 0.16 delta and wings 10 points wide, expiring between 40 and 50 days out, the nearest.",
      ),
    ).toBe(true);
  });

  it("says the entry with its indicators, its window and its condition", () => {
    expect(p).toContain(
      "Enter when RSI(2) crosses below 10, between 15:50 and 15:59 ET, entering any time before the window closes, only while the close crosses above the 200-bar simple average holds",
    );
  });

  it("says the filters, the exits in the module's order, the size and the limits", () => {
    expect(p).toContain(", if VIX is between 14 and 30.");
    expect(p).toContain("Take profit at 50% of the most it can make; stop at a loss of 1× the credit; close with 21 days left.");
    expect(p).toContain("Trade 1 contract each time, at most 3 open at once, at most 1 a day.");
    expect(plain(automationWords(W, SCHEMA, { ...IC, size: { contracts: 2 } }, STRATEGY).size)).toBe("Trade 2 contracts each time");
    expect(p).toContain("Skips Fed decision (FOMC).");
  });

  it("marks every value the person set", () => {
    const marked = said.paragraph.filter((s) => s.v).map((s) => s.t);
    for (const v of ["SPY", "0.16", "10", "40", "50", "15:50", "50", "1", "21", "3"]) expect(marked).toContain(v);
  });

  it("says each leg by its strike rule when no strategy filled them", () => {
    const t = plain(automationWords(W, SCHEMA, IC, null).trade);
    expect(t).toContain(
      "Any legs on SPY: sell 1 put at 0.16 delta; sell 1 call at 0.16 delta; buy 1 put 10 points below the sold put; buy 1 call 10 points above",
    );
  });

  it("leads the legs with the name the module has for them, in place of any legs", () => {
    expect(plain(automationWords(W, SCHEMA, IC, null, "Iron condor").trade)).toMatch(/^Iron condor on SPY: sell 1 put at 0\.16 delta;/);
  });

  it("gives Groups one line a block in the same words", () => {
    const b = blockWords(W, SCHEMA, IC);
    expect(b.gates).toBe("VIX is between 14 and 30");
    expect(blockWords(W, SCHEMA, { ...IC, gates: [{ gate: "rsi", max: 30 }] }).gates).toBe("RSI(14) is at most 30");
    expect(b.exit).toBe("Take profit at 50% of the most it can make; stop at a loss of 1× the credit; close with 21 days left");
    expect(blockWords(W, SCHEMA, { ...IC, gates: [], exit: {} }).exit).toBe("None: held to expiry.");
  });
});

describe("the one-page form", () => {
  it("lists the five steps in order, each with what it says now and a change since its backtest", () => {
    const out = form({ labels: { structure: "backtested", gates: "changed" } });
    const steps = out.slice(out.indexOf('aria-label="Steps"'), out.indexOf("</ol>"));
    expect([...steps.matchAll(/<b>([^<]+)<\/b>/g)].map((m) => m[1])).toEqual(["Trade", "Entry", "Filters", "Exits", "Size and limits"]);
    expect(steps).toContain("<small>Iron condor on SPY, expiring between 40 and 50 days out, the nearest</small>");
    expect(steps).toContain('<small>1 rule</small><small class="is-changed">');
    expect(out).toMatch(/id="bld-step-trade"[\s\S]*?>backtested</);
  });

  it("opens one step, keeps the others out of sight, and walks back and on", () => {
    const out = form({ step: "entry" });
    expect(out.match(/aria-current="step"/g)).toHaveLength(1);
    expect(out).toMatch(/aria-current="step" aria-label="Entry"/);
    expect(out.match(/bld-off/g)).toHaveLength(4);
    expect(out).toContain("Back: Trade");
    expect(out).toContain("Next: Filters");
  });

  it("draws a card for each strategy, the chosen one pressed and one it cannot build switched off", () => {
    const out = form({});
    const cards = out.slice(out.indexOf('aria-label="Strategies"'), out.indexOf("Trade on"));
    expect(cards.match(/<button/g)).toHaveLength(Object.keys(SCHEMA.strategy!.strategies).length);
    expect(cards).toMatch(/class="bld-tile is-on" aria-pressed="true"[^>]*>(?:(?!<button).)*Iron condor/);
    expect(cards).toMatch(/disabled="" title="Not available yet: [^"]+"/);
    expect(cards.lastIndexOf("Custom")).toBeGreaterThan(cards.indexOf("Calendar"));
  });

  it("draws a row for each strategy setting, in the module's words", () => {
    const out = form({});
    expect(out).toMatch(
      /<span class="b-lead">Side<\/span><select id="t-direction" class="ctl" aria-label="direction">.*<option value="short" selected="">Sell<\/option><option value="long">Buy<\/option>/,
    );
    expect(out).toContain('<input id="t-symbol" class="ctl" style="width:76px" aria-label="symbol" value="SPY"/>');
    expect(out).toMatch(/<span class="b-lead">Strikes<\/span><span class="word">at<\/span><input id="t-target"/);
    expect(out).toMatch(/<span class="b-lead">Wings<\/span><input id="t-width"/);
  });

  it("draws the strategy's one sentence for a module that sends no rows", () => {
    const out = form({ schema: { ...SCHEMA, words: { ...W, strategy_rows: undefined } } });
    expect(out).toMatch(/<span class="word">with short strikes at<\/span><input id="t-target"/);
  });

  it("takes the strategy's rows away once the legs are edited, and offers to rebuild", () => {
    const out = form({ strategy: { ...STRATEGY, legs: "[]" } });
    expect(out).toContain("You changed the legs Iron condor made.");
    expect(out).toContain("Rebuild from Iron condor");
    expect(out).not.toContain('id="t-direction"');
    // Nor does its step go on naming it.
    expect(out).toContain("<small>4 legs on SPY, ");
  });

  it("puts the expiry rule's kind beside its lead and its values in the line", () => {
    const out = form({});
    expect(out).toMatch(
      /<span class="b-lead">Expires<\/span><select class="ctl" aria-label="expiry rule">.*<option value="between" selected="">Between<\/option>/,
    );
    expect(out).toContain(
      '<input id="t-exp-min" class="ctl" style="width:56px" type="number" inputMode="numeric" step="1" min="0" aria-label="min" value="40"/>',
    );
    // Unset, the engine's default is shown chosen, once.
    expect(out).toContain(
      '<select id="t-exp-prefer" class="ctl" aria-label="prefer"><option value="first" selected="">nearest</option><option value="last">farthest</option></select>',
    );
  });

  it("shows the weekdays as pressed buttons and the skipped events as tags by name", () => {
    const out = form({ spec: { ...IC, weekdays: [0, 2] } });
    expect(out).toContain(
      '<button type="button" class="b-day is-on" aria-pressed="true">Mon</button><button type="button" class="b-day" aria-pressed="false">Tue</button>',
    );
    expect(out).toMatch(
      /<span class="b-tag" title="[^"]+">Fed decision \(FOMC\)<button type="button" aria-label="Stop skipping Fed decision \(FOMC\)">×<\/button><\/span>/,
    );
    expect(out).toMatch(/<option value="" selected="">\+ Add an event<\/option>.*<option value="NFP">/);
    expect(out).not.toMatch(/aria-label="Add an event to skip".*<option value="FOMC">/);
  });

  it("says each leg as a plain line until Edit each leg", () => {
    const out = form({});
    expect(out).toContain('<span class="is-sold">Sell</span><b>1 put, at 0.16 delta</b>');
    expect(out).toMatch(/<span class="is-bought">Buy<\/span><b[^>]*>1 put, 10 points below the sold put<\/b>/);
    expect(out).toContain(">Edit each leg</button>");
    expect(out).not.toContain('id="f-leg-0-action"');
  });

  it("gives each leg the strike it lands on, and none while that is for an earlier edit", () => {
    const data = {
      name: "x",
      symbol: "SPY",
      state: "placed" as const,
      source: { kind: "live" as const, at: "2030-01-02T10:00" },
      legs: [{ name: "L1", right: "P", side: -1, strike: 480, offset: -20 }],
    };
    const legs = (stale: boolean) => html(<LegList W={W} legs={IC.legs} payoff={{ empty: false, data, stale, last: data }} />);
    expect(legs(false)).toContain('<span class="num">480 <small>now</small></span>');
    expect(legs(true)).not.toContain("480");
  });

  it("opens straight into editing for an automation with no legs", () => {
    const out = form({ spec: { ...IC, legs: [] }, strategy: null });
    expect(out).toContain(">Done</button>");
    expect(out).toContain("+ Add leg (L1)");
    expect(out).toContain("<b>Custom</b>");
  });

  it("draws the entry as lines: how it enters, the signal, the window, each condition", () => {
    const out = form({ step: "entry" });
    expect(out).toMatch(/<select class="ctl" aria-label="how it enters">.*<option value="trigger" selected="">On a trigger<\/option>/);
    expect(out).toMatch(
      /<span class="b-lead">When<\/span><select class="ctl" aria-label="signal">.*<option value="cross" selected="">Crosses<\/option>/,
    );
    expect(out).toMatch(/<span class="b-pill"><select class="ctl" aria-label="indicator">.*<option value="rsi" selected="">RSI<\/option>/);
    expect(out).toMatch(/<span class="b-lead">Between<\/span><input id="e-window.open"[^>]*value="15:50"/);
    expect(out).toMatch(/<option value="null" selected="">any time before the window closes<\/option>/);
    expect(out.match(/<span class="b-lead">Only if<\/span>/g)?.length).toBe(1);
    expect(out).toContain("+ Add a condition");
  });

  it("marks the presets the strategy suits, and none for Custom legs", () => {
    const eps = SCHEMA.entry_presets!;
    expect(presetSuits(eps.entries["gap_fill"]!, STRATEGY)).toBe(true);
    expect(presetSuits(eps.entries["rsi_pullback"]!, STRATEGY)).toBe(false);
    expect(presetSuits(eps.entries["rsi_pullback"]!, { name: "vertical", settings: { direction: "short", right: "put" } })).toBe(true);
    expect(presetSuits(eps.entries["rsi_pullback"]!, { name: "vertical", settings: { direction: "short", right: "call" } })).toBe(false);
    expect(presetSuits(eps.entries["gap_fill"]!, null)).toBe(false);
    const out = form({ step: "entry" });
    const marked = [...out.matchAll(/>([^<>]+)<span class="b-fit">suits<\/span>/g)].map((m) => m[1]);
    expect(marked).toEqual(["Gap fill", "After an event"]);
    expect(form({ step: "entry", strategy: null })).not.toContain('class="b-fit"');
  });

  it("puts the rules a line leaves out under More options, and the whole entry under Edit as rule", () => {
    const out = form({ step: "entry" });
    expect(out).toContain('<span class="word">held for</span><input id="e-more-confirm"');
    expect(out).toMatch(/<input id="e-more-seed" type="checkbox" checked=""\/> carrying its reading across sessions/);
    expect(out).toMatch(/More options <span class="muted">\d set<\/span>/);
    expect(out).toContain('aria-label="the entry as JSON"');
  });

  it("names a time entry outside the one daily snapshot", () => {
    expect(form({ step: "entry", spec: { ...IC, entry: { kind: "time", at: "10:00" } } })).toContain("misses the 15:59 chain");
    expect(form({ step: "entry", spec: { ...IC, entry: { kind: "time", at: "15:55" } } })).not.toContain("misses the 15:59 chain");
    expect(holdsCloseSnapshot({ kind: "time", at: "15:55" })).toBe(true);
  });

  it("draws the size and the limits as lines", () => {
    const out = form({ step: "size" });
    expect(out).toMatch(
      /<select class="ctl" aria-label="size by"><option value="contracts" selected="">Contracts<\/option><option value="max_risk">Risk budget<\/option>/,
    );
    expect(out).toContain(
      '<input id="s-contracts" class="ctl" style="width:72px" type="number" inputMode="numeric" step="1" min="1" aria-label="contracts" value="1"/>',
    );
    expect(out).toMatch(/<span class="word">at most<\/span><input id="s-max_open"[^>]*value="3"\/><span class="word">open at once<\/span>/);
    expect(out).toContain("+ <!-- -->Step after a run".replace("<!-- -->", ""));
  });

  it("says so, rather than drawing fields, for a module that sends no words", () => {
    expect(form({ schema: { ...SCHEMA, words: undefined } })).toContain("sends no words for the form");
  });

  it("puts a ? on each step, opening its own help", () => {
    const out = form({});
    for (const t of ["1. Trade", "2. Entry", "3. Filters", "4. Exits", "5. Size and limits"])
      expect(out).toMatch(new RegExp(`aria-label="[^"]*${t}`));
  });
});

describe("the filters", () => {
  it("draws each gate as its line, its band as one, and lists the rest to add by group", () => {
    const out = form({
      step: "filters",
      spec: {
        ...IC,
        gates: [
          { gate: "vix_level", min: 14, max: 30 },
          { gate: "rsi", max: 30 },
          { gate: "mid_price", min: 0.5 },
        ],
      },
    });
    expect(out).toMatch(
      /VIX level<\/b><div class="bld-filter-say"><span class="word">VIX is<\/span><span class="word">between<\/span><input id="g-0-min"[^>]*value="14"\/>/,
    );
    expect(out).toMatch(/<input id="g-1-min"[^>]*aria-label="at least" value=""\/>/);
    expect(out).toMatch(/<input id="g-1-bars"[^>]*placeholder="5"/);
    expect(out).toContain('aria-label="Remove filter VIX level"');
    expect(out).toContain('aria-label="Find a filter"');
    expect(out.match(/class="b-pitem"/g)).toHaveLength(SCHEMA.gates.length);
  });

  it("puts what the engine read beside its filter, and the nth read of a name on its nth filter", () => {
    const gates = [
      { gate: "vix_level", max: 30 },
      { gate: "rsi", max: 30 },
      { gate: "vix_level", min: 20 },
    ];
    const check = (c: string, passed: boolean, read: string) => ({ check: `gate:${c}`, passed, value: 1, label: c, read });
    const today: BuilderToday = {
      name: "x",
      state: "would_skip",
      checks: [check("vix_level", true, "17.7"), check("vix_level", false, "17.8")],
    };
    expect(readings(gates, today).map((c) => c?.read)).toEqual(["17.7", undefined, "17.8"]);
    expect(readings(gates, null)).toEqual([undefined, undefined, undefined]);
    const out = form({ step: "filters", spec: { ...IC, gates }, today });
    expect(out).toMatch(/class="chip chip-ok"[^>]*>17\.7 now</);
    expect(out).toMatch(/class="chip chip-warn"[^>]*>17\.8 now</);
  });

  it("says so when there are none", () => {
    expect(form({ step: "filters", spec: { ...IC, gates: undefined } })).toContain("No filters: every day the entry allows is entered.");
  });
});

describe("the exits", () => {
  it("names the starting set the exits are, Custom otherwise", () => {
    expect(exitStart(SCHEMA, { ...SCHEMA.credit_rules })).toBe("credit_rules");
    expect(exitStart(SCHEMA, {})).toBe("hold");
    expect(exitStart(SCHEMA, { profit_target_pct: 50 })).toBeNull();
    const out = form({ step: "exits", spec: { ...IC, exit: { ...SCHEMA.credit_rules } }, kind: "credit" });
    expect(out).toMatch(/class="b-start is-on" aria-pressed="true"[^>]*>Credit-trade rules<\/button>/);
    expect(out).toContain("this trade enters for a credit");
  });

  it("gives profit, loss, time and events a row each, every exit set as its line", () => {
    const out = form({
      step: "exits",
      spec: { ...IC, exit: { profit_target_pct: 50, stop_credit_multiple: 1, stop_dollars: 400, close_at_dte: 21 } },
      kind: "credit",
    });
    const rows = [...out.matchAll(/aria-label="(\w+) exits"/g)].map((m) => m[1]);
    expect(rows).toEqual(["Profit", "Loss", "Time", "Events"]);
    expect(out).toMatch(
      /<span class="word">Take profit at<\/span><input id="x-profit_target_pct"[^>]*value="50"\/><span class="word">% of the most it can make<\/span>/,
    );
    // Two stops at once, the first reached closes it.
    expect(out).toContain('aria-label="Remove Stop loss, credit trades"');
    expect(out).toContain('aria-label="Remove Stop loss in dollars"');
    expect(out).toMatch(/aria-label="Add a profit exit"><option value="" selected="">\+ Add another<\/option>/);
    // Both stops a credit trade can fire are set, so the loss row offers no more.
    expect(out).not.toContain('aria-label="Add a loss exit"');
    expect(out).toMatch(/role="switch" class="b-sw" aria-checked="false" aria-label="Events exits"/);
  });

  it("offers only the stop the trade can fire", () => {
    expect(exitFits("stop_debit_pct", "credit")).toBe(false);
    expect(exitFits("profit_debit_pct", "credit")).toBe(false);
    expect(exitFits("profit_debit_pct", "debit")).toBe(true);
    expect(exitFits("stop_credit_multiple", "debit")).toBe(false);
    expect(exitFits("stop_credit_multiple", null) && exitFits("stop_debit_pct", undefined)).toBe(true);
    const credit = form({ step: "exits", spec: { ...IC, exit: {} }, kind: "credit" });
    expect(credit).not.toContain('<option value="stop_debit_pct"');
    expect(credit).toContain('<option value="stop_credit_multiple"');
    const debit = form({ step: "exits", spec: { ...IC, exit: {} }, kind: "debit" });
    expect(debit).not.toContain('<option value="stop_credit_multiple"');
    expect(debit).not.toContain(">Credit-trade rules</button>");
  });

  it("offers a holding period in the time row and draws it as a whole number of sessions", () => {
    // The fixture predates the exit: lay the module's own entry for it over a copy.
    const schema = {
      ...SCHEMA,
      exits: [...SCHEMA.exits, "hold_sessions"],
      types: { ...SCHEMA.types, exit: { ...SCHEMA.types.exit, hold_sessions: { type: "int", min: 1 } } },
      words: {
        ...W,
        exits: {
          ...W.exits,
          hold_sessions: {
            label: "Sessions held",
            group: "Time",
            about: "Close at the close of the Nth trading session after the entry session.",
            sentence: "Close at the close {hold_sessions} sessions after entry",
          },
        },
      },
    } as unknown as BuilderSchema;
    const offered = form({ step: "exits", spec: { ...IC, exit: {} }, schema });
    expect(offered).toMatch(/aria-label="Add a time exit">.*<option value="hold_sessions" title="[^"]*">Sessions held<\/option>/);
    const set = form({ step: "exits", spec: { ...IC, exit: { hold_sessions: 5 } }, schema });
    expect(set).toMatch(
      /<span class="word">Close at the close<\/span><input id="x-hold_sessions"[^>]*value="5"\/><span class="word">sessions after entry<\/span>/,
    );
  });

  it("draws a roll's exits as tags by the words of the exits they replace, and its days as a whole number", () => {
    // The fixture predates the roll (#1980): lay the module's own entry for it over a copy.
    const schema = {
      ...SCHEMA,
      exits: [...SCHEMA.exits, "roll"],
      roll_on: { dte: "close_at_dte", time: "close_before_expiry_min" },
      types: { ...SCHEMA.types, exit: { ...SCHEMA.types.exit, roll: { type: "json" } } },
      words: {
        ...W,
        exits: {
          ...W.exits,
          roll: {
            label: "Roll the short",
            group: "Time",
            about: "Keep the far leg and sell the near legs again.",
            sentence: "Roll the short on {roll.on}, keeping the long until {roll.far_min_dte} days are left",
          },
        },
        exit_parts: { ...W.exit_parts, roll: { on: true, far_min_dte: true } },
      },
    } as unknown as BuilderSchema;
    const spec = { ...IC, exit: { close_at_dte: 21, roll: { on: ["dte"], far_min_dte: 60 } } };
    const out = form({ step: "exits", spec, schema });
    expect(out).toContain('<span class="b-tag">Days left<button type="button" aria-label="Stop rolling on Days left">');
    expect(out).toMatch(/aria-label="Add an exit to roll on">.*<option value="time">Before the expiry&#x27;s close<\/option>/);
    expect(out).not.toMatch(/aria-label="Add an exit to roll on">.*<option value="dte">/);
    expect(out).toMatch(/<input id="x-roll-far_min_dte"[^>]*value="60"/);
    const line = exitEntries(schema.words!, schema, spec.exit).find(([k]) => k === "roll")![1];
    expect(line.map((x) => x.t).join("")).toBe("Roll the short on Days left, keeping the long until 60 days are left");
  });

  it("draws an event exit's minutes and its events as tags", () => {
    const out = form({ step: "exits", spec: { ...IC, exit: { avoid_events: { labels: ["FOMC"] } } } });
    expect(out).toMatch(/<span class="word">Close<\/span><input id="x-avoid_events-before_close_min"[^>]*placeholder="60"/);
    expect(out).toMatch(
      /<span class="b-tag">Fed decision \(FOMC\)<button type="button" aria-label="Stop closing ahead of Fed decision \(FOMC\)">/,
    );
  });

  it("closes Edit as rule when the lines show it all, and opens it naming what they cannot", () => {
    expect(unshown(W, { profit_target_pct: 50, trailing_stop: { dollars: 50, activate_dollars: 100 } })).toEqual([]);
    expect(unshown(W, { trailing_stop: { dollars: 50, step: 5 }, hedge: true })).toEqual(["trailing_stop.step", "hedge"]);
    const shut = form({ step: "exits", spec: { ...IC, exit: { profit_target_pct: 50 } } });
    expect(shut).toContain("the lines above show all of this rule");
    const open = form({ step: "exits", spec: { ...IC, exit: { trailing_stop: { dollars: 50, step: 5 } } } });
    expect(open).toMatch(/<details class="b-more" open=""><summary>Edit as rule <span class="muted">opened by itself/);
    expect(open).toContain("This rule also sets <code>trailing_stop.step</code>");
  });

  it("offers a candle only the keys its pattern takes", () => {
    const more = {
      body_pct: "its body at most {body_pct}% of its range",
      penetration: "the last bar closing {penetration} of the first body past the first close",
    };
    const schema = {
      ...SCHEMA,
      candle_params: { doji: ["body_pct"], morning_star: ["penetration"] },
      words: { ...W, signals: { ...W.signals, candle: { ...W.signals["candle"]!, more } } },
    } as BuilderSchema;
    const withCandle = (signal: Record<string, unknown>) => ({
      ...IC,
      entry: { ...IC.entry, trigger: { ...IC.entry.trigger, signal } },
    });
    const star = form({ schema, step: "entry", spec: withCandle({ kind: "candle", pattern: "morning_star" }) });
    expect(star).toContain("of the first body past the first close");
    expect(star).not.toContain("% of its range");
    const doji = form({ schema, step: "entry", spec: withCandle({ kind: "candle", pattern: "doji" }) });
    expect(doji).toContain("% of its range");
    expect(doji).not.toContain("of the first body past the first close");
    // A key left from the pattern before stays in view, so it can be cleared.
    const left = form({
      schema,
      step: "entry",
      spec: withCandle({ kind: "candle", pattern: "morning_star", penetration: 0.3, body_pct: 10 }),
    });
    expect(left).toContain("% of its range");
  });

  it("gives a condition bars of its own width, and says them", () => {
    const schema = {
      ...SCHEMA,
      filter_rules: ["bar_minutes"],
      types: {
        ...SCHEMA.types!,
        signals: { ...SCHEMA.types!.signals, filter_rules: { bar_minutes: { type: "int", min: 1, required: false } } },
      },
      words: { ...W, filter_rules: { bar_minutes: { label: "Its own bars", sentence: "on {bar_minutes}-minute bars" } } },
    } as BuilderSchema;
    const sig = IC.entry.trigger.signal;
    const wide = { ...sig.only_when[0]!, bar_minutes: 15 };
    const spec = { ...IC, entry: { ...IC.entry, trigger: { ...IC.entry.trigger, signal: { ...sig, only_when: [wide] } } } };
    const out = form({ schema, step: "entry", spec });
    expect(out).toMatch(/<input id="e-only-0-more-bar_minutes"[^>]*value="15"/);
    expect(out).toContain("-minute bars");
    const said = plain(automationWords(schema.words!, schema, spec, STRATEGY).entry);
    expect(said).toContain("only while the close crosses above the 200-bar simple average on 15-minute bars holds");
    // Without its own width the condition reads as before, and an older module's schema offers none.
    expect(plain(automationWords(schema.words!, schema, IC, STRATEGY).entry)).not.toContain("-minute bars");
    expect(form({ step: "entry" })).not.toContain("more-bar_minutes");
    // The width stays when the condition changes kind, and its line writes back to the condition.
    expect(keptOnKindChange(schema, wide)).toEqual({ bar_minutes: 15 });
    let written: Record<string, unknown> | undefined;
    filterItems(schema.words!, schema, wide, (next) => (written = next))[0]!.set(30);
    expect(written).toEqual({ ...wide, bar_minutes: 30 });
  });

  it("reads an indicator some bars back, a run of lows and IBS, and says them", () => {
    // The module's own words and types for the three (`words.py`, `fieldtypes.signal_types`).
    const ago = {
      label: "Bars ago",
      sentence: "as it stood {ago}",
      values: { ago: { "1": "a bar earlier", n: "{ago} bars earlier" } },
    };
    const run = {
      label: "Bars in a row",
      group: "Price",
      sentence: "the {price} moves {direction} {n} bars in a row",
      more: { seed: "{seed}" },
      values: { ...W.signals["consecutive"]!.values, price: { close: "close", open: "open", high: "high", low: "low" } },
      start: { seed: true },
    };
    const price = { type: "enum", options: ["close", "open", "high", "low"], required: false, default: "close" };
    const schema = {
      ...SCHEMA,
      sources: { ...SCHEMA.sources, ibs: [] },
      source_rules: ["ago"],
      types: {
        ...SCHEMA.types!,
        signals: {
          ...SCHEMA.types!.signals,
          kinds: { ...SCHEMA.types!.signals.kinds, consecutive: { ...SCHEMA.types!.signals.kinds["consecutive"], price } },
          source_rules: { ago: { type: "int", min: 1, required: false } },
        },
      },
      words: {
        ...W,
        signals: { ...W.signals, consecutive: run },
        sources: {
          ...W.sources,
          ibs: {
            label: "Internal bar strength (IBS)",
            group: "Oscillators",
            sentence: "the bar's IBS (where it closed in its range, 0 to 1)",
          },
        },
        source_rules: { ago },
      },
    } as BuilderSchema;
    const sig = IC.entry.trigger.signal;
    const lows = { kind: "consecutive", direction: "down", n: 3, price: "low", seed: true };
    const signal = {
      ...sig,
      a: { name: "rsi", n: 2, ago: 1 },
      only_when: [lows, { kind: "cross", a: { name: "ibs", ago: 3 }, b: 0.2, direction: "below", seed: true }],
    };
    const spec = { ...IC, entry: { ...IC.entry, trigger: { ...IC.entry.trigger, signal } } };
    const said = plain(automationWords(schema.words!, schema, spec, STRATEGY).entry);
    expect(said).toContain("RSI(2) as it stood a bar earlier crosses below 10");
    expect(said).toContain("the low moves down 3 bars in a row");
    expect(said).toContain("the bar's IBS (where it closed in its range, 0 to 1) as it stood 3 bars earlier crosses below 0.2");
    const out = form({ schema, step: "entry", spec });
    expect(out).toMatch(/<label class="b-src-rule">Bars ago <input id="[^"]*-ago"[^>]*value="1"/);
    expect(out).toMatch(/<option value="ibs"[^>]*>Internal bar strength \(IBS\)<\/option>/);
    // Unset, a run reads the close and offers the close chosen; an older module offers no bars-ago box.
    const closes = { ...spec, entry: { ...spec.entry, trigger: { ...spec.entry.trigger, signal: { ...lows, price: undefined } } } };
    expect(plain(automationWords(schema.words!, schema, closes, STRATEGY).entry)).toContain("the close moves down 3 bars in a row");
    expect(form({ step: "entry" })).not.toContain("b-src-rule");
  });

  it("draws a signal exit with the entry's own trigger lines", () => {
    const sig = {
      trigger: {
        signal: { kind: "cross", a: { name: "close" }, b: { name: "sma", n: 20 }, direction: "below", seed: true },
        window: { open: "09:45", close: "15:45" },
        within: null,
      },
      bar_minutes: 5,
    };
    const out = form({ step: "exits", spec: { ...IC, exit: { signal: sig } } });
    expect(out).toContain('<div class="b-exit-trigger">');
    expect(out).toMatch(/<input id="x-sig-window.open"[^>]*value="09:45"/);
    expect(out).toMatch(
      /<details class="b-more"><summary>More options <span class="muted">1<!-- --> set|<details class="b-more"><summary>More options <span class="muted">1 set/,
    );
  });
});

describe("the form's values", () => {
  it("types a field the way it shows: number, flag, JSON, text; blank removes the key", () => {
    expect(parseValue("0.35")).toBe(0.35);
    expect(parseValue("-20")).toBe(-20);
    expect(parseValue("true")).toBe(true);
    expect(parseValue("null")).toBe(null);
    expect(parseValue('{"points": -10}')).toEqual({ points: -10 });
    expect(parseValue("13:00")).toBe("13:00");
    expect(parseValue("  ")).toBeUndefined();
    expect(withKey({ a: 1, b: 2 }, "a", undefined)).toEqual({ b: 2 });
    expect(showValue({ points: -10 })).toBe('{"points":-10}');
  });

  it("refuses a number outside its bounds, in words", () => {
    expect(numberProblem({ type: "int", min: 1 }, "0")).toBe("at least 1");
    expect(numberProblem({ type: "int", min: 1 }, "1.5")).toBe("a whole number");
    expect(numberProblem({ type: "number", above: 0 }, "0")).toBe("more than 0");
    expect(numberProblem({ type: "number", above: 0, max: 4 }, "5")).toBe("at most 4");
    expect(numberProblem({ type: "int", min: 1, or: ["session"] }, "session")).toBeNull();
    expect(numberProblem({ type: "int", min: 1, or: ["session"] }, "x")).toBe("a whole number or session");
    expect(numberProblem({ type: "int", min: 1 }, "")).toBeNull();
  });
});

describe("editing the legs", () => {
  const old = {
    ...IC,
    legs: [
      { name: "short_put", right: "P", side: -1, strike: { rule: "delta", target: 0.35 } },
      { name: "long_put", right: "P", side: 1, strike: { rule: "from_leg", leg: "short_put", points: -20 } },
    ],
  };
  const out = html(<LegFields schema={SCHEMA} spec={old} onChange={() => {}} />);

  it("shows an older leg by its action and side in the page's words", () => {
    expect(out).toMatch(/id="f-leg-0-action"[^]*?value="sell" selected="">Sell to open</);
    expect(out).toMatch(/id="f-leg-1-action"[^]*?value="buy" selected="">Buy to open</);
    expect(out).toMatch(/id="f-leg-0-right"[^]*?value="put" selected="">Put</);
  });

  it("offers only the legs placed before this one for a leg reference, each in words", () => {
    expect(out).toContain(
      '<select id="f-leg-1-leg" class="builder-input" required="" aria-required="true"><option value="">choose…</option><option value="short_put" selected="">Short Put</option></select>',
    );
  });

  it("bounds a delta target at 1 and leaves premium's in dollars (#1570)", () => {
    expect(strikeTypes(SCHEMA.types, "delta")?.["target"]).toEqual({ type: "number", above: 0, max: 1 });
    expect(strikeTypes(SCHEMA.types, "premium")?.["target"]).toEqual({ type: "number", above: 0 });
    expect(strikeTypes(SCHEMA.types, "delta")?.["points"]).toEqual(SCHEMA.types?.strike["points"]);
    expect(out).toMatch(/<input id="f-leg-0-target"[^>]*max="1"/);
    expect(numberProblem(strikeTypes(SCHEMA.types, "delta")!["target"]!, "30")).toBe("at most 1");
  });

  it("offers the engine's default match when none is set", () => {
    expect(out).toContain('<option value="" selected="">default (nearest)</option>');
    expect(out).toContain('<option value="" selected="">default (exact)</option>');
  });
});

describe("would it enter now", () => {
  const base: BuilderToday = {
    name: "mine",
    state: "would_skip",
    window: ["10:00", "10:04"],
    in_window: true,
    at: "2026-11-17T10:02-05:00",
  };

  it("lists every check, the one that stops it, and the rules it never reached", () => {
    const out = html(
      <TodayView
        t={{
          ...base,
          reason: "gate:vix_level",
          words: "VIX is too high.",
          checks: [
            { check: "weekday", passed: true, value: 1, label: "Day", read: "Tuesday" },
            { check: "gate:vix_level", passed: false, value: 31.2, label: "VIX level", read: "31.2", needs: "at most 30" },
          ],
          rest: [{ label: "RSI", needs: "at most 30" }],
        }}
      />,
    );
    expect(out).toContain("<b>It would not enter now. VIX is too high.</b>");
    expect(out).toMatch(/Day<small>Tuesday<\/small><\/span><span class="chip chip-ok">passes</);
    expect(out).toMatch(/VIX level<small>31\.2, needs at most 30<\/small><\/span><span class="chip chip-warn">stops it</);
    expect(out).toMatch(/RSI<small>needs at most 30<\/small><\/span><span class="chip"[^>]*>not reached</);
    expect(out).toContain("Read at 10:02 AM; it may enter from 10:00 AM to 10:04 AM ET.");
  });

  it("shows the legs it would take in the order chain", () => {
    const entry = {
      expiry: "2026-11-17",
      quantity: 1,
      legs: [
        { name: "s", right: "P", side: -1, strike: 5900 },
        { name: "l", right: "P", side: 1, strike: 5880, expiry: "2026-12-18" },
      ],
      prices: { mid: 1.2 },
      max_loss: 18.8,
      max_profit: 1.2,
    };
    const out = html(<TodayView t={{ ...base, state: "would_enter", reason: "enter", checks: [], entry }} />);
    expect(out).toContain("STO 1 2026-11-17 5900P\nBTO 1 2026-12-18 5880P");
    expect(out).toContain("1 contract, a credit of $1.20 a share in the middle");
    // A ratio leg holds its own contracts for each one traded.
    expect(legText({ side: -2, strike: 5900, right: "P" }, 3, "2026-11-17")).toBe("STO 6 2026-11-17 5900P");
  });

  it("says why it could not decide, in the module's words", () => {
    const none = { ...base, state: "no_snapshot" as const, reason: "no_spot", detail: "SPX" };
    expect(html(<TodayView t={{ ...none, words: "no fresh SPX price" }} />)).toContain(
      "There are no prices to decide on: no fresh SPX price.",
    );
    expect(html(<TodayView t={none} />)).toContain("There are no prices to decide on: no_spot, SPX.");
  });
});

describe("the section help", () => {
  it("has a title and sections for every part of the page", () => {
    for (const key of ["underlying", "signal", "gates", "structure", "exits"]) {
      const h = SECTION_HELP[key]!;
      expect(h.title.length).toBeGreaterThan(5);
      expect(html(<>{h.body}</>)).toContain("<h4>");
    }
    expect(html(<>{SECTION_HELP["structure"]!.body}</>)).toContain("A sold leg needs a bid");
  });
});
