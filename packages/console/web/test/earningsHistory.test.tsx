import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import type { ReactElement } from "react";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { EarningsClosed, EarningsTradeDetail } from "@console/shared";
import { fmtUsd } from "../src/components/summary/kit";
import { legWords, pathOf } from "../src/lib/earningsToday";
import { EarningsHistory, EndedCard, LegsTable, MadeCard, PathChart, ReportsCard, spanOf } from "../src/pages/Earnings/EarningsHistory";

/** Earnings' history tab on the made-up states `pnpm state-preview` draws. */
const api = (name: string) =>
  (
    JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "tools", "states", `earnings-history-${name}.json`), "utf-8")) as {
      api: Record<string, unknown>;
    }
  ).api;
const closed = (name: string) => api(name)["/api/earnings/closed"] as EarningsClosed;
const busy = closed("busy");
const detail = Object.entries(api("busy")).find(([k]) => k.startsWith("/api/earnings/trade/"))![1] as EarningsTradeDetail;

const html = (el: ReactElement, client = new QueryClient(), at = "/earnings/history") =>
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
const list = (t: EarningsClosed, more: Partial<Parameters<typeof ReportsCard>[0]> = {}) => (
  <ReportsCard
    t={t}
    sort="newest"
    onSort={nothing}
    opened={null}
    onOpen={nothing}
    onPage={nothing}
    narrowed={false}
    onClear={nothing}
    {...more}
  />
);

describe("what the trades made", () => {
  const out = text(html(<MadeCard t={busy} />));

  it("adds up from entries to net, each cost on its own line", () => {
    const m = busy.money;
    expect(out).toContain(
      `Entries ${fmtUsd(m.entry!)} Exits ${fmtUsd(m.exit!)} Gross ${fmtUsd(m.gross)} Fees ${fmtUsd(-m.fees)} Settlement fees $0.00 Slippage ${fmtUsd(-m.slippage!)} Net ${fmtUsd(m.net)}`,
    );
    expect(out).toContain(`${m.wins} of ${m.trades} trades made money, after every cost`);
  });

  it("lists the set-apart arms outside the sum, the ended trials on one line", () => {
    const apart = out.slice(out.indexOf("Set apart, not in the figures here"));
    expect(apart).toContain("Filtered iron condor");
    expect(apart).toContain(`${busy.trials.arms} ended trials ${fmtUsd(busy.trials.net)}`);
  });

  it("says when trades are flagged, and when the rules could not be read", () => {
    expect(out).toContain("2 flagged");
    expect(out).toContain("3 retired");
    expect(text(html(<MadeCard t={{ ...busy, flagged: null }} />))).toContain("flags not read");
    expect(text(html(<MadeCard t={{ ...busy, flagged: { trades: 0, net: 0 } }} />))).not.toContain("flag");
  });

  it("claims no result where only set-apart trades closed", () => {
    const none = text(html(<MadeCard t={{ ...busy, money: { ...busy.money, trades: 0, net: 0 } }} />));
    expect(none).toContain("only set-apart trades closed here");
    expect(none).not.toContain("$0.00 net");
  });
});

describe("how they ended", () => {
  const card = (picked: string | null) => html(<EndedCard t={busy} picked={picked} onReason={nothing} onShow={nothing} />);

  it("gives each reason its count and net, the rest on one line, and the average", () => {
    const out = text(card(null));
    for (const e of busy.endings) expect(out).toContain(`${e.trades} ${fmtUsd(e.net)}`);
    expect(out).toContain(`${busy.otherEndings!.reasons} other reasons ${busy.otherEndings!.trades}`);
    expect(out).toContain(`Average per trade ${fmtUsd(busy.perTrade!)}`);
  });

  it("marks the reason picked, so it can be let go", () => {
    expect(card("stop_loss").match(/aria-pressed="true"/g)).toHaveLength(1);
    expect(card(null)).not.toContain('aria-pressed="true"');
  });
});

describe("the reports", () => {
  const out = html(list(busy));

  it("heads each with its move and net, its trades under it, the set-apart ones marked", () => {
    const r = busy.reports.rows.find((x) => x.expectedPct !== null && x.movedPct !== null)!;
    expect(text(out)).toContain(`${r.symbol} entered`);
    expect(text(out)).toContain(`±${r.expectedPct!.toFixed(1)}% expected, moved`);
    expect(out.match(/eh-row is-apart/g)).toHaveLength(busy.reports.rows.flatMap((x) => x.rows).filter((x) => x.apart).length);
    expect(text(out)).toContain("n/r expected, moved");
  });

  it("says a flagged trade is counted only where it is", () => {
    const [r] = busy.reports.rows;
    const flagged = (apart: boolean) =>
      html(
        list({
          ...busy,
          reports: { ...busy.reports, rows: [{ ...r!, rows: [{ ...r!.rows[0]!, apart, arm: "filtered:iron_condor", flag: "x" }] }] },
        }),
      );
    expect(flagged(false)).toContain("Counted here; Performance leaves it out.");
    expect(flagged(true)).toContain("Set apart, so it is in no total.");
    expect(flagged(true)).not.toContain("Counted here");
  });

  it("links to what is still open, and gives a report of copies alone no net", () => {
    expect(text(out)).toMatch(/\d still open/);
    const only = { ...busy.reports.rows[0]!, trades: 0, net: null, open: 0 };
    const alone = text(html(list({ ...busy, reports: { ...busy.reports, rows: [only] } })));
    expect(alone).toContain("set apart only –");
  });

  it("says which reports are shown, and pages only while there are more", () => {
    expect(text(out)).toContain(`1–5 of ${busy.reports.total} reports`);
    expect(out).toMatch(/disabled=""[^>]*><span aria-hidden="true">‹/);
    expect(text(html(list(closed("narrowed"))))).not.toContain("Previous");
  });

  it("offers to clear the filters where nothing matches, and not where there are none", () => {
    expect(text(html(list(closed("empty"), { narrowed: true })))).toContain("Nothing closed matches these filters");
    const fresh = text(html(list(closed("empty"))));
    expect(fresh).toContain("Nothing has closed in this era yet");
    expect(fresh).not.toContain("Clear filters");
  });
});

describe("one trade opened", () => {
  it("draws the path against its stop and target, a line a session", () => {
    const out = html(<PathChart d={detail} />);
    expect(out.match(/<polyline/g)).toHaveLength(new Set(detail.path.map((p) => p.session)).size);
    expect(out).toContain("is-target");
    expect(html(<PathChart d={{ ...detail, stop: null, target: null }} />)).not.toContain("is-target");
    expect(text(html(<PathChart d={{ ...detail, path: [] }} />))).toContain("No price path recorded");
  });

  it("keeps zero, the stop and the target on the scale", () => {
    const p = pathOf({
      path: [
        { at: "a", session: "d1", gross: 10 },
        { at: "b", session: "d2", gross: 20 },
      ],
      stop: -100,
      target: 100,
    })!;
    expect(p.lines.map((l) => [l.key, l.y])).toEqual([
      ["zero", 50],
      ["stop", 96],
      ["target", 4],
    ]);
    expect(p.sessions).toEqual([
      { day: "d1", x: 0 },
      { day: "d2", x: 100 },
    ]);
    expect(pathOf({ path: [], stop: null, target: null })).toBeNull();
  });

  it("calls the price the middle only for a trade that was marked there", () => {
    expect(text(html(<PathChart d={detail} />))).toContain("before costs, at the middle price");
    expect(text(html(<PathChart d={{ ...detail, atMid: false }} />))).toContain("before costs, at the price to close");
  });

  it("lists the legs in words, n/r where a quote was not saved", () => {
    expect(legWords({ action: "sell", contracts: 2, kind: "put", strike: 100 })).toBe("Sell 2 puts 100");
    expect(legWords({ action: "buy", contracts: 1, kind: "call", strike: 87.5 })).toBe("Buy 1 call 87.5");
    const d = { ...detail, legs: detail.legs.map((l) => ({ ...l, exitMid: null })) };
    expect(text(html(<LegsTable d={d} />)).match(/n\/r/g)).toHaveLength(d.legs.length);
  });
});

describe("the page", () => {
  it("knows which span the address holds", () => {
    expect(spanOf(null, null, "2027-01-21")).toBe("all");
    expect(spanOf("2027-01-01", "2027-01-21", "2027-01-21")).toBe("month");
    expect(spanOf("2026-01-01", "2026-05-06", "2026-05-06")).toBe("year");
    expect(spanOf("2027-01-05", "2027-01-06", "2027-01-21")).toBeNull();
  });

  it("asks for what the address says, and keeps a picked name listed though the range holds none", () => {
    const client = new QueryClient();
    const key = "strategy=iron_condor&symbol=GONE&reason=stop_loss&sort=newest&offset=0";
    client.setQueryData(["earnings-closed", key], closed("narrowed"));
    const out = html(<EarningsHistory era={null} />, client, "/earnings/history?strategy=iron_condor&symbol=GONE&reason=stop_loss");
    expect(text(out)).toContain("What happened on each report?");
    expect(out).toContain('<option value="GONE" selected="">GONE</option>');
    expect(text(out)).toContain("Clear filters");
  });

  it("opens in the order a link names, and newest first for one it does not know", () => {
    const at = (sort: string) => {
      const client = new QueryClient();
      client.setQueryData(["earnings-closed", `sort=${sort}&offset=0`], busy);
      return (asked: string) => html(<EarningsHistory era={null} />, client, `/earnings/history?sort=${asked}`);
    };
    expect(at("worst")("worst")).toContain('<option value="worst" selected="">');
    expect(at("newest")("nonsense")).toContain('<option value="newest" selected="">');
  });
});
