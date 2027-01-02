/**
 * The automation picked on today's list: what its open trades did, its underlying through the session against the
 * strikes the picked trade sold, its trades and their money, and for one that stayed out the reading that stopped
 * it. Every figure is the module's (`cli day`), and the rows of a trade add up as the ledger wrote them.
 */
import type { AutomationDayCard, AutomationDayLeg, AutomationDayPath, AutomationDayPosition, AutomationsDay } from "@console/shared";
import { Card } from "../../components/DataTable";
import { ModelledChip } from "../../components/ModelledMark";
import { WarnChip } from "../../components/WarnChip";
import { DAY_GROUPS, graphScale, groupOf, isOpen, spreadLabels, toMinute, windowStart, windowWords } from "../../lib/automationsDay";
import { clock12 } from "../../lib/earningsToday";
import { fmtGrouped, plural } from "../../lib/format";
import { Legend, Rows, help, shortDay, type Row } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Cost, Foot, More } from "../Meic/SummarySlide";
import { automationHref, decisionHref, modelledOf } from "./automationsModels";

export const RIGHT: Record<string, string> = { P: "put", C: "call" };
export const strikeText = (k: number | null) => (k === null ? "n/r" : String(k));
const sold = (v: AutomationDayPosition): AutomationDayLeg[] => v.legs.filter((l) => (l.side ?? 0) < 0 && !l.far);

/* --- the graph ------------------------------------------------------------------------------ */

const HEIGHT = 220;

export function DayGraph({
  symbol,
  path,
  trade,
  checked,
  session,
  isToday,
}: {
  symbol: string;
  path: AutomationDayPath | null | undefined;
  /** The trade whose sold strikes are drawn. */
  trade?: AutomationDayPosition;
  /** The start of the entry window of one that stayed out. */
  checked?: string;
  session: string;
  isToday: boolean;
}) {
  if (!path)
    return (
      <p className="muted ad-nopath">
        {isToday
          ? `No ${symbol} prices recorded so far today.`
          : `No ${symbol} prices for this session: none were recorded, or it is older than the minute record, which goes back about seven sessions.`}
      </p>
    );
  const strikes =
    trade === undefined ? [] : sold(trade).flatMap((l) => (l.strike === null ? [] : [{ at: l.strike, right: l.right ?? "" }]));
  const { lo, hi } = graphScale(
    path.points.map((p) => p[1]),
    strikes.map((s) => s.at),
  );
  const x = (m: number) => (100 * (m - path.openMinute)) / (path.closeMinute - path.openMinute);
  const y = (v: number) => (100 * (hi - v)) / (hi - lo);
  const near = (m: number) => path.points.reduce((a, b) => (Math.abs(b[0] - m) < Math.abs(a[0] - m) ? b : a))[1];
  const off = (k: number) => k > hi || k < lo;
  const labels = spreadLabels(
    strikes.map((s) => Math.min(100, Math.max(0, y(s.at)))),
    (100 * 32) / HEIGHT,
  );
  const entry = trade !== undefined && trade.entrySession === session && trade.entryMinute !== null ? trade.entryMinute : null;
  const out = trade?.exit?.time ? toMinute(trade.exit.time) : null;
  const check = checked === undefined ? null : toMinute(checked);
  const ticks: number[] = [];
  for (let m = path.openMinute; m < path.closeMinute; m += 60) ticks.push(m);
  const said = `${symbol}: opened ${fmtGrouped(path.first.spot)}, low ${fmtGrouped(path.low)}, high ${fmtGrouped(path.high)}, last ${fmtGrouped(path.last.spot)} at ${clock12(path.last.time)}`;
  const at = (m: number, v: number) => ({ left: `${x(m).toFixed(2)}%`, top: `${Math.min(100, Math.max(0, y(v))).toFixed(2)}%` });
  return (
    <>
      <div className={`ad-graph ${strikes.length > 0 ? "has-strikes" : ""}`}>
        <div className="ad-plot" role="img" aria-label={said} title={said}>
          {path.gap ? <i className="ad-gap" style={{ left: 0, width: `${x(path.gap.toMinute).toFixed(2)}%` }} /> : null}
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            <polyline points={path.points.map(([m, v]) => `${x(m).toFixed(2)},${y(v).toFixed(2)}`).join(" ")} />
          </svg>
          {strikes.map((s, i) => (
            <div key={`${s.right}${s.at}`}>
              {off(s.at) ? null : <i className="ad-strike" style={{ top: `${y(s.at).toFixed(2)}%` }} />}
              <span className="ad-strike-label" style={{ top: `${labels[i]!.toFixed(2)}%` }}>
                <b>
                  {off(s.at) ? (s.at > hi ? "↑ " : "↓ ") : ""}
                  {strikeText(s.at)}
                </b>
                <small>{RIGHT[s.right] ?? s.right} sold</small>
              </span>
            </div>
          ))}
          {check === null ? null : (
            <i className="ad-checked" style={{ left: `${x(check).toFixed(2)}%` }}>
              <small className={x(check) < 20 ? "is-right" : undefined}>checked</small>
            </i>
          )}
          {entry === null ? null : <i className="ad-dot is-entry" style={at(entry, trade?.entrySpot ?? near(entry))} />}
          {out === null ? null : <i className="ad-dot is-exit" style={at(out, near(out))} />}
          <i className="ad-dot" style={at(path.last.minute, path.last.spot)} />
        </div>
        <div className="ad-times" aria-hidden="true">
          {ticks.map((m) => (
            <span key={m} style={{ left: `${x(m).toFixed(2)}%` }}>
              {((Math.floor(m / 60) + 11) % 12) + 1}:{String(m % 60).padStart(2, "0")}
            </span>
          ))}
        </div>
      </div>
      <Legend
        items={[
          ["ad-key is-path", symbol],
          ...(strikes.some((s) => !off(s.at)) ? [["ad-key is-strike", "strikes sold"] as [string, string]] : []),
          ...(strikes.some((s) => off(s.at)) ? [["ad-key is-off", "arrow: a strike off the graph"] as [string, string]] : []),
          ...(entry === null ? [] : [["ad-key is-entry", "entered"] as [string, string]]),
          ...(out === null ? [] : [["ad-key is-exit", "closed"] as [string, string]]),
          ...(check === null ? [] : [["ad-key is-checked", "when it checked its rules"] as [string, string]]),
          ["ad-key is-last", `last, ${fmtGrouped(path.last.spot)}`],
          ...(path.gap ? [["ad-key is-gap", "no prices recorded"] as [string, string]] : []),
        ]}
      />
    </>
  );
}

/* --- a trade's money ------------------------------------------------------------------------ */

const EXIT_HOW = { close: "Its rule closes it", roll: "Its rule rolls the short", settle: "Expires" } as const;

const entryRow = (v: AutomationDayPosition): Row => ({
  label: v.entryValue >= 0 ? "Taken in to open" : "Paid to open",
  value: <Cash v={v.entryValue} />,
});

/** `day` is the session as the page says it: "today", or "that day" on an earlier one. */
function openRows(v: AutomationDayPosition, session: string, day: string): Row[] {
  const at = v.mark?.time ? ` at ${clock12(v.mark.time)}` : "";
  return [
    entryRow(v),
    { label: `${(v.mark?.value ?? 1) < 0 ? "Cost to close" : "Worth"}${at}, middle price`, value: <Cash v={v.mark?.value ?? null} /> },
    { label: "Since it opened", value: <Cash v={v.unrealised} />, total: true },
    ...(v.entrySession === session ? [] : [{ label: `Of that, ${day}`, value: <Cash v={v.changeToday} />, part: true }]),
    { label: "Entry fees, not in the figure above", value: <Cost v={v.entryFees} /> },
    ...(v.nextExit === null
      ? []
      : [{ label: EXIT_HOW[v.nextExit.how], value: `${shortDay(v.nextExit.session)}, ${clock12(v.nextExit.time)}` }]),
  ];
}

type Ended = {
  exitValue: number | null;
  gross: number | null;
  fees: number | null;
  settlement: number | null;
  slippage: number | null;
  net: number | null;
};

const endedRows = (v: AutomationDayPosition, e: Ended, exit: string, net: string): Row[] => [
  entryRow(v),
  { label: exit, value: <Cash v={e.exitValue} /> },
  { label: "Gross", value: <Cash v={e.gross} />, total: true },
  { label: "Fees", value: <Cost v={e.fees} /> },
  { label: "Settlement fees", value: <Cost v={e.settlement} /> },
  { label: "Slippage", value: <Cost v={e.slippage} /> },
  { label: net, value: <Cash v={e.net} />, total: true },
];

export function Legs({ v }: { v: Pick<AutomationDayPosition, "legs" | "quantity" | "expiration"> }) {
  return (
    <ul className="ad-legs">
      {v.legs.map((l, i) => {
        const n = Math.abs(l.side ?? 1) * v.quantity;
        return (
          <li key={l.name ?? i}>
            <span>{(l.side ?? 0) < 0 ? "Sold" : "Bought"}</span>
            <b>
              {n > 1 ? `${n} × ` : ""}
              {strikeText(l.strike)} {RIGHT[l.right ?? ""] ?? l.right}
            </b>
            <span className="ad-n muted">{shortDay(l.expiry ?? v.expiration)}</span>
          </li>
        );
      })}
    </ul>
  );
}

function Trade({ v, session, day }: { v: AutomationDayPosition; session: string; day: string }) {
  const opened = `${v.entrySession === session ? (day === "today" ? "Opened today" : "Opened") : `Opened ${shortDay(v.entrySession)}`}${v.entryTime ? ` at ${clock12(v.entryTime)}` : ""}`;
  const from = v.entrySession === session ? "" : `, opened ${shortDay(v.entrySession)}`;
  if (v.exit !== null) {
    const x = v.exit;
    const settled = x.reason === "settlement";
    return (
      <section className="ad-trade">
        <h4>
          {settled ? `Settled${from}` : `Closed${x.time ? ` at ${clock12(x.time)}` : ""}${from}`}
          <ModelledChip kinds={modelledOf(v)} />
        </h4>
        <Legs v={v} />
        <Rows
          rows={endedRows(
            v,
            x,
            settled
              ? `Worth at ${v.symbol} ${x.settlePrice === null ? "n/r" : fmtGrouped(x.settlePrice)}`
              : (x.exitValue ?? 0) < 0
                ? "Paid to close"
                : "Received at the close",
            "Net",
          )}
        />
      </section>
    );
  }
  if (v.state === "settling") {
    const s = v.settling;
    return (
      <section className="ad-trade">
        <h4>
          Expired, not settled yet{from}
          <ModelledChip kinds={modelledOf(v)} />
          {s === null ? null : (
            <WarnChip tone="plain" label="estimated" title="Not booked yet">
              <p>
                Worked out at the last price recorded, {fmtGrouped(s.spot)}
                {s.time ? ` at ${clock12(s.time)}` : ""}. The real figure is booked when the official close posts, usually the next morning.
                {v.mark?.time && s.time && v.mark.time < s.time && v.mark.spot !== null
                  ? ` Its own last price was older: ${clock12(v.mark.time)}, with ${v.symbol} at ${fmtGrouped(v.mark.spot)}.`
                  : ""}
              </p>
            </WarnChip>
          )}
        </h4>
        <Legs v={v} />
        {s === null ? (
          <p className="muted ad-said">No price was recorded to estimate its settlement from.</p>
        ) : (
          <Rows rows={endedRows(v, s, `Worth at ${v.symbol} ${fmtGrouped(s.spot)}`, "Estimated net")} />
        )}
      </section>
    );
  }
  return (
    <section className="ad-trade">
      <h4>{opened}</h4>
      <Legs v={v} />
      <Rows rows={openRows(v, session, day)} />
    </section>
  );
}

function OpenTrades({
  trades,
  picked,
  day,
  onTrade,
}: {
  trades: AutomationDayPosition[];
  picked: AutomationDayPosition;
  day: string;
  onTrade: (id: string) => void;
}) {
  const one = new Set(trades.flatMap((v) => sold(v).map((l) => l.right)));
  const head = one.size === 1 ? `Sold ${RIGHT[[...one][0] ?? ""] ?? "strike"}` : "Sold put / call";
  return (
    <div className="ad-trades">
      <h4>Its open trades</h4>
      <div className="ad-trow ad-trow-head" aria-hidden="true">
        <span>Opened</span>
        <span>Expires</span>
        <span>{head}</span>
        <span>{day === "today" ? "Today" : "That day"}</span>
        <span className="ad-since">Since open</span>
      </div>
      <ul>
        {trades.map((v) => (
          <li key={v.positionId} className={v === picked ? "is-on" : undefined}>
            <button
              type="button"
              className="ad-trow"
              aria-pressed={v === picked}
              aria-label={`The trade opened ${shortDay(v.entrySession)}`}
              onClick={() => onTrade(v.positionId)}
            >
              <span>{shortDay(v.entrySession)}</span>
              <span>{shortDay(v.expiration)}</span>
              <span>
                {sold(v)
                  .map((l) => strikeText(l.strike))
                  .join(" / ") || "none"}
              </span>
              <b>
                <Cash v={v.changeToday} />
              </b>
              <b className="ad-since">
                <Cash v={v.unrealised} />
              </b>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* --- why it stayed out ---------------------------------------------------------------------- */

/** The reading on its own 0 to 100 line, with the part that lets it enter filled. */
function Reading({ card }: { card: AutomationDayCard }) {
  const g = card.decision?.gate;
  if (!g || g.scale === null || typeof g.value !== "number") return null;
  const [lo, hi] = g.scale;
  const pc = (v: number) => (100 * (Math.min(hi, Math.max(lo, v)) - lo)) / (hi - lo);
  const from = g.min ?? lo;
  const to = g.max ?? hi;
  return (
    <div className="ad-reading">
      <div role="img" aria-label={`${g.label} ${g.read ?? ""} on a scale of ${lo} to ${hi}; it needs ${g.needs ?? ""}`}>
        <i className="ad-allowed" style={{ left: `${pc(from)}%`, right: `${100 - pc(to)}%` }} />
        <i className="ad-at" style={{ left: `${pc(g.value)}%` }} />
      </div>
      <p aria-hidden="true">
        {[...new Set([lo, from, to, hi])].map((v) => (
          <span key={v} style={{ left: `${pc(v)}%` }}>
            {v}
          </span>
        ))}
      </p>
      <Legend
        items={[
          ["ad-key is-allowed", "where it may enter"],
          ["ad-key is-at", "the reading"],
        ]}
      />
    </div>
  );
}

function WhyNot({ card, lead }: { card: AutomationDayCard; lead: boolean }) {
  const d = card.decision;
  if (d === null) return null;
  const tries = d.checks === null ? null : `checked ${plural(d.checks, "time")}${d.window ? `, ${windowWords(d.window)}` : ""}`;
  const g = d.gate;
  if (lead && d.kind === "rule" && g?.read != null && g.needs !== null)
    return (
      <>
        <div className="pk-two">
          <Lead value={g.read} unit={`${g.label.slice(0, 2) === g.label.slice(0, 2).toUpperCase() ? g.label : g.label.toLowerCase()}`}>
            {d.checks === null
              ? "at its last check"
              : `the last of ${plural(d.checks, "check")}${d.window ? `, ${windowWords(d.window)}` : ""}`}
          </Lead>
          <Lead value={<span className="ad-needs">{g.needs}</span>} unit="needed">
            so it did not enter
          </Lead>
        </div>
        <Reading card={card} />
      </>
    );
  const words =
    d.kind === "pending" ? (d.window === null ? "It is due later today." : `It decides from ${windowStart(d.window)}.`) : (d.words ?? "");
  return (
    <div className={lead ? "ey-none" : "ad-also"}>
      <b>{d.kind === "pending" ? "Still to decide" : "It did not enter"}</b>
      <p>
        {words}
        {tries !== null && d.kind !== "pending" ? ` It ${tries}.` : ""}
      </p>
      {d.kind === "rule" ? <Reading card={card} /> : null}
    </div>
  );
}

function RuleList({ card }: { card: AutomationDayCard }) {
  if (card.rules.length === 0) return null;
  return (
    <div className="ad-rules">
      <h4>Every rule it checks</h4>
      <ul>
        {card.rules.map((r, i) => (
          <li key={`${r.name}${i}`}>
            <span>{r.name}</span>
            <b>{r.needs}</b>
            {r.stopped ? (
              <span className="chip chip-warn" title="The rule that kept it out on its last check.">
                stopped here
              </span>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

/* --- the card ------------------------------------------------------------------------------- */

const PICK_HELP = help("One automation", [
  [
    "The graph",
    "Its underlying through the session. The dashed lines are the strikes the picked trade sold. Pick another trade to draw its own.",
  ],
  ["Since it opened", "At the middle price, before the cost of closing. The entry fees are on a line of their own."],
  ["When it ends", "By its dated rules. A profit target, a stop or an event can end it sooner."],
  ["Why it stayed out", "Only the rule that stopped it has a saved reading. The others are listed so you can see what it looks for."],
]);

export function AutomationDayPick({
  card,
  doc,
  trade,
  onTrade,
}: {
  card: AutomationDayCard;
  doc: AutomationsDay;
  trade: string | null;
  onTrade: (id: string) => void;
}) {
  const session = doc.session ?? "";
  const open = card.positions.filter(isOpen);
  const ended = card.positions.filter((v) => !isOpen(v));
  const picked = open.find((v) => v.positionId === trade) ?? open[open.length - 1];
  const drawn = picked ?? ended[0];
  const group = groupOf(card);
  const said = DAY_GROUPS.find((g) => g.id === group)!;
  const out = group === "rule" || group === "unplaced" || group === "no_data" || group === "pending";
  const symbol = drawn?.symbol ?? card.symbol;
  const settling = ended.filter((v) => v.state === "settling");
  const done = ended.length - settling.length;
  const dayWord = doc.isToday ? "today" : "that day";
  const day = doc.isToday ? "today" : `on ${shortDay(session)}`;
  return (
    <Card
      title={card.name}
      collapseKey="automations-day-pick"
      className="ad-card pk-trade"
      help={PICK_HELP}
      warnings={
        <span className={`chip ${group === "entered" ? "chip-ok" : out && group !== "pending" ? "chip-warn" : ""}`} title={said.why}>
          {said.label.toLowerCase()}
        </span>
      }
    >
      {open.length > 0 ? (
        <div className="pk-two">
          <Lead value={<Cash v={card.change} />} unit={doc.isToday ? "open trades, today" : "open, that day"}>
            {card.maxOpen === null ? `${card.open} open` : `${card.open} open of the ${card.maxOpen} it may hold`}
            {card.unmarked > 0 ? `, ${card.unmarked} n/r` : ""}
          </Lead>
          <Lead value={<Cash v={card.unrealised} />} unit="since opening">
            at the middle price, before closing costs
          </Lead>
        </div>
      ) : ended.length > 0 ? (
        <div className="pk-two">
          {done > 0 ? (
            <Lead value={<Cash v={card.realised} />} unit="closed, net">
              {plural(done, "trade")}, after every cost
            </Lead>
          ) : null}
          {settling.length > 0 ? (
            <Lead value={<Cash v={card.settling} />} unit="settling, estimated">
              {plural(settling.length, "expired trade")}, not booked yet
            </Lead>
          ) : null}
        </div>
      ) : (
        <WhyNot card={card} lead />
      )}
      {symbol === null ? null : (
        <section className="ad-trade">
          <h4>
            {symbol} {day}
            {drawn === undefined
              ? ""
              : `, against ${drawn.entrySession === session ? "the trade it opened" : `its ${shortDay(drawn.entrySession)} trade`}`}
          </h4>
          <DayGraph
            symbol={symbol}
            path={doc.paths[symbol]}
            trade={drawn}
            checked={drawn === undefined && (group === "rule" || group === "unplaced") ? card.decision?.window?.split("–")[0] : undefined}
            session={session}
            isToday={doc.isToday}
          />
        </section>
      )}
      {open.length > 1 && picked ? <OpenTrades trades={open} picked={picked} day={dayWord} onTrade={onTrade} /> : null}
      {picked ? <Trade v={picked} session={session} day={dayWord} /> : null}
      {ended.map((v) => (
        <Trade key={v.positionId} v={v} session={session} day={dayWord} />
      ))}
      {out && card.positions.length > 0 ? <WhyNot card={card} lead={false} /> : null}
      {out ? <RuleList card={card} /> : null}
      <Foot>
        {card.due && card.decision?.kind !== "pending" ? (
          <More to={decisionHref(card.name, doc.session ?? "")}>Every rule it checked</More>
        ) : null}
        {out ? <More to={`/automations/entries#${encodeURIComponent(card.name)}`}>How often it enters</More> : null}
        <More to={automationHref(card.name)}>Its page</More>
        <More to={`/automations/groups?group=${encodeURIComponent(card.group ?? "_none")}&automation=${encodeURIComponent(card.name)}`}>
          Its group
        </More>
      </Foot>
    </Card>
  );
}
