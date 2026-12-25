import { Link } from "react-router-dom";
import type { ManageAccount, ManageAttentionIntent } from "@console/shared";
import { Card } from "../../components/DataTable";
import { HelpSection } from "../../components/CardHelp";
import { ACCOUNT_PARAM } from "./accountParam";
import { intentLabel } from "./stripAnswer";

/**
 * Live → pmcc's needs a look: the call diagonals manage still asks whether they are a PMCC
 * (`attention.intent`, one per open question), one row each with its legs, manage's suggestion and why, and
 * a link to the trade's Intent tab on positions (the account rides along, so the trade is found on a
 * multi-account page). The wheel's puts are surfaced on Live → wheel (the needs-a-look list's chip and "no intent yet" lines),
 * which carries their cash and days; this is the diagonals' counterpart. The console works out none of it,
 * and nothing here saves or applies an answer.
 */

/** Where an item is answered: its Intent tab, when it has a trade ID to open. */
export function intentLookLink(item: ManageAttentionIntent, account: string | null): string | null {
  if (item.tradeId === null || item.scope === "name") return null;
  const acct = account === null ? "" : `&${ACCOUNT_PARAM}=${encodeURIComponent(account)}`;
  return `/live/positions?trade=${encodeURIComponent(item.tradeId)}&tab=intent${acct}`;
}

/** The diagonals asked for the account; the list is left out when there are none. */
export const diagonalsAsked = (a: ManageAccount): ManageAttentionIntent[] => (a.attention?.intent ?? []).filter((i) => i.kind === "pmcc");

/** "+1 2028-01-21 40C" without its sign and a count of one: "2028-01-21 40C", "2028-01-21 40C ×2". */
const plain = (leg: string) => leg.replace(/^[+-](\d+) (.*)$/, (_, n: string, rest: string) => (n === "1" ? rest : `${rest} ×${n}`));

/** The list as one card, a line a diagonal; nothing when none is asked. */
export function DiagonalIntentLook({ a }: { a: ManageAccount }) {
  const items = diagonalsAsked(a);
  if (items.length === 0) return null;
  return (
    <Card
      title="Is it a PMCC?"
      collapseKey="asked if they are a PMCC"
      className="wh-wide pf-cq"
      help={{
        title: "Asked if it is a PMCC",
        body: (
          <HelpSection title="Why it is asked">
            <p>
              The legs cannot say whether a call diagonal is a PMCC, so each is asked once. Until it is answered a diagonal is read by the
              delta its long was entered at. Each link opens the trade&apos;s intent tab on Live › positions: manage&apos;s suggestion and
              why, and one tap to save the answer for this trade alone. A suggestion is never applied for you.
            </p>
          </HelpSection>
        ),
      }}
    >
      <table className="wh-look">
        <thead>
          <tr>
            <th scope="col">Position</th>
            <th scope="col">Why</th>
            <th scope="col">What it is</th>
            <th scope="col">
              <span className="visually-hidden">Answer</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((i, n) => {
            const to = intentLookLink(i, a.account);
            const longs = i.legs.filter((l) => l.startsWith("+"));
            const others = longs.length > 0 ? i.legs.filter((l) => !l.startsWith("+")) : [];
            const what = [
              i.shape,
              others.length > 0 ? `short ${others.map(plain).join(", ")}` : null,
              i.suggested !== null ? `looks like: ${intentLabel(i.suggested)}` : "no suggestion",
              ...i.evidence,
              i.note,
            ].filter((x) => x !== null);
            return (
              <tr key={`${i.tradeId ?? i.underlying}-${n}`}>
                <th scope="row">
                  {i.underlying} {(longs.length > 0 ? longs : i.legs).map(plain).join(", ")}
                </th>
                <td className="wh-look-why">no intent yet</td>
                <td className="wh-look-near">
                  <small>{what.join(", ")}</small>
                </td>
                <td className="wh-look-chip">
                  {to !== null ? (
                    <Link to={to} className="pf-more" aria-label={`${i.underlying}: answer on positions`}>
                      Answer <span aria-hidden="true">›</span>
                    </Link>
                  ) : (
                    <span className="lk-sub">no trade ID yet</span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Card>
  );
}
