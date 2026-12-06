/**
 * The MEIC arms a pooled figure leaves out (#1738). With no arm picked, a MEIC total is the arms'
 * own: the sampling arm `control` and the past advisor arms (`advised:<experiment>`) each trade
 * hundreds of condors a session against the arms' handful, so adding them in made the headline
 * theirs. They are set apart, never added to the arms, and each still reads alone when picked.
 * The server's SQL twin is `pooledArmClauses` in the MEIC reader; a test pins that the two name the same arms.
 */
import { ADVISED_ARM_PREFIX } from "./setApart.js";

export type MeicSetApartGroup = "control" | "advised";

export const MEIC_CONTROL_ARM = "control";
export const MEIC_ADVISED_PREFIX = ADVISED_ARM_PREFIX;

/** The group a MEIC arm is set apart in, or null for one of the arms a pooled figure adds up. */
export function meicSetApartGroup(arm: string): MeicSetApartGroup | null {
  if (arm === MEIC_CONTROL_ARM) return "control";
  if (arm.startsWith(MEIC_ADVISED_PREFIX)) return "advised";
  return null;
}
