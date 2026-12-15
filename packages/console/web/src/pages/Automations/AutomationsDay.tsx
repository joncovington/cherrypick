import { Link, useSearchParams } from "react-router-dom";
import type {
  AutomationDayCard,
  AutomationDayLeg,
  AutomationDayPath,
  AutomationDayPosition,
  AutomationDayState,
  AutomationsDay,
  ModelledKind,
} from "@console/shared";
import { Card } from "../../components/DataTable";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Section } from "../../components/Section";
import { useAutomationsDay } from "../../lib/api";
import { dollars } from "../../lib/format";
import { automationHref, floorFoot } from "./automationsModels";
import { ModelledChip, ModelledNote, lineKinds, modelledFoot } from "../../components/ModelledMark";

/**
 * Automations › today, one session as it happened: what each automation did, what it holds, what the
 * book made and what comes next. Every state and figure is the automations module's (`cli day`, read
 * through `/api/automations/day`); this page words and draws them and adds nothing up. The day stepper
 * is `?date=`; no date is today, or the latest session the ledger holds.
 */

const WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
const n2w = (n: number): string => WORDS[n] ?? String(n);
const cap = (s: string): string => s.charAt(0).toUpperCase() + s.slice(1);
const plural = (n: number, one: string, many = `${one}s`): string => (n === 1 ? one : many);

/** Signed whole-position dollars: +$560.00, −$5.00 (a true minus), $0.00; a null is a dash. */
export function money(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  if (v === 0) return "$0.00";
  return `${v > 0 ? "+" : "−"}$${dollars(v)}`;
}

const tone = (v: number | null | undefined): string => (v === null || v === undefined || v === 0 ? "muted" : v > 0 ? "pnl-pos" : "pnl-neg");
const price = (v: number | null | undefined): string => (v === null || v === undefined ? "—" : v.toFixed(2));
/** A negative number in the module's words with a true minus ("-0.69%" reads "−0.69%"). */
const minus = (s: string): string => s.replace(/(^|[\s(])-(?=\d)/g, "$1−");

const DAY_NAMES: Record<string, string> = { Mon: "Mondays", Tue: "Tuesdays", Wed: "Wednesdays", Thu: "Thursdays", Fri: "Fridays" };

function dayLabel(doc: AutomationsDay): string {
  if (doc.session === null) return "no session";
  const d = new Date(`${doc.session}T12:00:00`);
  return d.toLocaleDateString("en-US", { weekday: "short", day: "numeric", month: "short" });
}

/** The day in one sentence, from the module's counts. */
export function headline(doc: AutomationsDay): string {
  const c = doc.counts;
  const parts: string[] = [];
  if (c.due === 0) parts.push(doc.isToday && !doc.sessionOver ? "No automation is due today." : "No automation was due.");
  else {
    const took =
      c.entered === 0 ? "None of the automations due entered" : `${cap(n2w(c.entered))} ${plural(c.entered, "automation")} entered`;
    const rest = [
      c.passed > 0 ? `${n2w(c.passed)} stayed out` : null,
      c.noData > 0 ? `${n2w(c.noData)} had no data` : null,
      c.pending > 0 ? `${n2w(c.pending)} ${plural(c.pending, "is", "are")} still to decide` : null,
    ].filter((x): x is string => x !== null);
    const all = [took, ...rest];
    parts.push(`${all.length === 1 ? took : `${all.slice(0, -1).join(", ")} and ${all[all.length - 1]!}`}.`);
  }
  const closed = c.closed + c.settled;
  if (closed > 0) parts.push(`${cap(n2w(closed))} ${plural(closed, "position")} closed.`);
  if (c.settling > 0) {
    parts.push(
      `${cap(n2w(c.settling))} of the day's positions expired at the close and ${plural(c.settling, "settles", "settle")} when the close posts, usually the next morning.`,
    );
  }
  return parts.join(" ");
}

/** What else the reader should know: a stretch with no prices, a mark older than the last price. */
export function subline(doc: AutomationsDay): string[] {
  const out: string[] = [];
  // Underlyings missing the same stretch read as one line.
  const gaps = new Map<string, string[]>();
  for (const [sym, p] of Object.entries(doc.paths).sort(([a], [b]) => a.localeCompare(b))) {
    if (p?.gap) gaps.set(`${p.gap.from}|${p.gap.to}`, [...(gaps.get(`${p.gap.from}|${p.gap.to}`) ?? []), sym]);
  }
  for (const [key, syms] of gaps) {
    const [from, to] = key.split("|");
    out.push(`No ${syms.join(" or ")} prices were recorded from ${from!} to ${to!}, so the rules due then could not be checked.`);
  }
  // A settling position's last mark older than the price its estimate uses; positions marked at the same
  // minute and price read as one line.
  const stale = new Map<string, string[]>();
  for (const card of doc.cards) {
    for (const v of card.positions) {
      const s = v.settling;
      if (s !== null && v.mark !== null && v.mark.time !== null && s.time !== null && v.mark.time < s.time && v.mark.spot !== null) {
        const key = `${v.symbol}|${v.mark.time}|${price(v.mark.spot)}|${price(s.spot)}|${s.time}`;
        stale.set(key, [...(stale.get(key) ?? []), card.name]);
      }
    }
  }
  for (const [key, names] of stale) {
    const [sym, markTime, markSpot, spot, time] = key.split("|");
    const who = names.length === 1 ? `${names[0]!}'s last mark was` : `The last marks of ${names.join(" and ")} were`;
    const uses = names.length === 1 ? "which the estimate uses" : "which the estimates use";
    out.push(`${who} at ${markTime!} with ${sym!} at ${markSpot!}; ${sym!} was ${spot!} at ${time!}, ${uses}.`);
  }
  if (doc.halfDay) out.push("An early close: no automation enters on a half day.");
  return out;
}

const STATE: Record<AutomationDayState, { label: string; cls: string }> = {
  settling: { label: "expired · settling", cls: "ad-chip ad-chip-warn" },
  settled: { label: "settled", cls: "ad-chip ad-chip-done" },
  closed: { label: "closed", cls: "ad-chip ad-chip-done" },
  entered: { label: "entered", cls: "ad-chip ad-chip-in" },
  held: { label: "held", cls: "ad-chip" },
  passed: { label: "no entry", cls: "ad-chip" },
  no_data: { label: "no data", cls: "ad-chip ad-chip-warn" },
  pending: { label: "pending", cls: "ad-chip" },
};

const RIGHT: Record<string, string> = { P: "put", C: "call" };

/** "2 × sold 7390 put · bought 7380 put", and for a calendar each expiry. */
export function legWords(v: AutomationDayPosition): string {
  const leg = (l: AutomationDayLeg): string => {
    const n = Math.abs(l.side ?? 1);
    return `${(l.side ?? 0) < 0 ? "sold" : "bought"} ${n > 1 ? `${String(n)} × ` : ""}${price(l.strike).replace(/\.00$/, "")} ${RIGHT[l.right ?? ""] ?? l.right ?? ""}${l.far ? ` (${l.expiry ?? "far"})` : ""}`;
  };
  const head = v.quantity > 1 ? `${String(v.quantity)} × ` : "";
  return `${head}${v.legs.map(leg).join(" · ")}, expiring ${v.expiration}`;
}

const perShare = (mid: number): string => `${Math.abs(mid).toFixed(2)} ${mid >= 0 ? "credit" : "debit"}`;

function Row({ k, v, cls, strong, dim }: { k: string; v: string; cls?: string; strong?: boolean; dim?: boolean }) {
  return (
    <div className={`ad-money-row${dim ? " muted" : ""}${strong ? " ad-strong" : ""}`}>
      <span>{k}</span>
      <span className={`mono ${cls ?? ""}`}>{v}</span>
    </div>
  );
}

function PositionMoney({ v }: { v: AutomationDayPosition }) {
  const entry = (
    <Row k={v.entryValue >= 0 ? "Entry, credit received" : "Entry, debit paid"} v={money(v.entryValue)} cls={tone(v.entryValue)} />
  );
  if (v.exit !== null) {
    const x = v.exit;
    return (
      <div className="ad-money">
        {entry}
        <Row
          k={x.reason === "settlement" ? `Settled at ${price(x.settlePrice)}` : `Closed${x.time ? ` at ${x.time}` : ""}`}
          v={money(x.exitValue)}
          cls={tone(x.exitValue)}
        />
        <Row k="Fees" v={money(x.fees === null ? null : -x.fees)} dim />
        <Row k="Settlement" v={money(x.settlement === null ? null : -x.settlement)} dim />
        <Row k="Slippage" v={money(x.slippage === null ? null : -x.slippage)} dim />
        <Row k="Net" v={money(x.net)} cls={tone(x.net)} strong />
      </div>
    );
  }
  if (v.settling !== null) {
    const s = v.settling;
    return (
      <div className="ad-money">
        {entry}
        <Row k={`Worth at ${v.symbol} ${price(s.spot)}`} v={money(s.exitValue)} cls={tone(s.exitValue)} />
        <Row k="Fees" v={money(-s.fees)} dim />
        <Row k="Settlement" v={money(-s.settlement)} dim />
        <Row k="Slippage" v={money(-s.slippage)} dim />
        <Row k="Estimated net" v={money(s.net)} cls={tone(s.net)} strong />
      </div>
    );
  }
  return (
    <div className="ad-money">
      {entry}
      <Row
        k={v.mark?.time ? `Marked at ${v.mark.time}` : "Marked"}
        v={v.mark === null ? "—" : `$${Math.abs(v.mark.value).toLocaleString("en-US", { minimumFractionDigits: 2 })}`}
      />
      <Row k="Change today" v={money(v.changeToday)} cls={tone(v.changeToday)} />
      <Row k="Unrealized at mid" v={money(v.unrealised)} cls={tone(v.unrealised)} strong />
      <Row k="Fees paid" v={money(v.entryFees === null ? null : -v.entryFees)} dim />
    </div>
  );
}

function positionNote(v: AutomationDayPosition, session: string): string | null {
  if (v.state === "settling")
    return v.settling === null ? "No price was recorded to estimate its settlement from." : "Estimated: it settles at the posted close.";
  if (v.state === "settled") return "Settled at the posted close.";
  if (v.closesAt !== null && (v.state === "entered" || v.state === "held"))
    return `Closes ${v.expiration === session ? "today" : v.expiration} at ${v.closesAt}.`;
  return null;
}

function when(card: AutomationDayCard, session: string): string {
  const v = card.positions[0];
  if (v === undefined) return card.decision?.window ? `checked ${card.decision.window}` : "";
  const entered = v.entrySession === session ? `in ${v.entryTime ?? ""}` : `in ${v.entrySession} ${v.entryTime ?? ""}`;
  if (v.state === "settling" || v.state === "settled")
    return `${entered} · expired ${v.expiration === session ? "at the close" : v.expiration}`;
  if (v.state === "closed") return `${entered} · out ${v.exit?.time ?? ""}`;
  return `${entered} · open`;
}

/** How its close was modelled rather than measured: the exit's kinds, or a settling estimate at its floor
 * (an estimate is counted only as a floor; its own `estimated` says it is an estimate). */
function modelledOf(v: AutomationDayPosition): ModelledKind[] {
  const kinds = new Set<ModelledKind>(v.exit?.modelled ?? []);
  if (v.exit?.floorSettled === true || v.settling?.floorSettled === true) kinds.add("floor_settled");
  return [...kinds];
}

/** The kinds an automation's net row counts: its realised closes' kinds, and a floor among its settling estimates. */
function rowKinds(r: AutomationDayCard): ModelledKind[] {
  const kinds = lineKinds({ modelled: r.realisedModelled });
  return r.settlingFloor > 0 && !kinds.includes("floor_settled") ? ["floor_settled", ...kinds] : kinds;
}

/** The realized tile's foot with the floor closes it counts and the net without them, as the
 * performance tiles give it (`floorFoot`); `base` alone with none. */
function realisedFoot(m: AutomationDayCard | AutomationsDay["book"], base: string): string {
  return floorFoot({ floorSettled: m.realisedFloor, netPriced: m.realisedPriced } as Parameters<typeof floorFoot>[0], base);
}

function AutomationCard({ card, session }: { card: AutomationDayCard; session: string }) {
  const s = STATE[card.state];
  const d = card.decision;
  return (
    <Card
      title={
        <span className="ad-card-title">
          <Link to={automationHref(card.name)}>{card.name}</Link>
          <span className={s.cls}>{s.label}</span>
        </span>
      }
      collapseKey={`automations-day-${card.name}`}
      className="lv-4 ad-card"
      controls={<span className="mono muted ad-when">{when(card, session)}</span>}
    >
      {card.positions.length === 0 ? (
        <>
          <p className="ad-what">{d?.state === "pending" ? `Due: its window is ${d.window ?? "later today"}.` : "No entry."}</p>
          {d?.words ? <p className="ad-why">{minus(d.words)}</p> : null}
          {d?.checks ? (
            <p className="muted ad-foot">
              Checked {String(d.checks)} {plural(d.checks, "time")} in its window{d.window ? `, ${d.window}` : ""}.
            </p>
          ) : null}
        </>
      ) : (
        card.positions.map((v) => (
          <div key={v.positionId} className="ad-pos">
            <p className="ad-what">
              {legWords(v)}, {perShare(v.entryMid)}
              {modelledOf(v).length > 0 ? (
                <>
                  {" "}
                  <ModelledChip kinds={modelledOf(v)} />
                </>
              ) : null}
            </p>
            {v.state === "held" ? <p className="ad-why">Held from {v.entrySession}.</p> : null}
            {v.state === "settling" && v.mark !== null ? (
              <p className="ad-why">
                Last mark {money(v.mark.value)} at {v.mark.time}
                {v.mark.spot !== null ? ` with ${v.symbol} at ${price(v.mark.spot)}` : ""}.
              </p>
            ) : null}
            <PositionMoney v={v} />
            {positionNote(v, session) !== null ? <p className="muted ad-foot">{positionNote(v, session)}</p> : null}
          </div>
        ))
      )}
    </Card>
  );
}

// --------------------------------------------------------------------------- the chart
const W = 640;
const H = 150;
const PAD = 6;

interface Mark {
  x: number;
  y: number;
  cls: string;
  label: string;
}

/** One underlying through the session: its path, the day's short strikes from the minute each was
 * sold, the entries, the last mark of a settling position and the last price. Drawn to scale. */
export function DayChart({
  symbol,
  path,
  cards,
  session,
}: {
  symbol: string;
  path: AutomationDayPath;
  cards: AutomationDayCard[];
  session: string;
}) {
  const views = cards.flatMap((c) => c.positions.map((v) => ({ c, v }))).filter(({ v }) => v.symbol === symbol);
  const today = views.filter(({ v }) => v.entrySession === session);
  const strikes = views
    .filter(({ v }) => v.expiration === session)
    .flatMap(({ c, v }) =>
      v.legs
        .filter((l) => (l.side ?? 0) < 0 && !l.far && l.strike !== null)
        .map((l) => ({
          name: c.name,
          strike: l.strike as number,
          from: v.entrySession === session ? (v.entryMinute ?? path.openMinute) : path.openMinute,
        })),
    );
  const values = [...path.points.map((p) => p[1]), ...strikes.map((s) => s.strike)];
  let lo = Math.min(...values);
  let hi = Math.max(...values);
  const span = hi - lo || 1;
  lo -= span * 0.06;
  hi += span * 0.06;
  const x = (m: number): number => PAD + ((W - 2 * PAD) * (m - path.openMinute)) / (path.closeMinute - path.openMinute);
  const y = (p: number): number => PAD + ((H - 2 * PAD) * (hi - p)) / (hi - lo);
  const line = path.points.map(([m, s]) => `${x(m).toFixed(1)},${y(s).toFixed(1)}`).join(" ");
  const toMin = (t: string | null): number | null => (t === null ? null : Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5)));
  const marks: Mark[] = [];
  for (const { c, v } of today) {
    if (v.entryMinute !== null && v.entrySpot !== null)
      marks.push({ x: x(v.entryMinute), y: y(v.entrySpot), cls: "ad-mk-in", label: `${c.name} entered at ${v.entryTime ?? ""}` });
  }
  const settling = views.find(({ v }) => v.state === "settling" && v.mark !== null && v.mark.spot !== null);
  const markMin = settling ? toMin(settling.v.mark!.time) : null;
  if (settling && markMin !== null)
    marks.push({ x: x(markMin), y: y(settling.v.mark!.spot!), cls: "ad-mk-mark", label: `last mark at ${settling.v.mark!.time ?? ""}` });
  marks.push({
    x: x(path.last.minute),
    y: y(path.last.spot),
    cls: "ad-mk-last",
    label: `last price ${price(path.last.spot)} at ${path.last.time}`,
  });
  const ticks = [];
  for (let m = path.openMinute; m <= path.closeMinute; m += 60) ticks.push(m);
  const uniq = [...new Map(strikes.map((s) => [`${s.name}-${String(s.strike)}`, s])).values()];
  const colourOf = (name: string): string => `ad-strike-${String([...new Set(uniq.map((s) => s.name))].indexOf(name) % 4)}`;
  return (
    <div className="ad-chart">
      <div className="ad-chart-head">
        <span className="mono ad-sym">{symbol}</span>
        <span className="muted">
          opened {price(path.first.spot)} · low {price(path.low)} · high {price(path.high)} · last {price(path.last.spot)} at{" "}
          {path.last.time}
        </span>
      </div>
      <svg
        viewBox={`0 0 ${String(W)} ${String(H)}`}
        role="img"
        aria-label={`${symbol} through the session with the day's entries and short strikes`}
        className="ad-svg"
      >
        {path.gap ? (
          <rect className="ad-gap" x={x(path.gap.fromMinute)} y={0} width={x(path.gap.toMinute) - x(path.gap.fromMinute)} height={H} />
        ) : null}
        {uniq.map((s) => (
          <line
            key={`${s.name}-${String(s.strike)}`}
            className={`ad-strike ${colourOf(s.name)}`}
            x1={x(s.from)}
            x2={W - PAD}
            y1={y(s.strike)}
            y2={y(s.strike)}
          />
        ))}
        <polyline className="ad-path" points={line} />
        {marks.map((m) => (
          <circle key={m.label} className={m.cls} cx={m.x} cy={m.y} r={5}>
            <title>{m.label}</title>
          </circle>
        ))}
      </svg>
      <div className="ad-axis mono" aria-hidden="true">
        {ticks.map((m) => (
          <span key={m} style={{ left: `${String((100 * (x(m) - PAD)) / (W - 2 * PAD))}%` }}>
            {`${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`}
          </span>
        ))}
      </div>
      <div className="ad-legend">
        {[...new Set(uniq.map((s) => s.name))].map((name) => (
          <span key={name} className="ad-leg">
            <span className={`ad-leg-line ${colourOf(name)}`} />
            {name} short{" "}
            {uniq
              .filter((s) => s.name === name)
              .map((s) => price(s.strike).replace(/\.00$/, ""))
              .join(" / ")}
          </span>
        ))}
        {today.length > 0 ? (
          <span className="ad-leg">
            <span className="ad-leg-dot ad-mk-in" />
            entered
          </span>
        ) : null}
        {settling ? (
          <span className="ad-leg">
            <span className="ad-leg-dot ad-mk-mark" />
            last mark {settling.v.mark!.time}
          </span>
        ) : null}
        <span className="ad-leg">
          <span className="ad-leg-dot ad-mk-last" />
          last price {path.last.time}
        </span>
        {path.gap ? (
          <span className="ad-leg ad-warn">
            <span className="ad-leg-band" />
            no prices {path.gap.from}–{path.gap.to}
          </span>
        ) : null}
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------- the page
const HELP: CardHelpContent = {
  title: "What happened",
  body: (
    <HelpSection title="Where the figures come from">
      <p>
        Every state and figure is the automations module&apos;s own. Realized net is gross less fees, settlement and slippage on what closed
        or settled. A position past its expiry&apos;s close that has not settled is estimated by the engine&apos;s own settlement at the
        last price the loop recorded, and the estimate is replaced by the settled figures once the close posts. Open positions are marked at
        the mid, before the cost of closing. Each automation holds its own positions, so the book is their sum.
      </p>
    </HelpSection>
  ),
};

function Tile({ k, v, foot, cls }: { k: string; v: string; foot: string; cls?: string }) {
  return (
    <div className="ad-tile">
      <span className="ad-tile-k">{k}</span>
      <span className={`mono ad-tile-v ${cls ?? ""}`}>{v}</span>
      <span className="muted ad-tile-foot">{foot}</span>
    </div>
  );
}

function Stepper({ doc }: { doc: AutomationsDay }) {
  const [params] = useSearchParams();
  const href = (d: string | null): string => {
    const p = new URLSearchParams(params);
    if (d === null) p.delete("date");
    else p.set("date", d);
    const q = p.toString();
    return q === "" ? "?" : `?${q}`;
  };
  // Past the latest session the ledger holds, the next step is today (no date), until the page is today.
  const next = doc.next ?? (doc.isToday || params.get("date") === null ? undefined : null);
  return (
    <nav className="ad-stepper" aria-label="session">
      {doc.previous ? (
        <Link className="ad-step" to={href(doc.previous)} aria-label={`previous session, ${doc.previous}`}>
          ‹
        </Link>
      ) : (
        <span className="ad-step ad-step-off" aria-hidden="true">
          ‹
        </span>
      )}
      <span className="ad-step-day">
        <span>{dayLabel(doc)}</span>
        <span className="mono muted">{doc.session}</span>
      </span>
      {next !== undefined ? (
        <Link className="ad-step" to={href(next)} aria-label={next === null ? "today" : `next session, ${next}`}>
          ›
        </Link>
      ) : (
        <span className="ad-step ad-step-off" aria-hidden="true">
          ›
        </span>
      )}
    </nav>
  );
}

export function AutomationsDayView() {
  const [params] = useSearchParams();
  const date = params.get("date");
  const q = useAutomationsDay(date);
  const doc = q.data;
  if (doc === undefined) {
    return (
      <Section concept="stand" tag="the day" question="What happened?">
        <Card title="the day" className="lv-12" collapseKey="automations-day-loading">
          <p className="muted">{q.isError ? "the day read failed" : "loading the day…"}</p>
        </Card>
      </Section>
    );
  }
  return <DayView doc={doc} />;
}

/** The day drawn from the module's document: the stepper, the sentence and tiles, the charts, a card per
 * automation, the net table and the next session. */
export function DayView({ doc }: { doc: AutomationsDay }) {
  if (!doc.ok) {
    return (
      <Section concept="stand" tag="the day" question="What happened?">
        <Card title="the day" className="lv-12" collapseKey="automations-day-error">
          <p className="muted">{doc.error}</p>
        </Card>
      </Section>
    );
  }
  const session = doc.session ?? "";
  const c = doc.counts;
  const firstSettling = doc.cards.flatMap((x) => x.positions).find((v) => v.settling !== null)?.settling ?? null;
  const settlingSym = doc.cards.flatMap((x) => x.positions).find((v) => v.settling !== null)?.symbol ?? "";
  const chartSymbols = Object.entries(doc.paths).filter(
    (e): e is [string, AutomationDayPath] => e[1] !== null && doc.cards.some((x) => x.positions.some((v) => v.symbol === e[0])),
  );
  const rows = doc.cards.filter((x) => x.realised !== null || x.settling !== null || x.change !== null || x.unrealised !== null);
  const notDue = doc.notDue.filter((n) => !n.holding);
  return (
    <>
      <Section concept="stand" tag="the day" question="What happened?">
        <Card title="the day" className="lv-12 ad-day" collapseKey="automations-day" help={HELP} controls={<Stepper doc={doc} />}>
          <p className="ad-headline">{headline(doc)}</p>
          {subline(doc).map((s) => (
            <p key={s} className="ad-sub">
              {s}
            </p>
          ))}
          <div className="ad-tiles">
            <Tile
              k="Entered"
              v={c.due === 0 ? "—" : `${String(c.entered)} of ${String(c.due)}`}
              foot={
                [
                  c.passed ? `${String(c.passed)} stayed out` : null,
                  c.noData ? `${String(c.noData)} no data` : null,
                  c.pending ? `${String(c.pending)} pending` : null,
                ]
                  .filter(Boolean)
                  .join(" · ") || "due this session"
              }
            />
            <Tile
              k="Closed or settled"
              v={String(c.closed + c.settled)}
              foot={c.settling > 0 ? `${String(c.settling)} expired, settling` : "nothing waiting to settle"}
            />
            <Tile
              k="Realized net"
              v={money(doc.book.realised)}
              cls={tone(doc.book.realised)}
              foot={realisedFoot(
                doc.book,
                doc.book.realised === null
                  ? "the session is not over"
                  : c.closed + c.settled === 0
                    ? "nothing closed or settled"
                    : "closed and settled today",
              )}
            />
            <Tile
              k="Settling, estimated"
              v={doc.book.settling === null ? "—" : money(doc.book.settling)}
              cls={tone(doc.book.settling)}
              foot={modelledFoot(
                doc.book.settlingFloor > 0 ? { floor_settled: doc.book.settlingFloor } : {},
                firstSettling === null
                  ? "nothing expired unsettled"
                  : `at ${settlingSym} ${price(firstSettling.spot)}, ${firstSettling.time ?? ""}`,
              )}
            />
            <Tile
              k="Open: change today"
              v={money(doc.book.change)}
              cls={tone(doc.book.change)}
              foot={`${String(c.open)} open, at the mid`}
            />
          </div>
          {chartSymbols.map(([sym, path]) => (
            <DayChart key={sym} symbol={sym} path={path} cards={doc.cards} session={session} />
          ))}
        </Card>
      </Section>
      <Section concept="add" tag="entries and exits" question="What did each automation do?">
        {doc.cards.length === 0 ? (
          <Card title="automations" className="lv-12" collapseKey="automations-day-none">
            <p className="muted">No automation was due and none held a position.</p>
          </Card>
        ) : (
          doc.cards.map((card) => <AutomationCard key={card.name} card={card} session={session} />)
        )}
        <p className="ad-also muted">
          {notDue.length > 0
            ? `Not due on ${DAY_NAMES[doc.weekday ?? ""] ?? doc.weekday ?? "this day"}: ${notDue.map((n) => `${n.name} (${n.weekdays})`).join(", ")}. `
            : ""}
          {doc.off > 0 ? `${String(doc.off)} ${plural(doc.off, "automation is", "automations are")} switched off` : ""}
          {doc.retired > 0 ? `${doc.off > 0 ? " and " : ""}${String(doc.retired)} retired` : ""}
          {doc.off > 0 || doc.retired > 0 ? ". " : ""}
          <Link to="/automations/groups">Groups ›</Link>
        </p>
      </Section>
      <Section concept="income" tag="net" question="What did the book make today?">
        <Card title="net by automation" className="lv-12" collapseKey="automations-day-net">
          <div className="ad-table-wrap">
            <table className="ad-table">
              <thead>
                <tr>
                  <th scope="col">automation</th>
                  <th scope="col">realized net</th>
                  <th scope="col">settling, estimated net</th>
                  <th scope="col">open: marked change today</th>
                  <th scope="col">open: unrealized at mid</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.name}>
                    <td>
                      <Link to={automationHref(r.name)}>{r.name}</Link>
                      {rowKinds(r).length > 0 ? (
                        <>
                          {" "}
                          <ModelledChip kinds={rowKinds(r)} />
                        </>
                      ) : null}
                    </td>
                    <td className={`mono ${tone(r.realised)}`}>{money(r.realised)}</td>
                    <td className={`mono ${tone(r.settling)}`}>{money(r.settling)}</td>
                    <td className={`mono ${tone(r.change)}`}>{money(r.change)}</td>
                    <td className={`mono ${tone(r.unrealised)}`}>{money(r.unrealised)}</td>
                  </tr>
                ))}
                <tr className="ad-total">
                  <td>book</td>
                  <td className={`mono ${tone(doc.book.realised)}`}>{money(doc.book.realised)}</td>
                  <td className={`mono ${tone(doc.book.settling)}`}>{money(doc.book.settling)}</td>
                  <td className={`mono ${tone(doc.book.change)}`}>{money(doc.book.change)}</td>
                  <td className={`mono ${tone(doc.book.unrealised)}`}>{money(doc.book.unrealised)}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <ModelledNote counts={doc.book.realisedModelled} scope="today" withoutFloor={doc.book.realisedPriced} />
          {doc.book.settlingFloor > 0 ? (
            <p className="modelled-note">
              ⚑ {String(doc.book.settlingFloor)} {plural(doc.book.settlingFloor, "settling estimate")}{" "}
              {plural(doc.book.settlingFloor, "settles", "settle")} a far leg at its floor: an estimate of a floor value, not a measured
              close.
            </p>
          ) : null}
          <p className="muted ad-foot">
            Each automation holds its own positions, so the rows add up to the book. Net is gross less fees, settlement and slippage. A
            settling figure is worked out at the last price and becomes the settled one when the close posts. Marks are at the mid, before
            the cost of closing.
          </p>
        </Card>
      </Section>
      {doc.ahead !== null && doc.ahead.items.length > 0 ? (
        <Section concept="stand" tag="next" question="What happens next session?">
          <Card title={`${doc.ahead.weekday} ${doc.ahead.session}`} className="lv-12" collapseKey="automations-day-ahead">
            <ul className="ad-ahead">
              {doc.ahead.items.map((i, n) => (
                // One automation can settle or close several positions, so the place in the list keys it.
                <li key={`${String(n)}-${i.kind}-${i.name}`}>
                  <span className="mono muted ad-ahead-t">{i.time ?? "—"}</span>
                  {i.name === "" ? null : (
                    <Link className="mono" to={automationHref(i.name)}>
                      {i.name}
                    </Link>
                  )}
                  <span className="ad-ahead-w">
                    {i.kind === "due" && i.maxOpen != null && (i.holds ?? 0) > 0
                      ? `${i.words} It holds ${String(i.holds)} of ${String(i.maxOpen)}.`
                      : i.words}
                  </span>
                </li>
              ))}
            </ul>
            <div className="pf-mores">
              <Link to="/automations/positions">Positions ›</Link>
              <Link to="/automations/history">History ›</Link>
              <Link to="/automations/decisions">Every decision ›</Link>
            </div>
          </Card>
        </Section>
      ) : null}
    </>
  );
}
