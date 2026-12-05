import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { CurvePayload } from "@console/shared";

/**
 * curve's session tab calls the same hooks on every render. It first renders while loading
 * (`data` undefined, the full page) and then, on a machine where curve never ran, with
 * `dbPresent: false` (the "not started" card). A hook skipped on that second path makes React throw
 * "Rendered fewer hooks than expected" and the panel crashes.
 */

const useCurveEquity = vi.fn(() => ({ data: undefined }));
vi.mock("../src/lib/api", () => ({ useCurveEquity }));

const { CurveSession } = await import("../src/pages/Curve/CurveSession");

const render = (data: CurvePayload | undefined) =>
  renderToString(
    <MemoryRouter>
      <CurveSession data={data} loading={false} />
    </MemoryRouter>,
  );

describe("CurveSession", () => {
  it("calls useCurveEquity when the module has no store, as it does while loading", () => {
    useCurveEquity.mockClear();
    render(undefined);
    expect(useCurveEquity).toHaveBeenCalledTimes(1);

    useCurveEquity.mockClear();
    const html = render({ dbPresent: false } as CurvePayload);
    expect(html).toContain("has not run on this machine");
    expect(useCurveEquity).toHaveBeenCalledTimes(1);
  });
});
