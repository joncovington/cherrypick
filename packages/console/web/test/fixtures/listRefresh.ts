import type { ListRefresh } from "@console/shared";

/** A Monday at 12:02 PM: the 11:45 refresh is shown and today's recorded list is still to come. */
export const REFRESH: ListRefresh = {
  day: "2027-01-04",
  shown: true,
  current: true,
  times: ["10:45", "11:45", "12:45", "13:45"],
  next: "12:45",
  record: { read: "14:45", built: "15:10", overdue: false },
  late: null,
};

/** What a payload carries on that list, over a tab's own rows. */
export const REFRESHED = {
  day: "2027-01-04",
  days: ["2026-12-31", "2026-12-30"],
  chainTakenAt: "2027-01-04T16:45:20Z",
  refresh: REFRESH,
};

/** The 11:45 and 12:45 refreshes brought nothing, so the 10:45 list still shows. */
export const LATE = {
  ...REFRESHED,
  chainTakenAt: "2027-01-04T15:45:20Z",
  refresh: { ...REFRESH, next: "13:45", late: { slots: ["11:45", "12:45"] } },
};

/** Nothing was refreshed at all that day: the last recorded list shows. */
export const LATE_NONE = {
  day: "2026-12-31",
  days: REFRESHED.days,
  refresh: { ...REFRESH, day: null, shown: false, current: false, late: { slots: ["11:45", "12:45"] } },
};
