import { describe, it, expect } from "vitest";
import { singular } from "../src/lib/format";

describe("singular", () => {
  it("reads one of a plural unit or noun", () => {
    expect(singular("studies")).toBe("study");
    expect(singular("entries")).toBe("entry");
    expect(singular("sessions")).toBe("session");
    expect(singular("symbol-days")).toBe("symbol-day");
    expect(singular("finished weeks")).toBe("finished week");
    expect(singular("completed cycles")).toBe("completed cycle");
    expect(singular("batches")).toBe("batch");
    expect(singular("passes")).toBe("pass");
    expect(singular("boxes")).toBe("box");
    expect(singular("STUDIES")).toBe("STUDY");
  });

  it("keeps a word whose singular is itself, ends in ss, or is singular already", () => {
    expect(singular("series")).toBe("series");
    expect(singular("pass")).toBe("pass");
    expect(singular("status")).toBe("status");
    expect(singular("analysis")).toBe("analysis");
    expect(singular("lies")).toBe("lie");
    expect(singular("study")).toBe("study");
  });
});
