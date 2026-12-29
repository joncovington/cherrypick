import {
  LADDER_HOSPITAL_DAYS,
  type LadderArmDecl,
  type LadderLivePayload,
  type LadderLiveStatus,
  type LadderLiveSummary,
} from "@console/shared";
import { Link } from "react-router-dom";
import { DataCard, PnlCell } from "../../components/DataTable";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { fmtMoney } from "../../lib/format";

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
