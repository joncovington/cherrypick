/** A group's automations side by side: whether they win and lose on the same days, and what that does to the group's
 *  worst fall. The links, the count and both falls are the module's (`core.portfolio`); the page only colors them. */
import { useState } from "react";
import { Link } from "react-router-dom";
import type { AutomationsGroupUnit, GroupPair } from "@console/shared";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { plural } from "../../lib/format";
import { Legend, help, shortDay } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Foot, More } from "../Meic/SummarySlide";
import { Empty } from "../Screeners/IncomeParts";
import { automationHref } from "./automationsModels";
import { groupAddress, Box } from "./groupParts";
import { refusedFoot, refusedRow, refusedTotal, useGroupWords } from "./groupLimits";

type Together = NonNullable<AutomationsGroupUnit["together"]>;

const GRID_HELP = help("Do they win and lose on the same days?", [
  [
    "The number",
    "1.00 means two automations always win and lose on the same days, 0 that one says nothing about the other, and -1.00 that one wins when the other loses.",
  ],
  ["The days", "Each day's closed net, with a day one of them closed nothing counted as zero."],
  ["When both trade", "The same, over only the days both closed something."],
  ["Thin", "Under 20 days a number is shown but is not a finding."],
]);
const ONE_HELP = help("As one group", [
  ["Behaves like", "How many separate automations would give results this steady. Near one, they are all the same bet."],
  [
    "Worst fall, day by day",
    "The largest drop of each day's closed net, added up. The worst fall at the top of the page is read trade by trade, so the two can differ.",
  ],
  ["Entries its limits stopped", "Days an automation missed because the group's cap, its share or a limit had no room."],
]);

/** Two places, and a zero without a sign. */
const two = (v: number | null): string => (v === null ? "–" : v.toFixed(2).replace(/^-(?=0\.00$)/, ""));
const key = (a: string, b: string): string => (a < b ? `${a}|${b}` : `${b}|${a}`);

/** A pair's color: amber when they go together, blue when they go apart, by how strongly. */
function tint(v: number | null): string | undefined {
  if (v === null) return undefined;
  const part = Math.round(8 + 42 * Math.min(1, Math.abs(v) / 0.7));
  return `color-mix(in srgb, var(${v > 0 ? "--warn" : "--accent-text"}) ${part}%, var(--surface))`;
}

function Pairs({ name, t, onClose }: { name: string; t: Together; onClose: () => void }) {
  return (
    <Box kick={name} title="When both trade" onClose={onClose}>
      <p>Every day counts a day one of them closed nothing as zero. Both traded counts only the days both closed something.</p>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>Automations</th>
              <th className="num">Every day</th>
              <th className="num">Both traded</th>
            </tr>
          </thead>
          <tbody>
            {t.pairs.map((p) => (
              <tr key={key(p.a, p.b)}>
                <td>
                  {p.a}, {p.b} {p.thin ? <span className="chip">thin</span> : null}
                </td>
                <td className="num">
                  {two(p.zero_filled)} <small className="muted">{plural(p.zero_filled_periods, "day")}</small>
                </td>
                <td className="num">
                  {two(p.similarity)} <small className="muted">{plural(p.similarity_periods, "day")}</small>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Box>
  );
}

function Grid({ names, pairs }: { names: string[]; pairs: GroupPair[] }) {
  const by = new Map(pairs.map((p) => [key(p.a, p.b), p]));
  const cols = names.length - 1;
  return (
    <div
      className={cols > 9 ? "ag-grid is-many" : "ag-grid"}
      style={{ "--k": cols } as React.CSSProperties}
      role="img"
      aria-label={`How closely each two of its ${names.length} automations win and lose on the same days. Each number is in the list under When both trade.`}
    >
      {names.map((a, i) => (
        <div key={a} className="ag-grid-row">
          <span className="ag-grid-name">
            <i>{i + 1}</i>
            {a}
          </span>
          {names.slice(0, i).map((b) => {
            const p = by.get(key(a, b));
            const v = p?.zero_filled ?? null;
            return (
              <span
                key={b}
                className="ag-cell"
                style={{ background: tint(v) }}
                title={`${a} and ${b}: ${two(v)}${p === undefined ? "" : ` over ${plural(p.zero_filled_periods, "day")}`}`}
              >
                <b>{two(v)}</b>
              </span>
            );
          })}
        </div>
      ))}
      <div className="ag-grid-row is-foot">
        <span />
        {names.slice(0, cols).map((a, i) => (
          <span key={a}>{i + 1}</span>
        ))}
      </div>
    </div>
  );
}

function Stopped({ g }: { g: AutomationsGroupUnit }) {
  const words = useGroupWords().refused;
  const rows = g.refused.latest.slice(0, 5);
  return (
    <>
      <h4 className="ag-h">Entries its limits stopped</h4>
      {rows.length === 0 ? (
        <p className="pa-sub">None.</p>
      ) : (
        <ul className="ag-stops">
          {rows.map((r) => (
            <li key={`${r.session}|${r.automation}`}>
              <span className="ad-n">{shortDay(r.session)}</span>
              <Link to={groupAddress(g.name, r.automation)}>{r.automation}</Link>
              <span>{refusedRow(r, words)}</span>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

export function GroupTogether({ g }: { g: AutomationsGroupUnit }) {
  const [box, setBox] = useState(false);
  const words = useGroupWords().refused;
  const t = g.together;
  const stopped = refusedTotal(g.refused);
  const d = t?.drawdown;
  const scale = d === undefined ? 0 : Math.max(d.combined, d.sum_of_arms);
  const wide = (v: number) => ({ width: scale === 0 ? 0 : `${(100 * v) / scale}%` });
  const short = t !== null && t.shared_periods < t.min_periods;
  return (
    <Section concept="income" tag={null} question="Do they help each other?">
      <Card
        title="Do they win and lose on the same days?"
        collapseKey="automations-group-days"
        className="ag-wide"
        help={GRID_HELP}
        warnings={
          t === null ? undefined : short || t.thin ? (
            <WarnChip label={`thin, ${plural(t.shared_periods, "day")}`} title="Too few days to rely on">
              <p>Under {t.min_periods} days a number is shown, but it is not a finding.</p>
            </WarnChip>
          ) : (
            <span className="chip">{plural(t.shared_periods, "day")}</span>
          )
        }
      >
        {t === null || t.members_counted.length < 2 ? (
          <Empty title="Nothing to set side by side yet">This fills in once two of its automations have closed a trade.</Empty>
        ) : (
          <>
            <Grid names={t.members_counted} pairs={t.pairs} />
            <Legend
              items={[
                ["ag-key is-same", "same days"],
                ["ag-key is-room", "no link"],
                ["ag-key is-apart", "opposite days"],
              ]}
            />
            <Foot>
              <button type="button" className="pf-more" onClick={() => setBox(true)}>
                When both trade <span aria-hidden="true">›</span>
              </button>
            </Foot>
          </>
        )}
        {box && t !== null ? <Pairs name={g.name} t={t} onClose={() => setBox(false)} /> : null}
      </Card>
      <Card
        title="As one group"
        collapseKey="automations-group-one"
        className="ag-narrow"
        help={ONE_HELP}
        warnings={
          stopped === 0 ? undefined : (
            <WarnChip tone="plain" label={`${stopped} stopped`} title="Entries its limits stopped">
              <p>{refusedFoot(g.refused, words)}.</p>
            </WarnChip>
          )
        }
      >
        {t === null ? null : (
          <>
            <Lead
              value={t.effective_members === null ? <span className="muted">n/r</span> : t.effective_members.toFixed(1)}
              unit={`of ${t.members_counted.length}`}
            >
              {t.effective_members === null ? "too few days to tell" : "how many separate automations it behaves like"}
            </Lead>
            <h4 className="ag-h">Worst fall, day by day</h4>
            <dl className="ag-falls">
              <dt>Together</dt>
              <dd>
                <Cash v={-t.drawdown.combined} />
              </dd>
              <dd className="ag-track is-together" aria-hidden="true">
                <i style={wide(t.drawdown.combined)} />
              </dd>
              <dt>Each alone, added up</dt>
              <dd>
                <Cash v={-t.drawdown.sum_of_arms} />
              </dd>
              <dd className="ag-track is-alone" aria-hidden="true">
                <i style={wide(t.drawdown.sum_of_arms)} />
              </dd>
            </dl>
          </>
        )}
        <Stopped g={g} />
        {stopped > 0 ? (
          <Foot>
            <More to="/automations/decisions">Every entry it stopped</More>
          </Foot>
        ) : null}
      </Card>
    </Section>
  );
}
