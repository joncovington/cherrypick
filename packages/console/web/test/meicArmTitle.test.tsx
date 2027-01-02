import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MeicLightbox } from "../src/lightbox/manifests/MeicLightbox";

const page = (at: string) =>
  renderToString(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[at]}>
        <Routes>
          <Route path="/meic/arm/:name" element={<MeicLightbox slide="arms" />} />
          <Route path="/meic/arms" element={<MeicLightbox slide="arms" />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
const words = (html: string) =>
  html
    .replace(/<!--.*?-->/g, "")
    .replace(/<[^>]+>/g, "")
    .trim();

describe("the title of a MEIC arm's page", () => {
  it("names the arm under the arms tab", () => {
    expect(words(page("/meic/arm/xyz-n1"))).toContain("MEIC / arms / xyz-n1");
  });

  it("links the tab's name back to the arms, on the ledger the page is on", () => {
    expect(page("/meic/arm/xyz-n1")).toContain('class="mf-crumb-up" href="/meic/arms"');
    expect(page("/meic/arm/xyz-n1?mode=live")).toContain('class="mf-crumb-up" href="/meic/arms?mode=live"');
    expect(page("/meic/arm/xyz-n1?mode=paper")).toContain('class="mf-crumb-up" href="/meic/arms?mode=paper"');
  });

  it("names no arm on the tab itself", () => {
    const s = page("/meic/arms");
    expect(words(s)).toContain("MEIC / arms");
    expect(s).not.toContain("mf-crumb-up");
  });
});
