"""cherrypick.core.metrics — the shared calibration metric bundle.

One metric vocabulary for promotion evidence, computed over the suite's NORMALIZED
closed-trade records (the shape the orchestrator's per-schema readers emit: dicts with
`net_pnl`, and optionally `capital`, `session`, `slippage`). The three modules keep their
own richer per-module analytics; THIS bundle is what `calibrate` injects into
`group_by_tag`, so every rung on every module's ladder is judged in the same units:

- return_on_capital: a 2-wide and a 10-wide IC must not weigh equally — net P&L as a
  fraction of the capital genuinely at risk.
- sharpe: per-trade, deliberately NOT annualized (discrete event trades; annualizing a
  0DTE series and an overnight-earnings series differently would defeat comparability).
- session_sharpe / psr: the same ratio over per-SESSION nets, and the probability it is above
  zero. What an account feels is the day, not the entry — see `session_sharpe`.
- max_drawdown: over the session-ordered equity path of the group.
- Unknowns stay None, never 0: a record without capital contributes nothing to RoC, and
  the *_coverage counts say how much of the sample carries each datum. A misleadingly
  precise 0.00 is worse than an honest dash (the MEIC dashboard's _risk_metrics rule).

Pure functions; no I/O, no config.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence


def _scored(records: Sequence[Mapping]) -> list[Mapping]:
    """The records whose net is recorded. A closed row the ledger left without its money reads
    `net_pnl: None` (n/r, `core.ledgers`): it is no trade's result, so it joins no sum, mean or
    count of wins -- `calibration_reading` reports how many there were as `unscored`."""
    return [r for r in records if r.get("net_pnl") is not None]


def return_on_capital(records: Sequence[Mapping]) -> float | None:
    """Sum(net_pnl) / sum(capital) over the records that carry a positive capital.
    None when no record does — unknown capital is not free capital."""
    records = _scored(records)
    capitals = [r["capital"] for r in records if r.get("capital")]
    if not capitals:
        return None
    nets = [r["net_pnl"] for r in records if r.get("capital")]
    total_capital = sum(capitals)
    return round(sum(nets) / total_capital, 4) if total_capital > 0 else None


def capture_rate(records: Sequence[Mapping]) -> dict:
    """{"value", "n"}: sum(net_pnl) / sum(max_profit) over the records that carry a positive
    max_profit -- how much of the structures' own theoretical ceiling the group actually kept.
    `value` is None when no record carries max_profit (a schema that never populates it, per
    `ledgers`' own None-for-debit/geometry-dependent rule); `n` is the coverage count either way,
    same shape as `return_on_capital`'s own "unknown is not free/zero" discipline."""
    records = _scored(records)
    profits = [r["max_profit"] for r in records if r.get("max_profit")]
    n = len(profits)
    if n == 0:
        return {"value": None, "n": 0}
    nets = [r["net_pnl"] for r in records if r.get("max_profit")]
    total = sum(profits)
    return {"value": round(sum(nets) / total, 4) if total > 0 else None, "n": n}


def max_profit_pct(records: Sequence[Mapping]) -> dict:
    """{"median", "n"}: median of net_pnl / max_profit over WINNING trades (net_pnl > 0) that
    carry max_profit -- how close a typical win came to the structure's own ceiling. A losing
    trade is excluded on purpose: a negative ratio here would be a fact about capture_rate's
    aggregate, not about how well a WIN was captured, and pooling the two would blur both."""
    records = _scored(records)
    ratios = [r["net_pnl"] / r["max_profit"] for r in records if r.get("max_profit") and r["net_pnl"] > 0]
    return {"median": round(statistics.median(ratios), 4) if ratios else None, "n": len(ratios)}


def max_loss_pct(records: Sequence[Mapping]) -> dict:
    """{"median", "n"}: median of |net_pnl| / capital over LOSING trades (net_pnl < 0) that carry
    capital -- how close a typical loss came to the structure's own defined max loss. Mirrors
    `max_profit_pct`'s split by sign, over `capital` (every schema's defined-risk bound) rather
    than `max_profit` (only ever populated for a plain credit spread) since a loss is bounded by
    capital at risk regardless of whether the structure's profit ceiling is known."""
    records = _scored(records)
    ratios = [abs(r["net_pnl"]) / r["capital"] for r in records if r.get("capital") and r["net_pnl"] < 0]
    return {"median": round(statistics.median(ratios), 4) if ratios else None, "n": len(ratios)}


def sharpe(values: Sequence[float]) -> float | None:
    """Per-trade Sharpe (mean/stdev of the per-trade net P&L series), un-annualized.
    None below 2 samples or on a zero-variance series — not a fabricated 0."""
    n = len(values)
    if n < 2:
        return None
    mean = sum(values) / n
    var = sum((v - mean) ** 2 for v in values) / (n - 1)
    if var <= 0:
        return None
    return round(mean / var**0.5, 3)


def max_drawdown(values: Sequence[float]) -> float:
    """Largest peak-to-trough fall of the running-sum equity path of `values` (in order).
    0.0 for an empty or never-drawn-down series; always >= 0."""
    running = peak = dd = 0.0
    for v in values:
        running += v
        peak = max(peak, running)
        dd = max(dd, peak - running)
    return round(dd, 2)


def expectancy(values: Sequence[float]) -> float | None:
    """Mean per-trade net — the edge in dollars, the number a sample gate multiplies.
    None on an empty series, never a fabricated 0."""
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def profit_factor(values: Sequence[float]) -> float | None:
    """Gross profits over gross losses. None when either side is empty: a book with no losses
    yet has an UNDEFINED profit factor, not an infinite one, and a book with no wins is not a
    zero-quality reading but an unmeasurable ratio."""
    gains = sum(v for v in values if v > 0)
    losses = -sum(v for v in values if v < 0)
    if gains <= 0 or losses <= 0:
        return None
    return round(gains / losses, 3)


def payoff(values: Sequence[float]) -> dict:
    """The average winning and losing trade, and the win rate that would break even with them.

    {"avg_win", "avg_loss", "breakeven_win_rate"}. `avg_loss` keeps its sign (negative). The break-even
    rate is the share of ALL trades that would have to win, with these two averages and the same
    share of scratch (exactly zero) trades, for the mean net to be zero:
    |avg_loss| x (1 - scratch share) / (avg_win + |avg_loss|). It is on the same base as `win_rate`
    (wins over every trade), so the two compare directly: a 77% win rate whose losses average ten
    times its wins needs about 91%.

    Each average is None when its side is empty, and the break-even rate is None unless both are
    known: with no losses yet there is nothing to break even against, and with no wins the rate is
    not a number any win rate could meet."""
    wins = [v for v in values if v > 0]
    losses = [v for v in values if v < 0]
    avg_win = sum(wins) / len(wins) if wins else None
    avg_loss = sum(losses) / len(losses) if losses else None
    breakeven = None
    if avg_win is not None and avg_loss is not None:
        scratch = (len(values) - len(wins) - len(losses)) / len(values)
        breakeven = round(-avg_loss * (1 - scratch) / (avg_win - avg_loss), 4)
    return {
        "avg_win": None if avg_win is None else round(avg_win, 2),
        "avg_loss": None if avg_loss is None else round(avg_loss, 2),
        "breakeven_win_rate": breakeven,
    }


def sortino(values: Sequence[float]) -> float | None:
    """Per-trade Sortino: mean over the downside deviation (target 0, deviation over the whole
    sample, standard form), un-annualized for the same comparability reason as `sharpe`.
    None below 2 losing samples — one loss says nothing about the SHAPE of the downside, and a
    lossless series has an undefined ratio, not an infinite one."""
    n = len(values)
    losses = [v for v in values if v < 0]
    if n < 2 or len(losses) < 2:
        return None
    downside_var = sum(min(v, 0.0) ** 2 for v in values) / n
    if downside_var <= 0:
        return None
    return round((sum(values) / n) / downside_var**0.5, 3)


def sqn(values: Sequence[float]) -> float | None:
    """System Quality Number (Van Tharp): sqrt(n) x mean / stdev of the per-trade nets — edge,
    consistency and sample size in one score. Reported BESIDE `sample_progress`, never replacing
    it: SQN folds the sample into the number, the progress gate keeps it visible. None below 2
    samples or on a zero-variance series."""
    n = len(values)
    if n < 2:
        return None
    mean = sum(values) / n
    var = sum((v - mean) ** 2 for v in values) / (n - 1)
    if var <= 0:
        return None
    return round((n**0.5) * mean / var**0.5, 2)


# The tail metrics key on SESSIONS, not trades — rows are not draws (the flies regime_coverage
# lesson: twenty trades on one day observe one market between them). Stamped at implementation
# per the plan: CVaR is the mean of the worst 10% of per-session nets, refused below 20 sessions —
# a CVaR over six sessions reads as a risk number and is not one.
CVAR_QUANTILE = 0.10
CVAR_MIN_SESSIONS = 20

# The session count below which a variant may not draw a conclusion: no bootstrap interval is quoted
# (meic.experiment), no threshold re-cut is read off a dimension (flies/meic analytics), no
# opening-range cell is compared (core.openingrange), and no arm qualifies for a champion comparison
# (core.profiles.QUALIFICATION_RULE). Five places were already asking this one question, with five
# constants that happened to agree on 14 and comments promising each other they would stay that way.
# One number, so the answer cannot resolve differently depending on which file a reader opened.
# Sessions, not trades, for the CVaR reason above. Raise it, don't lower it, if a conclusion drawn
# on a sample this size later fails to hold.
MIN_EFFECTIVE_N = 14


def session_nets(records: Sequence[Mapping]) -> list[float]:
    """Per-session net P&L in session order — the series every tail metric keys on. Records
    without a session are excluded (they cannot be pooled into a day that is not known)."""
    by_session: dict[str, float] = {}
    for r in records:
        s = r.get("session")
        if s and r.get("net_pnl") is not None:
            by_session[s] = by_session.get(s, 0.0) + r["net_pnl"]
    return [round(by_session[s], 2) for s in sorted(by_session)]


def session_sharpe(values: Sequence[float], min_n: int = MIN_EFFECTIVE_N) -> float | None:
    """Per-session Sharpe: mean/stdev of `session_nets`, un-annualized.

    The per-trade `sharpe` answers how steady one entry is, which is not the risk an arm runs.
    Entries on one day observe one market (MEIC took 265 one-lot entries in a single session), so
    a per-trade series counts one bad day as many independent small losses and reads smoother than
    the book that held them. This is the ratio over the series the account actually lives through.

    Un-annualized for the bundle's comparability reason: a 0DTE book observes ~252 sessions a year
    and a weekly one ~52, so the factor belongs to the surface that knows which it is showing
    (the console's `riskMetrics.PERIODS`). For a daily book, x sqrt(252) gives the familiar figure.

    Sessions the arm declined to trade are absent from `session_nets`, so a gated arm reads
    smoother than its capital was. Refuses below `min_n` sessions, for the CVaR reason: a ratio
    over a handful of days reads as a risk number and is not one."""
    if len(values) < min_n:
        return None
    return sharpe(values)


def probabilistic_sharpe(
    values: Sequence[float], benchmark: float = 0.0, min_n: int = MIN_EFFECTIVE_N
) -> float | None:
    """Probabilistic Sharpe Ratio (Bailey & López de Prado, 2012): the probability that the true
    per-observation Sharpe exceeds `benchmark`, given the sample's length, skew and kurtosis.

        PSR = Phi( (SR - SR*) * sqrt(n - 1) / sqrt(1 - skew*SR + (kurt - 1)/4 * SR^2) )

    with kurt the raw (non-excess) kurtosis, 3 for a normal series. Short premium is negatively
    skewed and fat-tailed, and both widen the denominator — so a book that has not met its tail yet
    reads less certain than its Sharpe suggests, which is the reason to show this beside it. Feed
    it `session_nets`; rows within a day are not draws. None below `min_n`, on a flat series, or
    where the moments drive the variance term non-positive (no defined probability)."""
    p = _psr(values, benchmark, min_n)
    return None if p is None else round(p, 4)


def _psr(values: Sequence[float], benchmark: float, min_n: int) -> float | None:
    """`probabilistic_sharpe` unrounded: the deflated Sharpe and the backtest's study figures read it at
    full precision."""
    n = len(values)
    if n < min_n:
        return None
    mean = sum(values) / n
    m2 = sum((v - mean) ** 2 for v in values) / n
    if m2 <= 0:
        return None
    sr = mean / (m2 * n / (n - 1)) ** 0.5
    skew = (sum((v - mean) ** 3 for v in values) / n) / m2**1.5
    kurt = (sum((v - mean) ** 4 for v in values) / n) / m2**2
    var_term = 1 - skew * sr + (kurt - 1) / 4 * sr**2
    if var_term <= 0:
        return None
    z = (sr - benchmark) * (n - 1) ** 0.5 / var_term**0.5
    return statistics.NormalDist().cdf(z)


EULER_GAMMA = 0.5772156649015329


def expected_max_sharpe(trials: int, sharpe_variance: float) -> float:
    """The Sharpe the best of `trials` tries reaches by luck, given the variance of Sharpe across them
    (Bailey & López de Prado, 2014). Zero for one trial: there is nothing to be lucky against."""
    if trials <= 1 or sharpe_variance <= 0:
        return 0.0
    norm = statistics.NormalDist()
    sd = sharpe_variance**0.5
    return sd * (
        (1 - EULER_GAMMA) * norm.inv_cdf(1 - 1.0 / trials)
        + EULER_GAMMA * norm.inv_cdf(1 - 1.0 / (trials * math.e))
    )


def trial_variance(trial_sharpes: Sequence[float | None] | None) -> float | None:
    """The variance of Sharpe across the trials whose Sharpe is known; None under two, where there is no
    spread to read and `deflated_sharpe` uses the series' own."""
    known = [s for s in (trial_sharpes or []) if s is not None]
    return statistics.variance(known) if len(known) >= 2 else None


def deflated_sharpe(
    values: Sequence[float],
    trials: int,
    trial_sharpes: Sequence[float | None] | None = None,
    min_n: int = MIN_EFFECTIVE_N,
    *,
    sharpe_variance: float | None = None,
) -> float | None:
    """Deflated Sharpe Ratio (Bailey & López de Prado, 2014): the PSR against the Sharpe the best of
    `trials` would reach by luck, rather than against zero. The variance of Sharpe across the trials
    comes from the trials' own per-session Sharpes when two or more are known, else from this series'
    own sampling variance, (1 + SR^2/2) / (n - 1), the null's spread. Unrounded; None where the PSR
    is (below `min_n`, a flat series, an undefined variance term). One copy for the suite: the
    backtest's study statistics call it with their own minimum.

    A caller that reads many series against one set of trials works out `trial_variance` once and passes
    it as `sharpe_variance`, in place of `trial_sharpes`."""
    n = len(values)
    if n < max(min_n, 2):
        return None
    var = trial_variance(trial_sharpes) if sharpe_variance is None else sharpe_variance
    if var is None:
        sd = statistics.stdev(values)
        if sd == 0:
            return None
        sr = statistics.fmean(values) / sd
        var = (1 + sr**2 / 2) / (n - 1)
    return _psr(values, expected_max_sharpe(max(int(trials), 1), var), min_n)


def with_trials(groups: Mapping[str, Mapping], dated_nets: Mapping[str, Sequence[tuple[str, float]]]) -> dict:
    """Each group's reading with the trials it was read among (#996): every group of one read is an
    arm run side by side with the others, so picking the best of them and reading its Sharpe at face
    value is the selection-bias case.

    `trials` is {arms, scored, sessions}: the groups read together, those of them with a per-session
    Sharpe (`MIN_EFFECTIVE_N` sessions or more) -- the only ones a Sharpe could have picked, so the
    trial count -- and the distinct sessions any group traded. `dsr` is each group's PSR against the
    luck hurdle for `scored` trials, the variance from those groups' own per-session Sharpes,
    unrounded as the backtest's study statistics feed them. Pure; returns new readings keyed as
    `groups`, every other figure as it was."""
    sessions = len({s for nets in dated_nets.values() for s, _ in nets})
    plain = {tag: [v for _, v in dated_nets.get(tag, [])] for tag in groups}
    sharpes = {tag: _session_sharpe_unrounded(v) for tag, v in plain.items()}
    known = [s for s in sharpes.values() if s is not None]
    trials = {"arms": len(groups), "scored": len(known), "sessions": sessions}
    out: dict = {}
    for tag, reading in groups.items():
        d = deflated_sharpe(plain[tag], max(len(known), 1), known)
        out[tag] = {**reading, "trials": dict(trials), "dsr": None if d is None else round(d, 4)}
    return out


def _session_sharpe_unrounded(values: Sequence[float], min_n: int = MIN_EFFECTIVE_N) -> float | None:
    """`session_sharpe` at full precision: the spread of a few small Sharpes is too fine for 3 decimals."""
    if len(values) < max(min_n, 2):
        return None
    sd = statistics.stdev(values)
    return None if sd == 0 else statistics.fmean(values) / sd


def session_nets_dated(records: Sequence[Mapping]) -> list[tuple[str, float]]:
    """`session_nets`, paired with the session it belongs to -- for a caller that needs the date
    label (a chart x-axis), not just the ordered value series. Same pooling and exclusion rule,
    so the two never disagree about which sessions exist or their order; kept as a second
    function rather than a flag on `session_nets` so every existing tail-metric call site
    (whose contract is a plain float series) is untouched."""
    by_session: dict[str, float] = {}
    for r in records:
        s = r.get("session")
        if s and r.get("net_pnl") is not None:
            by_session[s] = by_session.get(s, 0.0) + r["net_pnl"]
    return [(s, round(by_session[s], 2)) for s in sorted(by_session)]


def first_unscored(records: Sequence[Mapping]) -> dict:
    """Where the session series stops being whole: the earliest session holding a record with no
    recorded net, and how many such records there are (`calibration_reading`'s `unscored`).

    `session_nets_dated` leaves such a record out, so that session's figure is the other records'
    net alone, and a session where none has a net is missing. A running total drawn over the series
    has no net from that session on; a chart stops there (#1848). The series itself is unchanged.
    `session` is None when every record has a net, or no unscored record carries a session."""
    gaps = [r for r in records if r.get("net_pnl") is None]
    sessions = [r["session"] for r in gaps if r.get("session")]
    return {"session": min(sessions) if sessions else None, "records": len(gaps)}


def money(records: Sequence[Mapping]) -> dict:
    """A group's money in the suite's layout (`docs/conventions/money-layout.md`): gross, then fees,
    settlement and slippage each in its own column, then net, so that gross - fees - settlement -
    slippage = net over the trades that record every part. Read from `core.ledgers`' split of each
    record's total cost, never recomputed.

    - `trades`: records with a net; `unrecorded`: those whose total cost was never recorded (their
      fees are n/r, never a zero), left out of every sum here so the columns still add up.
    - `slippage_inside_fill`: True where the module concedes slippage inside the fill price
      (MEIC, flies): it is in gross there, and `slippage` is None rather than a zero cost.
    - `premium`: the premium at entry (`entry_premium`) over the trades that record it and their
      cost, `premium_trades` of them; None where none does. `cost_drag_pct` is those trades' total
      cost (fees, settlement and slippage) / that premium x 100, so both sides are the same trades;
      None without a premium."""
    rows = [r for r in records if r.get("net_pnl") is not None]
    whole = [r for r in rows if r.get("fees") is not None and r.get("gross_pnl") is not None]
    inside = any(r.get("slippage_basis") == "in_gross" for r in rows)

    def total(key: str) -> float:
        return round(sum(float(r.get(key) or 0.0) for r in whole), 2)

    priced = [r for r in whole if r.get("entry_premium") is not None and r.get("cost") is not None]
    premium = round(sum(float(r["entry_premium"]) for r in priced), 2) if priced else None
    drag = (
        round(sum(float(r["cost"]) for r in priced) / premium * 100, 1)
        if premium is not None and premium > 0
        else None
    )

    return {
        "trades": len(rows),
        "unrecorded": len(rows) - len(whole),
        "gross": total("gross_pnl"),
        "fees": total("fees"),
        "settlement": total("settlement"),
        "slippage": None
        if inside
        else round(
            sum(float(r.get("slippage") or 0.0) for r in whole if r.get("slippage_basis") == "cost"), 2
        ),
        "net": total("net_pnl"),
        "slippage_inside_fill": inside,
        "premium": premium,
        "premium_trades": len(priced),
        "cost_drag_pct": drag,
    }


def worst_session(records: Sequence[Mapping]) -> dict | None:
    """The single worst session: {"session", "net"}. None when no record carries a session."""
    by_session: dict[str, float] = {}
    for r in records:
        s = r.get("session")
        if s and r.get("net_pnl") is not None:
            by_session[s] = by_session.get(s, 0.0) + r["net_pnl"]
    if not by_session:
        return None
    s = min(by_session, key=lambda k: by_session[k])
    return {"session": s, "net": round(by_session[s], 2)}


def cvar(
    values: Sequence[float], quantile: float = CVAR_QUANTILE, min_n: int = CVAR_MIN_SESSIONS
) -> float | None:
    """Expected shortfall over per-session nets: the mean of the worst `quantile` of sessions
    (at least one). Refuses (None) below `min_n` sessions — see the constants above."""
    worst = _cvar_worst(values, quantile, min_n)
    return None if worst is None else round(sum(worst) / len(worst), 2)


def _cvar_worst(values: Sequence[float], quantile: float, min_n: int) -> list[float] | None:
    """The sessions `cvar` averages, worst first: the one definition `cvar` and `cvar_tail` share."""
    n = len(values)
    if n < min_n:
        return None
    return sorted(values)[: max(1, int(n * quantile))]


def cvar_tail(
    values: Sequence[float], quantile: float = CVAR_QUANTILE, min_n: int = CVAR_MIN_SESSIONS
) -> dict | None:
    """The sessions `cvar` averages, as a count and the cut-off (the best of them), so a chart of the
    tail marks exactly what the number is over. None where `cvar` refuses."""
    worst = _cvar_worst(values, quantile, min_n)
    if worst is None:
        return None
    return {"count": len(worst), "of": len(values), "cut": round(worst[-1], 2), "quantile": quantile}


#: The rolling window the performance tab draws (#996), in sessions.
ROLLING_WINDOW = 20


def rolling_eras(
    dated_nets: Sequence[tuple[str, float]], starts: Sequence[str], window: int = ROLLING_WINDOW
) -> list[dict]:
    """A `window`-session rolling mean session net and per-session Sharpe, restarting at each era
    start (#996): no window mixes sessions from two set-ups. `starts` are the dates an era began after
    the first (`analysis.windows.era_starts`). Each era: {start, end, sessions, points}, a point
    [session, mean, sharpe] from its `window`-th session on; an era shorter than `window` has none,
    and says how many it holds. Sharpe is None over a flat window."""
    ordered = sorted(dated_nets, key=lambda p: p[0])
    bounds = sorted(set(starts))
    eras: list[list[tuple[str, float]]] = []
    for session, net in ordered:
        if not eras or any(eras[-1][-1][0] < b <= session for b in bounds):
            eras.append([])
        eras[-1].append((session, net))
    out = []
    for era in eras:
        points = []
        for i in range(window - 1, len(era)):
            w = [v for _, v in era[i - window + 1 : i + 1]]
            sd = statistics.stdev(w) if len(w) > 1 else 0.0
            mean = statistics.fmean(w)
            points.append([era[i][0], round(mean, 2), None if sd == 0 else round(mean / sd, 3)])
        out.append({"start": era[0][0], "end": era[-1][0], "sessions": len(era), "points": points})
    return out


def net_by_label(dated_nets: Sequence[tuple[str, float]], labels: Mapping[str, str | None]) -> dict:
    """Session nets split by a label each session carries (a market regime): {label: {sessions, net,
    mean}}, with an unlabelled session under "unmeasured", never folded into a label."""
    out: dict[str, dict] = {}
    for session, net in dated_nets:
        key = labels.get(session) or "unmeasured"
        row = out.setdefault(key, {"sessions": 0, "net": 0.0})
        row["sessions"] += 1
        row["net"] += net
    for row in out.values():
        row["net"] = round(row["net"], 2)
        row["mean"] = round(row["net"] / row["sessions"], 2)
    return out


def mae_quartiles(pairs: Sequence[tuple[float, float]]) -> dict | None:
    """Over (mae, net) per position: the worst quarter by MAE and the best quarter, each with how
    many closed above zero, and the MAE that bounds it. One rule for every module's position size.
    None under four positions (no quarter to speak of)."""
    n = len(pairs)
    if n < 4:
        return None
    by_mae = sorted(pairs, key=lambda p: p[0])
    q = n // 4
    worst, best = by_mae[:q], by_mae[-q:]

    def quarter(side: Sequence[tuple[float, float]], bound: str, mae: float) -> dict:
        return {"positions": q, "closed_above": sum(1 for _, net in side if net > 0), bound: round(mae, 2)}

    return {
        "positions": n,
        "worst": quarter(worst, "mae_at_most", worst[-1][0]),
        "best": quarter(best, "mae_at_least", best[0][0]),
    }


def drawdown_span(values: Sequence[float]) -> dict:
    """Duration to `max_drawdown`'s depth: the longest peak-to-recovery stretch of the running-sum
    path, in observations (sessions when fed `session_nets`). {"longest": int, "open": int} —
    `open` is the stretch still below its peak at the end of the series, NOT clamped into
    `longest`: an ongoing drawdown is a different fact from a survived one, and folding them
    together would report a live bleed as history."""
    running = peak = 0.0
    longest = current = 0
    for v in values:
        running += v
        if running >= peak:
            peak = running
            current = 0
        else:
            current += 1
            longest = max(longest, current)
    return {"longest": longest, "open": current}


def sample_progress(n: int, targets: Sequence[int] = (30, 100)) -> dict:
    """Progress toward the significance targets (earnings' 30/100 convention, suite-wide):
    {"n", "targets", "next_target", "progress"} — progress is n over the next unmet target,
    capped at 1.0 when every target is met."""
    targets = sorted(targets)
    nxt = next((t for t in targets if n < t), None)
    return {
        "n": n,
        "targets": list(targets),
        "next_target": nxt,
        "progress": round(min(n / nxt, 1.0), 4) if nxt else 1.0,
    }


def calibration_reading(records: Sequence[Mapping]) -> dict:
    """The promotion-evidence bundle for one attribution group of normalized records.

    Extends the original sample/win_rate/days/net_pnl reading with the comparability
    metrics (return_on_capital, sharpe, max_drawdown over the session-ordered path),
    the cost-sensitivity restatement (net at a doubled slippage fraction — linear, so
    it is net minus the recorded slippage), and the coverage counts that keep partial
    instrumentation honest. Shapes match what `recommend_promotion` reads.

    `net_pnl_2x_slippage` and `return_on_capital` render None rather than a value quietly
    computed from an incomplete or unmeasured sample (found live 2026-08-14: several arms
    reported net_pnl_2x_slippage identical to net_pnl because slippage was never recorded on
    any of their trades — sum-of-nothing summed to 0, indistinguishable from a genuinely
    zero-slippage arm unless the coverage is checked). `net_pnl_2x_slippage` needs the WHOLE
    sample's slippage known, same requirement `_qualify_one`'s `require_slippage_survival`
    check already enforces one level up — this makes the number itself honest rather than
    leaving an honest reading downstream of a dishonest one. A record's slippage summing to
    exactly 0 even at full coverage is treated the same way: a real per-trade slippage model
    essentially never nets to precisely zero over more than a couple of trades, so that pattern
    reads as "never wired up" rather than "measured and happened to be zero." Both checks are
    skipped for an empty group (n=0), where a literal 0.0 is not standing in for anything
    unmeasured."""
    # A record with no recorded net (n/r) is counted, not scored: `sample` and every figure below
    # are over the scored ones, and `unscored` says how many were left out.
    ordered = sorted(_scored(records), key=lambda r: r.get("session") or "")
    nets = [r["net_pnl"] for r in ordered]
    n = len(nets)
    wins = sum(1 for v in nets if v > 0)
    sessions = {r.get("session") for r in ordered if r.get("session")}
    known_slips = [r["slippage"] for r in ordered if r.get("slippage") is not None]
    slippage_coverage = len(known_slips)
    stressed = round(sum(nets) - sum(known_slips), 2)
    if n > 0 and (slippage_coverage < n or sum(known_slips) == 0):
        stressed = None
    capital_coverage = sum(1 for r in ordered if r.get("capital"))
    roc = return_on_capital(ordered) if capital_coverage == n and n > 0 else None
    max_profit_coverage = sum(1 for r in ordered if r.get("max_profit"))
    return {
        "sample": n,
        "unscored": len(records) - n,
        "win_rate": round(wins / n, 4) if n else None,
        "sessions": len(sessions),
        "net_pnl": round(sum(nets), 2),
        "net_pnl_2x_slippage": stressed,
        "slippage_coverage": slippage_coverage,
        "return_on_capital": roc,
        "capital_coverage": capital_coverage,
        "sharpe": sharpe(nets),
        "max_drawdown": max_drawdown(nets),
        "sample_progress": sample_progress(n),
        # Expansion: edge and risk-adjusted per-trade,
        # tail and duration per-session. Report-only — no qualification rule reads these yet; the
        # promotion-gate question is deliberately deferred (see the plan's open questions).
        "expectancy": expectancy(nets),
        "profit_factor": profit_factor(nets),
        # 2026-11-07: the payoff beside the win rate, so a high win rate with a larger average loss
        # shows the rate it needs. Report-only, like the block it joins.
        **payoff(nets),
        "sortino": sortino(nets),
        "sqn": sqn(nets),
        "worst_session": worst_session(ordered),
        "cvar": cvar(session_nets(ordered)),
        "cvar_quantile": CVAR_QUANTILE,
        "cvar_min_sessions": CVAR_MIN_SESSIONS,
        "drawdown_span": drawdown_span(session_nets(ordered)),
        # Per-session risk-adjusted reads, beside the per-trade `sharpe` (kept, unchanged: stored
        # readings and the arm-identity check compare on it). Report-only, like the block above.
        "session_sharpe": session_sharpe(session_nets(ordered)),
        "psr": probabilistic_sharpe(session_nets(ordered)),
        # Capture rate:
        # capture_rate needs FULL max_profit coverage across the sample before reporting a value,
        # same discipline as return_on_capital above -- a partial-coverage ratio would silently
        # compare a smaller, unstated sub-sample against the group's headline `n`. max_profit_pct/
        # max_loss_pct are per-trade distributions (median), so they report over whatever coverage
        # exists rather than requiring the whole sample -- a median is legitimately meaningful over
        # a subset, unlike a summed ratio.
        "capture_rate": (
            capture_rate(ordered)
            if max_profit_coverage == n and n > 0
            else {"value": None, "n": max_profit_coverage}
        ),
        "max_profit_coverage": max_profit_coverage,
        "max_profit_pct": max_profit_pct(ordered),
        "max_loss_pct": max_loss_pct(ordered),
    }
