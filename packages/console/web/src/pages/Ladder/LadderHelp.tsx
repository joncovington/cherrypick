/**
 * The ladder's help tab: what the rule does and what its tests found, one made-up week, the day's clock and how paper
 * reads a fill, what can stop a live buy, paper beside live, and where to look. The rules are the settings' own and
 * the week's money the module's (`cli guide`); the verdicts are the local register's. The same in Paper and Live, and
 * nothing on it arms or changes anything.
 */
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type {
  BridgedResult,
  LadderGuide,
  LadderGuideLive,
  LadderGuidePaper,
  LadderGuideWeek,
  StudiesBoard,
  TradingMode,
} from "@console/shared";
import { CardWait } from "../../components/CardWait";
import { Card } from "../../components/DataTable";
import type { GuidePath } from "../../components/GuideLink";
import { Section } from "../../components/Section";
import { WarnChip } from "../../components/WarnChip";
import { useLadderGuide } from "../../lib/api";
import { armWords } from "../../lib/ladderWords";
import { studyHref, useStudies } from "../Backtest/studyIndex";
import { Legend, NR, Rows, help } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Cost, Foot, More } from "../Meic/SummarySlide";
import { ListDialog, MoreButton } from "./LadderDecisionsTab";
import { LadderHead, Unread } from "./LadderHead";
import {
  FILLS,
  NEEDS,
  OTHERS,
  TABS,
  TESTS,
  buyRows,
  clockRows,
  dollars,
  pct,
  stops,
  testRows,
  testsLead,
  words,
  type Stop,
  type TestRow,
} from "./ladderHelpWords";

const p2 = (v: number) => v.toFixed(2);

/** A value read from the running settings: underlined, or n/r where they did not say. */
const Set_ = ({ children }: { children: ReactNode }) => (children === null ? NR : <span className="lh-set">{children}</span>);
/** One the arms may not share: `own` stands for it where they do not. */
function Shared({ v, as, own = "set per arm" }: { v: number | null | undefined; as: (v: number) => string; own?: string }) {
  if (v === undefined) return NR;
  return <span className="lh-set">{v === null ? own : as(v)}</span>;
}

const PAGE_HELP = help("Ladder help", [
  ["What is here", "The rule, its tests, and what live can and cannot do. The same words in Paper and Live."],
  ["Underlined", "A value read from your running settings. It changes here when you change it there."],
]);

export function LadderHelpHead({ mode, onMode }: { mode: TradingMode; onMode: (m: TradingMode) => void }) {
  return (
    <LadderHead title="Ladder help" help={PAGE_HELP} mode={mode} onMode={onMode}>
      <WarnChip
        tone="plain"
        label={
          <>
            <span className="lh-set">underlined</span> = your settings
          </>
        }
      >
        <p>A dotted underline marks a value read from your running settings.</p>
      </WarnChip>
    </LadderHead>
  );
}

function Unset({ what, why }: { what: string; why: string | null }) {
  return why === null ? null : (
    <WarnChip label={`${what} settings not read`} title={`The ${what} settings do not read`}>
      <p>{why}. Values from them read n/r until they do.</p>
    </WarnChip>
  );
}

function GuideTo({ to, children }: { to: GuidePath; children: ReactNode }) {
  return (
    <Link className="pf-more" to={to}>
      {children} <span aria-hidden="true">›</span>
    </Link>
  );
}

/* ---------------------------------------------------------------- what it is, what was found */

const WHAT_HELP = help("What it does", [
  ["Rounding", "Buys round down to the cent and sales round up."],
  ["No posted close", "No new step until the close before has posted."],
  ["Days", "Calendar days from the day bought. The breakeven is after fees."],
  ["Paper and live", "A rule is the same in both, but “Every close” runs in paper only."],
]);

export function WhatCard({ g }: { g: LadderGuide }) {
  const p = g.paper;
  const gain = <Shared v={p?.gain} as={pct} own="its arm's own gain" />;
  const { hold_days, breakeven_days, floor } = g.rule;
  return (
    <Card
      title="What it does"
      collapseKey="ladder-help-what"
      className="fl-w6 pf-cq"
      help={WHAT_HELP}
      warnings={<Unset what="paper" why={g.paper_problem} />}
    >
      <p className="hg-asks">A leveraged fund has fallen hard. Is buying it in steps, and waiting for a bounce, worth it?</p>
      <p className="hg-how">
        It buys a lot <Shared v={p?.drop} as={pct} own="its arm's own step" /> under a close and sells that lot alone at {gain} over its
        cost. No stop, no time limit.
      </p>
      {p !== null && <BuyRules p={p} />}
      <div className="lh-row is-two eg-head">
        <span>Sell target</span>
        <span>Sells at</span>
      </div>
      <ul className="eg-list">
        <li className="lh-row is-two">
          <b>Fixed</b>
          <span>Cost plus {gain}</span>
        </li>
        <li className="lh-row is-two">
          <b>Falling</b>
          <span>
            Cost plus {gain} to day {hold_days}, breakeven to day {breakeven_days}, then {pct(floor)} of cost
          </span>
        </li>
      </ul>
      <Foot>
        <More to="/ladder/arms">How each arm buys and sells</More>
      </Foot>
    </Card>
  );
}

function BuyRules({ p }: { p: LadderGuidePaper }) {
  return (
    <>
      <div className="lh-row eg-head">
        <span>Buy rule</span>
        <span>Buys at</span>
        <span>Arms</span>
      </div>
      <ul className="eg-list">
        {buyRows(p).map((r) => (
          <li key={r.entry} className="lh-row">
            <b>{r.name}</b>
            <span>
              {r.stepped && (
                <>
                  <Shared v={r.drop} as={pct} />{" "}
                </>
              )}
              {r.words}
            </span>
            <WarnChip tone="plain" label={r.arms.length} title={r.arms.length === 1 ? "The arm" : "The arms"}>
              <p>{r.arms.join("; ")}</p>
            </WarnChip>
          </li>
        ))}
      </ul>
    </>
  );
}

const TESTS_HELP = help("Tests of the rule", [
  ["The verdicts", "Each is the one saved with the study on this machine. Press one to read it."],
  [
    "Items 27, 96 and 135",
    "Each tested changes to the rule: a falling target, the overnight hours, added checks. A pass on a change is not an edge for the rule.",
  ],
]);

const TestList = ({ rows }: { rows: readonly TestRow[] }) => (
  <ul className="eg-list">
    {rows.map((r) => (
      <li key={r.study} className="lh-test">
        <small>{r.item}</small>
        <Link to={studyHref(r.study)}>{r.label}</Link>
        <span className={r.failed ? "chip chip-warn" : "chip"}>{r.word}</span>
      </li>
    ))}
  </ul>
);

export function TestsCard({ board, failed }: { board: BridgedResult<StudiesBoard> | undefined; failed: string | null }) {
  const [open, setOpen] = useState(false);
  const title = { title: "Tests of the rule", collapseKey: "ladder-help-tests", className: "fl-w6 pf-cq" };
  if (board === undefined && failed === null)
    return (
      <Card {...title}>
        <CardWait shape="table" />
      </Card>
    );
  const data = board?.data ?? null;
  if (data === null)
    return (
      <Card
        {...title}
        help={TESTS_HELP}
        warnings={
          <WarnChip label="studies not read" title="The studies could not be read">
            <p>{board?.error ?? failed ?? "The read gave no reason."}</p>
          </WarnChip>
        }
      >
        <Lead value={NR} unit="">
          the studies could not be read, so nothing is said of them here
        </Lead>
      </Card>
    );
  const rows = testRows(TESTS, data.rows);
  const others = testRows(OTHERS, data.rows);
  const lead = testsLead(rows);
  return (
    <Card {...title} help={TESTS_HELP}>
      <Lead value={lead.value} unit={lead.unit}>
        {lead.words}
      </Lead>
      {rows.length > 0 && (
        <>
          <div className="lh-test eg-head">
            <span>Item</span>
            <span>Test</span>
            <span>Verdict</span>
          </div>
          <TestList rows={rows} />
        </>
      )}
      <Foot>
        {others.length > 0 && (
          <MoreButton n={others.length} onOpen={() => setOpen(true)}>
            Other ladder studies
          </MoreButton>
        )}
        <More to="/backtest/studies">The studies</More>
      </Foot>
      {open && (
        <ListDialog kick="studies" title="Other ladder studies" onClose={() => setOpen(false)}>
          <div className="lx-cq">
            <TestList rows={others} />
          </div>
        </ListDialog>
      )}
    </Card>
  );
}

/* ---------------------------------------------------------------- a falling week */

const X = (at: number, days: number) => (at / days) * 100;

export function WeekChart({ x }: { x: LadderGuideWeek }) {
  const n = x.days.length;
  const all = [...x.path.map(([, p]) => p), ...x.days.flatMap((d) => d.steps)];
  const [lo, hi] = [Math.min(...all) - 1, Math.max(...all) + 1];
  const y = (p: number) => ((hi - p) / (hi - lo)) * 100;
  const ticks: number[] = [];
  for (let t = Math.ceil(lo / 5) * 5; t <= hi; t += 5) ticks.push(t);
  const [end] = x.path.at(-1)!;
  const said = [
    `A made-up week: the price falls from $${p2(x.path[0]![1])} to $${p2(x.bid)}.`,
    ...x.lots.map(
      (l) =>
        `Lot ${l.name} is bought ${x.days[Math.floor(l.bought_at)]!.day} at ${p2(l.buy)}` +
        (l.sell === null || l.sold_at === null
          ? " and is still open."
          : ` and sold ${x.days[Math.floor(l.sold_at)]!.day} at ${p2(l.sell)}.`),
    ),
  ].join(" ");
  const spot = (at: number, price: number) => ({ left: `${X(at, n).toFixed(2)}%`, top: `${y(price).toFixed(2)}%` });
  return (
    <div className="lh-week">
      <div className="lh-y" aria-hidden="true">
        {ticks.map((t) => (
          <span key={t} style={{ top: `${y(t).toFixed(2)}%` }}>
            ${t}
          </span>
        ))}
      </div>
      <div className="lh-plot" role="img" aria-label={said}>
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          {ticks.map((t) => (
            <line key={t} x1={0} x2={100} y1={y(t)} y2={y(t)} />
          ))}
          {x.days.slice(1).map((d, i) => (
            <line key={d.day} x1={X(i + 1, n)} x2={X(i + 1, n)} y1={0} y2={100} />
          ))}
          {x.days.map((d, i) =>
            d.steps.map((s, k) => (
              <line
                key={`${d.day}${String(k)}`}
                className={k === 0 ? "is-first" : "is-second"}
                x1={X(i + 0.04, n)}
                x2={X(i + 0.96, n)}
                y1={y(s)}
                y2={y(s)}
              />
            )),
          )}
          {x.lots.map((l) =>
            l.sell === null || l.sold_at === null ? null : (
              <line key={l.name} className="is-sell" x1={X(l.bought_at, n)} x2={X(l.sold_at, n)} y1={y(l.sell)} y2={y(l.sell)} />
            ),
          )}
          <polyline points={x.path.map(([at, p]) => `${X(at, n).toFixed(2)},${y(p).toFixed(2)}`).join(" ")} />
        </svg>
        <div aria-hidden="true">
          {x.lots.map((l) => (
            <span key={l.name}>
              <i className="is-buy" style={spot(l.bought_at, l.buy)} />
              <b className={l.sell === null ? "is-right" : "is-under"} style={spot(l.bought_at, l.buy)}>
                {l.name}
              </b>
              {l.sell !== null && l.sold_at !== null && (
                <>
                  <i className="is-sold" style={spot(l.sold_at, l.sell)} />
                  <b className="is-over" style={spot(l.sold_at, l.sell)}>
                    {l.name} sold
                  </b>
                </>
              )}
            </span>
          ))}
          <i style={spot(end, x.bid)} />
          <b className="is-end" style={spot(end, x.bid)}>
            {p2(x.bid)}
          </b>
        </div>
      </div>
      <div className="lh-x" aria-hidden="true">
        {x.days.map((d) => (
          <span key={d.day}>
            {d.day}
            {d.steps.map((s) => (
              <b key={s}>{p2(s)}</b>
            ))}
          </span>
        ))}
      </div>
    </div>
  );
}

export function WeekCard({ x }: { x: LadderGuideWeek }) {
  const sold = x.lots.filter((l) => l.sell !== null);
  const held = x.lots.filter((l) => l.sell === null);
  const size = `${dollars(x.lot_dollars)} in whole shares`;
  return (
    <Card
      title="One week, to scale"
      collapseKey="ladder-help-week"
      className="lv-12 pf-cq"
      help={help("One week, to scale", [
        [
          "The rule drawn",
          `Every session with the fixed target, at the rule's own ${pct(x.drop)} and ${pct(x.gain)} and lots of ${size}, whatever your settings say.`,
        ],
        ["The steps", "Each day's steps start from the close before it, whatever is already held."],
        ["An open lot", "Marked at the bid."],
        ["A falling target", "It can sell at a small loss, but only after a long hold."],
      ])}
      warnings={<span className="chip">made-up prices</span>}
    >
      <div className="eg-two lh-two">
        <div>
          <Lead value={<Cash v={x.total} />} unit="total, sold and open">
            the sold list alone reads <Cash v={x.sold_net} />
          </Lead>
          <WeekChart x={x} />
          <Legend
            items={[
              ["lh-key-price", "price"],
              ["lh-key-first", "first buy step"],
              ["lh-key-second", "second step"],
              ["lh-key-sell", "sell level"],
              ["lh-key-buy", "bought"],
              ["lh-key-sold", "sold"],
            ]}
          />
          <p className="lh-say">
            With the fixed target, a lot only sells for more than it cost. So sold lots look good, and the loss sits in the open ones.
          </p>
        </div>
        <div>
          {sold.map((l) => (
            <section key={l.name} className="lh-money">
              <h4>
                The {sold.length === 1 ? "one sold lot" : "sold lot"}, {l.name}
              </h4>
              <Rows
                rows={[
                  { label: `Entry, ${String(l.shares)} shares at $${p2(l.buy)}`, value: <Cash v={l.entry_value} /> },
                  { label: `Exit, sold at $${p2(l.sell!)}`, value: <Cash v={l.exit_value} /> },
                  { label: "Gross", value: <Cash v={l.gross_pnl} />, total: true },
                  { label: "Fees", value: <Cost v={l.fees} /> },
                  { label: "Settlement fees", value: <Cost v={l.settlement} /> },
                  { label: "Slippage", value: <Cost v={l.slippage} /> },
                  { label: `Net, lot ${l.name}`, value: <Cash v={l.net_pnl} />, total: true },
                ]}
              />
            </section>
          ))}
          <section className="lh-money">
            <h4>The week</h4>
            <Rows
              rows={[
                ...sold.map((l) => ({ label: `Lot ${l.name}, sold, net`, value: <Cash v={l.net_pnl} /> })),
                ...held.map((l) => ({ label: `Lot ${l.name}, open, at the bid, gross`, value: <Cash v={l.gross_pnl} /> })),
                { label: "Estimated fees on the open lots", value: <Cost v={x.open_fees} /> },
                { label: "Total, sold and open", value: <Cash v={x.total} />, total: true },
              ]}
            />
          </section>
        </div>
      </div>
      <Foot>
        <More to="/ladder/history">History</More>
        <More to="/ladder/positions">Open lots</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- hours and fills */

export function ClockCard({ g }: { g: LadderGuide }) {
  return (
    <Card
      title="The day, Eastern time"
      collapseKey="ladder-help-day"
      className="fl-w6 pf-cq"
      help={help("The day, Eastern time", [
        ["How often", "The loop checks every minute. A buy needs a quote, so none happens before quotes start."],
        ["Outside its hours", "An open lot shows the overnight bid and its time. Nothing acts on it."],
      ])}
      warnings={
        <>
          <Unset what="paper" why={g.paper_problem} />
          <span className="chip">trading days only</span>
        </>
      }
    >
      <ul className="eg-list">
        {clockRows(g).map((r) => (
          <li key={r.does} className="lh-row is-two is-clock">
            <span className="ey-n">{r.set ? <Set_>{r.at}</Set_> : r.at}</span>
            <span>{r.does}</span>
          </li>
        ))}
      </ul>
      <Foot>
        <More to="/ladder/summary">Today</More>
      </Foot>
    </Card>
  );
}

const FILLS_HELP = help("How paper reads a fill", [
  ["No order", "Paper reads one quote per minute and sends no order."],
  ["The same day", "A lot can be bought and sold on one day, and a sold lot frees its place at once."],
]);

const Pairs = ({ rows }: { rows: ReadonlyArray<[string, string]> }) => (
  <ul className="eg-list">
    {rows.map(([word, means]) => (
      <li key={word} className="lh-row is-two is-clock">
        <b>{word}</b>
        <span>{means}</span>
      </li>
    ))}
  </ul>
);

export function FillsCard() {
  return (
    <Card
      title="How paper reads a fill"
      collapseKey="ladder-help-fills"
      className="fl-w6 pf-cq"
      help={FILLS_HELP}
      warnings={<span className="chip">paper only</span>}
    >
      <Pairs rows={FILLS} />
      <Foot>
        <More to="/ladder/decisions">Decisions</More>
        <More to="/ladder/costs">Costs</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- what stops a live buy */

const STOPS_HELP = help("What can stop a live buy", [
  ["Hover or press one", "It says what the limit means and, where it matters, what happens to a buy already waiting."],
  ["Buys only", "The halt flag and the loss limit stop buys only."],
  [
    "Disarming by hand",
    "No new buy from that moment. The loop cancels each waiting buy, and the arm ends once none is left. Sells stay at the broker. In a dry run it sends nothing, so cancel a buy left from before yourself.",
  ],
  [
    "A switch turned off",
    "With live or its sign-off off, the loop cancels waiting buys and places nothing, so a buy that fills first gets no sell. A standing arm ends too. In a dry run it cancels nothing. With the whole ladder off the loop stops and cancels nothing: disarm first, and wait for the arm to end.",
  ],
]);

function StopTag({ s }: { s: Stop }) {
  return (
    <WarnChip
      tone="plain"
      label={
        <>
          {s.what}
          {s.limit !== undefined && (
            <em>
              {s.limit === null
                ? NR
                : s.around!.map((w, i) => (
                    <span key={i}>
                      {w}
                      {i < s.limit!.length && (s.codes.includes("no_fresh_quote") ? s.limit![i] : <Set_>{s.limit![i]}</Set_>)}
                    </span>
                  ))}
            </em>
          )}
        </>
      }
      title={s.what}
    >
      <p>{s.means}</p>
    </WarnChip>
  );
}

export function StopsCard({ g }: { g: LadderGuide }) {
  return (
    <Card
      title="What can stop a live buy"
      collapseKey="ladder-help-stops"
      className="lv-12 pf-cq"
      help={STOPS_HELP}
      warnings={
        <>
          <Unset what="live" why={g.live_problem} />
          <span className="chip chip-bad">real money</span>
        </>
      }
    >
      <div className="eg-two lh-two">
        <div className="lh-tags">
          <h4>All must be true, or live sends no order</h4>
          <ul>
            {NEEDS.map(([what, means]) => (
              <li key={what}>
                <WarnChip tone="plain" label={what} title={what}>
                  <p>{means}</p>
                </WarnChip>
              </li>
            ))}
          </ul>
          <p>
            <b>A stop on buying cancels no sell.</b> Each waiting sell stays at the broker.
          </p>
        </div>
        <div className="lh-tags">
          <h4>Any one stops new buys</h4>
          <ul>
            {stops(g.live, g.rule.fresh_minutes).map((s) => (
              <li key={s.what}>
                <StopTag s={s} />
              </li>
            ))}
          </ul>
        </div>
      </div>
      <Foot>
        <More to="/live">Armed today? Live today</More>
        <More to="/ladder/decisions">Decisions</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- live against paper */

const BESIDE_HELP = help("Paper and live, side by side", [
  ["Never one figure", "Paper and live money are never added together."],
  [
    "Live's paper twin",
    "One paper arm can follow live's settings, its sizes and limits included, so the two can be compared. The paper sizes here are the other arms'.",
  ],
  ["Dry run", "While it is on, live sends nothing."],
  ["This page", "It cannot arm anything."],
]);

/** Each fund's own figure, or the one they share. */
function PerFund({
  p,
  of,
  as,
}: {
  p: LadderGuidePaper;
  of: (f: LadderGuidePaper["funds"][number]) => number | null;
  as: (v: number) => string;
}) {
  const one = new Set(p.funds.map(of)).size === 1;
  const said = one ? p.funds.slice(0, 1) : p.funds;
  return (
    <>
      {said.map((f, i) => (
        <span key={f.symbol}>
          {i > 0 && ", "}
          {!one && `${f.symbol} `}
          <Shared v={of(f)} as={as} />
        </span>
      ))}
    </>
  );
}

const paperSide = (p: LadderGuidePaper): Record<string, ReactNode> => ({
  arms: `${String(p.arms.length)}, never added together`,
  funds: <Set_>{p.funds.map((f) => f.symbol).join(", ") || "none"}</Set_>,
  size: <PerFund p={p} of={(f) => f.lot_dollars} as={dollars} />,
  open: (
    <>
      <PerFund p={p} of={(f) => f.max_open_lots} as={String} /> per fund, <Shared v={p.max_open_lots_total} as={String} /> in all
    </>
  ),
});
/** One size when every live fund shares it, else each fund's own. */
const liveSizes = (l: LadderGuideLive): string => {
  const sizes = Object.entries(l.sizes);
  const one = new Set(sizes.map(([, v]) => v)).size === 1;
  return one ? dollars(sizes[0]![1]) : sizes.map(([f, v]) => `${f} ${dollars(v)}`).join(", ");
};
const liveSide = (l: LadderGuideLive): Record<string, ReactNode> => ({
  arms: (
    <>
      One: <Set_>{armWords(l.arm)}</Set_>
    </>
  ),
  funds: (
    <>
      <Set_>{l.funds.join(", ")}</Set_> only
    </>
  ),
  size: <Set_>{liveSizes(l)}</Set_>,
  open: (
    <>
      <Set_>{l.lots}</Set_> in all
    </>
  ),
  ceiling: <Set_>{dollars(l.max_open_dollars)}</Set_>,
  dry: l.dry_run ? (
    <>
      <Set_>on</Set_>, so no order is sent
    </>
  ) : (
    <>
      <Set_>off</Set_>, so orders are real
    </>
  ),
});

export function BesideCard({ g }: { g: LadderGuide }) {
  const paper = g.paper === null ? null : paperSide(g.paper);
  const live = g.live === null ? null : liveSide(g.live);
  const rows: Array<[string, ReactNode, ReactNode]> = [
    ["Money", "None, a record only", "Real money"],
    ["Arms", paper?.["arms"] ?? NR, live?.["arms"] ?? NR],
    ["Funds", paper?.["funds"] ?? NR, live?.["funds"] ?? NR],
    ["Lot size", paper?.["size"] ?? NR, live?.["size"] ?? NR],
    ["Open lots", paper?.["open"] ?? NR, live?.["open"] ?? NR],
    ["Dollar ceiling", "None", live?.["ceiling"] ?? NR],
    ["Fills", "One quote per minute", "Resting orders; the broker's fills and fees"],
    ["Starts", "With the ladder on", "A person arms it"],
    ["Dry run", "Sends no order", live?.["dry"] ?? NR],
  ];
  return (
    <Card
      title="Paper and live, side by side"
      collapseKey="ladder-help-beside"
      className="lv-12 pf-cq"
      help={BESIDE_HELP}
      warnings={
        <>
          <Unset what="paper" why={g.paper_problem} />
          <Unset what="live" why={g.live_problem} />
          <span className="chip chip-bad">real money</span>
        </>
      }
    >
      <table className="lh-beside">
        <thead>
          <tr>
            <td />
            <th scope="col">Paper</th>
            <th scope="col">Live</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([what, p, l]) => (
            <tr key={what}>
              <th scope="row">{what}</th>
              <td>{p}</td>
              <td>{l}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <Foot>
        <More to="/ladder/arms?mode=live">Live beside its twin, on arms</More>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- where to look, and the words */

export function TabsCard() {
  return (
    <Card title="Every tab, by its question" collapseKey="ladder-help-tabs" className="fl-w6 pf-cq">
      <ul className="eg-list">
        {TABS.map((t) => (
          <li key={t.id} className="lh-row is-two is-clock">
            <Link to={`/ladder/${t.id}`}>{t.label}</Link>
            <span>{t.asks}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function WordsCard({ oldDays }: { oldDays: number }) {
  return (
    <Card title="Words used here" collapseKey="ladder-help-words" className="fl-w6 pf-cq">
      <Pairs rows={words(oldDays)} />
      <Foot>
        <GuideTo to="/help/strategy-pages#ladder-ladder">The full guide</GuideTo>
      </Foot>
    </Card>
  );
}

/* ---------------------------------------------------------------- the page */

const why = (e: unknown) => (e instanceof Error ? e.message : "it gave no reason");

export function LadderHelp() {
  const guide = useLadderGuide();
  const studies = useStudies();
  const g = guide.data?.data ?? null;
  if (g === null && (guide.isError || guide.data !== undefined))
    return <Unread error={guide.data?.error ?? why(guide.error)} what="the ladder's settings" />;
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <Section concept="edge" tag={null} question="Does the rule make money?">
        {g === null ? (
          <Card title="What it does" collapseKey="ladder-help-what" className="fl-w6 pf-cq">
            <CardWait shape="table" />
          </Card>
        ) : (
          <WhatCard g={g} />
        )}
        <TestsCard board={studies.data} failed={studies.data === undefined && studies.isError ? why(studies.error) : null} />
      </Section>
      {g !== null && (
        <>
          <Section concept="stand" tag={null} question="What happens in a falling week?">
            <WeekCard x={g.example} />
          </Section>
          <Section concept="income" tag={null} question="When does it act?">
            <ClockCard g={g} />
            <FillsCard />
          </Section>
          <Section concept="risk" tag={null} question="What can stop a live buy?">
            <StopsCard g={g} />
          </Section>
          <Section concept="stand" tag={null} question="How is live different from paper?">
            <BesideCard g={g} />
          </Section>
          <Section concept="income" tag={null} question="Where do I look, and what do the words mean?">
            <TabsCard />
            <WordsCard oldDays={g.rule.old_days} />
          </Section>
        </>
      )}
    </div>
  );
}
