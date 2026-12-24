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
 * reading that is not a warning, `hold` (accent blue) for what a reading is judged on, `ok` (green)
 * for a check that is met, shown beside the ones that are not. Cards carry
 * these in their `warnings` slot, at the head's top right.
 */
export function WarnChip({
  tone = "warn",
  label,
  title,
  children,
  initiallyOpen = false,
}: {
  tone?: "warn" | "bad" | "plain" | "hold" | "ok";
  label: ReactNode;
  /** The hover card's heading; none draws the body alone. */
  title?: ReactNode;
  children: ReactNode;
  /** Only seeds the pinned state, for a test that renders on the server. */
  initiallyOpen?: boolean;
}) {
  const [pinned, setPinned] = useState(initiallyOpen);
  const [hushed, setHushed] = useState(false);
  // Where the card sits in the window, chosen when it is about to show. It is fixed, not absolute, so a
  // table's scroll box or a card's overflow cannot clip it; null until first placed.
  const [spot, setSpot] = useState<{ top: number; left: number } | null>(null);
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
    const left = Math.min(Math.max(r.right - width, EDGE_PX), window.innerWidth - EDGE_PX - width);
    setSpot({ top: r.bottom + 8, left });
  };
  // A fixed card does not move with the page: while it can show, it follows the chip through any scroll.
  const showing = pinned || (hovered && !hushed);
  useEffect(() => {
    if (!showing) return;
    const follow = () => place();
    window.addEventListener("scroll", follow, true);
    window.addEventListener("resize", follow);
    return () => {
      window.removeEventListener("scroll", follow, true);
      window.removeEventListener("resize", follow);
    };
    // place reads refs only; re-subscribing on each render would be needless.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showing]);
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
        style={spot === null ? undefined : { top: spot.top, left: spot.left }}
      >
        {title ? <span className="warn-card-title">{title}</span> : null}
        {children}
      </div>
    </span>
  );
}
