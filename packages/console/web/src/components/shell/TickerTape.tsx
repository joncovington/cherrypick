import { useEffect, useRef, useState, type FocusEvent, type PointerEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { FuturesTickerEntry, TapeEntry, TapeGroup } from "@console/shared";
import { useFuturesTicker, useTape } from "../../lib/api";
import { useQuote } from "../../lib/useQuote";
import { useReducedMotion } from "../../lib/useReducedMotion";
import { chartHref } from "../../pages/Chart/chartRoute";
import { liveEntryFor, liveLabel } from "../../pages/Intraday/liveSymbols";
import { chipState, formatChange, formatPrice, quoteTitle } from "./FuturesTicker";

/**
 * The status bar's scrolling tape: every symbol the streamer is asked for, options left out, by group.
 * `/api/tape` prices it from the stream cache in one poll, so it holds no quote subscription of its own.
 * /GC and /ZB are the exception: a narrow bar has no room to fix them on the left, so they join the tape
 * there (styles.css shows them) on the quotes the fixed ticker already holds.
 *
 * Two laps run side by side and the pair moves by one lap's width, so the join never shows. The second
 * is for the eye alone: hidden from a screen reader and out of the tab order. The stylesheet's animation
 * has a fixed length and its playback rate is set from the lap's width and the configured speed, because
 * changing an animation's length moves it to a different place mid-lap and changing its rate does not.
 */

/** The stylesheet's `ticker-tape` animation length, in seconds. */
export const BASE_LAP_S = 100;

/** The playback rate that moves a lap of this width at this many pixels a second. */
export function playbackRate(lapWidth: number, pxPerSecond: number): number {
  return lapWidth > 0 ? (BASE_LAP_S * pxPerSecond) / lapWidth : 1;
}

/** The stylesheet's fade at each end of the tape. */
const EDGE_FADE_PX = 24;

/** Fixed on the left of a wide bar only (`FuturesTicker`'s fourth and fifth). */
const NARROW_ONLY = new Set(["GC", "ZB"]);

/** The groups the Charts page can draw. It has no chart for the other futures, or for an index but SPX and NDX. */
const CHARTED_GROUPS = new Set(["ETFs", "Sectors", "Stocks"]);
const CHARTED_INDEXES = new Set(["SPX", "NDX"]);

/** A symbol the feed carries live opens on five minutes, any other on its daily chart. */
function tapeHref(symbol: string): string {
  return chartHref(symbol, liveEntryFor(symbol, []) !== undefined || symbol.startsWith("/") ? "5m" : "1d");
}

function detailLines(e: TapeEntry): string[] {
  const product = e.product ?? "";
  return [
    [e.label, e.contract].filter((s) => s !== null).join(", "),
    e.change !== null ? `Prior close ${formatPrice(product, e.price - e.change)}` : null,
    e.change !== null ? `${formatChange(product, e.change)} on the day` : null,
    e.expiration !== null ? `Expires ${e.expiration}` : null,
    e.fresh ? null : "No recent trade: the last stored price, with no change shown",
  ].filter((s) => s !== null);
}

/** Shows an element's detail, or hides it; `reveal` first moves the tape so the element is in view. */
type Show = (el: HTMLElement | null, lines: string[], reveal?: boolean) => void;

/**
 * Move the tape so a focused item is in view. An item that has gone past the left edge is out of reach of
 * the browser's own scroll to focus, and focus stops the tape where it is.
 */
function revealItem(run: HTMLElement | null, el: HTMLElement): void {
  const lap = run?.firstElementChild;
  const moving = run?.getAnimations()[0];
  if (!run || !lap || moving === undefined) return;
  const into = el.getBoundingClientRect().left - run.getBoundingClientRect().left - EDGE_FADE_PX;
  moving.currentTime = (Math.max(0, into) / lap.getBoundingClientRect().width) * BASE_LAP_S * 1000;
  if (run.parentElement) run.parentElement.scrollLeft = 0;
}

/** One symbol: a link to its chart where there is one, and its detail on hover or keyboard focus. */
function Item({
  label,
  price,
  pct,
  muted,
  href,
  lines,
  copy,
  show,
  narrow = false,
}: {
  label: string;
  price: string;
  pct: number | null;
  muted: boolean;
  href: string | null;
  lines: string[];
  copy: boolean;
  show: Show;
  narrow?: boolean;
}) {
  const tone = pct === null || pct === 0 ? "" : pct > 0 ? " tape-up" : " tape-down";
  const cls = `tape-item${tone}${muted ? " tape-muted" : ""}${narrow ? " tape-narrow" : ""}`;
  const body: ReactNode = (
    <>
      <span className="tape-symbol">{label}</span>
      <span className="tape-price">{price}</span>
      {pct !== null && (
        <span className="tape-change">
          {pct > 0 ? "▲" : pct < 0 ? "▼" : ""}
          {Math.abs(pct).toFixed(2)}%
        </span>
      )}
    </>
  );
  const on = {
    className: cls,
    // A mouse or the keyboard only: a tap also enters and focuses, and nothing would take the card away.
    onPointerEnter: (ev: PointerEvent<HTMLElement>) => ev.pointerType === "mouse" && show(ev.currentTarget, lines),
    onPointerLeave: () => show(null, []),
    onFocus: (ev: FocusEvent<HTMLElement>) => ev.currentTarget.matches(":focus-visible") && show(ev.currentTarget, lines, true),
    onBlur: () => show(null, []),
    onClick: () => show(null, []),
  };
  return href === null ? (
    <span {...on}>{body}</span>
  ) : (
    <Link to={href} {...on} tabIndex={copy ? -1 : undefined}>
      {body}
    </Link>
  );
}

/** /GC or /ZB where the bar has no room to fix them, on the fixed ticker's own quote and rule. */
function QuotedItem({ entry, copy, show }: { entry: FuturesTickerEntry; copy: boolean; show: Show }) {
  const q = useQuote(entry.streamerSymbol ?? "");
  const { price, changePct, tone } = chipState(q);
  return (
    <Item
      narrow
      label={entry.label}
      price={price === undefined ? "—" : formatPrice(entry.product, price)}
      pct={changePct ?? null}
      muted={tone === "futures-chip-cached"}
      href={tapeHref(liveLabel(entry.product))}
      lines={quoteTitle(entry, q)}
      copy={copy}
      show={show}
    />
  );
}

function Lap({ groups, quoted, copy, show }: { groups: TapeGroup[]; quoted: FuturesTickerEntry[]; copy: boolean; show: Show }) {
  const futures = groups.find((g) => g.name === "Futures");
  const rest = groups.filter((g) => g !== futures);
  const items = (g: TapeGroup) =>
    g.entries.map((e) => (
      <Item
        key={e.symbol}
        label={e.label}
        price={formatPrice(e.product ?? "", e.price)}
        pct={e.changePct}
        muted={!e.fresh}
        href={CHARTED_GROUPS.has(g.name) || CHARTED_INDEXES.has(e.symbol) ? tapeHref(e.symbol) : null}
        lines={detailLines(e)}
        copy={copy}
        show={show}
      />
    ));
  return (
    <div className="tape-lap" aria-hidden={copy ? true : undefined}>
      {(futures !== undefined || quoted.length > 0) && (
        <>
          <span className={futures === undefined ? "tape-group tape-narrow" : "tape-group"}>Futures</span>
          {quoted.map((e) => (
            <QuotedItem key={e.product} entry={e} copy={copy} show={show} />
          ))}
          {futures !== undefined && items(futures)}
        </>
      )}
      {rest.map((g) => [
        <span key={g.name} className="tape-group">
          {g.name}
        </span>,
        ...items(g),
      ])}
    </div>
  );
}

export function TickerTape() {
  const { data } = useTape();
  const contracts = useFuturesTicker().data;
  const [paused, setPaused] = useState(false);
  const [tip, setTip] = useState<{ left: number; bottom: number; lines: string[] } | null>(null);
  const run = useRef<HTMLDivElement>(null);
  const still = useReducedMotion();
  const speed = data?.speedPxPerSecond;
  const hasTape = data !== undefined && data.groups.length > 0;

  useEffect(() => {
    const el = run.current;
    const lap = el?.firstElementChild;
    if (!el || !lap || speed === undefined) return;
    const pace = () => {
      for (const a of el.getAnimations()) a.updatePlaybackRate(playbackRate(lap.getBoundingClientRect().width, speed));
    };
    pace();
    const watch = new ResizeObserver(pace);
    watch.observe(lap);
    return () => watch.disconnect();
  }, [speed, hasTape, still]);

  const show: Show = (el, lines, reveal = false) => {
    if (el === null) return setTip(null);
    if (reveal) revealItem(run.current, el);
    const r = el.getBoundingClientRect();
    setTip({ left: Math.max(8, Math.min(r.left, window.innerWidth - 268)), bottom: window.innerHeight - r.top + 8, lines });
  };
  const quoted = (contracts?.entries ?? []).filter((e) => NARROW_ONLY.has(e.product));
  if (!hasTape) {
    return (
      <div className="tape tape-empty" title={data?.degraded?.reason}>
        {/* A narrow bar has hidden these two from the fixed futures, tape or no tape. */}
        {quoted.map((e) => (
          <QuotedItem key={e.product} entry={e} copy={false} show={() => undefined} />
        ))}
        {data !== undefined && <span>{data.degraded !== undefined ? "ticker tape unavailable" : "no streamed symbols yet"}</span>}
      </div>
    );
  }

  return (
    <div className={paused ? "tape-box is-paused" : "tape-box"}>
      <div
        className="tape"
        role="group"
        aria-label="ticker tape"
        // Focusing a link off the edge makes the browser scroll the clipped box to it. Put it back after.
        onBlur={(e) => {
          if (!still && !e.currentTarget.contains(e.relatedTarget as Node | null)) e.currentTarget.scrollLeft = 0;
        }}
      >
        <div className="tape-run" ref={run}>
          <Lap groups={data.groups} quoted={quoted} copy={false} show={show} />
          {!still && <Lap groups={data.groups} quoted={quoted} copy show={show} />}
        </div>
      </div>
      {!still && (
        <button
          type="button"
          className="tape-pause"
          aria-pressed={paused}
          aria-label="pause the ticker tape"
          title={paused ? "play the ticker tape" : "pause the ticker tape"}
          onClick={() => setPaused(!paused)}
        >
          <svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
            {paused ? <path d="M5 3l8 5-8 5z" /> : <path d="M4 3h3v10H4zM9 3h3v10H9z" />}
          </svg>
        </button>
      )}
      {tip !== null && (
        <div className="tape-tip" role="tooltip" style={{ left: tip.left, bottom: tip.bottom }}>
          {tip.lines.map((l) => (
            <span key={l}>{l}</span>
          ))}
        </div>
      )}
    </div>
  );
}
