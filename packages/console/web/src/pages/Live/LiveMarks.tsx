import { createContext, useContext } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ManageLiveAccount, ManageLivePayload, ManageLiveTrade } from "@console/shared";
import { fmtCash, fmtMoney, fmtFrac } from "../../lib/format";
import { ageText, tone } from "./manageParts";
import { getJson } from "../../lib/api";
import { WarnChip } from "../../components/WarnChip";

/**
 * Live marks (2026-10-22): the newest evaluation re-priced from the stream cache every few seconds
 * (`/api/manage/live`). Display only -- the verdicts, levels and the record are the evaluation's, and
 * nothing here re-judges a trade. A trade or a book figure with any stale input reads a dash.
 */

export function useManageLive(enabled: boolean) {
  return useQuery<ManageLivePayload>({
    queryKey: ["manage-live"],
    queryFn: async () => {
      return getJson<ManageLivePayload>("/api/manage/live");
    },
    enabled,
    // The streamer writes quotes as they tick; five seconds is live to the eye and cheap to read.
    refetchInterval: 5_000,
  });
}

export interface LiveMarks {
  payload: ManageLivePayload;
  trades: Map<string, ManageLiveTrade>;
}

/** Null while the page shows a past session, or before the first read. */
export const LiveMarksContext = createContext<LiveMarks | null>(null);

export function useLiveMarks(): LiveMarks | null {
  return useContext(LiveMarksContext);
}

export function liveMarks(payload: ManageLivePayload | undefined): LiveMarks | null {
  return payload ? { payload, trades: new Map(payload.trades.map((t) => [t.tradeId, t])) } : null;
}

/** Why a trade has no live figure, for its hover. */
function missing(t: ManageLiveTrade | undefined): string {
  if (!t) return "not in the newest evaluation";
  return `${t.legsQuoted} of ${t.legsTotal} legs have a fresh quote: no live mark until every leg does`;
}

export function LivePnlCell({ id }: { id: string }) {
  const live = useLiveMarks();
  const t = live?.trades.get(id);
  if (!t || t.pnlGross === null) {
    return (
      <td className="muted" style={{ textAlign: "right" }} title={live ? missing(t) : "live marks show on the newest evaluation"}>
        —
      </td>
    );
  }
  const shown = t.pnlNet ?? t.pnlGross;
  return (
    <td
      className={tone(shown)}
      style={{ textAlign: "right" }}
      title={`${t.pnlNet === null ? "gross (no fee record)" : `gross ${fmtMoney(t.pnlGross)}, net of the evaluation's fees`} · live value ${fmtCash(t.value)}`}
    >
      {fmtMoney(shown)}
      {t.pnlNet === null ? <span className="muted"> gr</span> : null}
    </td>
  );
}

export function LiveCaptureCell({ id }: { id: string }) {
  const live = useLiveMarks();
  const t = live?.trades.get(id);
  if (!t || t.capture === null) {
    return (
      <td className="muted" style={{ textAlign: "right" }} title={live ? missing(t) : undefined}>
        —
      </td>
    );
  }
  return (
    <td className={tone(t.capture)} style={{ textAlign: "right" }}>
      {fmtFrac(t.capture, 0)}
      {t.atTakeProfit ? (
        <>
          {" "}
          <span
            className="chip chip-ok"
            title="the live value is at or past the evaluation's take-profit level: the next evaluation judges it"
          >
            at TP
          </span>
        </>
      ) : null}
      {t.atStop ? (
        <>
          {" "}
          <span className="chip chip-bad" title="the live value is at or past the evaluation's stop level: the next evaluation judges it">
            at stop
          </span>
        </>
      ) : null}
    </td>
  );
}

/**
 * In the evaluation head, as chips at its top right, only what qualifies the live columns: nothing
 * while every trade streams in the session, an amber chip when marks are partial or closing marks.
 * Each chip's hover card holds the full sentence. `accounts` limits the account chips to the accounts
 * the page draws (null: all); `day` shows each one's day P&L and net liq even when every leg streams,
 * otherwise an account gets a chip only when a leg is not streaming.
 */
export function LiveStatus({ accounts = null, day = true }: { accounts?: string[] | null; day?: boolean }) {
  const live = useLiveMarks();
  if (!live) return null;
  const p = live.payload;
  const whole = p.trades.filter((t) => t.pnlGross !== null).length;
  const lines = p.accounts
    .filter((a) => accounts === null || accounts.includes(a.account ?? "?"))
    .filter((a) => day || a.legsMarked < a.legsTotal)
    .map((a) => <LiveAccountLine key={a.account ?? "?"} a={a} closed={p.closedMarks} />);
  if (whole === 0) {
    return (
      <WarnChip label={p.closedMarks ? "no closing marks" : "no live marks"} title={p.closedMarks ? "No closing marks" : "No live marks"}>
        {p.closedMarks
          ? "closing marks: none (no quote in the last four days: the streamer is down, or the held legs are subscribed only from the next evaluation)"
          : `live marks: none streaming (no quote under ${p.maxAgeSeconds} s old: the market is shut, the streamer is down, or the held legs are subscribed only from the next evaluation)`}
      </WarnChip>
    );
  }
  const missing = p.trades.length - whole;
  const basis = `On the evaluation's basis and levels; the verdicts are the evaluation's${
    p.oldestQuoteAt !== null ? ` · oldest quote ${ageText(Date.now() - p.oldestQuoteAt)} old` : ""
  }.`;
  return (
    <>
      {p.closedMarks ? (
        <WarnChip label="closing marks" title="Closing marks">
          <p>closing marks, the market out of its session</p>
          <p>{basis}</p>
        </WarnChip>
      ) : null}
      {missing > 0 ? (
        <WarnChip label={`${missing} of ${p.trades.length} not live`} title="Trades without a live mark">
          <p>
            {missing} of {p.trades.length} trades without a live mark (a leg not streaming)
          </p>
          {p.closedMarks ? null : <p>{basis}</p>}
        </WarnChip>
      ) : null}
      {lines}
    </>
  );
}

/** The account's day on the live marks (2026-11-04), as chips: day P&L and an estimated net liq in a
 *  plain chip (left out when a stale leg dashes both), and the legs the stream is not carrying in a red one, named so a stale price never
 *  passes as a live one. Out of the session (`closed`, 2026-11-05) each leg's mark is its last quote,
 *  the session's close, and the chips say so. */
export function LiveAccountLine({ a, closed = false }: { a: ManageLiveAccount; closed?: boolean }) {
  const stale = a.legsTotal - a.legsMarked;
  const quiet = a.quietLegs ?? [];
  const day = a.dayPl === null ? "—" : fmtCash(a.dayPl);
  const nlv = a.netLiqEstimate === null ? "—" : fmtMoney(a.netLiqEstimate);
  // With a stale leg dashing both figures, the red chip says it all.
  const figures = stale === 0 || a.dayPl !== null || a.netLiqEstimate !== null;
  return (
    <>
      {figures ? (
        <WarnChip
          tone="plain"
          label={
            <>
              {a.account ?? "?"}: day P&amp;L <span className={a.dayPl === null ? "muted" : tone(a.dayPl)}>{day}</span> · net liq ≈ {nlv}
            </>
          }
          title={`${a.account ?? "?"} on the live marks`}
        >
          <p>
            day P&amp;L {day}:{" "}
            {closed
              ? "each leg's closing mark less the broker's previous close: the last session's P&L until the broker rolls its closes"
              : "each leg's live mark less the broker's previous close; a leg opened today counts from its previous close, not its fill"}
          </p>
          <p>
            net liq ≈ {nlv}: an estimate: the evaluation's net liq moved by the evaluated legs' live marks; cash is the snapshot's
            {a.legsLeftOut ? `, and ${a.legsLeftOut} 0DTE legs left out of the evaluation are not moved` : ""}
          </p>
          {stale > 0 ? null : (
            <p>
              {closed
                ? `market closed: all ${a.legsTotal} legs at their closing marks`
                : quiet.length > 0
                  ? `${a.legsTotal - quiet.length} of ${a.legsTotal} legs streaming`
                  : `all ${a.legsTotal} legs streaming`}
            </p>
          )}
          {quiet.length > 0 ? (
            <p>
              {quiet.length} on a quote unchanged for over two minutes, greeks still updating:{" "}
              {quiet.map((l) => `${l.contract} (${ageText(Date.now() - l.quotedAt)})`).join(", ")}
            </p>
          ) : null}
        </WarnChip>
      ) : null}
      {stale > 0 ? (
        <WarnChip
          tone="bad"
          label={`${stale} leg${stale === 1 ? "" : "s"} ${closed ? "stale 4 days" : "not streaming"}`}
          title={`${a.account ?? "?"}: ${closed ? "legs with no quote in four days" : "legs not streaming"}`}
        >
          {stale} of {a.legsTotal} legs {closed ? "with no quote in four days" : "not streaming"}: held at the evaluation's price, so the
          day P&amp;L and net liq read a dash
        </WarnChip>
      ) : null}
    </>
  );
}
