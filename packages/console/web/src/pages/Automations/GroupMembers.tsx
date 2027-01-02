/** A group's automations as a list, beside the picked one: whether it trades, the three things it needs, and its
 *  place in the group. Switches and fields follow what is staged; every figure is as it stands saved. */
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { AutomationsDay, AutomationsGroupUnit, GroupsChange, GroupsEditMember, GroupsEditView } from "@console/shared";
import { Card } from "../../components/DataTable";
import { ModelledChip, ModelledTotalChip, lineCounts, lineKinds } from "../../components/ModelledMark";
import { useAutomationsDay, useAutomationsReadings } from "../../lib/api";
import { nextUp } from "../../lib/automationsDay";
import { clock12 } from "../../lib/earningsToday";
import { plural } from "../../lib/format";
import { Legend, help, shortDay } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Foot, More } from "../Meic/SummarySlide";
import { Empty } from "../Screeners/IncomeParts";
import { ReadingChip } from "./AutomationsVsBacktest";
import { ReadinessFor } from "./Readiness";
import { automationHref } from "./automationsModels";
import {
  addable,
  keepIn,
  mayTrade,
  moveTo,
  removeFromGroup,
  setShare,
  startDraft,
  switchOwn,
  whatHappens,
  withoutStart,
  type After,
  type Unknown,
  type Placed,
} from "./groupDraft";
import { Box, ClosedCell, Field, NO_GROUP, NumberBox, OpenCell, OwnSwitch, RiskCell, amount, dollars, type GroupReads } from "./groupParts";
import { ABOUT } from "./GroupBudget";

export interface GroupProps {
  view: GroupsEditView;
  draft: GroupsChange;
  edit: (d: GroupsChange) => void;
  /** Each automation as the check says it would be after the staged change; empty until it answers. */
  after: After;
  /** Something is staged. */
  staged: boolean;
  /** The check has answered what is staged, whether or not it can be saved. */
  checked: boolean;
  /** The groups as the check says they would be after the staged change; null until it answers. */
  next: GroupsEditView | null;
  reads: GroupReads;
}

const LIST_HELP = help("Its automations", [
  ["Pick one", "To see why it trades or not, and to change its place here."],
  ["Its switch", "Each automation has its own. It trades only when this, the group's switch and its first day all allow it."],
  ["Most at risk in a day", "The largest loss of every trade it had open that day, added up, against its share of the cap."],
  ["Open now", "What it holds at the middle price, before the cost of closing."],
  ["Closed net", "After every cost. Open and closed are never added together."],
]);

/** Rows drawn before the rest are asked for. */
const ROWS = 12;

/** The rows of a group's list: those in it, and those staged to leave it, which stay until the save. */
export const listed = (rows: Placed[], target: string | null): Placed[] => rows.filter((r) => r.now === target || r.was === target);

const matches = (r: Placed, find: string): boolean => {
  const hay = [r.m.name, r.m.structure ?? "", r.m.symbol ?? ""].join(" ").toLowerCase();
  return find
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((w) => hay.includes(w));
};

function AddBox({
  rows,
  target,
  view,
  draft,
  edit,
  onClose,
}: {
  rows: Placed[];
  target: string;
  view: GroupsEditView;
  draft: GroupsChange;
  edit: (d: GroupsChange) => void;
  onClose: () => void;
}) {
  const [find, setFind] = useState("");
  const list = addable(rows, target).filter((r) => matches(r, find));
  return (
    <Box kick={target} title="Add automations" onClose={onClose}>
      <p>Each keeps its own switch as it is. Nothing changes until you save.</p>
      <input
        type="search"
        className="bld-find"
        aria-label="Find an automation to add"
        placeholder="Find an automation"
        value={find}
        onChange={(e) => setFind(e.currentTarget.value)}
      />
      {list.length === 0 ? (
        <p>{find.trim() ? "None matches." : "Every automation not retired is in this group."}</p>
      ) : (
        <ul className="ag-adds">
          {list.map((r) => (
            <li key={r.m.name}>
              <label>
                <input
                  type="checkbox"
                  checked={r.now === target}
                  onChange={() =>
                    edit(r.now === target || r.was === target ? keepIn(view, draft, r) : moveTo(draft, r.m.name, r.was, r.now, target))
                  }
                />
                <span>
                  <b>{r.m.name}</b>
                  <small>
                    {[r.m.structure, r.m.symbol].filter(Boolean).join(", ")}
                    {r.was === null ? "" : `, now in ${r.was}`}
                  </small>
                </span>
              </label>
            </li>
          ))}
        </ul>
      )}
    </Box>
  );
}

function MoveChip({ r, target }: { r: Placed; target: string | null }) {
  if (r.was === r.now) return null;
  if (r.now === target) return <span className="chip chip-hold">{r.was === null ? "joining" : `joining from ${r.was}`}</span>;
  return <span className="chip chip-warn">{r.now === null ? "leaving" : `moving to ${r.now}`}</span>;
}

export function MemberList({
  view,
  draft,
  edit,
  after,
  staged,
  checked,
  reads,
  rows,
  target,
  unit,
  picked,
  onPick,
}: GroupProps & {
  rows: Placed[];
  target: string | null;
  unit: AutomationsGroupUnit | undefined;
  picked: Placed | undefined;
  onPick: (name: string) => void;
}) {
  const [find, setFind] = useState("");
  const [tab, setTab] = useState<"in use" | "retired" | null>(null);
  const [all, setAll] = useState(false);
  const [adding, setAdding] = useState(false);
  const mine = listed(rows, target);
  const by = {
    "in use": mine.filter((r) => !r.m.retired && matches(r, find)),
    retired: mine.filter((r) => r.m.retired && matches(r, find)),
  };
  const asked = tab ?? (picked?.m.retired ? "retired" : "in use");
  // A search that finds nothing in the part shown, and something in the other, shows that one.
  const shown =
    by[asked].length === 0 && find.trim() ? (by["in use"].length > 0 ? "in use" : by.retired.length > 0 ? "retired" : asked) : asked;
  const list = by[shown];
  const at = list.findIndex((r) => r.m.name === picked?.m.name);
  const cut = all || at >= ROWS ? list : list.slice(0, ROWS);
  const off = mine.filter((r) => !r.m.retired && r.now === target && !r.on);
  const traded = mine.some((r) => (reads.lines[r.m.name]?.trades ?? 0) > 0 || (reads.open[r.m.name]?.positions ?? 0) > 0);
  const risk = traded && target !== null;
  const shape = risk ? "is-risk" : traded ? "is-plain" : "is-off";
  // While the group is off: those the draft leaves in it, and of them the ones with their own switch on.
  const held = target !== null && draft.groups[target]?.enabled === false ? mine.filter((r) => r.now === target && !r.m.retired) : [];
  const ready = held.filter((r) => r.on).length;
  const closed = mine.some((r) => lineKinds(reads.lines[r.m.name]).length > 0);
  return (
    <Card
      title={target === null ? "In no group" : "Its automations"}
      collapseKey="automations-group-members"
      className="ag-wide pk-names"
      help={LIST_HELP}
      warnings={
        ready > 0 ? (
          <span className="chip" title="Their own switches are on, so they start with the group.">
            {ready} of {held.length} ready to start
          </span>
        ) : undefined
      }
    >
      {mine.length === 0 ? (
        <Empty title="No automation in it yet">
          {target === null ? "Every automation is in a group." : "Add one, and the group can be switched on."}
        </Empty>
      ) : (
        <>
          <div className="bld-list-head">
            <input
              type="search"
              className="bld-find"
              aria-label="Find an automation"
              placeholder="Find an automation"
              value={find}
              onChange={(e) => setFind(e.currentTarget.value)}
            />
            <div className="mode-toggle mt-pick" role="group" aria-label="Which automations">
              {(["in use", "retired"] as const).map((s) => (
                <button
                  key={s}
                  type="button"
                  className={s === shown ? "mode-btn active" : "mode-btn"}
                  aria-pressed={s === shown}
                  onClick={() => {
                    setTab(s);
                    setAll(false);
                  }}
                >
                  {s} {by[s].length}
                </button>
              ))}
            </div>
          </div>
          {list.length === 0 ? (
            <p className="bld-hint">{find.trim() ? `No automation matches “${find.trim()}”.` : `None is ${shown}.`}</p>
          ) : (
            <div className={`ag-list ${shape}`}>
              <div className="ag-item ag-item-head" aria-hidden="true">
                <span>Switch</span>
                <div className="ag-cells">
                  <span>Automation</span>
                  <span>{risk ? "Most at risk in a day" : "What happens"}</span>
                  {traded ? <span>Open now</span> : null}
                  {traded ? <span>Closed net</span> : null}
                </div>
              </div>
              <ul>
                {cut.map((r) => {
                  const now = after.get(r.m.name) ?? r.m;
                  const mr = unit?.member_risk.find((x) => x.name === r.m.name);
                  const kinds = lineKinds(reads.lines[r.m.name]);
                  const waits = risk && now.state === "waiting";
                  return (
                    <li key={r.m.name} className={r.m.name === picked?.m.name ? "ag-item is-on" : "ag-item"}>
                      <span>
                        <OwnSwitch m={r.m} on={r.on} onChange={(on) => edit(switchOwn(draft, r.m, on))} />
                      </span>
                      <button
                        type="button"
                        className="ag-cells"
                        aria-pressed={r.m.name === picked?.m.name}
                        onClick={() => onPick(r.m.name)}
                      >
                        <span className="ag-name">
                          <b>{r.m.name}</b>
                          <small>{[r.m.structure, r.m.symbol].filter(Boolean).join(", ")}</small>
                        </span>
                        {risk ? (
                          <RiskCell
                            peak={mr?.peak}
                            limit={mr?.limit}
                            share={mr?.of_limit}
                            without={unit?.max_risk === null ? "" : "no share"}
                            state={reads.unitsState}
                          />
                        ) : (
                          <span className="ag-what">{whatHappens(now, unknown(r.m.name, staged, checked, after))}</span>
                        )}
                        {traded ? <OpenCell open={reads.open[r.m.name]} state={reads.linesState} /> : null}
                        {traded ? <ClosedCell line={reads.lines[r.m.name]} state={reads.linesState} /> : null}
                      </button>
                      {r.was !== r.now || waits || kinds.length > 0 ? (
                        <div className="ag-chips">
                          <MoveChip r={r} target={target} />
                          {waits ? <span className="chip">{whatHappens(now)}</span> : null}
                          {kinds.length > 0 ? <ModelledChip kinds={kinds} /> : null}
                        </div>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
          {risk && mine.some((r) => unit?.member_risk.some((x) => x.name === r.m.name && x.limit !== null)) ? (
            <Legend items={[["ag-key is-held", "most at risk, of its share of the cap"]]} />
          ) : null}
        </>
      )}
      <div className="pk-buttons">
        {list.length > ROWS && at < ROWS ? (
          <button type="button" className="btn" aria-expanded={all} onClick={() => setAll(!all)}>
            {all ? "Show fewer" : `Show all ${list.length}`}
          </button>
        ) : null}
        {off.length > 0 && target !== null ? (
          <button type="button" className="btn" onClick={() => edit(off.reduce((d, r) => switchOwn(d, r.m, true), draft))}>
            Switch all on
          </button>
        ) : null}
        {target !== null ? (
          <button type="button" className="btn" onClick={() => setAdding(true)}>
            Add automations
          </button>
        ) : null}
      </div>
      {traded || closed ? (
        <Foot>
          <More to="/automations/decisions">What each decided</More>
        </Foot>
      ) : null}
      {adding && target !== null ? (
        <AddBox rows={rows} target={target} view={view} draft={draft} edit={edit} onClose={() => setAdding(false)} />
      ) : null}
    </Card>
  );
}

/* --- the picked one -------------------------------------------------------------------------- */

const PICK_HELP = help("Why it trades or not", [
  ["Three things, all needed", "Its group is on, its own switch is on, and its first day has come."],
  [
    "Switched on",
    "It starts today if its entry is more than ten minutes away, else the next trading day, so its record never starts on a missed entry.",
  ],
  ["With a forward rule", "Its first day stays the one its rule reads from."],
  ["Share of the cap", ABOUT.share],
  ["Taken out", "Its own switch goes off with it, so it cannot start trading alone."],
  ["Retired", "Brought back from its own page. It then stays off until you switch it on."],
  [
    "The chips",
    "What its research test said, how its paper results sit against its backtest, and what is not ready. Warnings never stop a save.",
  ],
]);

const VERDICT: Record<string, { cls: string; words: string; why: string }> = {
  passed: { cls: "chip chip-ok", words: "backtest passed", why: "Its research test passed." },
  failed: { cls: "chip chip-warn", words: "backtest failed", why: "Its research test failed. On paper it is only watched." },
  no_verdict: { cls: "chip", words: "no verdict", why: "Its research test did not settle it." },
};

/** The next time it may open a trade, when the day's list holds one for it. */
export function nextChance(day: AutomationsDay | undefined, name: string): string | null {
  if (day === undefined || !day.ok) return null;
  const next = nextUp(day);
  const item = next?.list.items.find((i) => i.kind === "due" && i.name === name);
  if (next === null || item === undefined) return null;
  if (item.full) return "it holds the most it may, so one has to close first";
  if (item.time === null || item.time === "morning") return null;
  return `its next chance is ${next.today ? "today" : `${next.list.weekday}, ${shortDay(next.list.session)},`} at ${clock12(item.time)}`;
}

const unknown = (name: string, staged: boolean, checked: boolean, after: After): Unknown =>
  !staged || after.has(name) ? null : checked ? "refused" : "asking";

/** An automation's first day: the one it waits for, else the later of its own and its group's. Both are the module's,
 *  as it gave them for what is staged. */
export function firstDay(m: Pick<GroupsEditMember, "from" | "start">, group: { start?: string } | undefined): string | null {
  return (
    m.from ??
    [m.start, group?.start]
      .filter((d): d is string => typeof d === "string")
      .sort()
      .pop() ??
    null
  );
}

/** Whether it trades, in one word, and why: the module's state, before and after what is staged. */
export function answer(
  saved: GroupsEditMember,
  now: GroupsEditMember,
  not: Unknown,
  open: number,
  next: string | null,
): { word: string; unit: string; why: string } {
  if (not !== null)
    return {
      word: "…",
      unit: "",
      why: not === "asking" ? "asking the automations module" : "the change cannot be saved yet; the bar says why",
    };
  const was = mayTrade(saved.state);
  if (now.state === "on")
    return was
      ? { word: "Yes", unit: "it trades", why: next ?? "by its own rules" }
      : { word: "Yes", unit: "it will trade", why: "once you save" };
  if (now.state === "waiting")
    return {
      word: "Not yet",
      unit: now.from === null ? "it waits for its first day" : `it starts ${shortDay(now.from)}`,
      why: was ? "the other two are met" : "once you save",
    };
  const held = open > 0 ? `; its ${plural(open, "open trade")} ${open === 1 ? "is" : "are"} still managed` : "";
  return { word: "No", unit: was ? "it will not trade" : "it does not trade", why: `${was ? "once you save" : whatHappens(now)}${held}` };
}

function Need({ state, title, small, children }: { state: "ok" | "no" | "wait"; title: string; small?: ReactNode; children?: ReactNode }) {
  return (
    <li className={`is-${state}`}>
      <i aria-hidden="true">{state === "ok" ? "✓" : state === "no" ? "×" : "…"}</i>
      <span>
        <b>{title}</b>
        {small ? <small>{small}</small> : null}
      </span>
      {children}
    </li>
  );
}

export function MemberCard({
  view,
  draft,
  edit,
  after,
  staged,
  checked,
  next,
  reads,
  r,
  unit,
}: GroupProps & { r: Placed; unit: AutomationsGroupUnit | undefined }) {
  const day = useAutomationsDay(null).data;
  const readings = useAutomationsReadings().data;
  const m = r.m;
  const name = m.name;
  const now = after.get(name) ?? m;
  const open = reads.open[name]?.positions ?? 0;
  const said = answer(m, now, unknown(name, staged, checked, after), open, staged ? null : nextChance(day, name));
  const spec = r.now === null ? undefined : draft.groups[r.now];
  const saved = r.now === null ? undefined : startDraft(view).groups[r.now];
  const own = draft.starts?.[name];
  const notKnown = unknown(name, staged, checked, after);
  const first = firstDay(
    now,
    (next ?? view).groups.find((g) => g.name === r.now),
  );
  const come = now.state !== "waiting" && (first === null || first <= view.today);
  const earliest = m.earliest ?? view.next_session;
  const locked =
    m.forward && m.start !== null && m.start <= view.today
      ? `Its forward rule reads from ${shortDay(m.start)}, which has come, so it stays.`
      : null;
  const budget = spec !== undefined && (spec.allocation !== undefined || spec.max_risk !== undefined);
  const share = spec?.shares?.[name];
  const shareWas = saved?.shares?.[name];
  const risk = unit !== undefined && unit.name === r.now ? unit.member_risk.find((x) => x.name === name) : undefined;
  const given = Object.values(spec?.shares ?? {}).reduce((a, b) => a + b, 0);
  const verdict = m.verdict === null ? undefined : VERDICT[m.verdict];
  const line = reads.lines[name];
  const out = r.was !== null && r.now !== r.was;
  return (
    <Card
      title={name}
      collapseKey="automations-group-pick"
      className="ag-narrow pk-trade"
      help={PICK_HELP}
      warnings={
        <>
          {verdict === undefined ? null : (
            <span className={verdict.cls} title={verdict.why}>
              {verdict.words}
            </span>
          )}
          <ReadingChip row={readings?.automations.find((a) => a.name === name)} />
          {m.retired ? null : <ReadinessFor name={name} fold />}
          <ModelledTotalChip counts={line === undefined ? undefined : lineCounts(line)} withoutFloor={line?.netPriced ?? null} />
        </>
      }
    >
      <Lead value={said.word} unit={said.unit}>
        {said.why}
      </Lead>
      <ul className="ag-needs">
        {r.now === null ? (
          <Need state="ok" title="In no group" small="it answers to its own switch alone" />
        ) : (
          <Need
            state={spec?.enabled ? "ok" : "no"}
            title={`Its group is ${spec?.enabled ? "on" : "off"}`}
            small={
              saved?.enabled !== spec?.enabled
                ? `${r.now}, once you save`
                : spec?.enabled && spec.start !== undefined && spec.start <= view.today
                  ? `${r.now}, since ${shortDay(spec.start)}`
                  : r.now
            }
          />
        )}
        <Need
          state={r.on && !m.retired ? "ok" : "no"}
          title={m.retired ? "It is retired" : `Its own switch is ${r.on ? "on" : "off"}`}
          small={
            m.retired ? (
              <>
                since {shortDay(m.retired)}, <Link to={`${automationHref(name)}#automation-retired`}>bring it back on its page</Link>
              </>
            ) : r.on !== m.enabled ? (
              "once you save"
            ) : undefined
          }
        >
          <OwnSwitch m={m} on={r.on} onChange={(on) => edit(switchOwn(draft, m, on))} />
        </Need>
        {m.retired ? null : (
          <Need
            state={notKnown === null && come ? "ok" : "wait"}
            title={
              notKnown !== null
                ? "Its first day"
                : !come
                  ? "Its first day is still to come"
                  : first === null
                    ? "No first day set"
                    : "Its first day has come"
            }
            small={
              notKnown !== null
                ? whatHappens(now, notKnown)
                : first !== null
                  ? shortDay(first)
                  : come
                    ? "it may enter on its next day"
                    : undefined
            }
          />
        )}
      </ul>
      <h4 className="ag-h">{r.now === null && !out ? "Its place" : "Its place in the group"}</h4>
      <div className="ag-form">
        <Field id="auto-group" label="Group">
          <select
            id="auto-group"
            className="ctl"
            value={r.now ?? NO_GROUP}
            onChange={(e) => {
              const to = e.currentTarget.value === NO_GROUP ? null : e.currentTarget.value;
              edit(to === r.was ? keepIn(view, draft, r) : to === null ? removeFromGroup(draft, r) : moveTo(draft, name, r.was, r.now, to));
            }}
          >
            <option value={NO_GROUP}>no group</option>
            {Object.keys(draft.groups)
              .sort()
              .map((g) => (
                <option key={g} value={g}>
                  {g}
                </option>
              ))}
          </select>
        </Field>
        {budget ? (
          <Field id="auto-share" label="Share of the cap" about={ABOUT.share}>
            <NumberBox
              id="auto-share"
              value={share}
              read={(t) => {
                const v = amount(t);
                return typeof v === "number" && v > 100 ? null : v;
              }}
              onSet={(v) => edit(setShare(draft, r.now!, name, v))}
              narrow
            />
            {share === undefined ? (
              <span>none, only the group&apos;s cap</span>
            ) : (
              <span title={`${given}% given in all, of 100`}>
                %{share === shareWas && risk?.limit != null ? `, ${dollars(risk.limit)}` : ""}
              </span>
            )}
            {share !== shareWas && r.was === r.now ? (
              <span className="chip chip-hold">was {shareWas === undefined ? "none" : `${shareWas}%`}</span>
            ) : null}
            {given > 100 ? <span className="chip chip-warn">{given}% given in all</span> : null}
          </Field>
        ) : null}
        {m.retired ? null : (
          <Field id={locked === null ? "auto-start" : undefined} label="First day">
            {locked === null ? (
              <>
                <input
                  id="auto-start"
                  className="ctl"
                  type="date"
                  min={earliest}
                  value={own ?? m.start ?? ""}
                  onChange={(e) => {
                    const v = e.currentTarget.value;
                    edit(v === "" || v === m.start ? withoutStart(draft, name) : { ...draft, starts: { ...draft.starts, [name]: v } });
                  }}
                />
                {own === undefined && m.start === null ? <span>none of its own</span> : null}
                {own === undefined || own === m.start ? null : (
                  <span className="chip chip-hold">was {m.start === null ? "none" : shortDay(m.start)}</span>
                )}
              </>
            ) : (
              <>
                <span className="ad-n">{m.start === null ? "none" : shortDay(m.start)}</span>
                <span className="chip" title={locked}>
                  fixed
                </span>
              </>
            )}
          </Field>
        )}
      </div>
      {out ? (
        <div className="pk-buttons">
          <button type="button" className="btn" onClick={() => edit(keepIn(view, draft, r))}>
            Keep it in {r.was}
          </button>
        </div>
      ) : r.now !== null ? (
        <div className="pk-buttons">
          <button type="button" className="btn" onClick={() => edit(r.was === null ? keepIn(view, draft, r) : removeFromGroup(draft, r))}>
            Take it out of the group
          </button>
        </div>
      ) : null}
      <Foot>
        <More to={automationHref(name)}>Its page</More>
        <More to={`/automations/builder?automation=${encodeURIComponent(name)}`}>Its rules</More>
      </Foot>
    </Card>
  );
}
