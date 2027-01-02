/** One group: its switch, how it is doing against its money, its budget and limits, each of its automations and why it
 *  trades or not, and how they move together. */
import type { AutomationsGroupUnit, AutomationsLine, GroupsEditGroup, GroupSpec } from "@console/shared";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { ModelledTotalChip, lineCounts, modelledFoot } from "../../components/ModelledMark";
import { Section } from "../../components/Section";
import { fmtFrac, plural } from "../../lib/format";
import { Legend, NR, help, shortDay } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Foot, More } from "../Meic/SummarySlide";
import { Empty } from "../Screeners/IncomeParts";
import { useParamState } from "../Screeners/ScreenerParts";
import { usePickJump } from "./AutomationsDay";
import { Toggle } from "./Toggle";
import { GroupBudget } from "./GroupBudget";
import { MemberCard, MemberList, listed, type GroupProps } from "./GroupMembers";
import { GroupTogether } from "./GroupTogether";
import { laterOf, placement, startDraft, withoutKey } from "./groupDraft";
import { NO_GROUP, type ReadState } from "./groupParts";
import { money } from "./groupLimits";

const DOING_HELP = help("How it is doing", [
  ["Closed net", "Its automations' closed trades added together, after every cost. Retired ones count too."],
  ["Worst fall", "The largest drop of that running total, trade by trade, from a high to the low after it."],
  ["Open now", "What it holds at the middle price, before the cost of closing. It is not part of the closed net."],
  ["Of its money", "Each trade is read against the money the group had on the day it closed, and the parts are added."],
  ["The graph", "The closed net after each trade, in the order they closed."],
]);

/** The running closed net after each trade, the stretch of its worst fall in amber. */
function Curve({ line }: { line: AutomationsLine }) {
  const pts = line.curve;
  if (pts.length < 2) return null;
  // Before the first trade the total is zero, which a fall may start from.
  const ys = [0, ...pts.map((p) => p.y)];
  const [lo, hi] = [Math.min(...ys), Math.max(...ys)];
  const room = (hi - lo) * 0.08 || 1;
  const X = (i: number) => (100 * i) / (ys.length - 1);
  const Y = (v: number) => (100 * (hi + room - v)) / (hi - lo + 2 * room);
  const draw = (from: number, to: number) =>
    ys
      .slice(from, to + 1)
      .map((v, i) => `${X(from + i).toFixed(2)},${Y(v).toFixed(2)}`)
      .join(" ");
  const fall = line.fall ?? null;
  const n = pts.length;
  // The dates under the graph, each once, at the trade that closed on it.
  const ticks = [0, Math.round(n / 3), Math.round((2 * n) / 3), n - 1]
    .filter((i, at, a) => a.indexOf(i) === at && a.findIndex((j) => pts[j]!.x === pts[i]!.x) === at)
    .map((i) => ({ at: X(i + 1), day: shortDay(pts[i]!.x) }));
  const last = pts[n - 1]!;
  return (
    <>
      <div
        className="ag-plot"
        role="img"
        aria-label={`Closed net added up over ${plural(n, "trade")}, ${shortDay(pts[0]!.x)} to ${shortDay(last.x)}`}
      >
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <line x1="0" x2="100" y1={Y(0)} y2={Y(0)} />
          <polyline points={draw(0, n)} />
          {fall === null ? null : <polyline className="is-fall" points={draw(fall.start === null ? 0 : fall.start + 1, fall.end + 1)} />}
        </svg>
        <i style={{ top: `${Y(last.y)}%` }} />
      </div>
      <div className="ag-days" aria-hidden="true">
        {ticks.map((t, i) => (
          <span key={t.day} className={i === ticks.length - 1 ? "is-end" : i === 0 ? "is-start" : undefined} style={{ left: `${t.at}%` }}>
            {t.day}
          </span>
        ))}
      </div>
      <Legend
        items={[
          ["ag-line", "closed net, added up"],
          ...(fall === null ? [] : [["ag-line is-fall", "worst fall"] as [string, string]]),
          ["ag-line is-zero", "zero"],
        ]}
      />
    </>
  );
}

function Doing({
  unit,
  state,
  error,
  since,
}: {
  unit: AutomationsGroupUnit | undefined;
  state: ReadState;
  error: string | null;
  since: string | undefined;
}) {
  const l = unit?.line;
  const open = unit?.open ?? null;
  const counts = l === undefined ? {} : lineCounts(l);
  const { floor_settled: _floor, ...named } = counts;
  const against = unit?.against_allocation ?? null;
  // One amount throughout names it; a changed one is read day by day, so no single figure is the base.
  const base = unit?.allocation == null ? null : (against?.changes?.length ?? 0) > 0 ? "its money" : `its ${money(unit.allocation)}`;
  const first = l?.curve[0]?.x;
  // Trades that closed before the group had any money are in the net and not in the part of it, so that part says its start.
  const from = against?.since != null && first !== undefined && against.since > first ? ` since ${shortDay(against.since)}` : "";
  const of = (v: number | null | undefined) => (base === null || v == null ? "" : `${fmtFrac(v, 1)} of ${base}${from}`);
  return (
    <Card
      title="How it is doing"
      collapseKey="automations-group-doing"
      className="ag-half"
      help={DOING_HELP}
      warnings={
        <>
          {l === undefined ? null : <ModelledTotalChip counts={counts} withoutFloor={l.netPriced} />}
          {since !== undefined ? (
            <span className="chip" title="The first day this group could trade.">
              since {shortDay(since)}
            </span>
          ) : first === undefined ? null : (
            <span className="chip" title="The day its first trade closed.">
              first close {shortDay(first)}
            </span>
          )}
        </>
      }
    >
      {state === "failed" ? (
        <Empty title="Its results could not be read">{error ?? "The console did not answer."}</Empty>
      ) : state === "wait" ? (
        <CardWait shape="chart" />
      ) : l === undefined || (l.trades === 0 && (open?.positions ?? 0) === 0) ? (
        <Empty title="Nothing has traded yet">Its results, and how its automations move together, appear here after the first close.</Empty>
      ) : (
        <>
          <div className="ag-three">
            <Lead value={l.trades === 0 ? "none" : <Cash v={l.net} />} unit="closed net">
              {l.trades === 0
                ? "nothing has closed yet"
                : modelledFoot(named, [plural(l.trades, "trade"), of(against?.net)].filter(Boolean).join(", "))}
            </Lead>
            <Lead value={l.trades === 0 ? "none" : <Cash v={-l.drawdown} />} unit="worst fall">
              {l.trades === 0 ? null : of(against?.drawdown == null ? null : -against.drawdown)}
            </Lead>
            <Lead
              value={open === null || open.positions === 0 ? "none" : open.marked === null ? NR : <Cash v={open.marked} />}
              unit="open now"
            >
              {open === null || open.positions === 0
                ? "nothing is held"
                : open.marked === null
                  ? `${plural(open.positions, "trade")}, not all priced yet`
                  : `${plural(open.positions, "trade")}, middle price`}
            </Lead>
          </div>
          <Curve line={l} />
          <Foot>
            <More to="/automations/positions">Every position</More>
            <More to="/automations/costs?by=group">What it cost</More>
          </Foot>
        </>
      )}
    </Card>
  );
}

/** What the group's switch does now, or would after the save. */
function switchWords(
  spec: GroupSpec,
  was: GroupSpec | undefined,
  /** The group after the save, by the module's check; undefined until it answers. */
  then: GroupsEditGroup | undefined,
  empty: boolean,
  today: string,
): string {
  if (empty)
    return spec.enabled ? "no automation is left in it, so it cannot stay on" : "add an automation first, then it can be switched on";
  if (!spec.enabled) return was?.enabled ? "nothing in it will enter; what it holds is still managed" : "nothing in it enters";
  if (!was?.enabled)
    return then?.start === undefined ? "on once you save" : `on from ${shortDay(laterOf(then.start, today))}, once you save`;
  return spec.start !== undefined && spec.start > today ? `its automations trade from ${shortDay(spec.start)}` : "its automations trade";
}

export function GroupView({ group, ...props }: GroupProps & { group: string }) {
  const { view, draft, edit, reads } = props;
  const { params, set } = useParamState();
  const jump = usePickJump();
  const target = group === NO_GROUP ? null : group;
  const rows = placement(view, draft);
  const spec = target === null ? undefined : draft.groups[target];
  const was = target === null ? undefined : startDraft(view).groups[target];
  const info = view.groups.find((g) => g.name === target);
  const unit = target === null ? undefined : reads.units?.groups.find((g) => g.name === target);
  if (target !== null && spec === undefined)
    return (
      <>
        <Empty title={`No group is named ${target}`}>It may have been deleted or renamed.</Empty>
        <Foot>
          <More to="/automations/groups">Every group</More>
        </Foot>
      </>
    );
  const mine = listed(rows, target);
  const picked = mine.find((r) => r.m.name === params.get("automation")) ?? mine.find((r) => !r.m.retired) ?? mine[0];
  const empty = !rows.some((r) => r.now === target);
  const change = (s: GroupSpec) => edit({ ...draft, groups: { ...draft.groups, [target!]: s } });
  const traded = unit !== undefined && (unit.line.trades > 0 || (unit.open?.positions ?? 0) > 0);
  const budget =
    spec === undefined ? null : (
      <GroupBudget
        name={target!}
        spec={spec}
        was={was}
        info={info}
        unit={unit}
        state={reads.unitsState}
        nextSession={view.next_session}
        onChange={change}
      />
    );
  // A group not saved yet is not in the read, which has answered: it has traded nothing.
  const doing = <Doing unit={unit} state={reads.unitsState} error={reads.unitsError} since={was?.enabled ? was.start : undefined} />;
  return (
    <>
      {spec === undefined ? null : (
        <div className="ag-switch">
          <b>Group switch</b>
          <Toggle
            on={spec.enabled}
            label={`${target}: group switch`}
            big
            pending={was !== undefined && was.enabled !== spec.enabled}
            disabled={empty && !spec.enabled}
            onChange={(on) => change({ ...spec, enabled: on })}
          />
          <span>
            {switchWords(
              spec,
              was,
              props.next?.groups.find((g) => g.name === target),
              empty,
              view.today,
            )}
          </span>
          {empty ? (
            <button type="button" className="btn" onClick={() => edit({ ...draft, groups: withoutKey(draft.groups, target!) })}>
              Delete the group
            </button>
          ) : null}
        </div>
      )}
      {spec === undefined ? null : (
        <Section concept="stand" tag={null} question={traded ? "How is it doing, and what may it risk?" : "What may it spend and risk?"}>
          {traded ? (
            <>
              {doing}
              {budget}
            </>
          ) : (
            <>
              {budget}
              {doing}
            </>
          )}
        </Section>
      )}
      <Section
        concept="live"
        tag={null}
        question={
          target === null
            ? "Which automations are in no group?"
            : spec?.enabled
              ? "Which of its automations trade?"
              : "Which of its automations would trade?"
        }
      >
        <MemberList
          {...props}
          rows={rows}
          target={target}
          unit={unit}
          picked={picked}
          onPick={(name) => {
            set({ automation: name });
            jump();
          }}
        />
        {picked === undefined ? null : <MemberCard key={picked.m.name} {...props} r={picked} unit={unit} />}
      </Section>
      {unit !== undefined && traded ? <GroupTogether g={unit} /> : null}
    </>
  );
}
