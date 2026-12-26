import { isModuleId } from "../../lightbox/moduleOrder";
import { NAV_DECL } from "../../lightbox/navGroups";
import { linkKeys } from "../../lib/palette";
import { useFeatures } from "../../lib/useFeatures";
import { isModuleVisible } from "../../lib/visibility";
import { ModalShell } from "../ModalShell";
import { Key } from "./Key";
import { ALL_NAV_LINKS, CONFIG_LINK, TAB_SHORTCUTS, visibleNavLinks } from "./navLinks";

interface Row {
  label: string;
  keys: string[];
}

/** The shortcuts that work now, from the lists the keyboard handler reads: one cannot be listed and not work. */
export function shortcutGroups(features: ReturnType<typeof useFeatures>): { title: string; rows: Row[] }[] {
  const { suite, modules } = visibleNavLinks(features);
  const rows = (links: typeof suite): Row[] =>
    links.flatMap((l) => {
      const keys = linkKeys(l);
      return keys === undefined ? [] : [{ label: l.label, keys }];
    });
  const tabs = TAB_SHORTCUTS.filter((t) => isModuleVisible(t.module, features)).map((t): Row => {
    const module = ALL_NAV_LINKS.find((l) => l.to === `/${t.module}`)?.label ?? t.module;
    const slide = isModuleId(t.module) ? NAV_DECL[t.module].slides.find((s) => s.id === t.slide)?.label : undefined;
    return { label: `${module} › ${slide ?? t.slide}`, keys: ["g", t.key] };
  });
  return [
    { title: "Go to a page", rows: rows([...suite, CONFIG_LINK]) },
    { title: "Go to a module", rows: [...rows(modules), ...tabs] },
    {
      title: "Anywhere",
      rows: [
        { label: "Search", keys: ["Ctrl", "K"] },
        { label: "This list", keys: ["?"] },
        { label: "Next tab", keys: ["j"] },
        { label: "Previous tab", keys: ["k"] },
        { label: "Close a box", keys: ["Esc"] },
      ],
    },
  ];
}

/** Every keyboard shortcut (`?` on any page). */
export function ShortcutList({ onClose }: { onClose: () => void }) {
  const groups = shortcutGroups(useFeatures());
  return (
    <ModalShell
      wrap="help-wrap"
      scrim="help-scrim"
      className="help-box keys-box"
      labelledBy="shortcuts-title"
      onClose={onClose}
      onKeyDown={(e) => {
        if (e.key !== "?") return;
        e.preventDefault();
        onClose();
      }}
    >
      <div className="help-head">
        <h2 className="help-title" id="shortcuts-title">
          Keyboard shortcuts
        </h2>
        <button type="button" className="help-x" aria-label="Close" onClick={onClose}>
          ×
        </button>
      </div>
      <div className="keys-grid">
        {groups.map((g) => (
          <section key={g.title}>
            <h3>{g.title}</h3>
            <dl>
              {g.rows.map((r) => (
                <div key={r.label}>
                  <dt>{r.label}</dt>
                  <dd>
                    {r.keys.map((k) => (
                      <Key key={k}>{k}</Key>
                    ))}
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        ))}
      </div>
    </ModalShell>
  );
}
