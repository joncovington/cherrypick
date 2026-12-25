import { Link } from "react-router-dom";
import type { ManageAttentionLeg, ManageIntentCandidate } from "@console/shared";
import { ACCOUNT_PARAM } from "./accountParam";

/**
 * Live → wheel's "no intent yet": manage lists each short put with no intent of its own
 * (`wheel.intentCandidates`). The question itself is asked on the position (Live › positions: under the
 * trade's card, and on its Intent tab, with the verdict under each answer), so this tab only says which puts
 * wait and where to answer: a line of the needs-a-look list each, or a chip on the line the put already has.
 * Each is a link to the trade's Intent tab; a put whose ID is still provisional is answered on its name, in Config.
 * Nothing here stages or saves an intent, and nothing judges a trade.
 */

/** The candidate an attention row belongs to: the same name, expiry and strike, a short put. */
export function candidateFor(cands: ManageIntentCandidate[], leg: ManageAttentionLeg): ManageIntentCandidate | null {
  if (leg.right !== "P" || leg.quantity >= 0 || leg.strike === null) return null;
  return cands.find((c) => c.underlying === leg.underlying && c.expiration === leg.expiration && c.strikes.includes(leg.strike!)) ?? null;
}

/** Where a candidate is answered: its Intent tab once its trade ID is stable (manage keys the answer to the
 *  trade; the account rides along so the trade is found on a multi-account page), else Config, where its
 *  name's intent is set. Null while the name's own intent is for another trade (manage's `note`) and the
 *  trade has no stable ID: an answer on the name would replace that intent, so it waits for the ID. */
export function answerAt(c: ManageIntentCandidate, account: string | null): { to: string; where: string } | null {
  if (c.tradeId !== null && c.key === `trades.${c.tradeId}.intent`) {
    const acct = account === null ? "" : `&${ACCOUNT_PARAM}=${encodeURIComponent(account)}`;
    return { to: `/live/positions?trade=${encodeURIComponent(c.tradeId)}&tab=intent${acct}`, where: "answer on positions" };
  }
  return c.note !== null ? null : { to: "/config/rules", where: "answer on Config" };
}

export const WAITS = "waits for a stable trade ID: the name's intent is for another trade";

/** The chip on a needs-a-look row: "no intent", linking to where it is answered. */
export function IntentChip({ c, account = null }: { c: ManageIntentCandidate; account?: string | null }) {
  const at = answerAt(c, account);
  if (at === null)
    return (
      <span className="int-chip is-static" title={WAITS}>
        no intent · waits for an ID
      </span>
    );
  return (
    <Link to={at.to} className="int-chip" title={at.where}>
      no intent ›
    </Link>
  );
}

/** What tells one candidate from another. */
export function candidateKey(c: ManageIntentCandidate): string {
  return c.legs.join("|") + c.underlying;
}
