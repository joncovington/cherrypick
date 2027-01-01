import type { ReactNode } from "react";
import type { ValuationPayload, ValuationRow } from "@console/shared";
import { CardHelpButton, HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import { useSortChoice } from "../../components/FilterSort";
import { GuideLink } from "../../components/GuideLink";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { useValuation } from "../../lib/api";
import { fmtCount, fmtGrouped } from "../../lib/format";
import { Legend, help, shortDay } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Pick } from "../Meic/SummarySlide";
import { DayStep, Drops, Empty, FindName, Layout, useTradeJump } from "./IncomeParts";
import { useParamState, useScreenerBoxes } from "./ScreenerParts";
import { ValueInputs } from "./ValueInputs";
import { ValuePick } from "./ValuePick";
import {
  GROUPS,
  GROUP_NAME,
  GROUP_WHY,
  VALUE_SORTS,
  byGrowthOnly,
  firstYear,
  groupOf,
  grouped,
  noEstimate,
  noMarginIsEnough,
  pair,
  rowNotes,
  type Group,
  type ValueSort,
} from "./valueRows";

/**
 * The fair-value tab: what each share price needs the company to do, from one model estimate a name a session
 * (`packages/fundamentals` `valuation`). Every figure and every verdict is the builder's; this groups the names by
 * its `reach` and places them.
 *
 * TESTED 2018-26, NO EDGE: names that looked cheap did no better, so the amber chip stays whatever the tab shows and
 * no order here is by the gap between the price and the estimate.
 *
 * Three cards: the names counted by what their price needs, each group with a switch; the names themselves beside
 * the one picked (`?pick=`); and why the rest have no estimate. Every input behind a name opens in a dialog.
 */

const SCOPES = ["All names", "PMCC names"] as const;

/** The tab's header beside its title: the ?, and the standing word that nothing here has an edge. */
export function ValuationHead() {
  const { params } = useParamState();
  const { data } = useValuation(params.get("day"));
  return (
    <>
      <span className="pf-plain">
        <CardHelpButton cardTitle="fair value" help={valueHelp(data)} />
      </span>
      <div className="mf-controls ly-head">
        <WarnChip label="no tested edge" title="No tested edge">
          <p>We tested this on 2018 to 2026. Names that looked cheap did no better than names that looked expensive.</p>
          <p>Use it to see what a price needs, not to pick a name.</p>
        </WarnChip>
      </div>
    </>
  );
}

export function valueHelp(d: ValuationPayload | undefined): CardHelpContent {
  const long = d?.rule.terminalGrowth ?? 0.025;
  return {
    title: "What a price needs",
    body: (
      <>
        <HelpWarn title="Tested 2018–26: no edge">
          <p>Cheap names did no better than expensive ones. This describes a price. It is no reason to pick a name.</p>
        </HelpWarn>
        <HelpSection title="What it is for">
          <p>
            How much has to go right for today’s share price to hold. Useful before you buy a long call on a name, or sell a put that could
            leave you with the shares.
          </p>
        </HelpSection>
        <HelpSection title="What the price needs">
          <p>
            The model works back from the share price to the profit margin it would take, and separately to the sales growth in the first
            year after its last yearly report. Either one is enough, with everything else left as the model has it.
          </p>
        </HelpSection>
        <HelpSection title="An example">
          <p>
            A company’s best profit margin in five years is 20% and its best sales growth is 12%. If the price needs a 22% margin, or 10%
            growth, the company <b>has done this before</b>: it has grown faster than that. If it needs 24%, or 18% growth, that is{" "}
            <b>more than its best</b>.
          </p>
        </HelpSection>
        <HelpSection title="How the estimate is made">
          <p>
            Ten years of expected cash, from the company’s last five yearly reports and the analysts’ sales figures, with growth moving to{" "}
            {(long * 100).toFixed(1)}% by the tenth. A yearly report counts from the day it was public. The names are every one whose
            options trade enough.
          </p>
        </HelpSection>
        <GuideLink to="/help/screeners#the-income-lists" />
      </>
    ),
  };
}

/* --- what the prices need ----------------------------------------------------------------- */

function ShowSwitch({ group, on, onChange }: { group: Group; on: boolean; onChange: (on: boolean) => void }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={`show: ${GROUP_NAME[group]}`}
      className="fs-switch"
      onClick={() => onChange(!on)}
    >
      <span className="fs-track" aria-hidden="true" />
    </button>
  );
}

const COUNT_HELP = help("What today’s prices need", [
  ["The groups", "Each name is in one, by what the model says its share price needs."],
  ["Under the estimate", GROUP_WHY.under],
  ["It has done this before", GROUP_WHY.done],
  ["More than its best", `${GROUP_WHY.beyond} A newer company is measured on the years it has reported.`],
  ["The switches", "Turn one off to take that group out of the list. A name search looks in every group."],
]);

/** The day the prices are from, when the names share one: the last of them. */
const pricedOn = (rows: readonly ValuationRow[]): string | null =>
  rows.reduce<string | null>((last, r) => (r.spotDate !== null && (last === null || r.spotDate > last) ? r.spotDate : last), null);

function Needs({
  rows,
  mine,
  on,
  onShow,
}: {
  rows: ValuationRow[];
  /** Only the names the PMCC arms trade. */
  mine: boolean;
  on: (g: Group) => boolean;
  onShow: (g: Group, show: boolean) => void;
}) {
  const count = (g: Group) => rows.filter((r) => groupOf(r) === g).length;
  const valued = rows.length - count("none");
  const beyond = count("beyond");
  const groups = GROUPS.filter((g) => g !== "unread" || count(g) > 0);
  const bar = groups.filter((g) => g !== "none");
  const priced = pricedOn(rows);
  return (
    <Card
      title="What today’s prices need"
      collapseKey="value-needs"
      className="lv-12 ss-card"
      help={COUNT_HELP}
      warnings={
        priced === null ? null : (
          <span className="chip" title="The estimate is built each morning before the open.">
            prices {shortDay(priced)} close
          </span>
        )
      }
    >
      <div className="pk-funnel">
        <div>
          <Lead
            value={valued === 0 ? "0" : `${fmtCount(beyond)} of ${fmtCount(valued)}`}
            unit={
              valued === 0
                ? "names the model can value"
                : `${beyond === 1 ? "price needs" : "prices need"} more than the company’s best of five years`
            }
          >
            {valued === 0
              ? "so there is nothing to compare"
              : mine
                ? `of your ${fmtCount(rows.length)} PMCC names, the model can value ${fmtCount(valued)}`
                : `of the ${fmtCount(valued)} names the model can value`}
          </Lead>
          <div className="pk-bar" role="img" aria-label={bar.map((g) => `${GROUP_NAME[g]}: ${count(g)}`).join(", ")}>
            {bar.map((g) => (count(g) > 0 ? <i key={g} className={`is-${g}`} style={{ flexGrow: count(g) }} /> : null))}
          </div>
          <Legend items={bar.map((g) => [`pk-key is-${g}`, GROUP_NAME[g].toLowerCase()])} />
        </div>
        <div>
          <div className="pk-why-head" aria-hidden="true">
            <span />
            <span>What the price needs</span>
            <span>Names</span>
            <span>Show</span>
          </div>
          <ul className="pk-why">
            {groups.map((g) => (
              <li key={g}>
                <i className={`pk-key is-${g}`} />
                <span title={GROUP_WHY[g]}>{GROUP_NAME[g]}</span>
                <span className={`pk-n ${on(g) ? "" : "muted"}`}>{fmtCount(count(g))}</span>
                <ShowSwitch group={g} on={on(g)} onChange={(show) => onShow(g, show)} />
              </li>
            ))}
          </ul>
        </div>
      </div>
    </Card>
  );
}

/* --- the names ---------------------------------------------------------------------------- */

/** Rows of a group drawn before the rest are asked for. One more than this is drawn, not folded. */
const ROWS = 6;

function RowChips({ r, mine }: { r: ValuationRow; mine: boolean }) {
  const grown = byGrowthOnly(r) ? pair(r.impliedGrowth, r.bestGrowth) : null;
  const notes = rowNotes(r);
  if ((!r.pmcc || mine) && grown === null && notes.length === 0) return null;
  return (
    <div className="pk-chips">
      {r.pmcc && !mine ? (
        <span className="chip" title="One of the names your PMCC arms trade.">
          PMCC
        </span>
      ) : null}
      {grown !== null ? (
        <span
          className="chip chip-ok"
          title={`Sales growth of ${grown.need} in ${firstYear(r)} is enough on its own, and it has grown ${grown.best}.`}
        >
          growth would do it
        </span>
      ) : null}
      {notes.map((n) => (
        <span key={n.chip} className="chip chip-warn" title={n.words}>
          {n.chip}
        </span>
      ))}
    </div>
  );
}

/** One name with an estimate: the margin its price needs as a bar, against a line at its best year. */
function ValuedRow({ r, top, on, onPick }: { r: ValuationRow; top: number; on: boolean; onPick: () => void }) {
  const said = pair(r.impliedMargin, r.bestMargin);
  const x = (v: number) => `${Math.min(100, Math.max(0, (v / top) * 100))}%`;
  const none = noMarginIsEnough(r);
  return (
    <button
      type="button"
      className="pk-row"
      aria-pressed={on}
      aria-label={`${r.symbol}: needs ${none ? "more than any profit margin" : said.need === null ? "a margin that is not recorded" : `a ${said.need} profit margin`}, best year ${said.best ?? "not recorded"}`}
      onClick={onPick}
    >
      <b>{r.symbol}</b>
      <span>{fmtGrouped(r.spot)}</span>
      <span className="pk-est">{fmtGrouped(r.fairValue)}</span>
      <span className="pk-need">
        <i className={`is-${groupOf(r)}`} style={{ width: none ? "100%" : x(r.impliedMargin ?? 0) }} />
        {r.bestMargin === null ? null : <i className="is-best" style={{ left: x(r.bestMargin) }} />}
      </span>
      <b title={none ? "No profit margin is enough, not even all of its sales." : undefined}>{said.need ?? (none ? "none" : "n/r")}</b>
      <span className="pk-best">{said.best ?? "n/r"}</span>
    </button>
  );
}

function Names({
  rows,
  picked,
  sort,
  mine,
  found,
  onPick,
}: {
  rows: ValuationRow[];
  picked: ValuationRow;
  sort: ValueSort;
  mine: boolean;
  /** A name search is on: every match is drawn. */
  found: boolean;
  onPick: (symbol: string) => void;
}) {
  const { params, set } = useParamState();
  const open = (params.get("more") ?? "").split(",").filter((g) => g !== "");
  const groups = grouped(rows, sort);
  // One scale for the whole list, so two bars can be compared.
  const top = Math.max(0.1, ...rows.flatMap((r) => [r.impliedMargin ?? 0, r.bestMargin ?? 0]));
  return (
    <Card
      title="Names by what the price needs"
      collapseKey="value-names"
      className="ss-card pk-names"
      help={help("Names by what the price needs", [
        ["Profit margin", "Operating profit as a share of sales."],
        [
          "The bar",
          "The margin today’s price needs. When it stops short of the line, the company has earned that much in one of its last five years.",
        ],
        ["Growth would do it", "The margin needed is more than its best, but the sales growth needed is not. Either one is enough."],
        ["None", "No profit margin is enough on its own, not even if all of its sales were profit."],
        ["Estimate", "The model’s value per share. Read it beside what the price needs, never as a target."],
      ])}
      warnings={
        <span
          className="chip"
          title={`${sort === "symbol" ? "Each group is in name order" : "Ordered by what the price needs against the company’s best year"}, never in order of how cheap it looks: cheap names did no better.`}
        >
          {VALUE_SORTS.find((s) => s.id === sort)!.label.replace(/^[LM]/, (c) => c.toLowerCase())}
        </span>
      }
    >
      <div className="pk-list is-value">
        <div className="pk-row pk-row-head" aria-hidden="true">
          <span>Name</span>
          <span>Price</span>
          <span className="pk-est">Estimate</span>
          <span>Profit margin</span>
          <span>Needs</span>
          <span className="pk-best">
            Best<i> year</i>
          </span>
        </div>
        {groups.map(({ group, rows: all }) => {
          const reached = all.findIndex((r) => r === picked) >= ROWS;
          const whole = found || reached || open.includes(group) || all.length <= ROWS + 1;
          return (
            <section key={group} aria-label={GROUP_NAME[group]}>
              <h4 className="pk-group">
                <i className={`pk-key is-${group}`} />
                {GROUP_NAME[group]}
                <span>{fmtCount(all.length)}</span>
              </h4>
              <ul>
                {(whole ? all : all.slice(0, ROWS)).map((r) => (
                  <li key={r.symbol} className={r === picked ? "is-on" : undefined}>
                    {group === "none" ? (
                      <button type="button" className="pk-row is-none" aria-pressed={r === picked} onClick={() => onPick(r.symbol)}>
                        <b>{r.symbol}</b>
                        <span>{r.spot === null ? "n/r" : fmtGrouped(r.spot)}</span>
                        <span>{noEstimate(r).short}</span>
                      </button>
                    ) : (
                      <ValuedRow r={r} top={top} on={r === picked} onPick={() => onPick(r.symbol)} />
                    )}
                    <RowChips r={r} mine={mine} />
                  </li>
                ))}
              </ul>
              {all.length > ROWS + 1 && !found ? (
                <div className="pk-buttons">
                  <button
                    type="button"
                    className="btn"
                    aria-expanded={whole}
                    onClick={() => {
                      const rest = open.filter((g) => g !== group);
                      const next = whole ? rest : [...rest, group];
                      // Folding a group that holds the picked name past the fold lets the pick go with it.
                      set({ more: next.length === 0 ? null : next.join(","), ...(whole && reached ? { pick: null } : {}) });
                    }}
                  >
                    {whole ? "Show fewer" : `Show the other ${fmtCount(all.length - ROWS)}`}
                  </button>
                </div>
              ) : null}
            </section>
          );
        })}
      </div>
      <Legend
        items={[
          ["pk-key is-under", "margin the price needs, in its group’s color"],
          ["pk-key is-best", "its best year"],
        ]}
      />
    </Card>
  );
}

/* --- the names with no estimate ----------------------------------------------------------- */

function NoEstimates({ rows, cls }: { rows: ValuationRow[]; cls: string }) {
  const none = rows.filter((r) => groupOf(r) === "none");
  const dropped: Record<string, number> = {};
  const why: Record<string, string> = {};
  for (const r of none) {
    const n = noEstimate(r);
    dropped[n.label] = (dropped[n.label] ?? 0) + 1;
    why[n.label] = n.why;
  }
  return (
    <Card
      title="Names with no estimate"
      collapseKey="value-none"
      className={`ss-card pk-dropped ${cls}`}
      help={help("Names with no estimate", [
        ["What it means", "The model cannot value the name. That says nothing for or against it."],
        ["The reasons", "Each name is counted under one. Hover a reason to see why the model cannot value it."],
      ])}
    >
      <Lead value={`${fmtCount(none.length)} of ${fmtCount(rows.length)}`} unit={none.length === 1 ? "name has none" : "names have none"}>
        every name whose options trade enough
      </Lead>
      <Drops dropped={dropped} words={{}} why={why} />
      <div className="pf-mores pf-push">
        <GuideLink to="/help/screeners#the-income-lists" />
      </div>
    </Card>
  );
}

/* --- the tab ------------------------------------------------------------------------------ */

const QUESTION = "How much does each price need?";

function Unread({ children }: { children: ReactNode }) {
  return (
    <Section concept="hist" tag={null} question={QUESTION}>
      <Card title="What today’s prices need" collapseKey="value-needs" className="lv-12 ss-card" help={COUNT_HELP}>
        {children}
      </Card>
    </Section>
  );
}

export function ValuationTab() {
  const { params, set } = useParamState();
  const { data, isLoading, isError } = useValuation(params.get("day"));
  // Its own key: the old tab's saved order was of another list, and this one opens least asked first.
  const [saved, setSort] = useSortChoice("fair-value", "least");
  const sort = (VALUE_SORTS.find((s) => s.id === saved.id) ?? VALUE_SORTS[0]).id;
  const pick = params.get("pick");
  const jump = useTradeJump(pick);

  const all = data?.rows ?? [];
  const view = params.get("view");
  const mine = view === "pmcc" && all.some((r) => r.pmcc);
  const scoped = mine ? all.filter((r) => r.pmcc) : all;
  const q = (params.get("q") ?? "").trim().toUpperCase();
  const off = (params.get("hide") ?? "").split(",");
  // The PMCC list is short, so its names with no estimate show; in the whole list they are half of it, and wait for
  // the switch.
  const noneOn = params.get("none") === null ? mine || view === "all" : params.get("none") === "show";
  const on = (g: Group) => (g === "none" ? noneOn : !off.includes(g));
  const rows = q === "" ? scoped.filter((r) => on(groupOf(r))) : scoped.filter((r) => r.symbol.includes(q));
  const ordered = grouped(rows, sort).flatMap((g) => g.rows);
  const picked = ordered.find((r) => r.symbol === pick) ?? ordered[0] ?? null;

  // Every input behind a name, in the list's order, so the dialog's arrows walk it.
  const box = useScreenerBoxes(
    ordered
      .filter((r) => r.state === "valued")
      .map((r) => ({
        id: r.symbol,
        kicker: "fair value ›",
        title: `${r.symbol}, every input and its source`,
        tabs: [],
        body: () => <ValueInputs r={r} rule={data!.rule} />,
      })),
  );

  if (data === undefined || data.day === null)
    return (
      <Layout>
        <Unread>
          {data === undefined ? (
            isError ? (
              <Empty title="The estimates could not be read">The console asks again on its own.</Empty>
            ) : isLoading ? (
              <CardWait shape="table" rows={6} />
            ) : null
          ) : (
            <Empty title="No estimates built yet">
              They are built each morning from the companies’ yearly reports, once those have been fetched.
            </Empty>
          )}
        </Unread>
      </Layout>
    );

  const onShow = (g: Group, show: boolean) => {
    if (g === "none") return set("none", show ? "show" : "hide");
    const hide = GROUPS.filter((x) => x !== "none" && (x === g ? !show : off.includes(x)));
    set("hide", hide.length === 0 ? null : hide.join(","));
  };

  return (
    <Layout>
      <div className="pk-controls">
        {all.some((r) => r.pmcc) ? (
          <Pick
            label="names"
            options={SCOPES}
            value={mine ? "PMCC names" : "All names"}
            onPick={(s) => set({ view: s === "PMCC names" ? "pmcc" : null, none: null, pick: null, more: null })}
          />
        ) : null}
        <DayStep days={data.days} day={data.day} onDay={(d) => set("day", d)} />
        <FindName value={params.get("q") ?? ""} onChange={(v) => set("q", v === "" ? null : v)} />
        <span className="pk-ends">
          <select className="pk-sort" aria-label="order" value={sort} onChange={(e) => setSort({ id: e.target.value, reversed: false })}>
            {VALUE_SORTS.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
          </select>
        </span>
      </div>
      <Section concept="hist" tag={null} question={QUESTION}>
        <Needs rows={scoped} mine={mine} on={on} onShow={onShow} />
      </Section>
      <Section concept="hist" tag={null} question="Has the company done it before?">
        {picked !== null ? (
          <>
            <Names
              rows={rows}
              picked={picked}
              sort={sort}
              mine={mine}
              found={q !== ""}
              onPick={(symbol) => {
                jump();
                set("pick", symbol);
              }}
            />
            <ValuePick key={picked.symbol} r={picked} priced={pricedOn(scoped)} onInputs={() => box.open(picked.symbol)} />
          </>
        ) : (
          <Card title="Names by what the price needs" collapseKey="value-names" className={`ss-card ${mine ? "lv-12" : "lv-6"}`}>
            {q !== "" ? (
              <Empty title={`No name matches “${q}”`}>
                {mine ? "The search looks only in your PMCC names here." : "The list holds only names whose options trade enough."}
              </Empty>
            ) : scoped.length === 0 ? (
              <Empty title="No names that day">The day’s file holds none.</Empty>
            ) : (
              <Empty title="Every name is hidden">Turn on a group above to see its names.</Empty>
            )}
          </Card>
        )}
        {mine ? null : <NoEstimates rows={all} cls={picked === null ? "lv-6" : ""} />}
      </Section>
      {box.node}
    </Layout>
  );
}
