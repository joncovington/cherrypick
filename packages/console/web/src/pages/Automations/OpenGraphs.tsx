/** One open trade since it opened, twice on the same days: its symbol's price with the strikes it sold, and its net. */
import type { AutomationOpenTrade } from "@console/shared";
import { graphScale, spreadLabels } from "../../lib/automationsDay";
import { dayTicks, placeIn, runs } from "../../lib/automationsOpen";
import { fmtGrouped } from "../../lib/format";
import { fmtUsd } from "../../components/summary/kit";
import { Legend, shortDay } from "../Earnings/EarningsParts";
import { RIGHT, strikeText } from "./AutomationDayPick";

interface Line {
  at: number;
  label: string;
  cls: "is-strike" | "is-zero";
}

function Plot({ t, which, lines, said }: { t: AutomationOpenTrade; which: "price" | "net"; lines: Line[]; said: string }) {
  const { path } = t;
  const drawn = runs(path, which);
  const all = drawn.flat();
  const { lo, hi } = graphScale(
    all.map((p) => p[1]),
    lines.map((l) => l.at),
  );
  const y = (v: number) => Math.min(100, Math.max(0, (100 * (hi - v)) / (hi - lo)));
  const off = (v: number) => v > hi || v < lo;
  const height = which === "price" ? 170 : 140;
  const labels = spreadLabels(
    lines.map((l) => y(l.at)),
    (100 * 16) / height,
  );
  const [first, last] = [all[0]!, all[all.length - 1]!];
  const at = ([x, v]: [number, number]) => ({ left: `${x.toFixed(2)}%`, top: `${y(v).toFixed(2)}%` });
  const ticks = dayTicks(path.sessions.length);
  return (
    <div className={`ad-plot ao-plot is-${which}`} role="img" aria-label={said} title={said}>
      {ticks
        .filter((i) => i > 0)
        .map((i) => (
          <i key={i} className="ao-night" style={{ left: `${((100 * i) / path.sessions.length).toFixed(2)}%` }} />
        ))}
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        {drawn.map((r, i) => (
          <polyline key={i} points={r.map(([x, v]) => `${x.toFixed(2)},${y(v).toFixed(2)}`).join(" ")} />
        ))}
      </svg>
      {lines.map((l, i) => (
        <div key={l.label}>
          {off(l.at) ? null : <i className={l.cls === "is-zero" ? "ao-zero" : "ad-strike"} style={{ top: `${y(l.at).toFixed(2)}%` }} />}
          <span className={`ao-label ${l.cls}`} style={{ top: `${labels[i]!.toFixed(2)}%` }}>
            {off(l.at) ? (l.at > hi ? "↑ " : "↓ ") : ""}
            {l.label}
          </span>
        </div>
      ))}
      {all.length > 1 ? <i className="ad-dot is-entry" style={at(first)} /> : null}
      <i className="ad-dot" style={at(last)} />
    </div>
  );
}

export function OpenGraphs({ t }: { t: AutomationOpenTrade }) {
  const { path } = t;
  const began = t.rolled ? "rolled" : "opened";
  if (t.net === null || path.points.length === 0)
    return <p className="muted ad-nopath">No price has been recorded for it yet. Its graphs start with the first one.</p>;
  const sold = new Map<string, Line>();
  for (const l of t.legs)
    if ((l.side ?? 0) < 0 && l.strike !== null) {
      const label = `${strikeText(l.strike)} ${RIGHT[l.right ?? ""] ?? l.right ?? ""}`;
      sold.set(label, { at: l.strike, label, cls: "is-strike" });
    }
  const strikes = [...sold.values()];
  const prices = runs(path, "price").flat();
  const { lo, hi } = graphScale(
    prices.map((p) => p[1]),
    strikes.map((s) => s.at),
  );
  const outside = strikes.some((s) => s.at > hi || s.at < lo);
  const n = path.sessions.length;
  return (
    <div className="ao-graphs">
      <h4>
        {t.symbol} since it {began}
      </h4>
      <Plot
        t={t}
        which="price"
        lines={strikes}
        said={`${t.symbol} since it ${began}: ${fmtGrouped(prices[0]![1])} then, ${fmtGrouped(prices[prices.length - 1]![1])} at its last price${strikes.length === 0 ? "" : `; it sold the ${strikes.map((s) => s.label).join(" and the ")}`}`}
      />
      <h4>Its net since it {began}</h4>
      <Plot
        t={t}
        which="net"
        lines={[{ at: 0, label: "$0", cls: "is-zero" }]}
        said={`Its net since it ${began}: best ${fmtUsd(t.best!)}, worst ${fmtUsd(t.worst!)}, now ${fmtUsd(t.net)}`}
      />
      <div className="ad-times ao-days" aria-hidden="true">
        {dayTicks(n).map((i) => (
          <span key={i} style={{ left: `${placeIn(path, i, path.openMinute + 195).toFixed(2)}%` }}>
            {shortDay(path.sessions[i]!.session)}
          </span>
        ))}
      </div>
      <Legend
        items={[
          ["ad-key is-path", t.symbol],
          ["ad-key ao-key is-net", "its net"],
          ...(strikes.length > 0 ? [["ad-key is-strike", "strikes sold"] as [string, string]] : []),
          ...(outside ? [["ad-key is-off", "arrow: a strike off the graph"] as [string, string]] : []),
          ["ad-key is-entry", t.rolled ? "rolled" : "entered"],
          ["ad-key is-last", "last"],
        ]}
      />
    </div>
  );
}
