import { createContext, useCallback, useContext, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { ModalShell } from "../../components/ModalShell";
import { useQueryClient } from "@tanstack/react-query";
import type { ArmAttempt, LiveArmReadout, LiveLoopSwitch, LiveTodayLoop } from "@console/shared";
import { etClock } from "../../lib/etTime";
import { LIVE_ARMING_KEY, fetchReadout, postArm, postDisarm } from "../../lib/liveArming";
import { pushToast } from "../../lib/toast";

/**
 * The arm-for-today strip on a live loop's card, and the two dialogs behind its switch.
 *
 * The one control on the Live page that is not a read. It holds no arming logic: the dialog shows the
 * module's own readiness and the disclaimer the server read from DISCLAIMER.md, and what the person
 * types goes to the console's route, which checks it again and asks the module's own command. The
 * switch never moves on a click. It shows what the server's state says, so a refusal leaves it where it was.
 */

export const HALT_LOCK = "Clear the halt first. Arming never undoes a halt.";
const CONFIRM_WORD = "YES";

/** The box holds the word and nothing else: no trimming, no case folding. The server checks it again. */
export const isExactYes = (typed: string): boolean => typed === CONFIRM_WORD;
/** A failed attempt stays on the card this long, so it is read even if the notice was missed. */
const FAILURE_SHOWN_MS = 30 * 60_000;

export interface StripModel {
  state: "armed" | "unarmed" | "pending" | "locked" | "disarming";
  /** Armed, or arming: the switch reads on. */
  on: boolean;
  title: string;
  sub: string;
  lockedReason: string | null;
  /** The arm stands across days (the ladder's and earnings' `live.arm_persists`): switching off ends it, not a day. */
  standing: boolean;
}

/** What the loop is pinned to: "SPX, arm pm-200". Earnings is pinned to no symbol: it takes what its paper arm picks. */
export const pinned = (l: LiveTodayLoop): string =>
  l.loop === "earnings" ? `Iron condors, from ${l.arm.arm ?? "no arm"}` : `${l.arm.symbol ?? "no symbol"}, arm ${l.arm.arm ?? "not set"}`;

/** The ladder's loop, on whichever account: `ladder`, or `ladder.<login>`. */
const isLadder = (loop: string): boolean => loop.split(".")[0] === "ladder";

/** What a standing arm's disarm time ends each session: the ladder's buys, the other loops' entries. */
export const endsWord = (l: LiveTodayLoop): "buys" | "entries" => (isLadder(l.loop) ? "buys" : "entries");
const WORD = { buys: "Buys", entries: "Entries" } as const;

/** What the strip says, from the loop's own reading and the server's attempt. Pure. */
export function stripModel(l: LiveTodayLoop, sw: LiveLoopSwitch, attempt: ArmAttempt | null, halted: boolean): StripModel {
  const standing = l.arm.standing === true && l.arm.armed;
  const armed = l.arm.armed && !l.arm.pastDisarm;
  const base = pinned(l);
  const where = standing
    ? `${base}. Stands every trading day; ${endsWord(l)} end ${l.arm.disarmTime} ET.`
    : `${base}. Disarms itself at ${l.arm.disarmTime} ET.`;
  const model = stripState(l, sw, attempt, halted, armed, where);
  return { ...model, standing, ...(standing && model.state === "armed" ? { title: "Armed until switched off" } : {}) };
}

function stripState(
  l: LiveTodayLoop,
  sw: LiveLoopSwitch,
  attempt: ArmAttempt | null,
  halted: boolean,
  armed: boolean,
  where: string,
): Omit<StripModel, "standing"> {
  if (attempt !== null && attempt.state === "running") {
    return {
      state: "pending",
      on: true,
      title: "Arming…",
      sub: `Started ${etClock(attempt.startedAt, "?")}. You can leave this page.`,
      lockedReason: null,
    };
  }
  const ending = l.arm.disarming ?? null;
  if (ending !== null && l.arm.armed) {
    const n = ending.restingBuys;
    const left = n === null ? "Resting buys" : n === 0 ? "No buy left" : `${String(n)} resting ${n === 1 ? "buy" : "buys"}`;
    return {
      state: "disarming",
      on: false,
      title: "Switching off…",
      sub: `${left} to cancel at the broker, then it is off. It buys nothing new.`,
      lockedReason: null,
    };
  }
  // A loop that is off cannot be armed here, whatever it reads; an armed one can still be switched off.
  if (sw.state === "locked" && !armed) {
    return { state: "locked", on: false, title: "Cannot arm here", sub: sw.lockedReason ?? "", lockedReason: sw.lockedReason };
  }
  if (armed) return { state: "armed", on: true, title: "Armed for today", sub: where, lockedReason: null };
  if (halted) return { state: "locked", on: false, title: "Not armed today", sub: HALT_LOCK, lockedReason: HALT_LOCK };
  // An arm that already ended this session (the arm journal's disarm): the session was armed, and says so.
  const ended = l.arm.endedToday ?? null;
  if (ended !== null) {
    // Every self-disarm slug starts `past_disarm` (`past_disarm_at`, `..._gates_unmet`, core's `past_disarm_time`).
    const how = ended.reason?.startsWith("past_disarm") ? "self-disarmed" : "disarmed";
    return {
      state: "unarmed",
      on: false,
      title: `Armed today ${ended.armedAt ?? "?"}–${ended.endedAt}`,
      sub: `${pinned(l)}, ${how} at ${ended.endedAt}. Arm again for the next session.`,
      lockedReason: null,
    };
  }
  return {
    state: "unarmed",
    on: false,
    title: "Not armed today",
    // The ladder's and earnings' next arm may stand, so only MEIC's is said to end by itself. The dialog
    // says which, from the module.
    sub: isLadder(l.loop) || l.loop === "earnings" ? `${pinned(l)}. ${WORD[endsWord(l)]} end ${l.arm.disarmTime} ET.` : where,
    lockedReason: null,
  };
}

/** Whether the strip's own line says which arm and symbol the loop runs: a pending, halted or locked one
 *  says something else, so the card must name them itself. */
export function stripNamesArm(l: LiveTodayLoop, sw: LiveLoopSwitch, attempt: ArmAttempt | null, halted: boolean): boolean {
  return stripModel(l, sw, attempt, halted).sub.startsWith(pinned(l));
}

/** The attempt that finished badly, while it is still worth reading. */
export function failedAttempt(a: ArmAttempt | null, now = Date.now()): ArmAttempt | null {
  if (a === null || a.state !== "failed" || a.finishedAt === null) return null;
  return now - Date.parse(a.finishedAt) < FAILURE_SHOWN_MS ? a : null;
}

export function ArmStrip({
  l,
  sw,
  attempt,
  halted,
}: {
  l: LiveTodayLoop;
  sw: LiveLoopSwitch;
  attempt: ArmAttempt | null;
  halted: boolean;
}) {
  const m = stripModel(l, sw, attempt, halted);
  const [dialog, setDialog] = useState<"arm" | "disarm" | null>(null);
  const failed = failedAttempt(attempt);
  const locked = m.state === "locked";
  const busy = m.state === "pending" || m.state === "disarming";
  const onClick = () => {
    if (locked || busy) return;
    setDialog(m.state === "armed" ? "disarm" : "arm");
  };
  return (
    <>
      <div className={`live-arm-strip${m.on ? " is-on" : ""}${locked ? " is-locked" : ""}`} data-arm-state={m.state}>
        <div className="live-arm-strip-text">
          <b>{m.title}</b>
          <span>{m.sub}</span>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={m.on}
          aria-busy={busy ? true : undefined}
          aria-disabled={locked || busy ? true : undefined}
          aria-label={
            locked
              ? `Arm ${l.loop} for today (blocked)`
              : busy
                ? `${m.state === "pending" ? "Arming" : "Switching off"} ${l.loop}${m.state === "pending" ? " for today" : ""}`
                : m.on
                  ? m.standing
                    ? `Switch ${l.loop} off (ends the standing arm)`
                    : `Switch ${l.loop} off for today`
                  : `Arm ${l.loop} for today`
          }
          title={m.lockedReason ?? undefined}
          className="live-arm-switch-btn"
          onClick={onClick}
        >
          <span className={`live-arm-switch${m.on ? " on" : ""}${locked ? " locked" : ""}`}>
            <i />
          </span>
        </button>
      </div>
      {m.state === "pending" && attempt !== null ? <ArmProgress a={attempt} /> : null}
      {failed !== null ? (
        <div className="live-arm-failed" role="alert">
          <b>Arming did not finish cleanly</b>
          <span>{failed.message}</span>
          {failed.detail.map((d, i) => (
            <span key={i} className="muted">
              {d}
            </span>
          ))}
        </div>
      ) : null}
      {dialog === "arm" ? <ArmDialog loop={l.loop} onClose={() => setDialog(null)} /> : null}
      {dialog === "disarm" ? <DisarmDialog loop={l.loop} standing={m.standing} onClose={() => setDialog(null)} /> : null}
    </>
  );
}

function ArmProgress({ a }: { a: ArmAttempt }) {
  const waiting = a.step === "waiting";
  return (
    <div className="live-arm-progress" aria-live="polite">
      <span>
        <b className="pnl-pos">✓</b> You typed YES and accepted the disclaimer
      </span>
      <span>
        <b className={a.recordWritten ? "pnl-pos" : "live-arm-amber"}>{a.recordWritten ? "✓" : "…"}</b>{" "}
        {a.recordWritten ? `Arm record written for ${a.session}` : "Writing the arm record"}
      </span>
      {a.needsSupervisor ? (
        <span>
          <b className="live-arm-amber">…</b>{" "}
          {waiting || !a.recordWritten ? "Waiting for the supervisor (up to a minute)" : "Checking the loop"}
        </span>
      ) : (
        <span>
          <b className="live-arm-amber">…</b> Checking the loop
        </span>
      )}
      <span className="muted">
        It runs on the server. An amber dot stays on Live in the rail until it finishes; a notice appears on any page.
      </span>
    </div>
  );
}

// ------------------------------------------------------------------------------ the dialog shell

/**
 * The frame a sheet sits in: the console's `ModalShell`, with the close guard below. The arm dialog keeps one frame
 * mounted while its content moves from "Reading the loop" to the confirmation (or a refusal, or a
 * re-read), so it is one dialog to the hook and to a keyboard: focus goes in once, and back to the
 * switch once. A `Sheet` inside a frame draws only its head, body and foot; one on its own (the
 * disarm confirm, a test's server render) brings its own frame.
 *
 * While a sheet's request is in flight (`held`: "Arming…", "Switching off…") the frame does not
 * close: Esc and the scrim do nothing, so the dialog stays until the server answers. Otherwise a
 * refusal or an error would have nowhere to show.
 */
type FrameValue = { labelId: string; box: React.RefObject<HTMLDivElement | null>; hold: (held: boolean) => void };
const Frame = createContext<FrameValue | null>(null);

function SheetFrame({ onClose, held = false, children }: { onClose: () => void; held?: boolean; children: React.ReactNode }) {
  const labelId = useId();
  const box = useRef<HTMLDivElement>(null);
  // The guard reads a ref, set while the content's hold commits, so an Esc right after the click that
  // started the request already finds it held; the state only drives aria-busy.
  const holding = useRef(false);
  const [inner, setInner] = useState(false);
  const hold = useCallback((h: boolean) => {
    holding.current = h;
    setInner(h);
  }, []);
  const busy = held || inner;
  const close = () => {
    if (!held && !holding.current) onClose();
  };
  return (
    <ModalShell
      wrap="live-arm-wrap"
      scrim="live-arm-scrim"
      className="live-arm-box"
      labelledBy={labelId}
      onClose={close}
      boxRef={box}
      aria-busy={busy ? true : undefined}
    >
      <Frame.Provider value={{ labelId, box, hold }}>{children}</Frame.Provider>
    </ModalShell>
  );
}

type SheetProps = {
  title: string;
  kick: string;
  sub?: string;
  held?: boolean;
  onClose: () => void;
  children: React.ReactNode;
  foot: React.ReactNode;
};

function Sheet(props: SheetProps) {
  const frame = useContext(Frame);
  if (frame !== null) return <SheetContent {...props} />;
  return (
    <SheetFrame onClose={props.onClose} held={props.held}>
      <SheetContent {...props} />
    </SheetFrame>
  );
}

/**
 * One state's head, body and foot. When it replaces another inside the frame and the control that had
 * focus went with the old one (a button that is no longer there), focus is lost to the page body:
 * the box takes it back. Focus that is anywhere else is left where it is.
 */
function SheetContent({ title, kick, sub, held = false, children, foot }: SheetProps) {
  const { labelId, box, hold } = useContext(Frame)!;
  // On mount, and when a request starts or ends: the button that was pressed is disabled while it is
  // in flight, which drops focus out of the box.
  useLayoutEffect(() => {
    const a = document.activeElement;
    const lost = a === null || a === document.body || a.matches(":disabled");
    if (lost) box.current?.focus({ preventScroll: true });
  }, [box, held]);
  useLayoutEffect(() => {
    hold(held);
    return () => hold(false);
  }, [hold, held]);
  return (
    <>
      <div className="live-arm-head">
        <span className="live-arm-kick">{kick}</span>
        <h2 id={labelId}>{title}</h2>
        {sub !== undefined ? <span className="muted">{sub}</span> : null}
      </div>
      <div className="live-arm-body">{children}</div>
      <div className="live-arm-foot">{foot}</div>
    </>
  );
}

function Chip({ tone, children }: { tone?: "ok" | "bad" | "warn"; children: React.ReactNode }) {
  return <span className={`chip${tone ? ` chip-${tone}` : ""}`}>{children}</span>;
}

// ------------------------------------------------------------------------------ the arm dialog

type Load = { kind: "loading" } | { kind: "error"; message: string } | { kind: "ready"; readout: LiveArmReadout };

export function ArmDialog({ loop, onClose }: { loop: string; onClose: () => void }) {
  return (
    <SheetFrame onClose={onClose}>
      <ArmDialogContent loop={loop} onClose={onClose} />
    </SheetFrame>
  );
}

function ArmDialogContent({ loop, onClose }: { loop: string; onClose: () => void }) {
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [note, setNote] = useState<string | null>(null);
  const qc = useQueryClient();
  useEffect(() => {
    let live = true;
    fetchReadout(loop).then(
      (readout) => live && setLoad({ kind: "ready", readout }),
      (e: Error) => live && setLoad({ kind: "error", message: e.message }),
    );
    return () => {
      live = false;
    };
  }, [loop]);

  if (load.kind === "loading") {
    return (
      <Sheet
        kick="Reading the loop"
        title={`Arm ${loop} for today`}
        onClose={onClose}
        foot={
          <button type="button" className="live-arm-btn" onClick={onClose}>
            Close
          </button>
        }
      >
        <p className="muted">Asking the loop's own readiness check. It reads files and the ledger, never the broker.</p>
      </Sheet>
    );
  }
  if (load.kind === "error") {
    return (
      <Sheet
        kick="Nothing to confirm"
        title={`${loop} could not be read`}
        onClose={onClose}
        foot={
          <button type="button" className="live-arm-btn" onClick={onClose}>
            Close
          </button>
        }
      >
        <p className="pnl-neg">{load.message}</p>
        <p className="muted">Nothing was armed.</p>
      </Sheet>
    );
  }
  const r = load.readout;
  const can = r.ok && r.ready && !r.halted && !r.armedToday && r.dialogId !== null && r.disclaimer !== null;
  if (!can) return <RefusedDialog r={r} onClose={onClose} />;
  return (
    <ConfirmDialog
      key={r.dialogId}
      r={r}
      note={note}
      onClose={onClose}
      onChanged={(fresh, why) => {
        setNote(why);
        setLoad({ kind: "ready", readout: fresh });
      }}
      onStarted={(a) => {
        void qc.invalidateQueries({ queryKey: LIVE_ARMING_KEY });
        pushToast({ tone: "info", title: `Arming ${a.loop}`, message: "It runs on the server. You can leave this page.", ttlMs: 6000 });
        onClose();
      }}
    />
  );
}

export function RefusedDialog({ r, onClose }: { r: LiveArmReadout; onClose: () => void }) {
  const why: string[] = [];
  if (!r.ok) why.push(r.error ?? "the loop's status could not be read");
  if (r.halted) why.push(HALT_LOCK);
  if (r.armedToday) why.push("It is already armed for today.");
  if (r.ok && r.disclaimer === null) why.push("DISCLAIMER.md was not found, so it cannot be shown. Nothing can be armed without it.");
  const blockers = r.blockers;
  return (
    <Sheet
      kick="Nothing to confirm"
      title={`${r.title} cannot arm today`}
      sub="The loop's own readiness check says no. There is no disclaimer to accept and no way around it from here."
      onClose={onClose}
      foot={
        <button type="button" className="live-arm-btn" onClick={onClose}>
          Close
        </button>
      }
    >
      <Chip tone="bad">
        <span className="dot" /> not ready
        {blockers.length > 0 ? ` · ${String(blockers.length)} blocker${blockers.length === 1 ? "" : "s"}` : ""}
      </Chip>
      {blockers.map((b, i) => (
        <div key={i} className="live-arm-blocker">
          {b}
        </div>
      ))}
      {why.map((w, i) => (
        <div key={`w${String(i)}`} className="live-arm-blocker">
          {w}
        </div>
      ))}
      <span className="muted live-arm-fine">
        Each blocker is the loop's own wording, shown as it came back. The console re-derives none of them.
      </span>
    </Sheet>
  );
}

export function ConfirmDialog({
  r,
  note,
  onClose,
  onChanged,
  onStarted,
}: {
  r: LiveArmReadout;
  note: string | null;
  onClose: () => void;
  onChanged: (fresh: LiveArmReadout, why: string) => void;
  onStarted: (a: ArmAttempt) => void;
}) {
  // Starts empty every time, and a fresh readout remounts this component (keyed by its token): no
  // confirmation survives a re-read.
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputId = useId();
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => input.current?.focus({ preventScroll: true }), []);
  const exact = isExactYes(typed);
  const go = async () => {
    if (!exact || busy || r.dialogId === null) return;
    setBusy(true);
    setError(null);
    try {
      const reply = await postArm(r.loop, r.dialogId, typed);
      if (reply.kind === "started") return onStarted(reply.attempt);
      if (reply.kind === "changed" && reply.refusal.readout !== undefined) {
        return onChanged(reply.refusal.readout, reply.refusal.error);
      }
      if (reply.refusal.readout !== undefined) {
        // Halted, or no longer ready: the module's answer replaces the confirmation.
        return onChanged(reply.refusal.readout, reply.refusal.error);
      }
      setError(reply.refusal.error);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  // MEIC states no mode here (its facts say what an entry does); only a stated dry-run is one.
  const live = r.mode !== "dry-run";
  return (
    <Sheet
      kick="Step 1 of 2 · read this, then confirm"
      title={r.standing ? `Arm ${r.title} until switched off` : `Arm ${r.title} for today`}
      sub={`${live ? "Real money, in the real account." : "Dry-run: the loop reads the broker and places nothing."} ${
        r.standing
          ? `Arms from ${r.session ?? "today"} on every trading day until switched off; no fresh confirmation each day.`
          : `Arms ${r.session ?? "today"} only; tomorrow needs a fresh confirmation.`
      }`}
      held={busy}
      onClose={onClose}
      foot={
        <>
          <button type="button" className="live-arm-btn" disabled={busy} onClick={onClose}>
            No, cancel
          </button>
          <button type="button" className="live-arm-btn live-arm-btn-go" disabled={!exact || busy} onClick={() => void go()}>
            {busy ? "Arming…" : `YES — I accept the disclaimer; ${r.standing ? "arm until switched off" : "arm for today"}`}
          </button>
        </>
      }
    >
      {note !== null ? (
        <div className="live-arm-blocker" role="alert">
          <b>Read it again.</b> {note}
        </div>
      ) : null}
      <div className="live-arm-chips">
        <Chip tone="ok">
          <span className="dot" /> ready to arm
        </Chip>
        {r.supervisorFresh !== null ? (
          <Chip tone={r.supervisorFresh ? "ok" : "bad"}>supervisor {r.supervisorFresh ? "running" : "not running"}</Chip>
        ) : null}
        <Chip tone="ok">halt flag clear</Chip>
        {r.mode !== null ? (
          <Chip tone={r.mode === "live" ? "bad" : "warn"}>
            {r.mode === "live" ? "LIVE: places real orders" : "dry-run: places nothing"}
          </Chip>
        ) : null}
      </div>
      <dl className="live-arm-facts">
        {r.facts.map((f) => (
          <div key={f.label}>
            <dt>{f.label}</dt>
            <dd>{f.value}</dd>
          </div>
        ))}
      </dl>
      {r.warnings.length > 0 ? (
        <ul className="live-arm-warnings" aria-label="warnings">
          {r.warnings.map((w, i) => (
            <li key={i}>{w}</li>
          ))}
        </ul>
      ) : null}
      {r.mode === "dry-run" && r.modeNote !== null ? <p className="muted live-arm-fine">{r.modeNote}</p> : null}
      <div className="live-arm-disclaimer">
        <pre tabIndex={0} aria-label="the disclaimer, in full">
          {r.disclaimer}
        </pre>
      </div>
      <div className="live-arm-type">
        <label htmlFor={inputId}>
          Type <span className="live-arm-yes">YES</span> in capitals to accept the disclaimer
        </label>
        <input
          ref={input}
          id={inputId}
          type="text"
          value={typed}
          autoComplete="off"
          autoCorrect="off"
          autoCapitalize="off"
          spellCheck={false}
          placeholder="YES"
          onChange={(e) => setTyped(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") void go();
          }}
        />
        <span className="muted live-arm-fine">
          The box starts empty every time and is checked again on the server. Anything but YES does nothing.
        </span>
        <span className="live-arm-fine">
          After you accept, arming runs on the server. You can leave this page; a notice tells you when it is done.
        </span>
        {error !== null ? (
          <span className="pnl-neg" role="alert">
            {error}
          </span>
        ) : null}
      </div>
    </Sheet>
  );
}

// ------------------------------------------------------------------------------ the disarm confirm

/** What still happens to what the loop holds, once it is off. Earnings rests no stop and settles nothing: it
 *  manages its condors on every trading day, armed or not. */
export const disarmNote = (loop: string): string =>
  loop === "earnings"
    ? "What it holds stays managed on every trading day: each condor is marked and its exits are still worked. An expired one is flagged for you to settle, not settled by the loop."
    : isLadder(loop)
      ? "It buys nothing new from now. The next check, within about a minute, cancels its resting buys and then ends the arm. Each open lot keeps its sell at the broker, but a sale is not recorded until you arm again."
      : "Open positions stay managed: fills are confirmed, resting stops are watched and the loop settles what it holds, until its own disarm cutoff. A resting entry order is not cancelled; a fill on it is still managed, or cancel it at the broker.";

export function DisarmDialog({ loop, standing = false, onClose }: { loop: string; standing?: boolean; onClose: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const qc = useQueryClient();
  const go = async () => {
    setBusy(true);
    setError(null);
    try {
      const out = await postDisarm(loop);
      if (!out.ok) {
        setError(out.detail);
        return;
      }
      pushToast({
        tone: "exit",
        title: isLadder(loop) ? "Switching ladder off" : standing ? `${loop} switched off` : `${loop} switched off for today`,
        message: out.detail,
        ttlMs: 8000,
      });
      void qc.invalidateQueries({ queryKey: LIVE_ARMING_KEY });
      void qc.invalidateQueries({ queryKey: ["live-today"] });
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Sheet
      kick="Switch off"
      title={standing ? `Switch ${loop} off?` : `Switch ${loop} off for today?`}
      sub={
        standing
          ? "This ends the standing arm. Arming again needs a fresh YES. Disarming stops new entries."
          : isLadder(loop)
            ? "Disarming stops new entries."
            : "Disarming stops new entries. It places no order."
      }
      held={busy}
      onClose={onClose}
      foot={
        <>
          <button type="button" className="live-arm-btn" disabled={busy} onClick={onClose}>
            No, keep it armed
          </button>
          <button type="button" className="live-arm-btn live-arm-btn-stop" disabled={busy} onClick={() => void go()}>
            {busy ? "Switching off…" : "Yes, switch it off"}
          </button>
        </>
      }
    >
      <p className="live-arm-fine">{disarmNote(loop)}</p>
      <p className="muted live-arm-fine">Arming again today needs a fresh confirmation.</p>
      {error !== null ? (
        <span className="pnl-neg" role="alert">
          {error}
        </span>
      ) : null}
    </Sheet>
  );
}
