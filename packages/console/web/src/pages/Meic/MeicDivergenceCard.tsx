import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { MeicDivergence, TradingMode } from "@console/shared";
import { Card, fmtPct } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { sessionQuery } from "../../components/Attempts";
import { getJson } from "../../lib/api";
import { fmtCount } from "../../lib/format";

/**
 * Profile divergence: how often MEIC's arms reached DIFFERENT entry decisions on the same tick.
 *
 * The flies page has had this since week one and the reasoning carries over: an experiment can
 * only separate two arms to the extent they actually disagree, and a pair agreeing above 80%
 * cannot answer the question as framed however long it runs. That is a week-one finding, not a
 * month-three one.
 *
 * MEIC's arms differ in GATES rather than in centring, so this compares the OUTCOME each arm
 * reached — read from `entry_attempts`, which records refusals as well as fills. The arms that
 * matter most here are the ones that go dark on a low-IV day, and a table of fills alone cannot
 * see them.
 */
function DIVERGENCE_HELP(data: MeicDivergence | undefined): CardHelpContent {
  return {
    title: "Where two arms agree",
    body: (
      <HelpSection title="What agreement means">
        <p>
          Agreement here is on the decision (filled, gate-blocked, window-blocked), not on the trade. Two arms can both fill a tick and
          still hold different strikes or widths, so a pair at 100% is telling you their gates never separated, which is a different claim
          from &ldquo;these two arms are the same&rdquo;. Arms that differ only in wing width are expected to agree here by construction;
          reading that as a finding is the mistake worth avoiding.
          {data !== undefined && data.outcomes.length > 0 && (
            <> Outcomes seen: {data.outcomes.map((o) => `${o.outcome} ${o.count.toLocaleString()}`).join(" · ")}.</>
          )}
        </p>
      </HelpSection>
    ),
  };
}

/** At or over this, two arms cannot be told apart on their entries. */
export const TOO_ALIKE = 80;
/** Pairs shown before the rest are asked for. */
const PAIRS = 6;

export function AgreementCard({ data }: { data: MeicDivergence }) {
  const [all, setAll] = useState(false);
  const pairs = [...data.pairs].sort((a, b) => (b.agreementRatePct ?? -1) - (a.agreementRatePct ?? -1) || a.arms.localeCompare(b.arms));
  const alike = pairs.filter((p) => p.agreementRatePct !== null && p.agreementRatePct >= TOO_ALIKE).length;
  const shown = all ? pairs : pairs.slice(0, PAIRS);
  return (
    <Card
      title="Where two arms agree"
      collapseKey="meic-attempts-agree"
      className="lv-12 ss-card"
      help={DIVERGENCE_HELP(data)}
      warnings={
        <>
          {alike > 0 && (
            <WarnChip label={`${fmtCount(alike)} too alike`} title="Cannot be told apart">
              <p>
                {alike === 1 ? "One pair" : `${fmtCount(alike)} pairs`} reached the same decision on {TOO_ALIKE}% of ticks or more. Their
                entries cannot separate them, however long they run.
              </p>
            </WarnChip>
          )}
          {data.allAgreeRatePct !== null && (
            <span className="chip" title="ticks where every arm that checked reached the same decision">
              all agree on {fmtPct(data.allAgreeRatePct, 0)} of {fmtCount(data.ticks)} ticks
            </span>
          )}
        </>
      }
    >
      <div className="at-row at-head xt-pair">
        <span>Two arms</span>
        <span>Ticks</span>
        <span>Same decision, the tick at {TOO_ALIKE}%</span>
        <span>Agreed</span>
      </div>
      <ul className="at-rows">
        {shown.map((p) => {
          const rate = p.agreementRatePct;
          return (
            <li key={p.arms}>
              <div className="at-row xt-pair is-still">
                <span className="xt-arm" title={p.arms}>
                  {p.arms}
                </span>
                <span className="at-n">{fmtCount(p.ticks)}</span>
                <span className="xt-agree" aria-hidden="true">
                  {rate !== null && <i className={rate >= TOO_ALIKE ? "is-alike" : undefined} style={{ width: `${rate.toFixed(1)}%` }} />}
                  <em style={{ left: `${String(TOO_ALIKE)}%` }} />
                </span>
                <span className="xt-net">{fmtPct(rate, 0)}</span>
              </div>
            </li>
          );
        })}
      </ul>
      {pairs.length > PAIRS && (
        <div className="pf-mores pf-push">
          <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
            {all ? "Fewer pairs" : `${fmtCount(pairs.length - shown.length)} more ${pairs.length - shown.length === 1 ? "pair" : "pairs"}`}
          </button>
        </div>
      )}
    </Card>
  );
}

/** The card's own read of one session. Nothing is drawn until two arms checked the same tick: with one arm,
 *  as in live, there is no question to ask. */
export function MeicAgreement({ mode, date }: { mode: TradingMode; date: string }) {
  const { data } = useQuery<MeicDivergence>({
    queryKey: ["meic-divergence", mode, date],
    queryFn: () => getJson<MeicDivergence>(`/api/meic/divergence?${sessionQuery(mode, date, null)}`),
    refetchInterval: 60_000,
  });
  if (data === undefined || data.pairs.length === 0) return null;
  return (
    <Section concept="add" tag={null} question="Do the arms reach different entry decisions?">
      <AgreementCard data={data} />
    </Section>
  );
}
