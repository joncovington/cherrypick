/**
 * A module's arms in words (#1798): each declared arm's settings, worded by the module itself
 * (`python -m cherrypick.<module>.cli arm-settings`), for Compare › settings.
 */

/** The modules whose arms Compare › settings offers. */
export const ARM_SETTING_MODULES = ["meic", "weeklyput", "pmcc", "ladder", "earnings"] as const;
export type ArmSettingModule = (typeof ARM_SETTING_MODULES)[number];

export const isArmSettingModule = (m: string): m is ArmSettingModule => (ARM_SETTING_MODULES as readonly string[]).includes(m);

/** The sections a setting reads under, in the order the tab draws them. */
export const ARM_SECTIONS = ["TRADE", "ENTRY", "FILTERS", "EXITS", "SIZE", "OTHER"] as const;

/** One setting as the module words it. `key` is `<module>:<setting>`, or an automation row's key. */
export interface ArmSettingRow {
  section: (typeof ARM_SECTIONS)[number];
  key: string;
  label: string;
  value: string;
  /** "module" for a setting the module reads once for every arm, whatever an arm's own block says. */
  scope?: "module";
}

/** An arm's state: running today, declared but off (still comparable), or retired (not offered). */
export const ARM_STATES = ["running", "off", "retired"] as const;
export type ArmState = (typeof ARM_STATES)[number];

export interface ArmSettings {
  name: string;
  state: ArmState;
  /** Why the arm is off or retired, in the module's words, or null. */
  reason: string | null;
  /** The settings an automation also has, in the automation format, so they read in the Builder's words. */
  spec: Record<string, unknown>;
  rows: ArmSettingRow[];
}

export interface ArmSettingsResult {
  module: string;
  arms: ArmSettings[];
  /** The module's own word for the tab (that it is winding down, say), or null. */
  note: string | null;
  /** Why the module's arms could not be read, or null. */
  error: string | null;
}
