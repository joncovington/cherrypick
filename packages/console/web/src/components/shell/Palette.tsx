import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router-dom";
import { MODULE_LABEL, isModuleId } from "../../lightbox/moduleOrder";
import { useFuturesTicker, useScorecard, useTechnicalsChart } from "../../lib/api";
import { marked, openingGroups, pageEntries, recentPages, searchEntries, wordsOf, type Entry } from "../../lib/palette";
import { useFeatures } from "../../lib/useFeatures";
import { useLiveLoopsInUse } from "../../lib/useLiveToday";
import { isFeatureOn, isModuleVisible } from "../../lib/visibility";
import { statusWord, studyHref, useStudies } from "../../pages/Backtest/studyIndex";
import { chartHref } from "../../pages/Chart/chartRoute";
import { rowHref } from "../../pages/Compare/ScorecardTab";
import { CASH_INSTRUMENTS, liveLabel } from "../../pages/Intraday/liveSymbols";
import { ModalShell } from "../ModalShell";
import { Key, SearchGlyph } from "./Key";

/**
 * The search box (Ctrl+K, or Search in the top bar): type part of a page, an arm, a study or a symbol,
 * and Enter opens it. It only goes places. Loaded when first opened; its lists are the reads the pages
 * already make, so the pages are there at once and the rest join as they arrive.
 */

/** Every arm, automation, study and symbol the console has a page for. `pending` while one is unread. */
function useEntries(): { pages: Entry[]; rest: Entry[]; pending: boolean } {
  const features = useFeatures();
  const inUse = useLiveLoopsInUse(features);
  const scorecard = useScorecard();
  const studies = useStudies();
  const charts = useTechnicalsChart();
  const futures = useFuturesTicker();
  const pages = useMemo(() => pageEntries(features, inUse), [features, inUse]);
  const rest = useMemo(() => {
    const arms = (scorecard.data?.rows ?? [])
      .filter((r) => isModuleVisible(r.module, features))
      .map((r): Entry => {
        const module = isModuleId(r.module) ? MODULE_LABEL[r.module] : r.module;
        const detail = r.module === "automations" ? "automation" : `${module} arm`;
        return { kind: "Arms", name: r.arm, detail, to: rowHref(r) ?? `/${r.module}/performance` };
      });
    const board = (studies.data?.data?.rows ?? []).map((r): Entry => ({
      kind: "Studies",
      name: `${r.id} · ${r.title}`,
      detail: statusWord(r.status),
      to: studyHref(r.study),
    }));
    const live = [...CASH_INSTRUMENTS, ...(futures.data?.entries ?? [])].map((e) => liveLabel(e.product));
    const daily = isFeatureOn("technicals", features) ? (charts.data?.index.symbols ?? []).map((s) => s.symbol) : [];
    const symbols = [
      ...live.map((s): Entry => ({ kind: "Symbols", name: s, detail: "live chart", to: chartHref(s, "5m") })),
      ...daily
        .filter((s) => !live.includes(s))
        .map((s): Entry => ({ kind: "Symbols", name: s, detail: "daily chart", to: chartHref(s, "1d") })),
    ];
    return [...arms, ...board, ...symbols];
  }, [scorecard.data, studies.data, charts.data, futures.data, features]);
  return { pages, rest, pending: scorecard.isLoading || studies.isLoading || charts.isLoading };
}

const LIST = "palette-hits";

export function Palette({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const { pages, rest, pending } = useEntries();
  const [query, setQuery] = useState("");
  const [at, setAt] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [recent] = useState(recentPages);
  // After the shell's own effect, which gives the box the focus.
  useEffect(() => input.current?.focus({ preventScroll: true }), []);

  const words = wordsOf(query);
  const groups = words.length === 0 ? openingGroups(pages, recent, window.location.pathname) : searchEntries([...pages, ...rest], query);
  const hits = groups.flatMap((g) => g.entries);
  const sel = Math.min(at, Math.max(0, hits.length - 1));

  const go = (e: Entry | undefined) => {
    if (e === undefined) return;
    onClose();
    navigate(e.to);
  };
  const move = (to: number) => {
    setAt(to);
    list.current?.querySelector(`#${LIST}-${String(to)}`)?.scrollIntoView({ block: "nearest" });
  };
  const onKeyDown = (e: KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") onClose();
    // An Enter that finishes composing a character is not a choice.
    else if (e.key === "Enter" && !e.nativeEvent.isComposing && e.target === input.current) go(hits[sel]);
    else if (e.key === "ArrowDown" && hits.length > 0) move((sel + 1) % hits.length);
    else if (e.key === "ArrowUp" && hits.length > 0) move((sel - 1 + hits.length) % hits.length);
    else return;
    e.preventDefault();
  };

  let n = -1;
  return (
    <ModalShell wrap="pal-wrap" scrim="help-scrim" className="pal-box" labelledBy="palette-title" onClose={onClose} onKeyDown={onKeyDown}>
      <h2 id="palette-title" className="visually-hidden">
        Search the console
      </h2>
      <div className="pal-in">
        <SearchGlyph />
        <input
          ref={input}
          type="text"
          role="combobox"
          aria-expanded={hits.length > 0}
          aria-controls={LIST}
          aria-activedescendant={hits.length > 0 ? `${LIST}-${String(sel)}` : undefined}
          aria-autocomplete="list"
          aria-label="Page, arm, study or symbol"
          placeholder="Page, arm, study or symbol"
          autoComplete="off"
          spellCheck={false}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setAt(0);
          }}
        />
        <button type="button" className="help-x pal-x" aria-label="Close" onClick={onClose}>
          ×
        </button>
      </div>
      <div className="pal-list" id={LIST} ref={list} role="listbox" aria-label="Results">
        {groups.map((g) => (
          <div key={g.title} role="group" aria-label={g.title}>
            <div className="pal-kind" aria-hidden="true">
              {g.title}
            </div>
            {g.entries.map((e) => {
              n += 1;
              const i = n;
              return (
                <button
                  key={`${e.to} ${e.name}`}
                  type="button"
                  role="option"
                  id={`${LIST}-${String(i)}`}
                  className="pal-hit"
                  aria-selected={i === sel}
                  tabIndex={-1}
                  onPointerMove={() => i !== sel && setAt(i)}
                  onClick={() => go(e)}
                >
                  <span className="pal-name" title={e.name}>
                    {marked(e.name, words).map((p, k) => (p.hit ? <mark key={k}>{p.text}</mark> : p.text))}
                  </span>
                  {e.detail !== undefined && <span className="pal-detail">{e.detail}</span>}
                  {e.keys !== undefined && (
                    <span className="pal-keys" aria-hidden="true">
                      {e.keys.map((k) => (
                        <Key key={k}>{k}</Key>
                      ))}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        ))}
      </div>
      <p className="pal-note" role="status">
        {words.length > 0 && pending
          ? "Still reading arms, studies and symbols…"
          : words.length > 0 && hits.length === 0
            ? "Nothing matches. Try a page, an arm, a study or a symbol."
            : ""}
      </p>
      <div className="pal-foot" aria-hidden="true">
        <span>
          <Key>↑</Key> <Key>↓</Key> move
        </span>
        <span>
          <Key>Enter</Key> open
        </span>
        <span>
          <Key>Esc</Key> close
        </span>
        <span>
          <Key>?</Key> on any page lists every shortcut
        </span>
      </div>
    </ModalShell>
  );
}
