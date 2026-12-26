import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { ExcursionsCard } from "../src/components/performance/ExcursionsCard";
import type { ExcursionsResult } from "../src/lib/api";

const text = (node: React.ReactElement) => renderToString(node).replace(/<!--\s*-->/g, "");

const OK: ExcursionsResult = {
  ok: true,
  error: null,
  data: {
    positions: [
      { id: "p1", tag: "control", symbol: "VXX", mae: -20.0, mfe: 40.0, n: 4, basis: "gross_at_mid" },
      { id: "p2", tag: "noflip", symbol: "VXX", mae: -5.0, mfe: 10.0, n: 3, basis: "gross_at_mid" },
    ],
    maeDistribution: { median: -12.5, n: 2 },
    mfeDistribution: { median: 25.0, n: 2 },
    notPriced: {},
    notPricedByTag: {},
  },
};

describe("ExcursionsCard", () => {
  it("renders the distribution tiles and one legend entry per tag", () => {
    const html = text(<ExcursionsCard excursions={OK} />);
    expect(html).toContain("$12.50"); // mae median magnitude
    expect(html).toContain("$25.00"); // mfe median
    expect(html).toContain("control");
    expect(html).toContain("noflip");
  });

  it("plots one point per position with a hover title carrying the real numbers and their basis", () => {
    const html = text(<ExcursionsCard excursions={OK} />);
    expect(html).toContain("<circle");
    expect(html).toContain("MAE -$20.00, MFE $40.00 (n=4 marks), gross_at_mid");
    expect(html).not.toContain("not priced");
  });

  it("says how many positions it could not price, and why", () => {
    const data = { ...OK.data!, notPriced: { "no usable mark between entry and close": 12, "no position 'x'": 1 } };
    const html = text(<ExcursionsCard excursions={{ ...OK, data }} />);
    expect(html).toContain("not priced, so left out: 12 — no usable mark between entry and close; 1 — no position &#x27;x&#x27;");
  });

  it("on an arm's page counts that arm's positions left out, not the module's", () => {
    const data = { ...OK.data!, notPriced: { "no position 'x'": 76 }, notPricedByTag: { control: { "no position 'x'": 20 } } };
    expect(text(<ExcursionsCard excursions={{ ...OK, data }} arm="control" />)).toContain("not priced, so left out: 20 — no position");
    expect(text(<ExcursionsCard excursions={{ ...OK, data }} arm="noflip" />)).not.toContain("not priced");
  });

  it("does not break on a reading from a server that sends no per-arm counts", () => {
    const { notPricedByTag: _n, ...old } = { ...OK.data!, notPriced: { "no position 'x'": 3 } };
    const html = text(<ExcursionsCard excursions={{ ...OK, data: old }} arm="control" />);
    expect(html).toContain("control · VXX");
    expect(html).not.toContain("not priced");
  });

  it("on an arm's page draws that arm's positions over the others, which are one faint layer", () => {
    const html = text(<ExcursionsCard excursions={OK} arm="control" />);
    expect(html.match(/<circle/g)?.length).toBe(1);
    expect(html).toContain("control · VXX — MAE -$20.00");
    expect(html).not.toContain("noflip · VXX");
    const d = /data-layer="other-arms"/.test(html) ? /<path d="([^"]*)"[^>]*data-layer="other-arms"/.exec(html)?.[1] : undefined;
    expect(d).toMatch(/^M[\d.-]+,[\d.-]+h0$/); // the one other position, the picked arm's left out
    expect(html).toContain("other arms (1)");
    expect(html).toContain("MAE median · all arms");
  });

  it("on an arm's page gives that arm's own medians where core splits them by arm (#1740)", () => {
    const data = {
      ...OK.data!,
      distributionByTag: {
        control: { mae: { median: -20, n: 1 }, mfe: { median: 40, n: 1 } },
        noflip: { mae: { median: -5, n: 1 }, mfe: { median: 10, n: 1 } },
      },
    };
    const html = text(<ExcursionsCard excursions={{ ...OK, data }} arm="control" />);
    expect(html).not.toContain("all arms");
    expect(html).toContain("$20.00");
    expect(html).toContain("$40.00"); // its own MFE median
    expect(html).not.toContain("$12.50");
    expect(html).not.toContain("$25.00"); // not the pooled MFE median
  });

  it("where the arms hold the same lots, the tab reads one row per arm and no pooled median (#1740)", () => {
    const data = {
      ...OK.data!,
      notPriced: { "no position 'x'": 2, "no position 'y'": 3 },
      notPricedByTag: { noflip: { "no position 'x'": 2 }, ghost: { "no position 'y'": 3 } },
      distributionByTag: {
        control: { mae: { median: -20, n: 1 }, mfe: { median: 40, n: 1 } },
        noflip: { mae: { median: -5, n: 3 }, mfe: { median: 10, n: 3 } },
      },
    };
    const html = text(<ExcursionsCard excursions={{ ...OK, data: { ...data, armsShareLots: true } }} />);
    // The same reading from a module whose arms trade apart keeps the pooled tiles.
    expect(text(<ExcursionsCard excursions={{ ...OK, data }} />)).toContain("$12.50");
    expect(html).not.toContain("$12.50"); // the pooled MAE median
    expect(html).not.toContain("$25.00"); // the pooled MFE median
    expect(html).toMatch(/control.*-\$20\.00.*\$40\.00/s);
    expect(html).toMatch(/noflip.*-\$5\.00.*\$10\.00.*2 not priced/s);
    expect(html).toContain('<td>control</td><td class="num">1</td>'); // each arm's priced count
    expect(html).toContain('<td>noflip</td><td class="num">3</td>');
    // An arm whose every position was left out still has its row.
    expect(html).toMatch(/<td>ghost<\/td><td class="num">0<\/td>.*?3 not priced/s);
    expect(html).not.toContain("not priced, so left out");
  });

  it("names a record with no arm and says an arm with nothing priced has none priced (#1740)", () => {
    const data = {
      ...OK.data!,
      armsShareLots: true,
      notPricedByTag: { "": { "no position 'z'": 1 } },
      distributionByTag: { control: { mae: { median: -20, n: 1 }, mfe: { median: 40, n: 1 } } },
    };
    const html = text(<ExcursionsCard excursions={{ ...OK, data }} />);
    expect(html).toMatch(/<td>\(no arm\)<\/td><td class="num">0<\/td>.*?none priced.*?1 not priced/s);
    expect(html).not.toMatch(/\(no arm\)(?:(?!<\/tr>).)*class="num pnl-(neg|pos)">—/s); // no dash medians in its row
  });

  it("where the arms hold the same lots and nothing is in the window, says so in one line (#1740)", () => {
    const data = { ...OK.data!, positions: [], armsShareLots: true, distributionByTag: {}, notPricedByTag: {} };
    const html = text(<ExcursionsCard excursions={{ ...OK, data }} />);
    expect(html).toContain("no positions in this window");
    expect(html).not.toContain("<th");
  });

  it("says under the scatter that a lot several arms hold is a dot per arm (#1740)", () => {
    const data = { ...OK.data!, armsShareLots: true, distributionByTag: {} };
    const note = "A lot several arms hold is one dot per arm, drawn on top of each other.";
    expect(text(<ExcursionsCard excursions={{ ...OK, data }} />)).toContain(note);
    expect(text(<ExcursionsCard excursions={{ ...OK, data }} arm="control" />)).not.toContain(note);
    expect(text(<ExcursionsCard excursions={OK} />)).not.toContain(note);
  });

  it("on the page of an arm with nothing priced, says none priced and never the module's medians (#1740)", () => {
    const data = {
      ...OK.data!,
      armsShareLots: true,
      distributionByTag: { control: { mae: { median: -20, n: 1 }, mfe: { median: 40, n: 1 } } },
    };
    const html = text(<ExcursionsCard excursions={{ ...OK, data }} arm="idle" />);
    expect(html).toContain("none priced");
    expect(html).not.toContain("$12.50"); // the pooled MAE median
    expect(html).not.toContain("$25.00"); // the pooled MFE median
  });

  it("where the arms hold the same lots, an arm's page still shows that arm's own tiles (#1740)", () => {
    const data = {
      ...OK.data!,
      armsShareLots: true,
      distributionByTag: { control: { mae: { median: -20, n: 1 }, mfe: { median: 40, n: 1 } } },
    };
    const html = text(<ExcursionsCard excursions={{ ...OK, data }} arm="control" />);
    expect(html).toContain("MAE median");
    expect(html).toContain("$40.00");
    expect(html).not.toContain("<th");
  });

  it("draws every arm as before when the picked arm has no positions here", () => {
    const html = text(<ExcursionsCard excursions={OK} arm="absent" />);
    expect(html.match(/<circle/g)?.length).toBe(2);
    expect(html).not.toContain("other arms");
    expect(html).toContain("no priced position for absent in this window, so every arm is drawn");
  });

  it("shows the error message rather than a crash when unavailable", () => {
    const html = text(<ExcursionsCard excursions={{ ok: false, data: null, error: "excursions unavailable — no mark path" }} />);
    expect(html).toContain("excursions unavailable");
    expect(html).not.toContain("<circle");
  });

  it("shows an honest empty state, not a crash, with zero positions", () => {
    const empty: ExcursionsResult = {
      ok: true,
      error: null,
      data: {
        positions: [],
        maeDistribution: { median: null, n: 0 },
        mfeDistribution: { median: null, n: 0 },
        notPriced: {},
        notPricedByTag: {},
      },
    };
    const html = text(<ExcursionsCard excursions={empty} />);
    expect(html).toContain("no closed position has a usable mark path");
    expect(html).not.toContain("<circle");
  });

  it("draws an arm's page the same from an answer narrowed to it as from the whole one", () => {
    const all = [
      ...OK.data!.positions,
      { id: "p3", tag: "wide", symbol: "VXX", mae: -90.0, mfe: 120.0, n: 6, basis: "gross_at_mid" },
      { id: "p4", tag: "noflip", symbol: "VXX", mae: -7.5, mfe: 3.0, n: 2, basis: "gross_at_mid" },
    ];
    const whole: ExcursionsResult = { ...OK, data: { ...OK.data!, positions: all } };
    const other = all.filter((p) => p.tag !== "noflip");
    const narrowed: ExcursionsResult = {
      ...OK,
      data: {
        ...OK.data!,
        positions: all.filter((p) => p.tag === "noflip"),
        backdrop: { tags: ["control", "noflip", "wide"], points: other.map((p): [number, number] => [p.mae, p.mfe]) },
      },
    };
    expect(text(<ExcursionsCard excursions={narrowed} arm="noflip" />)).toBe(text(<ExcursionsCard excursions={whole} arm="noflip" />));
  });
});
