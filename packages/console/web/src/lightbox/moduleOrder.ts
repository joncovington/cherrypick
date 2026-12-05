/** The nine trading modules, in the order the suite lists them (2026-10-18): the four with a live
 *  loop first, flies leading as the one trading daily, then the four paper-only experiments.
 *  contango sits beside curve: the same VIX/VIX3M signal, held in shares rather than traded in VXX
 *  options. weeklyput follows them: item 57's weekly index put, paper-only; automations last: item 75's arms, paper-only. */
export const TRADING_MODULE_ORDER = [
  "flies",
  "meic",
  "bwb",
  "earnings",
  "pmcc",
  "calendars",
  "curve",
  "contango",
  "weeklyput",
  "ladder",
  "automations",
] as const;

export type TradingModuleId = (typeof TRADING_MODULE_ORDER)[number];

/**
 * The suite-level surfaces: not module books, but pages on the same frame as the trading modules
 * (since 2026-09-25) -- a rail of tabs and a content pane -- rather than a separate page style.
 */
export const SUITE_ORDER = [
  "live",
  "reports",
  "charts",
  "gex",
  "gexpanel",
  "screeners",
  "experiments",
  "compare",
  "backtest",
  "system",
  "help",
  "config",
] as const;

export type SuiteId = (typeof SUITE_ORDER)[number];

/** Every page on the frame: `/:module` and `/:module/:slide`. */
export const MODULE_ORDER = [...TRADING_MODULE_ORDER, ...SUITE_ORDER] as const;

export type ModuleId = (typeof MODULE_ORDER)[number];

export function isModuleId(v: string): v is ModuleId {
  return (MODULE_ORDER as readonly string[]).includes(v);
}

export function isTradingModuleId(v: string): v is TradingModuleId {
  return (TRADING_MODULE_ORDER as readonly string[]).includes(v);
}

export const MODULE_LABEL: Record<ModuleId, string> = {
  meic: "MEIC",
  flies: "Flies",
  pmcc: "PMCC",
  curve: "curve",
  contango: "contango",
  weeklyput: "weeklyput",
  ladder: "ladder",
  automations: "automations",
  bwb: "bwb",
  calendars: "Calendars",
  earnings: "Earnings",
  gex: "GEX",
  gexpanel: "GEX panel",
  live: "Live",
  charts: "Charts",
  screeners: "Screeners",
  experiments: "Experiments",
  reports: "Reports",
  compare: "Compare",
  backtest: "Backtest",
  system: "System",
  help: "Help",
  config: "Config",
};

/**
 * The pages the suite calls EXPERIMENTAL (2026-10-01): paper-only designs still being shaped, and
 * (2026-10-31) the GEX panel, a copy of a third-party read whose levels are untested.
 * One list, read by the rail, the header menu and each page's title, so the chip cannot appear in
 * one place and not another.
 */
export const EXPERIMENTAL_MODULES: ReadonlySet<string> = new Set<ModuleId>([
  "calendars",
  "pmcc",
  "curve",
  "contango",
  "weeklyput",
  "ladder",
  "automations",
  "gexpanel",
]);

export function isExperimental(id: string): boolean {
  return EXPERIMENTAL_MODULES.has(id);
}
