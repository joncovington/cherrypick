import { useEffect, useRef } from "react";
import { useToasts, dismissToast, pauseToasts, resumeToasts } from "../../lib/toast";

/**
 * The toasts, top right. Pointer over the stack or focus in it holds every timer, so nothing runs out
 * while it is being read. The hold is re-checked when the list changes too: dismissing a toast with the
 * keyboard removes the focused button without a blur event.
 */
export function ToastStack() {
  const toasts = useToasts();
  const stack = useRef<HTMLDivElement>(null);
  const sync = (focusTo: Element | null = document.activeElement) => {
    const el = stack.current;
    if (el !== null && (el.matches(":hover") || (focusTo !== null && el.contains(focusTo)))) pauseToasts();
    else resumeToasts();
  };
  useEffect(() => {
    if (toasts.length > 0) sync();
  }, [toasts]);
  if (toasts.length === 0) return null;
  return (
    <div
      ref={stack}
      className="toast-stack"
      role="status"
      aria-live="polite"
      onMouseEnter={() => sync()}
      onMouseLeave={() => sync()}
      onFocus={() => sync()}
      onBlur={(e) => sync(e.relatedTarget instanceof Element ? e.relatedTarget : null)}
    >
      {toasts.map((t) => (
        <div key={t.id} className={`toast toast-${t.tone}`}>
          <div className="toast-body">
            <strong>{t.title}</strong>
            {t.message !== "" && <p>{t.message}</p>}
          </div>
          <button type="button" className="toast-close" aria-label="dismiss" onClick={() => dismissToast(t.id)}>
            ×
          </button>
        </div>
      ))}
    </div>
  );
}
