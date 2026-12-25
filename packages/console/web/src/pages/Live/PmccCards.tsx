import { EvidenceTag } from "../../components/EvidenceTag";
import { useContext, useEffect, type ReactNode } from "react";
import type {
  ManageAccount,
  ManageFired,
  ManagePmcc,
  ManagePmccPosition,
  ManagePmccRecognize,
  ManagePmccRoll,
  ManageTrade,
} from "@console/shared";
import { Card } from "../../components/DataTable";
import { HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { WarnChip } from "../../components/WarnChip";
import { EVIDENCE_WORDS, evidenceText } from "../../components/EvidenceTag";
import { CardLightbox, LightboxFrame, useOpenParam } from "../Backtest/CardLightbox";
import { Lead, Sums } from "./PortfolioCards";
import { chainLegs } from "./PositionCards";
import { Section } from "../../components/Section";
import { expiryWords } from "./AttentionCard";
import { DiagonalIntentLook, diagonalsAsked } from "./IntentLook";
import { PmccAccount, PmccIntentChoice, askFor } from "./PmccIntent";
import { pruneIntentAnswers } from "./intentAnswers";
import { BoxButton, BoxButtons, PortfolioBoxContext } from "./portfolioBoxContext";
import { useLiveMarks } from "./LiveMarks";
import { livePmccs } from "./liveLegs";
import { Cells, HeadRow, useColumns, type Column } from "../../components/columns";
import { fmtCash, fmtMoney, fmtPrice, fmtFrac } from "../../lib/format";
import {
  ACTION_LABEL,
  ActionChip,
  DetailCard,
  Kv,
  Money,
  Signed,
  StatusChip,
  TestedChip,
  VerdictsHeld,
  VERDICT_CHIP,
  bandText,
  beyondText,
  feesPaid,
  px,
  etStamp,
  share,
  strike,
} from "./manageParts";
import { GuideLink } from "../../components/GuideLink";
import { Link } from "react-router-dom";
import { ViewSwitch, useViewChoice } from "../../components/ViewSwitch";
import { CardRows, type CardRow } from "./CardRows";
import { accountTitle } from "./accountTitle";
import type { Box } from "./PortfolioBox";

/**
 * Live → pmcc: each poor man's covered call packages/manage reads on the account (`pmcc.py`),
 * one card per name whose calls have a PMCC's shape, and the PMCC rules
 * that fired on the trades holding its legs. The columns are the wheel cards' wherever they mean the
 * same thing (today's check on a short, the skate yield, the rules and their rolls).
 *
 * It computes nothing. The delta at entry and today, the width check, the P&L if assigned and the
 * skate yield are manage's; "passes", "exposed", "tested", "beyond the band", "inside its life" and
 * the long's roll are manage's flags, never worked out here from the figures beside them. Money is in
 * the suite's layout: signed whole-position cash (+ received), fees a cost shown once, and every
 * per-share figure says so.
 */

export const NO_PMCC = "One is recognized when";

/** Why there is no PMCC, in the evaluation's own recognition limits (`pmcc.recognize`); where the
 *  evaluation embeds no ruleset, the conditions without their numbers rather than numbers it was not
 *  judged by. */
export function noPmccText(rc: ManagePmccRecognize | null | undefined): string {
  const delta = rc?.entryMinDelta != null ? rc.entryMinDelta.toFixed(2) : "the entry floor";
  // An evaluation from before 2026-11-04 was also judged by days left; say so in its own numbers.
  const long = rc?.minLongDays != null ? `, with at least ${rc.minLongDays} days left when it was bought` : "";
  const short = rc?.maxShortDays != null ? ` with at most ${rc.maxShortDays} days left` : "";
  return (
    `${NO_PMCC} a long call entered at ${delta} delta or more${long} (or a name given intent: "pmcc" in ` +
    `the ruleset) has one shorter-dated call of the same size sold against it${short}, at or above the ` +
    "long's strike, and no shares on the name."
  );
}

function delta(v: number | null): string {
  return v === null ? "—" : v.toFixed(2);
}

/** Manage's width verdict. Null is "no cost to judge it against", never a pass. A pass manage flags
 *  thin (the cost over three quarters of the width) says so; the flag is manage's, never worked out
 *  here from the figures. */
export function WidthChip({ passes, thin = null }: { passes: boolean | null; thin?: boolean | null }) {
  if (passes === null) return <span className="chip muted">unknown</span>;
  if (!passes) return <span className="chip chip-warn">fails</span>;
  return thin ? <span className="chip chip-warn">passes, thin</span> : <span className="chip">passes</span>;
}

/** Manage's early-assignment flag. Null is "not judged" (no mark), never "not exposed". */
export function ExposureChip({ exposed }: { exposed: boolean | null }) {
  if (exposed === null) return <span className="chip muted">unknown</span>;
  return exposed ? <span className="chip chip-warn">exposed</span> : <span className="chip">not exposed</span>;
}

function status(p: ManagePmccPosition): string {
  if (p.reconciled === false) return "unreconciled";
  return "open";
}

/* ------------------------------------------------------------------ the cards */

/** What manage decided, in words for the card's title chip and the position card. An evaluation
 * written before `recognition` falls back to the flag, and an unrecognised one there says only "not a
 * PMCC", since it cannot tell a diagonal from a candidate not yet decided. */
export function kindOf(p: ManagePmccPosition): { kind: string; chipClass: string; recognised: string } {
  const r = p.recognition ?? (p.recognized === true ? "pmcc" : p.recognized === false ? null : undefined);
  if (r === "pmcc") return { kind: "PMCC", chipClass: "chip", recognised: "yes" };
  if (r === "diagonal") return { kind: "diagonal", chipClass: "chip muted", recognised: "no, a diagonal" };
  if (r === "unknown") {
    // Muted, not amber: nothing to act on, it is decided once the entry day's close is in.
    return { kind: "PMCC? not yet decided", chipClass: "chip muted", recognised: "not yet: the delta at entry is unknown" };
  }
  if (r === null) return { kind: "not a PMCC", chipClass: "chip muted", recognised: "no" };
  return { kind: "unknown", chipClass: "chip muted", recognised: "—" };
}

/** The intent row: what is set and where, and the key that sets it on this PMCC alone (manage's
 * `trades.<long contract>.intent`), so it can be copied into the config as it stands. */
export function intentWords(p: ManagePmccPosition): string {
  const key = p.intentKey ? `trades key "${p.intentKey}"` : null;
  return key ? `${intentSet(p)} · ${key}` : intentSet(p);
}

/** What is set, and where, without the key: the row beside the choice, which writes the key itself. */
function intentSet(p: ManagePmccPosition): string {
  return p.intent && p.intentSource === "contract"
    ? `${p.intent}, set on this long`
    : p.intent && p.intentSource === "symbol"
      ? `${p.intent}, set on ${p.underlying} (every PMCC on the name)`
      : "none set";
}

/** Where the chain's money runs from: this long alone, or back through the longs it was rolled from. */
export function chainWords(p: ManagePmccPosition): string {
  const stitched = p.continued.length ? `; continues ${p.continued.join(", ")} (two-order roll, confirmed)` : "";
  if (!p.chainSince || p.chainSince === p.long.opened) return `this long only${stitched}`;
  return `since ${p.chainSince}, through its rolls${stitched}`;
}

function PositionFacts({ p, trades }: { p: ManagePmccPosition; trades: ManageTrade[] }) {
  const asked = askFor(p, trades);
  return (
    <DetailCard title="position" aside={<StatusChip status={status(p)} />}>
      <Kv
        rows={[
          ["recognised", kindOf(p).recognised],
          ["because", p.recognizedBy ?? "—"],
          [
            "intent",
            asked ? <PmccIntentChoice key="intent" found={asked} words={intentSet(p)} fallback={intentWords(p)} /> : intentWords(p),
          ],
          ["underlying", px(p.spot)],
          ["long bought", p.long.opened ?? "before the history"],
          ["chain", chainWords(p)],
          ["trades", p.tradeIds.length ? p.tradeIds.join(", ") : "none"],
        ]}
      />
    </DetailCard>
  );
}

/** The long's roll chip and row. manage raises its long-roll rule only on a recognised PMCC, so on any
 * other candidate the thresholds the long crossed are shown as information, never as a warning. */
export function rollWords(p: ManagePmccPosition): { chip: string; chipClass: string; row: string } {
  const why = p.long.roll.join("; ");
  if (p.recognized !== true) {
    const not = p.recognition === "unknown" ? "not yet a PMCC" : "not a PMCC";
    return { chip: "no roll rule", chipClass: "chip muted", row: `not raised, ${not}${why ? ` (${why})` : ""}` };
  }
  return why
    ? { chip: "roll the long", chipClass: "chip chip-warn", row: why }
    : { chip: "no roll due", chipClass: "chip", row: "none due" };
}

/** The long's delta at entry with where it came from: recorded after the fill (with the gap and the
 * band the underlying's move over it puts on the delta), or solved from the entry day's close. */
export function entryWords(p: ManagePmccPosition): string {
  const l = p.long;
  if (l.deltaAtEntry === null) return `delta at entry unknown${l.deltaAtEntryWhy ? ` (${l.deltaAtEntryWhy})` : ""}`;
  // The fill the delta rests on: the lowest, as manage takes it.
  const f = l.entryFills.find((x) => x.delta === l.deltaAtEntry);
  if (f?.basis === "recorded") {
    const gap = f.gapSeconds === null ? "" : ` ${Math.round(f.gapSeconds)} s after the fill`;
    const band = f.deltaLow === null || f.deltaHigh === null ? "" : `, ${delta(f.deltaLow)}-${delta(f.deltaHigh)} at the likely move`;
    return `${delta(l.deltaAtEntry)} (recorded${gap}${band})`;
  }
  if (f?.basis === "close") return `${delta(l.deltaAtEntry)} (from the ${f.date ?? "entry day"} close)`;
  return delta(l.deltaAtEntry);
}

function LongCard({ p }: { p: ManagePmccPosition }) {
  const l = p.long;
  const roll = rollWords(p);
  return (
    <DetailCard title="the long" aside={<span className={roll.chipClass}>{roll.chip}</span>}>
      <Kv
        rows={[
          ["leg", `${l.quantity ?? "?"} ${l.leg}`],
          ["delta at entry", entryWords(p)],
          ["delta today", l.delta === null ? "unknown" : delta(l.delta)],
          ["mid", share(l.mid)],
          ["intrinsic", share(l.intrinsic)],
          ["extrinsic", `${share(l.extrinsic)} (${fmtFrac(l.extrinsicShare, 0)} of its price)`],
          ["days left", l.dte === null ? "—" : String(l.dte)],
          ["roll", roll.row],
        ]}
      />
      {l.rollDeltaUnknown ? <p className="md-note">today's delta is unknown, so the delta floor was not checked</p> : null}
    </DetailCard>
  );
}

/** The width check's caveat for a possible two-order roll of the long: the chain's cost may leave the
 * old long out, so the check may pass a short whose assignment would lock in a loss. Says how to
 * confirm it (`trades.<this long>.continues`). Null when manage saw none. */
export function twoOrderRollWords(p: ManagePmccPosition): string | null {
  const r = p.possibleRoll;
  if (!r) return null;
  const key = p.intentKey ?? "this long";
  return (
    `possibly rolled in two orders: the ${r.leg} was sold on ${r.closed} and nothing links it to this long, ` +
    `so its cash is left out of the cost above. If it was a roll, set trades "${key}": ` +
    `{"continues": "${r.symbol}"} in manage's config.`
  );
}

function WidthCard({ p }: { p: ManagePmccPosition }) {
  const w = p.width;
  const openLegs = w.basis === "open_legs";
  return (
    <DetailCard title="width check" aside={<WidthChip passes={w.passes} thin={w.thin} />}>
      <Kv
        rows={[
          ["strike width", share(w.width)],
          ["long's net cost after premiums", `${fmtMoney(w.netCost)} (${share(w.netCostPerShare)})`],
          ...(w.costShare === null
            ? []
            : ([
                [
                  "cost as a share of the width",
                  `${fmtFrac(w.costShare, 0)}${w.warnShare === null ? "" : ` (thin over ${fmtFrac(w.warnShare, 0)})`}`,
                ],
              ] as [string, string][])),
          ["P&L if assigned, gross", <Money key="g" v={w.pnlIfAssigned} />],
          [
            "P&L if assigned, net of fees",
            w.pnlIfAssignedNet === null ? openLegs ? "n/r: the orders do not reconcile" : "—" : <Money key="n" v={w.pnlIfAssignedNet} />,
          ],
          ["cost from", openLegs ? "the open legs' prices (earlier shorts not counted)" : (w.basis ?? "—")],
        ]}
      />
      {w.assumes ? <p className="md-note">assumes {w.assumes}</p> : null}
      {twoOrderRollWords(p) ? (
        <p className="md-note">
          <span className="chip chip-warn">check the roll</span> {twoOrderRollWords(p)}
        </p>
      ) : null}
    </DetailCard>
  );
}

function MoneyCard({ p }: { p: ManagePmccPosition }) {
  return (
    <DetailCard title="money">
      <Kv
        rows={[
          ["long bought for", fmtMoney(p.longCost)],
          ["premiums, net", fmtCash(p.premiums)],
          ["net cash", fmtCash(p.netCash)],
          ["fees paid", feesPaid(p.fees)],
        ]}
      />
      <p className="md-note">cash is the broker's, signed: + received. Fees are apart from it.</p>
    </DetailCard>
  );
}

function YieldCard({ p }: { p: ManagePmccPosition }) {
  const y = p.skateYield;
  return (
    <DetailCard title="skate yield" aside={<span className="chip muted">comparison figure</span>}>
      <Kv
        rows={[
          [
            "a year",
            y?.value === null || y?.value === undefined ? "—" : `${(y.value * 100).toFixed(1)}%${y.capped ? " (past the cap)" : ""}`,
          ],
        ]}
      />
      <p className="md-note">{yieldBasis(y?.basis ?? null)}. Never a forecast; none under seven days.</p>
    </DetailCard>
  );
}

/** Manage's statement of what the yield is. An evaluation before 2026-10-21 took the shorts' P&L
 *  gross of their fees and said only "P&L"; "P&L" means net across the suite, so that one is
 *  labelled gross here rather than left reading as net. */
export function yieldBasis(basis: string | null): string {
  if (basis === null) return "the shorts' net P&L over the long's cost, annualised";
  return /net P&L/.test(basis) ? basis : `${basis} (gross: the shorts' fees not subtracted)`;
}

/** Whose quotes the rolls are priced on: this session's roll-out chains first where the snapshot read
 *  them for the name, the income reading for any expiry they lack. */
export function pmccRollQuotes(r: NonNullable<ManagePmccPosition["rolls"]>): string {
  const income = etStamp(r.quotedAt);
  const reading = `the income reading${income ? ` (taken ${income})` : ""}`;
  if (r.chainsTakenAt == null) return reading;
  const chains = etStamp(r.chainsTakenAt);
  return `this session's roll-out chains${chains ? ` (read ${chains})` : ""}, and ${reading} for any expiry they lack`;
}

function RollLine({ r }: { r: ManagePmccRoll }) {
  const verdict = r.check?.verdict ?? null;
  return (
    <li>
      <span className="md-rule-head">
        {r.expiration ?? "?"} {r.open?.strike ?? "?"}C at {delta(r.delta)} delta{" "}
        <span className="md-price">{r.net === null ? "—" : `${fmtPrice(r.net)} a share`}</span>{" "}
        {verdict ? (
          <span className={VERDICT_CHIP[verdict] ?? "chip"}>check-roll {verdict}</span>
        ) : (
          <span className="chip muted">unchecked{r.checkError ? `: ${r.checkError}` : ""}</span>
        )}
      </span>
      <span className="md-sub">{r.legs.join(" · ")}</span>
      {r.check && (
        <span className="md-sub">
          credit {fmtCash(r.check.credit)} · max loss {fmtMoney(r.check.maxLossBefore)} → {fmtMoney(r.check.maxLossAfter)}
          {r.check.problems.length ? ` · problems: ${r.check.problems.join("; ")}` : ""}
          {r.check.notes.length ? ` · ${r.check.notes.join("; ")}` : ""}
        </span>
      )}
    </li>
  );
}

function PmccRules({ p, trades }: { p: ManagePmccPosition; trades: ManageTrade[] }) {
  if (p.recognized === false) {
    return (
      <DetailCard title="PMCC rules">
        <p className="md-note">not recognised as a PMCC: its diagonal rules stand, and no PMCC rule judges it</p>
      </DetailCard>
    );
  }
  if (p.reconciled === false) {
    return (
      <DetailCard title="PMCC rules">
        <p className="md-note">no PMCC rule judged: the orders do not reconcile, so check it by hand</p>
      </DetailCard>
    );
  }
  const mine = trades.filter((t) => p.tradeIds.includes(t.tradeId));
  const fired = mine.flatMap((t) => t.fired.filter((f) => f.rule.startsWith("pmcc.")).map((f) => ({ t, f })));
  const errors = mine.map((t) => t.pmcc?.error).filter((e): e is string => !!e);
  return (
    <DetailCard title="PMCC rules" aside={<span className="muted">{fired.length} fired</span>}>
      {fired.length === 0 ? (
        <p className="md-note">
          {mine.length ? `none fired on ${mine.map((t) => t.tradeId).join(", ")}` : "no evaluated trade holds its legs"}
        </p>
      ) : (
        <ul className="md-rules">
          {fired.map(({ t, f }, i) => (
            <li key={i}>
              <span className="md-rule-head">
                <ActionChip action={f.action} /> <code>{f.rule}</code> <EvidenceTag evidence={f.evidence} confidence={f.confidence} />
                <span className="muted"> · {t.tradeId}</span>
              </span>
              <span className="md-sub">{f.reason}</span>
            </li>
          ))}
        </ul>
      )}
      {errors.map((e) => (
        <p key={e} className="pnl-neg">
          {e}
        </p>
      ))}
    </DetailCard>
  );
}

/** The short's earnings line. A report manage calls already out (the broker still lists the last
 *  one) is said as such, never as falling after the expiry; an evaluation from before manage said
 *  so carries no `past` and reads as it did. */
export function earningsWords(e: ManagePmccPosition["short"]["earnings"]): string {
  if (e.past === true) return `${e.date ?? "?"}: already reported; the next date is not known yet`;
  if (e.inside === null) return e.why ?? "—";
  return `${e.date ?? "?"}: ${e.inside ? "inside its life" : "after it expires"}`;
}

/** Today's check on the short, in the wheel's columns where they mean the same, then the PMCC's own. */
function ShortCheck({ p }: { p: ManagePmccPosition }) {
  const s = p.short;
  const earnings = earningsWords(s.earnings);
  // No intrinsic column (2026-10-21): it is the mid less the extrinsic. The band, the strike against
  // it and N(d2) explain a roll; they are the detail view's.
  const cols = useColumns<Column<null>>([
    {
      key: "short",
      label: "short",
      td: () => (
        <td>
          {s.quantity ?? "?"} {s.leg}
        </td>
      ),
    },
    { key: "dte", label: "dte", td: () => <td>{s.dte ?? "—"}</td> },
    { key: "spot", label: "underlying", td: () => <td>{px(p.spot)}</td> },
    { key: "mid", label: "mid (a share)", td: () => <td>{px(s.mid)}</td> },
    {
      key: "tested",
      label: "tested",
      td: () => (
        <td>
          <TestedChip tested={s.tested} />
        </td>
      ),
    },
    { key: "extrinsic", label: "extrinsic (a share)", td: () => <td>{px(s.extrinsic)}</td> },
    { key: "band", label: "skate band", detailOnly: true, td: () => <td style={{ whiteSpace: "normal" }}>{bandText(s)}</td> },
    { key: "beyond", label: "strike vs band", detailOnly: true, td: () => <td>{beyondText(s)}</td> },
    {
      key: "assignment",
      label: "assignment",
      td: () => (
        <td style={{ whiteSpace: "normal" }}>
          <ExposureChip exposed={s.assignment.exposed} />
          {s.assignment.why ? <span className="muted"> {s.assignment.why}</span> : null}
        </td>
      ),
    },
    { key: "nd2", label: "N(d2)", detailOnly: true, td: () => <td>{fmtFrac(s.probItm, 0)}</td> },
    { key: "earnings", label: "earnings", td: () => <td style={{ whiteSpace: "normal" }}>{earnings}</td> },
  ]);
  return (
    <>
      <p className="md-subhead">today's check</p>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <HeadRow cols={cols} />
          </thead>
          <tbody>
            <tr>
              <Cells cols={cols} row={null} />
            </tr>
          </tbody>
        </table>
      </div>
    </>
  );
}

function ShortsSold({ p }: { p: ManagePmccPosition }) {
  if (p.shorts.length === 0) return null;
  return (
    <>
      <p className="md-subhead">every short sold against the long</p>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>short</th>
              <th>sold</th>
              <th>sold at (a share)</th>
              <th>cash</th>
              <th>fees</th>
              <th>ended</th>
            </tr>
          </thead>
          <tbody>
            {p.shorts.map((s) => (
              <tr key={s.symbol}>
                <td>{s.leg}</td>
                <td>{s.sold ?? "—"}</td>
                <td>{px(s.soldPrice)}</td>
                <td>{fmtCash(s.cash)}</td>
                <td>{feesPaid(s.fees)}</td>
                <td>{s.status ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

/* ------------------------------------------------------------------ the roll candidates */

/** The candidates as manage priced them: where each rolls to, its net, the new short's delta and
 *  check-roll's verdict, then each order with what check-roll says of it. */
export function PmccRolls({ p }: { p: ManagePmccPosition }) {
  const r = p.rolls;
  if (!r)
    return (
      <p className="muted">
        no roll priced: it is priced only for a recognised, reconciled PMCC whose width fails or whose short is exposed
      </p>
    );
  return (
    <>
      <p className="md-subhead">
        rolls for the {p.short.leg}
        <span className="muted"> · priced on {pmccRollQuotes(r)}</span>
      </p>
      {r.candidates.length === 0 ? (
        <p className="md-note">no roll priced: {r.why ?? "nothing quoted"}</p>
      ) : (
        <>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>roll to</th>
                  <th>net (a share)</th>
                  <th>new short Δ</th>
                  <th>check-roll</th>
                </tr>
              </thead>
              <tbody>
                {r.candidates.map((c, i) => (
                  <tr key={i}>
                    <td>
                      {c.expiration ?? "?"} {c.open?.strike ?? "?"}C
                    </td>
                    <td className={c.net === null ? "" : c.net >= 0 ? "pnl-pos" : "pnl-neg"}>{fmtPrice(c.net)}</td>
                    <td>{delta(c.delta)}</td>
                    <td>
                      {c.check?.verdict ? (
                        <span className={VERDICT_CHIP[c.check.verdict] ?? "chip"}>{c.check.verdict}</span>
                      ) : (
                        <span className="chip muted">unchecked{c.checkError ? `: ${c.checkError}` : ""}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="md-rules">
            {r.candidates.map((c, i) => (
              <RollLine key={i} r={c} />
            ))}
          </ul>
        </>
      )}
    </>
  );
}

/* ------------------------------------------------------------------ what needs action */

const QUIET = new Set(["HOLD", "SETTLES", "LADDER"]);

/** The PMCC rules that fired on the trades holding this PMCC's legs and ask for something, in the
 *  ruleset's fixed order (assignment, width, the long's roll), never by a grade. Manage's own:
 *  nothing here decides that a PMCC needs action. */
export function pmccActions(p: ManagePmccPosition, trades: ManageTrade[]): Array<{ t: ManageTrade; f: ManageFired }> {
  if (p.recognized === false || p.reconciled === false) return [];
  const mine = trades.filter((t) => p.tradeIds.includes(t.tradeId));
  return mine
    .flatMap((t) => t.fired.filter((f) => f.rule.startsWith("pmcc.") && !QUIET.has(f.action)).map((f) => ({ t, f })))
    .sort((a, b) => pmccRank(a.f.rule) - pmccRank(b.f.rule));
}

/** manage's rules.RULE_ORDER for the PMCC rules. */
const PMCC_ORDER = ["pmcc.assignment", "pmcc.width", "pmcc.roll_long"];
function pmccRank(rule: string): number {
  const i = PMCC_ORDER.indexOf(rule);
  return i < 0 ? PMCC_ORDER.length : i;
}

/** The roll to draw as the proposal: the first candidate check-roll passes, else the first priced. */
export function proposedRoll(p: ManagePmccPosition): ManagePmccRoll | null {
  const cs = p.rolls?.candidates ?? [];
  return cs.find((c) => c.check?.verdict === "ok" && c.legs.length > 0) ?? cs.find((c) => c.legs.length > 0) ?? null;
}

/** A leg line in its parts: "STO 1 2026-12-18 48C @ 0.80 (quoted 0.75/0.85)". A line in any other shape
 *  is kept whole, with no price. */
export function splitLeg(text: string): { leg: string; price: string | null; quote: string | null } {
  const m = /^(.*?)\s*@\s*([\d.]+)\s*(?:\(quoted ([^)]*)\))?\s*$/.exec(text);
  if (!m) return { leg: text, price: null, quote: null };
  return { leg: m[1]!, price: m[2]!, quote: m[3] ? m[3].replace("/", " / ") : null };
}

/** The proposed roll as an order: its net price, each leg at manage's price, and what check-roll says of
 *  it. Advice only: nothing here sends an order. */
export function ProposedRoll({ p, roll }: { p: ManagePmccPosition; roll: ManagePmccRoll }) {
  const c = roll.check;
  const verdict = c?.verdict ?? null;
  const said = verdict === null ? "unchecked" : `check-roll ${verdict}`;
  const why = c ? c.problems : roll.checkError ? [roll.checkError] : [];
  return (
    <section className="pm-roll" aria-label="the proposed roll">
      <header>
        <h3>Proposed roll</h3>
        {why.length > 0 ? (
          <WarnChip tone={verdict === "ok" ? "ok" : verdict === null ? "plain" : "warn"} label={said} title={said}>
            {why.map((x) => (
              <p key={x}>{x}</p>
            ))}
          </WarnChip>
        ) : (
          <span className={verdict === "ok" ? "chip chip-ok" : ((verdict && VERDICT_CHIP[verdict]) ?? "chip muted")}>{said}</span>
        )}
      </header>
      <Lead value={fmtPrice(roll.net)} unit="a share">
        Out to {roll.expiration ?? "?"}, from the {strike(p.short.strike)} strike to the {strike(roll.open?.strike ?? null)}
      </Lead>
      <ul className="pm-legs">
        {chainLegs(roll.legs).map((l, i) => {
          const { leg, price, quote } = splitLeg(l.text);
          return (
            <li key={i}>
              {l.action ? <span className={`pos-leg-act ${l.buy ? "is-buy" : "is-sell"}`}>{l.action}</span> : null}
              <span className="pm-leg">
                {leg}
                {quote ? <small>quoted {quote}</small> : null}
              </span>
              {price === null ? null : <span className="pm-leg-price">{price}</span>}
            </li>
          );
        })}
      </ul>
      <Sums
        rows={[
          c ? { label: c.credit !== null && c.credit < 0 ? "debit" : "credit", value: <Signed v={c.credit} /> } : null,
          { label: "new short's delta", value: delta(roll.delta) },
          c ? { label: "max loss before", value: fmtMoney(c.maxLossBefore) } : null,
          c ? { label: "max loss after", value: fmtMoney(c.maxLossAfter) } : null,
        ]}
      />
    </section>
  );
}

/* ------------------------------------------------------------------ the parent card */

/** The tabs of a PMCC's lightbox. */
export type PmccTab = "shorts" | "rolls" | "long" | "rules" | "recognised";

export function pmccTabs(p: ManagePmccPosition): Array<{ id: PmccTab; label: string }> {
  return [
    { id: "shorts", label: "shorts sold" },
    ...(p.rolls ? [{ id: "rolls" as const, label: "roll candidates" }] : []),
    { id: "long", label: "long & width" },
    { id: "rules", label: "rules" },
    { id: "recognised", label: "recognised as" },
  ];
}

/** What a PMCC's lightbox shows under a tab. Every figure is manage's. */
export function PmccBody({ p, trades, tab }: { p: ManagePmccPosition; trades: ManageTrade[]; tab: PmccTab }) {
  if (tab === "rolls") return <PmccRolls p={p} />;
  if (tab === "long") {
    return (
      <div className="md-cards">
        <LongCard p={p} />
        <WidthCard p={p} />
        <MoneyCard p={p} />
        <YieldCard p={p} />
      </div>
    );
  }
  if (tab === "rules") {
    return (
      <div className="md-cards">
        <PmccRules p={p} trades={trades} />
      </div>
    );
  }
  if (tab === "recognised") {
    return (
      <div className="md-cards">
        <PositionFacts p={p} trades={trades} />
      </div>
    );
  }
  return (
    <>
      <ShortCheck p={p} />
      <ShortsSold p={p} />
    </>
  );
}

/** A PMCC's id in the URL (`?pm=`). */
export function pmccKey(p: ManagePmccPosition): string {
  return `${p.underlying}-${p.long.symbol}`;
}

/** A PMCC's lightbox on one tab, as `?pm=` carries it: its key alone on the first tab, else `<key>:rolls`. */
export function pmccBoxId(p: ManagePmccPosition, tab: PmccTab): string {
  return tab === "shorts" ? pmccKey(p) : `${pmccKey(p)}:${tab}`;
}

function pmccHelp(p: ManagePmccPosition, floor: number | null): CardHelpContent {
  const twoOrder = twoOrderRollWords(p);
  return {
    title: "Reading a PMCC",
    body: (
      <>
        {twoOrder ? (
          <HelpWarn title="Possibly a two-order roll">
            <p>{twoOrder}</p>
          </HelpWarn>
        ) : null}
        <HelpSection title="Net">
          <p>
            What the position has made so far, after fees: every order linked to it, shorts already closed included, with both legs at their
            marks. A trade on the positions tab counts its own orders only, so its net can differ.
          </p>
        </HelpSection>
        <HelpSection title="Called away">
          <p>What an assignment at the short strike would leave, net of fees, whatever the net is today.</p>
        </HelpSection>
        <HelpSection title="The line">
          <p>
            The width check: the long's net cost after premiums, as a share of the width between the strikes. Past the ruleset's thin line a
            deep move through the short leaves little to make. The marker is amber when manage flags the check as thin or failed.
          </p>
        </HelpSection>
        <HelpSection title="The long's delta">
          <p>
            Today against entry; a deep long keeps its delta, a fading one needs a roll
            {floor === null ? "." : ` (the ruleset's floor is ${delta(floor)}).`}
          </p>
        </HelpSection>
        <HelpSection title="A roll">
          <p>
            Proposed from today's quotes and sent only for a net credit; check-roll prices it again before you send. Nothing here places an
            order.
          </p>
        </HelpSection>
        <GuideLink to="/help/income-trades#step-6-the-pmcc-step" />
      </>
    ),
  };
}

/** What a PMCC needs, as a chip: the action and the rule in a word or two, the full reason, the
 *  evidence grade and any other rule that fired in its hover card. Advice only. */
function PmccActionChip({ acts }: { acts: ReturnType<typeof pmccActions> }) {
  const top = acts[0]!.f;
  const rule = top.rule.replace(/^pmcc\./, "").replace(/_/g, " ");
  const ev = evidenceText(top.evidence, top.confidence);
  return (
    <WarnChip label={`${ACTION_LABEL[top.action] ?? top.action}, ${rule}`} title={top.rule}>
      <p>{top.reason}</p>
      {acts.length > 1 ? (
        <p>
          also:{" "}
          {acts
            .slice(1)
            .map((x) => x.f.rule)
            .join(", ")}
        </p>
      ) : null}
      {ev ? (
        <span className="warn-card-note">
          {ev}
          {top.evidence && EVIDENCE_WORDS[top.evidence] ? ` · ${EVIDENCE_WORDS[top.evidence]}` : ""}
        </span>
      ) : null}
    </WarnChip>
  );
}

/** What the PMCC has made, net: every linked order's cash and fees, and both legs at their marks. The same
 *  orders the called-away figure rests on, so a short sold and closed earlier counts in both. A trade's own
 *  net would miss it: a short sold after the last one ended starts its own chain. Null where the orders do
 *  not reconcile or a figure is missing. */
export function pmccNet(p: ManagePmccPosition): number | null {
  const { mid: long, quantity } = p.long;
  const short = p.short.mid;
  if (p.reconciled !== true || p.netCash === null || p.fees === null || long === null || short === null || quantity === null) return null;
  return p.netCash + p.fees + (long - short) * 100 * Math.abs(quantity);
}

/** What an assignment at the short strike would leave, in manage's figure. */
export function assignedWords(p: ManagePmccPosition): string {
  const v = p.width.pnlIfAssignedNet;
  const at = `Called away at ${strike(p.short.strike)}`;
  return v === null ? `${at}, what it would lock in is not known` : `${at}, it would lock in ${fmtCash(v)} net`;
}

function costWords(p: ManagePmccPosition): string {
  return p.width.costShare === null ? "no cost to judge" : `cost ${fmtFrac(p.width.costShare, 0)} of the width`;
}

/** The long's net cost on a line from nothing to the whole width, green up to the ruleset's thin mark.
 *  Amber is manage's verdict (failed or thin), never worked out from where the marker sits. */
export function WidthLine({ p }: { p: ManagePmccPosition }) {
  const w = p.width;
  if (w.costShare === null) return null;
  const cost = Math.max(0, w.costShare);
  const past = cost > 1;
  const max = past ? cost * 1.18 : 1;
  const pc = (v: number) => `${((v / max) * 100).toFixed(2)}%`;
  const verdict = w.passes === null ? "not judged" : !w.passes ? "fails" : w.thin ? "passes, thin" : "passes";
  const said = `width check ${verdict}: ${costWords(p)}${w.warnShare === null ? "" : `, thin over ${fmtFrac(w.warnShare, 0)}`}`;
  return (
    <div className="pa-line pm-line" role="img" aria-label={said} title={said}>
      <span className="pa-line-zone" style={{ left: 0, width: pc(w.warnShare ?? 1) }} />
      <span className="pa-tick is-start">0</span>
      {/* A cost of several widths pushes the mark up against the 0, where its words do not fit. */}
      {w.warnShare === null || w.warnShare / max < 0.35 ? null : (
        <span className={past ? "pa-tick is-low" : "pa-tick"} style={{ left: pc(w.warnShare) }}>
          thin at {fmtFrac(w.warnShare, 0)}
        </span>
      )}
      {past ? (
        <span className="pa-tick is-high" style={{ left: pc(1) }}>
          100%
        </span>
      ) : null}
      <span className={w.passes === false || w.thin ? "pa-line-mark is-out" : "pa-line-mark"} style={{ left: pc(cost) }} />
    </div>
  );
}

const days = (n: number | null) => (n === null ? "—" : `${n} day${n === 1 ? "" : "s"}`);
const sized = (leg: string, quantity: number | null) => (Math.abs(quantity ?? 1) === 1 ? leg : `${leg} ×${Math.abs(quantity!)}`);

/** The chips at a PMCC's top right: the short tested, what the PMCC needs or its width's verdict, then
 *  what manage decided it is, or the action on a recognized one. */
function PmccChips({ p, trades, acts }: { p: ManagePmccPosition; trades: ManageTrade[]; acts: ReturnType<typeof pmccActions> }) {
  const mine = trades.filter((t) => p.tradeIds.includes(t.tradeId));
  const held = mine.find((t) => !QUIET.has(t.action)) ?? mine[0] ?? null;
  const k = kindOf(p);
  const w = p.width;
  return (
    <>
      {p.short.tested === false ? null : <TestedChip tested={p.short.tested} />}
      {acts.length > 0 ? (
        <PmccActionChip acts={acts} />
      ) : (
        <>
          {w.passes === false ? (
            <span className="chip chip-warn">width fails</span>
          ) : w.thin ? (
            <span className="chip chip-warn">thin</span>
          ) : null}
          {p.reconciled === false ? (
            <StatusChip status="unreconciled" />
          ) : p.recognized === true && held ? (
            <ActionChip action={held.action} />
          ) : (
            <span className={k.chipClass}>{p.recognition === "unknown" ? "not decided yet" : k.kind}</span>
          )}
        </>
      )}
    </>
  );
}

/**
 * A PMCC as a card: its net, what being called away would lock in, the width check as a line, and the
 * two legs. One that needs action carries it as an amber chip (the rule, why and its evidence in the
 * chip's hover card) and the proposed roll beside its figures. The shorts sold, the roll candidates,
 * the long and width, the rules and the recognition open from the foot.
 */
export function PmccCard({ p, trades, floor = null }: { p: ManagePmccPosition; trades: ManageTrade[]; floor?: number | null }) {
  const acts = useContext(VerdictsHeld) === null ? pmccActions(p, trades) : [];
  const roll = acts.length > 0 ? proposedRoll(p) : null;
  const net = pmccNet(p);
  const { long, short } = p;
  const candidates = p.rolls?.candidates.length ?? 0;
  const entry = long.deltaAtEntry === null ? "entry not known" : `was ${delta(long.deltaAtEntry)} at entry`;
  const figures = (
    <>
      <Lead value={<Signed v={net} />} unit={net === null ? "net unknown" : "net"}>
        {assignedWords(p)}
      </Lead>
      <WidthLine p={p} />
      <Sums
        rows={[
          { label: "width check", value: costWords(p) },
          { label: "short option", value: sized(short.leg, short.quantity) },
          short.dte === 0 ? { label: "expires", value: "today" } : { label: "expires in", value: days(short.dte) },
          { label: "time value left", value: share(short.extrinsic) },
          { label: "long option", value: sized(long.leg, long.quantity) },
          { label: "long expires in", value: days(long.dte) },
          { label: "long's delta", value: `${delta(long.delta)}, ${entry}` },
        ]}
      />
    </>
  );
  return (
    <Card
      title={p.underlying}
      collapseKey={`pmcc-${pmccKey(p)}`}
      className={`pf-cq pm-card ${acts.length > 0 ? "wh-wide" : "wh-cycle"}`}
      help={pmccHelp(p, floor)}
      flag={twoOrderRollWords(p) ? "two-order roll" : undefined}
      warnings={<PmccChips p={p} trades={trades} acts={acts} />}
    >
      {p.reconciled === false && (
        <div className="pnl-neg wh-problems">
          <p>does not reconcile: its money is shown as far as the rows go, not a basis to trade on</p>
          <ul>
            {p.problems.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        </div>
      )}
      {roll ? (
        <div className="pm-act">
          <div>{figures}</div>
          <ProposedRoll p={p} roll={roll} />
        </div>
      ) : (
        figures
      )}
      <BoxButtons>
        {acts.length > 0 && candidates > 0 ? (
          <BoxButton id={pmccBoxId(p, "rolls")}>
            Roll candidates <span className="pf-more-k">{candidates}</span>
          </BoxButton>
        ) : null}
        <BoxButton id={pmccBoxId(p, "shorts")}>Shorts sold</BoxButton>
        <BoxButton id={pmccBoxId(p, "long")}>Long and width</BoxButton>
        <BoxButton id={pmccBoxId(p, "rules")}>Rules</BoxButton>
        {acts.length > 0 || p.recognized !== true ? <BoxButton id={pmccBoxId(p, "recognised")}>Recognition</BoxButton> : null}
      </BoxButtons>
    </Card>
  );
}

/* ------------------------------------------------------------------ the lightbox */

function PmccDialog({
  ps,
  trades,
  index,
  tab,
  onTab,
  onStep,
  onClose,
}: {
  ps: ManagePmccPosition[];
  trades: ManageTrade[];
  index: number;
  tab: PmccTab;
  onTab: (tab: PmccTab) => void;
  onStep: (to: number) => void;
  onClose: () => void;
}) {
  const p = ps[index]!;
  const tabs = pmccTabs(p);
  const k = kindOf(p);
  return (
    <CardLightbox count={ps.length} index={index} onStep={onStep} onClose={onClose} wide>
      {(nav) => (
        <LightboxFrame
          kicker="pmcc ›"
          title={`${p.underlying} · ${p.long.leg} / ${p.short.leg}`}
          chips={<span className={k.chipClass}>{k.kind}</span>}
          tabs={tabs}
          tab={tab}
          onTab={onTab}
          position={nav.position}
          onPrev={nav.prev}
          onNext={nav.next}
          onClose={onClose}
        >
          <div className="pf-box-body">
            <PmccBody p={p} trades={trades} tab={tab} />
          </div>
        </LightboxFrame>
      )}
    </CardLightbox>
  );
}

/** The provider and the open lightbox around one account's PMCC cards (the portfolio tab's context,
 *  so the buttons are the same buttons). */
function PmccBoxes({ a, children }: { a: ManageAccount; children: ReactNode }) {
  const lb = useOpenParam("pm");
  // Only what the tab lists steps in the lightbox: the time spreads open on the positions board.
  const ps = splitPmccs(a.pmcc?.positions ?? []).pmccs;
  const ids = new Set(ps.flatMap((p) => pmccTabs(p).map((t) => pmccBoxId(p, t.id))));
  const [key, named] = (lb.open ?? "").split(":");
  const index = ps.findIndex((p) => pmccKey(p) === key);
  const p = ps[index];
  return (
    <PortfolioBoxContext.Provider value={{ open: lb.show, has: (id) => ids.has(id) }}>
      {children}
      {p ? (
        <PmccDialog
          ps={ps}
          trades={a.trades}
          index={index}
          tab={pmccTabs(p).find((t) => t.id === named)?.id ?? "shorts"}
          onTab={(t) => lb.step(pmccBoxId(p, t))}
          onStep={(to) => lb.step(ps[to] ? pmccKey(ps[to]!) : "")}
          onClose={lb.close}
        />
      ) : null}
    </PortfolioBoxContext.Provider>
  );
}

/** The ruleset's delta floor for a PMCC's long (`pmcc.roll_long.min_delta`), where the evaluation embeds one. */
export function longDeltaFloor(rules: Record<string, unknown> | null | undefined): number | null {
  const pmcc = rules?.["pmcc"];
  const roll = pmcc && typeof pmcc === "object" ? (pmcc as Record<string, unknown>)["roll_long"] : null;
  const v = roll && typeof roll === "object" ? (roll as Record<string, unknown>)["min_delta"] : null;
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

/** The page's frame for one account, headed by the account's name where the page shows several. */
function PmccFrame({ a, named, children }: { a: ManageAccount; named: boolean; children: ReactNode }) {
  return (
    <div className="pf-layout pf-plain pa-layout">
      {named ? <h2 className="wh-account">{accountTitle(a)}</h2> : null}
      {children}
    </div>
  );
}

/** Whether an account has anything of its own to say here. Where the page shows several, one with no PMCC,
 *  nothing asked and no failed reading is left out, so the same explanation is not repeated. */
export function pmccHasContent(a: ManageAccount): boolean {
  const v = a.pmcc;
  if (v === null || v.error !== null) return true;
  return splitPmccs(v.positions).pmccs.length > 0 || diagonalsAsked(a).length > 0;
}

/** One account's PMCCs: what needs a look first, then each PMCC as a card, or a plain statement of why
 *  there is none. */
export function PmccCards({
  a: evaluated,
  rules = null,
  named = false,
}: {
  a: ManageAccount;
  rules?: Record<string, unknown> | null;
  named?: boolean;
}) {
  // The spot and both legs' mids on live quotes where they are fresh (liveLegs.ts); the evaluation's otherwise.
  const a = livePmccs(evaluated, useLiveMarks()?.payload ?? null);
  // An answer manage has since read is dropped, so it cannot come back if the question reopens.
  useEffect(() => pruneIntentAnswers(a.trades), [a.trades]);
  const v = a.pmcc;
  const pmccs = splitPmccs(v?.positions ?? []).pmccs;
  if (v !== null && pmccs.length > 0) {
    return (
      <PmccAccount.Provider value={a.account}>
        <PmccBoxes a={a}>
          <PmccLayout a={a} v={v} pmccs={pmccs} floor={longDeltaFloor(rules)} named={named} />
        </PmccBoxes>
      </PmccAccount.Provider>
    );
  }
  return (
    <PmccFrame a={a} named={named}>
      {diagonalsAsked(a).length > 0 ? (
        <Section tag={null} concept="risk" question="What needs a look?">
          <DiagonalIntentLook a={a} />
        </Section>
      ) : null}
      <Section tag={null} concept="dir" question="Is each PMCC healthy?">
        <Card
          title={v === null ? "No PMCC reading" : "No PMCC"}
          collapseKey="pmcc-none"
          className="wh-wide"
          warnings={v === null ? null : pmccWarnings(v)}
        >
          <p className="muted pm-none">
            {v === null ? "This evaluation was written before the PMCC view, so it has none for the account." : noPmccText(v.recognize)}
          </p>
          {v?.error ? <p className="muted pm-none">No PMCC view for this account: {v.error}</p> : null}
        </Card>
      </Section>
    </PmccFrame>
  );
}

/** What the view could not read, as chips. */
function pmccWarnings(v: ManagePmcc): ReactNode {
  if (!v.underlyingHistoryError && !v.bandsMissing) return null;
  return (
    <>
      {v.underlyingHistoryError ? (
        <WarnChip label="no entry deltas" title="Deltas at entry not solved">
          <p>deltas at entry: {v.underlyingHistoryError}</p>
        </WarnChip>
      ) : null}
      {v.bandsMissing ? (
        <WarnChip label="no skate bands" title="Skate bands not read">
          <p>skate bands: {v.bandsMissing}</p>
        </WarnChip>
      ) : null}
    </>
  );
}

/**
 * The tab holds PMCCs and the candidates manage has not decided yet (2026-11-10). A call time spread
 * manage decided is not a PMCC (a calendar, or a diagonal whose long was bought too shallow) is judged
 * by the time-spread rules, so it lives on the positions board; the tab names it in one line.
 */
export function splitPmccs(positions: ManagePmccPosition[]): { pmccs: ManagePmccPosition[]; spreads: ManagePmccPosition[] } {
  return {
    pmccs: positions.filter((p) => p.recognition !== "diagonal"),
    spreads: positions.filter((p) => p.recognition === "diagonal"),
  };
}

/** "calendar" or "diagonal" from manage; an evaluation written before the field says "diagonal". */
export function structureOf(p: ManagePmccPosition): string {
  return p.structure ?? "diagonal";
}

/** The call time spreads that are not PMCCs on the accounts shown. */
export function notPmccSpreads(accounts: ManageAccount[]): { account: string; p: ManagePmccPosition }[] {
  return accounts.flatMap((a) => splitPmccs(a.pmcc?.positions ?? []).spreads.map((p) => ({ account: accountTitle(a), p })));
}

/**
 * The call time spreads that are not PMCCs (2026-12-11), behind the "not PMCCs (n)" chip in the
 * evaluation's head: each named, and a link that opens them on the positions board.
 */
export function notPmccBox(accounts: ManageAccount[]): Box | null {
  const rows = notPmccSpreads(accounts);
  if (rows.length === 0) return null;
  const n = rows.length;
  const many = new Set(rows.map((r) => r.account)).size > 1;
  return {
    id: "notpmcc",
    kicker: "pmcc ›",
    title: `${n} call time spread${n === 1 ? " is" : "s are"} not ${n === 1 ? "a PMCC" : "PMCCs"}`,
    tabs: [{ id: "list", label: "spreads" }],
    body: () => (
      <>
        <p className="muted">Judged as time spreads, not by the PMCC rules.</p>
        <ul className="lk-list">
          {rows.map(({ account, p }) => (
            <li key={`${account}-${pmccKey(p)}`} className="lk-li lk-li-flat">
              <span className="lk-leg">
                {p.underlying} {structureOf(p)}
                {many ? ` · ${account}` : ""}
              </span>
            </li>
          ))}
        </ul>
        <p>
          <Link to="/live/positions?show=spreads">open on positions ›</Link>
        </p>
      </>
    ),
  };
}

/** One PMCC as a row: the figures its card leads with, and the card itself when it opens. */
function pmccRow(p: ManagePmccPosition, trades: ManageTrade[], floor: number | null): CardRow {
  return {
    key: pmccKey(p),
    symbol: p.underlying,
    shape: `${p.long.leg} / ${p.short.leg}`,
    cash: pmccNet(p),
    label: p.width.pnlIfAssignedNet === null ? "if called: not known" : `if called: ${fmtCash(p.width.pnlIfAssignedNet)}`,
    after: `${costWords(p)}, short ${expiryWords(p.short.dte)}`,
    chips: <PmccChips p={p} trades={trades} acts={[]} />,
    card: <PmccCard p={p} trades={trades} floor={floor} />,
  };
}

function PmccLayout({
  a,
  v,
  pmccs,
  floor,
  named,
}: {
  a: ManageAccount;
  v: ManagePmcc;
  pmccs: ManagePmccPosition[];
  floor: number | null;
  named: boolean;
}) {
  const held = useContext(VerdictsHeld);
  const [view, setView] = useViewChoice("pmcc");
  const needs = held === null ? pmccs.filter((p) => pmccActions(p, a.trades).length > 0) : [];
  const rest = pmccs.filter((p) => !needs.includes(p));
  const warnings = pmccWarnings(v);
  const chips = warnings ? <span className="card-warns">{warnings}</span> : null;
  const bandsDay = v.bandsMissing ? null : (a.wheel?.bandsDay ?? null);
  return (
    <PmccFrame a={a} named={named}>
      {needs.length > 0 || diagonalsAsked(a).length > 0 ? (
        <Section tag={null} concept="risk" question="What needs a look?">
          {/* The chips sit over the cards below; with none there, they sit here rather than nowhere. */}
          {rest.length === 0 && chips ? <div className="pos-controls">{chips}</div> : null}
          {needs.map((p) => (
            <PmccCard key={pmccKey(p)} p={p} trades={a.trades} floor={floor} />
          ))}
          <DiagonalIntentLook a={a} />
        </Section>
      ) : null}
      {rest.length > 0 ? (
        <Section tag={null} concept="dir" question="Is each PMCC healthy?">
          <div className="pos-controls">
            {chips}
            {bandsDay ? <span className="card-asof">skate bands from {bandsDay}</span> : null}
            <span className="pos-tools">
              <ViewSwitch view={view} onChange={setView} />
            </span>
          </div>
          {view === "rows" ? (
            <CardRows rows={rest.map((p) => pmccRow(p, a.trades, floor))} />
          ) : (
            rest.map((p) => <PmccCard key={pmccKey(p)} p={p} trades={a.trades} floor={floor} />)
          )}
        </Section>
      ) : null}
    </PmccFrame>
  );
}
