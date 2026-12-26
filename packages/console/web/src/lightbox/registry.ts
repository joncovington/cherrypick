import { lazy, type ComponentType } from "react";
import type { ModuleId } from "./moduleOrder";

/**
 * Every page's manifest, rendered inside the module frame (`ModuleFrame`): a left rail and a
 * content pane in the shell's own outlet.
 *
 * The suite moved onto the frame one module at a time (2026-09-22 to 2026-09-25), with the
 * lightbox -- a dialog portalled over the Overview -- shipping beside it until the last page moved.
 * The suite surfaces (GEX, Live, Reports, Config) moved last; the lightbox, its
 * carousel ring and its keyboard wiring went with them. A `Record` over every `ModuleId`, so a page
 * added to `moduleOrder.ts` without a manifest does not compile.
 *
 * Lazy per entry: a session only ever opens one page at a time, so the Overview's first load should
 * not pay for twelve manifests' worth of analytics queries and chart cards.
 */
type Frame = ComponentType<{ slide: string }>;

const LOADERS: Record<ModuleId, () => Promise<{ default: Frame }>> = {
  flies: () => import("./manifests/FliesLightbox").then((m) => ({ default: m.FliesLightbox })),
  meic: () => import("./manifests/MeicLightbox").then((m) => ({ default: m.MeicLightbox })),
  bwb: () => import("./manifests/BwbLightbox").then((m) => ({ default: m.BwbLightbox })),
  earnings: () => import("./manifests/EarningsLightbox").then((m) => ({ default: m.EarningsLightbox })),
  curve: () => import("./manifests/CurveLightbox").then((m) => ({ default: m.CurveLightbox })),
  contango: () => import("./manifests/ContangoLightbox").then((m) => ({ default: m.ContangoLightbox })),
  weeklyput: () => import("./manifests/WeeklyputLightbox").then((m) => ({ default: m.WeeklyputLightbox })),
  ladder: () => import("./manifests/LadderLightbox").then((m) => ({ default: m.LadderLightbox })),
  automations: () => import("./manifests/AutomationsLightbox").then((m) => ({ default: m.AutomationsLightbox })),
  pmcc: () => import("./manifests/PmccLightbox").then((m) => ({ default: m.PmccLightbox })),
  calendars: () => import("./manifests/CalendarsLightbox").then((m) => ({ default: m.CalendarsLightbox })),
  gex: () => import("./manifests/GexLightbox").then((m) => ({ default: m.GexLightbox })),
  gexpanel: () => import("./manifests/GexpanelLightbox").then((m) => ({ default: m.GexpanelLightbox })),
  live: () => import("./manifests/LiveLightbox").then((m) => ({ default: m.LiveLightbox })),
  charts: () => import("./manifests/ChartsLightbox").then((m) => ({ default: m.ChartsLightbox })),
  screeners: () => import("./manifests/ScreenersLightbox").then((m) => ({ default: m.ScreenersLightbox })),
  reports: () => import("./manifests/ReportsLightbox").then((m) => ({ default: m.ReportsLightbox })),
  compare: () => import("./manifests/CompareLightbox").then((m) => ({ default: m.CompareLightbox })),
  experiments: () => import("./manifests/ExperimentsLightbox").then((m) => ({ default: m.ExperimentsLightbox })),
  backtest: () => import("./manifests/BacktestLightbox").then((m) => ({ default: m.BacktestLightbox })),
  system: () => import("./manifests/SystemLightbox").then((m) => ({ default: m.SystemLightbox })),
  help: () => import("./manifests/HelpLightbox").then((m) => ({ default: m.HelpLightbox })),
  config: () => import("./manifests/ConfigLightbox").then((m) => ({ default: m.ConfigLightbox })),
};

export const MODULE_FRAMES = Object.fromEntries(Object.entries(LOADERS).map(([id, load]) => [id, lazy(load)])) as unknown as Record<
  ModuleId,
  Frame
>;

/** Fetches a page's code before it is opened (`lib/hoverLoad.ts`); the browser keeps it for the visit. */
export function loadModuleFrame(id: ModuleId): Promise<unknown> {
  return LOADERS[id]();
}
