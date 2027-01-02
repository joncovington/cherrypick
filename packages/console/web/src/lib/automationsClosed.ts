/** Automations › history in words: how a trade ended, and the color its ending has in the bar and the list. */

const ENDED: Record<string, { words: string; cls: string }> = {
  settlement: { words: "held to expiry", cls: "ac-held" },
  time: { words: "on its closing day", cls: "ac-time" },
  profit_target: { words: "at its target", cls: "ac-target" },
  stop: { words: "at its stop", cls: "ac-stop" },
  roll: { words: "rolled", cls: "ac-roll" },
  manual: { words: "closed by hand", cls: "ac-hand" },
  trailing_stop: { words: "at its trailing stop", cls: "ac-x1" },
  dte: { words: "at its days-left limit", cls: "ac-x2" },
  touch: { words: "when the price touched its level", cls: "ac-x3" },
  event: { words: "ahead of an event", cls: "ac-x4" },
  delta: { words: "at its delta limit", cls: "ac-x1" },
  signal: { words: "on its exit signal", cls: "ac-x2" },
  hold: { words: "after its set days", cls: "ac-x3" },
};

/** "held to expiry"; a reason with no words of its own reads as stored, and none as not recorded. */
export function endedWords(reason: string | null): string {
  if (reason === null || reason === "" || reason === "none" || reason === "unknown") return "ending not recorded";
  return ENDED[reason]?.words ?? reason.replace(/_/g, " ");
}

export const endedClass = (reason: string | null): string => ENDED[reason ?? ""]?.cls ?? "ac-other";

/** The filters that could hide a cycle of a rolled long, to take off on the way to it: the dates only when it closed
 *  outside them, and the ending, which the cycle does not say. Its automation and symbol are the opened trade's own. */
export function reach(
  c: { closedOn: string | null },
  f: { from: string | null; to: string | null; how: string | null },
): Record<string, null> {
  const day = c.closedOn ?? "";
  const outside = (f.from !== null && day < f.from) || (f.to !== null && day > f.to);
  return { ...(outside ? { from: null, to: null } : {}), ...(f.how === null ? {} : { how: null }) };
}

export const capital = (s: string): string => s.charAt(0).toUpperCase() + s.slice(1);
