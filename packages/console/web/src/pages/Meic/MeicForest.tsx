/**
 * MEIC's forest tab: one session's books at expiry. The arms are a list beside the chart; the one picked is
 * drawn with each of its condors behind it, its money from the payoff held to the settle down to its net, and
 * its condors on the chart's own prices. Below, where every arm's book pays and how much room it has.
 *
 * Everything is the forest read's, for the one symbol it draws, so the list, the figures and the chart agree.
 * The attempts read only says which arms checked and did not enter.
 */
import { useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { meicSetApartGroup, type TradingMode } from "@console/shared";
import { useAttempts, type AttemptsScope } from "../../components/Attempts";
import { CardWait } from "../../components/CardWait";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { etToday } from "../../lib/etTime";
import { fmtCash, fmtCount, plural } from "../../lib/format";
import { payoffWindow, type PayoffWindow } from "../../lib/meicArms";
import {
  addUp,
  bookMoney,
  condorRows,
  focusOf,
  forestBooks,
  listOrder,
  listValue,
  payAll,
  payZones,
  roomAt,
  stillOpen,
  type Book,
  type BookMoney,
  type CondorRow,
  type Zone,
} from "../../lib/meicForest";
import { Lead } from "../Live/PortfolioCards";
import { HeadCard, lineColours, noEntryWords, payoffLabel, useArmsForest } from "./MeicArms";
import type { ForestArm, MeicForest } from "./MeicForestCard";
import { ENDING_CLASS, type MeicScope } from "./MeicTables";
import { PayoffPlot, fmtPrice } from "./PayoffPlot";
import { Cash, Cost, Foot, More, Pick, condors, dayLabel, type MeicHeadProps } from "./SummarySlide";

const DASH = <span className="muted">–</span>;

/** A price or a distance to the point; XSP's, a tenth of SPX's, to a tenth. */
const points = (v: number, at: number) =>
  v.toLocaleString("en-US", { minimumFractionDigits: at < 1000 ? 1 : 0, maximumFractionDigits: at < 1000 ? 1 : 0 });

export function zoneWords(zones: Zone[]): string {
  if (zones.length === 0) return "nowhere";
  return zones
    .map((z) => {
      const [a, b] = [z.from === null ? null : points(z.from, z.from), z.to === null ? null : points(z.to, z.to)];
      return a === null ? (b === null ? "every price" : `below ${b}`) : b === null ? `above ${a}` : `${a} – ${b}`;
    })
    .join(", ");
}

/* --- the arms -------------------------------------------------------------------- */

interface Line {
  /** Null is every arm. */
  arm: string | null;
  name: string;
  condors: number;
  value: number | null;
  /** In place of a value, where there is none to give. */
  word: string | null;
  colour: string | null;
  apart: boolean;
}

export function listLines(books: Book[], open: boolean, colours: Map<string, string>): Line[] {
  const own = books.filter((b) => !b.apart);
  const lines = listOrder(books, open).map((b): Line => {
    const none = open && b.held === null;
    return {
      arm: b.arm,
      name: b.arm,
      condors: open ? (b.held?.positions.length ?? 0) : b.entered.positions.length,
      value: listValue([b], open),
      word: none ? "none open" : null,
      colour: colours.get(b.arm) ?? null,
      apart: b.apart,
    };
  });
  if (own.length < 2) return lines;
  const counted = lines.filter((l) => !l.apart && l.word === null);
  const every: Line = {
    arm: null,
    name: "Every arm",
    condors: counted.reduce((n, l) => n + l.condors, 0),
    value: listValue(own, open),
    word: counted.length === 0 ? "none open" : null,
    colour: null,
    apart: false,
  };
  return [every, ...lines];
}

const Swatch = ({ colour }: { colour: string | null }) => (
  <i className={colour === null ? "fo-key is-every" : "fo-key"} style={colour === null ? undefined : { background: colour }} />
);
const LineValue = ({ l }: { l: Line }) => (
  <span className="fo-val">{l.word === null ? <Cash v={l.value} /> : <span className="muted">{l.word}</span>}</span>
);

function ArmList({
  lines,
  on,
  open,
  notes,
  onPick,
}: {
  lines: Line[];
  on: string | null;
  open: boolean;
  notes: ReactNode;
  onPick: (arm: string | null) => void;
}) {
  const now = lines.find((l) => l.arm === on)!;
  const said = (l: Line) => `${l.name}, ${condors(l.condors)}, ${l.word ?? (l.value === null ? "n/r" : fmtCash(l.value))}`;
  return (
    <>
      <div className="fo-arms">
        <div className="fo-arms-head">
          <span>Arm</span>
          <span>{open ? "If it settles here" : "Net"}</span>
        </div>
        <ul>
          {lines.map((l) => (
            <li key={l.arm ?? ""} className={l.apart ? "is-apart" : undefined}>
              <button type="button" className="fo-arm" aria-pressed={l.arm === on} onClick={() => onPick(l.arm)}>
                <Swatch colour={l.colour} />
                <span className="fo-name">
                  <b>{l.name}</b>
                  <small>{condors(l.condors)}</small>
                </span>
                <LineValue l={l} />
              </button>
            </li>
          ))}
        </ul>
        {notes}
      </div>
      {/* Narrower, the same list is a menu: the select lies over a face that shows the line picked. */}
      <div className="fo-menu">
        <div className="fo-arm" aria-hidden="true">
          <Swatch colour={now.colour} />
          <span className="fo-name">
            <b>{now.name}</b>
          </span>
          <LineValue l={now} />
          <span className="fo-caret" />
        </div>
        <select aria-label="arm" value={on ?? ""} onChange={(e) => onPick(e.target.value === "" ? null : e.target.value)}>
          {lines.map((l) => (
            <option key={l.arm ?? ""} value={l.arm ?? ""}>
              {said(l)}
            </option>
          ))}
        </select>
        {notes}
      </div>
    </>
  );
}

/* --- the money --------------------------------------------------------------------- */

type Row = { label: string; value: ReactNode; title?: string } | null;

function Money({ value, unit, note, rows }: { value: ReactNode; unit: string; note: string; rows: Row[] }) {
  return (
    <>
      <Lead value={value} unit={unit}>
        {note}
      </Lead>
      <dl className="fo-money">
        {rows.map((r) =>
          r === null ? null : (
            <div key={r.label} title={r.title}>
              <dt>{r.label}</dt>
              <dd>{r.value}</dd>
            </div>
          ),
        )}
      </dl>
    </>
  );
}

/** What the closed condors made, from the payoff held to the settle down to the net. With no settle on
 *  record there is no such payoff, so it starts at the gross. */
export function closedRows(m: BookMoney, settle: number | null): Row[] {
  const settled = settle !== null && m.atSettle !== null;
  return [
    settled
      ? { label: `Held to the settle at ${fmtPrice(settle)}`, value: <Cash v={m.atSettle} /> }
      : {
          label: "Before fees",
          value: <Cash v={m.gross} />,
          title: "The day has no settlement price, so there is no payoff held to it",
        },
    settled ? { label: "What the stops changed", value: <Cash v={m.stops} /> } : null,
    settled && m.closedEarly > 0 ? { label: "What closing early changed", value: <Cash v={m.early} /> } : null,
    {
      label: "Fees",
      value: <Cost v={m.fees} />,
      title: m.settlementFees === null ? "Settlement was not recorded apart, so it is in here" : undefined,
    },
    { label: "Settlement fees", value: <Cost v={m.settlementFees} /> },
    {
      label: "Net",
      value: (
        <b>
          <Cash v={m.net} />
        </b>
      ),
    },
  ];
}

export function openRows(m: BookMoney, pnl: number[], zones: Zone[], spot: number | null): Row[] {
  const room = spot === null ? null : roomAt(zones, spot);
  const to = (v: number | null) => (v === null || spot === null ? "no strike held" : `${points(v, spot)} pts`);
  return [
    { label: "Best it can pay", value: <Cash v={Math.max(...pnl)} /> },
    { label: "Worst it can pay", value: <Cash v={Math.min(...pnl)} /> },
    { label: "Pays at", value: zoneWords(zones) },
    room === "outside" ? { label: "Room", value: "outside where it pays" } : null,
    room === null || room === "outside" ? null : { label: "Room below", value: to(room.below) },
    room === null || room === "outside" ? null : { label: "Room above", value: to(room.above) },
    m.closed > 0
      ? {
          label: m.stopped === m.closed ? "Already made, on stops" : "Already made",
          value: <Cash v={m.net} />,
          title: `${condors(m.closed)} closed, after fees; not in the figure above`,
        }
      : null,
  ];
}

/* --- the condors --------------------------------------------------------------------- */

const ROWS = 10;

const ENDS = [
  { key: "expired", word: "expired worthless" },
  { key: "settled", word: "settled in the money" },
  { key: "stopped", word: "stopped" },
  { key: "early", word: "closed early" },
  { key: "open", word: "still open" },
] as const;
const endOf = (r: CondorRow): (typeof ENDS)[number]["key"] => (r.ending === null || r.ending === "part" ? "open" : r.ending);
const endClass = (r: CondorRow) => (r.ending === null || r.ending === "part" ? "abd-open" : ENDING_CLASS[r.ending]);

export function CondorList({
  rows,
  span,
  spot,
  colours,
  onGo,
}: {
  rows: CondorRow[];
  /** The chart's first and last price. */
  span: [number, number];
  spot: number | null;
  /** Given where the rows are of more than one arm. */
  colours: Map<string, string> | null;
  onGo: (arm: string) => void;
}) {
  const mode = useSearchParams()[0].get("mode");
  const [all, setAll] = useState(false);
  const x = (v: number) => Math.min(100, Math.max(0, ((v - span[0]) / (span[1] - span[0])) * 100));
  const bar = (a: number, b: number) => ({ left: `${x(a).toFixed(2)}%`, width: `${(x(b) - x(a)).toFixed(2)}%` });
  const shown = all ? rows : rows.slice(0, ROWS);
  const open = rows.some((r) => endOf(r) === "open");
  const closed = rows.some((r) => endOf(r) !== "open");
  const href = (r: CondorRow) => {
    // One trade is opened there; a line of several leads to the arm's list.
    const q = new URLSearchParams(endOf(r) === "open" || r.ids.length > 1 ? {} : { trade: r.ids[0]! });
    if (mode !== null) q.set("mode", mode);
    return `/meic/${endOf(r) === "open" ? "positions" : "history"}?${q.toString()}`;
  };
  return (
    <div className="fo-condors">
      <div className="fo-condors-head">
        <span>Condors, by short strikes</span>
        <span>{open ? (closed ? "Net or credit" : "Credit") : "Net"}</span>
        <span>The same prices as the chart</span>
      </div>
      <ul>
        {shown.map((r) => {
          const strikes = `${fmtPrice(r.putStrike)} / ${fmtPrice(r.callStrike)}`;
          const word = r.held === null ? ENDS.find((e) => e.key === endOf(r))!.word : `${r.held} side still held`;
          const n = r.ids.length;
          return (
            <li key={r.key}>
              <Link
                to={href(r)}
                onClick={() => onGo(r.arm)}
                aria-label={`${colours === null ? "" : `${r.arm}, `}${strikes}${n > 1 ? `, ${condors(n)}` : ""}, ${word}, ${
                  endOf(r) === "open" ? `${fmtCash(r.credit)} in` : r.net === null ? "n/r" : fmtCash(r.net)
                }`}
              >
                <span className="fo-strikes">
                  {colours !== null && <Swatch colour={colours.get(r.arm) ?? null} />}
                  <b>{strikes}</b>
                  {n > 1 && <small>×{n}</small>}
                  {r.held !== null && <small>{r.held}s held</small>}
                </span>
                <span className="fo-val">
                  {endOf(r) === "open" ? <span className="muted">{fmtCash(r.credit)} in</span> : <Cash v={r.net} />}
                </span>
                <span className="fo-track" title={word}>
                  <i className="fo-wings" style={bar(r.putStrike - r.putWing, r.callStrike + r.callWing)} />
                  <i className={endClass(r)} style={bar(r.putStrike, r.callStrike)} />
                  {spot !== null && spot >= span[0] && spot <= span[1] && (
                    <i className="fo-at" style={{ left: `${x(spot).toFixed(2)}%` }} />
                  )}
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
      {rows.length > ROWS && (
        <button type="button" className="fo-more" onClick={() => setAll((v) => !v)}>
          {all ? "Show fewer" : `Show ${fmtCount(rows.length - ROWS)} more`}
        </button>
      )}
      <ul className="mt-legend abd-legend">
        {ENDS.filter((e) => rows.some((r) => endOf(r) === e.key)).map((e) => (
          <li key={e.key}>
            <i className={e.key === "open" ? "abd-open" : ENDING_CLASS[e.key]} />
            {e.word}
          </li>
        ))}
        <li>
          <i className="fo-wings" />
          wings
        </li>
      </ul>
    </div>
  );
}

/* --- the book ------------------------------------------------------------------------- */

const BOOK_HELP: CardHelpContent = {
  title: "A book at expiry",
  body: (
    <>
      <HelpSection title="The lines">
        <p>
          What the condors pay if the index settles at that price, before fees. While any condor is open it is what is still held. After the
          close it is every condor the day entered, as if nothing had been stopped. It is never a mark.
        </p>
      </HelpSection>
      <HelpSection title="The figures">
        <p>
          After the close they run from what the book would have paid held to the settle, through what the stops and any early closes
          changed and the fees, to the net. Before it, the large figure is what the open condors pay if the index settles where it is now,
          before fees. A condor with one side stopped counts as the side it holds plus what the stop booked.
        </p>
      </HelpSection>
      <HelpSection title="Per condor">
        <p>Divides each line by its condors, so books of different sizes read on one scale. The figures stay the whole book&apos;s.</p>
      </HelpSection>
      <HelpSection title="Which arms">
        <p>
          Every arm adds up the arms but control and past advisor arms, which trade far more often. Each of those has its own line in the
          list. The condors are those of the symbol drawn.
        </p>
      </HelpSection>
    </>
  ),
};

const SCALES = ["Book total", "Per condor"] as const;

export function ForestBook({
  forest,
  books,
  focus,
  colours,
  idle,
  live,
  onPick,
  onGo,
}: {
  forest: MeicForest;
  books: Book[];
  /** Null is every arm. */
  focus: Book | null;
  colours: Map<string, string>;
  /** Arms that checked an entry and made none. */
  idle: string[];
  live: boolean;
  onPick: (arm: string | null) => void;
  /** A link to another tab is followed: that tab reads this arm. */
  onGo: (arm: string | null) => void;
}) {
  const [scale, setScale] = useState<(typeof SCALES)[number]>("Book total");
  const open = stillOpen(forest);
  const spot = forest.lastSpot;
  const inView = focus === null ? listOrder(books, open).filter((b) => !b.apart) : [focus];
  // An arm with nothing open keeps the book it entered, whatever the rest still hold.
  const standing = open && inView.some((b) => b.held !== null);
  const drawn = standing ? inView.flatMap((b) => (b.held === null ? [] : [b.held])) : inView.map((b) => b.entered);
  const m = bookMoney(
    inView.flatMap((b) => b.entered.positions),
    forest.settle !== null,
  );
  const prices = drawn[0]?.prices ?? [];
  const per = (b: ForestArm) => (scale === "Per condor" ? b.pnl.map((v) => v / b.positions.length) : b.pnl);
  const lines = drawn.map((b) => ({
    key: b.arm,
    pnl: per(b),
    colour: focus === null ? colours.get(b.arm)! : "var(--text)",
    width: focus === null ? 1.75 : 2,
  }));
  // Condors alike draw one line: control can hold hundreds.
  const faint = focus === null ? [] : [...new Map(drawn[0]!.perPosition.map((p) => [p.pnl.join(), p.pnl])).values()];
  const w = payoffWindow(prices, [...lines.map((l) => l.pnl), ...faint], spot);
  const whole = addUp(drawn);
  // A book of one condor is that condor: no scale to pick and no second line.
  const several = drawn.some((b) => b.positions.length > 1);
  const here = standing ? m.here : payAll(drawn[0]!, forest.settle !== null);
  const many = forest.symbols !== undefined && forest.symbols.length > 1;
  const elsewhere = [...new Set(forest.session.map((s) => s.arm))].filter((arm) => !books.some((b) => b.arm === arm));
  const listed = listLines(books, open, colours);
  const notes = (
    <>
      {elsewhere.length > 0 && (
        <p className="fo-note" title={elsewhere.join(", ")}>
          {plural(elsewhere.length, "arm")} entered another symbol only
        </p>
      )}
      {idle.length > 0 && (
        <p className="fo-note" title={idle.join(", ")}>
          {plural(idle.length, "arm")} with no entry
        </p>
      )}
    </>
  );
  const arm = focus?.arm ?? null;
  return (
    <Card
      title={focus === null ? "Every arm's book" : `${focus.arm}'s book`}
      collapseKey="meic-forest-book"
      className="lv-12 ss-card"
      help={BOOK_HELP}
      warnings={
        <>
          <span className="chip">payoff at expiry</span>
          <span className="chip">{standing ? "book as it stands" : "book as entered"}</span>
          {many && (
            <WarnChip tone="plain" label={`${forest.symbol ?? ""} only`} title="One symbol a chart">
              <p>
                The day also traded {forest.symbols!.filter((s) => s !== forest.symbol).join(" and ")}. Everything here is{" "}
                {forest.symbol ?? ""} alone; pick a symbol above for another.
              </p>
            </WarnChip>
          )}
        </>
      }
    >
      <div className={listed.length > 1 ? "fo-book" : "fo-book is-one"}>
        {listed.length > 1 && <ArmList lines={listed} on={arm} open={open} notes={notes} onPick={onPick} />}
        <div className="fo-main">
          <div className="fo-top">
            {standing ? (
              <Money
                value={m.here === null ? DASH : <Cash v={m.here} />}
                unit="if it settles here"
                note={`before fees, on the ${condors(m.open)} still open`}
                rows={openRows(m, whole, payZones(prices, whole), spot)}
              />
            ) : (
              <Money
                value={<Cash v={m.net} />}
                unit="net"
                note={`${condors(m.condors)}, after every cost${open ? "; none is still open" : ""}`}
                rows={closedRows(m, forest.settle)}
              />
            )}
            {several && <Pick label="chart scale" options={SCALES} value={scale} onPick={setScale} />}
          </div>
          {w === null ? (
            <p className="muted">no book to draw</p>
          ) : (
            <PayoffPlot
              prices={prices}
              lines={lines}
              w={w}
              spot={spot}
              symbol={forest.symbol}
              label={`${payoffLabel(
                forest.symbol,
                prices,
                w,
                drawn.map((b) => ({ arm: b.arm, pnl: per(b) })),
              )}${scale === "Per condor" ? ", per condor" : ""}`}
              faint={faint}
              fill={focus !== null}
              dot={focus === null || here === null ? null : here / (scale === "Per condor" ? drawn[0]!.positions.length : 1)}
              read={(i) =>
                lines.map((l) => (
                  <span key={l.key}>
                    {focus === null && <Swatch colour={l.colour} />}
                    {focus === null && l.key} <Cash v={l.pnl[i] ?? null} />
                  </span>
                ))
              }
            />
          )}
          <ul className="mt-legend abd-legend">
            {focus !== null ? (
              <>
                <li>
                  <i className="fo-whole" />
                  {scale === "Per condor" ? "the average condor" : "the whole book"}
                </li>
                {several && (
                  <li>
                    <i className="fo-each" />
                    each condor
                  </li>
                )}
              </>
            ) : (
              drawn.map((b) => (
                <li key={b.arm}>
                  <i style={{ background: colours.get(b.arm) }} />
                  {b.arm}
                </li>
              ))
            )}
          </ul>
          {listed.length === 1 && notes}
        </div>
      </div>
      {w !== null && (
        <CondorList
          key={`${forest.tradeDate ?? ""}|${arm ?? ""}`}
          rows={condorRows(inView.map((b) => b.entered))}
          span={[prices[w.from]!, prices[w.to]!]}
          spot={spot}
          colours={focus === null ? colours : null}
          onGo={onGo}
        />
      )}
      <Foot>
        <More to="/meic/positions" onClick={() => onGo(arm)}>
          Every position
        </More>
        {m.closed > 0 && (
          // Every arm's list there holds control's too, so its count is not this book's.
          <More to="/meic/history" n={arm === null && !live ? undefined : many ? undefined : m.closed} onClick={() => onGo(arm)}>
            Closed trades
          </More>
        )}
      </Foot>
    </Card>
  );
}

/* --- the arms' room --------------------------------------------------------------------- */

const ROOM_HELP: CardHelpContent = {
  title: "Where each book pays",
  body: (
    <>
      <HelpSection title="The bar and the range">
        <p>The prices at which the arm&apos;s whole book pays at expiry, before fees. One line of prices for every arm.</p>
      </HelpSection>
      <HelpSection title="Room">
        <p>How far the index is from the nearest price where the book stops paying. The arm with the most is first.</p>
      </HelpSection>
      <HelpSection title="Best and worst">
        <p>The most and the least the book can pay at expiry, at any price.</p>
      </HelpSection>
    </>
  ),
};

interface RoomLine {
  arm: string;
  apart: boolean;
  condors: number;
  zones: Zone[];
  room: number | "outside" | null;
  here: number | null;
  best: number;
  worst: number;
}

export function roomLines(books: Book[], open: boolean, spot: number | null, settled: boolean): RoomLine[] {
  const lines = listOrder(books, open).flatMap((b): RoomLine[] => {
    const a = open ? b.held : b.entered;
    if (a === null) return [];
    const zones = payZones(a.prices, a.pnl);
    const r = spot === null ? null : roomAt(zones, spot);
    return [
      {
        arm: b.arm,
        apart: b.apart,
        condors: a.positions.length,
        zones,
        room: r === null || r === "outside" ? r : r.least,
        here: payAll(a, settled),
        best: Math.max(...a.pnl),
        worst: Math.min(...a.pnl),
      },
    ];
  });
  const size = (l: RoomLine) => (l.room === "outside" ? -1 : (l.room ?? Infinity));
  return lines.sort((a, b) => Number(a.apart) - Number(b.apart) || (size(a) === size(b) ? 0 : size(b) - size(a)));
}

export function RoomCard({
  lines,
  on,
  prices,
  w,
  forest,
  colours,
  onPick,
}: {
  lines: RoomLine[];
  on: string | null;
  prices: number[];
  w: PayoffWindow;
  forest: MeicForest;
  colours: Map<string, string>;
  onPick: (arm: string) => void;
}) {
  const spot = forest.lastSpot;
  const [lo, hi] = [prices[w.from]!, prices[w.to]!];
  const x = (v: number | null, end: number) => (v === null ? end : Math.min(100, Math.max(0, ((v - lo) / (hi - lo)) * 100)));
  const at = spot !== null && spot >= lo && spot <= hi ? `${x(spot, 0).toFixed(2)}%` : null;
  const word = stillOpen(forest) ? "Here" : forest.settle !== null ? "At the settle" : "At the last price";
  return (
    <Card
      title="Where each book pays"
      collapseKey="meic-forest-room"
      className="lv-12 ss-card"
      help={ROOM_HELP}
      warnings={lines.some((l) => l.apart) ? <span className="chip">control set apart</span> : undefined}
    >
      <div className="fo-room fo-room-head">
        <span>Arm</span>
        <span>Condors</span>
        <span>Pays at expiry, by price</span>
        <span>Range</span>
        <span>Room</span>
        <span>{word}</span>
        <span>Best</span>
        <span>Worst</span>
      </div>
      <ul className="fo-rooms">
        {lines.map((l) => {
          const room = l.room === "outside" ? "outside" : l.room === null || spot === null ? "–" : `${points(l.room, spot)} pts`;
          return (
            <li key={l.arm} className={l.apart ? "is-apart" : undefined}>
              <button
                type="button"
                className="fo-room"
                aria-pressed={l.arm === on}
                aria-label={`Draw ${l.arm}: ${condors(l.condors)}, pays at ${zoneWords(l.zones)}, room ${room}, ${word.toLowerCase()} ${fmtCash(
                  l.here,
                )}, best ${fmtCash(l.best)}, worst ${fmtCash(l.worst)}`}
                onClick={() => onPick(l.arm)}
              >
                <span className="fo-name">
                  <Swatch colour={colours.get(l.arm) ?? null} />
                  <b>{l.arm}</b>
                </span>
                <span className="fo-n">{fmtCount(l.condors)}</span>
                <span className="fo-track">
                  {l.zones.map((z, i) => {
                    const [a, b] = [x(z.from, 0), x(z.to, 100)];
                    return <i key={i} className="fo-zone" style={{ left: `${a.toFixed(2)}%`, width: `${(b - a).toFixed(2)}%` }} />;
                  })}
                  {at !== null && <i className="fo-at" style={{ left: at }} />}
                </span>
                <span className="fo-range">{zoneWords(l.zones)}</span>
                <span className="fo-pts">{room}</span>
                <span className="fo-here">{l.here === null ? DASH : <Cash v={l.here} />}</span>
                <span className="fo-best">{fmtCash(l.best)}</span>
                <span className="fo-worst">{fmtCash(l.worst)}</span>
              </button>
            </li>
          );
        })}
      </ul>
      <ul className="mt-legend abd-legend">
        <li>
          <i className="fo-zone" />
          the book pays
        </li>
        {at !== null && (
          <li>
            <i className="fo-at" />
            {forest.symbol} {fmtPrice(spot!)}
          </li>
        )}
        <li>before fees</li>
      </ul>
      <Foot>
        <More to="/meic/arms">Every arm</More>
      </Foot>
    </Card>
  );
}

/* --- the tab ------------------------------------------------------------------------------ */

const HEAD_HELP: CardHelpContent = {
  title: "What this page reads",
  body: (
    <HelpSection title="One session, one symbol">
      <p>
        The session, symbol and era picked here choose the condors. With no symbol picked it is the one the arms entered most. The arm is
        picked in the list beside the chart; in live, above.
      </p>
    </HelpSection>
  ),
};

export function MeicForestTab(
  p: MeicHeadProps & {
    scope: MeicScope;
    attemptsScope: AttemptsScope;
    /** The page's arm: the one drawn first. */
    arm: string | null;
    onArm: (arm: string | null) => void;
  },
) {
  const { mode, scope } = p;
  const forest = useArmsForest(mode, scope);
  const attempts = useAttempts("meic", mode, scope.day, p.attemptsScope);
  // Undefined until something is picked; null is every arm.
  const [picked, setPicked] = useState<string | null | undefined>(undefined);
  const f = forest.data;
  const failed = forest.isError && f === undefined;
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout">
      <Section concept="stand" tag={null} question="Which session is this?">
        <HeadCard p={p} apart={false} stale={forest.isError && f !== undefined} help={HEAD_HELP} collapseKey="meic-forest-head" />
      </Section>
      {failed ? (
        <p className="ts-empty">the ledger could not be read: {forest.error instanceof Error ? forest.error.message : "unknown error"}</p>
      ) : f === undefined || (attempts.data === undefined && !attempts.isError) ? (
        <CardWait shape="page" />
      ) : (
        <ForestBody
          f={f}
          checked={(attempts.data?.arms ?? []).filter((a) => a.attempts > 0).map((a) => a.arm)}
          picked={picked}
          page={p.arm}
          mode={mode}
          before={f.tradeDate === null ? null : (p.sessions.find((d) => d < f.tradeDate!) ?? null)}
          onDay={p.onDay}
          onPick={setPicked}
          onGo={mode === "live" ? () => undefined : p.onArm}
        />
      )}
    </div>
  );
}

export function ForestBody({
  f,
  checked,
  picked,
  page,
  mode,
  before = null,
  onDay = () => undefined,
  onPick,
  onGo,
}: {
  f: MeicForest;
  /** Every arm that checked an entry this session. */
  checked: string[];
  picked: string | null | undefined;
  page: string | null;
  mode: TradingMode;
  /** The session before this one, to open where it has no book. */
  before?: string | null;
  onDay?: (day: string) => void;
  onPick: (arm: string | null) => void;
  onGo: (arm: string | null) => void;
}) {
  const books = forestBooks(f);
  if (books.length === 0) {
    return (
      <Section concept="dir" tag={null} question="What does the book pay, and what is it made of?">
        <Card title="The book" collapseKey="meic-forest-book" className="lv-12 ss-card" help={BOOK_HELP}>
          <div className="abd-none">
            <b>{noEntryWords(f.tradeDate, etToday(), { holiday: false, half: false }).title}</b>
            <p>There is no book to draw. Attempts says why each arm&apos;s checks were refused.</p>
            {before !== null && (
              <button type="button" onClick={() => onDay(before)}>
                Open {dayLabel(before)}
              </button>
            )}
          </div>
          <Foot>
            <More to="/meic/attempts">Attempts</More>
          </Foot>
        </Card>
      </Section>
    );
  }
  const open = stillOpen(f);
  const entered = new Set(f.session.map((s) => s.arm));
  const names = [...new Set([...books.map((b) => b.arm), ...entered, ...checked])];
  // Every arm of the session, as the arms tab colors them: an arm keeps its color between the two.
  const colours = lineColours(names.map((arm) => ({ arm, apart: meicSetApartGroup(arm) !== null })));
  const own = books.filter((b) => !b.apart).length;
  const focus = focusOf(books, open, own > 1 ? picked : (picked ?? undefined), page);
  const rooms = roomLines(books, open, f.lastSpot, f.settle !== null);
  const shown = (open ? f.arms : f.asEntered).filter((a) => rooms.some((r) => r.arm === a.arm && (!r.apart || own === 0)));
  const axis = shown.length > 0 ? shown : open ? f.arms : f.asEntered;
  const w = payoffWindow(
    axis[0]!.prices,
    axis.map((a) => a.pnl),
    f.lastSpot,
  );
  return (
    <>
      <Section concept="dir" tag={null} question="What does the book pay, and what is it made of?">
        <ForestBook
          forest={f}
          books={books}
          focus={focus}
          colours={colours}
          idle={checked.filter((a) => !entered.has(a))}
          live={mode === "live"}
          onPick={onPick}
          onGo={onGo}
        />
      </Section>
      {w !== null && books.length > 1 && (
        <Section concept="stand" tag={null} question="Which arm has the most room?">
          <RoomCard lines={rooms} on={focus?.arm ?? null} prices={axis[0]!.prices} w={w} forest={f} colours={colours} onPick={onPick} />
        </Section>
      )}
    </>
  );
}
