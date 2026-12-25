import { Children, useLayoutEffect, useRef, type ReactNode } from "react";

/** The underline's height in styles.css (`.study-tab-line`). */
const LINE_PX = 2;

/**
 * A row of `study-tab` buttons with one underline that slides to the selected tab (`--t-slide`).
 *
 * The line is measured from the tab marked `aria-selected`, after every render, so a label or a count
 * that changes width takes the line with it. It slides only when the selection changes: the first
 * draw and a resize put it straight in place.
 */
export function TabStrip({ children, className, label }: { children: ReactNode; className?: string; label?: string }) {
  const strip = useRef<HTMLDivElement>(null);
  const line = useRef<HTMLSpanElement>(null);
  const last = useRef<Element | null>(null);

  const place = (slide: boolean) => {
    const el = line.current;
    if (el === null) return;
    const tab = strip.current?.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]') ?? null;
    el.style.transition = slide && tab !== null && last.current !== null && last.current !== tab ? "" : "none";
    el.style.transform =
      tab === null
        ? "scaleX(0)"
        : `translate(${String(tab.offsetLeft)}px, ${String(tab.offsetTop + tab.offsetHeight - LINE_PX)}px) scaleX(${String(tab.offsetWidth)})`;
    last.current = tab;
  };

  useLayoutEffect(() => {
    const tab = strip.current?.querySelector('[role="tab"][aria-selected="true"]') ?? null;
    // A re-render in the middle of a slide leaves the slide alone unless the selection moved again.
    if (tab !== last.current || line.current?.getAnimations().length === 0) place(true);
  });

  const count = Children.count(children);
  useLayoutEffect(() => {
    const el = strip.current;
    if (el === null) return;
    let first = true;
    const watch = new ResizeObserver(() => {
      // The observer reports once on `observe`; the line is already in place then.
      if (first) first = false;
      else place(false);
    });
    watch.observe(el);
    for (const tab of el.querySelectorAll('[role="tab"]')) watch.observe(tab);
    return () => watch.disconnect();
  }, [count]);

  return (
    <div ref={strip} className={className === undefined ? "study-tabs" : `study-tabs ${className}`} role="tablist" aria-label={label}>
      {children}
      <span ref={line} className="study-tab-line" aria-hidden="true" />
    </div>
  );
}
