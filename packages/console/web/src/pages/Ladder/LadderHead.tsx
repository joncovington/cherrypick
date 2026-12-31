/** What the redrawn ladder tabs share around their cards: the header beside the title, and a read that failed. */
import type { ReactNode } from "react";
import type { LadderDay, LadderLiveStatus, TradingMode } from "@console/shared";
import { useSearchParams } from "react-router-dom";
import { useLadder, useLadderDay, useLadderLive, useLadderLiveStatus } from "../../lib/api";
import { LOGIN_PARAM, useLadderLogin } from "../../lib/ladderLogin";
import { etTimeOfDay } from "../../lib/etTime";
import { plural } from "../../lib/format";
import { CardHelpButton, type CardHelpContent } from "../../components/CardHelp";
import { ModeToggle } from "../../components/ModeToggle";
import { WarnChip } from "../../components/WarnChip";
import { ACCOUNT_PARAM } from "../Live/accountParam";
import { useDayParam } from "./LadderDay";

/** A tab's header beside its title: the ledger, the tab's own control, and what the rule's own test said. */
export function LadderHead({
  title,
  help,
  mode,
  onMode,
  children,
}: {
  title: string;
  help: CardHelpContent;
  mode: TradingMode;
  /** Left out on a page that reads one ledger only: no switch is drawn. */
  onMode?: (m: TradingMode) => void;
  children?: ReactNode;
}) {
  return (
    <>
      <span className="pf-plain">
        <CardHelpButton cardTitle={title} help={help} />
      </span>
      {onMode !== undefined && <ModeToggle mode={mode} onChange={onMode} underlined />}
      {mode === "live" && <LadderAccounts />}
      <div className="mf-controls ly-head">
        {children}
        {mode === "live" ? <LiveHeadChips /> : <PaperHeadChips />}
        <WarnChip label="history test failed" title="Not a tested edge">
          <p>The rule was judged on years of past prices and failed. No lot has a stop. Nothing here says it has an edge.</p>
        </WarnChip>
      </div>
    </>
  );
}

/** The red chip only on the module's own word that orders are real; a status that did not answer says so. */
export function LiveChips({ status }: { status: LadderLiveStatus | undefined }) {
  if (status === undefined) return null;
  const mode = status.ok ? status.mode : null;
  return (
    <>
      {mode === "live" ? (
        <span className="chip chip-bad">live, real money</span>
      ) : mode === "dry-run" ? (
        <WarnChip label="live, practice run" title="No order is sent">
          <p>The live loop reads the account and writes down the orders it would send. It sends none.</p>
        </WarnChip>
      ) : (
        <WarnChip label="live, state unknown" title="The status could not be read">
          <p>Whether the live loop sends orders is not known. {status.error}</p>
        </WarnChip>
      )}
      {status.account !== null && <span className="chip">{status.account}</span>}
    </>
  );
}

/** Whether the paper loop should be running and is not: a session by the market's calendar, inside its hours,
 *  no tick for five minutes. */
export function loopQuiet(ageSeconds: number | null, day: Pick<LadderDay, "hours" | "today">, now: number = Date.now()): boolean {
  const { hours, today } = day;
  const t = etTimeOfDay(now).slice(0, 5);
  // The first five minutes have no tick to miss yet.
  const from = etTimeOfDay(now - 300_000).slice(0, 5);
  return today.session && from >= hours.start && t < hours.end && (ageSeconds === null || ageSeconds >= 300);
}

function PaperHeadChips() {
  const tick = useLadder().data;
  const day = useLadderDay(useDayParam()).data?.data ?? null;
  const age = tick?.lastIteration?.ageSeconds ?? null;
  return (
    <>
      <span className="chip">paper</span>
      {tick !== undefined && day !== null && loopQuiet(age, day) && (
        <WarnChip label="loop not running" title="The paper loop">
          <p>It last ran {age === null ? "never" : agoWords(age)}. It buys and sells nothing until it runs again.</p>
        </WarnChip>
      )}
    </>
  );
}

function LiveHeadChips() {
  return (
    <>
      <LiveChips status={useLadderLiveStatus().data} />
      <OneAccountChip />
    </>
  );
}

/** One button per real account the ladder trades, when there is more than one. The choice is the address's
 *  `?login=`, so a link opens that account and every live tab stays on it. */
export function LadderAccounts() {
  const [, setParams] = useSearchParams();
  const login = useLadderLogin();
  const accounts = useLadderLive().data?.accounts ?? [];
  if (accounts.length < 2) return null;
  const current = login ?? "main";
  const pick = (next: string) =>
    setParams(
      (p) => {
        const out = new URLSearchParams(p);
        if (next === "main") out.delete(LOGIN_PARAM);
        else out.set(LOGIN_PARAM, next);
        return out;
      },
      { replace: true },
    );
  return (
    <span className="mode-toggle ly-accounts" role="group" aria-label="live account">
      {accounts.map((a) => (
        <button
          key={a}
          type="button"
          className={a === current ? "mode-btn active" : "mode-btn"}
          aria-pressed={a === current}
          title={a === "main" ? "The ladder's account on the main login" : `The ladder's account on the ${a} login`}
          onClick={() => pick(a)}
        >
          {a === "main" ? "main login" : `${a} login`}
        </button>
      ))}
    </span>
  );
}

/** Under "all accounts" with none picked here, the page still reads one: it says which, and what is left out. */
function OneAccountChip() {
  const all = useSearchParams()[0].get(ACCOUNT_PARAM) === "all";
  const login = useLadderLogin();
  const others = (useLadderLive().data?.accounts ?? []).filter((a) => a !== "main");
  if (!all || login !== null || others.length === 0) return null;
  return (
    <WarnChip label="main login only" title="One account at a time">
      <p>
        These figures are the main login&apos;s account. {others.map((a) => `The ${a} login`).join(", ")} trades the ladder too, and is not
        added in. Pick it beside paper and live.
      </p>
    </WarnChip>
  );
}

/** The address names an account the ladder does not trade: nothing is drawn, never the main account's figures. */
export function UnknownAccount({ login, error }: { login: string; error: string }) {
  const [params, setParams] = useSearchParams();
  const toMain = () => {
    const out = new URLSearchParams(params);
    out.delete(LOGIN_PARAM);
    setParams(out, { replace: true });
  };
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <WarnChip tone="bad" label={`the ${login} login could not be read`} title="No figures for this account">
        <p>{error}</p>
      </WarnChip>
      <button type="button" className="lt-link ly-back" onClick={toMain}>
        Show the main login
      </button>
    </div>
  );
}

export function Unread({ error, what }: { error: string | null; what: string }) {
  return (
    <div className="pf-layout pf-plain pa-layout mt-layout ey-layout">
      <WarnChip tone="bad" label={`${what} could not be read`} title="The ladder did not answer">
        <p>{error ?? "It gave no reason."}</p>
      </WarnChip>
    </div>
  );
}

/** "24 seconds ago", "3 minutes ago", "2 hours ago". */
export function agoWords(seconds: number): string {
  if (seconds < 90) return `${plural(Math.max(0, Math.round(seconds)), "second")} ago`;
  if (seconds < 5400) return `${plural(Math.round(seconds / 60), "minute")} ago`;
  if (seconds < 172_800) return `${plural(Math.round(seconds / 3600), "hour")} ago`;
  return `${plural(Math.round(seconds / 86_400), "day")} ago`;
}
