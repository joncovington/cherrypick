import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { ModalShell } from "../src/components/ModalShell";

// The frame every hand-built modal sits in. A server render has no document, so the shell draws
// inline and its markup can be read here.

const noop = () => undefined;

describe("guard: the modal shell draws one labelled, focusable dialog behind a scrim", () => {
  it("wrap, then the scrim, then the box with the dialog's own attributes", () => {
    const html = renderToString(
      <ModalShell wrap="w" scrim="s" className="b" labelledBy="t" onClose={noop}>
        <h2 id="t">Title</h2>
      </ModalShell>,
    );
    expect(html).toMatch(/^<div class="w"><button type="button" class="s" aria-label="Close" tabindex="-1"><\/button><div /);
    const box = /<div ([^>]*class="b"[^>]*)>/.exec(html)?.[1] ?? "";
    expect(box).toContain('role="dialog"');
    expect(box).toContain('aria-modal="true"');
    expect(box).toContain('aria-labelledby="t"');
    expect(box).toContain('tabindex="-1"');
    expect(html).toContain('<h2 id="t">Title</h2>');
  });

  it("passes the box's own extras through, and they cannot override the dialog's attributes", () => {
    // The props' type refuses these; they are slipped past it to pin the order at run time too (the
    // test folder is not typechecked, so a type assertion here would guard nothing).
    const extras = { role: "region", tabIndex: 0 } as unknown as Record<string, never>;
    const html = renderToString(
      <ModalShell wrap="w" scrim="s" className="b" labelledBy="t" onClose={noop} aria-busy style={{ top: 4 }} {...extras}>
        x
      </ModalShell>,
    );
    const box = /<div ([^>]*class="b"[^>]*)>/.exec(html)?.[1] ?? "";
    expect(box).toContain('aria-busy="true"');
    expect(box).toContain('style="top:4px"');
    expect(box).toContain('role="dialog"');
    expect(box).toContain('tabindex="-1"');
    expect(box).not.toContain('role="region"');
  });

  it("draws nothing while inactive", () => {
    expect(
      renderToString(
        <ModalShell wrap="w" scrim="s" className="b" labelledBy="t" onClose={noop} active={false}>
          x
        </ModalShell>,
      ),
    ).toBe("");
  });
});
