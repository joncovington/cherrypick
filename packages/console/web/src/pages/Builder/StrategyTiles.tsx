import type { BuilderSchema } from "@console/shared";
import { StrategyShape } from "./PayGraph";

/** The module's strategies as cards in its own order, each with the shape it makes; one the module cannot
 *  build yet is shown switched off, with why. Picking one fills in the legs. */
export function StrategyTiles({
  schema,
  picked,
  onPick,
}: {
  schema: BuilderSchema;
  /** The strategy the legs came from; none on the start page. */
  picked?: string;
  onPick: (name: string) => void;
}) {
  const all = schema.strategy?.strategies ?? {};
  const groups = schema.words?.strategy_groups ?? [];
  const group = (k: string) => groups.indexOf(schema.words?.strategies[k]?.group ?? "Custom");
  const names = Object.keys(all).sort((a, b) => group(a) - group(b));
  return (
    <div className="bld-tiles" role="group" aria-label="Strategies">
      {names.map((k) => {
        const s = all[k]!;
        return (
          <button
            key={k}
            type="button"
            className={picked === k ? "bld-tile is-on" : "bld-tile"}
            aria-pressed={picked === undefined ? undefined : picked === k}
            disabled={!s.available}
            title={s.available ? s.about : `Not available yet: it ${s.why ?? "cannot be built"}`}
            onClick={() => onPick(k)}
          >
            <StrategyShape name={k} />
            <span>{s.label.split(" · ")[0]}</span>
          </button>
        );
      })}
    </div>
  );
}
