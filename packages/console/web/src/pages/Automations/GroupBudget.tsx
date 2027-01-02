/** One group's money, cap and limits: fixed once the group has run, until a change is asked for from the next
 *  trading day. The amounts it suggests are the module's and the backtest package's; one is staged only by a press. */
import { useState } from "react";
import type { AutomationsGroupUnit, GroupSpec, GroupsEditGroup } from "@console/shared";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { WarnChip } from "../../components/WarnChip";
import { useGroupBudget } from "../../lib/api";
import { fmtFrac, plural } from "../../lib/format";
import { Legend, Rows, help, shortDay } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Foot } from "../Meic/SummarySlide";
import { Box, Field, NumberBox, amount, dollars, type ReadState } from "./groupParts";
import { LIMIT_KEYS, limitCount, limitName, limitValue, limitsMoved, money, pendingWords, useGroupWords } from "./groupLimits";

/** What each field means, in the card's help and on its label. */
export const ABOUT = {
  money: "What the group's results are read against, and what an automation sized by a percent sizes from.",
  cap: "The most its automations together may have at risk at once, each open trade's largest loss added up. An entry that would go over is cut to fit, or skipped.",
  share:
    "One automation's part of the money and the cap, at most 100 percent in all. Without one it has only the group's cap, first come, first served.",
  start: "The first day the group may enter. Blank: as soon as it is on.",
} as const;

const HELP = help("Budget and limits", [
  ["Money", ABOUT.money],
  ["Risk cap", ABOUT.cap],
  ["Share of the cap", ABOUT.share],
  ["Limits", "Entries a day, most open and same bet hold for the whole group. An entry one of them stops is skipped."],
  ["Once it has run", "Each day keeps the budget it ran on, so a change starts on the next trading day and the days before keep theirs."],
  ["Most at risk in a day", "Every trade open at any time that day, added up, so it can be above what was held at one moment."],
]);

const sameShares = (a: GroupSpec["shares"], b: GroupSpec["shares"]): boolean => JSON.stringify(a ?? {}) === JSON.stringify(b ?? {});

/** The amounts the members' pinned backtests give, and what they rest on. */
function FromBacktests({ name, spec, onChange }: { name: string; spec: GroupSpec; onChange: (next: GroupSpec) => void }) {
  const q = useGroupBudget(name);
  const d = q.data;
  if (q.isLoading) return <CardWait shape="lines" rows={2} />;
  if (q.error || d === undefined || d.error !== null) return <p>Could not be read. {d?.error ?? ""}</p>;
  if (d.missing.length > 0)
    return (
      <p>
        Not yet: {plural(d.missing.length, "automation")} {d.missing.length === 1 ? "has" : "have"} no pinned backtest (
        {d.missing.slice(0, 6).join(", ")}
        {d.missing.length > 6 ? ` and ${d.missing.length - 6} more` : ""}).
      </p>
    );
  if (d.withheld) return <p>Not shown while results built on licensed data are hidden.</p>;
  const r = d.reading;
  if (r === null || r.max_risk === undefined || r.shares === undefined) return <p>None: {r?.why ?? "no figure"}.</p>;
  const [cap, shares] = [r.max_risk, r.shares];
  const cut = Object.entries(r.cut ?? {});
  const unshared = r.unshared ?? [];
  const thin = (r.members ?? []).some((m) => m.trades < 20);
  return (
    <>
      <p>
        <b>Risk cap {money(cap)}.</b> The most they held at once over {r.sessions} days
        {r.overlap ? `, ${shortDay(r.overlap[0])} to ${shortDay(r.overlap[1])}` : ""}, so it would have stopped nothing they entered.
      </p>
      <p>
        <b>Shares:</b>{" "}
        {Object.entries(shares)
          .map(([n, v]) => `${n} ${v}%`)
          .join(", ")}
        .
      </p>
      {r.scaled && (
        <p>
          Their highest days differ, so the shares are scaled to fit 100 percent.
          {cut.length > 0 && ` With them, ${cut.map(([n, c]) => `${n} would have been cut on ${plural(c, "day")}`).join(", ")}.`}
        </p>
      )}
      {unshared.length > 0 && <p>No share for {unshared.join(", ")}: nothing was held in the backtest.</p>}
      {r.drawdown !== undefined && (
        <p>
          <b>Worst fall {money(r.drawdown)}</b> over those days. The money would have had to absorb it.
        </p>
      )}
      <p>
        {(r.members ?? []).map((m) => `${m.name}: ${plural(m.trades, "trade")}`).join(", ")}
        {r.licensed ? ", on licensed data" : ""}.{thin && " Fewer than 20 trades is thin: a starting point only."}
      </p>
      <div className="pk-buttons">
        {spec.max_risk !== cap && (
          <button type="button" className="btn" onClick={() => onChange({ ...spec, max_risk: cap })}>
            Use the cap
          </button>
        )}
        {!sameShares(spec.shares, shares) && (
          <button type="button" className="btn" onClick={() => onChange({ ...spec, max_risk: spec.max_risk ?? cap, shares })}>
            Use the shares
          </button>
        )}
      </div>
    </>
  );
}

function SuggestedBox({
  name,
  spec,
  info,
  onChange,
  onClose,
}: {
  name: string;
  spec: GroupSpec;
  info: GroupsEditGroup;
  onChange: (next: GroupSpec) => void;
  onClose: () => void;
}) {
  const s = info.suggested;
  const unknown = (s?.members ?? []).filter((m) => m.risk === null);
  return (
    <Box kick={name} title="Suggested amounts" onClose={onClose}>
      <h4>From their own sizes</h4>
      {s === undefined || s.members.length === 0 ? (
        <p>None: it has no automation to count.</p>
      ) : s.allocation === null ? (
        <p>None: {unknown.map((m) => `${m.name} (${m.why ?? "no limit to its loss"})`).join(", ")}.</p>
      ) : (
        <>
          <p>
            <b>Money {money(s.allocation)}.</b> The most its {plural(s.members.length, "automation")} can have at risk at once, from their
            own sizes and strikes.
          </p>
          <Rows rows={s.members.map((m) => ({ id: m.name, label: m.name, value: m.risk === null ? "–" : money(m.risk) }))} />
          {spec.allocation !== s.allocation && (
            <div className="pk-buttons">
              <button type="button" className="btn" onClick={() => onChange({ ...spec, allocation: s.allocation! })}>
                Use {money(s.allocation)}
              </button>
            </div>
          )}
        </>
      )}
      <h4>From their backtests</h4>
      <FromBacktests name={name} spec={spec} onChange={onChange} />
    </Box>
  );
}

/** The most the group held at risk in a day, set against the cap that day had, and a cap that is staged. */
function Held({
  unit,
  state,
  cap,
  moved,
}: {
  unit: AutomationsGroupUnit | undefined;
  state: ReadState;
  cap: number | undefined;
  moved: boolean;
}) {
  const r = unit?.risk ?? null;
  if (state !== "ready" || r === null) return null;
  const then = r.cap;
  const at = moved && cap !== undefined && then !== null && cap <= then ? (100 * cap) / then : null;
  return (
    <>
      <Lead value={dollars(r.peak)} unit="most at risk in a day">
        on {shortDay(r.session)}
        {then === null
          ? ", with no cap"
          : `, ${fmtFrac(r.of_cap, 0)} of ${unit?.max_risk === then ? "its" : "the"} ${dollars(then)} cap${unit?.max_risk === then ? "" : " it had then"}`}
      </Lead>
      {then === null ? null : (
        <>
          <div className="ag-held" role="img" aria-label={`${dollars(r.peak)} of a ${dollars(then)} cap`}>
            <i className={(r.of_cap ?? 0) > 1 ? "is-over" : undefined} style={{ width: `${Math.min(100, (r.of_cap ?? 0) * 100)}%` }} />
            {at === null ? null : <em style={{ left: `${at}%` }} />}
          </div>
          <Legend
            items={[
              ...((r.of_cap ?? 0) > 1
                ? [["ag-key is-over", "most it held in one day, over the cap"] as [string, string]]
                : [
                    ["ag-key is-held", "most it held in one day"] as [string, string],
                    ["ag-key is-room", "room left under the cap"] as [string, string],
                  ]),
              ...(at === null ? [] : [["ag-key is-new", `new cap, ${money(cap)}`] as [string, string]]),
            ]}
          />
        </>
      )}
    </>
  );
}

export function GroupBudget({
  name,
  spec,
  was,
  info,
  unit,
  state,
  nextSession,
  onChange,
}: {
  name: string;
  spec: GroupSpec;
  /** As saved; undefined for a group not saved yet. */
  was: GroupSpec | undefined;
  info: GroupsEditGroup | undefined;
  unit: AutomationsGroupUnit | undefined;
  state: ReadState;
  nextSession: string;
  onChange: (next: GroupSpec) => void;
}) {
  const [unlocked, setUnlocked] = useState(false);
  const [box, setBox] = useState(false);
  const words = useGroupWords().limits;
  const dated = info?.budget?.dated === true;
  const waiting = info?.budget?.pending ?? null;
  const today = info?.budget?.today;
  const moved =
    was !== undefined &&
    (was.allocation !== spec.allocation ||
      was.max_risk !== spec.max_risk ||
      !sameShares(was.shares, spec.shares) ||
      limitsMoved(was, spec));
  const fixed = dated && !unlocked && !moved;
  const set = (key: "allocation" | "max_risk" | "per_day" | "max_open" | "start" | "exclude", v: string | number | undefined) => {
    const next = { ...spec, [key]: v } as GroupSpec;
    if (v === undefined) delete next[key];
    // A share is a part of the money and the cap: with neither left, none stands.
    if (next.allocation === undefined && next.max_risk === undefined) delete next.shares;
    onChange(next);
  };
  const wasChip = (changed: boolean, before: string) => (changed ? <span className="chip chip-hold">was {before}</span> : null);
  const suggested = info?.suggested?.allocation ?? null;
  const peak = unit?.risk ?? null;
  const id = (k: string) => `grp-${name}-${k}`;
  // Its own date, not a part of the budget: open whether or not the budget is.
  const firstDay = (
    <Field id={id("start")} label="First day" about={ABOUT.start}>
      <input
        id={id("start")}
        className="ctl"
        type="date"
        value={spec.start ?? ""}
        onChange={(e) => set("start", e.currentTarget.value === "" ? undefined : e.currentTarget.value)}
      />
      {spec.start === undefined ? <span>as soon as it is on</span> : null}
      {wasChip(was !== undefined && was.start !== spec.start, was?.start === undefined ? "none" : shortDay(was.start))}
    </Field>
  );
  return (
    <Card
      title="Budget and limits"
      collapseKey="automations-group-budget"
      className="ag-half"
      help={HELP}
      warnings={
        <>
          {waiting === null ? null : (
            <WarnChip tone="hold" label={`changes ${shortDay(waiting.from)}`} title="A saved change that is waiting">
              <p>{pendingWords(today, waiting, words)}.</p>
            </WarnChip>
          )}
          {fixed ? (
            <WarnChip tone="plain" label="fixed while it runs" title="Each day keeps its budget">
              <p>Each day keeps the budget it ran on, so its record stays true.</p>
            </WarnChip>
          ) : dated ? (
            <WarnChip tone="hold" label={`starts ${shortDay(nextSession)}`} title="From the next trading day">
              <p>A new budget or limit starts on the next trading day. The days before keep theirs.</p>
            </WarnChip>
          ) : (
            <span className="chip" title="Left blank, the group has no budget and no limits.">
              all optional
            </span>
          )}
        </>
      }
    >
      <Held unit={unit} state={state} cap={spec.max_risk} moved={was !== undefined && was.max_risk !== spec.max_risk} />
      {fixed ? (
        <>
          <Rows
            rows={[
              { label: "Money", value: money(today?.allocation) },
              { label: "Risk cap", value: money(today?.max_risk) },
              ...LIMIT_KEYS.map((k) => ({
                label: limitName(k, words),
                value:
                  k !== "exclude" && today?.[k] !== undefined
                    ? `at most ${limitValue(k, today[k], words)}`
                    : limitValue(k, today?.[k], words),
              })),
            ]}
          />
          <div className="ag-form">{firstDay}</div>
          <div className="pk-buttons">
            <button type="button" className="btn" onClick={() => setUnlocked(true)}>
              Change the budget from {shortDay(nextSession)}
            </button>
          </div>
        </>
      ) : (
        <div className="ag-form">
          <Field id={id("allocation")} label="Money" about={ABOUT.money}>
            <NumberBox id={id("allocation")} value={spec.allocation} read={amount} onSet={(v) => set("allocation", v)} />
            {spec.allocation === undefined && suggested !== null ? (
              <button type="button" className="btn" onClick={() => set("allocation", suggested)}>
                Use {money(suggested)}
              </button>
            ) : null}
            {wasChip(was !== undefined && was.allocation !== spec.allocation, money(was?.allocation))}
          </Field>
          <Field id={id("max_risk")} label="Risk cap" about={ABOUT.cap}>
            <NumberBox id={id("max_risk")} value={spec.max_risk} read={amount} onSet={(v) => set("max_risk", v)} />
            {spec.max_risk === undefined ? <span>no cap</span> : null}
            {wasChip(was !== undefined && was.max_risk !== spec.max_risk, money(was?.max_risk))}
            {moved && spec.max_risk !== undefined && was?.max_risk !== spec.max_risk && peak !== null && spec.max_risk < peak.peak ? (
              <WarnChip label={`under its ${shortDay(peak.session)} level`} title="Lower than it has held">
                <p>The group held {dollars(peak.peak)} that day. This cap would have cut or skipped an entry.</p>
              </WarnChip>
            ) : null}
          </Field>
          {(["per_day", "max_open"] as const).map((k) => (
            <Field key={k} id={id(k)} label={limitName(k, words)} about={words?.[k]?.about}>
              <NumberBox id={id(k)} value={spec[k]} read={limitCount} onSet={(v) => set(k, v)} narrow whole />
              {spec[k] === undefined ? <span>any</span> : null}
              {wasChip(was !== undefined && was[k] !== spec[k], limitValue(k, was?.[k], words))}
            </Field>
          ))}
          <Field id={id("exclude")} label={limitName("exclude", words)} about={words?.exclude?.about}>
            <select
              id={id("exclude")}
              className="ctl"
              value={spec.exclude ?? ""}
              onChange={(e) => set("exclude", e.currentTarget.value === "" ? undefined : e.currentTarget.value)}
            >
              {Object.keys(words?.exclude?.choices ?? { "": "", same_side: "", same_side_expiry: "" }).map((v) => (
                <option key={v} value={v}>
                  {limitValue("exclude", v === "" ? undefined : v, words)}
                </option>
              ))}
            </select>
            {wasChip(was !== undefined && was.exclude !== spec.exclude, limitValue("exclude", was?.exclude, words))}
          </Field>
          {firstDay}
        </div>
      )}
      {info === undefined ? null : (
        <Foot>
          <button type="button" className="pf-more" onClick={() => setBox(true)}>
            {!dated && suggested !== null ? `Where ${money(suggested)} comes from` : "Suggested amounts"} <span aria-hidden="true">›</span>
          </button>
        </Foot>
      )}
      {box && info !== undefined ? (
        <SuggestedBox name={name} spec={spec} info={info} onChange={onChange} onClose={() => setBox(false)} />
      ) : null}
    </Card>
  );
}
