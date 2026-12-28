import {
  LADDER_HOSPITAL_DAYS,
  type LadderLiveDay,
  type LadderLiveGate,
  type LadderLiveOrder,
  type LadderArmDecl,
  type LadderLivePayload,
  type LadderLiveStatus,
  type LadderLiveSummary,
} from "@console/shared";
import { Link } from "react-router-dom";
import { Card, DataCard, PnlCell } from "../../components/DataTable";
import { HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { ageLabel, fmtCash, fmtMoney } from "../../lib/format";
import { BidCell, price, targetText, whenEt } from "./ladderModels";
import { useLadderLiveDay } from "../../lib/api";
import { LadderLiveDayView, useDayParam } from "./LadderDay";
import { armedWords, gateState, isSelfDisarm, liveStatusWords, liveStory, standingSince } from "./ladderDayWords";
import { etTimeOfDay, etToday } from "../../lib/etTime";

/**
 * The ladder's pages under the frame's Live mode (issue #1337): the live loop's state and its own
 * ledger, READ ONLY. The gates, the mode, the arm, the halt flag and the standing dry-run intents are
 * the module's own (`live_loop --status`); the lots, orders and journal are `live_trades.db`. Three
 * tabs have a live read (today, open lots, history); every other tab says so in one line. The page
 * computes no gate, no fee and no P&L, and has no control: arming stays on the suite-wide Live page,
 * and nothing here can arm, disarm, halt or place an order.
 *
 * **LIVE and dry-run are told apart at the top and never merged.** The module ships in dry-run: the
 * loop reads the broker and journals the orders it would send, and sends none until `live.dry_run` is
 * false by hand. A ledger on this page holds real broker records only, so a dry-run machine shows
 * intents and journal rows, never a lot it did not buy. Nothing on these pages is paper, and a card
 * with nothing to show is left out rather than drawn empty.
 */

export function modeWords(status: LadderLiveStatus | undefined): { label: string; tone: "live" | "dry" | "unknown"; text: string } {
  if (status === undefined || !status.ok || status.mode === null) {
    return {
      label: "unknown",
      tone: "unknown",
      text: "The module's status could not be read, so whether the loop sends orders is not known. Nothing here is a verdict that it is safe.",
    };
  }
  if (status.mode === "live") {
    return {
      label: "LIVE",
      tone: "live",
      text: "live.dry_run is false: with every gate held, the loop places and cancels real orders on the designated account.",
    };
  }
  return {
    label: "dry-run",
    tone: "dry",
    text: "The loop reads the broker and journals the orders it would send; it sends none until live.dry_run is set to false by hand. Any lot below is a real fill on the account; the intents are not orders.",
  };
}

/** The badge the ladder frame wears on its Live tab: LIVE only on an explicit `live.dry_run: false`. */
export function LiveModeBadge({ status }: { status: LadderLiveStatus | undefined }) {
  const m = modeWords(status);
  return (
    <span className={m.tone === "live" ? "badge badge-live" : "badge badge-dryrun"}>
      {m.tone === "live" ? "LIVE" : m.tone === "dry" ? "DRY-RUN" : "MODE ?"}
    </span>
  );
}

function note(title: string, heading: string, text: string): CardHelpContent {
  return {
    title,
    body: (
      <HelpSection title={heading}>
        <p>{text}</p>
      </HelpSection>
    ),
  };
}

const BLOCKS: Record<LadderLiveGate["blocks"], string> = {
  all: "stops everything",
  new_buys: "stops new buys only",
};

/** `endedAt`: the session's arm ended with the loop's normal self-disarm at that time, so the arm
 *  record's gate reads as the day ending, not as a failure. */
function GateCard({ status, endedAt = null }: { status: LadderLiveStatus | undefined; endedAt?: string | null }) {
  const gates = status?.gates ?? [];
  return (
    <DataCard
      title="the live gates"
      className="lv-12"
      headers={["gate", "state", "what a failure stops", "why"]}
      loading={status === undefined}
      isError={status !== undefined && !status.ok}
      rowCount={gates.length}
      empty="the module reported no gate"
      help={note(
        "The gates",
        "How to read it",
        "Each gate is the module's own verdict with its own reason (live_loop --status). Every gate that stops everything must hold for the loop to act on the account; the halt flag stops new buys only, and held lots keep their resting sells. The page decides nothing: it shows what the module says, and the module re-reads the gates on every order.",
      )}
    >
      {gates.map((g) => {
        const tone = gateState(g, status, endedAt !== null);
        return (
          <tr key={g.name}>
            <td className="mono">{g.name}</td>
            <td>
              <span className={tone === "ok" ? "chip chip-ok" : tone === "bad" ? "chip chip-bad" : "chip"}>
                {tone === "ok"
                  ? "holds"
                  : tone === "end"
                    ? `ended ${endedAt ?? ""}`
                    : tone === "rest"
                      ? "stands"
                      : tone === "wait"
                        ? "waits"
                        : "fails"}
              </span>
            </td>
            <td className="muted">{BLOCKS[g.blocks]}</td>
            <td className={tone === "ok" || tone === "wait" || tone === "rest" ? "muted" : undefined} style={{ textAlign: "left" }}>
              {tone === "rest" ? `${g.reason}: this session's buys are over; the standing arm buys again next session` : g.reason || "—"}
            </td>
          </tr>
        );
      })}
    </DataCard>
  );
}

/** Today's session is over: a day that is no session at all (a weekend, a holiday), or a session day
 *  with the clock at or past the loop's window end. Before the window opens on a session day it is not
 *  over, whatever the ledger holds for the day yet: the arm record a day needs is the next one's only
 *  once this one has ended. */
export function sessionClosed(isSession: boolean, end: string, now: number = Date.now()): boolean {
  return !isSession || etTimeOfDay(now).slice(0, 5) >= end;
}

/** Whether today's session is over, by the clock and the market's calendar, whichever day the page is
 *  showing. The module says whether today is a session (`today`); an older one does not, and the
 *  weekday decides (a holiday then reads open until the module says otherwise). Null before a day has
 *  loaded: unknown, never closed. */
export function liveClosed(day: LadderLiveDay | null, now: number = Date.now()): boolean | null {
  if (day === null) return null;
  const today = etToday(new Date(now));
  const weekday = new Date(`${today}T00:00:00Z`).getUTCDay();
  // A payload read before midnight says nothing of today: its flag is used only on its own date.
  const isSession = day.today?.date === today ? day.today.session : weekday !== 0 && weekday !== 6;
  return sessionClosed(isSession, day.hours?.end ?? "20:00", now);
}

/** The live loop's state in one line: the mode, whether it is armed, ready or waiting for the day's
 *  arm record (neutral, the ordinary state), and the account, arm, halt flag, held submissions,
 *  orphans and loop beside it. The detail of each is in the gate table and the cards below. */
export function LiveStatusLine({
  live,
  status,
  armName = null,
  funds = [],
  closed,
}: {
  live: LadderLivePayload | undefined;
  status: LadderLiveStatus | undefined;
  armName?: string | null;
  funds?: string[];
  closed: boolean | null;
}) {
  const iteration = live?.lastIteration ?? null;
  const w = liveStatusWords(status, {
    arm: armName,
    funds,
    closed,
    orphans: live?.orphans.count ?? null,
    loop:
      live === undefined ? null : iteration === null ? "no tick" : `${iteration.status}, last tick ${ageLabel(iteration.ageSeconds)} ago`,
  });
  const m = modeWords(status);
  return (
    <p className={`ld-livestatus ld-livestatus-${w.tone}`} role="status">
      <span className={m.tone === "live" ? "badge badge-live" : "badge badge-dryrun"}>{m.tone === "live" ? "LIVE" : m.label}</span>{" "}
      <strong>{w.head}</strong> {w.facts.length > 0 && <span className="muted">{w.facts.join(" · ")}</span>}
    </p>
  );
}

/** The live loop on the paper today page: its line, its latest session in a sentence and the gates.
 *  Drawn only where the module has a live block (its status lists gates). Read only. */
export function LadderLiveBrief({ live, status }: { live: LadderLivePayload | undefined; status: LadderLiveStatus | undefined }) {
  if (status === undefined || !status.ok || status.gates.length === 0) return null;
  return <LiveBrief live={live} status={status} />;
}

/** The brief's body, which owns the live-day read: it is only mounted where the module has a live block. */
function LiveBrief({ live, status }: { live: LadderLivePayload | undefined; status: LadderLiveStatus }) {
  const day = useLadderLiveDay(null);
  const d = day.data?.ok === true ? day.data.data : null;
  const closed = liveClosed(d);
  // As on the live tab: today's own self-disarm is what explains the arm record's gate.
  const ended = d !== null && d.date === etToday() && isSelfDisarm(d.armed.disarm_reason) ? d.armed.disarmed_at : null;
  return (
    <Section concept="dir" tag="live" question="Is the live loop ready?">
      <Card title="the live loop" collapseKey="ladder-day-live" className="wh-wide ld-card">
        <LiveStatusLine live={live} status={status} armName={d?.arm ?? null} funds={d?.funds ?? []} closed={closed} />
        {d !== null && (
          <p className="muted ld-small ld-note">
            {d.date}: {armedWords(d, standingSince(status))} {liveStory(d, standingSince(status)).rest}
          </p>
        )}
      </Card>
      <GateCard status={status} endedAt={ended} />
    </Section>
  );
}

/** What the last tick's checks have to show: each card is drawn only when it has rows. */
function checksShown(status: LadderLiveStatus | undefined) {
  const checks = status?.checks ?? null;
  const funds = checks?.funds ?? [];
  const intents = checks?.intents ?? [];
  const problems = [
    ...(checks?.splitProblems ?? []).map((p) => `splits: ${p}`),
    ...(checks?.positionsReadable === false ? ["the broker's positions could not be read: no fund bought"] : []),
    ...(checks?.blocked ?? []).map((b) => `${b.fund}: ${b.reason}`),
  ];
  return { checks, funds, intents, problems };
}

function ChecksCards({ status }: { status: LadderLiveStatus | undefined }) {
  const { checks, funds, intents, problems } = checksShown(status);
  return (
    <>
      {funds.length > 0 && (
        <DataCard
          title="positions against the ledger"
          className="lv-6"
          headers={["fund", "ledger shares", "broker shares", "status"]}
          loading={status === undefined}
          isError={status !== undefined && !status.ok}
          rowCount={funds.length}
          numFrom={1}
          empty={checks === null ? "the loop has not ticked yet: no cross-check recorded" : "no fund checked on the last tick"}
          footer={
            checks === null ? undefined : (
              <>
                <span className="muted">last tick {checks.at ?? "—"}</span>
                {(checks.splitsDeclared ?? []).length > 0 && (
                  <span className="muted">
                    {" "}
                    · declared splits: {checks.splitsDeclared.map((s) => `${s.fund} ${s.ratio} ex ${s.exDate}`).join(", ")}
                  </span>
                )}
              </>
            )
          }
          help={note(
            "Positions against the ledger",
            "How to read it",
            "The broker's equity shares in each fund against the shares the live ledger holds. Fewer at the broker than in the ledger is a shortfall, and more is a surplus (shares the account holds by hand, never adopted). A shortfall or a ratio that looks like a split stops that fund's new buys. The figures are the last tick's, read from the module's own record.",
          )}
        >
          {funds.map((f) => (
            <tr key={f.fund}>
              <td>{f.fund}</td>
              <td>{f.ledger ?? "—"}</td>
              <td>{f.broker ?? "—"}</td>
              <td className={f.status === "match" ? "muted" : f.status === "surplus" ? undefined : "pnl-neg"}>
                {f.status ?? "—"}
                {f.suspectedSplit !== null ? ` · looks like a ${f.suspectedSplit} split` : ""}
              </td>
            </tr>
          ))}
        </DataCard>
      )}
      {problems.length > 0 && (
        <Card title="what is stopping buys" className="lv-6" collapseKey="ladder-live-problems">
          <ul className="pmcc-rules">
            {problems.map((p) => (
              <li key={p} className="pnl-neg">
                {p}
              </li>
            ))}
          </ul>
        </Card>
      )}
      {intents.length > 0 && (
        <DataCard
          title="standing dry-run intents"
          className="lv-12"
          headers={["order the loop would send", "lot", "shares", "limit", "tif", "why"]}
          loading={status === undefined}
          isError={status !== undefined && !status.ok}
          rowCount={intents.length}
          numFrom={2}
          empty={
            status?.mode === "live" ? "the loop is live: it sends its orders, it lists no intent" : "no intent standing on the last tick"
          }
          help={note(
            "Dry-run intents",
            "How to read it",
            "While live.dry_run is true the loop sends nothing: each order it would send is listed here, from its last tick, and journaled once when its terms change. These are not orders and none rests at the broker.",
          )}
        >
          {intents.map((i) => (
            <tr key={i.what}>
              <td className="mono">{i.what}</td>
              <td className="muted">{i.lot ?? "—"}</td>
              <td>{i.shares ?? "—"}</td>
              <td>{price(i.limit)}</td>
              <td className="muted">{i.tif ?? "—"}</td>
              <td className="muted" style={{ textAlign: "left" }}>
                {i.reason ?? "—"}
              </td>
            </tr>
          ))}
        </DataCard>
      )}
    </>
  );
}

function feeSource(s: string | null): string {
  return s === "broker" ? "broker's own rows" : s === "modeled" ? "modeled (the schedule)" : "not recorded";
}

function OpenLots({ live, marks }: { live: LadderLivePayload | undefined; marks: LadderLiveSummary | undefined }) {
  const lots = live?.openLots ?? [];
  return (
    <DataCard
      title="open live lots · at the bid, gross"
      className="lv-12"
      headers={[
        "arm",
        "fund",
        "bought (ET)",
        "lot",
        "cost",
        "target",
        "held",
        "sell at the broker",
        "fees so far",
        "bid",
        "value at the bid, gross",
      ]}
      loading={live === undefined}
      isError={live?.ledger === "failed"}
      rowCount={lots.length}
      numFrom={3}
      empty={ledgerLine(live, "No live lot is held.")}
      help={{
        title: "Open live lots",
        body: (
          <>
            <HelpSection title="Reading a row">
              <p>
                A lot is shares the loop bought at a resting limit and is waiting to sell at its target. Cost is shares times the price
                paid, whole position and negative (a debit). The sell is the order resting at the broker for this lot, with its state, limit
                and time in force; a lot with none shows a dash. Fees so far are the buy&apos;s, from the schedule until the broker&apos;s
                own rows are read. There is no stop.
              </p>
            </HelpSection>
            <HelpSection title="The mark">
              <p>
                The live loop stores no bid, so a held lot is marked at the recorded bid: the latest bid the paper loop read for the fund,
                with its time on the cell. Outside the loop&apos;s hours, a fund the streamer quotes overnight is marked at that fresher bid
                instead, labelled &ldquo;overnight bid&rdquo; with its time. It is shown only: nothing trades or gates on it. Value at the
                bid is shares times that bid, whole position and gross, before the fees on a sale; the figure in brackets is that value less
                the cost. A fund paper has no bid for shows a dash, never a zero.
              </p>
            </HelpSection>
            <HelpWarn title={`Past ${String(LADDER_HOSPITAL_DAYS)} days`}>
              <p>
                A lot held more than {String(LADDER_HOSPITAL_DAYS)} days is flagged. The live loop alerts and never acts on it
                automatically.
              </p>
            </HelpWarn>
          </>
        ),
      }}
    >
      {lots.map((l) => (
        <tr key={l.positionId} title={l.account === null ? undefined : `account ${l.account}`}>
          <td>{l.arm}</td>
          <td>{l.symbol}</td>
          <td>{whenEt(l.buySession, l.buyTime)}</td>
          <td className="mono" title={l.positionId}>
            {String(l.quantity)} × {price(l.buyPrice)}
          </td>
          <td>{fmtCash(l.entryValue)}</td>
          <td>{targetText(l)}</td>
          <td>
            {String(l.daysHeld)} {l.daysHeld === 1 ? "day" : "days"}
            {l.hospital ? (
              <>
                {" "}
                <WarnChip label={`past ${String(LADDER_HOSPITAL_DAYS)} d`} title="Held a long time">
                  Held more than {String(LADDER_HOSPITAL_DAYS)} days.
                </WarnChip>
              </>
            ) : null}
          </td>
          <td>
            {l.sell === null
              ? "—"
              : `${l.sell.state}${l.sell.final ? " (ended)" : ""} · ${price(l.sell.limit)}${l.sell.tif ? ` · ${l.sell.tif}` : ""}`}
          </td>
          <td title={feeSource(l.feesSource)}>{l.buyFees === null ? "n/r" : fmtMoney(l.buyFees)}</td>
          <LotMark mark={marks?.openLots[l.positionId]} />
        </tr>
      ))}
    </DataCard>
  );
}

/** A held live lot's bid and value at it, from `summary --live`; a dash for each with no mark. */
function LotMark({ mark }: { mark: LadderLiveSummary["openLots"][string] | undefined }) {
  if (mark === undefined || mark.bid === null || mark.valueAtBid === null) {
    return (
      <>
        <td>—</td>
        <td>—</td>
      </>
    );
  }
  return (
    <>
      <BidCell mark={mark} />
      <td>
        {fmtMoney(mark.valueAtBid)}{" "}
        <span className={mark.changeAtBid !== null && mark.changeAtBid < 0 ? "pnl-neg" : "pnl-pos"} title="value at the bid less the cost">
          ({fmtCash(mark.changeAtBid)})
        </span>
      </td>
    </>
  );
}

function orderWord(o: LadderLiveOrder): string {
  return o.filledShares !== null && o.filledShares > 0
    ? `${String(o.filledShares)} filled${o.fillPrice !== null ? ` @ ${price(o.fillPrice)}` : ""}`
    : "—";
}

function Orders({ live }: { live: LadderLivePayload | undefined }) {
  const orders = live?.orders ?? [];
  return (
    <DataCard
      title="orders"
      className="lv-6"
      headers={["side", "fund", "shares", "limit", "tif", "state", "fill", "fees", "placed", "account"]}
      loading={live === undefined}
      isError={live?.ledger === "failed"}
      rowCount={orders.length}
      numFrom={2}
      empty="no order recorded"
      help={note(
        "Orders",
        "How to read it",
        "Every order the live loop placed or found at the broker (one with a ladder client id the ledger had not recorded is marked adopted), working ones first and then the most recent that ended. State is the broker's. A resting sell on every held lot is the design: a disarm, an outage or a crash never leaves a lot without its exit.",
      )}
    >
      {orders.map((o) => (
        <tr key={o.clientId} className={o.final ? "muted" : undefined}>
          <td className={o.side === "buy" ? undefined : "pnl-pos"}>{o.side}</td>
          <td title={o.lotId ?? undefined}>{o.symbol}</td>
          <td>{o.shares}</td>
          <td>{price(o.limit)}</td>
          <td className="muted">{o.tif ?? "—"}</td>
          <td>
            {o.state}
            {o.adopted ? " · adopted" : ""}
          </td>
          <td>{orderWord(o)}</td>
          <td title={feeSource(o.feesSource)}>{o.fees === null ? "—" : fmtMoney(o.fees)}</td>
          <td className="muted">{o.placedSession ?? "—"}</td>
          <td className="muted">{o.account ?? "—"}</td>
        </tr>
      ))}
    </DataCard>
  );
}

const MODE_CHIP: Record<string, string> = {
  alert: "chip chip-bad",
  refused: "chip chip-bad",
  blocked: "chip chip-warn",
  dry_run: "chip chip-hold",
  split: "chip chip-ok",
  positions: "chip chip-hold",
  order: "chip chip-ok",
};

function Journal({ live, className = "lv-6" }: { live: LadderLivePayload | undefined; className?: string }) {
  const rows = live?.journal ?? [];
  return (
    <DataCard
      title="journal"
      className={className}
      headers={["day", "kind", "fund", "what", "times"]}
      loading={live === undefined}
      isError={live?.ledger === "failed"}
      rowCount={rows.length}
      empty="the journal is empty"
      help={note(
        "Journal",
        "How to read it",
        "The live loop's own decision journal, newest first: alerts (a lot past its days, a partial fill), refusals (an order the broker or a gate turned down), buys it blocked and why, splits applied, and the dry-run intents, one row until their terms change. Accounts are masked.",
      )}
    >
      {rows.map((r) => (
        <tr key={r.id} title={r.detail ?? undefined}>
          <td className="muted">{r.tradeDate}</td>
          <td>
            <span className={MODE_CHIP[r.mode] ?? "chip"}>{r.mode.replace("_", "-")}</span>
          </td>
          <td>{r.symbol}</td>
          <td style={{ textAlign: "left" }}>{r.reason}</td>
          <td className="muted">{r.occurrences > 1 ? `×${String(r.occurrences)}` : ""}</td>
        </tr>
      ))}
    </DataCard>
  );
}

/** What every Live tab opens with: whether the loop sends orders (told apart from live, never merged), and a ledger or status that could not be read. */
export function LiveLedgerNotes({ live, status }: { live: LadderLivePayload | undefined; status: LadderLiveStatus | undefined }) {
  const mode = modeWords(status);
  return (
    <>
      <p className="ts-muted ts-status" role="note">
        <strong>{mode.tone === "live" ? "Live." : mode.tone === "dry" ? "Dry-run, not live." : "Mode unknown."}</strong> {mode.text}
      </p>
      {status !== undefined && !status.ok && <p className="integrity-warn">{status.error}</p>}
      {live?.ledger === "failed" && (
        <p className="integrity-warn">The live ledger could not be read: {live.ledgerError ?? "unknown error"}</p>
      )}
    </>
  );
}

/** The one line a Live tab shows in place of a table with nothing in it. */
export function ledgerLine(live: LadderLivePayload | undefined, whenEmpty: string): string {
  return live?.ledger === "absent" ? "No live ledger on this machine yet." : whenEmpty;
}

/** The open lots tab under Live: the live book's held lots, marked at paper's recorded bid (`marks`, `summary --live`). */
export function LadderLiveLots({
  live,
  status,
  marks,
}: {
  live: LadderLivePayload | undefined;
  status: LadderLiveStatus | undefined;
  marks?: LadderLiveSummary | undefined;
}) {
  const notes = <LiveLedgerNotes live={live} status={status} />;
  if (live !== undefined && live.openLots.length === 0) {
    return (
      <div className="pf-layout">
        {notes}
        <p className="muted" role="note">
          {ledgerLine(live, "No live lot is held.")}
        </p>
      </div>
    );
  }
  return (
    <div className="pf-layout">
      {notes}
      <Section concept="stand" tag="the book" question="Which live lots are held?">
        <OpenLots live={live} marks={marks} />
      </Section>
    </div>
  );
}

/** The decisions tab under Live: the live loop's own journal, full width; paper's decisions are never shown here. */
export function LadderLiveDecisions({ live, status }: { live: LadderLivePayload | undefined; status: LadderLiveStatus | undefined }) {
  const notes = <LiveLedgerNotes live={live} status={status} />;
  if (live !== undefined && live.journal.length === 0) {
    return (
      <div className="pf-layout">
        {notes}
        <p className="muted" role="note">
          {ledgerLine(live, "The live loop has journaled nothing.")}
        </p>
      </div>
    );
  }
  return (
    <div className="pf-layout">
      {notes}
      <Section concept="add" tag="decisions" question="What did the live loop decide, and why?">
        <Journal live={live} className="lv-12" />
      </Section>
    </div>
  );
}

/** The arms tab under Live: the live arm's declared row and its reading in paper's columns, from
 *  `summary --live`. An unmarked arm says so and draws no total. */
export function LadderLiveArms({ summary, decl = [] }: { summary: LadderLiveSummary | undefined; decl?: LadderArmDecl[] }) {
  const names = Object.keys(summary?.arms ?? {});
  const declared = decl.filter((a) => summary?.liveArm === a.arm || names.includes(a.arm));
  return (
    <div className="pf-layout">
      {summary !== undefined && !summary.ok && <p className="integrity-warn">{summary.error}</p>}
      <Section concept="dir" tag="the arm" question="What does the live arm do?">
        <DataCard
          title="the live arm"
          className="lv-12"
          headers={["arm", "entry", "target", "what it does"]}
          loading={summary === undefined}
          rowCount={declared.length}
          empty={summary?.liveArm ? `${summary.liveArm} is not declared in the ladder's config` : "live.arm is not set"}
        >
          {declared.map((a) => (
            <tr key={a.arm}>
              <td>{a.arm}</td>
              <td>{a.entry ?? "—"}</td>
              <td>{a.target ?? "—"}</td>
              <td className="muted" style={{ textAlign: "left" }}>
                {a.summary ?? "—"}
              </td>
            </tr>
          ))}
        </DataCard>
      </Section>
      <Section concept="edge" tag="the reading" question="How is the live arm doing so far?">
        <DataCard
          title="by arm · live ledger"
          className="lv-12"
          headers={[
            "arm",
            "lots",
            "sold",
            "open",
            "realised net",
            "unrealised at the bid",
            "total",
            `sold within ${String(LADDER_HOSPITAL_DAYS)} d`,
            `open past ${String(LADDER_HOSPITAL_DAYS)} d`,
          ]}
          loading={summary === undefined}
          isError={summary !== undefined && !summary.ok}
          rowCount={names.length}
          numFrom={1}
          empty="no live lot has been bought yet"
          help={note(
            "By arm, live",
            "The figures",
            "The live ledger's own lots. Realised net is the sold lots after fees. Unrealised at the bid is the held lots at paper's recorded bid, gross, before the fees on a sale: the live loop stores no bid. Where a held lot's fund has no recorded bid the arm reads unmarked and no total is drawn. Total is the two together.",
          )}
        >
          {names.map((arm) => {
            const a = summary!.arms[arm]!;
            const total = a.unrealisedAtBid === null ? null : Math.round((a.netPnl + a.unrealisedAtBid) * 100) / 100;
            return (
              <tr key={arm}>
                <td>{arm}</td>
                <td>{a.lots}</td>
                <td>{a.closed}</td>
                <td>{a.open}</td>
                <td
                  className={a.netPnl > 0 ? "pnl-pos" : a.netPnl < 0 ? "pnl-neg" : undefined}
                  title={`gross ${fmtMoney(a.grossPnl)} less fees ${fmtMoney(a.fees)}`}
                >
                  {fmtMoney(a.netPnl)}
                </td>
                <td title={a.unmarked > 0 ? `${String(a.unmarked)} held lot(s) with no recorded bid` : undefined}>
                  {a.unrealisedAtBid === null ? <span className="muted">unmarked</span> : <PnlCell v={a.unrealisedAtBid} />}
                </td>
                <td>{total === null ? <span className="muted">—</span> : <PnlCell v={total} />}</td>
                <td>{a.soldWithin18d}</td>
                <td className={a.inHospital > 0 ? "pnl-neg" : undefined}>{a.inHospital}</td>
              </tr>
            );
          })}
        </DataCard>
      </Section>
    </div>
  );
}

/** Any tab with no live read yet: one line and a way back to today, never the paper book's figures under a live label. */
export function LadderNoLiveRead() {
  return (
    <div className="pf-layout">
      <p className="muted" role="note">
        No live read for this tab. <Link to="/ladder/summary?mode=live">Back to today</Link>
      </p>
    </div>
  );
}

/**
 * The today tab under Live: the session as what happened (`LadderDay.tsx`: the arm, the orders it would
 * send or sent, live beside paper's twin, readiness for the next session), then every gate, check and
 * journal row the loop keeps, for the detail. Read only: arming stays on the Live page.
 */
export function LadderLiveToday({ live, status }: { live: LadderLivePayload | undefined; status: LadderLiveStatus | undefined }) {
  const date = useDayParam();
  const day = useLadderLiveDay(date);
  const checks = status?.checks ?? null;
  const gates = status?.gates ?? [];
  const showJournal = live === undefined || (live.ledger !== "absent" && live.journal.length > 0);
  const showOrders = live === undefined || (live.ledger !== "absent" && live.orders.length > 0);
  // The gates are today's: a session's self-disarm explains the arm record's gate only when it is today's.
  const d = day.data?.data ?? null;
  const ended = d !== null && d.date === etToday() && isSelfDisarm(d.armed.disarm_reason) ? d.armed.disarmed_at : null;
  const closed = liveClosed(d);
  const detail = (
    <Section concept="dir" tag="detail" question="Every gate, check and journal row">
      <Card title="the live loop" collapseKey="ladder-live-line" className="lv-12">
        <LiveStatusLine live={live} status={status} armName={d?.arm ?? null} funds={d?.funds ?? []} closed={closed} />
      </Card>
      {(status === undefined || gates.length > 0) && <GateCard status={status} endedAt={ended} />}
      {(status === undefined || checks !== null) && <ChecksCards status={status} />}
      {showJournal && <Journal live={live} />}
      {showOrders && <Orders live={live} />}
    </Section>
  );
  return (
    <div className="pf-layout">
      <LiveLedgerNotes live={live} status={status} />
      {live?.ledger === "absent" ? (
        <>
          <p className="muted" role="note">
            {ledgerLine(live, "")}
          </p>
          {detail}
        </>
      ) : (
        <LadderLiveDayView res={day.data} status={status} detail={detail} />
      )}
      <p className="ts-muted ts-status" role="note">
        Arm it from the Live page. Nothing here arms.
      </p>
    </div>
  );
}
