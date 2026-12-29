/**
 * MEIC's positions tab: what one session holds now. The condors marked as if bought back at the mid, how much
 * of its buying power limit each arm has in use, and each condor against its nearest short strike and its stop.
 * A condor leaves this tab when it ends: the closed trades tab has it from there.
 */
import { useMemo, useState, type KeyboardEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import type { MeicOpenBook, MeicOpenCondor, TradingMode } from "@console/shared";
import { CardWait } from "../../components/CardWait";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { Pager, usePage } from "../../components/ScopeBar";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { HistoryTable } from "../../components/table/HistoryTable";
import type { ColumnDef } from "../../components/table/columns";
import { getJson, useMarketHolidays } from "../../lib/api";
import { etClock, etMinuteOfDay } from "../../lib/etTime";
import { fmtCount, fmtIvr, fmtPrice as fmtCredit } from "../../lib/format";
import { CLOSE, EARLY_CLOSE, OPEN } from "../../lib/meicAttempts";
import {
  POSITION_SORTS,
  SHOWN,
  SIDES,
  isShown,
  laneOf,
  nearestShort,
  nearestStop,
  openStretches,
  priceLine,
  sortCondors,
  stoppedSide,
  type Lane,
  type PositionSort,
  type Shown,
} from "../../lib/meicPositions";
import { Lead } from "../Live/PortfolioCards";
import { HeadCard, lineColours } from "./MeicArms";
import { clock } from "./MeicAttempts";
import { meicForestQuery } from "./MeicForestCard";
import type { MeicScope } from "./MeicTables";
import { Part, Rows } from "./MeicTradeDetail";
import { fmtPrice } from "./PayoffPlot";
import { Cash, Cost, Fig, Foot, More, Pick, condors, useMeicHref, type MeicHeadProps } from "./SummarySlide";

const NR = <span className="muted">n/r</span>;
const dollars = (v: number) => `$${Math.round(v).toLocaleString("en-US")}`;
/** The table opens on the first of these, which the pager must offer: a select whose value is no option shows another. */
const CONDOR_PAGES = [25, 50, 100, 200] as const;
const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function useMeicOpen(mode: TradingMode, scope: MeicScope, ready: boolean) {
  return useQuery<MeicOpenBook>({
    queryKey: ["meic-open", mode, scope],
    queryFn: () => getJson<MeicOpenBook>(`/api/meic/open?${meicForestQuery(mode, scope)}`),
    refetchInterval: 30_000,
    enabled: ready,
  });
}

/** Where the session stands: the minute its lanes run to, and whether it is still trading. */
export interface Clock {
  open: boolean;
  end: number;
  close: number;
}

export function sessionClock(today: boolean, early: boolean, nowMs: number): Clock {
  const close = early ? EARLY_CLOSE : CLOSE;
  const now = etMinuteOfDay(new Date(nowMs).toISOString()) ?? close;
  const open = today && now < close;
  return { open, close, end: open ? Math.max(now, OPEN) : close };
}

const until = (minutes: number) => {
  const m = Math.floor(minutes);
  return m >= 60 ? `${String(Math.floor(m / 60))}h ${String(m % 60).padStart(2, "0")}m` : `${String(m)}m`;
};

/* --- what it is worth now --------------------------------------------------------------- */

const NOW_HELP: CardHelpContent = {
  title: "If everything closed now",
  body: (
    <>
      <HelpSection title="The mark">
        <p>
          Entry is the premium collected. Buying back is each held leg at the middle of its quote, from a quote under two minutes old. A
          side already stopped counts at what its stop paid.
        </p>
      </HelpSection>
      <HelpSection title="Fees">
        <p>Fees to date only. Closing would add its own fees and give up part of the bid-ask spread, so a real close would make less.</p>
      </HelpSection>
      <HelpSection title="n/r">
        <p>One condor without a fresh quote on every leg it holds leaves the total unknown, never a part of it shown as the whole.</p>
      </HelpSection>
    </>
  ),
};

/** Beside the figure: which symbol's price each condor is read against. */
const spotWords = (spots: MeicOpenBook["spots"]) =>
  Object.entries(spots).flatMap(([s, v]) => (v === null ? [] : [`${s} ${Math.round(v).toLocaleString("en-US")}`]));

const pointsWords = (points: number) => {
  const n = Math.abs(points) < 10 ? Math.round(Math.abs(points) * 10) / 10 : Math.round(Math.abs(points));
  return points <= 0 ? `${String(n)} past` : `${String(n)} ${n === 1 ? "pt" : "pts"}`;
};

export function NowCard({ b, at }: { b: MeicOpenBook; at: Clock }) {
  const n = b.condors.length;
  const near = b.condors.map((c) => nearestShort(c, b.spots[c.symbol] ?? null));
  const closest = sortCondors(b.condors, b.spots, "near", "asc")[0];
  const nearest = closest === undefined ? null : nearestShort(closest, b.spots[closest.symbol] ?? null);
  const t = b.total;
  return (
    <Card
      title="If everything closed now"
      collapseKey="meic-positions-now"
      className="lv-12 pf-cq"
      help={NOW_HELP}
      warnings={
        <>
          {!b.today && (
            <WarnChip label="past their close" title="Never settled">
              <p>This session is over and nothing settled {n === 1 ? "this condor" : "these condors"} in the ledger.</p>
            </WarnChip>
          )}
          {b.today && t.unmarked > 0 && (
            <WarnChip label={`${fmtCount(t.unmarked)} not marked`} title="No mark">
              <p>
                {fmtCount(t.unmarked)} of {condors(n)} could not be marked or have no fees recorded, so the total is n/r. A mark needs a
                quote under two minutes old on every leg held.
              </p>
            </WarnChip>
          )}
          {t.at !== null && <span className="chip">mids at {etClock(t.at)}</span>}
          {spotWords(b.spots).map((w) => (
            <span key={w} className="chip">
              {w}
            </span>
          ))}
        </>
      }
    >
      <div className="mt-net">
        <div>
          <Lead value={<Cash v={t.net} />} unit="net">
            {condors(n)} open, bought back at the mid, after fees to date
          </Lead>
          <dl className="mt-figs po-figs">
            <Fig label="Nearest short">{nearest === null ? NR : `${nearest.side}, ${pointsWords(nearest.points)}`}</Fig>
            <Fig label="Past a short">{near.some((x) => x === null) ? NR : fmtCount(near.filter((x) => x!.points <= 0).length)}</Fig>
            <Fig label="Sides stopped">{fmtCount(b.condors.filter((c) => stoppedSide(c) !== null).length)}</Fig>
            <Fig label="To the close">{at.open ? until(at.close - at.end) : "closed"}</Fig>
          </dl>
        </div>
        <dl className="lt-sums mt-sums">
          {(
            [
              ["Entry", <Cash v={t.entry} />, false],
              ["Buy back now", <Cash v={t.close} />, false],
              ["Fees to date", <Cost v={t.fees} />, false],
              ["Net", <Cash v={t.net} />, true],
            ] as Array<[string, ReactNode, boolean]>
          ).map(([label, value, total]) => (
            <div key={label} className={total ? "is-total" : undefined}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      </div>
      <Foot>
        <More to="/meic/forest">Forest</More>
        <More to="/meic">Today</More>
      </Foot>
    </Card>
  );
}

/* --- the room each arm has ----------------------------------------------------------------- */

const ROOM_HELP: CardHelpContent = {
  title: "Buying power, by arm",
  body: (
    <>
      <HelpSection title="What is counted">
        <p>
          A condor takes its wing width less its credit, times 100, from its entry until it leaves the book. With one side stopped it still
          counts in full; with both stopped it frees it, which is how MEIC reads it against the limit. A session before 2026-12-28 counted a
          condor stopped on both sides at different times until the close.
        </p>
      </HelpSection>
      <HelpSection title="The lane">
        <p>
          The arm&apos;s day against its own limit: the dashed line is the limit, so a lane near it had little room left. An arm with no
          limit has a plain line while it holds something.
        </p>
      </HelpSection>
      <HelpSection title="The limit">
        <p>The most the arm&apos;s config lets it have open now. A past session is drawn against today&apos;s config.</p>
      </HelpSection>
    </>
  ),
};

const HOURS = [600, 660, 720, 780, 840, 900];
const pct = (minute: number) => ((minute - OPEN) / (CLOSE - OPEN)) * 100;
const left = (minute: number) => `${pct(minute).toFixed(2)}%`;
/** The drawing's height; the limit is its top. */
const TOP = 24;

function RoomLane({ lane, limit, end, colour, now }: { lane: Lane; limit: number | null; end: number; colour: string; now: boolean }) {
  if (limit === null) {
    return (
      <span className="at-lane po-lane">
        {openStretches(lane, end).map((s) => (
          <i
            key={s.from}
            className="po-holding"
            style={{ left: left(s.from), width: `${(pct(s.to) - pct(s.from)).toFixed(2)}%`, background: colour }}
          />
        ))}
        {now && <i className="at-now" style={{ left: left(end) }} />}
      </span>
    );
  }
  const y = (used: number) => (TOP - Math.min(1, used / limit) * TOP).toFixed(1);
  const x = (minute: number) => (pct(minute) * 10).toFixed(1);
  const line = lane.steps.flatMap((s, i) => [`${x(s.minute)},${y(lane.steps[i - 1]?.used ?? 0)}`, `${x(s.minute)},${y(s.used)}`]);
  line.push(`${x(end)},${y(lane.steps[lane.steps.length - 1]!.used)}`);
  return (
    <span className="at-lane po-lane">
      {lane.most > 0 && (
        <svg viewBox={`0 0 1000 ${String(TOP)}`} preserveAspectRatio="none">
          <polygon points={`0,${String(TOP)} ${line.join(" ")} ${x(end)},${String(TOP)}`} fill={colour} />
          <polyline points={line.join(" ")} stroke={colour} />
        </svg>
      )}
      <i className="po-limit" />
      {now && <i className="at-now" style={{ left: left(end) }} />}
    </span>
  );
}

export interface RoomRow {
  key: string;
  arm: string;
  name: string;
  limit: number | null;
  lane: Lane;
  open: number;
}

/** A row for each arm, one for each symbol it trades: the limit is that pair's own. Most in use first. */
export function roomRows(b: MeicOpenBook, end: number): RoomRow[] {
  const several = new Set(b.arms.map((a) => a.symbol)).size > 1;
  const rows = b.arms.map((a) => {
    const mine = (x: { arm: string; symbol: string }) => x.arm === a.arm && x.symbol === a.symbol;
    return {
      key: `${a.arm}|${a.symbol}`,
      arm: a.arm,
      name: several ? `${a.arm}, ${a.symbol}` : a.arm,
      limit: a.limit,
      lane: laneOf(b.spans.filter(mine), end),
      open: b.condors.filter(mine).length,
    };
  });
  return rows.sort((x, y) => y.lane.most - x.lane.most || (y.limit ?? 0) - (x.limit ?? 0) || x.name.localeCompare(y.name));
}

export function RoomCard({
  b,
  at,
  colours,
  picked,
  onPick,
}: {
  b: MeicOpenBook;
  at: Clock;
  colours: Map<string, string>;
  picked: string | null;
  /** Read one arm in the list below; null while there is no list. */
  onPick: ((arm: string) => void) | null;
}) {
  const now = at.open || b.condors.length > 0;
  const rows = roomRows(b, at.end);
  const dash = <span className="muted">–</span>;
  const cells = (r: RoomRow) => {
    const used = now ? r.lane.used : r.lane.most;
    const n = now ? r.open : r.lane.mostHeld;
    const over = r.limit !== null && used > r.limit;
    return (
      <>
        <span className="fo-name at-name">
          <i className="fo-key" style={{ background: colours.get(r.arm) }} />
          <b>{r.name}</b>
        </span>
        <span className={n === 0 ? "at-n is-none" : "at-n"}>{fmtCount(n)}</span>
        <RoomLane lane={r.lane} limit={r.limit} end={at.end} colour={colours.get(r.arm) ?? "var(--chart-neutral)"} now={at.open} />
        <span className="at-when po-used">{used === 0 ? dash : dollars(used)}</span>
        <span className="po-cap">{r.limit === null ? "no limit" : dollars(r.limit)}</span>
        <span className={over ? "po-left po-past" : "po-left"}>
          {r.limit === null ? dash : over ? `${dollars(used - r.limit)} over` : dollars(r.limit - used)}
        </span>
      </>
    );
  };
  const words = (r: RoomRow) => {
    const used = now ? r.lane.used : r.lane.most;
    return `${r.name}: ${now ? "" : "at most "}${condors(now ? r.open : r.lane.mostHeld)}, ${dollars(used)} of buying power, ${
      r.limit === null ? "no limit" : `limit ${dollars(r.limit)}`
    }`;
  };
  const drawn = rows.filter((r) => r.lane.most > 0);
  return (
    <Card
      title="Buying power, by arm"
      collapseKey="meic-positions-room"
      className="lv-12 ss-card"
      help={ROOM_HELP}
      warnings={b.apart > 0 ? <span className="chip">control set apart</span> : undefined}
    >
      {rows.length === 0 ? (
        <p className="ts-empty">no arm checked for an entry or held a condor this session</p>
      ) : (
        <>
          <div className="at-row at-head po-row">
            <span>Arm</span>
            <span>{now ? "Open" : "Most open"}</span>
            <span>9:30 AM to 4:00 PM ET, share of its limit in use</span>
            <span>{now ? "In use" : "Most in use"}</span>
            <span>Limit</span>
            <span>{now ? "Left" : "Least left"}</span>
          </div>
          <ul className="at-rows">
            {rows.map((r) => (
              <li key={r.key}>
                {onPick !== null && r.open > 0 ? (
                  <button
                    type="button"
                    className="at-row po-row"
                    aria-pressed={picked === r.arm}
                    aria-label={words(r)}
                    title={picked === r.arm ? "show every arm below" : "show only this arm below"}
                    onClick={() => onPick(r.arm)}
                  >
                    {cells(r)}
                  </button>
                ) : (
                  <div className="at-row po-row is-still" role="group" aria-label={words(r)}>
                    {cells(r)}
                  </div>
                )}
              </li>
            ))}
          </ul>
          <div className="at-row at-axis po-row" aria-hidden="true">
            <span className="at-lane">
              {HOURS.map((h) => (
                <em key={h} style={{ left: left(h) }}>
                  {clock(h)}
                </em>
              ))}
            </span>
          </div>
          <ul className="mt-legend abd-legend">
            {drawn.some((r) => r.limit !== null) && (
              <li>
                <i className="po-fill" />
                in use
              </li>
            )}
            {rows.some((r) => r.limit !== null) && (
              <li>
                <i className="po-limit" />
                the arm&apos;s limit
              </li>
            )}
            {drawn.some((r) => r.limit === null) && (
              <li>
                <i className="po-holding" />
                holding, no limit set
              </li>
            )}
          </ul>
        </>
      )}
      <Foot>
        <More to="/meic/arms">Every arm</More>
        <More to="/meic/attempts">Attempts</More>
      </Foot>
    </Card>
  );
}

/* --- the condors ------------------------------------------------------------------------------ */

const LIST_HELP: CardHelpContent = {
  title: "Every open condor",
  body: (
    <>
      <HelpSection title="The line">
        <p>
          From the short put to the short call, with the index as a dashed line. Between its shorts, a condor keeps its whole credit at the
          close. A red end is a side already stopped.
        </p>
      </HelpSection>
      <HelpSection title="Nearest short">
        <p>Points from the index to the closer short strike of a side still held. Past it, that side is in the money.</p>
      </HelpSection>
      <HelpSection title="Stop">
        <p>
          The held side closest to its stop: what it costs to close now, as a share of the cost that closes it. It is approximate. MEIC adds
          its slippage to the mid before it compares, or works a resting order, so a stop can come before 100%. None is an arm that holds to
          settlement.
        </p>
      </HelpSection>
      <HelpSection title="The money">
        <p>Entry, what buying back costs, and fees to date add up to the net. Closing would add its own fees.</p>
      </HelpSection>
    </>
  ),
};

const strike = (v: number | null) => (v === null ? "—" : fmtPrice(v));
const wings = (c: MeicOpenCondor) => {
  const [p, k] = [c.put.wing, c.call.wing];
  return p === null && k === null ? "wing n/r" : p === k || k === null ? `${String(p)} wide` : `${String(p)} and ${String(k)} wide`;
};
const note = (c: MeicOpenCondor) => {
  const s = stoppedSide(c);
  if (s !== null) return `${s} side stopped${c[s].stoppedAt === null ? "" : ` ${etClock(c[s].stoppedAt)}`}`;
  return c.partFilled ? "partly filled" : wings(c);
};

function Track({ c, spot, line }: { c: MeicOpenCondor; spot: number | null; line: { lo: number; hi: number } | null }) {
  if (line === null || c.put.strike === null || c.call.strike === null) return null;
  const x = (v: number) => ((v - line.lo) / (line.hi - line.lo)) * 100;
  const [p, k] = [x(c.put.strike), x(c.call.strike)];
  return (
    <span className="po-track" aria-hidden="true">
      <i className="po-between" style={{ left: `${Math.min(p, k).toFixed(2)}%`, width: `${Math.abs(k - p).toFixed(2)}%` }} />
      <i className={c.put.held ? "po-short" : "po-short is-off"} style={{ left: `${p.toFixed(2)}%` }} />
      <i className={c.call.held ? "po-short" : "po-short is-off"} style={{ left: `${k.toFixed(2)}%` }} />
      {spot !== null && <i className="po-spot" style={{ left: `${x(spot).toFixed(2)}%` }} />}
    </span>
  );
}

function StopCell({ c }: { c: MeicOpenCondor }) {
  const s = nearestStop(c);
  if (s === null) return <span className="muted">none</span>;
  return s.share === null ? NR : <>{`${s.side} ${String(Math.round(s.share * 100))}%`}</>;
}

function NearCell({ c, spot }: { c: MeicOpenCondor; spot: number | null }) {
  const n = nearestShort(c, spot);
  if (n === null) return NR;
  return <span className={n.points <= 0 ? "po-past" : undefined}>{`${n.side}, ${pointsWords(n.points)}`}</span>;
}

function columns(b: MeicOpenBook, colours: Map<string, string>): Array<ColumnDef<MeicOpenCondor>> {
  const lines = new Map(
    Object.entries(b.spots).map(([s, spot]) => [
      s,
      priceLine(
        b.condors.filter((c) => c.symbol === s),
        spot,
      ),
    ]),
  );
  const several = Object.keys(b.spots).length > 1;
  const spot = (c: MeicOpenCondor) => b.spots[c.symbol] ?? null;
  return [
    {
      id: "entered",
      header: "Entered",
      title: "when it was entered, ET",
      kind: "describe",
      layoutClass: "po-time",
      render: (c) => etClock(c.enteredAt),
    },
    {
      id: "arm",
      header: "Arm",
      kind: "describe",
      layoutClass: "po-arm",
      render: (c) => (
        <>
          <i className="fo-key" style={{ background: colours.get(c.arm) }} />
          {c.arm}
        </>
      ),
    },
    {
      id: "condor",
      header: "Condor",
      title: "short put and short call",
      kind: "describe",
      layoutClass: "po-condor",
      render: (c) => (
        <>
          {several ? `${c.symbol} ` : ""}
          {strike(c.put.strike)} / {strike(c.call.strike)}
          <small>
            <span className="po-arm-in">{c.arm}, </span>
            {note(c)}
          </small>
        </>
      ),
    },
    {
      id: "track",
      header: "Short put to short call",
      kind: "describe",
      layoutClass: "po-line",
      render: (c) => <Track c={c} spot={spot(c)} line={lines.get(c.symbol) ?? null} />,
    },
    {
      id: "near",
      header: "Nearest short",
      title: "points from the index to the closer short strike still held",
      kind: "describe",
      layoutClass: "po-near",
      render: (c) => <NearCell c={c} spot={spot(c)} />,
    },
    {
      id: "stop",
      header: "Stop",
      title: "how far the closer side is to the cost that closes it, at the mid",
      kind: "describe",
      numeric: true,
      layoutClass: "po-stop",
      render: (c) => <StopCell c={c} />,
    },
    {
      id: "entry",
      header: "Entry",
      title: "premium collected",
      kind: "money",
      layoutClass: "po-part",
      render: (c) => <Cash v={c.entry} />,
    },
    {
      id: "close",
      header: "Buy back",
      title: "what is held at the mid, with what a stopped side paid",
      kind: "money",
      layoutClass: "po-part",
      render: (c) => <Cash v={c.close} />,
    },
    {
      id: "fees",
      header: "Fees",
      title: "fees to date",
      kind: "money",
      layoutClass: "po-part ct-cost",
      render: (c) => <Cost v={c.fees} />,
    },
    {
      id: "net",
      header: "Net now",
      title: "entry, buy back and fees to date added up",
      kind: "money",
      pinned: true,
      layoutClass: "po-net",
      render: (c) => <Cash v={c.net} />,
    },
  ];
}

const price = (v: number | null) => (v === null ? NR : v.toFixed(2));

export function CondorDetail({ c, spot }: { c: MeicOpenCondor; spot: number | null }) {
  const from = (s: (typeof SIDES)[number]) => {
    const x = c[s];
    if (!x.held) return x.stoppedAt === null ? "stopped" : `stopped ${etClock(x.stoppedAt)}`;
    if (spot === null || x.strike === null) return NR;
    const points = s === "put" ? spot - x.strike : x.strike - spot;
    return <span className={points <= 0 ? "po-past" : undefined}>{pointsWords(points)}</span>;
  };
  const rows: Array<[string, (s: (typeof SIDES)[number]) => ReactNode]> = [
    ["Short strike", (s) => strike(c[s].strike)],
    [`From ${c.symbol}`, from],
    ["Credit", (s) => price(c[s].credit)],
    ["Cost now", (s) => (c[s].held ? price(c[s].cost) : <>paid {price(c[s].cost)}</>)],
    ["Highest cost so far", (s) => price(c[s].maxCost)],
    ["Short touched", (s) => (c[s].touchedAt === null ? <span className="muted">never</span> : etClock(c[s].touchedAt))],
  ];
  return (
    <div className="trade-drill ct-drill po-drill">
      <div className="ct-parts">
        <Part title="Its two sides">
          <table className="po-sides">
            <thead>
              <tr>
                <td />
                <th scope="col">Put side</th>
                <th scope="col">Call side</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(([label, of]) => (
                <tr key={label}>
                  <th scope="row">{label}</th>
                  {SIDES.map((s) => (
                    <td key={s}>{of(s)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </Part>
        <Part title="If closed now, at the mid">
          <Rows
            rows={[
              { label: "Entry", value: <Cash v={c.entry} /> },
              ...SIDES.map((s) => ({
                label: c[s].held ? `Buy back the ${s} side` : `${upper(s)} side, stopped`,
                value: <Cash v={c[s].cash} />,
              })),
              { label: "Fees to date", value: <Cost v={c.fees} /> },
              { label: "Net", value: <Cash v={c.net} /> },
            ]}
          />
        </Part>
        <Part title="How it got in">
          <Rows
            rows={[
              { label: "Price", value: fmtCredit(c.credit) },
              { label: "Quantity and wings", value: `${c.quantity === null ? "—" : String(c.quantity)}, ${wings(c)}` },
              { label: "Buying power", value: c.buyingPower === null ? NR : dollars(c.buyingPower) },
              { label: "Stop", value: c.stopAt === null ? "none, held to settlement" : `a side at ${c.stopAt.toFixed(2)}` },
              { label: "IV rank at entry", value: fmtIvr(c.ivRank) },
            ]}
          />
        </Part>
      </div>
    </div>
  );
}

export function CondorsCard({
  b,
  colours,
  arm,
  onArm,
  updatedAt,
  initiallyOpen = null,
}: {
  b: MeicOpenBook;
  colours: Map<string, string>;
  /** The one arm listed, or null for all of them. */
  arm: string | null;
  onArm: (arm: string | null) => void;
  updatedAt?: number;
  /** Only seeds the opened row, for a test that renders on the server. */
  initiallyOpen?: string | null;
}) {
  const [shown, setShown] = useState<Shown>("All");
  const [opened, setOpened] = useState<string | null>(initiallyOpen);
  const { page, setOffset, setLimit, setSort } = usePage([b.mode, b.tradeDate, arm, shown], CONDOR_PAGES[0]);
  const by = (page.sort as PositionSort | undefined) ?? "near";
  const dir = page.dir ?? "asc";
  const list = useMemo(
    () =>
      sortCondors(
        b.condors.filter((c) => (arm === null || c.arm === arm) && isShown(c, shown)),
        b.spots,
        by,
        dir,
      ),
    [b, arm, shown, by, dir],
  );
  const defs = useMemo(() => columns(b, colours), [b, colours]);
  // A condor that ends while the last page is read can leave it empty.
  const offset = page.offset < list.length ? page.offset : 0;
  const arms = [...new Set([...b.condors.map((c) => c.arm), ...(arm === null ? [] : [arm])])].sort();
  const toggle = (id: string) => setOpened((now) => (now === id ? null : id));
  return (
    <HistoryTable
      table="meic-open"
      title="Every open condor"
      className="ct-card po-card"
      help={LIST_HELP}
      defs={defs}
      sort={{ sort: by, dir }}
      onSort={(k) =>
        setSort(k, by === k ? (dir === "asc" ? "desc" : "asc") : ["near", "entered", "arm", "condor"].includes(k) ? "asc" : "desc")
      }
      serverSorts={POSITION_SORTS}
      rows={list.slice(offset, offset + page.limit)}
      rowKey={(c) => c.id}
      rowProps={(c) => ({
        className: `row-open ${opened === c.id ? "row-open-on" : ""}`,
        tabIndex: 0,
        "aria-expanded": opened === c.id,
        onClick: () => toggle(c.id),
        onKeyDown: (e: KeyboardEvent<HTMLTableRowElement>) => {
          if (e.key !== "Enter" && e.key !== " ") return;
          e.preventDefault();
          toggle(c.id);
        },
        title: "open this condor: its two sides, its money and how it got in",
      })}
      expanded={(c) => (opened === c.id ? <CondorDetail c={c} spot={b.spots[c.symbol] ?? null} /> : null)}
      detailClassName="trade-detail"
      loading={false}
      empty={arm === null ? "no open condor matches" : `${arm} has no open condor that matches`}
      updatedAt={updatedAt}
      dateRange={false}
      filters={
        <>
          {arms.length > 1 && (
            <select
              className={`review-session-select ct-ending ${arm === null ? "" : "scope-select-off-default"}`}
              aria-label="arm"
              value={arm ?? ""}
              onChange={(e) => onArm(e.target.value === "" ? null : e.target.value)}
            >
              <option value="">every arm</option>
              {arms.map((a) => (
                <option key={a} value={a}>
                  {a}
                </option>
              ))}
            </select>
          )}
          <Pick label="show" options={SHOWN} value={shown} onPick={setShown} />
        </>
      }
      footer={
        <>
          <ul className="mt-legend po-legend">
            <li>
              <i className="po-between" />
              between its shorts
            </li>
            {list.some((c) => stoppedSide(c) !== null) && (
              <li>
                <i className="po-short is-off" />a stopped side
              </li>
            )}
            {spotWords(b.spots).map((w) => (
              <li key={w}>
                <i className="fo-at" />
                {w}
              </li>
            ))}
          </ul>
          {list.length > CONDOR_PAGES[0] && (
            <Pager
              offset={offset}
              limit={page.limit}
              total={list.length}
              pageSizes={CONDOR_PAGES}
              onOffset={setOffset}
              onLimit={setLimit}
            />
          )}
        </>
      }
    />
  );
}

/* --- the tab --------------------------------------------------------------------------------------- */

const HEAD_HELP: CardHelpContent = {
  title: "What this page reads",
  body: (
    <>
      <HelpSection title="What is open">
        <p>The condors the picked session still holds. One that has ended is in Closed trades, and nowhere here but the buying power.</p>
      </HelpSection>
      <HelpSection title="Which arms">
        <p>
          Every arm but the control and past advisor arms, which hold far more condors at once. In live, the arm picked above. A row of the
          buying power card narrows the list below it.
        </p>
      </HelpSection>
    </>
  ),
};

export function NothingOpen({ b, at }: { b: MeicOpenBook; at: Clock }) {
  const href = useMeicHref();
  const held = b.spans.filter((s) => !s.working).length;
  return (
    <Card
      title="Open condors"
      collapseKey="meic-positions-none"
      className="lv-12"
      warnings={b.apart > 0 ? <span className="chip">control set apart</span> : undefined}
    >
      <div className="abd-none">
        <b>Nothing is open</b>
        <p>
          {held === 0
            ? at.open
              ? "No arm has entered a condor yet today."
              : "No arm held a condor this session."
            : `${held === 1 ? "The one condor" : `All ${condors(held)}`} this session held ${held === 1 ? "has" : "have"} ended. What they made is in Closed trades.`}
        </p>
        {held > 0 && (
          <Link className="po-go" to={href("/meic/history")}>
            Open closed trades
          </Link>
        )}
      </div>
    </Card>
  );
}

export function PositionsBody({ b, at, page, updatedAt }: { b: MeicOpenBook; at: Clock; page: string | null; updatedAt?: number }) {
  const [arm, setArm] = useState(page);
  const colours = lineColours([...new Set(b.arms.map((a) => a.arm))].map((name) => ({ arm: name, apart: false })));
  const any = b.condors.length > 0;
  return (
    <>
      <Section concept="stand" tag={null} question={any ? "What is open, and what is it worth now?" : "What is open now?"}>
        {any ? <NowCard b={b} at={at} /> : <NothingOpen b={b} at={at} />}
      </Section>
      <Section concept="room" tag={null} question={any || at.open ? "How much room does each arm have?" : "How much was open at once?"}>
        <RoomCard b={b} at={at} colours={colours} picked={arm} onPick={any ? (a) => setArm((now) => (now === a ? null : a)) : null} />
      </Section>
      {any && (
        <Section concept="hist" tag={null} question="Which condors are closest to a short strike?">
          <CondorsCard b={b} colours={colours} arm={arm} onArm={setArm} updatedAt={updatedAt} />
        </Section>
      )}
    </>
  );
}

export function MeicPositionsTab(
  p: MeicHeadProps & {
    scope: MeicScope;
    /** The arm the page was opened for: the one listed first. */
    arm: string | null;
    /** The page knows its era: a read before that would be for the wrong one. */
    ready: boolean;
  },
) {
  const open = useMeicOpen(p.mode, p.scope, p.ready);
  const market = useMarketHolidays();
  const b = open.data;
  const early = b?.tradeDate != null && (market.data?.earlyCloses ?? []).includes(b.tradeDate);
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout">
      <Section concept="stand" tag={null} question="Which session is this?">
        <HeadCard p={p} apart={false} stale={open.isError && b !== undefined} help={HEAD_HELP} collapseKey="meic-positions-head" />
      </Section>
      {b === undefined ? (
        open.isError ? (
          <p className="ts-empty">the ledger could not be read: {open.error instanceof Error ? open.error.message : "unknown error"}</p>
        ) : (
          <CardWait shape="page" />
        )
      ) : (
        <PositionsBody b={b} at={sessionClock(b.today, early, Date.now())} page={p.arm} updatedAt={open.dataUpdatedAt} />
      )}
    </div>
  );
}
