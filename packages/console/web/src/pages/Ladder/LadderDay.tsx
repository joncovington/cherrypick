import type { ReactNode } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import type { BridgedResult, LadderDay, LadderDayFund, LadderDayNextBuy, LadderLiveDay, LadderLiveStatus } from "@console/shared";
import { Card } from "../../components/DataTable";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Section } from "../../components/Section";
import { TabLink } from "../Flies/FliesFilter";
import { etToday } from "../../lib/etTime";
import {
  fillArms,
  isSelfDisarm,
  fillNet,
  fillWhy,
  liveRows,
  liveStory,
  longDate,
  nearestLevel,
  nextWhy,
  paperStory,
  price,
  sharedGaps,
  sharesText,
  signed,
  skipWhat,
  skipWhy,
  type DayTile,
  type LiveRow,
} from "./ladderDayWords";

/**
 * The ladder's today tab, told as what happened (`cli day`, the module's `day.py`): the session in a
 * sentence and four tiles, each fund's price through the session against its levels, every fill (the
 * arms that shared one on one line), each arm's money, and where each arm buys next. The day stepper
 * moves between the sessions the ledger holds. Every figure, fold and level is the module's; the page
 * draws and words them, and adds no arm to another.
 */

function note(title: string, text: string): CardHelpContent {
  return {
    title,
    body: (
      <HelpSection title="How to read it">
        <p>{text}</p>
      </HelpSection>
    ),
  };
}

/** The session the tab shows: `?day=` when it names one, else the latest the module holds. */
export function useDayParam(): string | null {
  const [params] = useSearchParams();
  const raw = params.get("day");
  return raw !== null && /^\d{4}-\d{2}-\d{2}$/.test(raw) ? raw : null;
}

/** The same page at another session: `?day=` set (or dropped for the latest), every other query kept. */
function dayHref(search: string, d: string | null): string {
  const next = new URLSearchParams(search);
  if (d === null) next.delete("day");
  else next.set("day", d);
  const q = next.toString();
  return q === "" ? "?" : `?${q}`;
}

/** Two links, not controls: stepping changes only which session the page reads. */
export function DayStepper({
  sessions,
  date,
}: {
  sessions: { prev: string | null; next: string | null; latest: string | null } | undefined;
  date: string | null;
}) {
  const { search } = useLocation();
  const prev = sessions?.prev ?? null;
  const next = sessions?.next ?? null;
  const step = (to: string | null, label: string, glyph: string) =>
    to === null ? (
      <span className="ld-step ld-step-off" aria-disabled="true" aria-label={label}>
        {glyph}
      </span>
    ) : (
      <Link className="ld-step" to={dayHref(search, to === sessions?.latest ? null : to)} replace aria-label={label}>
        {glyph}
      </Link>
    );
  return (
    <nav className="ld-stepper" aria-label="session">
      {step(prev, "Previous session", "‹")}
      <div className="ld-step-day">
        <span className="ld-step-label">{date === null ? "—" : longDate(date)}</span>
        <span className="ld-step-iso mono">{date ?? ""}</span>
      </div>
      {step(next, "Next session", "›")}
    </nav>
  );
}

function Tiles({ tiles }: { tiles: DayTile[] }) {
  return (
    <div className={`ld-tiles ld-tiles-${String(tiles.length)}`}>
      {tiles.map((t) => (
        <div key={t.k} className="ld-tile">
          <span className="ld-tile-k">{t.k}</span>
          <span
            className={`ld-tile-v mono ${t.tone === "pos" ? "pnl-pos" : t.tone === "neg" ? "pnl-neg" : t.tone === "warn" ? "ld-warn" : t.tone === "dim" ? "muted" : ""}`}
          >
            {t.v}
          </span>
          <span className="ld-tile-s">{t.s}</span>
        </div>
      ))}
    </div>
  );
}

// --------------------------------------------------------------------------- the chart
const W = 640;
const H = 150;
const PAD = 6;

function minuteOf(hm: string): number {
  const [h, m] = hm.split(":");
  return Number(h) * 60 + Number(m);
}

export interface ChartModel {
  points: string;
  ref: { y: number; price: number } | null;
  levels: { y: number; price: number; label: string }[];
  marks: { x: number; y: number; kind: "buy" | "sell" | "low" }[];
  gaps: { x: number; w: number }[];
  ticks: { label: string; left: number }[];
}

/** The fund's session on one scale: the path, the previous close, the nearest levels and every fill. Pure. */
export function chartModel(day: LadderDay, symbol: string, f: LadderDayFund): ChartModel {
  const t0 = minuteOf(day.hours.start);
  const t1 = minuteOf(day.hours.end);
  const x = (hm: string) => Math.round((PAD + ((W - 2 * PAD) * (minuteOf(hm) - t0)) / (t1 - t0)) * 10) / 10;
  const fills = day.fills.filter((fl) => fl.symbol === symbol);
  const near = nearestLevel(day.next_buys[symbol]);
  const levels: { price: number; label: string }[] = [];
  const add = (p: number | undefined | null, label: string) => {
    if (p === undefined || p === null || levels.some((l) => Math.abs(l.price - p) < 0.005)) return;
    levels.push({ price: p, label });
  };
  for (const fl of fills.filter((x2) => x2.side === "buy")) add(fl.lots[0]?.level, "bought at");
  if (near?.price != null)
    add(
      near.price,
      fills.some((x2) => x2.side === "buy")
        ? "next buy"
        : near.arms.length > 1
          ? `buy, ${String(near.arms.length)} arms`
          : `buy, ${near.arms[0] ?? ""}`,
    );
  const values = [
    ...f.path.map((p) => p[1]),
    ...fills.map((fl) => fl.price),
    ...levels.map((l) => l.price),
    ...(f.ref_close !== null ? [f.ref_close] : []),
  ];
  let lo = Math.min(...values);
  let hi = Math.max(...values);
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) {
    lo = 0;
    hi = 1;
  }
  const span = hi - lo || 1;
  lo -= span * 0.06;
  hi += span * 0.06;
  const y = (p: number) => Math.round((PAD + ((H - 2 * PAD) * (hi - p)) / (hi - lo)) * 10) / 10;
  const marks: ChartModel["marks"] = fills
    .filter((fl) => fl.time !== null)
    .map((fl) => ({ x: x(fl.time!), y: y(fl.price), kind: fl.side }));
  if (fills.length === 0 && f.low_ask !== null && f.low_at !== null) marks.push({ x: x(f.low_at), y: y(f.low_ask), kind: "low" });
  const gaps = f.gaps.map((g) => ({ x: x(g.start), w: Math.max(2, x(g.end) - x(g.start)) }));
  const ticks: ChartModel["ticks"] = [];
  for (let m = Math.ceil(t0 / 120) * 120; m <= t1; m += 120)
    ticks.push({ label: `${String(Math.floor(m / 60)).padStart(2, "0")}:00`, left: ((m - t0) / (t1 - t0)) * 100 });
  return {
    points: f.path.map(([hm, mid]) => `${String(x(hm))},${String(y(mid))}`).join(" "),
    ref: f.ref_close === null ? null : { y: y(f.ref_close), price: f.ref_close },
    levels: levels.map((l) => ({ ...l, y: y(l.price) })),
    marks,
    gaps,
    ticks,
  };
}

function FundChart({ day, symbol, f }: { day: LadderDay; symbol: string; f: LadderDayFund }) {
  const m = chartModel(day, symbol, f);
  const hasBuy = m.marks.some((k) => k.kind === "buy");
  const hasSell = m.marks.some((k) => k.kind === "sell");
  const hasLow = m.marks.some((k) => k.kind === "low");
  const range =
    f.ticks === 0
      ? "no quote recorded"
      : `low ${price(f.low_ask)} at ${f.low_at ?? "?"} · high ${price(f.high_bid)} at ${f.high_at ?? "?"} · last ${price(f.last_bid)}`;
  return (
    <div className="ld-fund">
      <div className="ld-fund-head">
        <span className="mono ld-fund-sym">{symbol}</span>
        <span className="muted ld-small">{range}</span>
      </div>
      <svg
        viewBox={`0 0 ${String(W)} ${String(H)}`}
        className="ld-chart"
        role="img"
        aria-label={`${symbol} through the session against its previous close and buy levels`}
      >
        {m.gaps.map((g) => (
          <rect key={`${String(g.x)}-${String(g.w)}`} className="ld-gap" x={g.x} y={0} width={g.w} height={H} />
        ))}
        {m.ref !== null && <line className="ld-ref" x1={PAD} x2={W - PAD} y1={m.ref.y} y2={m.ref.y} />}
        {m.levels.map((l) => (
          <line key={l.price} className="ld-lvl" x1={PAD} x2={W - PAD} y1={l.y} y2={l.y} />
        ))}
        {m.points !== "" && <polyline className="ld-path" points={m.points} />}
        {m.marks.map((k, i) => (
          <circle key={`${k.kind}-${String(i)}`} className={`ld-mk-${k.kind}`} cx={k.x} cy={k.y} r={5.5} />
        ))}
      </svg>
      <div className="ld-axis mono" aria-hidden="true">
        {m.ticks.map((t) => (
          <span key={t.label} style={{ left: `${String(t.left)}%` }}>
            {t.label}
          </span>
        ))}
      </div>
      <div className="ld-legend">
        {m.ref !== null && (
          <span>
            <i className="ld-key ld-key-ref" aria-hidden="true" />
            previous close <span className="mono">{price(m.ref.price)}</span>
          </span>
        )}
        {m.levels.map((l) => (
          <span key={l.price}>
            <i className="ld-key ld-key-lvl" aria-hidden="true" />
            {l.label} <span className="mono">{price(l.price)}</span>
          </span>
        ))}
        {hasBuy && (
          <span>
            <i className="ld-dot ld-dot-buy" aria-hidden="true" />
            bought
          </span>
        )}
        {hasSell && (
          <span>
            <i className="ld-dot ld-dot-sell" aria-hidden="true" />
            sold
          </span>
        )}
        {hasLow && (
          <span>
            <i className="ld-dot ld-dot-low" aria-hidden="true" />
            the day's low
          </span>
        )}
        {m.gaps.length > 0 && (
          <span className="ld-warn">
            <i className="ld-key ld-key-gap" aria-hidden="true" />
            no quotes
          </span>
        )}
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------- rows
interface Row {
  key: string;
  time: string;
  kind: string;
  tone: "buy" | "sell" | "plain" | "warn";
  what: string;
  why: string;
  arms: string[];
  live?: string | null;
  end: string;
}

function DayRows({ rows, liveArm, empty }: { rows: Row[]; liveArm: string | null; empty: { title: string; text: string } }) {
  if (rows.length === 0) {
    return (
      <div className="ld-empty">
        <strong>{empty.title}</strong>
        <span className="muted">{empty.text}</span>
      </div>
    );
  }
  return (
    <ul className="ld-rows">
      {rows.map((r) => (
        <li key={r.key} className="ld-row">
          <span className="ld-row-time mono">{r.time}</span>
          <span className={`ld-chip ld-chip-${r.tone} mono`}>{r.kind}</span>
          <div className="ld-row-main">
            <span className="ld-row-what mono">{r.what}</span>
            <span className="ld-row-why">{r.why}</span>
          </div>
          <div className="ld-row-end">
            {r.arms.map((a) => (
              <span
                key={a}
                className={`ld-arm mono ${liveArm !== null && (a === liveArm || a.startsWith(`${liveArm} `)) ? "ld-arm-live" : ""}`}
              >
                {a}
              </span>
            ))}
            {r.end !== "" && (
              <span className={`ld-row-net mono ${r.end.startsWith("+") ? "pnl-pos" : r.end.startsWith("-") ? "pnl-neg" : "muted"}`}>
                {r.end}
              </span>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}

function paperRows(day: LadderDay): Row[] {
  const rows: Row[] = [];
  for (const g of sharedGaps(day)) {
    rows.push({
      key: `gap-${g.gap.start}-${g.gap.kind}`,
      time: `${g.gap.start}–${g.gap.end}`,
      kind: g.gap.kind === "no_quotes" ? "NO QUOTES" : "NO TICKS",
      tone: "warn",
      what: g.gap.kind === "no_quotes" ? "No quotes" : "Nothing recorded",
      why: `${g.funds.join(", ")}: no buy or sale could be checked.`,
      arms: [],
      end: "",
    });
  }
  for (const f of day.fills) {
    rows.push({
      key: `${f.side}-${f.at}-${f.symbol}-${String(f.price)}`,
      time: f.time ?? "",
      kind: f.side === "buy" ? "BUY" : "SELL",
      tone: f.side,
      what: `${f.symbol} ${sharesText(f)} at ${price(f.price)}`,
      why: fillWhy(f, day.drops),
      arms: fillArms(f),
      end: fillNet(f),
    });
  }
  for (const s of day.skipped) {
    rows.push({
      key: `skip-${s.symbol}-${s.reason}-${s.from ?? ""}-${String(s.level)}-${String(s.held)}-${s.arms.join(",")}`,
      time: s.from !== null && s.to !== null && s.from !== s.to ? `${s.from}–${s.to}` : (s.from ?? ""),
      kind: "SKIP",
      tone: "plain",
      what: skipWhat(s),
      why: skipWhy(s),
      arms: s.arms,
      end: "",
    });
  }
  return rows.sort((a, b) => a.time.localeCompare(b.time));
}

// --------------------------------------------------------------------------- the net
function ArmsNet({ day }: { day: LadderDay }) {
  return (
    <div className="ld-table-wrap">
      <table className="ld-table">
        <thead>
          <tr>
            <th scope="col">Arm</th>
            <th scope="col">Bought</th>
            <th scope="col">Sold</th>
            <th scope="col">Realized net</th>
            <th scope="col">Open at close</th>
            <th scope="col">Marked change today</th>
            <th scope="col">Unrealized at close</th>
          </tr>
        </thead>
        <tbody>
          {day.arms.map((a) => {
            const none = a.open_at_close === 0;
            const tone = (v: number | null) => (v === null || v === 0 ? "muted" : v > 0 ? "pnl-pos" : "pnl-neg");
            return (
              <tr key={a.arm}>
                <td>
                  <span className="mono ld-strong">{a.arm}</span>
                  {a.live && <span className="ld-livechip">LIVE ARM</span>}
                  {!a.enabled && <span className="muted ld-small"> history</span>}
                </td>
                <td className="mono">{a.bought}</td>
                <td className="mono">{a.sold}</td>
                <td className="mono">
                  <div className={`ld-strong ${tone(a.net_pnl)}`}>{signed(a.net_pnl)}</div>
                  <div className="ld-small muted">
                    {a.sold === 0 ? "nothing sold" : `gross ${a.gross_pnl.toFixed(2)} − fees ${a.fees.toFixed(2)}`}
                  </div>
                </td>
                <td className="mono">{a.open_at_close}</td>
                <td className={`mono ${none ? "muted" : tone(a.marked_change)}`}>
                  {none ? "—" : a.marked_change === null ? "n/r" : signed(a.marked_change)}
                </td>
                <td className={`mono ${none ? "muted" : tone(a.unrealized)}`}>
                  {none ? "—" : a.unrealized === null ? "n/r" : signed(a.unrealized)}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function NextRows({ rows, drops }: { rows: LadderDayNextBuy[]; drops: LadderDay["drops"] }) {
  return (
    <>
      {rows.map((r: LadderDayNextBuy) => (
        <div key={`${r.basis}-${String(r.price)}-${r.arms.join(",")}`} className="ld-next-row">
          <span className="mono ld-next-price">{r.price === null ? "—" : price(r.price)}</span>
          <span className="mono ld-small">{r.arms.join(" · ")}</span>
          <span className="muted ld-small ld-next-why">{nextWhy(r, drops)}</span>
        </div>
      ))}
    </>
  );
}

function NextBuys({ day }: { day: LadderDay }) {
  const following = day.next_session ?? null;
  return (
    <div className="ld-next">
      {Object.entries(day.next_buys).map(([symbol, rows]) => {
        const f = day.funds[symbol];
        const ahead = following?.buys[symbol];
        const ref = following?.ref_closes[symbol];
        return (
          <div key={symbol} className="ld-next-fund">
            <div className="ld-fund-head">
              <span className="mono ld-fund-sym">{symbol}</span>
              <span className="muted ld-small">
                {f?.last_bid != null ? `last bid ${price(f.last_bid)} · ` : ""}previous close {price(f?.ref_close ?? null)}
              </span>
            </div>
            <span className="muted ld-small ld-next-when">at this session&apos;s close</span>
            <NextRows rows={rows} drops={day.drops} />
            {following !== null && ahead !== undefined && ref !== undefined ? (
              <>
                <span className="muted ld-small ld-next-when">
                  next session, {longDate(following.date)}: from the {price(ref)} close
                  {following.half_day ? " · a half day: the ladder takes no new lot, so these never rest" : ""}
                </span>
                <NextRows rows={ahead} drops={day.drops} />
              </>
            ) : (
              <span className="muted ld-small ld-next-when">next session: its levels show once this session&apos;s close posts</span>
            )}
          </div>
        );
      })}
    </div>
  );
}

// --------------------------------------------------------------------------- paper
export function LadderPaperDay({ res }: { res: BridgedResult<LadderDay> | undefined }) {
  if (res === undefined) return <p className="muted">Reading the session…</p>;
  if (!res.ok || res.data === null) return <p className="integrity-warn">{res.error ?? "The ladder's day read is unavailable."}</p>;
  const day = res.data;
  const story = paperStory(day);
  const rows = paperRows(day);
  return (
    <>
      <DayStepper sessions={day.sessions} date={day.date} />
      <Section concept="stand" tag="the day" question="What happened?">
        <Card
          title="the session"
          collapseKey="ladder-day-story"
          className="wh-wide ld-card"
          help={note(
            "The session",
            "One sentence for the session, then the tiles: lots bought and sold (the arms that took the same fill each count their own lot), how close the price came to a buy or what was skipped at a cap, and whether quotes were read all day. Each chart is the fund's mid through the session, its previous close, the nearest buy levels and every fill. All of it is the module's own day read.",
          )}
        >
          <p className="ld-headline">{story.headline}</p>
          {story.sub !== "" && <p className="ld-sub">{story.sub}</p>}
          <Tiles tiles={story.tiles} />
          <div className="ld-funds">
            {Object.entries(day.funds).map(([symbol, f]) => (
              <FundChart key={symbol} day={day} symbol={symbol} f={f} />
            ))}
          </div>
        </Card>
      </Section>
      <Section concept="add" tag="fills" question="What did it buy and sell?">
        <Card
          title="fills"
          collapseKey="ladder-day-fills"
          className="wh-wide ld-card"
          help={note(
            "Fills",
            "One line per fill. Arms that bought or sold at the same minute, fund and price share a line, each with its own lot. A buy under its level met a market already through it and filled at the ask; a sale above its target sold at the bid. A skip is a level an arm reached and did not buy, because of a cap.",
          )}
        >
          <DayRows
            rows={rows}
            liveArm={day.live_arm}
            empty={{ title: "No fills this session.", text: story.sub || "No buy level or target was reached." }}
          />
        </Card>
      </Section>
      <Section concept="hist" tag="net" question="What did each arm make?">
        <Card
          title="each arm"
          collapseKey="ladder-day-net"
          className="wh-wide ld-card"
          help={note(
            "Each arm",
            "The arms share fills, so their nets are never added together. Realized net is gross less fees on the lots sold this session; settlement and slippage are zero for shares. Marked change is what the lots open at the close moved through the session, at the closing bid, as a sale there would net. Unrealized is the open lots against their cost, the same way.",
          )}
        >
          <p className="muted ld-small ld-note">The arms share fills, so their nets are not added together. The live arm is first.</p>
          <ArmsNet day={day} />
        </Card>
      </Section>
      <Section concept="add" tag="next" question="Where would each arm buy next?">
        <Card
          title="next buys"
          collapseKey="ladder-day-next"
          className="wh-wide ld-card"
          help={note(
            "Next buys",
            "Each arm's next level at this session's close, from the module's own rule. Arms at the same level share a line. The chain arm buys under its last lot while it holds one, so its level can sit far under the others.",
          )}
        >
          <NextBuys day={day} />
          <div className="pf-mores">
            <TabLink to="/ladder/positions">Open lots</TabLink>
            <TabLink to="/ladder/history">History</TabLink>
            <TabLink to="/ladder/decisions">Every decision</TabLink>
          </div>
        </Card>
      </Section>
    </>
  );
}

// --------------------------------------------------------------------------- live
function ArmedStrip({ day }: { day: LadderLiveDay }) {
  const a = day.armed;
  const pct = (hm: string) => (minuteOf(hm) / (24 * 60)) * 100;
  // An older module sends no hours: the shipped window, as before it did.
  const start = day.hours?.start ?? "08:15";
  const end = day.hours?.end ?? "20:00";
  return (
    <div className="ld-strip-wrap">
      <div className="ld-strip" aria-hidden="true">
        {a.armed_at !== null && (
          <div
            className="ld-strip-armed"
            style={{ left: `${String(pct(a.armed_at))}%`, width: `${String(pct(a.disarmed_at ?? end) - pct(a.armed_at))}%` }}
          />
        )}
        <div className="ld-strip-session" style={{ left: `${String(pct(start))}%`, width: `${String(pct(end) - pct(start))}%` }}>
          <span className="mono">
            {start}–{end}
          </span>
        </div>
      </div>
      <div className="ld-axis mono" aria-hidden="true">
        {["04:00", "08:00", "12:00", "16:00", "20:00"].map((t) => (
          <span key={t} style={{ left: `${String(pct(t))}%` }}>
            {t}
          </span>
        ))}
      </div>
      <span className="muted ld-small">
        {a.armed_at === null
          ? "Not armed this session."
          : `Armed at ${a.armed_at}${a.disarmed_at !== null ? ` · ${isSelfDisarm(a.disarm_reason) ? "self-disarmed" : "disarmed"} at ${a.disarmed_at}` : " · still armed"}`}
      </span>
    </div>
  );
}

/** The gates in one line: each holds, or one that failed. An arm record that ended with a normal
 *  self-disarm is the day ending, not a failure, and reads so. */
export function gateChips(
  status: LadderLiveStatus | undefined,
  day: LadderLiveDay | null,
  today: string = etToday(),
): { name: string; tone: "ok" | "end" | "bad" }[] {
  // The gates are today's: only today's own self-disarm explains today's arm record.
  const ended = day !== null && day.date === today && isSelfDisarm(day.armed.disarm_reason);
  return (status?.gates ?? []).map((g) => ({
    name: g.name === "arm.record" && !g.ok && ended ? `today's arm: ended ${day?.armed.disarmed_at ?? ""}` : g.name,
    tone: g.ok ? "ok" : g.name === "arm.record" && ended ? "end" : "bad",
  }));
}

export function LadderLiveDayView({
  res,
  status,
  detail,
}: {
  res: BridgedResult<LadderLiveDay> | undefined;
  status: LadderLiveStatus | undefined;
  detail: ReactNode;
}) {
  if (res === undefined) {
    return (
      <>
        <p className="muted">Reading the live session…</p>
        {detail}
      </>
    );
  }
  if (!res.ok || res.data === null) {
    return (
      <>
        <p className="muted" role="note">
          {res.error ?? "The live day read is unavailable."}
        </p>
        {detail}
      </>
    );
  }
  const day = res.data;
  const story = liveStory(day);
  const rows: Row[] = liveRows(day).map((r: LiveRow, i) => ({ ...r, key: `${r.time}-${r.kind}-${String(i)}`, arms: [] }));
  const chips = gateChips(status, day);
  const holding = chips.filter((c) => c.tone === "ok").length;
  const bad = chips.filter((c) => c.tone === "bad");
  const ended = chips.some((c) => c.tone === "end");
  return (
    <>
      <DayStepper sessions={day.sessions} date={day.date} />
      <Section concept="stand" tag="the day" question="What happened?">
        <Card
          title="the session"
          collapseKey="ladder-live-day-story"
          className="wh-wide ld-card"
          help={note(
            "The live session",
            "When the loop was armed, what it would have sent or sent, and how the account and paper's twin arm compare. A dry-run loop reads the broker and writes down the orders it would send; it sends none.",
          )}
        >
          <p className="ld-headline">{story.headline}</p>
          <ArmedStrip day={day} />
          <Tiles tiles={story.tiles} />
        </Card>
      </Section>
      <Section concept="add" tag="orders" question={day.dry_run ? "What would it have sent?" : "What did it send?"}>
        <Card title="orders" collapseKey="ladder-live-day-orders" className="wh-wide ld-card">
          <DayRows
            rows={rows}
            liveArm={null}
            empty={{ title: "Nothing this session.", text: "The live loop journaled nothing for this session." }}
          />
        </Card>
      </Section>
      <Section concept="hist" tag="net" question="What did it make, next to paper?">
        <Card title="live and paper" collapseKey="ladder-live-day-net" className="wh-wide ld-card">
          <div className="ld-table-wrap">
            <table className="ld-table">
              <thead>
                <tr>
                  <th scope="col">Book</th>
                  <th scope="col">Bought</th>
                  <th scope="col">Sold</th>
                  <th scope="col">Realized net</th>
                  <th scope="col">Open at close</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>
                    <span className="ld-strong">Live</span>{" "}
                    <span className="mono muted ld-small">{`${day.arm} · ${day.funds.join("/")}${status?.account ? ` · ${status.account}` : ""}`}</span>
                  </td>
                  <td className="mono">{day.net.bought}</td>
                  <td className="mono">{day.net.sold}</td>
                  <td className="mono">{signed(day.net.net_pnl)}</td>
                  <td className="mono">{day.net.open_at_close}</td>
                </tr>
                <tr>
                  <td>
                    <span className="ld-strong">Paper</span>{" "}
                    <span className="mono muted ld-small">{`${day.paper_twin.arm} · ${day.funds.join("/")}`}</span>
                  </td>
                  <td className="mono">{day.paper_twin.bought}</td>
                  <td className="mono">{day.paper_twin.sold}</td>
                  <td className="mono">{signed(day.paper_twin.net_pnl)}</td>
                  <td className="mono muted">—</td>
                </tr>
              </tbody>
            </table>
          </div>
        </Card>
      </Section>
      <Section concept="add" tag="next" question="Ready for the next session?">
        <Card title="readiness" collapseKey="ladder-live-day-next" className="wh-wide ld-card">
          <p className="ld-ready">
            {status === undefined || !status.ok
              ? "The module's status could not be read, so readiness is not known."
              : bad.length === 0
                ? `${String(holding)} of ${String(chips.length)} gates hold.${ended ? ` Today's arm ended at ${day.armed.disarmed_at ?? "the disarm time"}, as it does every day: arm again from the Live page before the next session.` : ""}`
                : `${String(holding)} of ${String(chips.length)} gates hold. Unmet: ${bad.map((c) => c.name).join(", ")}.`}
          </p>
          <div className="ld-gates">
            {chips.map((c) => (
              <span key={c.name} className={`ld-gate ld-gate-${c.tone} mono`}>
                {c.name}
              </span>
            ))}
          </div>
        </Card>
      </Section>
      {detail}
    </>
  );
}
