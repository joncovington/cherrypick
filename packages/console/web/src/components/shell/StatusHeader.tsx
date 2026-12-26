import { useOverview, useStatus } from "../../lib/api";
import { setViewMode, useViewMode } from "../../lib/viewMode";
import { HeaderProblems } from "./HeaderProblems";
import { Key, SearchGlyph } from "./Key";

/**
 * The top bar, on every page: what is wrong with the suite on the left (`HeaderProblems`, empty when
 * nothing is), then the session in words (the watchdog's own verdict, read off the overview payload),
 * the search button, the simple/detail view switch and the clock. The market is in the bottom `StatusBar`.
 *
 * It carries no brand: the brand block is the rail's head, which spans the full window height.
 */
export function StatusHeader({ onSearch }: { onSearch: () => void }) {
  const { data } = useStatus();
  const wd = useOverview().data?.watchdog;
  const view = useViewMode();
  return (
    <header className="status-header">
      <HeaderProblems />
      <div className="status-right">
        {/* No pill until the watchdog has reported once: an absent state file reads as "not a
            trading day", which is what a fresh install showed on a weekday for its first minutes. */}
        {wd && wd.ts !== null && (
          <span
            className="status-session"
            title={wd.isTradingDay ? (wd.inSession ? "market open" : "trading day, closed") : "non-trading day"}
          >
            {/* The short word is for a tablet, where the problems on the left need the room (styles.css). */}
            <span className="status-long">
              {wd.isTradingDay ? (wd.inSession ? "Trading day, open" : "Trading day, closed") : "Not a trading day"}
            </span>
            <span className="status-short">{wd.isTradingDay ? (wd.inSession ? "open" : "closed") : "no session"}</span>
          </span>
        )}
        <button
          type="button"
          className="search-btn"
          aria-label="Search the console"
          aria-keyshortcuts="Control+K"
          title="search (Ctrl+K)"
          onClick={onSearch}
        >
          <SearchGlyph />
          <span className="search-word">Search</span>
          <Key>Ctrl K</Key>
        </button>
        <div className="mode-toggle view-toggle" role="group" aria-label="view">
          <button
            type="button"
            className={`mode-btn ${view === "simple" ? "active" : ""}`}
            aria-pressed={view === "simple"}
            title="each module's summary, main chart, performance and positions"
            onClick={() => setViewMode("simple")}
          >
            simple
          </button>
          <button
            type="button"
            className={`mode-btn ${view === "detail" ? "active" : ""}`}
            aria-pressed={view === "detail"}
            title="every tab: the tables, gates, regimes and study slides too"
            onClick={() => setViewMode("detail")}
          >
            detail
          </button>
        </div>
        <div className="status-clock">
          {data ? (
            <span title={`${data.nowEt} Eastern time`}>
              {/* "11/9/2026, 10:28:35 PM": a tablet shows the time alone (styles.css). */}
              {data.nowEt.includes(", ") && <span className="status-long">{data.nowEt.slice(0, data.nowEt.indexOf(", ") + 2)}</span>}
              {data.nowEt.includes(", ") ? data.nowEt.slice(data.nowEt.indexOf(", ") + 2) : data.nowEt} ET
            </span>
          ) : (
            <span className="skeleton skeleton-text" style={{ width: "11rem" }} />
          )}
        </div>
      </div>
    </header>
  );
}
