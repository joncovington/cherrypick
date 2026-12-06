import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import type { VariantBatch, VariantBatches, VariantRow } from "@console/shared";
import { VariantList, VariantView } from "../src/pages/Builder/BuilderVariants";

const html = (el: React.ReactElement) => renderToString(el).replace(/<!-- -->/g, "");

const GATES = { gains: true, beats_menu: true, plateau: true, stable: true, pays_at_1_5x: true };

function row(over: Partial<VariantRow> = {}): VariantRow {
  return {
    id: "v2",
    axis: "variant",
    setting: "take-forty",
    name: "take-forty",
    diff: { exit: { profit_target_pct: 40 } },
    change_words: "exit: profit_target_pct 40",
    hypothesis: "bank the decay early",
    moved: 80,
    scored: true,
    mean_change: 4.2,
    change_ci: [1.1, 7.3],
    gain: 672,
    gain_shrunk: 210,
    p: 0.001,
    p_menu: 0.02,
    holm: true,
    bh: true,
    plateau: { verdict: "plateau" },
    stability: { folds_positive: 4, stable: true },
    held_out: { planned_sessions: 80, mde: 3.0, testable: true },
    gates: GATES,
    survives: true,
    declaration: null,
    held_out_read: null,
    ...over,
  };
}

const BATCH: VariantBatch = {
  name: "variants-mine-2611291400",
  automation: "mine",
  run: "builder-mine-2611161730",
  symbol: "SPX",
  source: "x",
  sessions: ["2025-11-17", "2026-11-17"],
  split: "2026-07-18",
  base: { sessions: 160, trades: 160, net: 100, held_out_sessions: 80 },
  tried: 7,
  family: 4,
  survivors: 1,
  holm_survivors: 1,
  bh_survivors: 1,
  base_matches_run: true,
  generated_at: "2026-11-29T14:30:00",
  licensed: false,
  declared: [],
  held_out_used: 0,
  held_out_used_here: 0,
  held_out_by_tool: { ideas: 0, grid: 0, variants: 0 },
  held_out_unreadable: 0,
  model_id: "claude-test-1",
  proposed_at: "2026-11-29T14:01:00",
  draws: 2000,
  null_max_median: 2.6,
  refused: [
    {
      id: "v4",
      name: "grid-stop",
      diff: { exit: { stop_credit_multiple: 3 } },
      change_words: "exit: stop_credit_multiple 3.0",
      hypothesis: "a looser stop",
      reason: "the same as the grid's stop_credit_multiple=3",
    },
  ],
  ideas: [{ title: "skip after a gap", text: "a rule the schema cannot write" }],
  rows: [
    row(),
    row({
      id: "v1",
      name: "later-entry",
      setting: "later-entry",
      diff: { entry: { at: "10:30" } },
      change_words: 'entry: at "10:30"',
      survives: false,
      gates: { ...GATES, plateau: false },
    }),
  ],
  held_out_uses: [],
};

describe("a batch read", () => {
  it("says who proposed it, from what, and every try it had to beat", () => {
    const out = html(<VariantView batch={BATCH} />);
    expect(out).toContain("2 variants proposed by claude-test-1 from the automation&#x27;s rules alone");
    expect(out).toContain("the luck of 3 variants here and 4 tried on this run before");
    expect(out).toContain("Proposed because: bank the decay early");
    expect(out).toContain("exit: profit_target_pct 40");
    expect(out).toContain("entry: at &quot;10:30&quot;");
  });

  it("offers Declare on a testable survivor and says why the other failed", () => {
    const out = html(<VariantView batch={BATCH} />);
    expect(out).toContain(">Declare<");
    expect(out).toContain("a lone peak: its neighbouring settings disagree");
  });

  it("lists refusals with their reason and keeps ideas as words, untested", () => {
    const out = html(<VariantView batch={BATCH} />);
    expect(out).toContain("Refused before the replay");
    expect(out).toContain("the same as the grid&#x27;s stop_credit_multiple=3");
    expect(out).toContain("Ideas the settings cannot express · 1");
    expect(out).toContain("Nothing here was tested");
  });

  it("warns of a replay that parted from the run only where something was replayed", () => {
    expect(html(<VariantView batch={BATCH} />)).not.toContain("builder-base-mismatch");
    expect(html(<VariantView batch={{ ...BATCH, base_matches_run: null }} />)).not.toContain("builder-base-mismatch");
    const half = { only_run: ["2025-11-28"], only_replay: [], differs: [], half_days: ["2025-11-28"] };
    expect(html(<VariantView batch={{ ...BATCH, base_matches_run: false, base_mismatch: half }} />)).toContain(
      "only on a half day (2025-11-28)",
    );
  });

  it("says a pass is a reason to paper-test, never a verdict", () => {
    expect(html(<VariantView batch={BATCH} />)).toContain("never a verdict");
  });

  it("names no research item and no register id", () => {
    const out = html(<VariantView batch={BATCH} />);
    expect(out).not.toMatch(/item \d+|#\d{3,}/);
  });

  it("names a declared variant by its register item, and never asks for a copy by hand", () => {
    const rows = BATCH.rows.map((r, i) => (i === 0 ? { ...r, declaration: { status: "declared" } } : r));
    const out = html(<VariantView batch={{ ...BATCH, rows, items: { [BATCH.rows[0]!.id]: 133 } }} />);
    expect(out).toContain("item 133");
    expect(out).not.toContain("hypotheses.json");
  });
});

describe("the batch list", () => {
  const data: VariantBatches = {
    name: "mine",
    tasks: [
      { id: 601, batch: "variants-mine-2611291500", part: "ask", status: "running", queued_at: null, finished_at: null, note: null },
      { id: 602, batch: "variants-mine-2611291500", part: "replay", status: "queued", queued_at: null, finished_at: null, note: null },
    ],
    batches: [{ ...BATCH, refused: 1 }],
    withheld: 1,
    results_unavailable: false,
  };

  it("says the call and the replay plainly, and what each batch found", () => {
    const out = html(<VariantList data={data} onOpen={() => {}} />);
    expect(out).toContain("asking the model · running");
    expect(out).toContain("replaying its variants, after the model answers");
    expect(out).toContain("3 variants scored before 2026-07-18, 1 survives · 1 refused · 4 earlier on this run counted too");
    expect(out).toContain("1 licensed batch(es) not shown");
  });

  it("says plainly when every variant was refused and nothing was replayed", () => {
    const refusedAll = { ...data, tasks: [], batches: [{ ...BATCH, refused: 5, tried: 4, survivors: 0, base_matches_run: null }] };
    const out = html(<VariantList data={refusedAll} onOpen={() => {}} />);
    expect(out).toContain("all 5 refused before the replay, nothing replayed");
    expect(out).not.toContain("variants scored");
  });

  it("says nothing was asked yet on an automation with no batch", () => {
    const empty = { ...data, tasks: [], batches: [], withheld: 0 };
    expect(html(<VariantList data={empty} onOpen={() => {}} />)).toContain("No variants asked for yet");
  });
});
