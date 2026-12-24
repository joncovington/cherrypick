import type { ReactNode } from "react";
import type { AutomationReadiness } from "@console/shared";
import { WarnChip } from "../../components/WarnChip";
import { useAutomationsReadiness } from "../../lib/api";

/**
 * An automation's readiness to be switched on, as the automations module answers it
 * (`/api/automations/readiness`): a finished explore run of it as saved, a pinned reference, and the
 * calendar speaking today for the labels its skips read. Chips with hover cards, never a line of text.
 *
 * Warnings only. Nothing here is read by a switch or a save: the pieces take what they draw as props
 * and return it, and the save bar's own check (`saveReady`) takes no readiness.
 */

type Tone = "ok" | "warn" | "plain";
interface Item {
  key: string;
  tone: Tone;
  label: string;
  title: string;
  body: ReactNode;
}

const ONLY_A_WARNING = "A warning: it can be switched on as it is.";

function runItem(run: AutomationReadiness["run"]): Item {
  const key = "run";
  if (run.state === "ready")
    return {
      key,
      tone: "ok",
      label: "run finished",
      title: "An explore run of it as saved",
      body: <>{run.run ?? "A finished run"} tested the automation as it is saved now.</>,
    };
  if (run.state === "study")
    return {
      key,
      tone: "ok",
      label: "tested by a study",
      title: "Backtested by a study",
      body: "Every block is as a study backtested it, so no explore run is offered for it.",
    };
  if (run.state === "earlier_edit")
    return {
      key,
      tone: "warn",
      label: "run is of an earlier edit",
      title: "No finished run of this version",
      body: (
        <>
          The newest finished run{run.run ? `, ${run.run},` : ""} tested an earlier version.
          {run.blocks.length > 0 && <> Changed since: {run.blocks.join(", ")}.</>} Ready when an explore run of it as saved has finished.
        </>
      ),
    };
  if (run.state === "none")
    return {
      key,
      tone: "warn",
      label: "no finished run",
      title: "No finished explore run",
      body: "No explore run at its saved size has finished. A one-contract run does not count.",
    };
  if (run.state === "withheld")
    return {
      key,
      tone: "plain",
      label: "run not shown",
      title: "A licensed run is not shown",
      body: "Its runs read licensed history, and licensed results are not shown here, so they are not counted.",
    };
  return {
    key,
    tone: "plain",
    label: "run unknown",
    title: "The finished runs could not be read",
    body: "Neither ready nor missing: the read failed.",
  };
}

function referenceItem(reference: AutomationReadiness["reference"]): Item {
  const key = "reference";
  if (reference.state === "pinned")
    return {
      key,
      tone: "ok",
      label: "reference pinned",
      title: "Its backtest reference",
      body: <>{reference.run ?? "A Builder run"} is pinned: its paper record is set against that run.</>,
    };
  if (reference.state === "none")
    return {
      key,
      tone: "warn",
      label: "no reference pinned",
      title: "No backtest reference",
      body: "No Builder run is pinned, so its paper record has nothing to be set against. Pin one from its runs in Backtest › library.",
    };
  return {
    key,
    tone: "plain",
    label: "reference unknown",
    title: "The references could not be read",
    body: "Neither pinned nor missing: the config's references block did not load.",
  };
}

function eventsItem(events: AutomationReadiness["events"]): Item | null {
  const key = "events";
  if (events.state === "none_read") return null;
  if (events.state === "unknown")
    return {
      key,
      tone: "plain",
      label: "events unknown",
      title: "The calendar could not be read",
      body: "Neither covered nor missing: the read failed.",
    };
  const list = (
    <ul className="rdy-list">
      {events.labels.map((l) => (
        <li key={l.label}>
          {l.label}
          {l.known ? (l.through ? `, through ${l.through}` : ", by rule") : ": the calendar does not say for today"}
        </li>
      ))}
    </ul>
  );
  if (events.state === "covered")
    return { key, tone: "ok", label: "events covered", title: "The labels its skips read, today", body: list };
  const missing = events.labels.filter((l) => !l.known);
  return {
    key,
    tone: "warn",
    label: missing.length === 1 ? `${missing[0]!.label} not covered today` : `${missing.length} labels not covered today`,
    title: "A skip that cannot be read today",
    body: (
      <>
        {list}A label the calendar cannot answer for reads as unknown, and the skip lets the entry through. The event file is rebuilt each
        morning.
      </>
    ),
  };
}

function items(r: AutomationReadiness): Item[] {
  return [runItem(r.run), referenceItem(r.reference), eventsItem(r.events)].filter((i): i is Item => i !== null);
}

/** The labels of what is not ready. What could not be read, or is withheld, is not counted. */
export function notReady(r: AutomationReadiness): string[] {
  return items(r)
    .filter((i) => i.tone === "warn")
    .map((i) => i.label);
}

/** The three chips, for the top right of an automation's page. Nothing until the read arrives. */
export function ReadinessChips({ r }: { r: AutomationReadiness | undefined }) {
  if (r === undefined) return null;
  return (
    <>
      {items(r).map((i) => (
        <WarnChip key={i.key} tone={i.tone} label={i.label} title={i.title}>
          {i.body}
          {i.tone === "warn" && <p className="rdy-foot">{ONLY_A_WARNING}</p>}
        </WarnChip>
      ))}
    </>
  );
}

/** The three folded into one chip, for a table row. */
export function ReadinessCount({ r }: { r: AutomationReadiness | undefined }) {
  if (r === undefined) return null;
  const missing = notReady(r);
  // Ready is said only when every item is met: one that could not be read is neither.
  const unread = items(r).filter((i) => i.tone === "plain");
  if (missing.length === 0 && unread.length > 0)
    return (
      <WarnChip tone="plain" label={`${unread.length} not read`} title="Not known to be ready">
        <ul className="rdy-list">
          {items(r).map((i) => (
            <li key={i.key}>{i.label}</li>
          ))}
        </ul>
      </WarnChip>
    );
  if (missing.length === 0)
    return (
      <WarnChip tone="ok" label="ready" title="Ready to switch on">
        <ul className="rdy-list">
          {items(r).map((i) => (
            <li key={i.key}>{i.label}</li>
          ))}
        </ul>
      </WarnChip>
    );
  return (
    <WarnChip tone="warn" label={`${missing.length} not ready`} title="Before it is switched on">
      <ul className="rdy-list">
        {[...missing, ...unread.map((i) => i.label)].map((m) => (
          <li key={m}>{m}</li>
        ))}
      </ul>
      <p className="rdy-foot">{ONLY_A_WARNING}</p>
    </WarnChip>
  );
}

/**
 * The save step: of the automations a save would start, those with something not ready. Without
 * `detail`, one chip counting the items; with it, each such automation and its three chips. Draws
 * nothing when there is nothing to warn of, or the read has not arrived.
 */
export function StartsReadiness({
  starts,
  readiness,
  detail = false,
}: {
  starts: string[];
  readiness: Record<string, AutomationReadiness> | undefined;
  detail?: boolean;
}) {
  if (readiness === undefined) return null;
  const rows = starts.flatMap((name) => {
    const r = readiness[name];
    const missing = r === undefined ? [] : notReady(r);
    return r === undefined || missing.length === 0 ? [] : [{ name, r, missing }];
  });
  if (rows.length === 0) return null;
  const count = rows.reduce((n, row) => n + row.missing.length, 0);
  const chip = (
    <WarnChip tone="warn" label={`${count} not ready`} title="Starting with something not ready">
      <ul className="rdy-list">
        {rows.map((row) => (
          <li key={row.name}>
            <b>{row.name}</b>: {row.missing.join(", ")}
          </li>
        ))}
      </ul>
      <p className="rdy-foot">Warnings only: nothing is blocked.</p>
    </WarnChip>
  );
  if (!detail) return chip;
  return (
    <div className="rdy-starts" role="group" aria-label="Starting with something not ready">
      {rows.map((row) => (
        <div key={row.name} className="rdy-start">
          <b className="num">{row.name}</b>
          <span className="rdy-chips">
            <ReadinessChips r={row.r} />
          </span>
        </div>
      ))}
      <span className="rdy-chips">
        {chip}
        <span className="chip">warnings only · nothing is blocked</span>
      </span>
    </div>
  );
}

/** One automation's chips, read here so a page need not carry the read down. */
export function ReadinessFor({ name, fold = false }: { name: string; fold?: boolean }) {
  const read = useAutomationsReadiness().data;
  const r = read?.automations[name];
  // A read that failed says so: no chip at all would look the same as nothing to warn of.
  if (read !== undefined && r === undefined && read.error !== null)
    return (
      <WarnChip tone="plain" label="readiness unknown" title="The readiness read failed">
        {read.error}
      </WarnChip>
    );
  return fold ? <ReadinessCount r={r} /> : <ReadinessChips r={r} />;
}

/** The save step's chips for the automations a save would start. */
export function StartsReadinessFor({ starts, detail = false }: { starts: string[]; detail?: boolean }) {
  return <StartsReadiness starts={starts} readiness={useAutomationsReadiness().data?.automations} detail={detail} />;
}
