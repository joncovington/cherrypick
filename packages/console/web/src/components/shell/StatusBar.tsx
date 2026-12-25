import { FuturesTicker } from "./FuturesTicker";
import { TickerTape } from "./TickerTape";
import { VersionChip } from "./VersionChip";

/**
 * The status bar along the bottom of every page: the market. The five futures stay put on the left, the
 * streamer's other symbols scroll past beside them, and the suite's version ends the bar (on a phone only
 * while an update is out). What is wrong with the suite is in the top bar (`HeaderProblems`).
 */
export function StatusBar() {
  return (
    <div className="statusbar-wrap">
      <div className="statusbar">
        <FuturesTicker />
        <TickerTape />
        <VersionChip />
      </div>
    </div>
  );
}
