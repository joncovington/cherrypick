import type { ModulePerformanceGroup } from "@console/shared";
import { Card } from "../DataTable";
import { HelpSection, type CardHelpContent } from "../CardHelp";
import { Section } from "../Section";
import { ArmList, type ArmListRow } from "./ArmList";
import { armFall } from "./ArmStrip";

export const LIST_HELP: CardHelpContent = {
  title: "The arms",
  body: (
    <>
      <HelpSection title="Where each arm stands">
        <p>
          Trading arms enter on today&apos;s rule. Retired arms are still configured and open nothing new; their record stays. History arms
          are no longer in the config: kept as a record, never pooled with any arm, and folded until you show them.
        </p>
      </HelpSection>
      <HelpSection title="The columns">
        <p>
          Sessions with a close, closed trades, net after fees, the deepest fall below a previous high and the worst session. The fall is
          the one the arm&apos;s strip shows: marked whole, open positions at their mark, where the module marks its arms (ladder), else
          closed by session. A row opens the arm&apos;s page, which holds everything else about it.
        </p>
      </HelpSection>
    </>
  ),
};

/** One arm's list row, from its reading: every figure is core's. */
export function armRow(g: ModulePerformanceGroup): ArmListRow {
  const n = (k: string) => (typeof g.reading[k] === "number" ? (g.reading[k] as number) : null);
  // `worst_session` is {session, net}, or null before any session.
  const worst = g.reading["worst_session"] as { net?: unknown } | null | undefined;
  return {
    tag: g.tag,
    standing: g.standing,
    sessions: n("sessions"),
    trades: n("sample"),
    net: n("net_pnl"),
    fall: armFall(g).value,
    worst: typeof worst?.net === "number" ? worst.net : null,
  };
}

/**
 * A module's arms as one section: the card of every arm under where it stands (`ArmList`), each row
 * opening the arm's page. The performance slide draws it where a module's arms have pages, and a
 * module with a performance page of its own (weeklyput) draws the same section there. `empty`, where
 * given, stands in for the list while there is no arm to show, so the way into each arm's page is never
 * silently absent; without it, a caller shows the section only once it has arms.
 */
export function ArmListSection({
  module,
  groups,
  href,
  updatedAt,
  question,
  empty,
}: {
  module: string;
  groups: ModulePerformanceGroup[];
  href: (arm: string) => string;
  updatedAt?: number;
  question: string;
  empty?: string;
}) {
  return (
    <Section concept="stand" tag="the arms" question={question}>
      <Card title={`arms · ${String(groups.length)}`} collapseKey={`performance-${module}-arms`} updatedAt={updatedAt} help={LIST_HELP}>
        {groups.length === 0 && empty !== undefined ? (
          <p className="muted">{empty}</p>
        ) : (
          <ArmList rows={groups.map(armRow)} worstHead="worst session" href={href} />
        )}
      </Card>
    </Section>
  );
}
