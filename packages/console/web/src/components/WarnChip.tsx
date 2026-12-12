import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { usePopover } from "../lib/useModalDialog";

// The gap kept between a hover card and the window's edge.
const EDGE_PX = 8;

/**
 * A warning as a chip with a hover card: the chip names it in a word or two, the card holds the full
 * text. The card shows on hover and on keyboard focus; a press pins it open (a touch screen has no
 * hover). Escape, a second press or a press outside closes it, and it stays closed while the chip
 * keeps focus or the pointer, until the pointer or focus leaves. `tone` is the chip's color: `warn`
 * (amber) for a caveat on a reading, `bad` (red) for something that breaks a figure, `plain` for a
 * reading that is not a warning. Cards carry these in their `warnings` slot, at the head's top right.
 */
export function WarnChip({
  tone = "warn",
  label,
  title,
  children,
  initiallyOpen = false,
}: {
  tone?: "warn" | "bad" | "plain";
  label: ReactNode;
  /** The hover card's heading; none draws the body alone. */
  title?: ReactNode;
  children: ReactNode;
  /** Only seeds the pinned state, for a test that renders on the server. */
  initiallyOpen?: boolean;
}) {
  const [pinned, setPinned] = useState(initiallyOpen);
  const [hushed, setHushed] = useState(false);
  // The card's left edge against the chip's, chosen when it is about to show; null lines up the right edges.
  const [shift, setShift] = useState<number | null>(null);
  const [hovered, setHovered] = useState(false);
  const box = useRef<HTMLSpanElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const cardId = useId();
  const close = () => {
    setPinned(false);
    setHushed(true);
  };
  usePopover(box, pinned, close, { returnTo: button });
  // A card open on hover alone has no focus to take a key: Escape anywhere closes it.
  useEffect(() => {
    if (!hovered || pinned || hushed) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.defaultPrevented) setHushed(true);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [hovered, pinned, hushed]);
  // The card opens under the chip, its right edge on the chip's, and is moved only as far as it takes
  // to stay inside the window: read when it is about to show, so it follows where the chip is now.
  const place = () => {
    const el = box.current;
    const card = el?.querySelector<HTMLElement>(".warn-card");
    if (!el || !card) return;
    const r = el.getBoundingClientRect();
    const width = Math.min(card.offsetWidth || 352, window.innerWidth - 2 * EDGE_PX);
    const left = r.right - width;
    const fit = Math.min(Math.max(left, EDGE_PX), window.innerWidth - EDGE_PX - width);
    setShift(fit === left ? null : fit - r.left);
  };
  const chip = tone === "plain" ? "chip" : `chip chip-${tone}`;
  const cls = ["warn-chip", pinned ? "is-pinned" : "", hushed ? "is-hushed" : ""].filter(Boolean).join(" ");
  return (
    <span
      className={cls}
      ref={box}
      onMouseEnter={() => {
        setHovered(true);
        setHushed(false);
        place();
      }}
      onFocus={place}
      onMouseLeave={(e) => {
        setHovered(false);
        // A closed card stays closed while the chip keeps focus; it opens again on the next hover or focus.
        if (!e.currentTarget.contains(document.activeElement)) setHushed(false);
      }}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setHushed(false);
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape" && !pinned && !hushed) {
          e.preventDefault();
          setHushed(true);
        }
      }}
    >
      <button
        ref={button}
        type="button"
        className={`${chip} warn-chip-btn`}
        aria-expanded={pinned}
        aria-describedby={cardId}
        onClick={() => {
          if (pinned) return close();
          place();
          setPinned(true);
          setHushed(false);
        }}
      >
        {label}
      </button>
      <div
        id={cardId}
        role="tooltip"
        className={`warn-card warn-card-${tone}`}
        style={shift === null ? undefined : { left: shift, right: "auto" }}
      >
        {title ? <span className="warn-card-title">{title}</span> : null}
        {children}
      </div>
    </span>
  );
}
