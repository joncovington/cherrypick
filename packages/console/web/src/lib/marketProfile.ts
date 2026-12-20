import type { CandleBar, MarketHolidaysPayload } from "@console/shared";

/**
 * One session's Market Profile (TPO), a MIRROR of `cherrypick.core.marketprofile.build_profile`.
 *
 * The Intraday chart draws the profile from the candles it already streams, so it needs the
 * derivation in the browser; a port of a derivation is only safe while it is checked, so both this
 * and the Python module answer `packages/core/tests/fixtures/marketprofile_cases.json`
 * (`web/test/marketProfile.test.ts` here, `tests/test_marketprofile.py` there). Change both or
 * neither. The rules, in brief (the module's docstring has them whole):
 *
 *  - Regular session 09:30-16:00 ET for every symbol, futures included; other bars are ignored.
 *  - 30-minute periods lettered A..M; a bar must sit inside one period (`barSeconds` divides it).
 *  - Rows are `floor(price / rowSize)`, a row's price its lower edge; a period's letters are the
 *    union of its bars' rows. Volume is spread evenly over each bar's rows.
 *  - POC: most TPOs, a tie to the row nearest the middle, then the lower. Value area: the CBOT
 *    two-row expansion to 70%, upward on a tie. IB: periods A and B's high and low.
 *
 * Chart only: it informs no decision anywhere in the suite.
 */

export const SESSION_OPEN_MIN = 9 * 60 + 30;
export const SESSION_CLOSE_MIN = 16 * 60;
export const PERIOD_MINUTES = 30;
export const VALUE_AREA_SHARE = 0.7;
export const LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
export const ROW_FRACTION = 0.0003;
const NICE = [1, 2, 2.5, 5];
const EDGE = 1e-9;

export interface ProfileRow {
  price: number;
  letters: string;
  volume: number;
}

export interface MarketProfile {
  session: string;
  rowSize: number;
  rows: ProfileRow[];
  periods: string;
  open: number;
  close: number;
  high: number;
  low: number;
  poc: number;
  val: number;
  vah: number;
  tpoTotal: number;
  ibLow: number | null;
  ibHigh: number | null;
  extensionUp: number | null;
  extensionDown: number | null;
  tailHigh: number;
  tailLow: number;
  poorHigh: boolean;
  poorLow: boolean;
  singlePrints: number[];
  volumeTotal: number;
  volumePoc: number | null;
}

const tidy = (x: number): number => Number(x.toPrecision(10));

/** Mirror of `ROW_SIZES`: one row size per recorded symbol, so every surface cuts the same rows
 *  (`defaultRowSize` reads a price, and each surface reads a different one). */
export const ROW_SIZES: Readonly<Record<string, number>> = { SPX: 2.5, "/ES": 2.5, NDX: 10, "/NQ": 10, SPY: 0.2, QQQ: 0.2 };

/** Mirror of `row_size_for`: the symbol's fixed row size, else `defaultRowSize(price)`. */
export function rowSizeFor(symbol: string, price: number): number {
  return ROW_SIZES[symbol] ?? defaultRowSize(price);
}

/** A display row size: ROW_FRACTION of the price, to the nearest 1/2/2.5/5 step on a log scale. */
export function defaultRowSize(price: number): number {
  if (!(price > 0 && Number.isFinite(price))) throw new Error(`price must be positive, got ${price}`);
  const target = price * ROW_FRACTION;
  const exp = Math.floor(Math.log10(target));
  let best = 1;
  let bestDist = Infinity;
  for (const e of [exp - 1, exp, exp + 1]) {
    for (const m of NICE) {
      const cand = m * 10 ** e;
      const dist = Math.abs(Math.log(cand / target));
      if (dist < bestDist - 1e-12) {
        best = cand;
        bestDist = dist;
      }
    }
  }
  return tidy(best);
}

const ET_PARTS = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

/** An epoch-seconds instant on the ET wall clock: its date and seconds since midnight. */
export function etClock(t: number): { date: string; seconds: number } {
  const parts: Record<string, string> = {};
  for (const p of ET_PARTS.formatToParts(t * 1000)) parts[p.type] = p.value;
  return {
    date: `${parts.year}-${parts.month}-${parts.day}`,
    seconds: Number(parts.hour) * 3600 + Number(parts.minute) * 60 + Number(parts.second),
  };
}

const rowOf = (price: number, rowSize: number): number => Math.floor(price / rowSize + EDGE);

/** No market holidays: a future's sessions, or the port's own no-session default. */
export const NO_HOLIDAYS: ReadonlySet<string> = new Set();

/**
 * The market holidays a symbol's live bars make no session on: the calendar's for a cash symbol, none
 * for a future (a symbol starting "/", as "/ES" or the streamer's "/ESH27:XCME"), which trades a short
 * session on some NYSE holidays. None while the calendar loads or when its bridge failed, so the
 * weekend rule alone applies.
 */
export function sessionHolidaysFor(symbol: string, calendar: MarketHolidaysPayload | undefined): ReadonlySet<string> {
  if (symbol.startsWith("/") || calendar?.available !== true) return NO_HOLIDAYS;
  return new Set(calendar.holidays);
}

/**
 * The ET dates with a bar inside the regular session, oldest first, leaving out weekends and the given
 * market holidays (ISO dates). Core's `session_dates` has no such rule: it reads recorded broker bars,
 * where a cash symbol has no weekend or holiday session (a future's holiday sessions are real). The
 * browser also reads the live feed, which carries bars on both.
 */
export function sessionDates(bars: readonly CandleBar[], holidays: ReadonlySet<string>): string[] {
  const out = new Set<string>();
  for (const b of bars) {
    const { date, seconds } = etClock(b.t);
    const weekday = new Date(`${date}T12:00:00Z`).getUTCDay();
    if (weekday === 0 || weekday === 6 || holidays.has(date)) continue;
    if (seconds >= SESSION_OPEN_MIN * 60 && seconds < SESSION_CLOSE_MIN * 60) out.add(date);
  }
  return [...out].sort();
}

function pointOfControl(counts: readonly number[]): number {
  const mid = (counts.length - 1) / 2;
  let best = 0;
  counts.forEach((n, i) => {
    const b = counts[best]!;
    if (n > b || (n === b && Math.abs(i - mid) < Math.abs(best - mid))) best = i;
  });
  return best;
}

interface Bar {
  t: number;
  o: number;
  h: number;
  l: number;
  c: number;
  v: number;
}

/**
 * Mirror of `untested_pocs`: [session, POC] for each of `sessions` whose POC row, [poc, poc + rowSize),
 * no bar starting at or after that session's 16:00 ET close reached, oldest first. Every bar passed
 * counts, overnight included. A session with no bars is skipped.
 */
export function untestedPocs(
  bars: readonly CandleBar[],
  opts: { sessions: readonly string[]; rowSize: number; barSeconds: number },
): Array<[string, number]> {
  const { rowSize, barSeconds } = opts;
  const later = bars
    .filter((b) => Number.isFinite(b.l) && Number.isFinite(b.h) && b.l > 0 && b.h > 0)
    .map((b) => ({ ...etClock(b.t), l: b.l, h: b.h }));
  const out: Array<[string, number]> = [];
  for (const session of [...new Set(opts.sessions)].sort()) {
    const p = buildProfile(bars, { rowSize, barSeconds, session });
    if (p === null) continue;
    const top = p.poc + rowSize;
    const touched = later.some(
      (b) => (b.date > session || (b.date === session && b.seconds >= SESSION_CLOSE_MIN * 60)) && b.l < top && b.h >= p.poc,
    );
    if (!touched) out.push([session, p.poc]);
  }
  return out;
}

export const OVERNIGHT_START_MIN = 18 * 60;

/** The epoch seconds of an ET wall-clock minute on a date: EDT (UTC-4) or EST (UTC-5), whichever the
 *  instant is on. */
export function etInstant(date: string, minuteOfDay: number): number {
  const [y, m, d] = date.split("-").map(Number) as [number, number, number];
  const wall = Date.UTC(y, m - 1, d, Math.floor(minuteOfDay / 60), minuteOfDay % 60) / 1000;
  for (const off of [4, 5]) {
    const t = wall + off * 3600;
    const c = etClock(t);
    if (c.date === date && c.seconds === minuteOfDay * 60) return t;
  }
  return wall + 5 * 3600;
}

const dayBefore = (date: string): string => {
  const [y, m, d] = date.split("-").map(Number) as [number, number, number];
  return new Date(Date.UTC(y, m - 1, d - 1)).toISOString().slice(0, 10);
};

/** Mirror of `overnight_profile`: bars starting in [18:00 ET the day before `session`, 09:30 ET on it),
 *  counted per 30-minute period from 18:00 (more periods than letters), with the same POC and
 *  value-area rules. Null when the window has no bars. */
export function overnightProfile(
  bars: readonly CandleBar[],
  opts: { session: string; rowSize: number; barSeconds: number },
): MarketComposite | null {
  const { session, rowSize, barSeconds } = opts;
  const periodS = PERIOD_MINUTES * 60;
  if (barSeconds <= 0 || periodS % barSeconds !== 0) throw new Error(`barSeconds ${barSeconds} must divide the period`);
  const t0 = etInstant(dayBefore(session), OVERNIGHT_START_MIN);
  const t1 = etInstant(session, SESSION_OPEN_MIN);
  const byPeriod = new Map<number, Array<{ h: number; l: number; v: number }>>();
  for (const b of bars) {
    if (b.t < t0 || b.t >= t1) continue;
    if ((b.t - t0) % barSeconds !== 0) throw new Error(`bar at ${b.t} does not start on a ${barSeconds}s boundary from 18:00`);
    if (!(b.h > 0 && b.l > 0 && Number.isFinite(b.h) && Number.isFinite(b.l))) continue;
    const p = Math.floor((b.t - t0) / periodS);
    if (!byPeriod.has(p)) byPeriod.set(p, []);
    byPeriod.get(p)!.push({ h: b.h, l: b.l, v: Number.isFinite(b.v) && b.v > 0 ? b.v : 0 });
  }
  if (byPeriod.size === 0) return null;
  const all = [...byPeriod.values()].flat();
  const loIdx = Math.min(...all.map((b) => rowOf(b.l, rowSize)));
  const hiIdx = Math.max(...all.map((b) => rowOf(b.h, rowSize)));
  const nRows = hiIdx - loIdx + 1;
  const counts = new Array<number>(nRows).fill(0);
  const volume = new Array<number>(nRows).fill(0);
  for (const period of byPeriod.values()) {
    const touched = new Set<number>();
    for (const b of period) {
      const a = rowOf(b.l, rowSize) - loIdx;
      const z = rowOf(b.h, rowSize) - loIdx;
      for (let i = a; i <= z; i++) {
        touched.add(i);
        volume[i] = volume[i]! + b.v / (z - a + 1);
      }
    }
    for (const i of touched) counts[i] = counts[i]! + 1;
  }
  const poc = pointOfControl(counts);
  const [loVa, hiVa] = valueArea(counts, poc);
  const price = (i: number): number => tidy((loIdx + i) * rowSize);
  const volumeTotal = volume.reduce((s, x) => s + x, 0);
  return {
    sessions: [session],
    rowSize,
    rows: counts.map((n, i) => ({ price: price(i), tpo: n, volume: volume[i]! })),
    high: Math.max(...all.map((b) => b.h)),
    low: Math.min(...all.map((b) => b.l)),
    poc: price(poc),
    val: price(loVa),
    vah: price(hiVa),
    tpoTotal: counts.reduce((s, n) => s + n, 0),
    volumeTotal,
    volumePoc: volumeTotal > 0 ? price(pointOfControl(volume)) : null,
  };
}

export interface CompositeRow {
  price: number;
  tpo: number;
  volume: number;
}

export interface MarketComposite {
  sessions: string[];
  rowSize: number;
  rows: CompositeRow[];
  high: number;
  low: number;
  poc: number;
  val: number;
  vah: number;
  tpoTotal: number;
  volumeTotal: number;
  volumePoc: number | null;
}

/** Mirror of `build_composite`: the sessions' profiles merged, each row's TPOs and volume summed,
 *  then the same POC and value-area rules. A session with no bars adds nothing and is not listed. */
export function buildComposite(
  bars: readonly CandleBar[],
  opts: { sessions: readonly string[]; rowSize: number; barSeconds: number },
): MarketComposite | null {
  const { rowSize, barSeconds } = opts;
  const profiles = [...new Set(opts.sessions)]
    .sort()
    .map((session) => buildProfile(bars, { rowSize, barSeconds, session }))
    .filter((p): p is MarketProfile => p !== null);
  if (profiles.length === 0) return null;
  const tpo = new Map<number, number>();
  const vol = new Map<number, number>();
  for (const p of profiles) {
    for (const r of p.rows) {
      const i = rowOf(r.price, rowSize);
      tpo.set(i, (tpo.get(i) ?? 0) + r.letters.length);
      vol.set(i, (vol.get(i) ?? 0) + r.volume);
    }
  }
  const lo = Math.min(...tpo.keys());
  const hi = Math.max(...tpo.keys());
  const counts: number[] = [];
  const volume: number[] = [];
  for (let i = lo; i <= hi; i++) {
    counts.push(tpo.get(i) ?? 0);
    volume.push(vol.get(i) ?? 0);
  }
  const poc = pointOfControl(counts);
  const [loVa, hiVa] = valueArea(counts, poc);
  const price = (i: number): number => tidy((lo + i) * rowSize);
  const volumeTotal = volume.reduce((s, x) => s + x, 0);
  return {
    sessions: profiles.map((p) => p.session),
    rowSize,
    rows: counts.map((n, i) => ({ price: price(i), tpo: n, volume: volume[i]! })),
    high: Math.max(...profiles.map((p) => p.high)),
    low: Math.min(...profiles.map((p) => p.low)),
    poc: price(poc),
    val: price(loVa),
    vah: price(hiVa),
    tpoTotal: counts.reduce((s, n) => s + n, 0),
    volumeTotal,
    volumePoc: volumeTotal > 0 ? price(pointOfControl(volume)) : null,
  };
}

/** Mirror of `value_area`: the (low, high) row indices of the CBOT two-row expansion from `poc`. */
export function valueArea(counts: readonly number[], poc: number, share = VALUE_AREA_SHARE): [number, number] {
  const total = counts.reduce((s, n) => s + n, 0);
  let lo = poc;
  let hi = poc;
  let acc = counts[poc]!;
  while (acc < share * total) {
    const upRows: number[] = [];
    for (let i = hi + 1; i < Math.min(hi + 3, counts.length); i++) upRows.push(i);
    const dnRows: number[] = [];
    for (let i = lo - 1; i > Math.max(lo - 3, -1); i--) dnRows.push(i);
    if (upRows.length === 0 && dnRows.length === 0) break;
    const up = upRows.reduce((s, i) => s + counts[i]!, 0);
    const dn = dnRows.reduce((s, i) => s + counts[i]!, 0);
    if (upRows.length > 0 && (up >= dn || dnRows.length === 0)) {
      hi = upRows.at(-1)!;
      acc += up;
    } else {
      lo = dnRows.at(-1)!;
      acc += dn;
    }
  }
  return [lo, hi];
}

export function buildProfile(
  bars: readonly CandleBar[],
  opts: { rowSize: number; barSeconds: number; session?: string | null },
): MarketProfile | null {
  const { rowSize, barSeconds } = opts;
  if (!(rowSize > 0 && Number.isFinite(rowSize))) throw new Error(`rowSize must be positive, got ${rowSize}`);
  const periodS = PERIOD_MINUTES * 60;
  if (barSeconds <= 0 || periodS % barSeconds !== 0) {
    throw new Error(`barSeconds ${barSeconds} must divide the ${PERIOD_MINUTES}-minute period`);
  }
  let session = opts.session ?? null;
  if (session === null) {
    const dates = sessionDates(bars, NO_HOLIDAYS);
    if (dates.length === 0) return null;
    session = dates.at(-1)!;
  }

  const byPeriod = new Map<number, Bar[]>();
  for (const bar of bars) {
    const { date, seconds } = etClock(bar.t);
    if (date !== session) continue;
    const offset = seconds - SESSION_OPEN_MIN * 60;
    if (offset < 0 || offset >= (SESSION_CLOSE_MIN - SESSION_OPEN_MIN) * 60) continue;
    if (offset % barSeconds !== 0) throw new Error(`bar at ${bar.t} does not start on a ${barSeconds}s boundary`);
    const { o, h, l, c } = bar;
    if (![o, h, l, c].every((x) => Number.isFinite(x) && x > 0)) continue;
    const v = Number.isFinite(bar.v) && bar.v > 0 ? bar.v : 0;
    const p = Math.floor(offset / periodS);
    if (!byPeriod.has(p)) byPeriod.set(p, []);
    byPeriod.get(p)!.push({ t: bar.t, o, h, l, c, v });
  }
  if (byPeriod.size === 0) return null;

  const periods = [...byPeriod.keys()].sort((a, b) => a - b);
  const all = periods.flatMap((p) => [...byPeriod.get(p)!].sort((a, b) => a.t - b.t));
  let loIdx = Infinity;
  let hiIdx = -Infinity;
  for (const b of all) {
    loIdx = Math.min(loIdx, rowOf(b.l, rowSize));
    hiIdx = Math.max(hiIdx, rowOf(b.h, rowSize));
  }
  const nRows = hiIdx - loIdx + 1;
  const letters: string[] = Array.from({ length: nRows }, () => "");
  const volume = new Array<number>(nRows).fill(0);
  for (const p of periods) {
    const touched = new Set<number>();
    for (const b of byPeriod.get(p)!) {
      const a = rowOf(b.l, rowSize) - loIdx;
      const z = rowOf(b.h, rowSize) - loIdx;
      const share = b.v / (z - a + 1);
      for (let i = a; i <= z; i++) {
        touched.add(i);
        volume[i] = volume[i]! + share;
      }
    }
    for (const i of touched) letters[i] = letters[i]! + LETTERS[p]!;
  }

  const counts = letters.map((s) => s.length);
  const total = counts.reduce((s, n) => s + n, 0);
  const poc = pointOfControl(counts);
  const [loVa, hiVa] = valueArea(counts, poc);

  const runOfSingles = (from: number, step: number): number => {
    let k = 0;
    for (let i = from; i >= 0 && i < nRows; i += step) {
      if (counts[i] !== 1) break;
      k++;
    }
    return k;
  };
  const tailHigh = runOfSingles(nRows - 1, -1);
  const tailLow = tailHigh === nRows ? 0 : runOfSingles(0, 1);
  const price = (i: number): number => tidy((loIdx + i) * rowSize);
  const singlePrints: number[] = [];
  for (let i = tailLow; i < nRows - tailHigh; i++) if (counts[i] === 1) singlePrints.push(price(i));

  const high = Math.max(...all.map((b) => b.h));
  const low = Math.min(...all.map((b) => b.l));
  const hasIb = byPeriod.has(0) && byPeriod.has(1);
  const ibBars = hasIb ? [...byPeriod.get(0)!, ...byPeriod.get(1)!] : [];
  const ibHigh = hasIb ? Math.max(...ibBars.map((b) => b.h)) : null;
  const ibLow = hasIb ? Math.min(...ibBars.map((b) => b.l)) : null;
  const volumeTotal = volume.reduce((s, x) => s + x, 0);

  return {
    session,
    rowSize,
    rows: letters.map((l, i) => ({ price: price(i), letters: l, volume: volume[i]! })),
    periods: periods.map((p) => LETTERS[p]).join(""),
    open: all[0]!.o,
    close: all.at(-1)!.c,
    high,
    low,
    poc: price(poc),
    val: price(loVa),
    vah: price(hiVa),
    tpoTotal: total,
    ibLow,
    ibHigh,
    extensionUp: ibHigh === null ? null : Math.max(0, high - ibHigh),
    extensionDown: ibLow === null ? null : Math.max(0, ibLow - low),
    tailHigh,
    tailLow,
    poorHigh: counts[nRows - 1]! >= 2,
    poorLow: counts[0]! >= 2,
    singlePrints,
    volumeTotal,
    volumePoc: volumeTotal > 0 ? price(pointOfControl(volume)) : null,
  };
}
