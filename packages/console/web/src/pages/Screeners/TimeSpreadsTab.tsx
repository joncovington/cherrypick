import { useMemo, type ReactNode } from "react";
import type { TimeSpreadsPayload } from "@console/shared";
import { CardHelpButton, HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { sortRows, useSortChoice } from "../../components/FilterSort";
import { GuideLink } from "../../components/GuideLink";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { useTimeSpreads } from "../../lib/api";
import { fmtCount, fmtGrouped, plural } from "../../lib/format";
import { getPref, usePrefsVersion, writePref } from "../../lib/prefs";
import { joinAccount, type Direction, type StructureKind, type TimeSpreadView } from "../../lib/timeSpreadView";
import { Legend, NR, at12, help, shortDay } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Pick, dayLabel } from "../Meic/SummarySlide";
import { DayStep, Drops, Empty, FindName, FunnelBody, Layout, Switch, useTradeJump, type Reason } from "./IncomeParts";
import { TimeTrade, capWords, reportUnknown } from "./TimeTrade";
import { useParamState } from "./ScreenerParts";
import { LOSS_STEPS, lossLimit } from "./creditRows";
import {
  START_LIMIT,
  TIME_SORTS,
  applyFilters,
  byName,
  flatOf,
  losesFlat,
  lossOf,
  namesDropped,
  nearestNames,
  ofKind,
  shortReason,
  spreadId,
  spreadsOf,
  strikesOf,
  tooBig,
  type NameRow,
  type TimeFilters,
} from "./timeRows";

/**
 * The time-spread scanner: the day's calendars and diagonals on the names whose front week is priced rich to
 * the back month, one row a name by its cheapest spread. Every figure is the scan's, and whether one is too big is
 * manage's sizing of the same day. NO TESTED EDGE (item 54), so the list is in name order, never by the volatility
 * gap or the estimate. A day with no spread says how near the names came and how often the scan finds any.
 */

const LIMIT_PREF = "maxLoss.time-spreads";
const KINDS = ["all", "calendars", "diagonals"] as const;
const DIRECTIONS: readonly Direction[] = ["bullish", "neutral", "bearish"];
const QUESTION = "Which time spreads fit?";
const money = (v: number) => `$${Math.round(v).toLocaleString("en-US")}`;

/** The tab's header beside its title: the ?, and the standing word that nothing here has an edge. */
export function TimeHead() {
  const { params } = useParamState();
  const { data } = useTimeSpreads(params.get("day"));
  return (
    <>
      <span className="pf-plain">
        <CardHelpButton cardTitle="time spreads" help={timeHelp(data)} />
      </span>
      <div className="mf-controls ly-head">
        <WarnChip label="no tested edge" title="No tested edge">
          <p>The idea is that a pricey front week is overpriced. Our study of it found no edge.</p>
          <p>Use the list to price a trade you already want. It is in name order on purpose.</p>
        </WarnChip>
      </div>
    </>
  );
}

export function timeHelp(d: TimeSpreadsPayload | undefined): CardHelpContent {
  const left = Object.entries(d?.dropped ?? {}).sort((a, b) => b[1] - a[1]);
  return {
    title: "Where these come from",
    body: (
      <>
        <HelpWarn title="No tested edge">
          <p>The study of this idea (item 54) failed: the gap did not predict profit after costs. It is not a reason to trade.</p>
        </HelpWarn>
        <HelpSection title="The trade">
          <p>
            Sell an option that expires in a week or two and buy one that expires in a month or two. A calendar uses one strike for both; a
            diagonal uses two.
          </p>
        </HelpSection>
        <HelpSection title="The names">
          <p>
            Every stock and fund whose options trade enough. One passes when its front week’s volatility is at least{" "}
            {d?.rule.minRatio ?? 1.15} times the back month’s, its options are not cheap for the name, it does not report before the back
            expiry, and it is not a small company.
          </p>
        </HelpSection>
        <HelpSection title="The money">
          <p>
            For one spread, after fees. The profit and loss are a model’s, for the day the first option expires: the later option is still
            open then, and what it is worth depends on volatility that day.
          </p>
        </HelpSection>
        <HelpSection title="Too big for the account">
          <p>Manage sizes each spread against the account’s own limits. One it did not size stays on the list, marked.</p>
        </HelpSection>
        {left.length > 0 ? (
          <HelpSection title="Spreads left out before the list">
            <ul>
              {left.map(([why, n]) => (
                <li key={why}>
                  {fmtCount(n)} {why}
                </li>
              ))}
            </ul>
          </HelpSection>
        ) : null}
        <GuideLink to="/help/screeners#the-income-lists" />
      </>
    ),
  };
}

/* --- what is left, and why --------------------------------------------------------------- */

const FUNNEL_HELP = help("What is left, and why", [
  ["The bar", "Every spread the scan built: the ones shown, then the ones each reason hides."],
  ["The switches", "Turn one off to bring those spreads back. They return marked with the reason."],
  ["Counted once", "A spread that fails for two reasons is counted under the first one, from the top."],
  ["Loss limit", "The most one spread may lose at the middle of the quotes. Remembered for next time."],
]);

function ScanChips({ d }: { d: TimeSpreadsPayload }) {
  const a = d.account;
  const moved = a !== null && a.sourceSession !== null && a.sourceSession !== d.day;
  return (
    <>
      {d.accountName ? (
        <span className="chip" title="This account’s own limits decide what is too big.">
          {d.accountName}
        </span>
      ) : null}
      {!d.complete || d.problem ? (
        <WarnChip label="scan cut short" title="Some names are missing">
          <p>The scan did not finish{d.problem ? ` (${d.problem})` : ""}.</p>
        </WarnChip>
      ) : null}
      {a === null && d.structures.length > 0 ? (
        <WarnChip label="not sized" title="No account sizing that day">
          <p>Nothing here has been checked against the account’s limits{d.accountNote ? `: ${d.accountNote}` : ""}.</p>
        </WarnChip>
      ) : null}
      {moved ? (
        <WarnChip label={`sized on ${shortDay(a.sourceSession!)}`} title="Sized from another day’s scan">
          <p>The account’s sizing read the {shortDay(a.sourceSession!)} scan, so what is too big may differ.</p>
        </WarnChip>
      ) : null}
      {a?.stressHold ? (
        <WarnChip label="account over its stress limit" title="New ideas are held back">
          <p>The account is over its own stress limit, so manage holds back every new trade.</p>
        </WarnChip>
      ) : null}
      {d.takenAt ? (
        <WarnChip label={`priced ${shortDay(d.day!)}, ${at12(d.takenAt)}`} title="Not a live price">
          <p>These are that morning’s prices. Get a new one before you send an order.</p>
        </WarnChip>
      ) : null}
    </>
  );
}

/* --- the names --------------------------------------------------------------------------- */

/** Rows drawn before the rest are asked for. */
const ROWS = 12;

function RowChips({ v, d, limit }: { v: TimeSpreadView; d: TimeSpreadsPayload; limit: number | null }) {
  const { s } = v;
  const loss = lossOf(s);
  const term = d.terms.find((t) => t.symbol === s.underlying) ?? null;
  const chip = (cls: string, words: string, title: string) => (
    <span key={words} className={`chip ${cls}`} title={title}>
      {words}
    </span>
  );
  const chips = [
    limit !== null && loss !== null && loss > limit
      ? chip("chip-warn", "over limit", `One spread can lose more than your ${money(limit)} limit.`)
      : null,
    tooBig(v) ? chip("chip-warn", "too big", `Too big for the account: ${capWords(v.binding)}.`) : null,
    v.state === "absent" ? chip("chip-warn", "not sized", "The account’s sizing does not hold this spread.") : null,
    losesFlat(s)
      ? chip("chip-warn", "loses if it stays put", `The estimate is a loss if the share has not moved by ${shortDay(s.front)}.`)
      : null,
    reportUnknown(s, term) ? chip("chip-warn", "earnings date?", "No next date is posted, so it may fall inside the trade.") : null,
    v.heldName
      ? chip("", "you hold this name", "An open position already uses this name.")
      : v.heldSector
        ? chip("", "you hold this sector", "An open position is in the same sector.")
        : null,
    s.leveraged ? chip("chip-warn", `${s.leveraged} fund`, "Resets daily: it can move in ways the estimate does not price.") : null,
  ].filter((c) => c !== null);
  return chips.length === 0 ? null : <div className="pk-chips">{chips}</div>;
}

function Names({
  rows,
  at,
  d,
  limit,
  sorted,
  fits,
  onPick,
}: {
  rows: NameRow[];
  at: NameRow;
  d: TimeSpreadsPayload;
  limit: number | null;
  sorted: string;
  fits: boolean;
  onPick: (symbol: string) => void;
}) {
  const { params, set } = useParamState();
  // The picked name is always in view: a link to one past the fold opens the whole list.
  const past = rows.indexOf(at) >= ROWS;
  const all = params.get("names") === "all" || past;
  const most = limit ?? Math.max(1, ...rows.map((r) => lossOf(r.v.s) ?? 0));
  const pairs = [...new Set(rows.map((r) => `sell ${shortDay(r.v.s.front)}, buy ${shortDay(r.v.s.back)}`))];
  return (
    <Card
      title={fits ? "Names with a spread that fits" : "Names with a spread left"}
      collapseKey="time-names"
      className="ss-card pk-names"
      help={help("The names", [
        ["Each row", "One name, by its cheapest spread that is shown. Pick it to see its graph and its other spreads."],
        ["59/50C", "A diagonal: the first strike is sold for the first expiry, the second bought for the later one. C is a call, P a put."],
        ["Most it can lose", limit === null ? "The bar is measured against the largest here." : "The bar is measured against your limit."],
        ["If it stays put", "A model’s estimate for the day the first option expires, with the share where the scan found it."],
      ])}
      warnings={
        <>
          {rows.some((r) => !r.v.s.trade) ? (
            <WarnChip label="before fees" title="An older scan">
              <p>This day was scanned before fees were counted, so its figures are before fees and it has no graph.</p>
            </WarnChip>
          ) : null}
          <span className="chip" title="Never ordered by the size of the gap or the estimate: neither has passed a test.">
            {sorted}
          </span>
          {pairs.length === 1 ? (
            <span className="chip" title="Every spread here sells the first expiry and buys the second.">
              {pairs[0]}
            </span>
          ) : null}
        </>
      }
    >
      <div className="pk-list is-spread">
        <div className="pk-row pk-row-head" aria-hidden="true">
          <span>Name</span>
          <span>
            Cheapest<i> spread</i>
          </span>
          <span>
            <i>Most it can lose{limit === null ? "" : `, of ${money(limit)}`}</i>
            <em>Can lose</em>
          </span>
          <span>Stays put</span>
        </div>
        <ul>
          {(all ? rows : rows.slice(0, ROWS)).map((r) => {
            const { s } = r.v;
            const loss = lossOf(s);
            const flat = flatOf(s);
            return (
              <li key={s.underlying} className={r === at ? "is-on" : undefined}>
                <button
                  type="button"
                  className="pk-row"
                  aria-pressed={r === at}
                  aria-label={`${s.underlying}: ${strikesOf(s)} ${s.kind}`}
                  onClick={() => onPick(s.underlying)}
                >
                  <span>
                    <b>{s.underlying}</b>
                    <small>{s.spot === null ? "" : fmtGrouped(s.spot)}</small>
                  </span>
                  <span className="pk-spread">
                    {strikesOf(s)}
                    <small>
                      {s.kind}
                      {r.more > 0 ? `, +${r.more}` : ""}
                      {pairs.length > 1 ? ` · ${shortDay(s.front)} / ${shortDay(s.back)}` : ""}
                    </small>
                  </span>
                  <span className="pk-far">
                    <i>
                      <i style={{ width: `${loss === null ? 0 : Math.min(100, (loss / most) * 100)}%` }} />
                    </i>
                    {loss === null ? NR : <Cash v={-loss} />}
                  </span>
                  <b>{flat === null ? NR : <Cash v={flat} />}</b>
                </button>
                <RowChips v={r.v} d={d} limit={limit} />
              </li>
            );
          })}
        </ul>
      </div>
      {rows.length > ROWS ? (
        <div className="pf-mores pf-push">
          <button
            type="button"
            className="pf-more"
            aria-expanded={all}
            onClick={() => (all && past ? set({ names: null, pick: null, spread: null }) : set("names", all ? null : "all"))}
          >
            {all ? "Fewer" : `All ${fmtCount(rows.length)}`}
          </button>
        </div>
      ) : null}
    </Card>
  );
}

/* --- the names with none, how near they came, and how often there are any ------------------ */

const listedNames = (d: TimeSpreadsPayload) => new Set(d.structures.map((s) => s.underlying));

/** Why each name of the day's universe has no spread; one the scan never reached is counted as that. */
function dropsOf(d: TimeSpreadsPayload): Record<string, number> {
  const unread = (d.universe ?? d.terms.length) - d.terms.length;
  return { ...namesDropped(d.terms, listedNames(d), d.shortlist), ...(unread > 0 ? { "Not read that day": unread } : {}) };
}

function NamesLead({ d }: { d: TimeSpreadsPayload }) {
  return (
    <Lead value={`${fmtCount(listedNames(d).size)} of ${fmtCount(d.universe ?? d.terms.length)}`} unit="names have a spread">
      every stock and fund whose options trade enough
    </Lead>
  );
}

const DROPS_HELP = help("Names with no spread", [
  ["The names", "Every stock and fund whose options trade enough."],
  ["The reasons", "A name is counted once, under the first test it did not pass."],
  ["No spread was usable", "The name passed, but each spread cost too much for what it could make or was too thin to trade."],
]);

function NoSpread({ d, wide }: { d: TimeSpreadsPayload; wide: boolean }) {
  return (
    <Card title="Names with no spread" collapseKey="time-dropped" className={`ss-card pk-dropped ${wide ? "lv-12" : ""}`} help={DROPS_HELP}>
      <NamesLead d={d} />
      <Drops dropped={dropsOf(d)} words={{}} />
      <div className="pf-mores pf-push">
        <GuideLink to="/help/screeners#the-income-lists" />
      </div>
    </Card>
  );
}

function Closest({ d }: { d: TimeSpreadsPayload }) {
  const near = nearestNames(d.terms, 8);
  const rule = d.rule.minRatio;
  const values = [...near.map((t) => t.ratio), ...(rule === null ? [] : [rule])];
  const lo = Math.min(...values) - 0.05;
  const hi = Math.max(...values) + 0.05;
  const x = (v: number) => `${((v - lo) / (hi - lo)) * 100}%`;
  return (
    <Card
      title="Closest names"
      collapseKey="time-near"
      className="ss-card lv-6"
      help={help("Closest names", [
        ["The ratio", "The front week’s volatility over the back month’s. Above 1, the next week is priced for more movement."],
        [
          "The order",
          "The highest ratio first, not how good a trade it is. One past the rule failed another test, or had no usable spread.",
        ],
      ])}
      warnings={
        <span className="chip" title="Sorted by the ratio, not by how good a trade it is.">
          highest first
        </span>
      }
    >
      {near.length === 0 ? (
        <Empty title="No name had both volatilities">The scan could not compare a front week with a back month that day.</Empty>
      ) : (
        <>
          <div className="pk-near-head" aria-hidden="true">
            <span>Name</span>
            <span />
            <span>Ratio</span>
            <span>Why there is no spread</span>
          </div>
          <ul className="pk-near-list">
            {near.map((t) => (
              <li key={t.symbol}>
                <b>{t.symbol}</b>
                <span className="pk-gap" aria-hidden="true">
                  <i className="is-reach" style={{ width: x(t.ratio) }} />
                  {rule === null ? null : <i className="is-rule" style={{ left: x(rule) }} />}
                  <i className="is-at" style={{ left: x(t.ratio) }} />
                </span>
                <b>{t.ratio.toFixed(2)}</b>
                <small>{t.passes ? "passed, no usable spread" : t.why.map(shortReason).join(", ")}</small>
              </li>
            ))}
          </ul>
          <Legend
            items={[
              ["pk-key is-shown", "front week’s volatility over the back month’s"],
              ...(rule === null ? [] : [["pk-key is-rule", `${rule}, what the rule needs`] as [string, string]]),
            ]}
          />
        </>
      )}
    </Card>
  );
}

function History({ d, cls }: { d: TimeSpreadsPayload; cls: string }) {
  const h = d.history;
  if (h.length === 0) return null;
  const most = Math.max(1, ...h.map((x) => x.names));
  const some = h.filter((x) => x.names > 0).length;
  return (
    <Card
      title="How often there is one"
      collapseKey="time-history"
      className={`ss-card pk-often ${cls}`}
      help={help("How often there is one", [
        ["The bars", "How many names had at least one spread, on each scan up to the day shown. Hover one for its day."],
        ["No bar", "A day the scan ran and found none. A day it did not run is left out."],
      ])}
    >
      <Lead value={`${some} of ${h.length}`} unit="sessions had at least one">
        {some < h.length ? "days with none are normal for this screen" : "every scan here found at least one"}
      </Lead>
      <div className="pk-hist">
        <div className="pk-hist-y" aria-hidden="true">
          <span>{most}</span>
          <span>0</span>
        </div>
        <div
          className="pk-hist-bars"
          role="img"
          aria-label={`names with a spread on each of the last ${h.length} sessions, ${most} at most`}
        >
          {h.map((x) => (
            <i
              key={x.day}
              className={x.names === 0 ? "is-none" : x.day === d.day ? "is-now" : undefined}
              style={{ height: `${(x.names / most) * 100}%` }}
              title={`${shortDay(x.day)}: ${plural(x.names, "name")}`}
            />
          ))}
        </div>
        <div className="pk-hist-x" aria-hidden="true">
          <span>{shortDay(h[0]!.day)}</span>
          {h.length > 1 ? <span>{shortDay(h[h.length - 1]!.day)}</span> : null}
        </div>
      </div>
      <Legend items={[["pk-key is-shown", "names with a spread, by session"]]} />
    </Card>
  );
}

/* --- the tab ----------------------------------------------------------------------------- */

function Unread({ children }: { children: ReactNode }) {
  return (
    <Section concept="add" tag={null} question={QUESTION}>
      <Card title="What is left, and why" collapseKey="time-funnel" className="lv-12 ss-card" help={FUNNEL_HELP}>
        {children}
      </Card>
    </Section>
  );
}

/** A day the scan built nothing: why, the last day it did, how near the names came, and how often it finds any. */
function Quiet({ d }: { d: TimeSpreadsPayload }) {
  const { set } = useParamState();
  const last = d.history.filter((x) => x.names > 0 && x.day !== d.day).pop();
  return (
    <>
      <Section concept="add" tag={null} question={QUESTION}>
        <Card
          title="What is left, and why"
          collapseKey="time-funnel"
          className="lv-12 ss-card"
          help={DROPS_HELP}
          warnings={<ScanChips d={d} />}
        >
          <div className="pk-funnel">
            <div>
              <Lead value={`0 of ${fmtCount(d.universe ?? d.terms.length)}`} unit="names have a spread">
                {d.passing
                  ? `${plural(d.passing, "name")} passed, but no spread was usable`
                  : "no name passed, so there is nothing to show"}
              </Lead>
              {last ? (
                <div className="pk-buttons">
                  <button type="button" className="btn" onClick={() => set({ day: last.day, pick: null, spread: null })}>
                    Go to {dayLabel(last.day)}, the last day with spreads
                  </button>
                </div>
              ) : null}
            </div>
            <Drops dropped={dropsOf(d)} words={{}} />
          </div>
        </Card>
      </Section>
      <Section concept="add" tag={null} question="How close did any come?">
        <Closest d={d} />
        <History d={d} cls="lv-6" />
      </Section>
    </>
  );
}

export function TimeSpreadsTab() {
  const { params, set, clear } = useParamState();
  const { data: d, isLoading, isError } = useTimeSpreads(params.get("day"));
  const [sort, setSort] = useSortChoice("time-spreads", "symbol");
  usePrefsVersion();
  const pick = params.get("pick");
  const jump = useTradeJump(pick);
  const views = useMemo(() => joinAccount(d?.structures ?? [], d?.account ?? null), [d]);
  const structure = params.get("structure");
  const kind: StructureKind | null = structure === "calendar" || structure === "diagonal" ? structure : null;
  const kinds = (
    <Pick
      label="kind"
      options={KINDS}
      value={kind === null ? "all" : kind === "calendar" ? "calendars" : "diagonals"}
      onPick={(k) =>
        set({ structure: k === "calendars" ? "calendar" : k === "diagonals" ? "diagonal" : null, pick: null, spread: null, names: null })
      }
    />
  );
  const day = d?.day ?? null;
  if (d === undefined || day === null || d.error !== null)
    return (
      <Layout>
        <div className="pk-controls">
          {kinds}
          {d && day !== null && d.days.includes(day) ? (
            <DayStep days={d.days} day={day} onDay={(x) => set({ day: x, spread: null })} />
          ) : null}
        </div>
        <Unread>
          {d === undefined ? (
            isError ? (
              <Empty title="The scan could not be read">The console asks again on its own.</Empty>
            ) : isLoading ? (
              <CardWait shape="table" rows={6} />
            ) : null
          ) : d.days.length === 0 ? (
            <Empty title="No scan yet">The scan runs at about 10:30 ET on a trading day.</Empty>
          ) : (
            <Empty title="This day’s scan could not be read">{d.error}</Empty>
          )}
        </Unread>
      </Layout>
    );

  const direction = DIRECTIONS.find((x) => x === params.get("direction")) ?? null;
  const limit = lossLimit(params.get("loss"), getPref(LIMIT_PREF), START_LIMIT);
  const all = ofKind(views, kind, direction);
  const f: TimeFilters = {
    allRisk: params.get("risk") === "all",
    allSizes: params.get("size") === "all",
    hideFlatLosers: params.get("flat") === "hide",
    hideLeveraged: params.get("leveraged") === "hide",
    limit,
    q: (params.get("q") ?? "").trim().toUpperCase(),
  };
  const { shown, hidden, over, big } = applyFilters(all, f);
  const by = TIME_SORTS.find((s) => s.id === sort.id) ?? TIME_SORTS[0]!;
  const rows = sortRows(byName(shown), by, false);
  const at = rows.find((r) => r.v.s.underlying === pick) ?? rows[0] ?? null;
  const mine = at === null ? [] : spreadsOf(views, at.v.s.underlying);
  // A spread belongs to the name it was picked on, never to the row that takes its place once that one is hidden.
  const byHand = at === null || at.v.s.underlying !== pick ? undefined : mine.find((v) => spreadId(v.s) === params.get("spread"));
  const picked = byHand ?? at?.v ?? null;
  const count = (test: (v: TimeSpreadView) => boolean) => shown.filter(test).length;
  const isOver = (v: TimeSpreadView) => limit !== null && (lossOf(v.s) ?? 0) > limit;
  // Said to fit only while the limit and the account's sizing both hold for everything shown.
  const fits = limit !== null && shown.length > 0 && shown.every((v) => v.state === "fits" && lossOf(v.s) !== null && !isOver(v));
  const capped = limit !== null && shown.every((v) => lossOf(v.s) !== null && !isOver(v));

  const gross = all.some((v) => !v.s.trade);
  const counted = gross ? "at the middle of the quotes, before fees" : "at the middle of the quotes, with the opening fee";

  const reasons: Reason[] = [
    ...(limit === null
      ? []
      : [
          {
            id: "risk",
            label: `Can lose more than ${money(limit)}`,
            why: `One spread, ${counted}.`,
            hidden: hidden.over,
            marked: count(isOver),
            on: !f.allRisk,
            control: (
              <Switch label={`can lose more than ${money(limit)}`} on={!f.allRisk} onChange={(on) => set("risk", on ? null : "all")} />
            ),
          },
        ]),
    {
      id: "size",
      label: "Too big for the account",
      why: "The account’s own sizing stops it: its risk per trade, its delta, or the buying power left.",
      hidden: hidden.big,
      marked: count(tooBig),
      on: !f.allSizes,
      control: <Switch label="too big for the account" on={!f.allSizes} onChange={(on) => set("size", on ? null : "all")} />,
    },
    {
      id: "flat",
      label: "Loses if the share stays put",
      why: "The estimate is a loss if the share is in the same place when the first option expires.",
      hidden: hidden.flat,
      marked: count((v) => losesFlat(v.s)),
      on: f.hideFlatLosers,
      control: <Switch label="loses if the share stays put" on={f.hideFlatLosers} onChange={(on) => set("flat", on ? "hide" : null)} />,
    },
    {
      id: "leveraged",
      label: "Leveraged funds",
      why: "Funds that reset daily: leveraged, inverse and volatility.",
      hidden: hidden.leveraged,
      marked: count((v) => Boolean(v.s.leveraged)),
      // A scan from before the marks existed cannot say which names are such funds.
      ...(all.length > 0 && all.every((v) => !v.s.trade) ? { off: "not known" } : {}),
      on: f.hideLeveraged,
      control: <Switch label="leveraged funds" on={f.hideLeveraged} onChange={(on) => set("leveraged", on ? "hide" : null)} />,
    },
    ...(f.q === ""
      ? []
      : [
          {
            id: "search",
            label: `Not matching “${f.q}”`,
            why: "The name search above.",
            hidden: hidden.unmatched,
            marked: 0,
            on: true,
            control: (
              <button type="button" className="pf-more" onClick={() => clear(["q"])}>
                Clear
              </button>
            ),
          },
        ]),
    {
      id: "limit",
      label: "Loss limit",
      off: limit === null ? "none" : money(limit),
      why: `The most one spread may lose, ${counted}. Remembered for next time.`,
      hidden: 0,
      marked: 0,
      on: false,
      control: (
        <input
          type="range"
          className="pk-slide"
          aria-label="Loss limit per spread"
          aria-valuetext={limit === null ? "no limit" : money(limit)}
          min={0}
          max={LOSS_STEPS.length - 1}
          step={1}
          value={LOSS_STEPS.indexOf(limit ?? 0)}
          onChange={(e) => {
            const v = LOSS_STEPS[Number(e.target.value)] ?? 0;
            void writePref(LIMIT_PREF, v);
            set("loss", null);
          }}
        />
      ),
    },
  ];

  const nearest = over.reduce<TimeSpreadView | null>((a, b) => (a === null || lossOf(b.s)! < lossOf(a.s)! ? b : a), null);
  const whys = [...new Set(big.map((v) => capWords(v.binding)))];
  const bigWhy = whys.length === 1 ? whys[0]! : "more than one of its limits stops them";
  const showAll = () => set({ risk: "all", size: "all", flat: null, leveraged: null, q: null });
  return (
    <Layout>
      <div className="pk-controls">
        {kinds}
        <DayStep days={d.days} day={day} onDay={(x) => set({ day: x, spread: null })} />
        <FindName value={params.get("q") ?? ""} onChange={(v) => set("q", v === "" ? null : v)} />
        <span className="pk-ends">
          <select
            className="pk-sort"
            aria-label="direction"
            value={direction ?? ""}
            onChange={(e) => set({ direction: e.target.value || null, pick: null, spread: null })}
          >
            <option value="">Any direction</option>
            <option value="bullish">Gains if it rises</option>
            <option value="neutral">Wants it to stay put</option>
            <option value="bearish">Gains if it falls</option>
          </select>
          <select className="pk-sort" aria-label="order" value={by.id} onChange={(e) => setSort({ id: e.target.value, reversed: false })}>
            {TIME_SORTS.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
          </select>
        </span>
      </div>
      {d.structures.length === 0 ? (
        <Quiet d={d} />
      ) : (
        <>
          <Section concept="add" tag={null} question={QUESTION}>
            <Card
              title="What is left, and why"
              collapseKey="time-funnel"
              className="lv-12 ss-card"
              help={FUNNEL_HELP}
              warnings={<ScanChips d={d} />}
            >
              <FunnelBody
                shown={shown.length}
                total={all.length}
                noun="Spreads"
                reasons={reasons}
                lead={
                  <Lead value={`${fmtCount(shown.length)} of ${fmtCount(all.length)}`} unit={fits ? "spreads fit" : "spreads shown"}>
                    {`on ${plural(rows.length, "name")}${capped && shown.length > 0 ? `, losing ${money(limit)} at most each${gross ? ", before fees" : ""}` : ""}`}
                  </Lead>
                }
              />
            </Card>
          </Section>
          <Section concept="add" tag={null} question="Which one, and what could it do?">
            {at === null || picked === null ? (
              <Card title="Names with a spread left" collapseKey="time-names" className="lv-12 ss-card">
                {all.length === 0 ? (
                  <Empty title="No spread of this kind on this day’s list">
                    The scan built {plural(views.length, "spread")} that day, of other kinds or directions.
                  </Empty>
                ) : (
                  <>
                    <Empty title="No spread fits">
                      {big.length > 0
                        ? `${plural(big.length, "spread")} ${big.length === 1 ? "is" : "are"} ${limit === null || f.allRisk ? "left" : `inside your ${money(limit)} limit`}, but too big for the account: ${bigWhy}.`
                        : nearest !== null && limit !== null
                          ? `${nearest.s.underlying} comes closest to your limit: one of its spreads can lose $${fmtGrouped(lossOf(nearest.s)!)}, over ${money(limit)}.`
                          : "The switches above say why each one is hidden."}
                    </Empty>
                    <div className="pk-buttons">
                      {big.length > 0 && big.length < all.length ? (
                        <button type="button" className="btn" onClick={() => set("size", "all")}>
                          Show the {fmtCount(big.length)} too big for the account
                        </button>
                      ) : null}
                      {over.length > 0 && over.length < all.length ? (
                        <button type="button" className="btn" onClick={() => set("risk", "all")}>
                          Show the {fmtCount(over.length)} over your limit
                        </button>
                      ) : null}
                      <button type="button" className="btn" onClick={showAll}>
                        {all.length === 1 ? "Show it anyway" : `Show all ${fmtCount(all.length)}`}
                      </button>
                    </div>
                  </>
                )}
              </Card>
            ) : (
              <>
                <Names
                  rows={rows}
                  at={at}
                  d={d}
                  limit={limit}
                  sorted={by.label}
                  fits={fits}
                  onPick={(symbol) => {
                    jump();
                    set({ pick: symbol, spread: null });
                  }}
                />
                <TimeTrade
                  key={at.v.s.underlying}
                  v={picked}
                  all={mine}
                  term={d.terms.find((t) => t.symbol === at.v.s.underlying) ?? null}
                  day={day}
                  limit={limit}
                  account={d.planAccount}
                  minRatio={d.rule.minRatio}
                  onSpread={(v) => set({ pick: at.v.s.underlying, spread: v === at.v ? null : spreadId(v.s) })}
                />
              </>
            )}
            <NoSpread d={d} wide={picked === null} />
            <History d={d} cls={picked === null ? "lv-12" : ""} />
          </Section>
        </>
      )}
    </Layout>
  );
}
