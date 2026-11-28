import { useEffect, useRef } from "react";
import { useToasts, dismissToast, pauseToasts, resumeToasts } from "../../lib/toast";

/**
 * The toasts, top right. Pointer over the stack or focus in it holds every timer (`pauseToasts`), so
 * nothing disappears while it is being read. Hold is re-checked when the list changes too: dismissing
 * a toast with the keyboard removes the focused button without a blur event. On a blur, focus
 * hasn't landed yet, so where it went is checked a microtask later.
 */
export function ToastStack() {
  const toasts = useToasts();
  const stack = useRef<HTMLDivElement>(null);
  const hovered = useRef(false);
  const sync = () => {
    const focusIn = stack.current?.contains(document.activeElement) ?? false;
    if (hovered.current || focusIn) pauseToasts();
    else resumeToasts();
  };
  useEffect(() => {
    if (toasts.length === 0) hovered.current = false;
    else sync();
  });
  if (toasts.length === 0) return null;
  return (
    <div
      ref={stack}
      className="toast-stack"
      role="status"
      aria-live="polite"
      onMouseEnter={() => {
        hovered.current = true;
        sync();
      }}
      onMouseLeave={() => {
        hovered.current = false;
        sync();
      }}
      onFocus={sync}
      onBlur={() => queueMicrotask(sync)}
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
