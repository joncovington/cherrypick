/**
 * The exit plan of the trade on the card: where it takes its gain, where it cuts its loss and the last day to
 * hold it. Manage makes it (`exitplan.py`) by the rules it judges the open trade by; this says it in words and
 * works out no price. The exits limit a loss. None has a tested edge, and the box says so.
 */
import type { ExitPlan, ExitPlanPrice, PlanAccount } from "@console/shared";
import { CardHelpButton } from "../../components/CardHelp";
import { EVIDENCE_WORDS, evidenceText } from "../../components/EvidenceTag";
import { fmtGrouped, plural } from "../../lib/format";
import { help, shortDay } from "../Earnings/EarningsParts";
import { Cash } from "../Meic/SummarySlide";

const weekday = (iso: string, style: "short" | "long") =>
  new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { weekday: style, timeZone: "UTC" });
/** "Fri, Jan 29". */
const dated = (iso: string) => `${weekday(iso, "short")}, ${shortDay(iso)}`;

/** "half the", "three quarters of the", "40% of the". */
function part(share: number): string {
  if (share === 0.5) return "half the";
  if (share === 0.25) return "a quarter of the";
  if (share === 0.75) return "three quarters of the";
  return `${Number((share * 100).toFixed(1))}% of the`;
}

function gainWords(g: NonNullable<ExitPlan["takeProfit"]>, kind: string): string | null {
  if (g.share === null) return null;
  if (!g.capped && (kind === "credit" || kind === "debit")) return `${part(g.share)} ${kind}`;
  return g.share === 0.5 ? "half of the most it can make" : `${part(g.share)} most it can make`;
}

function stopWords(s: NonNullable<ExitPlan["stop"]>): string | null {
  if (s.share === null) return null;
  if (s.basis === "credit") return s.share === 1 ? "loses the credit once" : `loses ${s.share} times the credit`;
  if (s.basis === "debit") return `${part(s.share)} debit`;
  return s.share === 0.5 ? "half of the most it can lose" : `${part(s.share)} most it can lose`;
}

/** The rule that sets the last day. `expires` is what ends there: "it expires", "the short call expires". */
function dayWords(t: NonNullable<ExitPlan["timeExit"]>, expires: string): string {
  const after = t.days <= 0 ? "the day you open it" : `${plural(t.days, "day")} after you open it`;
  if (t.rule === "expiry") return `before ${expires}`;
  const rule = t.count === null ? null : t.rule === "days_held" ? `${plural(t.count, "day")} held` : `${plural(t.count, "day")} left`;
  if (rule === null) return after;
  if (t.fallsOn === null) return t.rule === "days_held" ? rule : `${rule}, ${after}`;
  const day = weekday(t.fallsOn, "long");
  return `${rule} falls on a ${day === "Saturday" || day === "Sunday" ? day : "market holiday"}`;
}

const at = (p: ExitPlanPrice) => `${p.side === "buy" ? "buy back" : "sell"} at ${fmtGrouped(p.price)}`;
const graded = (words: string, evidence: string | null) =>
  evidence === null ? words : `${words} ${evidenceText(evidence)!.replace("e", "E")}, ${EVIDENCE_WORDS[evidence] ?? evidence}.`;

/** "exit at 0.78 or 3.12, out by Jan 29", beside the order; null with no plan. */
export function exitNote(plan: ExitPlan | null | undefined, own = false): string | null {
  if (!plan?.takeProfit) return null;
  const stop = own || plan.stop === null ? "" : ` or ${fmtGrouped(plan.stop.price)}`;
  const day = plan.timeExit === null ? "" : `, ${own ? "decide" : "out"} by ${shortDay(plan.timeExit.date)}`;
  return `exit at ${fmtGrouped(plan.takeProfit.price)}${stop}${day}`;
}

/** What the box always says of itself, behind its `?`. */
export const ABOUT: Array<[string, string]> = [
  ["Before you order", "Decide these before you send the order. They limit a loss. No test shows they earn more."],
  ["Afterwards", "Manage judges the open trade by the same plan."],
];

export interface ExitPlanProps {
  plan: ExitPlan | null | undefined;
  account: PlanAccount | null | undefined;
  /** The most one contract can lose, dollars +; null for a trade whose loss the stop alone limits. */
  atRisk: number | null;
  expiry: string;
  expires?: string;
  /** A short put whose seller would take the shares: what they would cost a share, and the cash for 100. */
  own?: { price: number; cash: number } | null;
}

export function ExitPlanBox({ plan, account, atRisk, expiry, expires = "it expires", own = null }: ExitPlanProps) {
  const gain = plan?.takeProfit ?? null;
  const stop = own === null ? (plan?.stop ?? null) : null;
  const out = plan?.timeExit ?? null;
  const risks = plan && plan.stop !== null && atRisk !== null && account ? atRisk / account.netLiq : null;
  const cap = plan?.riskCap ?? null;
  const over = risks !== null && cap !== null && risks > cap;
  const pct = (v: number) => `${(v * 100).toFixed(1)}%`;
  const gainRule = plan && gain ? gainWords(gain, plan.kind) : null;
  const stopRule = stop ? stopWords(stop) : null;
  const words = {
    gain: gain ? graded(`After the fees to open and to close.`, gain.evidence) : "",
    stop: own
      ? "You would take the shares, so there is no price to buy the put back at."
      : stop
        ? graded("After the fees to open and to close. A gap can pass this price.", stop.evidence)
        : "The shares can lose far more than the call pays.",
    out: out
      ? graded("Whichever limit comes first. A weekend or holiday moves it to the next trading day.", out.evidence)
      : "No rule closes it sooner.",
  };
  const label = own ? "Decide by" : "Out by";
  return (
    <section className="pk-exit" aria-label="Exit plan">
      <div className="pk-exit-head">
        <h4>
          Exit plan
          <CardHelpButton
            cardTitle="the exit plan"
            help={help("Exit plan", [
              ...ABOUT,
              ...(plan && gain
                ? ([
                    ["Take the gain", words.gain],
                    ["Cut the loss", words.stop],
                    [label, words.out],
                  ] as Array<[string, string]>)
                : []),
            ])}
          />
        </h4>
        {plan && gain ? (
          <span>
            {own ? (
              <span className="chip" title="What 100 shares cost at the strike.">
                needs ${own.cash.toLocaleString("en-US")} cash
              </span>
            ) : plan.stop !== null && atRisk === null ? (
              <span className="chip chip-warn" title="The stop is a plan, not a limit. A gap can pass it.">
                can lose more
              </span>
            ) : risks !== null ? (
              <span
                className={`chip ${over ? "chip-warn" : "chip-ok"}`}
                title={`Most it can lose${cap === null ? "" : `, against the ${pct(cap)} limit for one trade`}${account?.name ? ` in ${account.name}` : ""}.`}
              >
                risks {pct(risks)} of account
              </span>
            ) : null}
            {plan.earnings ? (
              <span className="chip chip-warn" title="The name reports before the last day. The plan does not change for it.">
                earnings {shortDay(plan.earnings)}
              </span>
            ) : null}
          </span>
        ) : null}
      </div>
      {plan && gain ? (
        <ul>
          <li>
            <span title={words.gain}>Take the gain</span>
            <strong>{at(gain)}</strong>
            <b>
              <Cash v={gain.dollars} />
            </b>
            {gainRule ? <small>{gainRule}</small> : null}
          </li>
          <li>
            <span title={words.stop}>Cut the loss</span>
            <strong>{stop ? at(stop) : "none"}</strong>
            <b>{stop ? <Cash v={stop.dollars} /> : null}</b>
            {own ? (
              <small>you would own 100 at {fmtGrouped(own.price)}</small>
            ) : stop === null ? (
              <small>the shares carry the loss</small>
            ) : stopRule ? (
              <small>{stopRule}</small>
            ) : null}
          </li>
          <li>
            <span title={words.out}>{label}</span>
            <strong>{dated(out?.date ?? expiry)}</strong>
            <b />
            <small>{out === null ? "the day it expires" : own ? "keep it or close it" : dayWords(out, expires)}</small>
          </li>
        </ul>
      ) : (
        <p>
          <strong>No plan saved for this trade</strong>
          Plans are made a few minutes after each day’s list. Older days have none.
        </p>
      )}
    </section>
  );
}
