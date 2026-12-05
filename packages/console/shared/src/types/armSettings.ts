/**
 * A module's arms in words (#1798): each running arm's settings, worded by the module itself
 * (`python -m cherrypick.<module>.cli arm-settings`), for Compare › settings.
 */

/** The modules whose arms Compare › settings offers. */
export const ARM_SETTING_MODULES = ["meic"] as const;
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
}

export interface ArmSettings {
  name: string;
  /** The settings an automation also has, in the automation format, so they read in the Builder's words. */
  spec: Record<string, unknown>;
  rows: ArmSettingRow[];
}

export interface ArmSettingsResult {
  module: string;
  arms: ArmSettings[];
  /** Why the module's arms could not be read, or null. */
  error: string | null;
}
