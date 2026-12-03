import type { ReactElement } from "react";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ArmStanding, PerformanceModuleId } from "@console/shared";

/** `el` rendered with `module`'s standings in the query `useArmStandings` reads, by tag. */
export function withStandings(el: ReactElement, module: PerformanceModuleId, standings: Record<string, ArmStanding>): string {
  const c = new QueryClient();
  c.setQueryData(["performance", module, "ALL", "paper"], {
    ok: true,
    groups: Object.entries(standings).map(([tag, standing]) => ({ tag, standing, reading: {}, sessionNets: [], tradeNets: [] })),
  });
  return renderToString(
    <QueryClientProvider client={c}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
    .replace(/<!--\s*-->/g, "")
    .replace(/ data-discover="true"/g, "");
}
