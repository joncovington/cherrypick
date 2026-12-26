import type { ReactNode } from "react";

/** One key of the keyboard, as the search box, the shortcut list and the top bar draw it. */
export function Key({ children }: { children: ReactNode }) {
  return <kbd className="key">{children}</kbd>;
}

export function SearchGlyph() {
  return (
    <svg className="search-glyph" viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="11" cy="11" r="6.5" />
      <path d="m16 16 4.5 4.5" />
    </svg>
  );
}
