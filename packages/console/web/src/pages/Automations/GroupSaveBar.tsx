/** The changes that wait to be saved: who would start and who would stop by the module's own check, the list, and Save. */
import { useEffect, useState } from "react";
import type { GroupsChange, GroupsCheckResult, GroupsEditView } from "@console/shared";
import { WarnChip } from "../../components/WarnChip";
import { groupsCheck, groupsSave } from "../../lib/api";
import { plural } from "../../lib/format";
import { shortDay } from "../Earnings/EarningsParts";
import { StartsReadinessFor } from "./Readiness";
import { changeItems, changeToSend, emptyGroups, impact, saveReady, startDraft } from "./groupDraft";
import { useGroupWords } from "./groupLimits";

/** The module's check of the staged change, asked again a moment after each edit; null while it is asked. */
export function useLiveCheck(view: GroupsEditView, draft: GroupsChange, staged: boolean): GroupsCheckResult | null {
  const send = JSON.stringify(changeToSend(view, draft));
  const [check, setCheck] = useState<{ send: string; r: GroupsCheckResult } | null>(null);
  useEffect(() => {
    if (!staged) return;
    let live = true;
    const t = setTimeout(() => {
      void groupsCheck(JSON.parse(send) as GroupsChange).then((r) => live && setCheck({ send, r }));
    }, 300);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [send, staged]);
  return staged && check?.send === send ? check.r : null;
}

/** Names said in the bar before the rest are counted. */
const SAID = 3;

/** Who starts and who stops, the first few by name. */
function Impact({ moved }: { moved: ReturnType<typeof impact> }) {
  const all = [
    ...moved.starts.map((m) => ({ m, cls: "is-start", words: m.from === null ? "starts today" : `starts ${shortDay(m.from)}` })),
    ...moved.stops.map((m) => ({ m, cls: "is-stop", words: "stops" })),
  ];
  if (all.length === 0) return <span className="ag-bar-say">nothing starts or stops</span>;
  return (
    <span className="ag-bar-say">
      {all.slice(0, SAID).map(({ m, cls, words }) => (
        <span key={`${cls}${m.name}`}>
          <i className={cls} />
          {m.name} {words}
        </span>
      ))}
      {all.length > SAID ? <span>and {all.length - SAID} more</span> : null}
    </span>
  );
}

export function SaveBar({
  view,
  draft,
  edit,
  check,
  saved,
  onSaved,
}: {
  view: GroupsEditView;
  draft: GroupsChange;
  edit: (d: GroupsChange) => void;
  check: GroupsCheckResult | null;
  /** What the last save said, until the next change. */
  saved: string | null;
  onSaved: (text: string) => void;
}) {
  const items = changeItems(view, draft, check?.after ?? null, useGroupWords().limits);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<{ text: string; problems: string[] } | null>(null);
  // What a save answered belongs to the change it was asked for.
  useEffect(() => setFailed(null), [draft]);
  const empty = emptyGroups(view, draft);
  const ready = saveReady(items.length, empty.on.length, check);
  if (items.length === 0)
    return saved === null ? null : (
      <div className="ag-bar is-saved" role="status">
        {saved}
      </div>
    );
  const moved = check?.after ? impact(view, check.after) : null;
  const starts = (moved?.starts ?? []).map((m) => m.name);
  const lost = (moved?.starts ?? []).filter((m) => m.verdict === "failed").map((m) => m.name);
  const cautions = check?.cautions ?? [];
  const stops = [
    ...empty.on.map((g) => `${g} has no automation left, so it cannot be on. Switch it off, or add one.`),
    ...(check?.problems ?? []),
    ...(check !== null && !check.ok && (check.problems ?? []).length === 0 ? [check.error ?? "The check failed."] : []),
    ...(failed === null ? [] : failed.problems.length > 0 ? failed.problems : [failed.text]),
  ];
  const save = async () => {
    setBusy(true);
    setFailed(null);
    const r = await groupsSave(changeToSend(view, draft));
    setBusy(false);
    if (r.ok) onSaved(`Saved ${plural(items.length, "change")}. The file as it was is kept as a backup.`);
    else setFailed({ text: r.error ?? "The save failed.", problems: r.problems ?? [] });
  };
  return (
    <div className="ag-bar" role="region" aria-label="Changes not saved">
      {open ? (
        <div className="ag-bar-list">
          <ul>
            {items.map((c) => (
              <li key={c.key}>
                <b>{c.where}</b>
                <span>{c.what}</span>
                <s>{c.was}</s>
                <span className="is-to">{c.becomes}</span>
                <button type="button" className="btn" aria-label={`Undo ${c.where}, ${c.what}`} onClick={() => edit(c.undo(draft))}>
                  Undo
                </button>
              </li>
            ))}
          </ul>
          <StartsReadinessFor starts={starts} detail />
          {(check?.notes ?? []).map((n) => (
            <p key={n}>{n}</p>
          ))}
        </div>
      ) : null}
      {stops.length > 0 ? (
        <div className="ag-bar-stop" role="alert">
          <b>Cannot be saved as it stands.</b>
          <ul>
            {[...new Set(stops)].map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="ag-bar-row">
        <b>{plural(items.length, "change")} not saved</b>
        {moved !== null ? (
          <Impact moved={moved} />
        ) : check === null ? (
          <span className="ag-bar-say">asking the automations module…</span>
        ) : null}
        {open ? null : <StartsReadinessFor starts={starts} />}
        {lost.length > 0 ? (
          <WarnChip
            label={`${lost.length} failed ${lost.length === 1 ? "its" : "their"} backtest`}
            title="Starting after a failed backtest"
          >
            <p>{lost.join(", ")}. On paper this only watches them. Switch them off if that is not meant.</p>
          </WarnChip>
        ) : null}
        {cautions.length > 0 && stops.length === 0 ? (
          <WarnChip label={`${cautions.length} to know first`} title="What the moves carry">
            {cautions.map((c) => (
              <p key={c}>{c}.</p>
            ))}
          </WarnChip>
        ) : null}
        <span className="ag-bar-acts">
          <button type="button" className="btn" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? "Hide the list" : "See the list"}
          </button>
          <button type="button" className="btn" onClick={() => edit(startDraft(view))}>
            Undo all
          </button>
          <button type="button" className="btn btn-primary" disabled={busy || !ready} onClick={() => void save()}>
            {busy ? "Saving…" : "Save"}
          </button>
        </span>
      </div>
    </div>
  );
}
