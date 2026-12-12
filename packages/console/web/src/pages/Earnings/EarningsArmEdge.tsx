import { useState } from "react";
import type { VerdictArm } from "@console/shared";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Card, DataCard, PnlCell } from "../../components/DataTable";
import { WarnChip } from "../../components/WarnChip";
import { Section } from "../../components/Section";
import { Tile } from "../../components/performance/Tile";
import { TileGrid } from "../../components/performance/TileGrid";
import { fmtMoney, fmtPct } from "../../lib/format";
import { COVARIATE_LABEL, EDGE_LABEL, NotReady, VerdictScope, intervalRead, pctFmt, useVerdict, useVerdictScope } from "./EarningsVerdict";

/**
 * The strategy verdict for one arm, at the top of its page (`/earnings/arm/<name>`): is there an edge
 * after costs and how sure are we, whether it rests on a few reports, and whether an entry reading
 * sorts it. Every figure is the module's (`strategy_report --json`), read in the verdict's own scope
 * (controls only, flagged rows left out unless asked), which the scope line states, because the
 * performance section below reads every row. The verdict reads each strategy's control; any other arm
 * gets one line saying so.
 */

/** The worst trades shown before "show all": enough to see whether a few reports carry the loss. */
export const WORST_TOP = 10;

/** What each tile of the verdict card counts, behind the card's ?. */
const VERDICT_HELP: CardHelpContent = {
  title: "The arm's verdict",
  body: (
    <>
      <HelpSection title="net ÷ capital at risk">
        <p>
          Net over the capital at risk at entry, summed over the arm&apos;s closed trades. The interval resamples earnings events, so trades
          opened on one report count as one draw.
        </p>
      </HelpSection>
      <HelpSection title="events">
        <p>
          The interval&apos;s sample: every strategy opens on the same name the same night, so the reports, not the trades, are the draws.
        </p>
      </HelpSection>
      <HelpSection title="without its worst 3 events">
        <p>The arm&apos;s net with its three worst reports taken out, and those three.</p>
      </HelpSection>
      <HelpSection title="stop exits">
        <p>Trades closed by the stop, and how many of them had been in the green before it.</p>
      </HelpSection>
      <HelpSection title="cost drag">
        <p>Every cost (fees, settlement, slippage) as a share of the premium taken in at entry, in the verdict&apos;s scope.</p>
      </HelpSection>
      <HelpSection title="Arms without a verdict">
        <p>
          The strategy verdict reads each strategy&apos;s control. Any other arm has no closed trades in its scope here; how it does against
          its control is the section below.
        </p>
      </HelpSection>
    </>
  ),
};

const tone = (v: number | null) => (v === null ? "dim" : v >= 0 ? "pos" : "neg");

export function EarningsArmEdge({ name, era }: { name: string; era: string | null }) {
  const { flagged, toggleFlagged } = useVerdictScope();
  const q = useVerdict(era, flagged);
  const v = q.data?.verdict ?? null;
  const arm = v?.arms.find((a) => a.arm === name);
  return (
    <>
      <Section concept="edge" tag={EDGE_LABEL} question="Is there an edge after costs, and how sure are we?">
        <Card title="the verdict" collapseKey="earnings-arm-verdict" help={VERDICT_HELP}>
          {v === null ? (
            <NotReady q={q} />
          ) : (
            <>
              <VerdictScope v={v} flagged={flagged} onToggle={toggleFlagged} />
              {arm === undefined ? (
                <p className="muted">no closed trades for this arm in the verdict&apos;s scope</p>
              ) : (
                <EdgeTiles arm={arm} />
              )}
            </>
          )}
        </Card>
      </Section>
      {arm !== undefined && <ConcentrationSection key={arm.arm} arm={arm} />}
      {arm !== undefined && <ReadingsSection arm={arm} />}
    </>
  );
}

function EdgeTiles({ arm }: { arm: VerdictArm }) {
  const ci = arm.ci.ror_pct;
  const worst = arm.concentration.worst_events;
  return (
    <TileGrid count={5}>
      <Tile
        label="net ÷ capital at risk"
        value={arm.ror_pct === null ? "—" : pctFmt(arm.ror_pct)}
        tone={tone(arm.ror_pct)}
        afterFees
        n={arm.n}
        note={ci === null ? "too few events for an interval" : [`90% interval ${pctFmt(ci[0])} to ${pctFmt(ci[1])}`, intervalRead(arm)]}
      />
      <Tile label="events" value={String(arm.ci.events)} tone="dim" note={`${arm.n} trades over ${arm.ci.events} reports`} />
      <Tile
        label="without its worst 3 events"
        value={fmtMoney(arm.concentration.net_ex_worst3)}
        tone={tone(arm.concentration.net_ex_worst3)}
        afterFees
        note={worst.length === 0 ? undefined : worst.map((e) => `${e.symbol} ${fmtMoney(e.net)}`).join(" · ")}
      />
      <Tile
        label="stop exits"
        value={String(arm.stops.n)}
        tone="dim"
        note={[`net ${fmtMoney(arm.stops.net)}`, `${arm.stops.green_first} in the green first (${fmtMoney(arm.stops.green_first_net)})`]}
      />
      <Tile
        label="cost drag"
        value={fmtPct(arm.cost_drag_pct, 1)}
        tone="dim"
        note={`costs ${fmtMoney(-arm.costs)} on gross ${fmtMoney(arm.gross)}`}
      />
    </TileGrid>
  );
}

function ConcentrationSection({ arm }: { arm: VerdictArm }) {
  const [all, setAll] = useState(false);
  const worstFirst = [...arm.trades].sort((a, b) => a.net - b.net);
  const shown = all ? worstFirst : worstFirst.slice(0, WORST_TOP);
  return (
    <Section concept="risk" tag="concentration" question="Does it rest on a few reports?">
      <DataCard
        title={`trades, worst first · ${String(worstFirst.length)}`}
        headers={["opened", "sym", "exit", "net", "at risk", "best mark"]}
        numFrom={3}
        loading={false}
        rowCount={shown.length}
        controls={
          worstFirst.length > WORST_TOP && (
            <button type="button" className="btn btn-quiet" onClick={() => setAll(!all)}>
              {all ? `show worst ${String(WORST_TOP)}` : `show all ${String(worstFirst.length)}`}
            </button>
          )
        }
      >
        {shown.map((t) => (
          <tr key={t.order_id}>
            <td>{t.opened ?? "—"}</td>
            <td>{t.symbol}</td>
            <td className="muted">{(t.exit_reason ?? "n/r").replaceAll("_", " ")}</td>
            <td>
              <PnlCell v={t.net} />
            </td>
            <td>{fmtMoney(t.capital_at_risk)}</td>
            <td>
              <PnlCell v={t.max_unrealized_pnl} />
            </td>
          </tr>
        ))}
      </DataCard>
    </Section>
  );
}

/** The entry readings split into thirds (a row each), and the labels of those with too few readings
 *  to split (one waiting line, not a row each), in one pass. */
export function splitReadings(arm: VerdictArm): { rows: Array<[string, VerdictArm["covariates"][string]]>; waiting: string[] } {
  const rows: Array<[string, VerdictArm["covariates"][string]]> = [];
  const waiting: string[] = [];
  for (const [k, c] of Object.entries(arm.covariates)) {
    if (c.buckets.length > 0) rows.push([k, c]);
    else waiting.push(COVARIATE_LABEL[k] ?? k);
  }
  return { rows, waiting };
}

function ReadingsSection({ arm }: { arm: VerdictArm }) {
  const { rows, waiting } = splitReadings(arm);
  if (rows.length === 0 && waiting.length === 0) return null;
  return (
    <Section concept="dir" tag="entry readings" question="Does any reading at entry sort the winners?">
      {rows.length > 0 && (
        <DataCard
          title="net ÷ capital at risk by tercile of each entry reading"
          headers={["reading", "trades", "low third", "middle third", "high third"]}
          numFrom={1}
          loading={false}
          rowCount={rows.length}
          controls={
            <span className="card-warns">
              <WarnChip label="not a test" title="A read across readings, not a test">
                Five readings over a few dozen events will show a spread by chance. Declare a threshold before trusting one.
              </WarnChip>
            </span>
          }
        >
          {rows.map(([k, c]) => (
            <tr key={k}>
              <td>{COVARIATE_LABEL[k] ?? k}</td>
              <td>{c.n}</td>
              {c.buckets.map((b, i) => (
                <td key={i} title={`${b.lo} to ${b.hi} · ${b.n} trades · net ${fmtMoney(b.net)}`}>
                  <span className={b.ror_pct === null ? "muted" : b.ror_pct >= 0 ? "pnl-pos" : "pnl-neg"}>
                    {b.ror_pct === null ? "—" : pctFmt(b.ror_pct)}
                  </span>
                  <span className="muted">
                    {" "}
                    ({b.lo.toFixed(2)} to {b.hi.toFixed(2)})
                  </span>
                </td>
              ))}
            </tr>
          ))}
        </DataCard>
      )}
      {waiting.length > 0 && (
        <section className="card lv-12 ar-waiting" aria-label="waiting on data">
          <span>Waiting on data</span>
          <span className="muted">{waiting.join(", ")} thirds · too few readings to split</span>
        </section>
      )}
    </Section>
  );
}
