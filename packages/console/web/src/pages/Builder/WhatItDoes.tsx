import { useId, useState, type ReactNode } from "react";
import type { BuilderPayoff } from "@console/shared";
import { Card } from "../../components/DataTable";
import { ModalShell } from "../../components/ModalShell";
import { WarnChip } from "../../components/WarnChip";
import { clock12 } from "../../lib/earningsToday";
import { help, shortDay } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Foot } from "../Meic/SummarySlide";
import { PayGraph } from "./PayGraph";
import type { Payoff } from "./BuilderForm";
import { Marked, type Seg } from "./sentence";
import { Chain, exampleWords } from "./TradeShape";

/**
 * What an automation does, on one card: its rules as a sentence, the most one contract can make or lose,
 * and the one graph. A draft and a saved automation draw the same card. The money is an example the module
 * placed on real quotes; with none to place it on, the graph is the rule's shape and no money is shown.
 */

const HELP = help("What it will do", [
  ["The sentence", "Every rule the paper loop reads, in the automations module's own words. What you set is in bold."],
  ["The money", "An example for one contract at the prices named in the chip, in the middle of the bid and ask, before fees and slippage."],
  ["The graph", "What one contract makes or loses at each price when it expires. Without prices it shows the shape alone."],
  ["Two expiries", "A calendar or a diagonal is drawn at its first expiry. Its best result is a model's estimate, not a limit."],
  [
    "Would it enter now?",
    "The engine's own decision at this moment, as paper would make it. It stops at the first rule that says no, so the ones behind it are not reached. Nothing is written or placed.",
  ],
]);

const EXAMPLE = "It shows where the rules land, and is not a trade.";

/** Where the example's prices come from, or why there are none. */
function SourceChip({ p }: { p: BuilderPayoff }) {
  if (p.state === "placed" && p.source) {
    const [day, time] = p.source.at.split("T");
    const at = `${shortDay(day!)}${time ? `, ${clock12(time.slice(0, 5))}` : ""}`;
    return (
      <WarnChip tone="plain" label={p.source.kind === "live" ? "live prices" : `prices of ${shortDay(day!)}`} title={`Prices of ${at}`}>
        {exampleWords(p)} {EXAMPLE}
      </WarnChip>
    );
  }
  if (p.state === "invalid") return <span className="chip chip-warn">not complete</span>;
  return (
    <WarnChip tone="plain" label="no prices" title="No example yet">
      {p.error ? (
        <p>The example could not be read: {p.error}</p>
      ) : p.live && p.live === p.recorded ? (
        <p>{p.live}.</p>
      ) : (
        <>
          <p>On live quotes: {p.live ?? "none"}.</p>
          <p>On the last recorded session: {p.recorded ?? "none"}.</p>
        </>
      )}
    </WarnChip>
  );
}

/** The most one contract makes and loses. A side with no limit says so; a far leg's peak is the model's. */
function Money({ p }: { p: BuilderPayoff }) {
  const best = p.modeled ? p.modeled.peak : (p.max_profit ?? null);
  const worst = p.max_loss ?? null;
  return (
    <div className="bld-two">
      <Lead value={best === null ? "no limit" : <Cash v={best} />} unit={p.modeled ? "about, at most" : "at most"}>
        {p.modeled ? "per contract before costs, by a model" : "per contract before costs"}
      </Lead>
      <Lead value={worst === null ? "no limit" : <Cash v={worst === 0 ? 0 : -Math.abs(worst)} />} unit="at worst">
        per contract before costs
      </Lead>
    </div>
  );
}

function ChainBox({ p, onClose }: { p: BuilderPayoff; onClose: () => void }) {
  const id = useId();
  return (
    <ModalShell wrap="help-wrap" scrim="help-scrim" className="help-box bld-chain-box" labelledBy={id} onClose={onClose}>
      <div className="help-head">
        <div>
          <div className="help-kick">What it will do</div>
          <h3 id={id} className="help-title">
            Where each leg lands
          </h3>
        </div>
        <button type="button" className="help-x" aria-label="Close" onClick={onClose}>
          ×
        </button>
      </div>
      <div className="help-body">
        <p>
          {exampleWords(p)} {EXAMPLE} Strikes are named by their distance from the one nearest the price.
        </p>
        <Chain p={p} />
      </div>
    </ModalShell>
  );
}

export function WhatItDoes({
  title = "What it will do",
  said,
  payoff,
  chips,
  foot,
  children,
}: {
  title?: string;
  said: Seg[] | null;
  payoff: Payoff;
  chips?: ReactNode;
  /** The card's links, beside the one that opens the chain. */
  foot?: ReactNode;
  /** What sits under the graph: the buttons and what they answered. */
  children?: ReactNode;
}) {
  const [chain, setChain] = useState(false);
  const p = payoff.data ?? payoff.last;
  const placed = p?.state === "placed";
  return (
    <Card
      title={title}
      collapseKey="automations-builder-does"
      className="bld-does"
      help={HELP}
      warnings={
        <>
          {chips}
          {!payoff.empty && p && <SourceChip p={p} />}
        </>
      }
    >
      {said && (
        <p className="bld-say">
          <Marked segs={said} />
        </p>
      )}
      {payoff.empty ? (
        <p className="bld-hint">Add a leg to see what the trade makes and loses.</p>
      ) : !p ? (
        <p className="bld-hint" aria-busy="true">
          Placing the legs…
        </p>
      ) : (
        <>
          {placed ? (
            <div className={payoff.stale ? "is-stale" : undefined}>
              <Money p={p} />
            </div>
          ) : p.state === "invalid" ? (
            <p className="bld-hint">The legs are not complete yet: {(p.problems ?? []).slice(0, 2).join("; ")}</p>
          ) : (
            <p className="bld-hint">
              {p.error ? "The example could not be read" : "There are no prices to place it on now"}
              {(p.sketch?.curve.length ?? 0) > 1 ? ", so this is its shape without money." : "."}
            </p>
          )}
          {p.state !== "invalid" && <PayGraph p={p} stale={payoff.stale} />}
        </>
      )}
      {children}
      <Foot>
        {foot}
        {placed && (p.chain?.length ?? 0) > 0 && (
          <button type="button" className="pf-more" onClick={() => setChain(true)}>
            On the chain <span aria-hidden="true">›</span>
          </button>
        )}
      </Foot>
      {chain && p && <ChainBox p={p} onClose={() => setChain(false)} />}
    </Card>
  );
}
