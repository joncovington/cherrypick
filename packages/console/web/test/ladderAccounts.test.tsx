import { describe, expect, it, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { LadderLivePayload, LiveTodayLoop } from "@console/shared";

vi.mock("../src/lib/prefs", () => ({
  useBoolPref: () => false,
  usePrefsSync: () => undefined,
  usePrefsVersion: () => 0,
  writePref: async () => undefined,
  getPref: () => undefined,
}));

const { loginKey, ofLogin, onAccount, sameLogin, useLadderLogin } = await import("../src/lib/ladderLogin");
const { LadderHead, UnknownAccount } = await import("../src/pages/Ladder/LadderHead");
const { LiveDayStepper } = await import("../src/pages/Ladder/LadderDay");
const { More } = await import("../src/pages/Meic/SummarySlide");
const { disarmNote, endsWord } = await import("../src/pages/Live/ArmSwitch");
const { LoopOrders } = await import("../src/pages/Live/LiveTodayOrders");

/** The ladder's live tabs on a second real account: the address names it, every read and link stays on it,
 *  and no account's cached answer stands in for another's. Every number is invented. */

const payload = (login: string, accounts: string[], lot?: string) =>
  ({
    login,
    accounts,
    ledger: "ok",
    ledgerError: null,
    openLots:
      lot === undefined
        ? []
        : [
            {
              positionId: lot,
              symbol: lot,
              quantity: 3,
              buyTime: null,
              sell: null,
              entryValue: -150,
              arm: "session",
              buyPrice: 50,
              buySession: "2026-11-20",
            },
          ],
    closedLots: [],
    orders: [],
    journal: [],
  }) as unknown as LadderLivePayload;

function draw(at: string, el: React.ReactElement, seed: Array<[readonly unknown[], unknown]> = []): string {
  const qc = new QueryClient();
  for (const [k, v] of seed) qc.setQueryData(k, v);
  return renderToString(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[at]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  ).replace(/<!--\s*-->/g, "");
}

const TWO = ["main", "margin"];
const SEED: Array<[readonly unknown[], unknown]> = [
  [["ladder-live"], payload("main", TWO, "SOXL")],
  [["ladder-live", { login: "margin" }], payload("margin", TWO, "TQQQ")],
];
const head = (mode: "paper" | "live") => (
  <LadderHead title="Today" help={{ title: "x", body: null }} mode={mode} onMode={() => undefined} />
);
const pressed = (out: string) => /aria-pressed="true"[^>]*title="The ladder&#x27;s account on the (\w+) login"/.exec(out)?.[1];

describe("reads keyed by account", () => {
  it("leaves the main account's address and key as they were, and shares neither", () => {
    expect(ofLogin("/api/ladder/live", null)).toBe("/api/ladder/live");
    expect(ofLogin("/api/ladder/live/day?date=2026-11-20", "margin")).toBe("/api/ladder/live/day?date=2026-11-20&login=margin");
    expect(loginKey(["ladder-live"], null)).toEqual(["ladder-live"]);
    const margin = loginKey(["ladder-live-performance", null], "margin");
    expect(sameLogin(margin, "margin")).toBe(true);
    expect(sameLogin(margin, null)).toBe(false);
    expect(sameLogin(["ladder-live-performance", null], null)).toBe(true);
    expect(sameLogin(["ladder-live-performance", null], "margin")).toBe(false);
  });
});

describe("the account the address names", () => {
  const Named = () => <i>{useLadderLogin() ?? "main"}</i>;
  it("is read in live mode only: paper's twin card stays beside the main account", () => {
    expect(draw("/ladder/performance?mode=live&login=margin", <Named />)).toBe("<i>margin</i>");
    expect(draw("/ladder/performance?mode=paper&login=margin", <Named />)).toBe("<i>main</i>");
    expect(draw("/ladder/performance?login=margin", <Named />)).toBe("<i>main</i>");
    expect(draw("/ladder/performance?mode=live&login=main", <Named />)).toBe("<i>main</i>");
  });
});

describe("the account picker", () => {
  it("keeps the day, the dates and the mode when the account changes, and drops the other account's fund", () => {
    const at = new URLSearchParams("mode=live&day=2026-11-20&from=2026-11-01&fund=SOXL&acct=all");
    expect(onAccount(at, "margin").toString()).toBe("mode=live&day=2026-11-20&from=2026-11-01&acct=all&login=margin");
    expect(onAccount(onAccount(at, "margin"), "main").get("login")).toBeNull();
  });

  it("shows in live mode with more than one account, and marks the one the address names", () => {
    expect(pressed(draw("/ladder/summary?mode=live", head("live"), SEED))).toBe("main");
    expect(pressed(draw("/ladder/summary?mode=live&login=margin", head("live"), SEED))).toBe("margin");
  });

  it("is absent with one account and on paper", () => {
    const one: typeof SEED = [[["ladder-live"], payload("main", ["main"])]];
    expect(draw("/ladder/summary?mode=live", head("live"), one)).not.toContain("live account");
    expect(draw("/ladder/summary?mode=paper&login=margin", head("paper"), SEED)).not.toContain("live account");
  });

  it("under all accounts says the figures are one account's, and stops once one is picked", () => {
    const at = "/ladder/summary?mode=live&acct=all";
    expect(draw(at, head("live"), SEED)).toContain("main login only");
    expect(draw(at, head("live"), SEED)).toContain("The margin login");
    expect(draw(`${at}&login=margin`, head("live"), SEED)).not.toContain("main login only");
    expect(draw("/ladder/summary?mode=live", head("live"), SEED)).not.toContain("main login only");
  });

  it("an account that did not answer draws its reason and a way back, no figure", () => {
    const out = draw("/ladder/summary?mode=live&login=gone", <UnknownAccount login="gone" error="no such account" />);
    expect(out).toContain("the gone login could not be read");
    expect(out).toContain("Show the main login");
  });
});

describe("the session stepper", () => {
  const sessions = { latest: "2026-11-20", prev: "2026-11-19", next: null };
  const stepper = <LiveDayStepper sessions={sessions} date="2026-11-20" arm="session" />;
  it("offers the net-per-day calendar on the main account only: that read knows no other ledger", () => {
    expect(draw("/ladder/summary?mode=live", stepper)).toContain("Pick a session");
    const margin = draw("/ladder/summary?mode=live&login=margin", stepper);
    expect(margin).not.toContain("Pick a session");
    expect(margin).toContain("Nov 20");
    expect(margin.match(/href="[^"]*"/g)?.every((h) => h.includes("login=margin"))).toBe(true);
  });
});

describe("links between the tabs", () => {
  const link = (at: string, to: string) => /href="([^"]*)"/.exec(draw(at, <More to={to}>x</More>))![1]!.replace(/&amp;/g, "&");
  it("stay on the account in live mode, and drop it for paper and for another module", () => {
    const at = "/ladder/summary?mode=live&login=margin";
    expect(link(at, "/ladder/history")).toBe("/ladder/history?mode=live&login=margin");
    expect(link(at, "/ladder/changes?mode=paper")).toBe("/ladder/changes?mode=paper");
    expect(link(at, "/meic/history")).toBe("/meic/history?mode=live");
    expect(link("/ladder/summary?mode=live", "/ladder/history")).toBe("/ladder/history?mode=live");
  });
});

describe("the Live page's second ladder card", () => {
  it("opens its own account's orders, whatever the address says", () => {
    const orders = (loop: string) =>
      draw("/live?mode=live", <LoopOrders l={{ loop } as unknown as LiveTodayLoop} session="2026-11-20" />, SEED);
    expect(orders("ladder.margin")).toContain("TQQQ");
    expect(orders("ladder.margin")).not.toContain("SOXL");
    expect(orders("ladder")).toContain("SOXL");
    expect(orders("ladder")).not.toContain("TQQQ");
  });

  it("is switched off in the ladder's own words", () => {
    expect(disarmNote("ladder.margin")).toBe(disarmNote("ladder"));
    expect(disarmNote("meic.margin")).toBe(disarmNote("meic"));
    expect(endsWord({ loop: "ladder.margin" } as unknown as LiveTodayLoop)).toBe("buys");
  });
});
