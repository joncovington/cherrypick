import type { ReactNode } from "react";

export interface SlideDef {
  id: string;
  label: string;
  render: () => ReactNode;
  /** Default true. A slide that is not yet built (a later phase) or has nothing to show for this
   *  module renders greyed in the rail with `unavailableReason` as its title, and is skipped by
   *  keyboard/arrow stepping. */
  available?: boolean;
  unavailableReason?: string;
  /** The slide draws the module's controls and integrity strip itself, so the frame's header keeps only
   *  the title, the ledger's badge and, at its right, the loop pill. */
  ownControls?: boolean;
  /** The slide's own header beside the title, in place of the frame's chips, pill and controls. */
  head?: () => ReactNode;
}
