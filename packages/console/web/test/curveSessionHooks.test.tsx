import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { CurvePayload } from "@console/shared";

/**
 * curve's session tab renders the full page while loading, then the "not started" card where curve
 * never ran: a hook skipped on that path makes React throw "Rendered fewer hooks than expected".
 */

const useCurveEquity = vi.fn((_enabled?: boolean) => ({ data: undefined }));
vi.mock("../src/lib/api", () => ({ useCurveEquity }));

const { CurveSession } = await import("../src/pages/Curve/CurveSession");

const render = (data: CurvePayload) =>
  renderToString(
    <MemoryRouter>
      <CurveSession data={data} loading={false} />
    </MemoryRouter>,
  );

describe("CurveSession", () => {
  it("calls useCurveEquity, disabled, when the module has no store", () => {
    const html = render({ dbPresent: false } as CurvePayload);
    expect(html).toContain("has not run on this machine");
    expect(useCurveEquity).toHaveBeenCalledTimes(1);
    expect(useCurveEquity).toHaveBeenCalledWith(false);
  });
});
