/**
 * The ladder's changes tab: whether any arm is ahead of the one it changes a rule of, what the picked one does
 * differently, how sure its gap is and which lots made it, and which rules changed on record; under Live, what
 * live trades by and what changed there. Every dollar, range and reading is the module's (`cli changes`); the page words them.
 */
import { useState, type ReactNode } from "react";
import type {
  BridgedResult,
  LadderChange,
  LadderChangeRule,
  LadderChanges,
  LadderLimits,
  LadderLiveChanges,
  LadderLotApart,
  LadderLotSide,
  LadderRuleChange,
  TradingMode,
} from "@console/shared";
import { useLadderChanges, useLadderLive, useLadderLiveChanges } from "../../lib/api";
import { plural } from "../../lib/format";
import { clock12 } from "../../lib/earningsToday";
import { armWords, ownLevels, pct, ruleName, ruleSide } from "../../lib/ladderWords";
import { roundAxis } from "../../lib/meicRecord";
import { armHref } from "../../components/armpage/ModuleArmPage";
import { Card } from "../../components/DataTable";
import { CardWait } from "../../components/CardWait";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { fmtUsd } from "../../components/summary/kit";
import { Lead } from "../Live/PortfolioCards";
import { Legend, NR, Rows, help, shortDay } from "../Earnings/EarningsParts";
import { PathOf } from "../Meic/MeicChanges";
import { AxisWords } from "../Meic/MeicRecord";
import { Cash, Foot, More } from "../Meic/SummarySlide";
import { priceWords } from "./LadderCostsTab";
import { ListDialog, MoreButton } from "./LadderDecisionsTab";
import { LadderHead, Unread } from "./LadderHead";

const PAGE_HELP = help("Ladder changes", [
  ["A change", "A paper arm that trades like another arm but for one rule. The two are set side by side to see what that rule is worth."],
  ["Paper and Live", "Changes are tried on paper only. Live trades one arm's rule, and its page says which and what was changed there."],
  ["Not proof of an edge", "An arm can be ahead of another and still lose money. The rule itself failed its tests on past prices."],
]);

export function LadderChangesHead({ mode, onMode }: { mode: TradingMode; onMode: (m: TradingMode) => void }) {
  return <LadderHead title="Ladder changes" help={PAGE_HELP} mode={mode} onMode={onMode} />;
}

const Layout = ({ children }: { children: ReactNode }) => (
  <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">{children}</div>
);

/** "$1,000", "$250.50": a setting, so never signed. */
const money = (v: number) => `$${v.toLocaleString("en-US", { minimumFractionDigits: v % 1 === 0 ? 0 : 2, maximumFractionDigits: 2 })}`;

/* ---------------------------------------------------------------- one change, in words */

type Said = Pick<LadderChange, "state" | "direction" | "against" | "sessions" | "to_go">;
const side = (c: Said) => `${c.direction === "better" ? "ahead of" : "behind"} ${armWords(c.against)}`;

/** The reading as a chip: its word, and its colour once the range is clear of zero. */
export function stateWords(c: Said, least: number): { word: string; tone: "ok" | "bad" | "" } {
  if (c.state === "ready") return { word: side(c), tone: c.direction === "better" ? "ok" : "bad" };
  if (c.state === "leaning") return { word: `leaning ${side(c)}`, tone: "" };
  if (c.state === "short") return { word: `${String(c.sessions)} of ${String(least)} sessions`, tone: "" };
  return { word: { cant: "can't tell yet", same: "the same so far", unused: "not used yet" }[c.state], tone: "" };
}

/** What stands behind the reading, in one sentence. */
export function whyWords(c: LadderChange, least: number): string {
  switch (c.state) {
    case "ready":
      return `The whole range is ${c.direction === "better" ? "above" : "under"} zero.`;
    case "leaning":
      return `The range still holds zero. About ${plural(c.to_go ?? 0, "more session")} would settle it at this pace.`;
    case "cant":
      return "The range holds zero, so the gap may be chance.";
    case "same":
      return "Both have stood at the same total at every close.";
    case "unused":
      return `No lot counted here has been held past day ${String(c.rules.own.target.hold_days)}. ${
        c.gap ? "The gap comes from which lots each arm had room for." : "There is nothing to read yet."
      }`;
    case "short":
      return c.since === null ? "One of the two has bought no lot yet." : `It is read after ${plural(least - c.sessions, "more session")}.`;
  }
}

/** Where an arm buys, in a few words. */
export function buysWords(r: Pick<LadderChangeRule, "entry" | "drop" | "target" | "levels" | "symbols">): string {
  const d = pct(ruleSide(r, "drop").flat);
  const words: Record<string, string> = {
    session: `${d} steps under the last close`,
    once: `${d} under the last close, one a day`,
    chain: `${d} under the last lot bought`,
    close_reset: `${d} steps, moved at the 4 PM close`,
  };
  return words[r.entry] ?? r.entry.replace(/_/g, " ");
}

/** What the arm does that the other does not, in one line. */
export function changeWords(c: Pick<LadderChange, "differs" | "rules" | "funds">): string {
  const { own, against } = c.rules;
  const says: Record<LadderChange["differs"][number], () => string> = {
    entry: () =>
      ({
        once: "one buy a day, not several",
        chain: "next level under the last lot, not the close",
        close_reset: "new levels from the 4 PM close, not the next morning",
      })[own.entry] ?? buysWords(own),
    drop: () => `buys at ${pct(own.drop)} steps, not ${pct(against.drop)}`,
    target: () =>
      own.target.hold_days === null
        ? `always sells at ${pct(own.target.gain)} over cost`
        : `after day ${String(own.target.hold_days)}, sells at breakeven`,
    gain: () => `sells at ${pct(own.target.gain)} over cost, not ${pct(against.target.gain)}`,
    size: () => "other lot sizes or limits",
    levels: () => ownLevels(own.levels).join("; ") || `no percentage of its own on ${Object.keys(against.levels ?? {}).join(" and ")}`,
  };
  // Every figure beside these words leaves out the lots of a fund only one of the two buys.
  const on = c.funds ? [`compared on ${c.funds.join(" and ")} only`] : [];
  if (c.differs.length === 0) return c.funds ? ["the same rule", ...on].join("; ") : "another setting differs";
  return [...c.differs.map((k) => says[k]()), ...on].join("; ");
}

/* ---------------------------------------------------------------- every change */

const EVERY_HELP = help("Every change under test", [
  [
    "The difference",
    "What each arm has made, sold and open together, after fees, counting only lots bought since the later of the two began. A lot the older arm already held is one the newer could never have bought. Two arms that buy different funds are compared on the ones both buy.",
  ],
  [
    "Gap per session",
    "How much more one arm's total moved than the other's, on average. The bar is its 95% range: a range that holds zero can be chance.",
  ],
  [
    "Ahead or behind",
    "Said only after 10 shared sessions, with the whole range on one side of zero. Leaning means as many sessions again would settle it.",
  ],
  ["Up to the last close", "A session still under way is not counted, so a reading does not move during the day."],
  ["Several at once", "With several changes under test, one can look clear by luck."],
]);

export function GapBar({ c, axis }: { c: LadderChange; axis: number }) {
  if (c.range === null || c.mean === null) return <span className="ldc-none">no gap until 10 sessions</span>;
  const [lo, hi] = c.range;
  const at = (v: number) => 50 + (v / axis) * 50;
  const tone = c.state !== "ready" ? "" : c.direction === "better" ? "is-worthless" : "is-stopped";
  return (
    <span className="ldc-gap">
      <span
        className="rg-line rc-line"
        role="img"
        aria-label={`${armWords(c.arm)}: gap per session ${fmtUsd(c.mean)}, 95% range ${fmtUsd(lo)} to ${fmtUsd(hi)}`}
      >
        <i className="rg-zero" />
        <i
          className={`rg-range ${tone}`}
          style={{ left: `${((at(lo) + at(hi)) / 2).toFixed(2)}%`, width: `${(at(hi) - at(lo)).toFixed(2)}%` }}
        />
        <i className="rg-mark" style={{ left: `${at(c.mean).toFixed(2)}%` }} />
      </span>
      <small>
        <Cash v={c.mean} /> per session
      </small>
    </span>
  );
}

/** How long the two have been compared, and the close a row's figures are as of when it is not the latest. */
const underWords = (c: LadderChange, to: string | null) =>
  c.since === null
    ? "no lot yet"
    : `${plural(c.sessions, "session")} since ${shortDay(c.since)}${c.state === "leaning" && c.to_go ? `, about ${String(c.to_go)} more` : ""}${
        c.to !== null && c.to !== to ? `, as of ${shortDay(c.to)}'s close` : ""
      }`;

function ChangeRow({
  c,
  to,
  axis,
  least,
  on,
  onPick,
}: {
  c: LadderChange;
  to: string | null;
  axis: number;
  least: number;
  on: boolean;
  onPick: () => void;
}) {
  const { word, tone } = stateWords(c, least);
  return (
    <li>
      <button type="button" className="ldc-row" aria-pressed={on} onClick={onPick}>
        <span className="ldc-name">
          <b>{armWords(c.arm)}</b>
          <small>{changeWords(c)}</small>
        </span>
        <span className="ldc-totals">
          {(
            [
              ["this change", c.total?.own],
              [armWords(c.against), c.total?.against],
            ] as const
          ).map(([name, v]) => (
            <span key={name}>
              <small>{name}</small>
              <span className="ey-n">{v === undefined ? NR : <Cash v={v} />}</span>
            </span>
          ))}
        </span>
        <b className="ey-n ldc-diff">
          <small>Difference</small>
          {c.gap === null ? NR : <Cash v={c.gap} />}
        </b>
        <GapBar c={c} axis={axis} />
        <span className="ldc-word">
          <span className={tone === "" ? "chip" : `chip chip-${tone}`}>{word}</span>
          <small>{underWords(c, to)}</small>
        </span>
      </button>
    </li>
  );
}

/** "3 can't tell, 2 not used yet": the rest, after the clear ones. */
export function restWords(rows: ReadonlyArray<Pick<LadderChange, "state">>): string {
  const names: Array<[LadderChange["state"], string]> = [
    ["leaning", "leaning"],
    ["cant", "can't tell"],
    ["same", "the same so far"],
    ["unused", "not used yet"],
    ["short", "short of sessions"],
  ];
  return names
    .map(([s, words]) => [rows.filter((r) => r.state === s).length, words] as const)
    .filter(([n]) => n > 0)
    .map(([n, words]) => `${String(n)} ${words}`)
    .join(", ");
}

export function EveryChange({ t, picked, onPick }: { t: LadderChanges; picked: string | null; onPick: (arm: string) => void }) {
  const axis = roundAxis(t.changes.flatMap((c) => c.range ?? []));
  const clear = t.changes.filter((c) => c.state === "ready").length;
  const unused = t.changes.filter((c) => c.state === "unused");
  return (
    <Card
      title="Every change under test"
      collapseKey="ladder-changes-every"
      className="lv-12 pf-cq"
      help={EVERY_HELP}
      warnings={
        <>
          {unused.length > 0 && (
            <WarnChip label={`${String(unused.length)} not used yet`} title="No lot is old enough">
              <p>
                {unused.map((c) => armWords(c.arm)).join(" and ")}: no lot counted has been held long enough for the falling target to act.
                A gap there comes from which lots each arm had room for.
              </p>
            </WarnChip>
          )}
          <WarnChip tone="plain" label="compares two arms only" title="Not proof of an edge">
            <p>A word here says which of two paper arms made more on the same days. It is no verdict on the ladder&apos;s rule.</p>
          </WarnChip>
          {t.to !== null && <span className="chip">to {shortDay(t.to)}&apos;s close</span>}
        </>
      }
    >
      {t.changes.length === 0 ? (
        <div className="ey-none">
          <b>Nothing under test</b>
          <p>No running arm changes a rule of another.</p>
        </div>
      ) : (
        <>
          <Lead
            value={`${String(clear)} of ${String(t.changes.length)}`}
            unit={clear === 1 ? "has a clear gap so far" : "have a clear gap so far"}
          >
            {restWords(t.changes)}
          </Lead>
          <div className="ldc-cols" aria-hidden="true">
            <span>Change</span>
            <span>Total, sold and open</span>
            <span>Difference</span>
            <span>Gap per session, 95% range</span>
            <span>So far</span>
          </div>
          <ul className="ey-rows ldc-list">
            {t.changes.map((c) => (
              <ChangeRow
                key={c.arm}
                c={c}
                to={t.to}
                axis={axis}
                least={t.min_sessions}
                on={c.arm === picked}
                onPick={() => onPick(c.arm)}
              />
            ))}
          </ul>
          <div className="ldc-axis">
            <AxisWords axis={axis} />
          </div>
          <Legend
            items={[
              ["is-stopped", "behind"],
              ["is-worthless", "ahead"],
              ["rg-gray", "can't call it yet"],
              ["ldc-key-mark", "average"],
            ]}
          />
        </>
      )}
      <Foot>
        <More to="/ladder/arms">Every arm</More>
        <More to="/ladder/performance">Performance</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- the picked one */

const ONE_HELP = help("One change", [
  ["The rules", "What each of the two does, line by line. The lines that differ are in white."],
  [
    "The chart",
    "The average gap per session as sessions add up, with its 95% range. A range that narrows around zero says there is little to find.",
  ],
  ["Under 10 sessions", "The line and range are drawn from the third session, but nothing is read from them before the tenth."],
]);

const fixed = (r: LadderChangeRule) => `${pct(r.target.gain)} over cost`;

/** The two rules as lines: what it is, the other arm's, this arm's, and whether they differ. */
export function ruleLines({ rules: { own, against } }: Pick<LadderChange, "rules">): Array<[string, string, string]> {
  const least = own.size.min_shares !== against.size.min_shares;
  const size = ({ size: s }: LadderChangeRule) =>
    `${money(s.lot_dollars)}, ${String(s.max_open_lots)} per fund, ${String(s.max_open_lots_total)} in all${least ? `, at least ${plural(s.min_shares, "share")}` : ""}`;
  const falls = [own, against].map((r) => r.target).find((x) => x.hold_days !== null);
  const buys: Array<[string, string, string]> = [
    ["Where it buys", buysWords(against), buysWords(own)],
    ["Lots and size", size(against), size(own)],
  ];
  const levels = ({ levels: x }: LadderChangeRule) => ownLevels(x).join("; ") || "none";
  if (levels(own) !== "none" || levels(against) !== "none") buys.push(["Funds at their own percentages", levels(against), levels(own)]);
  const funds = ({ symbols }: LadderChangeRule) => symbols?.join(", ") ?? "every fund";
  if (own.symbols || against.symbols) buys.push(["Funds it buys", funds(against), funds(own)]);
  if (falls === undefined) return [...buys, ["Sells at", fixed(against), fixed(own)]];
  const [hold, even] = [falls.hold_days!, falls.breakeven_days!];
  const later = (r: LadderChangeRule, words: string) => (r.target.hold_days === null ? fixed(r) : words);
  const last = (r: LadderChangeRule) => later(r, `${pct(r.target.floor ?? 0)} of cost, a loss`);
  return [
    ...buys,
    [`Day 0 to ${String(hold)}, sells at`, fixed(against), fixed(own)],
    [`Day ${String(hold + 1)} to ${String(even)}`, later(against, "breakeven after fees"), later(own, "breakeven after fees")],
    [`From day ${String(even + 1)}`, last(against), last(own)],
  ];
}

/** The funds two arms are compared on, where they do not buy the same ones. */
export const BothTrade = ({ c }: { c: Pick<LadderChange, "funds"> }) =>
  c.funds ? (
    <WarnChip tone="plain" label={`on ${c.funds.join(", ")} only`} title="The funds both trade">
      <p>The two do not buy the same funds. Lots of a fund only one of them buys are on neither side.</p>
    </WarnChip>
  ) : null;

/** Why the lots bought before the pair's first day are on neither side. */
export function LeftOut({ c }: { c: Pick<LadderChange, "since" | "restarted" | "left_out"> }) {
  const one = c.left_out.own + c.left_out.against === 1;
  const since = shortDay(c.since ?? "");
  return c.restarted ? (
    <p>Bought before {since}, when a rule last changed for one of the two. Lots from before it are on neither side.</p>
  ) : (
    <p>
      Bought before {since}, the first day on record for both. The newer arm could not have bought{" "}
      {one ? "it, so it is" : "them, so they are"} on neither side.
    </p>
  );
}

export function OneChange({ c, least }: { c: LadderChange; least: number }) {
  const left = c.left_out.own + c.left_out.against;
  const n = c.differs.length;
  return (
    <Card
      title={`${armWords(c.arm)}, against ${armWords(c.against)}`}
      collapseKey="ladder-changes-one"
      className="lv-12 pf-cq"
      help={ONE_HELP}
      warnings={
        <>
          {c.unpriced > 0 && (
            <WarnChip label={`${plural(c.unpriced, "session")} n/r`} title="No price at a close">
              <p>
                An open lot had no price at that close. The next one with a price carries its move, so the gap still adds up. These figures
                are as of {c.to === null ? "no close yet" : `${shortDay(c.to)}'s close`}.
              </p>
            </WarnChip>
          )}
          {n > 1 && (
            <WarnChip label={`${String(n)} rules differ`} title="More than one change">
              <p>The gap can say which arm did better, not which rule did it.</p>
            </WarnChip>
          )}
          {n === 1 && <span className="chip">one rule differs</span>}
          <BothTrade c={c} />
          {left > 0 && c.since !== null && (
            <WarnChip
              tone="plain"
              label={`${plural(left, "earlier lot")} left out`}
              title={c.restarted ? "Bought before a rule changed" : "Bought before both ran"}
            >
              <LeftOut c={c} />
            </WarnChip>
          )}
        </>
      }
    >
      <div className="ldc-two">
        <div>
          <Lead value={stateWords(c, least).word} unit="">
            {whyWords(c, least)}
          </Lead>
          <div className="ldc-rule-cols" aria-hidden="true">
            <span>Rule</span>
            <span>{armWords(c.against)}</span>
            <span>{armWords(c.arm)}</span>
          </div>
          <ul className="ey-rows ldc-rules">
            {ruleLines(c).map(([name, theirs, mine]) => (
              <li key={name} className={theirs === mine ? undefined : "is-changed"}>
                <b>{name}</b>
                <span>{theirs}</span>
                <span>{theirs === mine ? "the same" : mine}</span>
              </li>
            ))}
          </ul>
        </div>
        <PathOf
          key={c.arm}
          c={{ path: c.path, sessions: c.sessions, gap: c.path.at(-1)?.[1] ?? null }}
          colour="var(--accent)"
          needed={least}
          per="session"
          none="The chart starts at the fourth session both have run."
        />
      </div>
      <Foot>
        <More to={armHref("ladder", c.arm)}>Its arm page</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- the rules changed */

/** "$1,500 per lot, $4,600 in all, 3 open, 1 per fund": every limit the loop writes down, so a change to one shows. */
export function limitWords(l: LadderLimits): string {
  const parts = [
    l.lot_dollars === undefined ? null : `${money(l.lot_dollars)} per lot`,
    l.max_open_dollars === undefined ? null : `${money(l.max_open_dollars)} in all`,
    l.max_open_lots_total === undefined ? null : `${String(l.max_open_lots_total)} open`,
    l.max_open_lots === undefined ? null : `${String(l.max_open_lots)} per fund`,
    l.max_open_lots_per_group === undefined ? null : `${String(l.max_open_lots_per_group)} per group`,
  ];
  return parts.filter((x) => x !== null).join(", ");
}

/** The journal's own rows in the page's words; one it has no words for is shown as recorded. */
export function ruleChangeWords(r: LadderRuleChange, live: boolean): { title: string; now: string | null; was: string | null } {
  if (r.kind === "start") {
    if (live) return { title: "Live starts", now: r.limits?.now ? limitWords(r.limits.now) : null, was: null };
    return { title: "The record starts", now: plural(r.arms.length, "paper arm"), was: null };
  }
  if (r.kind === "joined")
    return {
      title: `${r.arms.map(armWords).join(" and ")} ${r.arms.length === 1 ? "joins" : "join"}`,
      now: "the other arms keep their rules",
      was: null,
    };
  if (r.limits !== null) {
    const [was, now] = [r.limits.was?.lot_dollars, r.limits.now?.lot_dollars];
    const title =
      was === undefined || now === undefined || was === now
        ? "Live's limits changed"
        : `Live lots made ${now > was ? "bigger" : "smaller"}`;
    return { title, now: r.limits.now && limitWords(r.limits.now), was: r.limits.was && limitWords(r.limits.was) };
  }
  if (r.key === "half_day_no_entries")
    return { title: "No new lot on a half day", now: "no new lot; held lots still sell", was: "bought on half days too" };
  if (r.key === "stale_quote_gate") {
    const s = Number(/(\d+)s/.exec(r.now ?? "")?.[1] ?? NaN);
    const age = Number.isNaN(s) ? "no recent quote" : `no quote for ${plural(Math.round(s / 60), "minute")}`;
    return { title: "No new buy on an old quote", now: `${age}, no new buy`, was: "a quote of any age could buy" };
  }
  if (r.key === "cap_on_fills")
    return {
      title: "The account's limits count open lots only",
      now: "each fund rests its own buys; a full account cancels them until a lot sells",
      was: "a resting buy counted as a lot",
    };
  if (r.key.startsWith("levels:"))
    return {
      title: "Its own percentages for a fund",
      now: r.now || "none: the arm's own on every fund",
      was: r.was || "none",
    };
  if (r.key.startsWith("symbols:"))
    return r.was === r.now
      ? { title: "Its funds are now listed", now: `${r.now ?? ""}, the ones it bought already`, was: null }
      : { title: "The funds it buys", now: r.now, was: r.was || null };
  const name = r.key.split(":")[0]!.replace(/_/g, " ");
  return { title: `${name.charAt(0).toUpperCase()}${name.slice(1)}`, now: r.now, was: r.was };
}

const RULES_HELP = help("Rule changes", [
  ["What is listed", "Each day a rule or a limit was changed, or an arm joined, as the loop wrote it down."],
  ["Restarts its count", "The two sides of such a change are not the same rule, so the arms it touched are compared from that day on."],
  ["Sessions since", "Trading days that are over, the day of the change included."],
]);

export function RuleChanges({ rules, live }: { rules: LadderRuleChange[]; live: boolean }) {
  return (
    <Card
      title={live ? "Live rule changes" : "Rule changes"}
      collapseKey={live ? "ladder-changes-live-rules" : "ladder-changes-rules"}
      className="lv-12 pf-cq"
      help={RULES_HELP}
      warnings={
        <WarnChip tone="plain" label="not added together" title="Before and after">
          <p>Results from before and after a rule change are not pooled when a change is judged.</p>
        </WarnChip>
      }
    >
      {rules.length === 0 ? (
        <div className="ey-none">
          <b>No record yet</b>
          <p>It starts with the first {live ? "order live sends" : "lot an arm buys"}.</p>
        </div>
      ) : (
        <ul className="ey-rows ldc-log">
          {rules.map((r) => {
            const { title, now, was } = ruleChangeWords(r, live);
            return (
              <li key={`${r.date} ${r.key}`}>
                <span className="ldc-date">{shortDay(r.date)}</span>
                <span className="ldc-what">
                  <b>{title}</b>
                  {now !== null && now !== "" && (
                    <small className="is-now">
                      {was === null ? "" : "now: "}
                      {now}
                    </small>
                  )}
                  {was !== null && was !== "" && <small>was: {was}</small>}
                </span>
                <span className="ldc-who">
                  {!live &&
                    r.kind !== "joined" &&
                    r.arms.map((a) => (
                      <span key={a} className="chip">
                        {armWords(a)}
                      </span>
                    ))}
                  {!live && r.arms.length === 0 && <span className="chip">every paper arm</span>}
                  {!live && r.restarts && (
                    <WarnChip label="restarts the count" title="Not the same rule">
                      <p>Sessions before this day are not compared with sessions after it.</p>
                    </WarnChip>
                  )}
                </span>
                <span className="ey-n">
                  {r.sessions}
                  <small>{r.sessions === 1 ? "session since" : "sessions since"}</small>
                </span>
              </li>
            );
          })}
        </ul>
      )}
      <Foot>
        <More to="/ladder/arms">Arms</More>
        {live && <More to="/ladder/changes?mode=paper">Paper changes</More>}
        <More to="/ladder/costs">Does paper fill like live?</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- the lots behind the gap */

const LOTS_HELP = help("The lots that differ", [
  ["What is listed", "Each buy only one of the two made, or that came out differently. The biggest differences are first."],
  [
    "One buy",
    "Every arm reads the same price at the same moment, about once a minute. Two lots stand side by side when both arms bought the fund at one reading.",
  ],
  ["The figures", "A sold lot is net, after fees. An open one is at the fund's bid, before fees, and its fees have a line below."],
  ["Adding up", "The lots, the ones both arms share and the open lots' fees come to the difference in the first card."],
]);

/** "paid 33.15, sold at 4% up, Nov 12", or that it was still open. */
export function lotWords(s: LadderLotSide, target: LadderChangeRule["target"], shares = false): string {
  const paid = `${shares ? `${plural(s.shares, "share")}, ` : ""}paid ${priceWords(s.paid)}`;
  if (s.open) return `${paid}, still open`;
  if (s.sold === null) return `${paid}, sold, day n/r`;
  const step = { gain: `at ${pct(target.gain)} up`, breakeven: "at breakeven", floor: `at ${pct(target.floor ?? 0)} of cost` }[
    s.stage ?? "gain"
  ];
  return `${paid}, sold ${s.above ? "over its target" : step}, ${shortDay(s.sold)}`;
}

function LotRow({ r, c }: { r: LadderLotApart; c: LadderChange }) {
  const sizes = r.own !== null && r.against !== null && r.own.shares !== r.against.shares;
  /** The arm's target at its own gain for the fund, where it has one. */
  const targetOf = (rule: LadderChangeRule) => ({ ...rule.target, gain: rule.levels?.[r.symbol]?.gain ?? rule.target.gain });
  const cell = (s: LadderLotSide | null, arm: string, rule: LadderChangeRule) => (
    <span className="ldc-side">
      <em>{armWords(arm)}</em>
      <small>{s === null ? "not bought" : lotWords(s, targetOf(rule), sizes)}</small>
      <span className="ey-n">{s === null ? <span className="muted">$0.00</span> : <Cash v={s.value} />}</span>
    </span>
  );
  return (
    <li>
      <span className="ldc-lot">
        <b>{r.symbol}</b>
        <small>
          {shortDay(r.bought)}
          {r.time !== null && `, ${clock12(r.time)}`}
        </small>
      </span>
      {cell(r.against, c.against, c.rules.against)}
      {cell(r.own, c.arm, c.rules.own)}
      <b className="ey-n">
        <Cash v={r.diff} />
      </b>
    </li>
  );
}

export const LotRows = ({ c, rows, children }: { c: LadderChange; rows: LadderLotApart[]; children?: ReactNode }) => (
  <>
    <div className="ldc-lot-cols" aria-hidden="true">
      <span>Lot bought</span>
      <span>{armWords(c.against)}</span>
      <span>{armWords(c.arm)}</span>
      <span>Difference</span>
    </div>
    <ul className="ey-rows ldc-lots">
      {rows.map((r, i) => (
        <LotRow key={`${r.symbol} ${r.bought} ${r.time ?? ""} ${String(i)}`} r={r} c={c} />
      ))}
      {children}
    </ul>
  </>
);

/** "12 lots both sold alike, 1 both still hold". */
export function alikeWords(a: { sold: number; open: number }): string {
  if (a.sold + a.open === 0) return "No lot came out the same";
  const sold = `${plural(a.sold, "lot")} both sold alike`;
  if (a.open === 0) return sold;
  return a.sold === 0 ? `${plural(a.open, "lot")} both still hold` : `${sold}, ${String(a.open)} both still hold`;
}

export function LotsApart({ c }: { c: LadderChange }) {
  const [all, setAll] = useState(false);
  const t = c.lots;
  const none = t === null || t.differ + t.alike.sold + t.alike.open === 0;
  const name = armWords(c.arm);
  const sum = (label: ReactNode, v: number, cls = "") => (
    <li className={`ldc-sum ${cls}`}>
      <span>{label}</span>
      <b className="ey-n">
        <Cash v={v} />
      </b>
    </li>
  );
  return (
    <Card
      title={
        none
          ? `${name}: its lots`
          : t.differ === 0
            ? `${name}: no lot differs`
            : `${name}: ${t.differ === 1 ? "the one lot that differs" : `the ${String(t.differ)} lots that differ`}`
      }
      collapseKey="ladder-changes-lots"
      className="lv-12 pf-cq"
      help={LOTS_HELP}
      warnings={
        <>
          <WarnChip tone="plain" label="open at the bid, before fees" title="Lots still open">
            <p>An open lot shows its change at the fund&apos;s bid. What buying and selling it costs is on a line of its own below.</p>
          </WarnChip>
          {c.to !== null && <span className="chip">to {shortDay(c.to)}&apos;s close</span>}
        </>
      }
    >
      {none || c.gap === null ? (
        <div className="ey-none">
          <b>Nothing to set side by side yet</b>
          <p>
            Only lots bought since both arms began, or since a rule last changed, are listed. There is none yet with a price at a close.
          </p>
        </div>
      ) : t.differ === 0 ? (
        <div className="ey-none">
          <b>Both arms made the same trades</b>
          <p>{alikeWords(t.alike)}, so there is no gap.</p>
        </div>
      ) : (
        <LotRows c={c} rows={t.rows.slice(0, t.differ - t.more.lots)}>
          {t.more.lots > 0 &&
            sum(
              <MoreButton n={t.differ} onOpen={() => setAll(true)}>
                {plural(t.more.lots, "more lot")}. See all
              </MoreButton>,
              t.more.diff,
            )}
          {sum(alikeWords(t.alike), 0)}
          {sum("Gap on lots sold, net", t.sold, "is-line")}
          {sum("Gap on open lots, at the bid", t.open)}
          {sum("Gap in the open lots' fees, estimated", t.fees)}
          {sum("Total, sold and open", c.gap, "is-line is-total")}
        </LotRows>
      )}
      {all && t !== null && (
        <ListDialog
          kick="paper"
          title={`${name}, against ${armWords(c.against)}: every lot that differs`}
          wide
          onClose={() => setAll(false)}
        >
          <div className="lx-cq">
            <LotRows c={c} rows={t.rows} />
          </div>
        </ListDialog>
      )}
      <Foot>
        <More to="/ladder/history">Every lot sold</More>
        <More to="/ladder/positions">Open lots</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- what each rule has done */

const DONE_HELP = help("Has each new rule done anything yet?", [
  ["Why it matters", "A rule that has not acted yet cannot have made a gap. Until it has, there is nothing to judge."],
  ["A falling target", "Lots sold at breakeven, or waiting there, counting only lots bought since both arms ran."],
  ["Another way to buy", "Lots that differ from the other arm's, and the day the first was bought."],
]);

const earliest = (day: string | null) => (day === null ? "" : `, ${shortDay(day)} at the earliest`);
const stepWords = (s: { sold: number; waiting: number }, at: string) =>
  [s.sold > 0 ? `${String(s.sold)} sold ${at}` : null, s.waiting > 0 ? `${String(s.waiting)} waiting ${s.sold > 0 ? "there" : at}` : null]
    .filter((x) => x !== null)
    .join(", ");

/** What a change has done so far, in one line. */
export function doneWords(c: Pick<LadderChange, "since" | "reached" | "lots" | "rules">): string {
  if (c.reached !== null) {
    const { breakeven, floor } = c.reached;
    const { hold_days, floor: least } = c.rules.own.target;
    const said = [stepWords(breakeven, "at breakeven"), stepWords(floor, `at ${pct(least ?? 0)} of cost`)].filter((x) => x !== "");
    return said.join("; ") || `no lot past day ${String(hold_days)} yet${earliest(breakeven.next)}`;
  }
  if (c.lots === null || c.lots.differ + c.lots.alike.sold + c.lots.alike.open === 0) return "no lot to compare yet";
  if (c.lots.first === null) return "no lot differs yet";
  const since = c.since === null ? "" : ` since ${shortDay(c.since)}`;
  return c.lots.differ === 1
    ? `1 lot differs${since}, bought ${shortDay(c.lots.first)}`
    : `${String(c.lots.differ)} lots differ${since}, the first bought ${shortDay(c.lots.first)}`;
}

export function RulesDone({ t }: { t: LadderChanges }) {
  const falls = t.changes.filter((c) => c.reached !== null);
  const floor = falls[0]?.rules.own.target;
  const at = `at ${pct(floor?.floor ?? 0)} of cost`;
  const next = falls.flatMap((c) => c.reached!.floor.next ?? []).sort()[0];
  const done = falls.flatMap((c) => {
    const said = stepWords(c.reached!.floor, "there");
    return said === "" ? [] : [`${armWords(c.arm)}: ${said}`];
  });
  return (
    <Card
      title="Has each new rule done anything yet?"
      collapseKey="ladder-changes-done"
      className="lv-12 pf-cq"
      help={DONE_HELP}
      warnings={
        <>
          {floor !== undefined && done.length === 0 && next !== undefined && (
            <WarnChip tone="plain" label={`${pct(floor.floor ?? 0)} step: ${shortDay(next)} at the earliest`} title="Not tried yet">
              <p>
                No open lot can reach day {(floor.breakeven_days ?? 0) + 1} before then. Until one does, that half of the falling target is
                untried.
              </p>
            </WarnChip>
          )}
          {t.to !== null && <span className="chip">to {shortDay(t.to)}&apos;s close</span>}
        </>
      }
    >
      <ul className="ey-rows ldc-done">
        {t.changes.map((c) => (
          <li key={c.arm}>
            <b>{armWords(c.arm)}</b>
            <span>
              {doneWords(c)}
              {c.to !== null && c.to !== t.to && `, as of ${shortDay(c.to)}'s close`}
            </span>
          </li>
        ))}
        {floor !== undefined && (
          <li>
            <b>
              Sells {at}, from day {(floor.breakeven_days ?? 0) + 1}
            </b>
            <span>{done.length === 0 ? "no lot yet" : done.join("; ")}</span>
          </li>
        )}
      </ul>
      <Foot>
        <More to="/ladder/history">Every lot sold</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- live */

const LIVE_HELP = help("Is live money testing a change?", [
  ["Never two rules at once", "Live trades one arm's rule. A change is tried on a paper arm first, beside the arm it would replace."],
  ["Bought under", "The rule written on each live lot when it was bought, over the whole live record."],
]);

/** "Every session, all 11 lots", or each rule with its own count. */
export function boughtWords(by: LadderLiveChanges["bought_by"]): string {
  if (by.length === 0) return "no lot yet";
  if (by.length === 1)
    return `${ruleName(by[0]!.entry, by[0]!.target)}, ${by[0]!.lots === 1 ? "its one lot" : `all ${String(by[0]!.lots)} lots`}`;
  return by.map((b) => `${ruleName(b.entry, b.target)}, ${plural(b.lots, "lot")}`).join("; ");
}

export function LiveTest({ t }: { t: LadderLiveChanges }) {
  return (
    <Card title="Is live money testing a change?" collapseKey="ladder-changes-live" className="lv-12 pf-cq" help={LIVE_HELP}>
      <div className="lx-two ldc-live">
        <Lead value="No" unit="live trades one rule">
          Changes are tried on paper.
        </Lead>
        <Rows
          rows={[
            { label: "Rule traded", value: t.arm === null ? NR : armWords(t.arm) },
            { label: "Bought under", value: boughtWords(t.bought_by) },
            { label: t.funds.length > 1 ? "Funds" : "Fund", value: t.funds.length === 0 ? NR : t.funds.join(", ") },
            { label: "Limits now", value: t.limits === null ? NR : limitWords(t.limits) },
          ]}
        />
      </div>
      <Foot>
        <More to="/ladder/summary">Live today</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- the tab */

/** The arm picked, or the first listed when what is picked elsewhere is no change. */
export const pickedOf = (t: LadderChanges, arm: string | null): LadderChange | undefined =>
  t.changes.find((c) => c.arm === arm) ?? t.changes[0];

export function LadderPaperChanges({
  res,
  arm,
  onArm,
}: {
  res: BridgedResult<LadderChanges> | undefined;
  arm: string | null;
  onArm: (arm: string) => void;
}) {
  if (res === undefined) return <CardWait shape="page" />;
  if (!res.ok || res.data === null) return <Unread error={res.error} what="changes" />;
  const one = pickedOf(res.data, arm);
  return (
    <Layout>
      <Section concept="edge" tag={null} question="Is any change ahead or behind?">
        <EveryChange t={res.data} picked={one?.arm ?? null} onPick={onArm} />
      </Section>
      {one !== undefined && (
        <Section concept="stand" tag={null} question="What does the picked change do?">
          <OneChange c={one} least={res.data.min_sessions} />
        </Section>
      )}
      <Section concept="live" tag={null} question="Which rules changed, and when?">
        <RuleChanges rules={res.data.rules} live={false} />
      </Section>
      {one !== undefined && (
        <>
          <Section concept="edge" tag={null} question="Which lots made the gap?">
            <LotsApart key={one.arm} c={one} />
          </Section>
          <Section concept="stand" tag={null} question="Has each new rule done anything yet?">
            <RulesDone t={res.data} />
          </Section>
        </>
      )}
    </Layout>
  );
}

export function LadderLiveChangesView({ res, absent }: { res: BridgedResult<LadderLiveChanges> | undefined; absent: boolean }) {
  if (absent)
    return (
      <Layout>
        <div className="ey-none">
          <b>Live has not run on this machine</b>
          <p>Its record starts the first time the live loop runs.</p>
        </div>
      </Layout>
    );
  if (res === undefined) return <CardWait shape="page" />;
  if (!res.ok || res.data === null) return <Unread error={res.error} what="live's changes" />;
  const { since, rules } = res.data;
  return (
    <Layout>
      <Section concept="edge" tag={null} question="Is anything being tested with real money?">
        <LiveTest t={res.data} />
      </Section>
      <Section concept="live" tag={null} question={`Which live rules changed${since === null ? "" : ` since ${shortDay(since)}`}?`}>
        <RuleChanges rules={rules} live />
      </Section>
    </Layout>
  );
}

const PaperTab = ({ arm, onArm }: { arm: string | null; onArm: (arm: string) => void }) => (
  <LadderPaperChanges res={useLadderChanges().data} arm={arm} onArm={onArm} />
);
const LiveTab = () => <LadderLiveChangesView res={useLadderLiveChanges().data} absent={useLadderLive().data?.ledger === "absent"} />;

export function LadderChangesTab({ mode, arm, onArm }: { mode: TradingMode; arm: string | null; onArm: (arm: string) => void }) {
  return mode === "live" ? <LiveTab /> : <PaperTab arm={arm} onArm={onArm} />;
}
