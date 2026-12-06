"""The engine's data: what a decision is made from (`Snapshot`), what it chooses (`Entry`) and holds
(`Position`). Plain data, no I/O: the backtest builds a snapshot from the vendor store and the paper loop
from the stream cache, and both hand it to `engine.decide`.

Times are minutes since midnight Eastern. A quote row is a dict with `strike`, `right` ("C" or "P"),
`bid`, `ask`, and optionally `delta`, `gamma`, `iv`, `oi`.
"""

from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field
from datetime import date


def hhmm(text: str) -> int:
    """ "13:45" -> 825."""
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def mid(q: dict) -> float:
    return (q["bid"] + q["ask"]) / 2.0


class Chain:
    """One expiry's quotes, indexed by (strike, right). A structure with legs on a second expiry (a
    calendar, a diagonal) reads them through `for_leg`: the chain is the near one, and `others` holds
    the rest by expiry (`with_others`)."""

    def __init__(self, expiry: str, rows: list[dict]):
        self.expiry = expiry
        self.rows = [r for r in rows if r.get("strike") is not None]
        self._by = {(float(r["strike"]), r["right"]): r for r in self.rows}
        self.strikes = sorted({k[0] for k in self._by})
        self.others: dict[str, Chain] = {}

    def get(self, strike: float, right: str) -> dict | None:
        return self._by.get((float(strike), right))

    def for_leg(self, leg) -> Chain | None:
        """The chain `leg` sits on: this one, or the one of its own expiry (`Leg.expiry`); None when
        that expiry's chain is not held, so a leg is never read off another expiry's quotes."""
        e = getattr(leg, "expiry", None)
        if e is None or e == self.expiry:
            return self
        return self.others.get(e)

    def with_others(self, chains: dict[str, Chain]) -> Chain:
        """This chain with `chains` (by expiry) to read a leg on another expiry from."""
        view = copy.copy(self)
        view.others = {k: v for k, v in chains.items() if k != self.expiry}
        return view

    def both(self, strike: float) -> bool:
        return (float(strike), "C") in self._by and (float(strike), "P") in self._by

    def nearest_strike(self, target: float, *, mode: str = "nearest") -> float | None:
        """The listed strike at `target`: `nearest` (ties go to the lower), `down` (highest at or below)
        or `up` (lowest at or above). None when no listed strike qualifies."""
        if not self.strikes:
            return None
        if mode == "down":
            c = [k for k in self.strikes if k <= target + 1e-9]
            return max(c) if c else None
        if mode == "up":
            c = [k for k in self.strikes if k >= target - 1e-9]
            return min(c) if c else None
        return min(self.strikes, key=lambda k: (abs(k - target), k))


@dataclass
class OpenPosition:
    """What the engine needs to know of a position it already holds (any arm)."""

    arm: str
    entry_session: str
    expiry: str
    #: Its maximum loss at entry, whole-position dollars (`sizing`'s risk): what a group cap counts. 0 on
    #: a position recorded before it was kept, which a cap then does not count.
    risk: float = 0.0
    #: Its underlying and which way it leans (`direction`): what a group's exclusion compares. Empty on a
    #: position recorded before they were kept, which an exclusion then matches with nothing.
    symbol: str = ""
    direction: str = ""


def direction(legs) -> str:
    """Which way a structure leans: "bullish", "bearish" or "neutral", from its payoff at expiry a point
    below every strike against a point above them, each leg at its intrinsic value (a far leg's time value
    left out). A short call spread pays below and loses above, so it is bearish; a short put spread is
    bullish; a long call over a short one (a poor man's covered call) is bullish; an iron condor with even
    wings, a calendar and a double calendar are neutral. `legs` are `Leg`s or the ledger's leg rows
    ({right, side, strike}), `side` signed contracts."""

    def at(spot: float) -> float:
        total = 0.0
        for g in legs:
            right, side, strike = (
                (g["right"], g["side"], g["strike"]) if isinstance(g, dict) else (g.right, g.side, g.strike)
            )
            value = spot - float(strike) if str(right).upper().startswith("C") else float(strike) - spot
            total += float(side) * max(value, 0.0)
        return total

    strikes = [float(g["strike"] if isinstance(g, dict) else g.strike) for g in legs]
    if not strikes:
        return "neutral"
    lean = at(max(strikes) + 1.0) - at(min(strikes) - 1.0)
    return "bullish" if lean > 1e-9 else "bearish" if lean < -1e-9 else "neutral"


@dataclass
class Snapshot:
    """Everything one decision reads. `closes` are daily closes strictly before `session`, oldest
    first. `trail` is the underlying's one-minute spot from the open through `minute`, as
    (minute, spot). `gex` maps an expiry to the per-strike series `core.gex.compute_gex_profile` returns.
    `events` answers `occurs(label, first, last)`. `entries` maps an arm to its entry sessions
    (ISO dates), `open_positions` lists what is open."""

    session: str
    minute: int
    symbol: str
    spot: float
    prev_close: float
    day_open: float
    chains: dict[str, Chain]
    trail: list[tuple[int, float]]
    closes: list[float]
    vix: float | None = None
    vix_prev_close: float | None = None
    #: A backtest's VIX taken from the previous session's close, where its store holds no reading at
    #: the minute: the level is the last one known before the session, and its change since that
    #: close is unknown (`gates.vix_change_pct` reads none).
    vix_from_prior_close: bool = False
    gex: dict[str, list[dict]] = field(default_factory=dict)
    events: object = None
    entries: dict[str, list[str]] = field(default_factory=dict)
    open_positions: list[OpenPosition] = field(default_factory=list)
    listed_expiries: list[str] = field(default_factory=list)
    close_minute: int = 960
    #: How many strikes the source holds per expiry, when fewer than an arm asks for (the 60 s store keeps
    #: 20 each side): a window is capped at it and the check value says so. None: no cap.
    gex_strike_cap: int | None = None
    #: Completed daily bars before `session` ({session, open, high, low, close}, oldest first), carried only
    #: when an arm reads a daily signal (`arms.reads_daily`); empty otherwise.
    daily: list[dict] = field(default_factory=list)
    #: The minute trail of up to `arms.PRIOR_SESSIONS` earlier sessions, {session: [(minute, spot)]},
    #: carried only when an arm reads an intraday signal (`arms.reads_prior_trail`).
    prior: dict[str, list[tuple[int, float]]] = field(default_factory=dict)
    #: The underlying's vol index closes before `session` (`core.volindex`), oldest first, carried only
    #: when an arm reads an IV gate (`feed.IV_GATES`).
    vol_closes: list[float] = field(default_factory=list)
    #: One-minute volume of the symbols an arm's signals declare (`arms.volume_symbols`),
    #: {symbol: {session: {minute: volume of the bar starting then}}}, today's through the minute before
    #: `minute` and the earlier sessions' the prior trail covers; empty when no arm reads volume.
    volumes: dict[str, dict[str, dict[int, float]]] = field(default_factory=dict)
    #: Each arm's closed trades' net P&L (verdict fill), in the order they closed: what a size
    #: `progression` reads (`sizing.progressed`).
    results: dict[str, list[float]] = field(default_factory=dict)

    @property
    def session_date(self) -> date:
        return date.fromisoformat(self.session)

    def to_dict(self) -> dict:
        """JSON-able form (the paper loop's recorded decision input; round-trips through `from_dict`)."""
        d = asdict(self)
        d["chains"] = {k: {"expiry": c.expiry, "rows": c.rows} for k, c in self.chains.items()}
        d["events"] = None
        d["trail"] = [list(p) for p in self.trail]
        d["prior"] = {k: [list(p) for p in v] for k, v in self.prior.items()}
        d["volumes"] = {
            s: {day: {str(m): v for m, v in mins.items()} for day, mins in days.items()}
            for s, days in self.volumes.items()
        }
        return d

    @classmethod
    def from_dict(cls, d: dict, events=None) -> Snapshot:
        d = dict(d)
        d["chains"] = {k: Chain(v["expiry"], v["rows"]) for k, v in d["chains"].items()}
        d["trail"] = [(int(m), float(s)) for m, s in d["trail"]]
        d["prior"] = {k: [(int(m), float(s)) for m, s in v] for k, v in (d.get("prior") or {}).items()}
        d["volumes"] = {
            s: {day: {int(m): float(v) for m, v in mins.items()} for day, mins in days.items()}
            for s, days in (d.get("volumes") or {}).items()
        }
        d["open_positions"] = [OpenPosition(**p) for p in d.get("open_positions", [])]
        d["events"] = events
        return cls(**d)


@dataclass
class Leg:
    name: str
    right: str
    side: int  # +1 bought, -1 sold
    strike: float
    #: The leg's own expiry when it is not the entry's (a calendar's or a diagonal's far leg); None on
    #: every leg of a one-expiry structure, which is every structure recorded before far legs existed.
    expiry: str | None = None

    def to_dict(self) -> dict:
        """JSON-able form; `expiry` only when the leg has its own, so a one-expiry record is unchanged."""
        d = {"name": self.name, "right": self.right, "side": self.side, "strike": self.strike}
        if self.expiry is not None:
            d["expiry"] = self.expiry
        return d


def far_legs(legs) -> bool:
    """Whether any leg sits on an expiry of its own (`Leg.expiry`)."""
    return any(getattr(g, "expiry", None) for g in legs)


@dataclass
class Entry:
    """A chosen structure with its sizes and prices (per share, signed so a credit is +)."""

    arm: str
    session: str
    minute: int
    expiry: str
    legs: list[Leg]
    quantity: int
    prices: dict  # mid, natural, working
    max_loss: float  # per share, positive
    max_profit: float | None  # per share; None when unbounded
    spot: float
    slippage: dict  # fill kind -> dollars for the whole position, one fill
    fees_open: float

    def to_dict(self) -> dict:
        """JSON-able form (the paper ledger keeps the entry whole; round-trips through `from_dict`)."""
        d = asdict(self)
        d["legs"] = [g.to_dict() for g in self.legs]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Entry:
        d = dict(d)
        d["legs"] = [Leg(**g) for g in d["legs"]]
        return cls(**d)


@dataclass
class Decision:
    """`engine.decide`'s answer: an entry or the first reason there is none. `checks` lists every gate
    evaluated, (name, passed, value), in order, so a skip is explainable."""

    arm: str
    enter: bool
    reason: str
    entry: Entry | None = None
    checks: list[tuple[str, bool, object]] = field(default_factory=list)
