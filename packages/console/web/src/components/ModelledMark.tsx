import type { ReactNode } from "react";
import { MODELLED_KINDS, type ModelledCounts, type ModelledKind } from "@console/shared";
import { fmtMoney } from "../lib/format";
import { HelpWarn, type CardHelpContent } from "./CardHelp";

/**
 * The one marker for a close that was modelled rather than measured (#1742), for every kind
 * `MODELLED_KINDS` names. A row that counts such a close gets the chip, a card that counts one gets the
 * flag, and every table holding a marked row gets the note, which says in words what the chip's title
 * says, since a touch screen has no hover. Only a floor settlement is taken out of a "P&L without
 * them" figure; every kind is counted. Each `why` starts "its net is", which the note turns to "each
 * net is" for more than one.
 */
export const MODELLED_WORDS: Record<ModelledKind, { chip: string; one: string; many: string; why: string }> = {
  floor_settled: {
    chip: "floor",
    one: "settled at a floor",
    many: "settled at a floor",
    why: "its net is the floor value (the far legs at intrinsic), not a measured close",
  },
  estimated: {
    chip: "stand-in",
    one: "closed on a stand-in quote",
    many: "closed on a stand-in quote",
    why: "its net is priced with a near leg at its intrinsic value, not a quoted close",
  },
  bounded: {
    chip: "bounded",
    one: "closed beyond the stored band",
    many: "closed beyond the stored band",
    why: "its net is at the costly end of a far leg's range, not a quoted close",
  },
  no_official_close: {
    chip: "last-spot",
    one: "settled on the last stored spot",
    many: "settled on the last stored spot",
    why: "its net is the intrinsic value at the store's last spot, not at an official close",
  },
  fee_estimated: {
    chip: "est. fee",
    one: "on an estimated fee",
    many: "on an estimated fee",
    why: "its net is gross less the fee schedule's fee until the broker's is recorded, and the live kill check leaves it out until then",
  },
};

/** The kinds `counts` holds, in `MODELLED_KINDS` order, with their counts; none for absent or zero. */
function present(counts: ModelledCounts | undefined): Array<[ModelledKind, number]> {
  if (counts === undefined) return [];
  return MODELLED_KINDS.flatMap((k) => ((counts[k] ?? 0) > 0 ? [[k, counts[k]!] as [ModelledKind, number]] : []));
}

/** The counts of a list of rows' kinds (each row's `modelled`). */
export function countKinds(rows: ReadonlyArray<{ modelled?: readonly ModelledKind[] }>): ModelledCounts {
  const out: ModelledCounts = {};
  for (const r of rows) for (const k of r.modelled ?? []) out[k] = (out[k] ?? 0) + 1;
  return out;
}

type Counted = { floorSettled?: number; modelled?: ModelledCounts } | undefined;

/** A line's counts by kind (`AutomationsLine.modelled`); a line from a server before them, its floor count alone. */
export function lineCounts(line: Counted): ModelledCounts {
  if (line?.modelled !== undefined) return line.modelled;
  const n = line?.floorSettled ?? 0;
  return n > 0 ? { floor_settled: n } : {};
}

/** The kinds a line counts, for a row's chip. */
export function lineKinds(line: Counted): ModelledKind[] {
  return present(lineCounts(line)).map(([k]) => k);
}

/** A row's chip: "⚑ floor" (the ⚑ alone on a phone, where the note carries the words). Nothing for a measured row. */
export function ModelledChip({ kinds }: { kinds: readonly ModelledKind[] | undefined }) {
  const shown = MODELLED_KINDS.filter((k) => kinds?.includes(k));
  if (shown.length === 0) return null;
  const title = shown.map((k) => `${MODELLED_WORDS[k].one}: ${MODELLED_WORDS[k].why}`).join("; ");
  return (
    <span className="chip chip-warn modelled-chip" title={title}>
      ⚑<span className="modelled-chip-word"> {shown.map((k) => MODELLED_WORDS[k].chip).join(" · ")}</span>
    </span>
  );
}

/** The flag's words alone ("⚑ 1 floor"), for a tile whose flag is a string; undefined when there is nothing to flag. */
export function modelledFlagText(counts: ModelledCounts | undefined): string | undefined {
  const kinds = present(counts);
  return kinds.length === 0 ? undefined : `⚑ ${kinds.map(([k, n]) => `${String(n)} ${MODELLED_WORDS[k].chip}`).join(" · ")}`;
}

/**
 * The card's help with the modelled closes it counts set first, as a warning: a card's flag shows only
 * beside a ?, and opens it. `title` names the card for a help box made here, where it had none.
 */
export function withModelledHelp(
  help: CardHelpContent | undefined,
  counts: ModelledCounts | undefined,
  title: string,
): CardHelpContent | undefined {
  const kinds = present(counts);
  if (kinds.length === 0) return help;
  const warn = (
    <HelpWarn title="Modelled closes">
      <p>
        {kinds
          .map(([k, n]) => `${String(n)} ${n === 1 ? "close" : "closes"} counted here ${MODELLED_WORDS[k].one}: ${MODELLED_WORDS[k].why}.`)
          .join(" ")}{" "}
        This figure counts them as recorded.
      </p>
    </HelpWarn>
  );
  return {
    title: help?.title ?? title,
    body: (
      <>
        {warn}
        {help?.body}
      </>
    ),
  };
}

/** A tile's foot with the count it includes: "…; counts 1 trade settled at a floor". `base` alone when there is none. */
export function modelledFoot(counts: ModelledCounts | undefined, base: string): string {
  const kinds = present(counts);
  if (kinds.length === 0) return base;
  return `${base}; counts ${kinds.map(([k, n]) => `${String(n)} ${n === 1 ? "trade" : "trades"} ${MODELLED_WORDS[k].one}`).join(" and ")}`;
}

/** The chip beside a table's totals: "⚑ 1 at a floor · P&L without it $818.07". Nothing when none is counted. */
export function ModelledTotalChip({ counts, withoutFloor }: { counts: ModelledCounts | undefined; withoutFloor: number | null }) {
  const n = counts?.floor_settled ?? 0;
  if (n === 0) return null;
  const it = n === 1 ? "it" : "them";
  return (
    <span className="chip chip-warn modelled-total">
      ⚑ {String(n)} at a floor · {withoutFloor === null ? `no measured close without ${it}` : `P&L without ${it} ${fmtMoney(withoutFloor)}`}
    </span>
  );
}

/** A card's flag text: "⚑ 1 floor", beside any flag the card already has. Undefined when there is nothing to flag. */
export function modelledFlag(counts: ModelledCounts | undefined, existing?: ReactNode): ReactNode {
  const mark = modelledFlagText(counts);
  if (mark === undefined) return existing;
  if (existing === undefined || existing === null || existing === "") return mark;
  return (
    <>
      <span>{existing}</span>
      <span className="modelled-flag-sep" aria-hidden="true">
        ·
      </span>
      <span>{mark}</span>
    </>
  );
}

/**
 * The note under a table or card that counts a modelled close: how many, why, and, where a total is
 * shown, the P&L without the floor-settled ones (`withoutFloor`; null when none is measured).
 */
export function ModelledNote({
  counts,
  scope = "",
  noun = "close",
  withoutFloor,
  detail,
}: {
  counts: ModelledCounts | undefined;
  /** Where the count is from, e.g. "in these dates". */
  scope?: string;
  /** What one is called on this surface: "close", "structure", "trade". */
  noun?: string;
  /** The total without the floor-settled closes; undefined where the surface shows no total. */
  withoutFloor?: number | null;
  /** A last sentence, e.g. each row's figure without them where the table has no total. */
  detail?: string;
}) {
  const kinds = present(counts);
  if (kinds.length === 0) return null;
  const parts = kinds.map(([k, n]) => {
    const w = MODELLED_WORDS[k];
    const what = `${String(n)} ${n === 1 ? noun : `${noun}s`}${scope ? ` ${scope}` : ""} ${n === 1 ? w.one : w.many}`;
    return `${what}: ${n === 1 ? w.why : w.why.replace(/^its net is/, "each net is")}.`;
  });
  // Only the floor closes leave the figure, so the "without" speaks of them alone: "it"/"them" when they
  // are all the note counts, "the N at a floor" beside the other kinds.
  const floor = counts?.floor_settled ?? 0;
  const it = kinds.length > 1 ? `the ${String(floor)} at a floor` : floor === 1 ? "it" : "them";
  const without =
    withoutFloor === undefined || floor === 0
      ? ""
      : withoutFloor === null
        ? ` No measured ${noun} is left without ${it}.`
        : ` P&L without ${it} is ${fmtMoney(withoutFloor)}.`;
  return (
    <p className="modelled-note">
      ⚑ {parts.join(" ")}
      {without}
      {detail ? ` ${detail}` : ""}
    </p>
  );
}
