/**
 * A light that travels round a card's edge while its job runs (`.beam` in styles.css). It goes inside
 * the card, and only while something is running now: a queued, stalled or finished job has none. It is
 * decoration beside words that already say "running", so it is hidden from a screen reader.
 */
export function Beam() {
  return <span className="beam" aria-hidden="true" />;
}
