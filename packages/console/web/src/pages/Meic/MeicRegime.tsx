/**
 * MEIC's regime cuts: whether the kind of market an arm enters in matters more than luck, where each arm
 * makes and loses money, and which of two kinds did better on the same days. Every figure is the module's
 * nightly file (`/api/meic/regime-cuts`); the words, the order and the scale of one condor are
 * `lib/meicRegime.ts`. Until an arm has enough sessions the tab says how far along each one is instead.
 */
import { useState, type ReactNode } from "react";
import {
  isAdvisedArm,
  meicSetApartGroup,
  regimeArmReadable,
  type RegimeArm,
  type RegimeCell,
  type RegimeCrossCell,
  type RegimeCrossTab,
  type RegimeCuts,
  type RegimeCutsPayload,
} from "@console/shared";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { useMarketHolidays, useRegimeCuts } from "../../lib/api";
import { etClock } from "../../lib/etTime";
import { fmtUsd } from "../../components/summary/kit";
import { fmtCount } from "../../lib/format";
import { meicArmHref } from "../../lib/meicArms";
import {
  armCuts,
  armNeeds,
  axisOf,
  beatsLuck,
  bucketWord,
  dimWords,
  marketsMet,
  orderBuckets,
  orderDims,
  pairRows,
  perCondor,
  pickArm,
  reads,
  seenAt,
  sessionAfter,
  type PairRow,
} from "../../lib/meicRegime";
import { stepDay } from "../../lib/stepDay";
import { Lead } from "../Live/PortfolioCards";
import { lineColours } from "./MeicArms";
import { Cash, Foot, IntegrityChip, More, SessionStep, columnShort, dayLabel, type MeicHeadProps } from "./SummarySlide";

const WRITE = "python -m cherrypick.meic.regime_cuts --write";
const armName = (arm: string) => (isAdvisedArm(arm) ? arm.slice(arm.indexOf(":") + 1) : arm);
const shortDay = (iso: string) => dayLabel(iso).replace(/^\w+, /, "");
const count = (n: number, one: string) => `${fmtCount(n)} ${one}${n === 1 ? "" : "s"}`;
const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const perTrade = (a: Pick<RegimeArm, "netPnl" | "trades">) =>
  a.netPnl === null || a.trades === 0 ? null : Math.round((a.netPnl / a.trades) * 100) / 100;
/** The writer's stamps are Eastern times already: "Dec 24, 4:40 PM" from the file's own clock. */
const stamp = (iso: string | null) => (iso === null || iso.length < 16 ? null : `${shortDay(iso.slice(0, 10))}, ${etClock(iso)}`);

function ArmKey({ arm, colours }: { arm: string; colours: Map<string, string> }) {
  return (
    <span className="fo-name at-name">
      <i className="fo-key" style={{ background: colours.get(arm) }} />
      <b>{armName(arm)}</b>
    </span>
  );
}

/* --- the head card --------------------------------------------------------------------- */

const HEAD_HELP: CardHelpContent = {
  title: "What this page reads",
  body: (
    <>
      <HelpSection title="One night's file">
        <p>
          MEIC sorts every paper condor by the kind of market it was entered in and writes the result each night at 16:40 ET. Pick a session
          to read that night&apos;s file. It covers every symbol, and live condors are not in it.
        </p>
      </HelpSection>
      <HelpSection title="Where it starts">
        <p>
          Only sessions since the last change to how MEIC trades or measures are counted together, so each such change starts the count
          over.
        </p>
      </HelpSection>
    </>
  ),
};

function RegimeHead({ p, payload, stale }: { p: MeicHeadProps; payload: RegimeCutsPayload | undefined; stale: boolean }) {
  const [open, setOpen] = useState(false);
  const nights = payload?.sessions ?? [];
  const latest = nights[nights.length - 1] ?? null;
  const head: MeicHeadProps = {
    ...p,
    sessions: p.day !== null && !nights.includes(p.day) ? [p.day, ...[...nights].reverse()] : [...nights].reverse(),
    onDayStep: (delta) => {
      const from = p.day ?? latest;
      if (from === null) return;
      const next = stepDay(nights, from, latest, delta);
      if (next !== from) p.onDay(next === latest ? null : next);
    },
  };
  const behind = payload?.status === "ok" ? payload.stale : null;
  return (
    <Card
      title="MEIC"
      collapseKey="meic-regime-head"
      className="is-head lv-12 mt-head"
      help={HEAD_HELP}
      controls={
        <span className="mt-day">
          <SessionStep p={head} latest={latest} />
        </span>
      }
      warnings={
        <>
          {stale && (
            <WarnChip label="not refreshed" title="The last read failed">
              <p>These figures are from the read before it. The page keeps trying.</p>
            </WarnChip>
          )}
          {behind !== null && p.day === null && (
            <WarnChip label="behind" title="The file is older than the ledger">
              <p>
                This file is for {dayLabel(behind.artifactSession)} and the ledger holds {dayLabel(behind.latestSession)}. It is written at
                16:40 ET.
              </p>
            </WarnChip>
          )}
          <span className="chip">paper only</span>
          <IntegrityChip p={p} open={open} onToggle={() => setOpen((v) => !v)} />
        </>
      }
    >
      {open ? <div className="mt-integrity-body">{p.integrity}</div> : null}
    </Card>
  );
}

/* --- more than luck --------------------------------------------------------------------- */

const LUCK_HELP: CardHelpContent = {
  title: "More than luck?",
  body: (
    <>
      <HelpSection title="A same-day comparison">
        <p>
          Two kinds of market that an arm entered in on the same days, compared a condor at a time. A kind that did better on nearly every
          shared day stands out: a gap that lopsided would come up by luck less than one time in ten.
        </p>
      </HelpSection>
      <HelpSection title="By luck">
        <p>
          With many comparisons some stand out for no reason, up to one in ten. Unless clearly more do, the kind of market has not been
          shown to matter. Every arm&apos;s comparisons are counted here, the control arm&apos;s and past studies&apos; included. They share
          the same sessions, so this is a rough guide.
        </p>
      </HelpSection>
    </>
  ),
};

export function LuckCard({ cuts }: { cuts: RegimeCuts }) {
  const m = cuts.multiplicity;
  const own = cuts.arms.filter((a) => meicSetApartGroup(a.arm) === null);
  const beats = m === null ? null : beatsLuck(m);
  const chance = m?.pairedExpectedByChance ?? null;
  const most = m === null ? 1 : Math.max(m.pairedBelowAlpha, chance ?? 0, 1) * 1.6;
  const facts: Array<[string, ReactNode]> = [
    ["Rules unchanged since", cuts.era.start === null ? "the first condor" : shortDay(cuts.era.start)],
    ["Sessions", fmtCount(Math.max(0, ...cuts.arms.map((a) => a.sessions)))],
    ["Arms with enough to read", `${fmtCount(own.filter(regimeArmReadable).length)} of ${fmtCount(own.length)}`],
    ["Sessions an arm needs", cuts.minEffectiveN === null ? "–" : fmtCount(cuts.minEffectiveN)],
    ["Worked out", stamp(cuts.generatedAt) ?? "–"],
  ];
  return (
    <Card
      title="More than luck?"
      collapseKey="meic-regime-luck"
      className="lv-12 ss-card"
      help={LUCK_HELP}
      warnings={
        beats === null ? undefined : beats ? (
          <span className="chip chip-ok">more than luck</span>
        ) : (
          <span className="chip chip-warn">no more than luck</span>
        )
      }
    >
      <div className="at-two">
        {m === null || m.pairedTests === 0 ? (
          <div className="po-none">
            <b>Nothing to compare yet</b>
            <p>
              {m === null
                ? "Files written before Sep 28 hold no same-day comparisons."
                : "No arm has entered in two kinds of market on enough of the same days."}
            </p>
          </div>
        ) : (
          <div>
            <Lead value={`${fmtCount(m.pairedBelowAlpha)} of ${fmtCount(m.pairedTests)}`} unit="same-day comparisons stand out">
              {chance === null ? null : `about ${fmtCount(Math.round(chance))} would by luck alone`}
            </Lead>
            <dl className="rg-luck">
              {(
                [
                  ["Found", m.pairedBelowAlpha, "is-found"],
                  ["By luck", chance, ""],
                ] as const
              ).map(([label, v, cls]) =>
                v === null ? null : (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd>
                      <i className={cls} style={{ width: `${((v / most) * 100).toFixed(1)}%` }} />
                    </dd>
                    <dd>{v}</dd>
                  </div>
                ),
              )}
            </dl>
          </div>
        )}
        <Facts rows={facts} />
      </div>
      <Foot>
        <More to="/meic/changes">Changes</More>
      </Foot>
    </Card>
  );
}

function Facts({ rows }: { rows: Array<[string, ReactNode]> }) {
  return (
    <dl className="lt-sums mt-sums rg-facts">
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/* --- one arm in each kind of market ----------------------------------------------------- */

const KINDS_HELP: CardHelpContent = {
  title: "Each kind of market",
  body: (
    <>
      <HelpSection title="A row">
        <p>
          The arm&apos;s condors entered while the market read that way: the sessions they came from, and their net per condor after every
          cost. Hold the pointer on a row for its condors, win rate and the values it covers.
        </p>
      </HelpSection>
      <HelpSection title="The bar">
        <p>
          The 90% range of that net, taken between sessions. It is green or red only where the whole range is on one side of zero; gray
          means the sign cannot be told yet. A bar that meets the edge runs past it. A handful of sessions that all won gives a short bar,
          which says nothing of the bad day that has not come yet, so read the sessions beside it.
        </p>
      </HelpSection>
      <HelpSection title="Tags">
        <p>
          <b>now</b> is where the market sat at the last reading of that session. <b>fragile</b> is a row that one session decides: it holds
          two fifths of the money, or leaving it out changes the sign.
        </p>
      </HelpSection>
      <HelpSection title="The grid">
        <p>
          Two cuts at once, since one can hide behind the other. Its colors are the net per condor alone, with no range behind them, so read
          the sessions first.
        </p>
      </HelpSection>
    </>
  ),
};

type Cell = RegimeCell | RegimeCrossCell;

function cellSaid(c: Cell, seen: string | null = null): string {
  const iv = perCondor(c);
  const h = c.history;
  return [
    `${count(c.trades, "condor")} in ${count(c.sessions, "session")}`,
    c.avgPnl === null ? null : `net per condor ${fmtUsd(c.avgPnl)}`,
    c.thin ? "too few sessions to read" : iv === null ? null : `90% range ${fmtUsd(iv[0])} to ${fmtUsd(iv[1])}`,
    c.winRate === null ? null : `won ${String(Math.round(c.winRate * 100))}%`,
    c.fragile === true ? "one session decides it" : null,
    h !== null && h.signChanges > 0
      ? `its net changed sign ${count(h.signChanges, "time")} over the last ${count(h.snapshots, "file")}`
      : null,
    seen === null ? null : `seen at ${seen}`,
  ]
    .filter((s) => s !== null)
    .join(", ");
}

function KindRow({ dim, c, axis, now }: { dim: string; c: RegimeCell; axis: number; now: boolean }) {
  const iv = perCondor(c);
  const read = reads(c);
  const at = (v: number) => ((Math.max(-axis, Math.min(axis, v)) + axis) / (2 * axis)) * 100;
  const said = cellSaid(c, seenAt(dim, c));
  return (
    <li className={c.thin ? "is-thin" : undefined} title={said}>
      <span className="rg-kind">
        {bucketWord(dim, c.bucket)}
        {now && <span className="chip rg-now">now</span>}
        {c.fragile === true && <span className="chip chip-warn">fragile</span>}
      </span>
      <span className="rg-n">{fmtCount(c.sessions)}</span>
      <span className="rg-line" role="img" aria-label={`${bucketWord(dim, c.bucket)}: ${said}`}>
        <i className="rg-zero" />
        {read !== null && iv !== null && (
          <i
            className={`rg-range ${read === "up" ? "is-worthless" : read === "down" ? "is-stopped" : ""}`}
            style={{ left: `${((at(iv[0]) + at(iv[1])) / 2).toFixed(2)}%`, width: `${(at(iv[1]) - at(iv[0])).toFixed(2)}%` }}
          />
        )}
        {!c.thin && c.avgPnl !== null && <i className="rg-mark" style={{ left: `${at(c.avgPnl).toFixed(2)}%` }} />}
      </span>
      <b className="rg-net">{c.thin ? <span className="muted">too few</span> : <Cash v={c.avgPnl} />}</b>
    </li>
  );
}

function Kinds({ cuts, arm, dims }: { cuts: RegimeCuts; arm: RegimeArm; dims: string[] }) {
  const axis = axisOf(dims.flatMap((d) => arm.dimensions[d]!.buckets));
  return (
    <div className="rg-kinds">
      <div className="rg-dim rg-head">
        <b>{armName(arm.arm)}</b>
        <div className="rg-cols">
          <span>Market at entry</span>
          <span>Sessions</span>
          <span />
          <span>Net per condor</span>
        </div>
      </div>
      {dims.map((dim) => {
        const cells = new Map(arm.dimensions[dim]!.buckets.map((c) => [c.bucket, c]));
        const words = dimWords(dim);
        return (
          <div className="rg-dim" key={dim}>
            <h4>
              {words.name}
              {words.sub !== "" && <small>{words.sub}</small>}
            </h4>
            <ul>
              {orderBuckets(dim, [...cells.keys()]).map((b) => (
                <KindRow key={b} dim={dim} c={cells.get(b)!} axis={axis} now={cuts.today?.buckets[dim] === b} />
              ))}
            </ul>
          </div>
        );
      })}
      <div className="rg-dim rg-axis" aria-hidden="true">
        <span />
        <div className="rg-cols">
          <span>
            {[-1, 0, 1].map((k) => (
              <em key={k} style={{ left: `${String((k + 1) * 50)}%` }}>
                {k === 0 ? "0" : columnShort(k * axis, 3)}
              </em>
            ))}
          </span>
        </div>
      </div>
      <ul className="mt-legend rg-legend">
        <li>
          <i className="is-worthless" />
          made money
        </li>
        <li>
          <i className="is-stopped" />
          lost money
        </li>
        <li>
          <i className="rg-gray" />
          can&apos;t tell, the 90% range holds zero
        </li>
      </ul>
    </div>
  );
}

/** Two cuts at once, for one arm. The color is the net per condor, stronger the further from zero. */
export function KindGrid({ tab, arm }: { tab: RegimeCrossTab; arm: RegimeArm }) {
  const cells = tab.arms.find((a) => a.arm === arm.arm)?.cells.filter((c) => c.trades > 0) ?? [];
  const [down, across] = tab.dims;
  if (cells.length === 0 || down === undefined || across === undefined) return null;
  const keys = (i: number, dim: string) => orderBuckets(dim, [...new Set(cells.map((c) => c.buckets[i]!))]);
  const cols = keys(1, across);
  // Against the arm's other figures too: a lone small square is not the strongest color there is.
  const figures = [...cells, ...Object.values(arm.dimensions).flatMap((d) => d.buckets)];
  const most = Math.max(1, ...figures.filter((c) => !c.thin).map((c) => Math.abs(c.avgPnl ?? 0)));
  return (
    <div className="rg-cross">
      <h4>
        {dimWords(down).name}, by the {dimWords(across).name.toLowerCase()}
      </h4>
      <table>
        <thead>
          <tr>
            <td />
            {cols.map((c) => (
              <th key={c} scope="col">
                {bucketWord(across, c)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {keys(0, down).map((r) => (
            <tr key={r}>
              <th scope="row">{bucketWord(down, r)}</th>
              {cols.map((col) => {
                const c = cells.find((x) => x.buckets[0] === r && x.buckets[1] === col);
                if (c === undefined) return <td key={col} className="is-none" />;
                if (c.thin)
                  return (
                    <td key={col} className="at-gap" title={cellSaid(c)}>
                      <span>too few</span>
                      <small>{count(c.sessions, "session")}</small>
                    </td>
                  );
                const v = c.avgPnl;
                const mix = v === null ? 0 : Math.round(14 + (Math.abs(v) / most) * 46);
                return (
                  <td
                    key={col}
                    title={cellSaid(c)}
                    style={{
                      background: `color-mix(in srgb, var(${(v ?? 0) < 0 ? "--mt-neg" : "--mt-pos"}) ${String(mix)}%, transparent)`,
                    }}
                  >
                    <b>{v === null ? "n/r" : columnShort(v, 1)}</b>
                    <small>{count(c.sessions, "session")}</small>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <ul className="mt-legend rg-legend">
        <li>
          <i className="is-worthless" />
          made money a condor
        </li>
        <li>
          <i className="is-stopped" />
          lost
        </li>
        <li>
          <i className="at-gap" />
          too few sessions
        </li>
      </ul>
    </div>
  );
}

export function KindsCard({
  cuts,
  arm,
  colours,
  onArm,
}: {
  cuts: RegimeCuts;
  arm: RegimeArm;
  colours: Map<string, string>;
  onArm: (arm: string) => void;
}) {
  const [all, setAll] = useState(false);
  const group = (a: RegimeArm) => meicSetApartGroup(a.arm);
  const studies = cuts.arms.filter((a) => group(a) === "advised");
  const rank = (a: RegimeArm) => (group(a) === null ? 0 : group(a) === "control" ? 1 : 2);
  const shown = cuts.arms
    .filter((a) => group(a) !== "advised" || all || a.arm === arm.arm)
    .sort((a, b) => rank(a) - rank(b) || b.sessions - a.sessions || b.trades - a.trades || a.arm.localeCompare(b.arm));
  const { read, flat, weak } = armCuts(arm);
  const need = armNeeds(arm);
  const words = (keys: string[]) => keys.map((k) => dimWords(k).name).join(", ");
  const now = stamp(cuts.today?.at ?? null);
  return (
    <Card
      title="Each kind of market, for one arm"
      collapseKey="meic-regime-kinds"
      className="lv-12 ss-card"
      help={KINDS_HELP}
      warnings={
        <>
          {read.length > 0 && weak.length > 0 && (
            <WarnChip tone="plain" label={`${count(weak.length, "cut")} too early`} title="Too few sessions yet">
              <p>{words(weak)}.</p>
            </WarnChip>
          )}
          {flat.length > 0 && (
            <WarnChip tone="plain" label={`${count(flat.length, "cut")} never changed`} title="Nothing to set it against">
              <p>Every one of the arm&apos;s sessions fell in one kind: {words(flat)}.</p>
            </WarnChip>
          )}
          {now !== null && read.length > 0 && <span className="chip">now: {now}</span>}
        </>
      }
    >
      <div className="rg-two">
        <div>
          <div className="at-row at-head rg-arm">
            <span>Arm</span>
            <span>Sessions</span>
            <span>Net per condor</span>
          </div>
          <ul className="at-rows">
            {shown.map((a) => {
              const more = armNeeds(a);
              return (
                <li key={a.arm} className={group(a) === null ? undefined : "is-apart"}>
                  <button type="button" className="at-row rg-arm" aria-pressed={a.arm === arm.arm} onClick={() => onArm(a.arm)}>
                    <ArmKey arm={a.arm} colours={colours} />
                    <span className="rg-n">{fmtCount(a.sessions)}</span>
                    <span className="rg-net">
                      {more === 0 ? (
                        <Cash v={perTrade(a)} />
                      ) : (
                        <span className="muted">{more === null ? "too few" : `${fmtCount(more)} more`}</span>
                      )}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
          {read.length > 0 && cuts.crossTabs.map((t) => <KindGrid key={t.dims.join("-")} tab={t} arm={arm} />)}
        </div>
        {read.length > 0 ? (
          <Kinds cuts={cuts} arm={arm} dims={read} />
        ) : (
          <div className="po-none">
            <b>
              {need !== null && need > 0
                ? `${count(need, "more session")} for ${armName(arm.arm)}`
                : `Nothing to read for ${armName(arm.arm)}`}
            </b>
            <p>
              {need === 0
                ? "Every one of its sessions fell in one kind of market, so there is nothing to set it against."
                : `It has traded ${count(arm.sessions, "session")} since the count began, too few to tell one kind of market from another.`}
            </p>
          </div>
        )}
      </div>
      <Foot>
        {studies.length > 0 && (
          <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
            {all ? "Hide past studies" : `${fmtCount(studies.length)} past ${studies.length === 1 ? "study" : "studies"}`}
          </button>
        )}
        <More to={meicArmHref(arm.arm)}>{armName(arm.arm)}&apos;s own page</More>
        <More to="/meic/history">Closed trades</More>
      </Foot>
    </Card>
  );
}

/* --- the same days ---------------------------------------------------------------------- */

const PAIRS_HELP: CardHelpContent = {
  title: "Two kinds of market, same days",
  body: (
    <>
      <HelpSection title="Why the same days">
        <p>
          A kind of market can look good only because it came up on good days. Here both kinds were entered in on the same sessions, so the
          day is the same for both.
        </p>
      </HelpSection>
      <HelpSection title="The columns">
        <p>
          The days the first kind did better, out of the days one of them did; its average gain a condor over the other on those days; and
          how often luck alone would give a split that lopsided, from 0 to 1. Under 0.10 stands out.
        </p>
      </HelpSection>
    </>
  ),
};
const PAIRS = 6;

export function PairsCard({ arm, alpha }: { arm: RegimeArm; alpha: number | null }) {
  const [all, setAll] = useState(false);
  const rows = pairRows(arm);
  const hit = (r: PairRow) => alpha !== null && r.p !== null && r.p < alpha;
  const hits = rows.filter(hit).length;
  const more = rows.length - PAIRS;
  return (
    <Card
      title="Two kinds of market, same days"
      collapseKey="meic-regime-pairs"
      className="lv-12 ss-card"
      help={PAIRS_HELP}
      warnings={
        rows.length === 0 ? undefined : (
          <>
            <span className="chip">{armName(arm.arm)}</span>
            {alpha !== null && (
              <span className="chip">
                {fmtCount(hits)} of {fmtCount(rows.length)} {hits === 1 ? "stands" : "stand"} out
              </span>
            )}
          </>
        )
      }
    >
      {rows.length === 0 ? (
        <p className="ts-empty">{armName(arm.arm)} has not entered in two kinds of market on enough of the same days</p>
      ) : (
        <>
          <div className="at-row at-head rg-pair">
            <span>The kind that did better first</span>
            <span>Days it did better</span>
            <span />
            <span>A condor</span>
            <span className="rg-p">By luck</span>
          </div>
          <ul className="at-rows">
            {(all ? rows : rows.slice(0, PAIRS)).map((r) => (
              <li key={`${r.dim}-${r.better}-${r.other}`}>
                <div className="at-row rg-pair is-still">
                  <span className="rg-names">
                    <span>
                      <b>{bucketWord(r.dim, r.better)}</b> vs {bucketWord(r.dim, r.other)}
                    </span>
                    <small>{dimWords(r.dim).name}</small>
                  </span>
                  <span className="mt-stack">
                    {r.wins > 0 && <i className={hit(r) ? "rg-win is-hit" : "rg-win"} style={{ flexGrow: r.wins }} />}
                    {r.losses > 0 && <i className="rg-loss" style={{ flexGrow: r.losses }} />}
                  </span>
                  <span className="rg-n">
                    {fmtCount(r.wins)} of {fmtCount(r.wins + r.losses)}
                  </span>
                  <b className="rg-net">
                    <Cash v={r.diff} />
                  </b>
                  <span className="rg-p">{r.p === null ? "–" : r.p.toFixed(2)}</span>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
      <Foot>
        {more > 0 && (
          <button type="button" className="pf-more" aria-expanded={all} onClick={() => setAll((v) => !v)}>
            {all ? "Fewer pairs" : `${fmtCount(more)} more ${more === 1 ? "pair" : "pairs"}`}
          </button>
        )}
      </Foot>
    </Card>
  );
}

/* --- before anything can be read --------------------------------------------------------- */

const EARLY_HELP: CardHelpContent = {
  title: "Sessions so far",
  body: (
    <>
      <HelpSection title="Why it waits">
        <p>
          Condors entered the same day share a market, so the sessions are what count, not the condors. The module reads no cut for an arm
          until it has enough of them.
        </p>
      </HelpSection>
      <HelpSection title="Why it started over">
        <p>
          Results from before and after a change to how MEIC trades or measures are not added together. Earlier files keep what they said,
          under the rules of their time.
        </p>
      </HelpSection>
    </>
  ),
};

function Pips({ n, of, label }: { n: number; of: number; label: string }) {
  return (
    <span className="rg-pips" role="img" aria-label={label}>
      {Array.from({ length: of }, (_, i) => (
        <i key={i} className={i < n ? "is-on" : undefined} />
      ))}
    </span>
  );
}

export function EarlyCard({
  cuts,
  lastReadable,
  colours,
  off,
  onDay,
}: {
  cuts: RegimeCuts;
  lastReadable: string | null;
  colours: Map<string, string>;
  /** Days that give no session (holidays and half days); null until known, when no date is given. */
  off: ReadonlySet<string> | null;
  onDay: (day: string) => void;
}) {
  const own = cuts.arms.filter((a) => meicSetApartGroup(a.arm) !== "advised");
  const rows = [...own].sort(
    (a, b) =>
      Number(meicSetApartGroup(a.arm) !== null) - Number(meicSetApartGroup(b.arm) !== null) ||
      b.sessions - a.sessions ||
      a.arm.localeCompare(b.arm),
  );
  const needs = cuts.arms.flatMap((a) => armNeeds(a) ?? []);
  const first = needs.length === 0 ? null : Math.min(...needs);
  const goal = cuts.minEffectiveN;
  const b = cuts.era.boundingBreak;
  const facts: Array<[string, ReactNode]> = [["Counting since", cuts.era.start === null ? "the first condor" : shortDay(cuts.era.start)]];
  if (b !== null) facts.push(["What restarted it", <span title={b.reason ?? undefined}>{upper(b.kind.replace(/_/g, " "))}</span>]);
  if (lastReadable !== null)
    facts.push([
      "Last file that could be read",
      <button type="button" className="pf-more" onClick={() => onDay(lastReadable)}>
        {shortDay(lastReadable)} <span aria-hidden="true">›</span>
      </button>,
    ]);
  return (
    <Card
      title="Sessions so far"
      collapseKey="meic-regime-early"
      className="lv-12 ss-card"
      help={EARLY_HELP}
      warnings={<span className="chip chip-warn">too early to read</span>}
    >
      <div className="at-two">
        <div>
          <Lead
            value={first === null ? "Too few" : `${fmtCount(first)} more`}
            unit={first === 1 ? "session to the first reading" : "sessions to the first reading"}
          >
            {first === null || off === null || cuts.session === null
              ? null
              : `about ${shortDay(sessionAfter(cuts.session, first, off))}, if an arm trades every full day`}
          </Lead>
          <Facts rows={facts} />
        </div>
        <ul className="at-rows">
          {rows.map((a) => {
            const need = armNeeds(a);
            const have = goal === null || need === null ? a.sessions : Math.max(0, goal - need);
            return (
              <li key={a.arm} className={meicSetApartGroup(a.arm) === null ? undefined : "is-apart"}>
                <div className="at-row rg-so-far is-still">
                  <ArmKey arm={a.arm} colours={colours} />
                  {goal === null ? (
                    <span />
                  ) : (
                    <Pips n={have} of={goal} label={`${a.arm}: ${fmtCount(have)} of ${count(goal, "session")}`} />
                  )}
                  <span className="rg-n">{goal === null ? fmtCount(have) : `${fmtCount(have)} of ${fmtCount(goal)}`}</span>
                </div>
              </li>
            );
          })}
        </ul>
      </div>
      <Foot>
        <More to="/meic/changes">Changes</More>
      </Foot>
    </Card>
  );
}

const MET_HELP: CardHelpContent = {
  title: "Markets met so far",
  body: (
    <HelpSection title="The counts">
      <p>
        Sessions in which at least one condor was entered while the market read that way, from the arm that has the most of them. A market
        moves during the day, so one session can count in more than one row. A row that stays empty cannot be compared, however many
        sessions go by.
      </p>
    </HelpSection>
  ),
};

export function MetCard({ cuts }: { cuts: RegimeCuts }) {
  const most = Math.max(1, ...cuts.arms.map((a) => a.sessions));
  return (
    <Card title="Markets met so far" collapseKey="meic-regime-met" className="lv-12 ss-card" help={MET_HELP}>
      <div className="rg-met">
        {marketsMet(cuts).map((d) => (
          <div key={d.dim}>
            <h4>{dimWords(d.dim).name}</h4>
            {d.buckets.map((b) => (
              <div key={b.bucket} className={b.sessions === 0 ? "rg-met-row is-none" : "rg-met-row"}>
                <span>{bucketWord(d.dim, b.bucket)}</span>
                <Pips n={b.sessions} of={most} label={count(b.sessions, "session")} />
                <span className="rg-n">{b.sessions === 0 ? "–" : fmtCount(b.sessions)}</span>
              </div>
            ))}
          </div>
        ))}
      </div>
    </Card>
  );
}

/* --- the tab ----------------------------------------------------------------------------- */

export function RegimeBody({
  payload,
  arm,
  onArm,
  onDay,
  off = null,
}: {
  payload: Extract<RegimeCutsPayload, { status: "ok" }>;
  arm: string | null;
  onArm: (arm: string) => void;
  onDay: (day: string) => void;
  off?: ReadonlySet<string> | null;
}) {
  const { cuts, lastReadable } = payload;
  const colours = lineColours(cuts.arms.map((a) => ({ arm: a.arm, apart: meicSetApartGroup(a.arm) !== null })));
  const picked = pickArm(cuts.arms, arm);
  if (picked === null || !cuts.arms.some(regimeArmReadable))
    return (
      <>
        <Section concept="stand" tag={null} question="When can this be read?">
          <EarlyCard cuts={cuts} lastReadable={lastReadable} colours={colours} off={off} onDay={onDay} />
        </Section>
        <Section concept="hist" tag={null} question="Which markets has it met?">
          <MetCard cuts={cuts} />
        </Section>
      </>
    );
  return (
    <>
      <Section concept="edge" tag={null} question="Does the kind of market matter?">
        <LuckCard cuts={cuts} />
      </Section>
      <Section concept="stand" tag={null} question="Where does each arm make or lose money?">
        <KindsCard cuts={cuts} arm={picked} colours={colours} onArm={onArm} />
      </Section>
      {regimeArmReadable(picked) && (
        <Section concept="hist" tag={null} question="Is it the market, or just the day?">
          <PairsCard key={picked.arm} arm={picked} alpha={cuts.multiplicity?.pairedAlpha ?? null} />
        </Section>
      )}
    </>
  );
}

/** A night with no file, or one that cannot be read: two different things, and neither is an empty result. */
export function NoFile({ payload, day }: { payload: Exclude<RegimeCutsPayload, { status: "ok" }>; day: string | null }) {
  const absent = payload.status === "absent";
  return (
    <Section concept="stand" tag={null} question="Is there a file to read?">
      <Card title={absent ? "No file" : "The file could not be read"} className="lv-12 ss-card">
        <div className="po-none">
          <b>
            {absent
              ? day === null
                ? "Nothing written yet"
                : `Nothing was written for ${dayLabel(day)}`
              : "This is a failure, not an empty night"}
          </b>
          <p>
            {absent ? "MEIC writes one each trading day at 16:40 ET. " : `${payload.error}. `}
            To write {day === null ? "it" : "that one"} by hand:{" "}
            <code>
              {WRITE}
              {day === null ? "" : ` --session ${day}`}
            </code>
          </p>
        </div>
      </Card>
    </Section>
  );
}

export function MeicRegimeTab(
  p: MeicHeadProps & {
    /** The arm the page is on, and null with `onArm` null where the page's own arms are the live ledger's. */
    arm: string | null;
    onArm: ((arm: string) => void) | null;
  },
) {
  const [own, setOwn] = useState<string | null>(null);
  const q = useRegimeCuts("meic", p.day);
  const cal = useMarketHolidays();
  // The last night's file stands in while another loads; under the new night's name it would be wrong.
  const data = q.isPlaceholderData ? undefined : q.data;
  const off = cal.data === undefined || cal.data.holidays.length === 0 ? null : new Set([...cal.data.holidays, ...cal.data.earlyCloses]);
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout">
      <Section concept="stand" tag={null} question="Which night's cut is this?">
        <RegimeHead p={p} payload={q.data} stale={q.isError && data !== undefined} />
      </Section>
      {data === undefined ? (
        q.isError ? (
          <p className="ts-empty">the file could not be read: {q.error instanceof Error ? q.error.message : "unknown error"}</p>
        ) : (
          <CardWait shape="page" />
        )
      ) : data.status === "ok" ? (
        <RegimeBody payload={data} arm={p.onArm === null ? own : p.arm} onArm={p.onArm ?? setOwn} onDay={p.onDay} off={off} />
      ) : (
        <NoFile payload={data} day={p.day} />
      )}
    </div>
  );
}
