import { describe, it, expect } from "vitest";
import type { SessionDay } from "@console/shared";
import { scopedSessionDays } from "../src/lib/sessionDays";

// Two arms' calendars over Mon 2026-11-23 .. Tue 2026-12-02: the marks are the module's, so they
// agree; only the nets are each arm's own.
const control: SessionDay[] = [
  { date: "2026-11-23", net: 500 },
  { date: "2026-11-24", net: 0, quiet: true },
  { date: "2026-11-25", net: -300 },
  { date: "2026-11-26", holiday: true },
  { date: "2026-11-27", net: 80, early_close: true },
  { date: "2026-11-30", net: 200, partial: { from: "10:05", to: "11:40" } },
  { date: "2026-12-01", net: 120 },
  { date: "2026-12-02" }, // the loop never ran
];
const arm: SessionDay[] = [
  { date: "2026-11-24", net: 40 },
  { date: "2026-11-25", net: 0, quiet: true },
  { date: "2026-11-26", holiday: true },
  { date: "2026-11-27", net: 0, quiet: true, early_close: true },
  { date: "2026-11-30", partial: { from: "10:05", to: "11:40" } },
  { date: "2026-12-01", net: 0, quiet: true },
  { date: "2026-12-02" },
];

describe("a scope's sessions laid over the arms' calendars", () => {
  it("reads the scope's own nets, $0 where the loop ran and it closed nothing, and the module's marks", () => {
    // The arms alone, control set apart: only bp-25k closed, on 11-24 and 12-01.
    const days = scopedSessionDays(
      [
        { date: "2026-11-24", net: 40 },
        { date: "2026-12-01", net: 15 },
      ],
      [control, arm],
    );
    expect(days).toEqual([
      { date: "2026-11-24", net: 40 },
      // control's close says the loop ran: the arms closed nothing, so $0, not control's -300.
      { date: "2026-11-25", net: 0, quiet: true },
      { date: "2026-11-26", holiday: true },
      { date: "2026-11-27", net: 0, quiet: true, early_close: true },
      // down for part of it and closed nothing: partial, never quiet.
      { date: "2026-11-30", partial: { from: "10:05", to: "11:40" } },
      { date: "2026-12-01", net: 15 },
    ]);
  });

  it("starts at the scope's first close, keeps a close on a partial day, and reads unknown where nothing ran", () => {
    const days = scopedSessionDays(
      [
        { date: "2026-11-23", net: 500 },
        { date: "2026-11-30", net: 200 },
      ],
      [control],
    );
    expect(days[0]).toEqual({ date: "2026-11-23", net: 500 });
    expect(days.find((d) => d.date === "2026-11-30")).toEqual({ date: "2026-11-30", net: 200, partial: { from: "10:05", to: "11:40" } });
    expect(days.some((d) => d.date === "2026-12-02")).toBe(false); // after the last session run
    expect(scopedSessionDays([{ date: "2026-12-02", net: 5 }], [control]).at(-1)).toEqual({ date: "2026-12-02", net: 5 });
  });

  it("reads a session every arm was quiet in as one the loop ran", () => {
    const quiet: SessionDay[] = [
      { date: "2026-11-23", net: 9 },
      { date: "2026-11-24", net: 0, quiet: true },
    ];
    expect(scopedSessionDays([{ date: "2026-11-23", net: 9 }], [quiet]).at(-1)).toEqual({ date: "2026-11-24", net: 0, quiet: true });
  });

  it("takes a mark from any arm's calendar, whichever order the arms come in", () => {
    // One arm says the loop ran (quiet) or the market was shut; the other's calendar has no figure.
    const said: SessionDay[] = [
      { date: "2026-11-24", net: 0, quiet: true },
      { date: "2026-11-26", holiday: true },
    ];
    const silent: SessionDay[] = [{ date: "2026-11-24" }, { date: "2026-11-26" }];
    const nets = [
      { date: "2026-11-23", net: 9 },
      { date: "2026-11-27", net: 3 },
    ];
    for (const frames of [
      [said, silent],
      [silent, said],
    ]) {
      const days = scopedSessionDays(nets, frames);
      expect(days.find((d) => d.date === "2026-11-24")).toEqual({ date: "2026-11-24", net: 0, quiet: true });
      expect(days.find((d) => d.date === "2026-11-26")).toEqual({ date: "2026-11-26", holiday: true });
    }
  });

  it("runs to a partial session past the scope's last close", () => {
    const frames: SessionDay[][] = [[{ date: "2026-11-25", partial: { from: "10:05", to: "11:40" } }]];
    expect(scopedSessionDays([{ date: "2026-11-23", net: 9 }], frames).at(-1)).toEqual({
      date: "2026-11-25",
      partial: { from: "10:05", to: "11:40" },
    });
  });

  it("keeps a recorded close over a holiday mark, and never marks a holiday partial", () => {
    const frames: SessionDay[][] = [
      [
        { date: "2026-11-24", holiday: true },
        { date: "2026-11-26", holiday: true, partial: { from: "10:05", to: "11:40" } },
        { date: "2026-11-27", net: 1 },
      ],
    ];
    const days = scopedSessionDays([{ date: "2026-11-24", net: 7 }], frames);
    expect(days.find((d) => d.date === "2026-11-24")).toEqual({ date: "2026-11-24", net: 7 });
    expect(days.find((d) => d.date === "2026-11-26")).toEqual({ date: "2026-11-26", holiday: true });
  });

  it("knows nothing of a date no calendar covers, and has no days with no close", () => {
    expect(
      scopedSessionDays(
        [
          { date: "2026-11-02", net: 1 },
          { date: "2026-11-04", net: 2 },
        ],
        [],
      ),
    ).toEqual([{ date: "2026-11-02", net: 1 }, { date: "2026-11-03" }, { date: "2026-11-04", net: 2 }]);
    expect(scopedSessionDays([], [control])).toEqual([]);
  });
});
