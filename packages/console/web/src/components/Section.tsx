import { useId, type ReactNode } from "react";

/**
 * A page's cards under the question they answer (2026-11-06 redesign): a tag naming the concept in its
 * colour, the question, then a row of cards that folds as the page narrows inside `.pf-layout`. Every
 * redesigned page uses this one, so the sections read alike across the suite.
 */

export type Concept = "stand" | "income" | "dir" | "risk" | "room" | "add" | "live" | "hist" | "edge";

const NAME: Record<Concept, string> = {
  stand: "where the book stands",
  income: "income",
  dir: "direction",
  risk: "movement risk",
  room: "room to act",
  add: "adding trades",
  live: "live",
  hist: "record",
  edge: "edge",
};

/** `tag` names the section in the colour of `concept`, where another tab's own words fit better; null draws
 *  the question alone. */
export function Section({
  concept,
  question,
  tag,
  id,
  children,
}: {
  concept: Concept;
  question: string;
  tag?: string | null;
  id?: string;
  children: ReactNode;
}) {
  const headId = useId();
  return (
    <section
      id={id}
      className={`pf-sec pf-c-${concept}`}
      {...(tag === null ? { "aria-labelledby": headId } : { "aria-label": tag ?? NAME[concept] })}
    >
      <div className="pf-sec-head">
        {tag === null ? null : <span className="pf-tag">{tag ?? NAME[concept]}</span>}
        <h3 id={tag === null ? headId : undefined}>{question}</h3>
      </div>
      <div className="pf-row">{children}</div>
    </section>
  );
}
