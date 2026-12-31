import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { ArmAttempt, LiveArmReadout, LiveArmingState, LiveLoopSwitch, LiveTodayLoop, LiveTodayPayload } from "@console/shared";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  ArmDialog,
  ArmStrip,
  ConfirmDialog,
  DisarmDialog,
  disarmNote,
  HALT_LOCK,
  RefusedDialog,
  failedAttempt,
  isExactYes,
  stripModel,
} from "../src/pages/Live/ArmSwitch";
import { LiveTodayView, armFor } from "../src/pages/Live/LiveTodayPage";
import { latestAttempt } from "../src/lib/liveArming";

/**
 * The Live page's arm switches, as the browser draws them. Pinned: the switches are absent unless the
 * server says they are on; a loop with no switch (flies, bwb) has none; the switch shows what the
 * server's state says (it never reads a click as a state); a halt locks it; a not-ready loop is shown
 * its blockers and no confirmation; the typed box starts empty and the confirm button starts disabled;
 * the disclaimer on the page is the server's text, not the page's.
 */

const loop = (id: LiveTodayLoop["loop"], over: Partial<LiveTodayLoop> = {}): LiveTodayLoop =>
  ({
    loop: id,
    to: `/live/${id}`,
    ledger: "ok",
    ledgerError: null,
    arm: {
      armed: false,
      date: null,
      at: null,
      stale: false,
      disarmTime: "17:00",
      pastDisarm: false,
      liveEnabled: true,
      arm: "pm-200",
      symbol: "SPX",
    },
    loopState: null,
    open: 0,
    working: 0,
    workingBasis: "",
    worstCase: null,
    worstCaseBasis: "",
    entriesToday: 0,
    today: {
      trades: 0,
      gross: 0,
      fees: 0,
      settlementFees: 0,
      settlementRecorded: 0,
      settlementTrades: 0,
      net: 0,
      feesTrades: 0,
      netRecorded: 0,
      basis: "",
    },
    pairs: [],
    mark: null,
    breaker: { limit: null, figure: null, figureKind: "net", tripped: null, basis: "" },
    orphans: { at: null, count: 0 },
    held: 0,
    brokerHealth: null,
    overdue: [],
    moduleEnabled: true,
    retired: false,
    ...over,
  }) as LiveTodayLoop;

const payload = (loops: LiveTodayLoop[], halted = false): LiveTodayPayload =>
  ({
    generatedAt: "2026-11-24T16:00:00Z",
    session: "2026-11-24",
    halted,
    loops,
    attention: [],
    suite: {
      loops: loops.length,
      armed: [],
      net: 0,
      gross: 0,
      fees: 0,
      settlementFees: 0,
      trades: 0,
      summed: [],
      excluded: [],
      feesUnrecorded: [],
      unrealised: { value: 0, at: null, summed: [], overnight: [], unmarked: [] },
    },
  }) as unknown as LiveTodayPayload;

const sw = (l: string, over: Partial<LiveLoopSwitch> = {}): LiveLoopSwitch => ({ loop: l, state: "armable", lockedReason: null, ...over });
const attempt = (over: Partial<ArmAttempt> = {}): ArmAttempt => ({
  id: "a1",
  loop: "meic",
  session: "2026-11-24",
  startedAt: "2026-11-24T15:29:00Z",
  finishedAt: null,
  state: "running",
  step: "waiting",
  recordWritten: true,
  needsSupervisor: true,
  noop: false,
  message: "",
  detail: [],
  armedToday: null,
  ...over,
});

const ON: LiveArmingState = {
  enabled: true,
  switches: [
    sw("meic"),
    sw("ladder"),
    sw("earnings"),
    sw("meic.margin", { state: "locked", lockedReason: "kill criteria not written for this arm" }),
  ],
  attempts: [],
};

const clean = (s: string): string => s.replace(/<!-- -->/g, "");
const html = (d: LiveTodayPayload, arming?: LiveArmingState, show?: string) =>
  clean(
    renderToString(
      <MemoryRouter initialEntries={[show === undefined ? "/live/today" : `/live/today?show=${show}`]}>
        <LiveTodayView data={d} arming={arming} />
      </MemoryRouter>,
    ),
  );

describe("the strip's model", () => {
  const meic = loop("meic");
  it("an unarmed loop reads Not armed today, and a click may open the dialog", () => {
    expect(stripModel(meic, sw("meic"), null, false)).toMatchObject({ state: "unarmed", on: false, title: "Not armed today" });
  });
  it("an armed loop reads on, and can be switched off", () => {
    const armed = loop("meic", { arm: { ...meic.arm, armed: true, date: "2026-11-24" } });
    expect(stripModel(armed, sw("meic"), null, false)).toMatchObject({ state: "armed", on: true, title: "Armed for today" });
    // Even with the halt up: switching off is always allowed.
    expect(stripModel(armed, sw("meic"), null, true)).toMatchObject({ state: "armed", on: true });
  });
  it("the switch does not move until the server says: a running attempt is pending, not armed", () => {
    expect(stripModel(meic, sw("meic"), attempt(), false)).toMatchObject({ state: "pending", on: true, title: "Arming…" });
    expect(stripModel(meic, sw("meic"), attempt({ state: "failed", finishedAt: "2026-11-24T15:31:00Z" }), false)).toMatchObject({
      state: "unarmed",
      on: false,
    });
  });
  it("a session whose arm already ended says it was armed, and when, never Not armed today", () => {
    const ended = loop("ladder", {
      arm: { ...meic.arm, arm: "session", symbol: "TQQQ", endedToday: { armedAt: "02:11", endedAt: "20:00", reason: "past_disarm_at" } },
    });
    const m = stripModel(ended, sw("ladder"), null, false);
    expect(m).toMatchObject({ state: "unarmed", on: false, title: "Armed today 02:11–20:00" });
    expect(m.sub).toBe("TQQQ, arm session, self-disarmed at 20:00. Arm again for the next session.");
    const byHand = loop("ladder", { arm: { ...ended.arm, endedToday: { armedAt: "02:11", endedAt: "11:00", reason: null } } });
    expect(stripModel(byHand, sw("ladder"), null, false).sub).toContain("disarmed at 11:00");
  });
  it("a standing ladder arm reads armed until switched off, never self-disarming", () => {
    const base = loop("ladder");
    const standing = loop("ladder", {
      arm: { ...base.arm, armed: true, standing: true, symbol: "SOXL", arm: "session", disarmTime: "20:00" },
    });
    const m = stripModel(standing, sw("ladder"), null, false);
    expect(m).toMatchObject({ state: "armed", on: true, title: "Armed until switched off", standing: true });
    expect(m.sub).toBe("SOXL, arm session. Stands every trading day; buys end 20:00 ET.");
    expect(m.sub).not.toContain("Disarms itself");
    const out = clean(renderToString(<ArmStrip l={standing} sw={sw("ladder")} attempt={null} halted={false} />));
    expect(out).toContain('aria-label="Switch ladder off (ends the standing arm)"');
    expect(out).not.toContain("for today");
    // A per-day arm keeps its words.
    const perDay = stripModel(loop("ladder", { arm: { ...base.arm, armed: true } }), sw("ladder"), null, false);
    expect(perDay).toMatchObject({ title: "Armed for today", standing: false });
    expect(perDay.sub).toContain("Disarms itself");
  });
  it("a ladder being switched off says what is left to cancel, and the switch waits", () => {
    const base = loop("ladder");
    const ending = (restingBuys: number | null) =>
      loop("ladder", { arm: { ...base.arm, armed: true, standing: true, disarming: { restingBuys } } });
    const m = stripModel(ending(2), sw("ladder"), null, false);
    expect(m).toMatchObject({ state: "disarming", on: false, title: "Switching off…" });
    expect(m.sub).toContain("2 resting buys to cancel");
    expect(stripModel(ending(1), sw("ladder"), null, true).sub).toContain("1 resting buy to cancel");
    expect(stripModel(ending(null), sw("ladder"), null, false).sub).toContain("Resting buys to cancel");
    const out = clean(renderToString(<ArmStrip l={ending(2)} sw={sw("ladder")} attempt={null} halted={false} />));
    expect(out).toContain('aria-label="Switching off ladder"');
    expect(out).toContain('aria-disabled="true"');
    expect(disarmNote("ladder")).toContain("cancels its resting buys");
  });
  it("a standing earnings arm says its entries end, and what it trades", () => {
    const arm = { ...loop("earnings").arm, armed: true, standing: true, arm: "filtered:iron_condor", symbol: null, disarmTime: "16:00" };
    const m = stripModel(loop("earnings", { arm }), sw("earnings"), null, false);
    expect(m.title).toBe("Armed until switched off");
    expect(m.sub).toBe("Iron condors, from filtered:iron_condor. Stands every trading day; entries end 16:00 ET.");
  });

  it("an unarmed ladder or earnings loop never says its next arm ends by itself: it may stand", () => {
    const sub = (id: "ladder" | "earnings" | "meic") => stripModel(loop(id), sw(id), null, false).sub;
    expect(sub("earnings")).toMatch(/^Iron condors, from .*\. Entries end \d\d:\d\d ET\.$/);
    expect(sub("ladder")).toMatch(/\. Buys end \d\d:\d\d ET\.$/);
    expect(sub("meic")).toContain("Disarms itself at");
  });

  it("switching earnings off never claims stops or settlement it does not do", () => {
    expect(disarmNote("earnings")).not.toContain("resting stops");
    expect(disarmNote("earnings")).toContain("not settled by the loop");
    expect(disarmNote("meic")).toContain("resting stops are watched");
  });

  it("switching a standing arm off says it ends the arm, not the day", () => {
    const wrap = (node: React.ReactNode) => renderToString(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);
    const standing = clean(wrap(<DisarmDialog loop="ladder" standing onClose={() => undefined} />));
    expect(standing).toContain("Switch ladder off?");
    expect(standing).toContain("This ends the standing arm. Arming again needs a fresh YES.");
    expect(standing).not.toContain("for today");
    expect(clean(wrap(<DisarmDialog loop="meic" onClose={() => undefined} />))).toContain("Switch meic off for today?");
  });
  it("a halt locks arming, with the words", () => {
    expect(stripModel(meic, sw("meic"), null, true)).toMatchObject({ state: "locked", on: false, lockedReason: HALT_LOCK });
    expect(HALT_LOCK).toBe("Clear the halt first. Arming never undoes a halt.");
  });
  it("a second login's account is locked with its blocker", () => {
    const m = stripModel(
      loop("meic.margin"),
      sw("meic.margin", { state: "locked", lockedReason: "kill criteria not written for this arm" }),
      null,
      false,
    );
    expect(m).toMatchObject({ state: "locked", on: false, lockedReason: "kill criteria not written for this arm" });
  });
  it("a failed attempt stays readable for a while, then goes", () => {
    const f = attempt({ state: "failed", finishedAt: "2026-11-24T15:31:00Z" });
    expect(failedAttempt(f, Date.parse("2026-11-24T15:40:00Z"))).toBe(f);
    expect(failedAttempt(f, Date.parse("2026-11-24T17:00:00Z"))).toBeNull();
    expect(failedAttempt(attempt(), Date.now())).toBeNull();
  });
});

describe("guard: the switches are absent when live_arming is off", () => {
  const d = payload([loop("meic"), loop("ladder")]);
  it("the cards are exactly as before with no arming state, or with it off", () => {
    expect(html(d)).not.toContain("live-arm-strip");
    expect(html(d, { enabled: false, switches: [], attempts: [] })).not.toContain("live-arm-strip");
    expect(html(d, { enabled: false, switches: ON.switches, attempts: [] })).not.toContain("live-arm-strip");
    expect(armFor(loop("meic"), d, undefined)).toBeUndefined();
    expect(armFor(loop("meic"), d, { enabled: false, switches: ON.switches, attempts: [] })).toBeUndefined();
  });
  it("is drawn on the card of each loop the server gave a switch, and on no other", () => {
    const flies = loop("flies");
    const bwb = loop("bwb");
    const all = payload([loop("meic"), loop("ladder"), loop("earnings"), flies, bwb]);
    const strips = (show: string) => html(all, ON, show).match(/live-arm-strip"|live-arm-strip /g)?.length ?? 0;
    expect(["meic", "ladder", "earnings", "flies", "bwb"].map(strips)).toEqual([1, 1, 1, 0, 0]);
    expect(armFor(flies, d, ON)).toBeUndefined();
    expect(armFor(bwb, d, ON)).toBeUndefined();
    expect(armFor(loop("meic", { retired: true }), d, ON)).toBeUndefined();
  });
  it("the card names the day's one arm and symbol itself whenever the strip's line does not", () => {
    const base = loop("meic");
    const day = loop("meic", {
      pairs: [{ arm: base.arm.arm, symbol: base.arm.symbol, open: 0, today: { ...base.today!, trades: 1, gross: 10, net: 10 } }],
    } as Partial<LiveTodayLoop>);
    const line = 'class="lt-pairs';
    expect(html(payload([day]), ON)).not.toContain(line); // "SPX, arm x. Disarms itself at ..." says it
    expect(html(payload([day], true), ON)).toContain(line); // halted: the strip says only how to clear it
    expect(html(payload([day]), undefined)).toContain(line); // no strip
  });
  it("sits under the loop's figures, above the card's foot", () => {
    const out = html(payload([loop("meic")]), ON);
    const at = ["pf-hero", "stat-label", "lt-brk", "live-arm-strip", "Orders and detail"].map((s) => out.lastIndexOf(s));
    expect(at.every((x) => x > 0)).toBe(true);
    expect(at).toEqual([...at].sort((a, b) => a - b));
  });
  it("shows a second login's switch locked, with its blocker, and no way to arm", () => {
    const out = html(payload([loop("meic.margin")]), ON);
    expect(out).toContain("live-arm-switch locked");
    expect(out).toContain("kill criteria not written for this arm");
    expect(out).toContain('aria-disabled="true"');
  });
  it("draws a halt as a locked switch with the reason", () => {
    const out = html(payload([loop("meic")], true), ON);
    expect(out).toContain(HALT_LOCK);
    expect(out).toContain('aria-disabled="true"');
  });
  it("draws the pending steps while an attempt runs, and the latest attempt is the newest", () => {
    const run = attempt();
    const out = html(payload([loop("meic")]), {
      ...ON,
      attempts: [attempt({ id: "old", state: "done", finishedAt: "2026-11-23T20:00:00Z" }), run],
    });
    expect(out).toContain("Arming…");
    expect(out).toContain("You can leave this page.");
    expect(out).toContain("Waiting for the supervisor");
    expect(latestAttempt([attempt({ id: "old" }), run], "meic")).toBe(run);
  });
});

const READOUT: LiveArmReadout = {
  ok: true,
  error: null,
  loop: "meic",
  title: "meic · SPX",
  session: "2026-11-24",
  ready: true,
  blockers: [],
  warnings: ["no daily-loss breaker set (live.daily_loss_halt_dollars)"],
  halted: false,
  armedToday: false,
  standing: false,
  supervisorFresh: true,
  facts: [
    { label: "account", value: "****1234" },
    { label: "symbol · arm", value: "SPX · pm-200" },
    { label: "self-disarms", value: "17:00 ET" },
  ],
  mode: null,
  modeNote: null,
  disclaimer: "# Disclaimer\n\nThe server's text <b>verbatim</b> & whole.\n",
  dialogId: "tok",
};

describe("the dialog", () => {
  const render = (r: LiveArmReadout) =>
    clean(
      renderToString(<ConfirmDialog r={r} note={null} onClose={() => undefined} onChanged={() => undefined} onStarted={() => undefined} />),
    );

  it("states the facts and shows the server's disclaimer whole, then asks for YES in an empty box", () => {
    const out = render(READOUT);
    expect(out).toContain("Step 1 of 2");
    expect(out).toContain("****1234");
    expect(out).toContain("SPX · pm-200");
    expect(out).toContain("no daily-loss breaker set");
    // The text is the server's, character for character (React escapes it; nothing is rewritten).
    expect(out).toContain("# Disclaimer\n\nThe server&#x27;s text &lt;b&gt;verbatim&lt;/b&gt; &amp; whole.\n".replace("&#x27;", "&#x27;"));
    expect(out).toMatch(/<input[^>]*value=""/);
  });

  it("starts with the confirm button disabled, whatever the last dialog held", () => {
    const out = render(READOUT);
    expect(out).toMatch(/<button[^>]*class="live-arm-btn live-arm-btn-go"[^>]*disabled/);
  });

  it("holds no disclaimer text of its own", () => {
    const out = render({ ...READOUT, disclaimer: "A DIFFERENT TEXT ENTIRELY" });
    expect(out).toContain("A DIFFERENT TEXT ENTIRELY");
    expect(out).not.toContain("NOT FINANCIAL ADVICE");
  });

  it("the ladder says whether it is dry-run", () => {
    const out = render({ ...READOUT, loop: "ladder", title: "ladder", mode: "dry-run", modeNote: "Dry-run note" });
    expect(out).toContain("dry-run: places nothing");
    expect(out).toContain("Dry-run: the loop reads the broker and places nothing.");
    const live = render({ ...READOUT, loop: "ladder", title: "ladder", mode: "live" });
    expect(live).toContain("LIVE: places real orders");
    expect(live).toContain("Real money, in the real account.");
  });

  it("a per-day arm says it is for today; a standing ladder arm says it holds until switched off", () => {
    const perDay = render(READOUT);
    expect(perDay).toContain("Arms 2026-11-24 only; tomorrow needs a fresh confirmation.");
    expect(perDay).toContain("arm for today");
    const standing = render({ ...READOUT, loop: "ladder", title: "ladder", mode: "live", standing: true });
    expect(standing).toContain("Arms from 2026-11-24 on every trading day until switched off; no fresh confirmation each day.");
    expect(standing).toContain("arm until switched off");
    expect(standing).not.toContain("tomorrow needs a fresh confirmation");
  });

  it("only the exact word enables confirm", () => {
    expect(isExactYes("YES")).toBe(true);
    for (const t of ["", "yes", "Yes", "YES ", " YES", "YE", "YESS", "Y E S", "ＹＥＳ"]) expect(isExactYes(t), t).toBe(false);
  });
});

describe("guard: a not-ready loop is shown its blockers and no confirmation", () => {
  const refused = (r: LiveArmReadout) => clean(renderToString(<RefusedDialog r={r} onClose={() => undefined} />));

  it("lists each blocker as the loop worded it, with no input and no YES button", () => {
    const out = refused({
      ...READOUT,
      ready: false,
      dialogId: null,
      blockers: ["the supervisor is not running: nothing would tick", "live gate unmet: live.gate0_confirmed"],
    });
    expect(out).toContain("the supervisor is not running: nothing would tick");
    expect(out).toContain("live gate unmet: live.gate0_confirmed");
    expect(out).toContain("not ready · 2 blockers");
    expect(out).not.toContain("<input");
    expect(out).not.toContain("live-arm-btn-go");
    expect(out).not.toContain("accept the disclaimer");
  });

  it("a halt says to clear it first, and offers no confirmation either", () => {
    const out = refused({ ...READOUT, halted: true, dialogId: null });
    expect(out).toContain(HALT_LOCK);
    expect(out).not.toContain("<input");
  });

  it("a status that could not be read says so", () => {
    const out = refused({ ...READOUT, ok: false, error: "MEIC status unavailable", ready: false, dialogId: null });
    expect(out).toContain("MEIC status unavailable");
    expect(out).not.toContain("<input");
  });

  it("the strip itself, rendered, carries no confirmation", () => {
    const out = renderToString(<ArmStrip l={loop("meic")} sw={sw("meic")} attempt={null} halted={false} />);
    expect(out).not.toContain("<input");
    expect(out).toContain('role="switch"');
    expect(out).toContain('aria-checked="false"');
  });
});

describe("guard: each arm dialog is one dialog, labelled by its own heading", () => {
  // One frame per dialog: a state's sheet inside the arm dialog's frame must not bring a second box.
  const shape = (html: string) => {
    const boxes = html.match(/role="dialog"/g) ?? [];
    const labelled = /aria-labelledby="([^"]+)"/.exec(html)?.[1];
    const heading = /<h2 id="([^"]+)"/.exec(html)?.[1];
    return { boxes: boxes.length, labelled, heading };
  };
  const wrap = (node: React.ReactNode) => renderToString(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);

  it("the arm dialog, reading the loop", () => {
    const html = clean(wrap(<ArmDialog loop="meic" onClose={() => undefined} />));
    const s = shape(html);
    expect(html).toContain("Reading the loop");
    expect(s.boxes).toBe(1);
    expect(s.labelled).toBeDefined();
    expect(s.labelled).toBe(s.heading);
  });

  it("a refusal and the disarm confirm, drawn on their own", () => {
    for (const html of [
      clean(renderToString(<RefusedDialog r={{ ...READOUT, ready: false, dialogId: null }} onClose={() => undefined} />)),
      clean(wrap(<DisarmDialog loop="meic" onClose={() => undefined} />)),
    ]) {
      const s = shape(html);
      expect(s.boxes).toBe(1);
      expect(s.labelled).toBe(s.heading);
    }
  });
});
