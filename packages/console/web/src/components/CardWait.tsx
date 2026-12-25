/**
 * A card still waiting for its first answer: the usual shimmer line, holding about the height the
 * card will have, so the cards beneath it do not jump when the answer lands. `height` is a CSS
 * length, measured on the card with an ordinary day in it.
 */
export function CardWait({ height, width = "60%" }: { height: string; width?: string }) {
  return (
    <div style={{ minHeight: height }}>
      <span className="skeleton skeleton-text" style={{ width }} />
    </div>
  );
}
