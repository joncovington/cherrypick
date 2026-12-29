import { Link } from "react-router-dom";
import { armHref } from "../../components/armpage/ModuleArmPage";
import { LADDER_HOSPITAL_DAYS, type LadderArmDecl, type LadderPayload, type LadderStatus, type LadderSummary } from "@console/shared";
import { Card, DataCard, PnlCell } from "../../components/DataTable";
import { HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { DecisionsCard } from "../../components/DecisionsCard";
import { GuideLink } from "../../components/GuideLink";
import { MeasurementBreaks } from "../../components/MeasurementBreaks";
import { useModulePerformance } from "../../lib/api";
import { fmtMoney } from "../../lib/format";
import { price } from "./ladderModels";

/**
 * The ladder's pages (packages/ladder): a share dip ladder (a paper book here; the Live mode's tabs are in `LadderLive.tsx`) on leveraged index funds, four
 * arms, one lot per row in the ledger. Today's next buy levels and the per-arm summary are the module's
 * own CLI answers (`/api/ladder/{status,summary}`); the ledger read is `/api/ladder`. The page derives display transforms and nothing else.
 *
 * Nothing here says the rule has an edge: it did not pass its tests (the Help tab). Tones are signs,
 * never verdicts.
 */

function absentCard() {
  return (
    <div className="pf-layout">
      <Section concept="stand" tag="not started" question="Has this module run on this machine?">
        <Card title="ladder" collapseKey="ladder-absent">
          <p className="muted">
            This module has not run on this machine: there is no paper store at{" "}
            <span className="mono">~/.cherrypick/data/ladder/paper_trades.db</span> yet. It fills in after the first tick of the paper loop,
            once the ladder is switched on in Config.
          </p>
        </Card>
      </Section>
    </div>
  );
}

function oneNote(title: string, heading: string, text: string): CardHelpContent {
  return {
    title,
    body: (
      <HelpSection title={heading}>
        <p>{text}</p>
      </HelpSection>
    ),
  };
}

function bridgeError(error: string | null | undefined) {
  return error ? <p className="integrity-warn">{error}</p> : null;
}

/** The arms in the module's own order, from whichever read has them. */
function armNames(status: LadderStatus | undefined, summary: LadderSummary | undefined, decl: LadderArmDecl[] = []): string[] {
  const names = [...Object.keys(status?.arms ?? {}), ...decl.map((a) => a.arm), ...Object.keys(summary?.arms ?? {})];
  return [...new Set(names)];
}

function netTone(v: number): string {
  return v < 0 ? "pnl-neg" : "pnl-pos";
}

export function LadderArms({
  summary,
  status,
  decl = [],
}: {
  summary: LadderSummary | undefined;
  status: LadderStatus | undefined;
  decl?: LadderArmDecl[];
}) {
  const names = armNames(status, summary, decl);
  const arms = names.filter((n) => summary?.arms[n] !== undefined);
  return (
    <div className="pf-layout">
      {bridgeError(summary?.error)}
      <Section concept="dir" tag="the arms" question="What does each arm do?">
        <DataCard
          title="arms on this machine"
          className="lv-12"
          headers={["arm", "entry", "target", "what it does"]}
          loading={false}
          rowCount={decl.length}
          empty="no arm is declared in the ladder's config"
        >
          {decl.map((a) => (
            <tr key={a.arm} className={a.enabled === false ? "muted" : undefined}>
              <td>
                <Link to={armHref("ladder", a.arm)}>{a.arm}</Link>
                {a.enabled === false ? " (off)" : ""}
              </td>
              <td>{a.entry ?? status?.arms[a.arm]?.entry ?? "—"}</td>
              <td>{a.target ?? status?.arms[a.arm]?.target ?? "—"}</td>
              <td className="muted" style={{ textAlign: "left" }}>
                {a.summary ?? "—"}
              </td>
            </tr>
          ))}
        </DataCard>
      </Section>
      <Section concept="edge" tag="the reading" question="How is each arm doing so far?">
        <DataCard
          title="by arm"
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
          rowCount={arms.length}
          numFrom={1}
          empty="no lot has been bought yet"
          help={{
            title: "By arm",
            body: (
              <>
                <HelpSection title="The figures">
                  <p>
                    Each arm keeps its own book, so the rows are alternatives run side by side, not parts of one portfolio, and are not
                    added together. Realised net is the sold lots after fees. Unrealised at the bid is the open lots valued at the last bid,
                    before the fees on a sale. Total is the two together. Where an open lot has no recorded bid, both read n/r.
                  </p>
                </HelpSection>
                <HelpSection title="In the group's terms">
                  <p>
                    Sold within {String(LADDER_HOSPITAL_DAYS)} days and open past {String(LADDER_HOSPITAL_DAYS)} days are the group&apos;s
                    own scoreboard. A lot sold under a no-stop rule is always a winner, so the win rate is always 100% and says nothing: how
                    much is still open, and for how long, is the number to watch.
                  </p>
                </HelpSection>
              </>
            ),
          }}
        >
          {arms.map((arm) => {
            const a = summary!.arms[arm]!;
            const total = a.unrealisedAtBid === null ? null : Math.round((a.netPnl + a.unrealisedAtBid) * 100) / 100;
            return (
              <tr key={arm}>
                <td
                  title={
                    status?.arms[arm] === undefined ? undefined : `${status.arms[arm]!.entry} entry, ${status.arms[arm]!.target} target`
                  }
                >
                  {arm}
                </td>
                <td>{a.lots}</td>
                <td>{a.closed}</td>
                <td>{a.open}</td>
                <td className={netTone(a.netPnl)} title={`gross ${fmtMoney(a.grossPnl)} less fees ${fmtMoney(a.fees)}`}>
                  {fmtMoney(a.netPnl)}
                </td>
                <td title={a.unmarked > 0 ? `${String(a.unmarked)} of ${String(a.open)} open lots have no recorded bid` : undefined}>
                  {a.unrealisedAtBid === null ? <span className="muted">n/r</span> : <PnlCell v={a.unrealisedAtBid} />}
                </td>
                <td>{total === null ? <span className="muted">n/r</span> : <PnlCell v={total} />}</td>
                <td>{a.soldWithin18d}</td>
                <td
                  className={a.inHospital > 0 ? "pnl-neg" : undefined}
                  title={a.oldestOpenDays === null ? undefined : `oldest open lot: ${String(a.oldestOpenDays)} days`}
                >
                  {a.inHospital}
                </td>
              </tr>
            );
          })}
        </DataCard>
      </Section>
    </div>
  );
}

export function LadderDecisions() {
  return (
    <div className="pf-layout">
      <Section concept="add" tag="decisions" question="What did each arm decide, and why?">
        <DecisionsCard module="ladder" />
      </Section>
    </div>
  );
}

export function LadderHelp({ status }: { status: LadderStatus | undefined }) {
  const hours = status?.hours ?? "08:15-20:00 ET";
  return (
    <div className="pf-layout">
      <GuideLink to="/help/strategy-pages#ladder-ladder" />
      <Section concept="edge" tag="read this first" question="Does the rule work?">
        <Card title="not a tested edge" collapseKey="ladder-help-edge">
          <HelpWarn title="Every arm failed at real stock quotes">
            <p>
              This is a rule a Discord group trades by hand. It failed its test on daily bars, on minute bars and at real stock quotes, and
              paper runs it anyway to watch it trade at real quotes. A sold lot is always a winner under a rule with no stop, so a long run
              of green rows proves nothing: what counts is how much is still open, and how long it has been open.
            </p>
          </HelpWarn>
          <div className="pmcc-prose">
            <ol className="pmcc-rules">
              <li>
                <strong>Item 26, on daily bars: failed every arm.</strong> A small edge over random entry, lots held for years in a long
                fall, and buy-and-hold on the index funds beat it.
              </li>
              <li>
                <strong>Item 27, the decay target on daily bars: passed</strong>, as a fix for the long holds only. It shortens the wait; it
                does not make the entry an edge, and item 129 failed the arms that use it.
              </li>
              <li>
                <strong>Item 95, on minute bars (2016 to 2026): failed every arm</strong> against its random-entry control. The session arm
                missed only the Holm correction across the four arms.
              </li>
              <li>
                <strong>Item 96, adding the overnight hours: a provisional pass</strong>, carried by the commodity and China funds, with no
                gain on TQQQ.
              </li>
              <li>
                <strong>Item 129, at real stock quotes: failed every arm</strong>, the decay arms among them: too little over a Treasury
                bill, bad years too slow to earn back, and no edge beyond owning the funds. It did not cover item 96&apos;s overnight hours.
              </li>
              <li>
                <strong>Item 135, on SOXL alone: failed every arm.</strong> A trend check, a time stop, steps set by the fund&apos;s own
                range and a core holding, on daily bars, did not fix it.
              </li>
            </ol>
          </div>
        </Card>
      </Section>
      <Section concept="stand" tag="the rule" question="What does this module do?">
        <Card title="a lot at a time" collapseKey="ladder-help-rule">
          <div className="pmcc-prose">
            <p>
              On each leveraged fund (TQQQ and SOXL) it buys a lot of whole shares when the price is 7% under a reference, and sells each
              lot on its own at 4% over what that lot cost. No stop and no time limit. These pages are the paper book. The module also has a
              live path that ships in dry-run and off; the Live mode of this page only reads it, and arming is on the Live page.
            </p>
            <p>
              Each arm is one entry rule paired with one target rule, and each keeps its own book. The arms on this machine, each with the
              config&apos;s own description, are listed on the arms tab. The entry rules:
            </p>
            <ol className="pmcc-rules">
              <li>
                <strong>session</strong>: every session starts again from the previous close. The first lot is bought at 93% of it, the
                second at 93% of that again, and so on, each level once per session even after its lot sells. This is the group&apos;s own
                rule.
              </li>
              <li>
                <strong>chain</strong>: with no lot open, the first lot is 7% under the previous close; after that each further lot is 7%
                under the last lot bought, in the same session or a later one. A sold lot does not move the anchor; an empty book resets it.
              </li>
              <li>
                <strong>once</strong>: at most one lot per session, 7% under the previous close.
              </li>
            </ol>
            <p>The target rules:</p>
            <ol className="pmcc-rules">
              <li>
                <strong>fixed</strong>: +4% of the lot&apos;s cost.
              </li>
              <li>
                <strong>decay</strong>: +4% for the first 30 days, then breakeven after the sale&apos;s fees from day 31, then 95% of cost
                from day 121 (calendar days from the buy session).
              </li>
            </ol>
            <p>
              The reference is the previous session&apos;s posted close, never a last trade. A buy level rounds down to the cent and a
              target rounds up, so a rounded limit never fills on worse terms than the rule&apos;s own number.
            </p>
          </div>
        </Card>
      </Section>
      <Section concept="add" tag="paper" question="What does paper add, and say?">
        <Card title="fills" collapseKey="ladder-help-fills">
          <div className="pmcc-prose">
            <ol className="pmcc-rules">
              <li>
                Each level is a resting limit read off one quote per minute. A buy fills when the ask is at or under its level, a sale when
                the bid is at or over its target.
              </li>
              <li>
                The fill is the limit when the price crossed it since the previous quote (the order was resting as the market moved through
                it), and the market (the ask or the bid) when the market was already through it: a gap into the session, or an order placed
                under water.
              </li>
              <li>A touch shorter than one quote is missed. Slippage is zero by construction.</li>
              <li>
                A lot can be bought and sold in the same session, and a sold lot frees its slot at once. Hours are {hours}, but the stream
                cache only holds quotes while the streamer runs, so nothing fills overnight.
              </li>
            </ol>
          </div>
        </Card>
        <Card title="fees" collapseKey="ladder-help-fees">
          <div className="pmcc-prose">
            <p>
              Tastytrade&apos;s 2026 stock schedule: no commission, a clearing fee of $0.0008 per share on the buy and on the sale, and on
              the sale only the SEC fee and the FINRA trading activity fee. The money on every table adds up: entry plus exit is gross, and
              gross less fees, settlement and slippage is net. Settlement and slippage are zero for shares.
            </p>
          </div>
        </Card>
        <Card title="the hospital" collapseKey="ladder-help-hospital">
          <div className="pmcc-prose">
            <p>
              The group&apos;s &quot;trade hospital&quot; is a lot not sold within {String(LADDER_HOSPITAL_DAYS)} days. Here it is counted
              and flagged, never acted on: the group writes covered calls on those lots, and at under 100 shares a lot that is not possible.
            </p>
          </div>
        </Card>
      </Section>
    </div>
  );
}
