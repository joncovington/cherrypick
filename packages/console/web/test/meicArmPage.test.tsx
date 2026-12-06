import { describe, it, expect } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MEIC_ARM_JUMPS, MeicArmPage, meicArmHref } from "../src/pages/Meic/MeicArmPage";
import { railSlide } from "../src/components/shell/Shell";
import { recordQuestion } from "../src/components/performance/PerformanceSlide";

const html = (el: React.ReactElement) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");

const page = (name: string, ready = true) =>
  html(<MeicArmPage name={name} mode="paper" era={null} resolvedEra="advisor" ready={ready} symbol={null} day={null} reasons={[]} />);

describe("a MEIC arm's page", () => {
  it("is addressed by the arm's name and framed as the arms tab", () => {
    expect(meicArmHref("bp-10k")).toBe("/meic/arm/bp-10k");
    expect(meicArmHref("advised:late window")).toBe("/meic/arm/advised%3Alate%20window");
    expect(railSlide("meic", "arm")).toBe("arms");
    expect(recordQuestion("bp-10k")).toBe("How has bp-10k done?");
    expect(recordQuestion(null)).toBe("How has each arm done?");
  });

  it("reads its sections in the order every arm page uses, each with its jump", () => {
    const out = page("bp-10k");
    const at = MEIC_ARM_JUMPS.map((j) => out.indexOf(`id="${j.id}"`));
    expect(at.every((i) => i > -1)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    for (const j of MEIC_ARM_JUMPS) expect(out).toContain(`href="#${j.id}"`);
    expect(out).toContain('<a href="/meic/arms">arms</a> / <b>bp-10k</b>');
    expect(out).not.toContain("?arm=");
  });

  it("holds what the arms tab's drill-down showed: its payoff at expiry, positions and attempts, under today", () => {
    const out = page("bp-10k");
    const today = out.slice(out.indexOf('id="meic-arm-today"'), out.indexOf('id="meic-arm-ahead"'));
    expect(today).toContain("What does its book pay at expiry?");
    expect(today).toContain("What did it enter on this session?");
  });

  it("leads with its record: the changes and the backtest are lines there, not sections of their own", () => {
    expect(MEIC_ARM_JUMPS[0]).toEqual({ id: "meic-arm-record", label: "The record" });
    expect(MEIC_ARM_JUMPS.map((j) => j.id)).not.toContain("meic-arm-control");
    expect(MEIC_ARM_JUMPS.map((j) => j.id)).not.toContain("meic-arm-backtest");
  });

  it("holds every read scoped by the era until the era resolves, so none is read twice", () => {
    const out = page("bp-10k", false);
    expect(out).not.toContain("What did it enter on this session?");
    expect(out).not.toContain("What does its book pay at expiry?");
    expect(out).toContain("Reading the era");
    for (const id of ["meic-arm-greeks", "meic-arm-today", "meic-arm-history"]) {
      expect(out).toMatch(new RegExp(`id="${id}"( class="pf-layout")?></div>`));
    }
    for (const j of MEIC_ARM_JUMPS) expect(out).toContain(`id="${j.id}"`);
  });
});
