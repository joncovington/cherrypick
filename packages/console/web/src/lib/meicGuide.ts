/**
 * The fixed parts of MEIC's help tab: the question each tab answers, the words the pages use, and one
 * made-up condor drawn start to finish. Pure, so they are pinned without a DOM.
 */
import type { MeicGuide, MeicGuideArm, MeicGuidePastArm } from "@console/shared";
import { MEIC_SLIDES, navGroups, type MeicSlideId } from "../lightbox/navGroups";

/** What each tab answers. A tab added to the rail without a question here does not compile. */
const ANSWERS: Record<Exclude<MeicSlideId, "guide">, string> = {
  summary: "How did this session go?",
  arms: "How is each arm doing?",
  forest: "What do an arm's condors pay at the close?",
  attempts: "Why did it not enter more?",
  positions: "What is open, and how near is a stop?",
  history: "What did each closed condor do?",
  sessions: "Which days made or lost money?",
  exits: "Does a stop beat holding?",
  regime: "Which markets suit an arm?",
  performance: "Is an arm really making money?",
  report: "What is behind the losses?",
  costs: "How much do fees take?",
  changes: "Is any test ready to decide?",
};

/** The rail's own groups, each tab with its question. */
export function tabsByGroup() {
  return navGroups("meic", MEIC_SLIDES)
    .groups.map((g) => ({
      group: g.label ?? "",
      tabs: g.slides.flatMap((t) => (t.id === "guide" ? [] : [{ ...t, answers: ANSWERS[t.id as Exclude<MeicSlideId, "guide">] }])),
    }))
    .filter((g) => g.tabs.length > 0);
}

export const WORDS: ReadonlyArray<[word: string, means: string]> = [
  ["Arm", "One set of rules, traded on paper beside the others."],
  ["Control", "The plain arm most others are read against."],
  ["Credit", "What selling a condor pays you at the start."],
  ["Net", "What is left after every fee."],
  ["Wings", "The points between the strike sold and the one bought to cap the loss."],
  ["Short delta", "Roughly the chance, in percent, that the index ends past a strike it sold."],
  ["Paired session", "A day both arms closed a condor."],
  ["n/r", "Not recorded. It is not zero."],
];

/* --- one condor, made up -------------------------------------------------------------- */

const LEGS = { buyPut: 7380, sellPut: 7390, sellCall: 7520, buyCall: 7530 };
const CREDIT = 1.6;
const SOLD_AT = 7452;
const [LOW, HIGH] = [7350, 7560];

/** What the condor is worth at the close with the index at `price`, before fees. */
export function worthAt(price: number): number {
  const put = Math.min(LEGS.sellPut - LEGS.buyPut, Math.max(0, LEGS.sellPut - price));
  const call = Math.min(LEGS.buyCall - LEGS.sellCall, Math.max(0, price - LEGS.sellCall));
  return Math.round((CREDIT - put - call) * 100);
}

export const CONDOR = {
  best: worthAt(SOLD_AT),
  worst: worthAt(LOW),
  soldAt: SOLD_AT,
  low: LOW,
  high: HIGH,
  /** Where it neither makes nor loses. */
  even: [LEGS.sellPut - CREDIT, LEGS.sellCall + CREDIT] as const,
  corners: [LOW, LEGS.buyPut, LEGS.sellPut, LEGS.sellCall, LEGS.buyCall, HIGH].map((p) => [p, worthAt(p)] as const),
  legs: [
    [LEGS.buyPut, "buy put"],
    [LEGS.sellPut, "sell put"],
    [LEGS.sellCall, "sell call"],
    [LEGS.buyCall, "buy call"],
  ] as const,
};

/* --- the arms ------------------------------------------------------------------------- */

/** The entry day the bars are drawn over, in hours. */
export const DAY = [9.5, 16] as const;
export const hourOf = (clock: string) => {
  const [h, m] = clock.split(":").map(Number);
  return (h ?? 0) + (m ?? 0) / 60;
};
/** A share of the way across the day, held to it. */
export const across = (hour: number) => Math.min(100, Math.max(0, ((hour - DAY[0]) / (DAY[1] - DAY[0])) * 100));
/** `14:30` as `2:30`. */
export const clockWord = (clock: string) => {
  const [h, m] = clock.split(":");
  return `${String(((Number(h) + 11) % 12) + 1)}:${m ?? "00"}`;
};

/** Pressing an arm: held here whatever the page makes of it, and handed to the page only when it has a
 *  condor. The page drops an arm its era has none of, which would undo the press. */
export function pressArm(x: MeicGuide | undefined, arm: string, hold: (arm: string) => void, hand: (arm: string) => void): void {
  hold(arm);
  if (x?.arms.some((a) => a.arm === arm && a.first !== null) ?? false) hand(arm);
}

/** The arm whose card is open: the one asked for, else the first that is read against another. */
export function openedArm(x: MeicGuide, arm: string | null): MeicGuideArm | null {
  const tested = x.arms.filter((a) => a.against !== null);
  return tested.find((a) => a.arm === arm) ?? tested[0] ?? null;
}

const STATES: Record<Exclude<MeicGuidePastArm["state"], "gone">, string> = { live: "live only", ended: "ended", off: "off" };
/** How a stopped arm stands. */
export const stateWord = (p: MeicGuidePastArm) =>
  p.state === "gone" ? (p.arm.startsWith("advised:") ? "past study" : "not in the settings") : STATES[p.state];
