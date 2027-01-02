import { useState } from "react";
import type { BuilderAutomation, BuilderSchema } from "@console/shared";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { help } from "../Earnings/EarningsParts";
import { Foot, More } from "../Meic/SummarySlide";
import { keepDraft, keptDraft, type KeptDraft } from "./draftKeep";
import { TestedChip } from "./SavedView";
import { StrategyTiles } from "./StrategyTiles";

/** Where the builder opens: a strategy to start a new automation from, and every saved one to read. */

const NEW_HELP = help("Start a new one", [
  ["A starting point", "A strategy fills in the legs. It is not a recommendation."],
  ["Custom", "Starts with no legs, and you add your own."],
]);
const SAVED_HELP = help("Open a saved one", [
  ["To read", "A saved automation opens to read. To change one you work on a copy, so its record stays true to its rules."],
  ["On and off", "On: its own switch and its group's are both on, so it trades on paper from its start date. Off: either one is off."],
  ["Retired", "Taken out of use, with its record kept."],
  ["Backtest", "What a finished backtest says about it, or that there is none."],
]);

type State = "on" | "off" | "retired";
const STATES: State[] = ["on", "off", "retired"];

/** Where an automation is listed, by the state the module gives it; an older module's by its switch. */
function stateOf(a: BuilderAutomation): State {
  if (a.state === "retired") return "retired";
  if (a.state) return a.state === "on" || a.state === "waiting" ? "on" : "off";
  return a.enabled ? "on" : "off";
}

/** The automations in one state whose name, structure, symbol or group holds every word typed. */
export function found(all: BuilderAutomation[], find: string): Record<State, BuilderAutomation[]> {
  const words = find.toLowerCase().split(/\s+/).filter(Boolean);
  const out: Record<State, BuilderAutomation[]> = { on: [], off: [], retired: [] };
  for (const a of all) {
    const hay = [a.name, a.structure ?? "", a.symbol, a.group ?? ""].join(" ").toLowerCase();
    if (words.every((w) => hay.includes(w))) out[stateOf(a)].push(a);
  }
  return out;
}

const ROWS = 12;

export function StartPage({
  schema,
  automations,
  onStrategy,
  onOpen,
  onDraft,
}: {
  schema: BuilderSchema;
  automations: BuilderAutomation[];
  onStrategy: (name: string) => void;
  onOpen: (name: string) => void;
  onDraft: (d: KeptDraft) => void;
}) {
  const [find, setFind] = useState("");
  const [state, setState] = useState<State>("on");
  const [all, setAll] = useState(false);
  const [draft, setDraft] = useState(keptDraft);
  const by = found(automations, find);
  // A search that finds nothing in the state shown, and something in another, shows that one.
  const shown = by[state].length === 0 && find.trim() ? (STATES.find((s) => by[s].length > 0) ?? state) : state;
  const list = by[shown];
  const rows = all ? list : list.slice(0, ROWS);
  return (
    <>
      <Section concept="add" question="What do you want to build?" tag={null}>
        <Card title="Start a new one" collapseKey="automations-builder-new" className="bld-start" help={NEW_HELP}>
          {draft && (
            <div className="bld-rebuild">
              <span>
                <b>{draft.name}</b> is not saved yet.
              </span>
              <button type="button" className="btn btn-primary" onClick={() => onDraft(draft)}>
                Pick it up
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  keepDraft(null);
                  setDraft(null);
                }}
              >
                Discard
              </button>
            </div>
          )}
          <p className="bld-hint bld-lede">
            Pick a strategy to fill in the legs. Every value stays yours to change, and it saves switched off.
          </p>
          <StrategyTiles schema={schema} onPick={onStrategy} />
        </Card>
      </Section>
      <Section concept="hist" question="Or look at one you have" tag={null}>
        <Card title="Open a saved one" collapseKey="automations-builder-saved" className="bld-start" help={SAVED_HELP}>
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
              {STATES.map((s) => (
                <button
                  key={s}
                  type="button"
                  className={s === shown ? "mode-btn active" : "mode-btn"}
                  aria-pressed={s === shown}
                  onClick={() => {
                    setState(s);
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
            <>
              <div className="bld-saved bld-saved-head" aria-hidden="true">
                <span>Automation</span>
                <span>Group</span>
                <span>State</span>
                <span>Backtest</span>
              </div>
              <ul className="bld-list">
                {rows.map((a) => (
                  <li key={a.name} className="bld-saved">
                    <button type="button" onClick={() => onOpen(a.name)}>
                      <b>{a.name}</b>
                      <small>{[a.structure, a.symbol].filter(Boolean).join(", ")}</small>
                    </button>
                    <span>{a.group ?? "none"}</span>
                    <span>
                      <span className={shown === "on" ? "chip chip-ok" : "chip"}>{shown}</span>
                    </span>
                    <span>
                      <TestedChip a={a} />
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
          <Foot>
            {list.length > ROWS && (
              <button type="button" className="pf-more" onClick={() => setAll(!all)}>
                {all ? "Show fewer" : `Show all ${String(list.length)}`}
              </button>
            )}
            <More to="/automations/groups">Groups</More>
          </Foot>
        </Card>
      </Section>
    </>
  );
}
