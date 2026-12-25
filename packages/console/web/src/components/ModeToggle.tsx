import type { TradingMode } from "@console/shared";

/** `underlined` draws it as the selection toggles beside it do, in place of the sliding pill. */
export function ModeToggle({
  mode,
  onChange,
  underlined = false,
}: {
  mode: TradingMode;
  onChange: (mode: TradingMode) => void;
  underlined?: boolean;
}) {
  return (
    <div className="mode-toggle" role="group" aria-label="trading mode">
      {!underlined && <span className={`mode-pill ${mode === "live" ? "mode-pill-live" : ""}`} aria-hidden="true" />}
      <button
        type="button"
        className={mode === "paper" ? "mode-btn active" : "mode-btn"}
        aria-pressed={mode === "paper"}
        onClick={() => onChange("paper")}
      >
        Paper
      </button>
      <button
        type="button"
        className={mode === "live" ? "mode-btn active mode-btn-live" : "mode-btn"}
        aria-pressed={mode === "live"}
        onClick={() => onChange("live")}
      >
        Live
      </button>
    </div>
  );
}
