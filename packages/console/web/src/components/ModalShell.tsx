import { useRef, type HTMLAttributes, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import { useModalDialog } from "../lib/useModalDialog";

/**
 * The frame every hand-built modal in the console sits in: a wrap portalled to the body, a scrim
 * behind the box that closes it on a click, and the box itself (a labelled `role="dialog"` that can
 * take focus), run by `useModalDialog`: focus goes in, Tab stays inside, Esc closes and focus goes back.
 *
 * What is inside the box, and how it looks, stays with each dialog: the shell takes its three class
 * names, and anything else the box needs (a placement style, its own key or touch handlers,
 * `aria-busy`) passes through to it. A dialog that must not close at some moment passes an `onClose`
 * that declines; the scrim and Esc both go through it.
 */
export type ModalShellProps = {
  /** The class names of the wrap, the scrim and the box. */
  wrap: string;
  scrim: string;
  className: string;
  /** The id of the heading that names the dialog. */
  labelledBy: string;
  onClose: () => void;
  /** False keeps it closed: nothing is drawn and the hook is idle. */
  active?: boolean;
  /** Where focus goes on close, when not to the control that had it on open. */
  returnTo?: RefObject<HTMLElement | null>;
  /** The box, for a dialog that measures or searches it. */
  boxRef?: RefObject<HTMLDivElement | null>;
  children: ReactNode;
} & Omit<HTMLAttributes<HTMLDivElement>, "role" | "aria-modal" | "aria-labelledby" | "tabIndex" | "className" | "children">;

export function ModalShell({
  wrap,
  scrim,
  className,
  labelledBy,
  onClose,
  active = true,
  returnTo,
  boxRef,
  children,
  ...box
}: ModalShellProps) {
  const own = useRef<HTMLDivElement>(null);
  const ref = boxRef ?? own;
  useModalDialog(ref, onClose, { active, returnTo });
  if (!active) return null;
  const frame = (
    <div className={wrap}>
      <button type="button" className={scrim} aria-label="Close" tabIndex={-1} onClick={onClose} />
      <div {...box} ref={ref} className={className} role="dialog" aria-modal="true" aria-labelledby={labelledBy} tabIndex={-1}>
        {children}
      </div>
    </div>
  );
  // Portalled to the body in the browser; inline where there is no document (a server render, a test).
  return typeof document === "undefined" ? frame : createPortal(frame, document.body);
}
