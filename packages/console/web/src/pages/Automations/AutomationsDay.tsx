/**
 * Automations › today, one session as it happened: what it made, what each automation did, and what comes next.
 * Three money figures stand side by side and are never added: open trades are before the cost of closing, closed
 * ones after every cost, and a settling one is an estimate.
 *
 * Every state, count and figure is the automations module's (`cli day`, read through `/api/automations/day`); this
 * page words and places them. `?date=` is the session (none is today, or the latest the ledger holds), `?auto=` the
 * automation picked and `?trade=` the trade whose strikes are drawn.
 */
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import type { AutomationDayAheadItem, AutomationDayCard, AutomationDayMoney, AutomationsDay, ModelledKind } from "@console/shared";
import { CardHelpButton } from "../../components/CardHelp";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { ExperimentalChip } from "../../components/ExperimentalChip";
import { ModelledChip, ModelledTotalChip, lineKinds, modelledFoot } from "../../components/ModelledMark";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { useAutomations, useAutomationsDay } from "../../lib/api";
import { byGroup, firstPick, gaps, isOpen, markedAt, nextUp, openOf, windowStart, type DayGroup } from "../../lib/automationsDay";
import { clock12 } from "../../lib/earningsToday";
import { etTimeOfDay } from "../../lib/etTime";
import { plural } from "../../lib/format";
import { TESTED_STATUS } from "../../lib/testedStatus";
import { Legend, NR, help, shortDay } from "../Earnings/EarningsParts";
import { agoWords } from "../Ladder/LadderHead";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Foot, More } from "../Meic/SummarySlide";
import { DayStep, Empty, Layout } from "../Screeners/IncomeParts";
import { useParamState } from "../Screeners/ScreenerParts";
import { AutomationDayPick } from "./AutomationDayPick";
import { automationHref } from "./automationsModels";

/* --- the header ----------------------------------------------------------------------------- */

const PAGE_HELP = help("Automations today", [
  ["Paper only", TESTED_STATUS["automations"]!.words],
  ["One session", "Every figure belongs to the session named on the page. The arrows step through the sessions, and the date lists them."],
]);

/** Whether the loop is running, by what the session asks of it: amber only when it should be and is not. */
export function LoopChip() {
  const last = useAutomations().data?.lastIteration;
  const day = useAutomationsDay(null).data;
  if (last === undefined || day === undefined || !day.ok) return null;
  if (!day.isToday || !day.tradingDay) return <span className="chip">market closed today</span>;
  if (day.sessionOver) return <span className="chip">loop done for the day</span>;
  const now = etTimeOfDay(Date.now());
  const ran = last === null ? "never ran" : `ran ${agoWords(last.ageSeconds)}`;
  if (now < "09:30") return <span className="chip">market opens at 9:30 AM</span>;
  if (last !== null && last.ageSeconds < 900) return <span className="chip">loop {ran}</span>;
  if (now < "09:35") return <span className="chip">loop starting</span>;
  return (
    <WarnChip label="loop not running" title="The paper loop">
      <p>It {last === null ? "never ran" : `last ${ran}`}. Nothing is entered or closed until it runs again.</p>
    </WarnChip>
  );
}

export function AutomationsTodayHead() {
  return (
    <>
      <span className="pf-plain">
        <CardHelpButton cardTitle="Automations today" help={PAGE_HELP} />
      </span>
      <span className="chip">paper</span>
      <ExperimentalChip id="automations" />
      <div className="mf-controls ly-head">
        <LoopChip />
      </div>
    </>
  );
}

/* --- what the day made ---------------------------------------------------------------------- */

const DAY_HELP = help("The day", [
  ["Three figures", "They are never added together. Each is a different kind of money."],
  ["Open trades", "How far they moved this session at the middle price, before the cost of closing."],
  ["Closed", "What closed or settled this session, less fees, settlement fees and slippage."],
  [
    "Settling",
    "Expired this session and not booked yet, worked out at the last price recorded. It becomes the real figure when the close posts.",
  ],
]);

/** A realized figure with trades settled at a floor in it says what it is without them. */
const withoutFloor = (m: AutomationDayMoney) => <ModelledTotalChip counts={m.realisedModelled} withoutFloor={m.realisedPriced} />;

function DayChips({ doc }: { doc: AutomationsDay }) {
  const marked = markedAt(doc);
  const stale = doc.cards.flatMap((c) =>
    c.positions.flatMap((v) => (v.settling?.time && v.mark?.time && v.mark.time < v.settling.time ? [{ name: c.name, v }] : [])),
  );
  return (
    <>
      {doc.halfDay ? (
        <WarnChip label="half day" title="The market closes early">
          <p>No automation enters on a half day.</p>
        </WarnChip>
      ) : null}
      {gaps(doc).map((g) => (
        <WarnChip key={`${g.from}${g.symbols.join()}`} label={`no prices to ${clock12(g.to)}`} title="A stretch with no prices">
          <p>
            No {g.symbols.join(" or ")} prices were recorded from {clock12(g.from)} to {clock12(g.to)}, so the rules due then could not be
            checked.
          </p>
        </WarnChip>
      ))}
      {stale.length > 0 ? (
        <WarnChip tone="plain" label="older marks" title="The estimate uses a later price">
          {stale.map(({ name, v }) => (
            <p key={v.positionId}>
              {name} was last marked at {clock12(v.mark!.time!)}; its estimate uses {v.symbol} at {clock12(v.settling!.time!)}.
            </p>
          ))}
        </WarnChip>
      ) : null}
      {withoutFloor(doc.book)}
      {marked === null ? null : (
        <span className="chip" title="The last minute the open trades were priced.">
          priced {clock12(marked)}
        </span>
      )}
    </>
  );
}

function DayCard({ doc }: { doc: AutomationsDay }) {
  const c = doc.counts;
  const b = doc.book;
  const closed = c.closed + c.settled;
  const groups = byGroup(doc.cards).filter((g) => g.id !== "off");
  const estimated = doc.cards.flatMap((x) => x.positions).filter((v) => v.settling !== null).length;
  const named = Object.entries(b.realisedModelled).some(([k, n]) => k !== "floor_settled" && (n ?? 0) > 0);
  return (
    <Card title="The day" collapseKey="automations-day" className="ad-card lv-12" help={DAY_HELP} warnings={<DayChips doc={doc} />}>
      <div className="ad-three">
        <Lead value={c.open === 0 ? "none" : <Cash v={b.change} />} unit={doc.isToday ? "open trades, today" : "open, that day"}>
          {c.open === 0 ? (
            "nothing is held"
          ) : (
            <>
              {c.open} open at the middle price, <Cash v={b.unrealised} /> since they opened
              {b.unmarked > 0 ? `; ${b.unmarked} n/r, not counted` : ""}
            </>
          )}
        </Lead>
        <Lead
          value={closed > 0 ? <Cash v={b.realised} /> : b.realised === null ? "none yet" : "none"}
          unit={doc.isToday ? "closed today, net" : "closed, net"}
        >
          {closed === 0
            ? b.realised === null
              ? "nothing has closed yet"
              : "nothing closed"
            : modelledFoot(named ? b.realisedModelled : {}, `${plural(closed, "trade")}, after every cost`)}
        </Lead>
        <Lead value={c.settling === 0 ? "none" : <Cash v={b.settling} />} unit={c.settling === 0 ? "settling" : "settling, estimated"}>
          {c.settling === 0
            ? "no expired trade is waiting"
            : modelledFoot(
                b.settlingFloor > 0 ? { floor_settled: b.settlingFloor } : {},
                estimated < c.settling
                  ? `${estimated} of ${plural(c.settling, "expired trade")} could be estimated`
                  : `${plural(c.settling, "expired trade")}, booked when the close posts`,
              )}
        </Lead>
      </div>
      {c.due === 0 ? (
        <p className="ad-due">No automation {doc.isToday && !doc.sessionOver ? "is" : "was"} due.</p>
      ) : (
        <>
          <p className="ad-due">
            <span>What the {c.due} due did</span>
            <b>
              {c.entered} of {c.due} entered
            </b>
          </p>
          <div className="pk-bar" role="img" aria-label={groups.map((g) => `${g.label}: ${g.cards.length}`).join(", ")}>
            {groups.map((g) => (
              <i key={g.id} className={`ad-g is-${g.id}`} style={{ flexGrow: g.cards.length }} title={`${g.label}: ${g.cards.length}`} />
            ))}
          </div>
          <ul className="mt-legend" aria-label="legend">
            {groups.map((g) => (
              <li key={g.id} title={g.why}>
                <i className={`ad-g is-${g.id}`} />
                {g.label.toLowerCase()} <b>{g.cards.length}</b>
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}

/* --- what each automation did --------------------------------------------------------------- */

const LIST_HELP = help("What each automation did", [
  ["The groups", "What happened when each was due. Pick a group to open its first automation, or an automation to see its trades."],
  ["Open", "How many trades it holds, of the most it may."],
  ["Closed net", "What closed or settled this session, after every cost. None means nothing of its own closed."],
  ["Open, today", "How far its open trades moved this session, at the middle price."],
]);

const NONE = <span className="muted">none</span>;

function RowChips({ c, group }: { c: AutomationDayCard; group: DayGroup }) {
  const d = c.decision;
  const count = (state: "closed" | "settled") => c.positions.filter((v) => v.state === state).length;
  const settling = c.positions.filter((v) => v.state === "settling").length;
  const kinds: ModelledKind[] = lineKinds({ modelled: c.realisedModelled });
  if (c.settlingFloor > 0 && !kinds.includes("floor_settled")) kinds.push("floor_settled");
  const missing = c.positions.filter((v) => isOpen(v) && v.changeToday === null).length;
  const chips = [
    d !== null && d.brief !== null && (group === "rule" || group === "unplaced" || group === "no_data") ? (
      <span key="why" className="chip chip-warn" title={d.words ?? undefined}>
        {d.brief}
      </span>
    ) : null,
    group === "pending" && d?.window ? (
      <span key="when" className="chip" title="The start of its entry window.">
        decides at {windowStart(d.window)}
      </span>
    ) : null,
    count("closed") > 0 ? (
      <span key="closed" className="chip" title="Closed this session by its own rules.">
        {count("closed")} closed
      </span>
    ) : null,
    count("settled") > 0 ? (
      <span key="settled" className="chip" title="Expired, and booked at the official close.">
        {count("settled")} settled
      </span>
    ) : null,
    settling > 0 ? (
      <span key="settling" className="chip" title="Expired, and estimated from the last price until the close posts.">
        settling, {c.settling === null ? "n/r" : "about "}
        {c.settling === null ? null : <Cash v={c.settling} />}
      </span>
    ) : null,
    missing > 0 && c.change !== null ? (
      <span
        key="missing"
        className="chip chip-warn"
        title="Not in its figure: no price was recorded for it, this session or the one before."
      >
        {missing} of {c.open} n/r
      </span>
    ) : null,
    kinds.length > 0 ? <ModelledChip key="modelled" kinds={kinds} /> : null,
  ].filter((x) => x !== null);
  return chips.length === 0 ? null : <div className="pk-chips">{chips}</div>;
}

function ListCard({ doc, picked, onPick }: { doc: AutomationsDay; picked: string; onPick: (name: string) => void }) {
  return (
    <Card title="What each automation did" collapseKey="automations-day-list" className="ad-card pk-names" help={LIST_HELP}>
      <div className="pk-list ad-list">
        <div className="pk-row pk-row-head" aria-hidden="true">
          <span>Automation</span>
          <span>Open</span>
          <span className="ad-closed">Closed net</span>
          <span>Open, {doc.isToday ? "today" : "that day"}</span>
        </div>
        {byGroup(doc.cards).map((g) => (
          <section key={g.id} aria-label={g.label}>
            <h4>
              <button type="button" className="ad-group" title={g.why} onClick={() => onPick(g.cards[0]!.name)}>
                <i className={`ad-g is-${g.id}`} />
                {g.id === "off" && g.cards.every((c) => c.open > 0) ? "Not due, still holding" : g.label} <span>{g.cards.length}</span>
              </button>
            </h4>
            <ul>
              {g.cards.map((c) => (
                <li key={c.name} className={c.name === picked ? "is-on" : undefined}>
                  <button type="button" className="pk-row" aria-pressed={c.name === picked} onClick={() => onPick(c.name)}>
                    <span>
                      <b>{c.name}</b>
                      <small>{[c.structure, c.symbol].filter(Boolean).join(", ") || "no longer in the config"}</small>
                    </span>
                    <span>{openOf(c)}</span>
                    <span className="ad-closed">{c.realised === null ? NONE : <Cash v={c.realised} />}</span>
                    <b>{c.open === 0 ? NONE : c.change === null ? NR : <Cash v={c.change} />}</b>
                  </button>
                  <RowChips c={c} group={g.id} />
                </li>
              ))}
            </ul>
          </section>
        ))}
        <div className="pk-row ad-total">
          <span>
            <b>All of them</b>
            {doc.book.unmarked > 0 ? <small>{doc.book.unmarked} n/r, not counted</small> : null}
          </span>
          <b>{doc.counts.open}</b>
          <b className="ad-closed">{doc.counts.closed + doc.counts.settled === 0 ? NONE : <Cash v={doc.book.realised} />}</b>
          <b>{doc.counts.open === 0 ? NONE : <Cash v={doc.book.change} />}</b>
        </div>
      </div>
      <Foot>
        <More to="/automations/decisions">Decisions</More>
        <More to="/automations/positions">Every position</More>
      </Foot>
    </Card>
  );
}

/** Rows drawn before the rest are asked for. */
const IDLE = 6;

function NotTrading({ doc }: { doc: AutomationsDay }) {
  const [all, setAll] = useState(false);
  const rows = all ? doc.notDue : doc.notDue.slice(0, IDLE);
  const few = doc.notDue.length > IDLE;
  return (
    <Card
      title={`Not trading ${doc.isToday ? "today" : "that day"}`}
      collapseKey="automations-day-idle"
      className="ad-card pk-dropped"
      help={help("Not trading", [
        ["Who is here", "Switched on, but not due that day and holding nothing. Then how many are switched off or retired."],
        ["The reasons", "From each automation's rules as they stand now."],
      ])}
    >
      <ul className="ad-idle">
        {rows.map((n) => (
          <li key={n.name}>
            <Link to={automationHref(n.name)}>{n.name}</Link>
            <span>{n.why}</span>
          </li>
        ))}
        {doc.off > 0 ? (
          <li>
            <b>{doc.off} switched off</b>
            <span>in their groups</span>
          </li>
        ) : null}
        {doc.retired > 0 ? (
          <li>
            <b>{doc.retired} retired</b>
            <span>their records are kept</span>
          </li>
        ) : null}
      </ul>
      <Foot>
        {few ? (
          <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
            {all ? "Fewer" : `All ${doc.notDue.length}`}
          </button>
        ) : null}
        <More to="/automations/groups">Groups</More>
        <More to="/automations/builder">Build a new one</More>
      </Foot>
    </Card>
  );
}

/* --- what happens next ---------------------------------------------------------------------- */

const ENDS = {
  close: (d: string) => `closes its ${d} trade`,
  roll: (d: string) => `rolls the short of its ${d} trade`,
  settle: (d: string) => `its ${d} trade expires`,
} as const;

function NextItem({ i }: { i: AutomationDayAheadItem }) {
  if (i.kind === "half_day")
    return (
      <li className="is-full">
        <i />
        <span />
        <span>{i.words}</span>
      </li>
    );
  const full = i.full === true;
  const holds =
    i.maxOpen == null ? ((i.holds ?? 0) > 0 ? `, holds ${i.holds}` : "") : (i.holds ?? 0) > 0 ? `, holds ${i.holds} of ${i.maxOpen}` : "";
  const from = i.entrySession === undefined ? "open" : shortDay(i.entrySession);
  const words =
    i.kind === "settles"
      ? "books its settlement"
      : i.kind === "closes"
        ? ENDS[i.how ?? "close"](from)
        : full
          ? holds.slice(2)
          : `may enter${holds}`;
  const rules = i.rules ?? [];
  return (
    <li className={i.kind !== "due" ? "is-end" : full ? "is-full" : undefined}>
      <i />
      <span className="ad-n">{i.time === null ? "–" : i.time === "morning" ? "Before 9:30" : clock12(i.time)}</span>
      <span>
        <Link to={automationHref(i.name)}>{i.name}</Link>
        <small>{words}</small>
      </span>
      {i.kind !== "due" ? (
        <span />
      ) : full ? (
        <span className="chip" title="It holds the most trades it may, so it cannot enter unless one closes first.">
          full
        </span>
      ) : rules.length === 0 ? (
        <span className="chip" title="It has no filter to pass: it enters when its time comes and it has room.">
          no rules
        </span>
      ) : (
        <WarnChip tone="plain" label={plural(rules.length, "rule")} title="What it checks first">
          <ul className="ad-checks">
            {rules.map((r, n) => (
              <li key={`${r.name}${n}`}>
                {r.name}: <b>{r.needs}</b>
              </li>
            ))}
          </ul>
        </WarnChip>
      )}
    </li>
  );
}

const DAY_NAMES: Record<string, string> = { Mon: "Monday", Tue: "Tuesday", Wed: "Wednesday", Thu: "Thursday", Fri: "Friday" };

function NextCard({ doc }: { doc: AutomationsDay }) {
  const next = nextUp(doc);
  if (next === null) return null;
  const { items, session, weekday } = next.list;
  const half = Math.ceil(items.length / 2);
  const kinds = new Set(items.map((i) => (i.kind === "due" ? (i.full ? "full" : "due") : i.kind === "half_day" ? "full" : "end")));
  const list = (part: AutomationDayAheadItem[], from: number) => (
    <ol className="ey-clock ad-next" start={from + 1}>
      {part.map((i, n) => (
        // One automation can settle or close several trades, so the place in the list keys it.
        <NextItem key={`${from + n}-${i.kind}-${i.name}`} i={i} />
      ))}
    </ol>
  );
  return (
    <Section concept="add" tag={null} question="What happens next?">
      <Card
        title={next.today ? "Later today" : `${DAY_NAMES[weekday] ?? weekday}, ${shortDay(session)}`}
        collapseKey="automations-day-next"
        className="ad-card lv-12"
        help={help("What happens next", [
          ["The order", "In the order it happens. Each automation acts in a short window that starts at the time shown."],
          ["Ends a trade", "By its dated rules. A profit target, a stop or an event can end a trade sooner, and is not listed."],
          ["Rules", "What it checks before it enters. The reading is taken then, so nobody knows yet whether it will pass."],
        ])}
        warnings={<span className="chip">times are Eastern</span>}
      >
        <div className="ad-nexts">
          {list(items.slice(0, half), 0)}
          {items.length > 1 ? list(items.slice(half), half) : null}
        </div>
        <Legend
          items={[
            ...(kinds.has("due") ? [["ad-key is-due", "may open a trade"] as [string, string]] : []),
            ...(kinds.has("end") ? [["ad-key is-end", "ends a trade"] as [string, string]] : []),
            ...(kinds.has("full") ? [["ad-key is-full", "cannot enter"] as [string, string]] : []),
          ]}
        />
      </Card>
    </Section>
  );
}

/* --- the page ------------------------------------------------------------------------------- */

/** Where the picked automation sits under the list (a tablet, a phone), a press brings its graph into view. Counted,
 *  so pressing the one already picked goes there too. Side by side, nothing moves. */
export function usePickJump(): () => void {
  const [presses, press] = useState(0);
  const seen = useRef(0);
  useEffect(() => {
    if (presses === seen.current) return;
    seen.current = presses;
    const list = document.querySelector(".pk-layout .pk-names");
    const pick = document.querySelector(".pk-layout .pk-trade");
    if (list === null || pick === null || pick.getBoundingClientRect().left > list.getBoundingClientRect().left + 8) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    pick.scrollIntoView({ block: "start", behavior: still ? "auto" : "smooth" });
  }, [presses]);
  return () => press((n) => n + 1);
}

function Stepper({ doc }: { doc: AutomationsDay }) {
  const { set } = useParamState();
  const day = doc.session ?? "";
  const days = [...new Set([...doc.sessions, ...(doc.latest === null ? [] : [doc.latest]), day])].sort().reverse();
  return (
    <div className="pk-controls">
      <DayStep days={days} day={day} onDay={(d) => set({ date: d === doc.latest ? null : d, trade: null })} />
    </div>
  );
}

export function AutomationsDayView() {
  const { params } = useParamState();
  const q = useAutomationsDay(params.get("date"));
  if (q.data === undefined)
    return (
      <Layout>
        {q.isError ? (
          <Empty title="The day could not be read">The console did not answer. It tries again by itself.</Empty>
        ) : (
          <CardWait shape="page" />
        )}
      </Layout>
    );
  return <DayView doc={q.data} />;
}

/** The day drawn from the module's document. */
export function DayView({ doc }: { doc: AutomationsDay }) {
  const { params, set } = useParamState();
  const jump = usePickJump();
  if (!doc.ok)
    return (
      <Layout>
        <WarnChip tone="bad" label="the day could not be read" title="The automations module did not answer" initiallyOpen>
          <p>{doc.error ?? "It gave no reason."}</p>
        </WarnChip>
      </Layout>
    );
  const picked = doc.cards.find((c) => c.name === params.get("auto")) ?? firstPick(doc.cards);
  const pick = (name: string) => {
    set({ auto: name, trade: null });
    jump();
  };
  return (
    <Layout>
      <div className="ad-layout">
        <Stepper doc={doc} />
        <Section concept="stand" tag={null} question={`What did ${doc.isToday ? "the day" : shortDay(doc.session ?? "")} make?`}>
          <DayCard doc={doc} />
        </Section>
        <Section concept="live" tag={null} question="What did each automation do?">
          {picked === undefined ? (
            <Card title="What each automation did" collapseKey="automations-day-list" className="ad-card pk-names" help={LIST_HELP}>
              <Empty title="Nothing to show">No automation was due, and none held a trade.</Empty>
            </Card>
          ) : (
            <>
              <ListCard doc={doc} picked={picked.name} onPick={pick} />
              <AutomationDayPick card={picked} doc={doc} trade={params.get("trade")} onTrade={(id) => set("trade", id)} />
            </>
          )}
          <NotTrading doc={doc} />
        </Section>
        <NextCard doc={doc} />
      </div>
    </Layout>
  );
}
