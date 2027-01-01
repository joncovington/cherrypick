// The pages leave the year off a date in the current year, and the fixtures are dated 2026. So every test
// starts at this instant and the clock runs on from it, whatever the real date is. Fake timers still work.
const START = Date.parse("2026-12-30T17:00:00Z");

const RealDate = globalThis.Date;
const behind = RealDate.now() - START;

globalThis.Date = new Proxy(RealDate, {
  construct: (target, args, self) => Reflect.construct(target, args.length === 0 ? [target.now() - behind] : args, self),
  apply: (target) => new target(target.now() - behind).toString(),
  get: (target, key) => (key === "now" ? () => target.now() - behind : Reflect.get(target, key)),
});
