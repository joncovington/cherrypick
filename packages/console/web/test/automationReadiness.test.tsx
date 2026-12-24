import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { AutomationReadiness } from "@console/shared";
import { notReady, ReadinessChips, ReadinessCount, StartsReadiness } from "../src/pages/Automations/Readiness";

/**
 * The readiness chips: three per automation on its page (a finished explore run of it as saved, a
 * pinned reference, event coverage for its skip labels), folded to one count in a table row and
 * listed for each automation a save would start. They warn; nothing here can stop a save.
 */

const html = (el: React.ReactElement) => renderToString(el).replace(/<!--\s*-->/g, "");

const r = (
  over: Partial<{
    run: Partial<AutomationReadiness["run"]>;
    reference: Partial<AutomationReadiness["reference"]>;
    events: Partial<AutomationReadiness["events"]>;
  }> = {},
): AutomationReadiness => ({
  run: { state: "ready", run: "builder-mine-3001010900", generated_at: "3001010900", blocks: [], ...over.run },
  reference: { state: "pinned", run: "builder-mine-3001010900", ...over.reference },
  events: { state: "covered", labels: [{ label: "CPI", known: true, through: "2030-01-31" }], ...over.events },
});
const MISSING = r({
  run: { state: "none", run: null },
  reference: { state: "none", run: null },
  events: { state: "uncovered", labels: [{ label: "FOMC", known: false, through: null }] },
});

describe("the three chips", () => {
  it("all ready: three green chips, each card naming what it read", () => {
    const out = html(<ReadinessChips r={r()} />);
    expect(out.match(/chip chip-ok/g)).toHaveLength(3);
    expect(out).toContain("run finished");
    expect(out).toContain("reference pinned");
    expect(out).toContain("events covered");
    expect(out).toContain("builder-mine-3001010900");
    expect(out).toContain("CPI, through 2030-01-31");
    expect(out).not.toContain("chip-warn");
    expect(notReady(r())).toEqual([]);
  });

  it("all missing: three amber chips, and the card says it is only a warning", () => {
    const out = html(<ReadinessChips r={MISSING} />);
    expect(out.match(/chip chip-warn/g)).toHaveLength(3);
    expect(out).toContain("no finished run");
    expect(out).toContain("no reference pinned");
    expect(out).toContain("FOMC not covered today");
    expect(out).toContain("it can be switched on as it is");
    expect(notReady(MISSING)).toEqual(["no finished run", "no reference pinned", "FOMC not covered today"]);
  });

  it("a run of an earlier edit names the run and the blocks changed since", () => {
    const out = html(<ReadinessChips r={r({ run: { state: "earlier_edit", blocks: ["entry", "exit"] } })} />);
    expect(out).toContain("run is of an earlier edit");
    expect(out).toContain("entry, exit");
    expect(out).toContain("builder-mine-3001010900");
  });

  it("an automation a study backtested is ready without an explore run", () => {
    const out = html(<ReadinessChips r={r({ run: { state: "study", run: null } })} />);
    expect(out).toContain("tested by a study");
    expect(notReady(r({ run: { state: "study" } }))).toEqual([]);
  });

  it("what could not be read or is withheld is a plain chip: neither ready nor missing", () => {
    const out = html(
      <ReadinessChips r={r({ run: { state: "withheld" }, reference: { state: "unknown" }, events: { state: "unknown", labels: [] } })} />,
    );
    expect(out).toContain("run not shown");
    expect(out).toContain("reference unknown");
    expect(out).toContain("events unknown");
    expect(out).not.toContain("chip-warn");
    expect(out).not.toContain("chip-ok");
    expect(notReady(r({ run: { state: "withheld" }, reference: { state: "unknown" } }))).toEqual([]);
  });

  it("several labels uncovered are counted on the chip and listed in the card", () => {
    const labels = [
      { label: "FOMC", known: false, through: null },
      { label: "Sentiment", known: false, through: null },
      { label: "OPEX", known: true, through: null },
    ];
    const out = html(<ReadinessChips r={r({ events: { state: "uncovered", labels } })} />);
    expect(out).toContain("2 labels not covered today");
    expect(out).toContain("Sentiment");
  });

  it("skips that read no label draw no events chip, and nothing draws before the read arrives", () => {
    const out = html(<ReadinessChips r={r({ events: { state: "none_read", labels: [] } })} />);
    expect(out).not.toContain("events");
    expect(html(<ReadinessChips r={undefined} />)).toBe("");
    expect(html(<ReadinessCount r={undefined} />)).toBe("");
  });
});

describe("one chip in a table row", () => {
  it("says ready, or counts what is not", () => {
    expect(html(<ReadinessCount r={r()} />)).toContain("ready");
    const out = html(<ReadinessCount r={MISSING} />);
    expect(out).toContain("3 not ready");
    expect(out).toContain("no reference pinned");
  });
});

describe("ready is said only when every item is met", () => {
  it("a row with an item that could not be read is neither ready nor not ready", () => {
    const out = html(<ReadinessCount r={r({ run: { state: "withheld" } })} />);
    expect(out).toContain("1 not read");
    expect(out).toContain("run not shown");
    expect(out).not.toContain("chip-ok");
    expect(out).not.toContain("Ready to switch on");
  });

  it("with something missing too, the count is of what is missing and the card lists both", () => {
    const out = html(<ReadinessCount r={r({ run: { state: "unknown" }, reference: { state: "none" } })} />);
    expect(out).toContain("1 not ready");
    expect(out).toContain("run unknown");
  });
});

describe("at the save step", () => {
  const all = { mine: MISSING, fine: r(), other: r({ reference: { state: "none" } }) };

  it("counts the starting automations' missing items on one chip, and lists each one's three chips", () => {
    const out = html(<StartsReadiness starts={["mine", "fine", "other"]} readiness={all} detail />);
    expect(out).toContain("4 not ready");
    expect(out).toContain("mine");
    expect(out).toContain("other");
    expect(out).toContain("nothing is blocked");
    expect(out.match(/no reference pinned/g)!.length).toBeGreaterThanOrEqual(2);
  });

  it("draws nothing when every starting automation is ready, or none starts, or the read failed", () => {
    expect(html(<StartsReadiness starts={["fine"]} readiness={all} detail />)).toBe("");
    expect(html(<StartsReadiness starts={[]} readiness={all} detail />)).toBe("");
    expect(html(<StartsReadiness starts={["mine"]} readiness={undefined} detail />)).toBe("");
  });
});
