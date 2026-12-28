/**
 * MEIC's costs tab: how much of the credit went to costs, whether they decide an arm's result, which condors
 * cost the most, whether paper charges what live pays, and how many sessions an arm got into. The arm list
 * and the card of arms always show every arm; every other card reads the ledger, symbol, era and arm the page
 * is on (`/api/meic/cost-record`).
 */
import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import type { MeicCostRecord, MeicCostSplitKey, MeicCostSum, MeicReportRules } from "@console/shared";
import { CardWait } from "../../components/CardWait";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { getJson } from "../../lib/api";
import { fmtCount } from "../../lib/format";
import {
  COST_SPLIT,
  PARTS,
  axisFrom,
  costGroupWord,
  costsOf,
  dragSpan,
  noSplit,
  refusalsSaid,
  stepsOf,
  uncosted,
  type CostPart,
  type Costs,
} from "../../lib/meicCosts";
import { countedArms } from "../../lib/meicRecord";
import { useOpenParam } from "../Backtest/CardLightbox";
import { BoxOpen, FliesBoxHost } from "../Flies/FliesBoxes";
import { Lead } from "../Live/PortfolioCards";
import { lineColours } from "./MeicArms";
import { EVERY, Facts, RecordHead, Whose, armName, count, useRecord, why } from "./MeicRecord";
import { ArmRail, Rail, Rules } from "./MeicReport";
import type { MeicScope } from "./MeicTables";
import { Cash, Cost, Foot, More, condors, type MeicHeadProps } from "./SummarySlide";

const NR = "n/r";
const pct = (v: number | null | undefined) => (v === null || v === undefined ? NR : `${v.toFixed(1)}%`);
const dollars = (v: number) => `${v < 0 ? "-" : ""}$${Math.abs(v).toFixed(2)}`;

/* --- small parts ----------------------------------------------------------------------- */

function CostBar({
  v,
  of,
  axis,
  say,
  name,
}: {
  v: Record<CostPart, number>;
  /** The condors it averages. */
  of: MeicCostSum;
  axis: number;
  say: (v: number) => string;
  name: string;
}) {
  const figure = (p: CostPart) => (p === "settlement" && noSplit(of) ? NR : say(v[p]));
  const said = `${name}: ${PARTS.map(([p, n]) => `${n.split(",")[0]!} ${figure(p)}`).join(", ")}`;
  return (
    <span className="mc-bar" role="img" aria-label={said} title={said}>
      {PARTS.map(([p]) =>
        v[p] > 0 ? <i key={p} className={`is-${p}`} style={{ width: `${((v[p] / axis) * 100).toFixed(2)}%` }} /> : null,
      )}
    </span>
  );
}

function BarAxis({ axis, say }: { axis: number; say: (v: number) => string }) {
  return (
    <span className="mc-axis" aria-hidden="true">
      {[0, axis / 2, axis].map((v) => (
        <em key={v}>{say(v)}</em>
      ))}
    </span>
  );
}

function PartsLegend() {
  return (
    <ul className="mt-legend rc-legend">
      {PARTS.map(([p, name]) => (
        <li key={p}>
          <i className={`mc-key is-${p}`} />
          {name}
        </li>
      ))}
    </ul>
  );
}

/** What a card's figures leave out or hold together, on every card that averages costs. */
function Gaps({ of }: { of: readonly MeicCostSum[] }) {
  const add = (count: (c: MeicCostSum) => number) => of.reduce((t, c) => t + count(c), 0);
  const [out, unsplit] = [add(uncosted), add((c) => c.unsplit)];
  return (
    <>
      {out > 0 && (
        <WarnChip label={`${fmtCount(out)} without every cost`} title="Left out of the shares and averages">
          <p>
            {condors(out)} here {out === 1 ? "has" : "have"} no slippage, fees or credit recorded. The first MEIC records had no modeled
            slippage.
          </p>
        </WarnChip>
      )}
      {unsplit > 0 && (
        <WarnChip tone="plain" label={`${fmtCount(unsplit)} with no settlement split`} title="Settlement not recorded apart">
          <p>
            {condors(unsplit)}, mostly closed early, recorded one fee for everything. All of it is counted in trading fees, and the
            settlement of {unsplit === 1 ? "it" : "them"} is not recorded.
          </p>
        </WarnChip>
      )}
    </>
  );
}

/* --- credit to net --------------------------------------------------------------------- */

const NET_HELP: CardHelpContent = {
  title: "From credit to net",
  body: (
    <>
      <HelpSection title="Cost drag">
        <p>Trading fees, settlement and slippage together, as a share of the credit collected.</p>
      </HelpSection>
      <HelpSection title="The steps">
        <p>
          Credit collected, less what the losing condors gave back, is gross. Gross less trading fees and settlement is net. Each bar starts
          where the last one ended.
        </p>
      </HelpSection>
      <HelpSection title="Slippage">
        <p>
          How much worse than the middle price the fills were. It is already inside gross, so it is never subtracted again. On paper it is
          modeled on every fill. On live the entry is measured, as the middle price when the order was sent less the fill, and a stop or
          early close is modeled as on paper.
        </p>
      </HelpSection>
      <HelpSection title="Net at twice the slippage">
        <p>The net if every fill had been as much worse again. An arm that turns negative there rests on its fills being right.</p>
      </HelpSection>
    </>
  ),
};

const STEP_CLASS = { credit: "is-credit", back: "is-loss", gross: "", fees: "is-fees", settlement: "is-settlement", net: "" } as const;

function Steps({ c }: { c: MeicCostSum }) {
  const steps = stepsOf(c);
  if (steps === null) return <p className="ts-empty">a condor here has no fees or credit recorded, so the steps do not add up</p>;
  const lo = Math.min(0, ...steps.map((s) => Math.min(s.from, s.to)));
  const hi = Math.max(1, ...steps.map((s) => Math.max(s.from, s.to)));
  const at = (v: number) => ((v - lo) / (hi - lo)) * 100;
  return (
    <ul className="mc-steps" aria-label="from credit to net">
      {steps.map((s) => {
        const [a, b] = [Math.min(s.from, s.to), Math.max(s.from, s.to)];
        const tone = STEP_CLASS[s.key] || (s.to < 0 ? "is-loss" : "is-gain");
        return (
          <li key={s.key} className={s.total ? "is-total" : undefined}>
            <span>{s.name}</span>
            <span className="mc-track" aria-hidden="true">
              <i className="mc-zero" style={{ left: `${at(0).toFixed(2)}%` }} />
              {b > a && s.value !== null && (
                <i className={tone} style={{ left: `${at(a).toFixed(2)}%`, width: `max(${(at(b) - at(a)).toFixed(2)}%, 2px)` }} />
              )}
            </span>
            <span className="rc-n">
              <Cash v={s.value} />
            </span>
          </li>
        );
      })}
    </ul>
  );
}

interface Shared {
  x: MeicCostRecord;
  arm: string | null;
  colour: string;
}

export function CreditCard({
  x,
  arm,
  colour,
  colours,
  rules,
  onPick,
}: Shared & {
  colours: Map<string, string>;
  rules: MeicReportRules | null;
  /** Null where one arm is all there is to read. */
  onPick: ((arm: string | null) => void) | null;
}) {
  const lb = useOpenParam("fills");
  const { own } = x;
  const k = costsOf(own);
  // Only over the whole scope: beside the steps, a part's slippage would read as all of it.
  const slip = uncosted(own) > 0 ? null : (own.costed?.slippage ?? null);
  const twice = own.net === null || slip === null ? null : own.net - slip;
  const main = (
    <div>
      <Lead value={pct(k?.drag)} unit="of every credit went to costs">
        {k === null ? "" : `${dollars(k.cost)} a condor, `}
        {condors(own.condors)} in {count(own.sessions, "session")}
      </Lead>
      {own.condors === 0 ? (
        <p className="ts-empty">no condor has closed here yet</p>
      ) : (
        <div className="mr-sorted">
          <Steps c={own} />
          <div>
            <Facts
              rows={[
                ["Trading fees, of credit", pct(k?.share?.fees)],
                ["Settlement, of credit", noSplit(own) ? NR : pct(k?.share?.settlement)],
                ["Slippage, of credit", pct(k?.share?.slippage)],
                ["Cost drag", pct(k?.drag), true],
              ]}
            />
            <Facts
              rows={[
                ["Slippage, already in gross", <Cost key="s" v={slip} />],
                ["Net at twice the slippage", <Cash key="t" v={twice} />],
              ]}
            />
          </div>
        </div>
      )}
    </div>
  );
  return (
    <Card
      title="From credit to net"
      collapseKey="meic-costs-net"
      className="lv-12 ss-card"
      help={NET_HELP}
      warnings={
        <>
          <Whose arm={arm} colour={colour} />
          <span className="chip">{x.mode === "live" ? "entry slippage measured, stops modeled" : "slippage modeled"}</span>
          <Gaps of={[own]} />
        </>
      }
    >
      {onPick === null ? (
        main
      ) : (
        <div className="mr-two">
          <ArmRail x={{ ...x, needed: 0 }} colours={colours} picked={arm} onPick={onPick} />
          {main}
        </div>
      )}
      <Foot>
        <More to="/meic/history">Closed trades</More>
        <More to="/meic/performance">Performance</More>
        {rules !== null && (
          <BoxOpen lb={lb} id="fees">
            How fees are counted
          </BoxOpen>
        )}
      </Foot>
      {rules !== null && (
        <FliesBoxHost
          lb={lb}
          boxes={[
            { id: "fees", kicker: "MEIC costs", title: "How fees are counted", tabs: [], body: () => <Rules r={rules} only="fills" /> },
          ]}
        />
      )}
    </Card>
  );
}

/* --- every arm ------------------------------------------------------------------------- */

const ARMS_HELP: CardHelpContent = {
  title: "Every arm, a condor",
  body: (
    <>
      <HelpSection title="Before costs">
        <p>What a condor made with no fees and every fill at the middle price. An arm that loses here has no cost to blame.</p>
      </HelpSection>
      <HelpSection title="Net">
        <p>What it made after every cost. An arm ahead before costs and behind after them is decided by its costs.</p>
      </HelpSection>
      <HelpSection title="Twice the slippage">
        <p>The net had every fill conceded as much again.</p>
      </HelpSection>
      <HelpSection title="Averages only">
        <p>These are averages with no range beside them. The performance tab says whether an arm&apos;s net is clear of zero.</p>
      </HelpSection>
    </>
  ),
};

export function ArmsCostCard({ x, colours, picked }: { x: MeicCostRecord; colours: Map<string, string>; picked: string | null }) {
  const [gone, setGone] = useState(false);
  const [studies, setStudies] = useState(false);
  const { counted, retired } = countedArms(x.arms);
  const past = x.arms.filter((a) => a.group === "advised");
  const shown = [
    ...counted,
    ...retired.filter((a) => gone || a.arm === picked),
    ...x.arms.filter((a) => a.group === "control"),
    ...past.filter((a) => studies || a.arm === picked),
  ].map((a) => ({ a, k: costsOf(a) }));
  const read = counted.flatMap((a) => costsOf(a) ?? []);
  const axis = axisFrom(shown.flatMap(({ k }) => k?.cost ?? []));
  const cells = (a: MeicCostSum, k: Costs | null, name: string) =>
    k === null ? (
      <span className="mc-none">no condor here recorded every cost</span>
    ) : (
      <>
        <CostBar v={k.each} of={a} axis={axis} say={dollars} name={name} />
        <b className="rc-n">{dollars(k.cost)}</b>
        <span className="rc-n mc-more">
          <Cash v={k.before} />
        </span>
        <span className="rc-n">
          <Cash v={k.net} />
        </span>
        <span className="rc-n mc-last">
          <Cash v={k.twice} />
        </span>
      </>
    );
  return (
    <Card
      title="Every arm, a condor"
      collapseKey="meic-costs-arms"
      className="lv-12 ss-card"
      help={ARMS_HELP}
      warnings={
        <>
          {x.mode === "live" ? <Whose arm={picked} colour={EVERY} /> : <span className="chip">every arm</span>}
          <Gaps of={shown.map(({ a }) => a)} />
        </>
      }
    >
      {shown.length === 0 ? (
        <p className="ts-empty">no condor has closed here yet</p>
      ) : (
        <>
          {read.length > 1 && (
            <Lead
              value={`${fmtCount(read.filter((k) => k.net > 0).length)} of ${fmtCount(read.length)}`}
              unit="arms still ahead after costs"
            >
              {fmtCount(read.filter((k) => k.before > 0).length)} of {fmtCount(read.length)} ahead before them
            </Lead>
          )}
          <div className="mc-arm mr-head">
            <span>Arm</span>
            <span className="mc-con">Condors</span>
            <span />
            <span>Cost</span>
            <span className="mc-more">Before costs</span>
            <span>Net</span>
            <span className="mc-last">Twice the slippage</span>
          </div>
          <ul className="mr-list">
            {shown.map(({ a, k }, i) => (
              <li
                key={a.arm}
                className={`mc-arm ${a.group !== null && shown[i - 1]?.a.group === null ? "is-apart" : ""} ${a.arm === picked ? "is-on" : ""}`}
              >
                <span className="mc-name">
                  <i className="fo-key" style={{ background: colours.get(a.arm) }} />
                  <b title={armName(a.arm)}>{armName(a.arm)}</b>
                </span>
                <span className="rc-n mc-con">{fmtCount(a.condors)}</span>
                {cells(a, k, armName(a.arm))}
              </li>
            ))}
          </ul>
          <div className="mc-arm mc-scale">
            <BarAxis axis={axis} say={(v) => (Number.isInteger(v) ? `$${String(v)}` : dollars(v))} />
          </div>
          <PartsLegend />
        </>
      )}
      <Foot>
        <More to="/meic/arms">Arms</More>
        <More to="/meic/performance">Performance</More>
        {retired.length > 0 && (
          <button type="button" className="pf-more" aria-expanded={gone} onClick={() => setGone((v) => !v)}>
            {gone ? "Hide retired arms" : count(retired.length, "retired arm")}
          </button>
        )}
        {past.length > 0 && (
          <button type="button" className="pf-more" aria-expanded={studies} onClick={() => setStudies((v) => !v)}>
            {studies ? "Hide past studies" : `${fmtCount(past.length)} past ${past.length === 1 ? "study" : "studies"}`}
          </button>
        )}
      </Foot>
    </Card>
  );
}

/* --- by group -------------------------------------------------------------------------- */

const GROUPS_HELP: CardHelpContent = {
  title: "Cost drag by group",
  body: (
    <>
      <HelpSection title="Split by">
        <p>
          The same condors divided one way at a time. The figure beside a split is the lowest and highest cost drag among its groups, so a
          wide one says what makes a condor dear.
        </p>
      </HelpSection>
      <HelpSection title="Why a small credit costs more">
        <p>Fees are charged by the contract, whatever the condor was sold for, so they take more of a small credit.</p>
      </HelpSection>
      <HelpSection title="Closed early">
        <p>
          A condor closed before the bell pays to buy back its legs and concedes slippage a second time. Its settlement was never recorded
          apart from its fees.
        </p>
      </HelpSection>
    </>
  ),
};

export function DragCard({ x, arm, colour }: Shared) {
  const [on, setOn] = useState<MeicCostSplitKey>("credit");
  const shown = x.splits.find((s) => s.key === on);
  const all = { ...x.own, key: "all" };
  const axis = axisFrom([...(shown?.groups ?? []), all].flatMap((g) => costsOf(g)?.drag ?? []));
  const row = (name: string, g: MeicCostSum & { key: string }, total = false) => {
    const k = costsOf(g);
    return (
      <li key={g.key} className={`mc-group ${total ? "is-total" : ""}`}>
        <b>{name}</b>
        <span className="rc-n mc-con">{fmtCount(g.condors)}</span>
        {k === null || k.share === null ? (
          <span className="mc-none">no condor here recorded every cost</span>
        ) : (
          <>
            <CostBar v={k.share} of={g} axis={axis} say={pct} name={name} />
            <b className="rc-n">{pct(k.drag)}</b>
            <span className="rc-n mc-more">{dollars(k.cost)}</span>
            <span className="rc-n mc-last">{dollars(k.credit)}</span>
          </>
        )}
      </li>
    );
  };
  return (
    <Card
      title="Cost drag by group"
      collapseKey="meic-costs-groups"
      className="lv-12 ss-card"
      help={GROUPS_HELP}
      warnings={
        <>
          <Whose arm={arm} colour={colour} />
          <Gaps of={[x.own]} />
        </>
      }
    >
      <div className="mr-two">
        <Rail
          heads={["Split by", "Cost drag"]}
          lines={x.splits.map((s) => ({ key: s.key, name: COST_SPLIT[s.key], value: dragSpan(s.groups) }))}
          on={on}
          onPick={(k) => setOn(k as MeicCostSplitKey)}
        />
        <div>
          <div className="mc-group mr-head">
            <span>{COST_SPLIT[on]}</span>
            <span className="mc-con">Condors</span>
            <span />
            <span>Cost drag</span>
            <span className="mc-more">Cost per condor</span>
            <span className="mc-last">Credit per condor</span>
          </div>
          <ul className="mr-list">
            {shown?.groups.map((g) => row(costGroupWord(on, g.key), g))}
            {row("All", all, true)}
          </ul>
          <div className="mc-group mc-scale">
            <BarAxis axis={axis} say={(v) => `${String(v)}%`} />
          </div>
          <PartsLegend />
        </div>
      </div>
      <Foot>
        <More to="/meic/exits">Exits</More>
        <More to="/meic/history">Closed trades</More>
      </Foot>
    </Card>
  );
}

/* --- paper against live ---------------------------------------------------------------- */

const COMPARE_HELP: CardHelpContent = {
  title: "Paper against live, a condor",
  body: (
    <>
      <HelpSection title="Like with like">
        <p>
          One symbol, and only condors opened from 2:00 on in either ledger, since that is when the live arm trades and an earlier condor
          costs more. Paper reads the arm picked; live reads its one arm. Pick another symbol above to compare it instead.
        </p>
      </HelpSection>
      <HelpSection title="Slippage">
        <p>
          Paper&apos;s is a model of every fill. Live&apos;s is measured at entry, and modeled like paper&apos;s on a stop or an early
          close. So a gap between the two comes from the entry fills, or from one side being stopped more often.
        </p>
      </HelpSection>
    </>
  ),
};

const hourWord = (h: number) => `${String(h > 12 ? h - 12 : h)}:00`;

export function CompareCard({ x, arm }: { x: MeicCostRecord; arm: string | null }) {
  const { paper, live, symbol, fromHour, liveArm, needed } = x.compare;
  const [p, l] = [costsOf(paper), costsOf(live)];
  const line = (name: string, a: number | null | undefined, b: number | null | undefined, sum = false) => (
    <li key={name} className={`mc-vs ${sum ? "is-total" : ""}`}>
      <b>{name}</b>
      <span className="rc-n">{a == null ? NR : dollars(a)}</span>
      <span className="rc-n">{b == null ? NR : dollars(b)}</span>
      <b className="rc-n">{a == null || b == null ? NR : `${b >= a ? "+" : ""}${dollars(b - a)}`}</b>
    </li>
  );
  return (
    <Card
      title="Paper against live, a condor"
      collapseKey="meic-costs-live"
      className="pf-cq fl-w6"
      help={COMPARE_HELP}
      warnings={
        <>
          <span className="chip">
            {symbol}, from {hourWord(fromHour)}
          </span>
          {(
            [
              ["paper", paper.condors],
              ["live", live.condors],
            ] as const
          ).map(
            ([side, n]) =>
              n > 0 &&
              n < needed && (
                <WarnChip key={side} label={`${fmtCount(n)} ${side} ${n === 1 ? "condor" : "condors"}, too few`} title="Too few to go by">
                  <p>
                    Under {fmtCount(needed)} {side} condors, one odd fill moves the average.
                  </p>
                </WarnChip>
              ),
          )}
          <Gaps of={[paper, live]} />
        </>
      }
    >
      {p === null || l === null ? (
        <p className="ts-empty">
          no {l === null ? "live" : "paper"} {symbol} condor from {hourWord(fromHour)} on has closed here with every cost recorded
        </p>
      ) : (
        <>
          <div className="mc-vs mr-head">
            <span>Cost</span>
            <span>Paper</span>
            <span>Live</span>
            <span>Live less paper</span>
          </div>
          <ul className="mr-list">
            {line("Trading fees", p.each.fees, l.each.fees)}
            {line("Settlement", noSplit(paper) ? null : p.each.settlement, noSplit(live) ? null : l.each.settlement)}
            {line("Slippage", p.each.slippage, l.each.slippage)}
            {line("All costs", p.cost, l.cost, true)}
          </ul>
          <Facts
            rows={[
              [`Paper condors, ${arm === null || x.mode === "live" ? "all arms" : armName(arm)}`, fmtCount(paper.costed!.condors)],
              [`Live condors, ${liveArm === null ? "no arm" : armName(liveArm)}`, fmtCount(live.costed!.condors)],
            ]}
          />
        </>
      )}
    </Card>
  );
}

/* --- sessions entered ------------------------------------------------------------------ */

const ENTRY_HELP: CardHelpContent = {
  title: "Sessions with an entry",
  body: (
    <>
      <HelpSection title="Counted by session">
        <p>
          A session counts as entered when any check of it filled. Otherwise it counts under its last refusal, so a gate that refused all
          day is one session. The first line under an arm is why it missed the rest.
        </p>
      </HelpSection>
      <HelpSection title="Which sessions">
        <p>Those of the era picked in which the arm was checked for the symbol picked.</p>
      </HelpSection>
    </>
  ),
};

export function EntriesCard({ x, arm, colour, colours }: Shared & { colours: Map<string, string> }) {
  const { counted } = countedArms(x.entries);
  const rows = arm === null ? counted : x.entries.filter((e) => e.arm === arm);
  return (
    <Card
      title="Sessions with an entry"
      collapseKey="meic-costs-entries"
      className="pf-cq fl-w6"
      help={ENTRY_HELP}
      warnings={<Whose arm={arm} colour={colour} />}
    >
      {rows.length === 0 ? (
        <p className="ts-empty">no entry check was recorded here</p>
      ) : (
        <>
          <div className="mc-ent mr-head">
            <span>Arm</span>
            <span />
            <span>Entered</span>
          </div>
          <ul className="mr-list">
            {rows.map((e) => (
              <li key={e.arm} className="mc-ent">
                <span>
                  <span className="mc-name">
                    <i className="fo-key" style={{ background: colours.get(e.arm) ?? "var(--chart-neutral)" }} />
                    <b title={armName(e.arm)}>{armName(e.arm)}</b>
                  </span>
                  <small>{e.refusals.length === 0 ? "every session" : refusalsSaid(e.refusals)}</small>
                </span>
                <span className="mc-share" aria-hidden="true">
                  <i style={{ width: `${((e.entered / e.sessions) * 100).toFixed(1)}%` }} />
                </span>
                <span className="rc-n">
                  {fmtCount(e.entered)} of {fmtCount(e.sessions)}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      <Foot>
        <More to="/meic/attempts">Attempts</More>
      </Foot>
    </Card>
  );
}

/* --- the tab --------------------------------------------------------------------------- */

export function CostsBody({
  x,
  rules,
  arm,
  onArm,
  loading = false,
}: {
  x: MeicCostRecord;
  rules: MeicReportRules | null;
  arm: string | null;
  onArm: ((arm: string | null) => void) | null;
  /** `x` is the last arm's answer, while the one picked loads: only the lists of arms are true of both. */
  loading?: boolean;
}) {
  const { retired } = countedArms(x.arms);
  const colours = lineColours(x.arms.map((a) => ({ arm: a.arm, apart: a.group !== null || (a.retired && retired.length > 0) })));
  const colour = arm === null ? EVERY : (colours.get(arm) ?? EVERY);
  const shared = { x, arm, colour };
  if (loading && onArm === null) return <CardWait shape="page" />;
  const part = (question: string, body: ReactNode) => (
    <Section concept="income" tag={null} question={question}>
      {body}
    </Section>
  );
  const arms = part("Do costs decide it?", <ArmsCostCard x={x} colours={colours} picked={arm} />);
  if (loading)
    return (
      <>
        {part(
          "Where did the credit go?",
          <Card title="From credit to net" collapseKey="meic-costs-net" className="lv-12 ss-card" help={NET_HELP}>
            <div className="mr-two">
              <ArmRail x={{ ...x, needed: 0 }} colours={colours} picked={arm} onPick={onArm!} />
              <CardWait shape="chart" height="260px" />
            </div>
          </Card>,
        )}
        {arms}
      </>
    );
  return (
    <>
      {part("Where did the credit go?", <CreditCard {...shared} colours={colours} rules={rules} onPick={onArm} />)}
      {arms}
      {x.own.condors > 0 && part("Which condors cost the most?", <DragCard {...shared} />)}
      {part(
        "Does paper charge enough, and how often did it get in?",
        <>
          <CompareCard x={x} arm={arm} />
          <EntriesCard {...shared} colours={colours} />
        </>,
      )}
    </>
  );
}

export function MeicCostsTab(p: MeicHeadProps & { scope: MeicScope; onArm: (arm: string | null) => void; ready: boolean }) {
  const q = useRecord<MeicCostRecord>("cost-record", p.mode, p.scope, p.ready);
  const rules = useQuery<MeicReportRules>({
    queryKey: ["meic-report-rules", p.mode],
    queryFn: () => getJson<MeicReportRules>(`/api/meic/report/rules?mode=${p.mode}`),
    staleTime: 300_000,
  });
  const x = q.data;
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout">
      <Section concept="stand" tag={null} question="Which record is this?">
        <RecordHead p={p} stale={q.isError && x !== undefined} apart={x?.arms.some((a) => a.group === "control") ?? false} />
      </Section>
      {x === undefined ? (
        q.isError ? (
          <p className="ts-empty">the ledger could not be read: {why(q.error)}</p>
        ) : (
          <CardWait shape="page" />
        )
      ) : (
        <CostsBody
          x={x}
          rules={rules.data ?? null}
          arm={p.scope.profile}
          onArm={p.mode === "live" ? null : p.onArm}
          loading={q.isPlaceholderData}
        />
      )}
    </div>
  );
}
