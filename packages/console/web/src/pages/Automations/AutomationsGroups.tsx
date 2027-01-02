/**
 * Automations › groups: every group, and one group (`?group=`, `_none` for the automations in none) with the picked
 * automation beside its list (`?automation=`). Every change waits in the bar along the bottom, carried from page to
 * page, and is written only from there.
 *
 * Everything shown is the module's (`cli groups-view`, `groups-read`): each automation's own switch, its first day and
 * the state it is in, which the page words and never works out. While anything is staged the page asks the module's
 * check (`cli groups-check`, the load the paper loop runs), which answers with the view as it would be: the list, the
 * picked one and the bar say that answer. Saving goes through the orchestrator's config editor, which writes only what
 * the check returned. Paper only: nothing here places an order.
 */
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import type { AutomationState, AutomationsLine, AutomationsOpenMark, GroupsChange, GroupsEditView } from "@console/shared";
import { CardHelpButton } from "../../components/CardHelp";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { ExperimentalChip } from "../../components/ExperimentalChip";
import { ModelledChip, ModelledTotalChip, lineCounts, lineKinds } from "../../components/ModelledMark";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { useGroupsEdit } from "../../lib/api";
import { Legend, help } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Foot, More } from "../Meic/SummarySlide";
import { Empty, Layout } from "../Screeners/IncomeParts";
import { AutomationRecordPage } from "./AutomationRecord";
import { LoopChip } from "./AutomationsDay";
import { GroupView } from "./GroupView";
import type { GroupProps } from "./GroupMembers";
import { SaveBar, useLiveCheck } from "./GroupSaveBar";
import { Toggle } from "./Toggle";
import { afterMap, changeItems, placement, startDraft, withoutKey } from "./groupDraft";
import { ClosedCell, NO_GROUP, OpenCell, RiskCell, STATES, groupAddress, useGroupReads } from "./groupParts";
import { useGroupWords } from "./groupLimits";

/* --- the header ------------------------------------------------------------------------------ */

const PAGE_HELP = help("Automations groups", [
  ["A group", "Switches a set of automations together, and can give them one budget and one set of limits."],
  [
    "When an automation trades",
    "Its group is on, its own switch is on, and its first day has come. In no group, it answers to its own switch alone.",
  ],
  ["Switched on", "It takes effect today only if the entry is still ahead, else on the next trading day. Times are Eastern."],
  ["Switched off", "Nothing new is entered. What is held is still managed to its end."],
  [
    "Saving",
    "Changes wait in the bar along the bottom, which says who starts and who stops. Save writes them together, and keeps a backup.",
  ],
  ["Paper only", "Nothing here places a real order."],
]);

export function AutomationsGroupsHead() {
  return (
    <>
      <span className="pf-plain">
        <CardHelpButton cardTitle="Automations groups" help={PAGE_HELP} />
      </span>
      <span className="chip">paper</span>
      <ExperimentalChip id="automations" />
      <div className="mf-controls ly-head">
        <LoopChip />
      </div>
    </>
  );
}

/** What the title calls the group in the address; undefined on the page of every group. */
export function groupLeaf(params: URLSearchParams): { name: string; back: string } | undefined {
  const g = params.get("group");
  return g === null ? undefined : { name: g === NO_GROUP ? "in no group" : g, back: "/automations/groups" };
}

/* --- every group ----------------------------------------------------------------------------- */

const TRADING_HELP = help("What is trading", [
  ...STATES.map((s): [string, string] => [s.label, s.why]),
  ["As saved", "The counts are what is saved now. Changes that wait are in the bar along the bottom."],
]);
const GROUPS_HELP = help("Groups", [
  ["Its automations", "How many of each group's trade now, and what stops the others."],
  ["Most at risk in a day", "The largest loss of every trade open that day, added up, against the cap the group had."],
  ["Open now", "At the middle price, before the cost of closing."],
  ["Closed net", "After every cost. Open and closed are never added together."],
  ["In no group", "Each answers to its own switch. Risk is read for groups only."],
]);

const count = (states: AutomationState[], id: AutomationState): number => states.filter((s) => s === id).length;

/** How many are in each state, drawn to scale. */
function Mix({ states, tall = false }: { states: AutomationState[]; tall?: boolean }) {
  const held = STATES.map((s) => ({ ...s, n: count(states, s.id) })).filter((s) => s.n > 0);
  return (
    <span className={tall ? "ag-mix is-tall" : "ag-mix"} role="img" aria-label={held.map((s) => `${s.label}: ${s.n}`).join(", ")}>
      {held.map((s) => (
        <i key={s.id} className={`ag-s ${s.cls}`} style={{ flexGrow: s.n }} title={`${s.label}: ${s.n}`} />
      ))}
    </span>
  );
}

function TradingCard({ view }: { view: GroupsEditView }) {
  const groups = [...view.groups.map((g) => ({ name: g.name, members: g.members })), { name: "in no group", members: view.ungrouped }];
  const states = groups.flatMap((g) => g.members.map((m) => m.state));
  const rest = STATES.filter((s) => s.id !== "on" && view.counts[s.id] > 0);
  return (
    <Card title="What is trading" collapseKey="automations-groups-trading" className="lv-12" help={TRADING_HELP}>
      <div className="ag-two">
        <div>
          <Lead value={`${view.counts.on} of ${states.length}`} unit="trading now">
            on paper, by their own rules
          </Lead>
          <Mix states={states} tall />
          <Legend items={[["ag-s is-on", "trading"]]} />
        </div>
        {rest.length === 0 ? null : (
          <div className="ag-why">
            <div className="ag-why-row is-head" aria-hidden="true">
              <i />
              <span>What stops the rest</span>
              <span>Where</span>
              <span>Automations</span>
            </div>
            <ul>
              {rest.map((s) => (
                <li key={s.id} className="ag-why-row">
                  <i className={`ag-s ${s.cls}`} />
                  <span title={s.why}>{s.label}</span>
                  <small>
                    {groups
                      .map((g) => ({ name: g.name, n: g.members.filter((m) => m.state === s.id).length }))
                      .filter((g) => g.n > 0)
                      .map((g) => `${g.name} ${g.n}`)
                      .join(", ")}
                  </small>
                  <b>{view.counts[s.id]}</b>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Card>
  );
}

const GROUP_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,46}$/;

function NewGroup({ draft, edit }: { draft: GroupsChange; edit: (d: GroupsChange) => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  if (!open)
    return (
      <div className="pk-buttons">
        <button type="button" className="btn" onClick={() => setOpen(true)}>
          New group
        </button>
      </div>
    );
  const taken = name in draft.groups;
  const ok = GROUP_NAME.test(name) && !taken;
  return (
    <form
      className="pk-buttons ag-new"
      onSubmit={(e) => {
        e.preventDefault();
        if (!ok) return;
        edit({ ...draft, groups: { ...draft.groups, [name]: { enabled: false } } });
        setName("");
        setOpen(false);
      }}
    >
      <input
        className="bld-find"
        aria-label="The new group's name"
        placeholder="Name it"
        autoFocus
        value={name}
        onChange={(e) => setName(e.currentTarget.value)}
      />
      <button type="submit" className="btn" disabled={!ok}>
        Add it, switched off
      </button>
      <button type="button" className="btn" onClick={() => setOpen(false)}>
        Cancel
      </button>
      {taken ? <span className="chip chip-warn">that name is taken</span> : null}
      {name !== "" && !ok && !taken ? <span className="chip chip-warn">letters, digits, dots and dashes only</span> : null}
    </form>
  );
}

export function GroupsCard({ view, draft, edit, reads }: GroupProps) {
  const rows = placement(view, draft);
  const row = (name: string | null) => {
    const spec = name === null ? undefined : draft.groups[name];
    const was = view.groups.find((g) => g.name === name);
    const unit = reads.units?.groups.find((g) => g.name === name);
    const fig: { line: AutomationsLine; open?: AutomationsOpenMark | null } | undefined = name === null ? reads.units?.ungrouped : unit;
    // As saved, like the card above; what the draft moves is counted beside it.
    const states = rows.filter((r) => r.was === name).map((r) => r.m.state);
    const joining = rows.filter((r) => r.now === name && r.was !== name).length;
    const leaving = rows.filter((r) => r.was === name && r.now !== name).length;
    const empty = !rows.some((r) => r.now === name);
    const moves = [joining > 0 ? `${joining} joining` : null, leaving > 0 ? `${leaving} leaving` : null].filter((x) => x !== null);
    const kinds = lineKinds(fig?.line);
    const budget = spec !== undefined && (spec.allocation !== undefined || spec.max_risk !== undefined);
    const limits = spec !== undefined && (spec.per_day !== undefined || spec.max_open !== undefined || spec.exclude !== undefined);
    const sub =
      name === null
        ? "each answers to its own switch"
        : was === undefined
          ? "new, not saved"
          : budget
            ? limits
              ? "budget and limits set"
              : "budget set"
            : limits
              ? "limits set, no budget"
              : "no budget";
    return (
      <li key={name ?? NO_GROUP} className="ag-item">
        <span>
          {spec === undefined ? (
            <small className="muted">no switch</small>
          ) : (
            <Toggle
              on={spec.enabled}
              label={`${name}: group switch`}
              pending={was !== undefined && was.enabled !== spec.enabled}
              disabled={empty && !spec.enabled}
              onChange={(on) => edit({ ...draft, groups: { ...draft.groups, [name!]: { ...spec, enabled: on } } })}
            />
          )}
        </span>
        <Link className="ag-cells" to={groupAddress(name)}>
          <span className="ag-name">
            <b>{name ?? "in no group"}</b>
            <small>{sub}</small>
          </span>
          {states.length === 0 ? (
            <span className="muted">{moves.length > 0 ? moves.join(", ") : "no automation"}</span>
          ) : (
            <span>
              <Mix states={states} />
              <small>{[`${count(states, "on")} of ${states.length} trading`, ...moves].join(", ")}</small>
            </span>
          )}
          {name === null ? (
            <span className="ag-risk muted">read for groups only</span>
          ) : (
            <RiskCell
              peak={unit?.risk?.peak}
              limit={unit?.risk?.cap}
              share={unit?.risk?.of_cap}
              without="no cap"
              state={was === undefined ? "ready" : reads.unitsState}
            />
          )}
          <OpenCell open={fig?.open} state={was === undefined && name !== null ? "ready" : reads.unitsState} />
          <ClosedCell line={fig?.line} state={was === undefined && name !== null ? "ready" : reads.unitsState} />
          <span className="ag-go" aria-hidden="true">
            ›
          </span>
        </Link>
        {kinds.length > 0 || (empty && spec !== undefined) ? (
          <div className="ag-chips">
            {fig === undefined ? null : <ModelledTotalChip counts={lineCounts(fig.line)} withoutFloor={fig.line.netPriced} />}
            <ModelledChip kinds={kinds.filter((k) => k !== "floor_settled")} />
            {empty && spec !== undefined ? (
              <button
                type="button"
                className="btn"
                aria-label={`Delete ${name}`}
                onClick={() => edit({ ...draft, groups: withoutKey(draft.groups, name!) })}
              >
                Delete
              </button>
            ) : null}
          </div>
        ) : null}
      </li>
    );
  };
  return (
    <Card
      title="Groups"
      collapseKey="automations-groups-list"
      className="lv-12"
      help={GROUPS_HELP}
      warnings={
        reads.unitsState === "failed" ? (
          <WarnChip tone="bad" label="results not read" title="The groups' results could not be read">
            <p>{reads.unitsError}</p>
          </WarnChip>
        ) : undefined
      }
    >
      <div className="ag-list is-groups">
        <div className="ag-item ag-item-head" aria-hidden="true">
          <span>Switch</span>
          <div className="ag-cells">
            <span>Group</span>
            <span>Its automations</span>
            <span>Most at risk in a day</span>
            <span>Open now</span>
            <span>Closed net</span>
            <span />
          </div>
        </div>
        <ul>
          {Object.keys(draft.groups).sort().map(row)}
          {rows.some((r) => r.now === null || r.was === null) ? row(null) : null}
        </ul>
      </div>
      <Legend items={STATES.map((s) => [`ag-s ${s.cls}`, s.label.toLowerCase()])} />
      <NewGroup draft={draft} edit={edit} />
      <Foot>
        <More to="/automations/performance?by=group">Performance by group</More>
        <More to="/automations/builder">Build an automation</More>
      </Foot>
    </Card>
  );
}

/* --- the tab --------------------------------------------------------------------------------- */

/** Where a link to one automation in a group leads once that automation sits in another; null when it is right. */
export function rightGroup(view: GroupsEditView, draft: GroupsChange, group: string, automation: string | null): string | null {
  const r = automation === null ? undefined : placement(view, draft).find((x) => x.m.name === automation);
  if (r === undefined || [r.was, r.now].some((g) => (g ?? NO_GROUP) === group)) return null;
  return groupAddress(r.now, r.m.name);
}

export function GroupsFlow({ view, onSaved }: { view: GroupsEditView; onSaved?: () => void }) {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const group = params.get("group");
  const automation = params.get("automation");
  const [draft, setDraft] = useState<GroupsChange>(() => startDraft(view));
  const [saved, setSaved] = useState<string | null>(null);
  const reads = useGroupReads();
  const words = useGroupWords().limits;
  useEffect(() => setDraft(startDraft(view)), [view]);
  const edit = (d: GroupsChange) => {
    setDraft(d);
    setSaved(null);
  };
  const staged = changeItems(view, draft, null, words).length > 0;
  const check = useLiveCheck(view, draft, staged);
  const props: GroupProps = {
    view,
    draft,
    edit,
    after: afterMap(check),
    staged,
    checked: check !== null,
    next: check?.after ?? null,
    reads,
  };
  // Only on arriving at an address: a change undone here must not turn the page to another group.
  useEffect(() => {
    const right = group === null ? null : rightGroup(view, draft, group, automation);
    if (right !== null) void navigate(right, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [group, automation]);
  return (
    <Layout>
      <div className="ag-layout">
        {group === null ? (
          <>
            <Section concept="stand" tag={null} question="What is trading, and what stops the rest?">
              <TradingCard view={view} />
            </Section>
            <Section concept="room" tag={null} question="How is each group doing?">
              <GroupsCard {...props} />
            </Section>
          </>
        ) : (
          <GroupView key={group} group={group} {...props} />
        )}
        <SaveBar
          view={view}
          draft={draft}
          edit={edit}
          check={check}
          saved={saved}
          onSaved={(text) => {
            setSaved(text);
            onSaved?.();
          }}
        />
      </div>
    </Layout>
  );
}

/** The groups tab; under `/automations/automation/:name`, that automation's own page. */
export function AutomationsGroupsPage() {
  const { name } = useParams();
  const q = useGroupsEdit();
  const qc = useQueryClient();
  if (name !== undefined) return <AutomationRecordPage name={name} />;
  if (q.data === undefined)
    return <Layout>{q.isError ? <Empty title="The groups could not be read">{String(q.error)}</Empty> : <CardWait shape="page" />}</Layout>;
  return (
    <GroupsFlow
      view={q.data}
      onSaved={() => {
        for (const key of ["groups-edit", "groups", "group-units", "builder", "readiness", "day"])
          void qc.invalidateQueries({ queryKey: [`automations-${key}`] });
      }}
    />
  );
}
