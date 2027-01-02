"""The guard mutants, and the pytest plugin that applies one -- in memory, never on disk.

A guard is only worth its failures ("A guard has to be shown to fail", docs/conventions/working-rules.md).
Each entry below breaks one guard the way a regression would, and names the test that must then FAIL.
`scripts/guard_mutants.py` runs those tests once clean (they must pass) and once per mutant (they must not).
The source is never edited: the plugin patches a module attribute when pytest starts, inside that one test
process, so a mutant cannot leak into the checkout or another run.

Loaded with `-p guard_mutants_plugin` and the mutant's id in CHERRYPICK_GUARD_MUTANT. Without that
variable it does nothing.
"""

from __future__ import annotations

import importlib
import os
from dataclasses import dataclass

ENV = "CHERRYPICK_GUARD_MUTANT"


@dataclass(frozen=True)
class Mutant:
    id: str
    breaks: str  # what the mutant does, in the words a failure report should use
    package: str  # packages/<package>, where pytest runs (its own conftest and config)
    tests: tuple[str, ...]  # node ids, relative to the package, that must fail under the mutant
    module: str
    attr: str
    replacement: str  # a key into REPLACEMENTS


def _always_true(*_args, **_kwargs):
    return True


def _all_window_events(_self, _window_key):
    from cherrypick.core.streamrequests import WINDOW_EVENTS

    return WINDOW_EVENTS


def _devnull_stderr(_self, _spec, _st):
    import subprocess

    return subprocess.DEVNULL


def _nothing(*_args, **_kwargs):
    return None


def _urllib_redirect():
    import urllib.request

    return urllib.request.HTTPRedirectHandler.redirect_request


def _always_false(*_args, **_kwargs):
    return False


def _gone_at_once(_self, _spec, _st):
    return True, 0


def _every_resting_buy(resting, _part_filled):
    return [(p["symbol"], p["shares"] * p["price"]) for _, p in resting]


def _every_ladder_on():
    from cherrypick.ladder import live_gates

    real = live_gates.ladder
    return lambda live, symbol: real(live, symbol) | {"enabled": True}


def _no_groups(*_args, **_kwargs):
    return {}


def _places_live(broker, spec):
    return broker.place(spec, True)


def _unguarded(_log, fn, *args, **kwargs):
    return fn(*args, **kwargs)


def _session_only(row, session):
    from cherrypick.earnings.verdict import session_of

    return session_of(row.get("opened_at")) == session


def _refuses_only_a_skip(row):
    from cherrypick.earnings import filtered_arm

    names = filtered_arm.skips("iron_condor", row)
    return f"rule_skips:{names[0]}" if names else None


def _no_payoff_bound(_legs):
    return 1e6


def _latch_overwrites(conn, session, selection, *, at=None):
    import json

    conn.execute(
        "INSERT OR REPLACE INTO live_selections (session_date, selected_at, selection_json) VALUES (?, ?, ?)",
        (session, at or 0.0, json.dumps(selection)),
    )
    return True


class _OpenAdapter:
    """An adapter whose live gate is open: it takes every submission."""

    def place(self, *_args):
        return {"ok": True}

    replace = place


def _empty_paper_scan(_path, _day):
    return {"trades": [], "reviews": []}


def _ledger_follows_paper():
    from cherrypick.earnings import paths

    return str(paths.data_path("live_trades.db"))


def _old_earnings_account():
    """earnings' live account read from its own service first, where an old number may still sit."""
    from cherrypick.earnings import credentials as c

    return c.CredentialStore(c.SERVICE_NAME, legacy_service_names=(c.SHARED_SERVICE,)).designated_account()


def _no_blockers(*_args, **_kwargs):
    return []


def _kill_never_blocks(*_args, **_kwargs):
    from cherrypick.core import killcriteria

    return {"state": killcriteria.NORMAL, "reasons": []}


def _scores_estimated_fees(r):
    """The kill check's `_scored` without its estimate check: a live net on a modeled fee is scored."""
    return r.get("net_pnl") is not None


def _never_tripped(*_args, **_kwargs):
    return {"tripped": False, "unrealized": 0.0, "limit": 0.0}


def _adapter_places_any_buy(self, spec, live):
    """The ladder adapter's `place` without its own check: core's placement, which reads only the gates
    that block everything, so a buy goes out under the halt flag or on a half day."""
    from cherrypick.core import execution

    return execution.Broker.place(self, spec, live)


async def _trading_account_first_listed(account_number=None):
    """meic's `tt._trading_account` as it was before the designation: whichever account `_get_account`
    resolves, the login's first listed when none is named, and any number typed on the command line."""
    from cherrypick.meic import tt

    return await tt._get_account(account_number)


def _door_ignores_size():
    """The manual door's `_manual_open_refusal` with every leg read as one contract: its halt, arm and
    kill checks stay, the cap on an order wider than the loop would size to does not."""
    from cherrypick.meic import tt

    original = tt._manual_open_refusal

    def patched(config, spec):
        legs = [{**leg, "quantity": 1} for leg in spec.get("legs") or []]
        return original(config, {**spec, "legs": legs})

    return patched


def _placed_nothing(*_args, **_kwargs):
    return {"resting_placed": 0, "resting_failed": 0}


def _polled_nothing(*_args, **_kwargs):
    return {"resting_working": 0, "resting_filled": 0, "resting_dead": 0}


def _cancel_never_confirmed(trade, side, broker, _db_path, _log):
    """meic's `_clear_resting_stop` sending the cancel and going on whatever the broker answered: the
    side's own close goes out beside a resting stop that may still be working."""
    from cherrypick.meic import live_loop

    oid = live_loop._resting_working(trade, side)
    if oid and hasattr(broker, "cancel"):
        broker.cancel(oid)
    return True


def _no_manage_snapshot(_symbol, _db_path, _broker, **_kwargs):
    """meic's `_manage_snapshot` finding nothing held, so a failed entry snapshot fails the tick as it
    did before the manage-only path: nothing is confirmed, stopped or closed on the held legs."""
    report = {"open_trades": 0, "legs": 0, "sources": {"stream": 0, "rest": 0}, "unpriced": []}
    return {}, report


def _manage_unpriced_is_fine():
    """meic's `_manage_snapshot` reporting every held leg priced, so a manage-only tick that could not
    price one reads as having done its job."""
    from cherrypick.meic import live_loop

    original = live_loop._manage_snapshot

    def patched(symbol, db_path, broker, **kwargs):
        snapshot, report = original(symbol, db_path, broker, **kwargs)
        return snapshot, {**report, "unpriced": []}

    return patched


def _features_read_ahead():
    """The real `feature_series`, except each session's close extremity is the NEXT session's: the
    one-bar look-ahead the range-features truncation guard exists to catch."""
    original = importlib.import_module("cherrypick.core.rangefeatures").feature_series

    def patched(bars):
        out = original(bars)
        for i in range(len(out) - 1):
            out[i]["close_extremity"] = out[i + 1]["close_extremity"]
        return out

    return patched


def _decide_after_window():
    """contango's `record_misses` replaced by a full decision pass: the late fill after the decision
    window that the after-window rule exists to forbid."""
    loop = importlib.import_module("cherrypick.contango.paper_loop")

    def patched(config, conn, *, cache_path, day):
        return loop.run_decisions(config, conn, cache_path=cache_path, day=day, final=True)

    return patched


def _enter_after_window():
    """weeklyput's `record_misses` replaced by an entry pass: a put sold after the entry window,
    the late fill the after-window rule exists to forbid."""
    loop = importlib.import_module("cherrypick.weeklyput.paper_loop")

    def patched(config, conn, *, cycle, day, cache_path):
        return loop.run_entries(config, conn, cycle=cycle, day=day, cache_path=cache_path, final=True)

    return patched


def _automations_fill_after_window():
    """The automations' entry window read as open until the bell, both where the loop asks
    (`feed.entry_window`) and where the engine does (`entry_due`): an arm entering after its window
    closed, the late fill the after-window rule exists to forbid. The rule is held twice, so the mutant
    breaks both."""
    engine = importlib.import_module("cherrypick.automations.engine")
    feed = importlib.import_module("cherrypick.automations.feed")
    model = importlib.import_module("cherrypick.automations.model")
    real_due, real_window = engine.entry_due, feed.entry_window

    def due(arm, snap):
        e = arm["entry"]
        if e["kind"] == "time":
            return model.hhmm(e["at"]) <= snap.minute, snap.minute
        return real_due(arm, snap)

    engine.entry_due = due

    def window(arm):
        return real_window(arm)[0], 960

    return window


def _decide_all_unstacked():
    """The automations' `paper.decide_all` deciding every arm on the snapshot as it was, so an arm that enters
    is not seen by the arms after it (the cross-arm gate and the limits would read a book that is behind)."""
    engine = importlib.import_module("cherrypick.automations.engine")

    def patched(arms, snap, *, costs=None):
        return [
            engine.decide(a, snap, costs=costs)
            for _, a in sorted(arms.items())
            if a.get("enabled", True) and a["symbol"] == snap.symbol
        ]

    return patched


def _target_is_a_cent():
    """ladder's `rules.target` pricing every lot's sale at a cent: a lot sold the first tick its bid is
    looked at, the sale-only-at-the-target rule the module exists to hold broken."""
    return lambda *_args, **_kwargs: 0.01


def _cancels_sells_too():
    """ladder's `orders.cancel_buys` naming every ladder order, a resting sell included."""
    orders = importlib.import_module("cherrypick.ladder.orders")

    def patched(working, reason):
        out = orders.Plan(armed=True, buys_blocked=[reason])
        out.actions += [orders._cancel(w, "TQQQ", "buy", reason) for w in working]
        return out

    return patched


def _buy_level_above():
    """ladder's `rules.buy_level` ten per cent above the rule's own number: a lot bought on a price
    that has not fallen as far as the rule says."""
    rules = importlib.import_module("cherrypick.ladder.rules")
    real = rules.buy_level

    def patched(*args, **kwargs):
        level = real(*args, **kwargs)
        return None if level is None else round(level * 1.1, 2)

    return patched


def _plan_inputs_without_stale():
    """ladder's live `plan_inputs` reporting no stale fund: a new live buy placed on a quote older
    than the overnight bound, the stale-quote gate broken."""
    live_tick = importlib.import_module("cherrypick.ladder.live_tick")
    real = live_tick.plan_inputs

    def patched(*args, **kwargs):
        return {**real(*args, **kwargs), "stale_quotes": []}

    return patched


def _ignore_as_of(rows, _as_of):
    """flies' intraday pack reading every row regardless of its instant: the look-ahead the
    truncation test exists to catch."""
    return list(rows)


def _uncapped(chosen, _ceiling):
    """flies' live agent mode taking the day's choice whatever config allows."""
    return chosen


def _agent_fails_open(config, arm, _day, _now):
    """flies' intraday-agent arm dropping its gate when there is no fresh decision, rather than
    falling back to the fixed rule."""
    arms = dict(config.get("arms") or {})
    arms[arm] = {**(arms.get(arm) or {}), "refuse_completion_against_trend": False}
    return {**config, "arms": arms}, None


def _no_t(_df):
    """flies' agent qualification judging a paired mean with no allowance for its noise."""
    return 0.0


def _unscored_passes(cid, mode, label, value, threshold, passed):
    """flies' agent qualification counting a criterion it cannot score yet as passed."""
    return {
        "id": cid,
        "mode": mode,
        "label": label,
        "value": value,
        "threshold": threshold,
        "pass": True if passed is None else passed,
    }


def _shadow_acts(params, acfg, arm_record, session, now):
    """flies' live agent acting on its decision in shadow mode, which only records."""
    from cherrypick.flies import intraday_advice

    mode = intraday_advice.live_mode_today(acfg, arm_record, session)
    decision = intraday_advice.read_decision("live", session=session, now=now) if mode != "off" else None
    if decision is not None:
        params = {**params, "refuse_completion_against_trend": decision["trend_gate"] == "on"}
    return params, {"mode": mode, "decision": decision}


def _every_mode_offered(_cfg, _qualification):
    """flies' live selection offering every agent mode whatever the evidence says."""
    return ["off", "shadow", "gates", "gates_and_closures"]


def _identity(mode):
    """flies' live agent treating a mode with no live implementation as if it had one."""
    return mode


def _gate_sees_ahead(decisions, at, ttl_seconds):
    """flies' replay letting an entry follow a decision made AFTER it (look-ahead)."""
    near = [d for d in decisions if abs(d["as_of"] - at) <= ttl_seconds]
    return max(near, key=lambda d: d["as_of"])["trend_gate"] if near else None


def _replay_overwrites(values, decided, replay):
    """flies' qualification letting a replayed session replace a forward one."""
    taken = []
    for day, s in sorted(((replay or {}).get("sessions") or {}).items()):
        for k in ("control", "rule", "agent"):
            values[k][day] = s[k]
        if s.get("decided"):
            decided.add(day)
        taken.append(day)
    return taken


def _always_filled(pack):
    """flies' pack completeness calling every block recorded, so thin packs pool with full ones."""
    return {k: "filled" for k in pack if not str(k).startswith("_") and k not in ("pack_version", "now")}


def _one_row_value_area(counts, poc, share=0.70):
    """marketprofile's value area grown one row at a time instead of the CBOT two-row expansion."""
    lo = hi = poc
    acc, total = counts[poc], sum(counts)
    while acc < share * total and (lo > 0 or hi < len(counts) - 1):
        up = counts[hi + 1] if hi + 1 < len(counts) else -1
        dn = counts[lo - 1] if lo > 0 else -1
        if up >= dn:
            hi += 1
            acc += up
        else:
            lo -= 1
            acc += dn
    return lo, hi


def _signals_read_ahead():
    """The real `_kind_series`, except each bar's state is the next bar's: the one-bar look-ahead the
    signals' truncation guard exists to catch."""
    original = importlib.import_module("cherrypick.core.signals")._kind_series

    def patched(spec, bars, *args, **kwargs):
        st, value = original(spec, bars, *args, **kwargs)
        return st[1:] + st[-1:], value

    return patched


def _signals_filter_forming():
    """The real `_last_completed`, except each bar reads the wide bar it falls in, still forming: the
    look-ahead a filter on its own interval must never take."""

    def patched(wide, bars):
        out = []
        for b in bars:
            here = [j for j, w in enumerate(wide) if w.session == b.session and w.start <= b.start < w.end]
            out.append(here[0] if here else None)
        return out

    return patched


def _signals_confirm_once():
    """The real `_candidates`, with every confirmation treated as one bar."""
    original = importlib.import_module("cherrypick.core.signals")._candidates

    def patched(states, values, bars, **kw):
        return original(states, values, bars, **{**kw, "confirm": 1})

    return patched


def _iv_falls_back_to_mid():
    """The real `_row_iv`, except a row with no IV of its own is implied from its mid: the quiet mixing
    of two sources in one chain that the chain measures refuse."""
    original = importlib.import_module("cherrypick.core.chainmeasures")._row_iv

    def patched(row, *, iv_from, forward, years):
        got = original(row, iv_from=iv_from, forward=forward, years=years)
        if got is None and iv_from == "row":
            return original(row, iv_from="mid", forward=forward, years=years)
        return got

    return patched


def _control_reads_ahead():
    """The real `control_entries`, except a session that fires at any minute of its day is out of the
    control at every minute: the control chosen by what the session did later."""
    original = importlib.import_module("cherrypick.backtest.signalstudy").control_entries

    def patched(request, index, states, minutes, first_fired):
        return original(request, index, states, minutes, dict.fromkeys(first_fired, 0))

    return patched


def _em_reads_entry_close():
    """The real `_vol_at`, except every entry reads its own session's vol close, which an intraday
    entry cannot know yet."""
    original = importlib.import_module("cherrypick.backtest.signalstudy")._vol_at

    def patched(vol, dates, session, _minute):
        return original(vol, dates, session, 10**6)

    return patched


def _gates_ignore_weekdays():
    """The real `_gates_pass`, except a job's `weekdays` is never read: a Sunday-only job runs every day."""
    import dataclasses

    original = importlib.import_module("cherrypick.orchestrator.jobspec")._gates_pass

    def patched(spec, now, holidays):
        return original(dataclasses.replace(spec, weekdays=()), now, holidays)

    return patched


def _reader_before_its_writer():
    """The real `STEP_READS`, except the index bars are said to read the landing that runs after them."""
    jobspec = importlib.import_module("cherrypick.orchestrator.jobspec")
    morning = {**jobspec.STEP_READS[jobspec.MORNING_PIPELINE], "technicals-index-bars": ("technicals-land",)}
    return {**jobspec.STEP_READS, jobspec.MORNING_PIPELINE: morning}


def _exit_code_read_from_every_job():
    from cherrypick.core import exitcodes

    return lambda _job_id, code: None if code is None else exitcodes.read_code(code)


def _dispersion_moves_together():
    """The real `dispersion`'s shock, except every name moves the same way by beta, as the stress line
    does: the perfect correlation under which a hedge across names can never lose on both sides."""
    portfolio = importlib.import_module("cherrypick.manage.portfolio")

    def patched(rows, rate, cfg, net_liq):
        ivs = [r["iv_index"] for r in rows if r["legs"] and r.get("iv_index")]
        move = (
            float(cfg["sigmas"])
            * (sum(ivs) / len(ivs) if ivs else 0.0)
            * (float(cfg["horizon_days"]) / 365.0) ** 0.5
        )
        pnl = min(portfolio.book_pnl(rows, 1.0, rate, m)[0] for m in (move, -move))
        return {
            "sigmas": float(cfg["sigmas"]),
            "horizon_days": float(cfg["horizon_days"]),
            "pnl": round(pnl, 2),
            "pct_net_liq": round(pnl / net_liq, 4) if net_liq else None,
            "names": [],
            "left_out": [],
        }

    return patched


def _any_adapted_batch(_scout, derived, copy_id):
    """Accepts any derived batch: its copy, unchecked against its parent."""
    return dict(next(c for c in derived.get("candidates") or [] if c.get("id") == copy_id))


def _blowout_reference_uncapped(trade, now_s):
    """MEIC's blown-out-quote reference, read even when the last priced tick already held a stop."""
    import json

    from cherrypick.meic import paper

    try:
        ref = json.loads(trade.get("stop_quote_ref") or "null")
    except (TypeError, ValueError):
        return None
    if not isinstance(ref, dict):
        return None
    age = now_s - float(ref.get("t") or 0)
    return ref if 0 < age <= paper.BLOWOUT_REF_MAX_AGE_S else None


def _blowout_reference_never_stale(trade, _now_s):
    """MEIC's blown-out-quote reference, read however old it is."""
    import json

    try:
        ref = json.loads(trade.get("stop_quote_ref") or "null")
    except (TypeError, ValueError):
        return None
    return ref if isinstance(ref, dict) and not ref.get("skipped") else None


def _carries_everything(base, entry):
    """A further account's block filled in from the main one's, caps and permissions with it."""
    return {k: v for k, v in base.items() if k not in entry}


def _main_arm_only(name, login, record):
    """The standing-arm test before a further account could have one."""
    from cherrypick.orchestrator import jobspec

    return login is None and jobspec.record_stands(name, record)


def _main_config_for(args):
    from cherrypick.ladder import cli

    return cli.load_config(args.config)


def _settled_cash_rule():
    from cherrypick.core.live.cash import settled_cash

    return settled_cash


REPLACEMENTS = {
    "main_arm_key": lambda: lambda: "ladder",
    "main_config_for": lambda: _main_config_for,
    "settled_cash_rule": lambda: _settled_cash_rule,
    "main_arm_only": lambda: _main_arm_only,
    "carries_everything": lambda: _carries_everything,
    "no_payoff_bound": lambda: _no_payoff_bound,
    "latch_overwrites": lambda: _latch_overwrites,
    "open_adapter": lambda: _OpenAdapter,
    "empty_paper_scan": lambda: _empty_paper_scan,
    "ledger_follows_paper": lambda: _ledger_follows_paper,
    "session_only": lambda: _session_only,
    "refuses_only_a_skip": lambda: _refuses_only_a_skip,
    "blowout_reference_uncapped": lambda: _blowout_reference_uncapped,
    "blowout_reference_never_stale": lambda: _blowout_reference_never_stale,
    "meic_bands_moved": lambda: (("low", 17.0), ("elevated", 24.0), ("high", 34.0), ("crisis", float("inf"))),
    "always_true": lambda: _always_true,
    "never_a_leftover": lambda: 10**12,
    "all_window_events": lambda: _all_window_events,
    "devnull_stderr": lambda: _devnull_stderr,
    "nothing": lambda: _nothing,
    "always_false": lambda: _always_false,
    "places_live": lambda: _places_live,
    "gone_at_once": lambda: _gone_at_once,
    "no_groups": lambda: _no_groups,
    "every_ladder_on": _every_ladder_on,
    "every_resting_buy": lambda: _every_resting_buy,
    "unguarded": lambda: _unguarded,
    "features_read_ahead": _features_read_ahead,
    "decide_after_window": _decide_after_window,
    "enter_after_window": _enter_after_window,
    "automations_fill_after_window": _automations_fill_after_window,
    "decide_all_unstacked": lambda: _decide_all_unstacked(),
    "ignore_as_of": lambda: _ignore_as_of,
    "target_is_a_cent": _target_is_a_cent,
    "buy_level_above": _buy_level_above,
    "cancels_sells_too": _cancels_sells_too,
    "plan_inputs_without_stale": _plan_inputs_without_stale,
    "uncapped": lambda: _uncapped,
    "agent_fails_open": lambda: _agent_fails_open,
    "no_t": lambda: _no_t,
    "unscored_passes": lambda: _unscored_passes,
    "shadow_acts": lambda: _shadow_acts,
    "every_mode_offered": lambda: _every_mode_offered,
    "identity": lambda: _identity,
    "dispersion_moves_together": _dispersion_moves_together,
    "reader_before_its_writer": _reader_before_its_writer,
    "exit_code_read_from_every_job": _exit_code_read_from_every_job,
    "gates_ignore_weekdays": _gates_ignore_weekdays,
    "gate_sees_ahead": lambda: _gate_sees_ahead,
    "replay_overwrites": lambda: _replay_overwrites,
    "always_filled": lambda: _always_filled,
    "one_row_value_area": lambda: _one_row_value_area,
    "signals_read_ahead": _signals_read_ahead,
    "signals_confirm_once": _signals_confirm_once,
    "signals_filter_forming": _signals_filter_forming,
    "plan_reads_fixed_time": lambda: lambda _name: ({}, False, None),
    "iv_falls_back_to_mid": _iv_falls_back_to_mid,
    "nothing_missing": lambda: lambda *_a, **_k: set(),
    "due_forever": lambda: lambda *_a, **_k: 10**6,
    "gate_always_passes": lambda: lambda _gate, _ctx: (True, None),
    "control_reads_ahead": _control_reads_ahead,
    "em_reads_entry_close": _em_reads_entry_close,
    "no_blockers": lambda: _no_blockers,
    "old_earnings_account": lambda: _old_earnings_account,
    "no_modules": lambda: frozenset(),
    "no_orphans": lambda: lambda *_a, **_k: 0,
    "every_blocker_a_switch": lambda: lambda *_a, **_k: ["live.enabled"],
    "kill_never_blocks": lambda: _kill_never_blocks,
    "never_tripped": lambda: _never_tripped,
    "scores_estimated_fees": lambda: _scores_estimated_fees,
    "adapter_places_any_buy": lambda: _adapter_places_any_buy,
    "trading_account_first_listed": lambda: _trading_account_first_listed,
    "door_ignores_size": _door_ignores_size,
    "no_quantity_cap": lambda: 10**6,
    "placed_nothing": lambda: _placed_nothing,
    "polled_nothing": lambda: _polled_nothing,
    "cancel_never_confirmed": lambda: _cancel_never_confirmed,
    "no_manage_snapshot": lambda: _no_manage_snapshot,
    "manage_unpriced_is_fine": _manage_unpriced_is_fine,
    "no_words": lambda: "",
    "any_adapted_batch": lambda: _any_adapted_batch,
    "urllib_redirect": _urllib_redirect,
}


MUTANTS: tuple[Mutant, ...] = (
    Mutant(
        id="alpaca-host-pin",
        breaks="the Alpaca adapter calls whatever address it is given, the live one included",
        package="core",
        tests=("tests/test_alpaca_client.py::test_only_the_paper_host",),
        module="cherrypick.core.alpaca.client",
        attr="check_url",
        replacement="nothing",
    ),
    Mutant(
        id="alpaca-no-redirect",
        breaks="the Alpaca adapter follows a redirect, carrying the key to another host",
        package="core",
        tests=("tests/test_alpaca_client.py::test_a_redirect_is_not_followed",),
        module="cherrypick.core.alpaca.client",
        attr="NoRedirect.redirect_request",
        replacement="urllib_redirect",
    ),
    Mutant(
        id="meic-pair-broker-resolution",
        breaks="a real-money MEIC account is handed the Alpaca adapter, and a paper pair's rules",
        package="meic",
        tests=("tests/test_live_pairs.py::test_adapter_resolution",),
        module="cherrypick.meic.live_account",
        attr="is_paper",
        replacement="always_true",
    ),
    Mutant(
        id="meic-arm-exempt-paper-only",
        breaks="a real-money MEIC account trades with nobody having armed it for the day",
        package="meic",
        tests=("tests/test_live_paper_pair.py::test_only_a_paper_pair_runs_unarmed",),
        module="cherrypick.meic.live_loop",
        attr="arm_exempt",
        replacement="always_true",
    ),
    Mutant(
        id="meic-paper-dry-run-sends-nothing",
        breaks="a paper pair's dry_run stage sends an order when the loop asks it to",
        package="meic",
        tests=(
            "tests/test_live_paper_pair.py::test_a_dry_run_ledger_sends_nothing_whatever_the_loop_decides",
        ),
        module="cherrypick.meic.paper_pair",
        attr="stage_refusal",
        replacement="no_blockers",
    ),
    Mutant(
        id="meic-paper-partial-fill-stops",
        breaks="a paper pair opens a new condor while a partly filled order waits for a person",
        package="meic",
        tests=("tests/test_live_paper_pair.py::test_no_entry_in_the_tick_that_finds_the_partial_fill",),
        module="cherrypick.meic.paper_pair",
        attr="stopped_blockers",
        replacement="no_blockers",
    ),
    Mutant(
        id="alpaca-cancel-confirmed",
        breaks="a close is replaced while Alpaca can still fill the one it was asked to cancel",
        package="meic",
        tests=("tests/test_live_paper_pair.py::test_a_close_is_not_replaced_until_its_cancel_is_final",),
        module="cherrypick.core.alpaca",
        attr="_over_unfilled",
        replacement="always_true",
    ),
    Mutant(
        id="alpaca-call-list",
        breaks="the Alpaca adapter sends any call, the bulk cancel and a liquidation among them",
        package="core",
        tests=("tests/test_alpaca_client.py::test_only_listed_calls_are_sent",),
        module="cherrypick.core.alpaca.client",
        attr="check_call",
        replacement="nothing",
    ),
    Mutant(
        id="kill-scores-estimated-fee",
        breaks="the live kill check scores a net standing on an estimated fee",
        package="core",
        tests=("tests/test_killcriteria.py::test_live_nets_skip_a_row_on_an_estimated_fee",),
        module="cherrypick.core.killcriteria",
        attr="_scored",
        replacement="scores_estimated_fees",
    ),
    Mutant(
        id="gex-recorder-rth-gate",
        breaks="the GEX recorder writes regime rows outside RTH",
        package="gex",
        tests=("tests/test_service.py::test_record_regimes_writes_nothing_outside_rth",),
        module="cherrypick.gex.regime",
        attr="in_rth",
        replacement="always_true",
    ),
    Mutant(
        id="gex-leftover-cut",
        breaks="the GEX provider sums strikes the window re-centred away from",
        package="gex",
        tests=("tests/test_service.py::test_a_leftover_strike_is_not_summed_into_the_profile",),
        module="cherrypick.gex.provider",
        attr="LEFTOVER_ROW_SECONDS",
        replacement="never_a_leftover",
    ),
    Mutant(
        id="regime-join-rth",
        breaks="core.regime joins an off-hours GEX row as the regime",
        package="core",
        tests=("tests/test_regime.py::test_an_off_hours_gex_row_is_never_the_regime",),
        module="cherrypick.core.clock",
        attr="in_rth",
        replacement="always_true",
    ),
    Mutant(
        id="overview-levels-rth",
        breaks="the overview's pre-open levels read an off-hours GEX row",
        package="overview",
        tests=(
            "tests/test_facts.py::test_gex_levels_skip_off_hours_rows_for_the_prior_sessions_last_rth_reading",
        ),
        module="cherrypick.core.clock",
        attr="in_rth",
        replacement="always_true",
    ),
    Mutant(
        id="producer-window-events",
        breaks="the producer subscribes every event on a window whose symbol declared fewer",
        package="core",
        tests=("tests/test_streamer_expirations.py::test_a_declared_event_set_is_all_a_window_subscribes",),
        module="cherrypick.core.streamer",
        attr="ChainStreamer._window_events",
        replacement="all_window_events",
    ),
    Mutant(
        id="producer-nearest-window",
        breaks="the producer builds a nearest window every declarer of the symbol declined",
        package="core",
        tests=(
            "tests/test_streamer_expirations.py::"
            "test_a_declined_nearest_window_is_not_subscribed_but_requested_dates_are",
        ),
        module="cherrypick.core.streamer",
        attr="ChainStreamer._nearest_window",
        replacement="always_true",
    ),
    Mutant(
        id="supervisor-stderr-capture",
        breaks="the supervisor discards its children's stderr again",
        package="orchestrator",
        tests=(
            "tests/test_supervisor_stderr.py::test_a_childs_stderr_goes_to_its_own_file_with_a_launch_header",
        ),
        module="cherrypick.orchestrator.supervisor",
        attr="Supervisor._open_stderr",
        replacement="devnull_stderr",
    ),
    Mutant(
        id="supervisor-restart-request",
        breaks="a requested restart is counted as a crash",
        package="orchestrator",
        tests=("tests/test_supervisor_stderr.py::test_a_requested_restart_is_not_a_failure",),
        module="cherrypick.orchestrator.supervisor",
        attr="consume_restart_request",
        replacement="nothing",
    ),
    Mutant(
        id="pipeline-reads-order",
        breaks="a pipeline step is declared to read one that runs after it",
        package="orchestrator",
        tests=(
            "tests/test_pipeline.py::test_every_declared_read_is_of_an_earlier_step_of_the_same_pipeline",
        ),
        module="cherrypick.orchestrator.jobspec",
        attr="STEP_READS",
        replacement="reader_before_its_writer",
    ),
    Mutant(
        id="exit-codes-opt-in",
        breaks="every job's exit code is read as core.exitcodes means it, opted in or not",
        package="orchestrator",
        tests=(
            "tests/test_supervisor.py::test_a_job_that_has_not_opted_in_is_retried_whatever_its_code",
            "tests/test_pipeline.py::test_a_step_that_has_not_opted_in_fails_as_any_other_whatever_its_code",
        ),
        module="cherrypick.orchestrator.jobspec",
        attr="read_exit",
        replacement="exit_code_read_from_every_job",
    ),
    Mutant(
        id="exit-wait-has-an-end",
        breaks="a job whose source is down is tried again for ever, past its window and into the next day",
        package="orchestrator",
        tests=(
            "tests/test_supervisor.py::test_a_wait_never_reaches_into_the_next_day",
            "tests/test_supervisor.py::test_a_job_with_no_window_is_not_waited_for",
        ),
        module="cherrypick.orchestrator.jobspec",
        attr="may_try_again",
        replacement="always_true",
    ),
    Mutant(
        id="supervisor-overlap-guard",
        breaks="the supervisor launches a job whose previous run is still alive",
        package="orchestrator",
        tests=("tests/test_supervisor.py::test_overlap_guard_never_double_fires",),
        module="cherrypick.orchestrator.supervisor",
        attr="Supervisor._job_running",
        replacement="always_false",
    ),
    Mutant(
        id="supervisor-wait-before-relaunch",
        breaks="a restart relaunches before the old process is gone",
        package="orchestrator",
        tests=("tests/test_holds_and_restarts.py::test_a_child_that_will_not_die_is_not_replaced",),
        module="cherrypick.orchestrator.supervisor",
        attr="Supervisor._stop_child",
        replacement="gone_at_once",
    ),
    Mutant(
        id="watchdog-duplicate-processes",
        breaks="the watchdog no longer sees two copies of a job",
        package="orchestrator",
        tests=("tests/test_duplicate_processes.py::test_two_copies_of_a_job_are_found",),
        module="cherrypick.orchestrator.watchdog",
        attr="_duplicate_groups",
        replacement="no_groups",
    ),
    Mutant(
        id="looplock-live-holder",
        breaks="a loop lock is taken from a holder that is still running",
        package="earnings",
        tests=("tests/test_paper_loop.py::test_a_live_holder_is_never_stolen_however_old_its_lock",),
        module="cherrypick.core.looplock",
        attr="pid_alive",
        replacement="always_false",
    ),
    Mutant(
        id="flies-fill-telemetry-guard",
        breaks="a fill-telemetry failure aborts a live fill confirmation",
        package="flies",
        tests=("tests/test_fill_facts.py::test_a_telemetry_failure_never_stops_a_fill_being_confirmed",),
        module="cherrypick.flies.live_loop",
        attr="_telemetry",
        replacement="unguarded",
    ),
    Mutant(
        id="rangefeatures-lookahead",
        breaks="a range feature reads the session after its own (research/range-features.md)",
        package="core",
        tests=("tests/test_rangefeatures.py::test_features_are_truncation_invariant",),
        module="cherrypick.core.rangefeatures",
        attr="feature_series",
        replacement="features_read_ahead",
    ),
    Mutant(
        id="contango-no-fill-after-window",
        breaks="contango switches an arm after its decision window closed",
        package="contango",
        tests=(
            "tests/test_paper_loop.py::test_after_the_window_an_undecided_arm_is_missed_and_never_trades",
        ),
        module="cherrypick.contango.paper_loop",
        attr="record_misses",
        replacement="decide_after_window",
    ),
    Mutant(
        id="weeklyput-no-fill-after-window",
        breaks="weeklyput sells a cycle's put after its entry window closed",
        package="weeklyput",
        tests=("tests/test_paper_loop.py::test_nothing_fills_after_the_window",),
        module="cherrypick.weeklyput.paper_loop",
        attr="record_misses",
        replacement="enter_after_window",
    ),
    Mutant(
        id="automations-no-fill-after-window",
        breaks="the automations enter an arm after its entry window closed",
        package="automations",
        tests=("tests/test_paper_loop.py::test_nothing_fills_after_the_window",),
        module="cherrypick.automations.feed",
        attr="entry_window",
        replacement="automations_fill_after_window",
    ),
    Mutant(
        id="automations-trail-complete",
        breaks="the automations feed an arm a spot record that began late, a partial morning",
        package="automations",
        tests=("tests/test_paper_loop.py::test_a_trail_that_began_late_refuses_the_arms_that_read_it",),
        module="cherrypick.automations.feed",
        attr="trail_complete",
        replacement="always_true",
    ),
    Mutant(
        id="automations-arms-stack",
        breaks="the automations decide each arm blind to the arms that entered before it",
        package="automations",
        tests=("tests/test_paper_sequence.py::test_a_later_arm_sees_the_arm_that_entered_before_it",),
        module="cherrypick.automations.paper",
        attr="decide_all",
        replacement="decide_all_unstacked",
    ),
    Mutant(
        id="earnings-live-filter-rule",
        breaks="live earnings picks from every paper arm, not only the filtered condors",
        package="earnings",
        tests=(
            "tests/test_live_select.py::test_only_the_filtered_condors_opened_this_session_are_candidates",
        ),
        module="cherrypick.earnings.live_select",
        attr="is_candidate",
        replacement="session_only",
    ),
    Mutant(
        id="earnings-live-covariate-missing",
        breaks="live earnings enters a condor whose filter could not be scored",
        package="earnings",
        tests=("tests/test_live_select.py::test_a_missing_covariate_is_refused",),
        module="cherrypick.earnings.live_select",
        attr="rule_refusal",
        replacement="refuses_only_a_skip",
    ),
    Mutant(
        id="earnings-live-timing-assumed",
        breaks="live earnings enters on a report time the calendar did not state",
        package="earnings",
        tests=("tests/test_live_select.py::test_a_report_time_not_stated_is_refused",),
        module="cherrypick.earnings.live_select",
        attr="timing_refusal",
        replacement="nothing",
    ),
    Mutant(
        id="earnings-live-caps",
        breaks="live earnings picks past its dollar, position and correlation limits",
        package="earnings",
        tests=("tests/test_live_select.py::test_each_cap_refuses_with_its_own_reason",),
        module="cherrypick.earnings.live_select",
        attr="cap_refusal",
        replacement="nothing",
    ),
    Mutant(
        id="earnings-live-one-contract",
        breaks="live earnings builds an order for more than one contract",
        package="earnings",
        tests=("tests/test_live_orders.py::test_any_quantity_but_one_is_refused",),
        module="cherrypick.earnings.live_orders",
        attr="check_quantity",
        replacement="nothing",
    ),
    Mutant(
        id="earnings-live-credit-floor",
        breaks="live earnings asks a credit under its floor",
        package="earnings",
        tests=("tests/test_live_orders.py::test_a_credit_under_the_floor_is_refused",),
        module="cherrypick.earnings.live_orders",
        attr="below_floor",
        replacement="always_false",
    ),
    Mutant(
        id="earnings-live-close-bound",
        breaks="live earnings walks a close past the most the structure can cost",
        package="earnings",
        tests=(
            "tests/test_live_orders.py::test_a_forced_close_starts_at_the_natural_price_and_stops_at_the_width",
        ),
        module="cherrypick.earnings.live_orders",
        attr="payoff_bound",
        replacement="no_payoff_bound",
    ),
    Mutant(
        id="earnings-live-leg-quote",
        breaks="live earnings prices an order on a missing or crossed leg quote",
        package="earnings",
        tests=("tests/test_live_orders.py::test_a_leg_without_a_two_sided_quote_is_refused",),
        module="cherrypick.earnings.live_orders",
        attr="quote_refusal",
        replacement="nothing",
    ),
    Mutant(
        id="earnings-live-condor-shape",
        breaks="live earnings builds an order from strikes that are not a condor",
        package="earnings",
        tests=("tests/test_live_orders.py::test_anything_but_one_condor_is_refused",),
        module="cherrypick.earnings.live_orders",
        attr="shape_problem",
        replacement="nothing",
    ),
    Mutant(
        id="earnings-live-limits-read",
        breaks="live earnings runs with a limit that is missing or does not read",
        package="earnings",
        tests=("tests/test_live_select.py::test_a_limit_that_does_not_read_raises",),
        module="cherrypick.earnings.live_select",
        attr="limits_problem",
        replacement="nothing",
    ),
    Mutant(
        id="earnings-live-one-selection",
        breaks="live earnings selects twice in one session",
        package="earnings",
        tests=("tests/test_live_db.py::test_the_first_selection_of_a_session_stands",),
        module="cherrypick.earnings.live_db",
        attr="latch_selection",
        replacement="latch_overwrites",
    ),
    Mutant(
        id="earnings-live-ledger-path",
        breaks="live earnings writes its ledger where the paper override points",
        package="earnings",
        tests=("tests/test_live_db.py::test_the_file_is_its_own_and_follows_no_paper_override",),
        module="cherrypick.earnings.live_db",
        attr="ledger_path",
        replacement="ledger_follows_paper",
    ),
    Mutant(
        id="earnings-live-stale-scan",
        breaks="live earnings selects on a day the paper scan did not run",
        package="earnings",
        tests=("tests/test_live_tick.py::test_no_paper_scan_today_enters_nothing",),
        module="cherrypick.earnings.live_tick",
        attr="read_paper",
        replacement="empty_paper_scan",
    ),
    Mutant(
        id="earnings-live-kill-criteria",
        breaks="live earnings enters past its kill criteria",
        package="earnings",
        tests=("tests/test_live_tick.py::test_a_kill_block_refuses_the_entry",),
        module="cherrypick.earnings.live_tick",
        attr="kill_verdict",
        replacement="kill_never_blocks",
    ),
    Mutant(
        id="earnings-arm-record",
        breaks="an earnings arm holds with a stale record or past disarm_at",
        package="earnings",
        tests=(
            "tests/test_live_gates.py::test_a_missing_disarm_time_reads_as_passed",
            "tests/test_live_tick.py::test_a_stale_or_finished_arm_is_removed_before_any_read",
        ),
        module="cherrypick.core.live",
        attr="should_disarm",
        replacement="nothing",
    ),
    Mutant(
        id="earnings-arm-persists-literal",
        breaks="an earnings arm stands across days with live.arm_persists anything but a literal true",
        package="earnings",
        tests=(
            "tests/test_live_gates.py::test_arm_persists_is_true_only_for_a_literal_true",
            "tests/test_live_loop.py::test_the_arm_stands_only_while_arm_persists_is_true",
        ),
        module="cherrypick.earnings.live_gates",
        attr="arm_persists",
        replacement="always_true",
    ),
    Mutant(
        id="earnings-standing-needs-stamp",
        breaks="an earnings arm stands across days without its stamp or with arm_persists off",
        package="earnings",
        tests=(
            "tests/test_live_tick.py::test_a_stale_or_finished_arm_is_removed_before_any_read",
            "tests/test_live_tick.py::test_a_standing_arm_ends_when_a_person_changes_what_it_was_given_for",
        ),
        module="cherrypick.earnings.live_gates",
        attr="standing_arm",
        replacement="always_true",
    ),
    Mutant(
        id="earnings-dry-run-stamp",
        breaks="a standing earnings arm given in dry-run holds once live.dry_run goes false",
        package="earnings",
        tests=(
            "tests/test_live_gates.py::test_an_arm_stands_only_when_stamped_and_the_key_is_on",
            "tests/test_live_tick.py::test_a_standing_arm_ends_when_a_person_changes_what_it_was_given_for",
        ),
        module="cherrypick.earnings.live_gates",
        attr="dry_run_went_live",
        replacement="always_false",
    ),
    Mutant(
        id="earnings-switch-off-ends-standing",
        breaks="a standing earnings arm survives the live switch or attestation going off",
        package="earnings",
        tests=(
            "tests/test_live_tick.py::test_a_standing_arm_ends_when_a_person_changes_what_it_was_given_for",
        ),
        module="cherrypick.earnings.live_gates",
        attr="switched_off",
        replacement="no_blockers",
    ),
    Mutant(
        id="earnings-standing-read-failure-keeps-arm",
        breaks="a bad limit or a suite config caught mid-write ends a standing earnings arm",
        package="earnings",
        tests=(
            "tests/test_live_tick.py::"
            "test_a_bad_limit_or_an_unreadable_suite_config_does_not_end_a_standing_arm",
        ),
        module="cherrypick.earnings.live_gates",
        attr="switched_off",
        replacement="every_blocker_a_switch",
    ),
    Mutant(
        id="earnings-live-arm-refuses-halted",
        breaks="live earnings arms under the halt flag",
        package="earnings",
        tests=("tests/test_live_loop.py::test_arm_refuses_while_halted",),
        module="cherrypick.core.live",
        attr="halt_refusal",
        replacement="nothing",
    ),
    Mutant(
        id="earnings-arm-needs-a-job",
        breaks="live earnings arms with no supervisor job to tick or disarm it",
        package="earnings",
        tests=("tests/test_live_loop.py::test_arm_refuses_when_no_supervisor_job_would_tick_the_loop",),
        module="cherrypick.earnings.live_loop",
        attr="suite_job_declared",
        replacement="always_true",
    ),
    Mutant(
        id="earnings-arm-config-gates",
        breaks="live earnings arms with its switch, attestation or module off",
        package="earnings",
        tests=("tests/test_live_loop.py::test_each_config_gate_refuses_the_arm",),
        module="cherrypick.earnings.live_gates",
        attr="unmet",
        replacement="no_blockers",
    ),
    Mutant(
        id="earnings-live-adapter-open",
        breaks="the live earnings broker adapter lets a live submission through",
        package="earnings",
        tests=("tests/test_live_tick.py::test_the_adapter_refuses_a_live_submission",),
        module="cherrypick.earnings.live_tick",
        attr="BrokerAdapter",
        replacement="open_adapter",
    ),
    Mutant(
        id="earnings-module-switch",
        breaks="live earnings reads a module switch that is not a literal true as on",
        package="earnings",
        tests=(
            "tests/test_live_loop.py::test_a_switch_written_as_text_leaves_the_module_gate_unmet",
            "tests/test_live_loop.py::test_each_config_gate_refuses_the_arm",
        ),
        module="cherrypick.earnings.live_loop",
        attr="module_on",
        replacement="always_true",
    ),
    Mutant(
        id="earnings-live-entry-cutoff",
        breaks="live earnings enters at or after its cutoff",
        package="earnings",
        tests=(
            "tests/test_live_tick.py::test_nothing_enters_at_the_cutoff_and_working_entries_are_due_a_cancel",
        ),
        module="cherrypick.earnings.live_tick",
        attr="past_cutoff",
        replacement="always_false",
    ),
    Mutant(
        id="earnings-entries-blocked",
        breaks="live earnings enters unarmed, halted, on a half day or with no limits",
        package="earnings",
        tests=("tests/test_live_tick.py::test_entries_stop_and_exits_do_not",),
        module="cherrypick.earnings.live_gates",
        attr="entry_blockers",
        replacement="no_blockers",
    ),
    Mutant(
        id="earnings-exits-run-unarmed",
        breaks="an unarmed earnings loop leaves an open live position unmanaged",
        package="earnings",
        tests=("tests/test_live_tick.py::test_entries_stop_and_exits_do_not",),
        module="cherrypick.earnings.live_tick",
        attr="holding",
        replacement="always_false",
    ),
    Mutant(
        id="earnings-tick-gates-unmet",
        breaks="the earnings tick reads the broker with the live switch off",
        package="earnings",
        tests=(
            "tests/test_live_tick.py::test_a_blocking_gate_reads_no_broker_and_calls_a_held_position_critical",
        ),
        module="cherrypick.earnings.live_gates",
        attr="blockers",
        replacement="no_blockers",
    ),
    Mutant(
        id="earnings-live-orphan-sweep",
        breaks="an earnings orphan sweep that cannot read the broker reads as clean",
        package="earnings",
        tests=("tests/test_live_tick.py::test_a_sweep_that_cannot_read_stops_every_order",),
        module="cherrypick.earnings.live_tick",
        attr="sweep_orphans",
        replacement="always_false",
    ),
    Mutant(
        id="earnings-live-no-adoption",
        breaks="live earnings takes another module's order for its own",
        package="earnings",
        tests=("tests/test_live_tick.py::test_another_modules_order_is_left_alone",),
        module="cherrypick.earnings.live_tick",
        attr="ours",
        replacement="always_true",
    ),
    Mutant(
        id="earnings-live-position-mismatch",
        breaks="live earnings trusts its ledger over the positions the broker holds",
        package="earnings",
        tests=(
            "tests/test_live_tick.py::test_a_position_the_broker_does_not_hold_stops_entries_and_its_close",
        ),
        module="cherrypick.earnings.live_tick",
        attr="position_problems",
        replacement="no_groups",
    ),
    Mutant(
        id="earnings-live-sends-nothing",
        breaks="the earnings tick submits an order instead of asking for the broker's dry run",
        package="earnings",
        tests=("tests/test_live_tick.py::test_an_armed_tick_selects_once_and_asks_for_a_dry_run",),
        module="cherrypick.earnings.live_tick",
        attr="dry_run_place",
        replacement="places_live",
    ),
    Mutant(
        id="earnings-designated-account",
        breaks="live earnings trades an old number of its own instead of the suite's designated account",
        package="earnings",
        tests=("tests/test_live_loop.py::test_the_live_account_is_the_suites_never_an_old_earnings_one",),
        module="cherrypick.earnings.credentials",
        attr="live_account",
        replacement="old_earnings_account",
    ),
    Mutant(
        id="earnings-shared-account-guard",
        breaks="an old earnings number unguards the shared account, or moves the account alerts",
        package="orchestrator",
        tests=(
            "tests/test_account_guard.py::"
            "test_the_shared_account_refuses_on_the_earnings_book_whatever_its_old_number",
            "tests/test_account_guard.py::"
            "test_every_reader_names_the_shared_account_for_earnings_never_its_old_one",
            "tests/test_jobspec.py::test_an_earnings_live_block_does_not_move_the_account_alerts",
        ),
        module="cherrypick.orchestrator.config",
        attr="SHARED_ACCOUNT_MODULES",
        replacement="no_modules",
    ),
    Mutant(
        id="live-job-manages-unarmed",
        breaks="the job of a loop that manages what it holds stops, unwatched, when its arm ends",
        package="orchestrator",
        tests=(
            "tests/test_jobspec.py::"
            "test_the_shipped_earnings_live_job_manages_unarmed_from_the_open_to_the_cutoff",
            "tests/test_watchdog_live_supervisor.py::"
            "test_a_silent_earnings_job_is_critical_while_a_condor_is_held",
        ),
        module="cherrypick.orchestrator.jobspec",
        attr="MANAGES_WHILE_DISARMED",
        replacement="no_modules",
    ),
    Mutant(
        id="ladder-sell-only-at-target",
        breaks="ladder sells a lot below its target",
        package="ladder",
        tests=("tests/test_paper_loop.py::test_a_lot_sells_at_its_target_and_frees_its_slot",),
        module="cherrypick.ladder.rules",
        attr="target",
        replacement="target_is_a_cent",
    ),
    Mutant(
        id="ladder-buy-only-at-level",
        breaks="ladder buys a lot above its level",
        package="ladder",
        tests=("tests/test_paper_loop.py::test_nothing_buys_above_the_level",),
        module="cherrypick.ladder.rules",
        attr="buy_level",
        replacement="buy_level_above",
    ),
    Mutant(
        id="ladder-live-arm-takes-no-fund-levels",
        breaks="paper applies a fund's own level on the arm live trades by",
        package="ladder",
        tests=(
            "tests/test_paper_loop.py::test_an_arm_a_live_block_names_takes_no_levels",
            "tests/test_paper_loop.py::test_symbols_of_another_shape_skip_that_arm_alone",
        ),
        module="cherrypick.ladder.paper_loop",
        attr="live_arm_names",
        replacement="no_blockers",
    ),
    Mutant(
        id="ladder-arm-symbols-never-reach-live",
        breaks="the funds a paper arm lists reach the rule live and its twin trade by",
        package="ladder",
        tests=(
            "tests/test_paper_loop.py::test_the_funds_on_lives_arm_never_reach_live_or_its_twin",
            "tests/test_orders.py::test_lives_rule_is_the_same_whatever_funds_its_arm_lists",
        ),
        module="cherrypick.ladder.paper_loop",
        attr="live_rule",
        replacement="identity",
    ),
    Mutant(
        id="ladder-no-buy-on-stale-quote",
        breaks="the ladder places a new live buy on a quote older than the overnight bound",
        package="ladder",
        tests=("tests/test_live_tick.py::test_a_stale_quote_places_no_buy_and_journals_why",),
        module="cherrypick.ladder.live_tick",
        attr="plan_inputs",
        replacement="plan_inputs_without_stale",
    ),
    Mutant(
        id="ladder-part-fill-cancel",
        breaks="a part-filled ladder buy rests on with its shares unsold",
        package="ladder",
        tests=(
            "tests/test_live_tick.py::test_the_rest_is_cancelled_after_the_wait_and_the_smaller_lot_gets_its_sell",
            "tests/test_live_paper_pair.py::test_a_part_filled_buy_loses_its_rest_and_its_shares_get_a_sell",
        ),
        module="cherrypick.ladder.live_tick",
        attr="part_fills_due",
        replacement="no_blockers",
    ),
    Mutant(
        id="ladder-part-fill-holds-level",
        breaks="the ladder buys a level again while a part-filled buy still works there",
        package="ladder",
        tests=("tests/test_orders.py::test_a_part_filled_buys_level_is_not_bought_again",),
        module="cherrypick.ladder.orders",
        attr="held_levels",
        replacement="no_blockers",
    ),
    Mutant(
        id="flies-intraday-pack-lookahead",
        breaks="the intraday agent's fact pack reads readings recorded after its own instant",
        package="flies",
        tests=(
            "tests/test_intraday_pack.py::test_the_pack_is_identical_with_everything_after_its_instant_deleted",
        ),
        module="cherrypick.flies.intraday_pack",
        attr="_at_or_before",
        replacement="ignore_as_of",
    ),
    Mutant(
        id="flies-intraday-live-mode-cap",
        breaks="the agent's live mode exceeds what config's live_mode_max allows",
        package="flies",
        tests=("tests/test_intraday_advice.py::test_the_live_mode_is_the_days_choice_capped_by_config",),
        module="cherrypick.flies.intraday_advice",
        attr="_capped",
        replacement="uncapped",
    ),
    Mutant(
        id="flies-intraday-agent-falls-back",
        breaks="the intraday-agent arm runs ungated when the agent has no fresh decision",
        package="flies",
        tests=(
            "tests/test_intraday_arms.py::test_the_agent_arms_gate_follows_a_fresh_decision_and_falls_back_to_the_rule",
        ),
        module="cherrypick.flies.paper_loop",
        attr="tick_config",
        replacement="agent_fails_open",
    ),
    Mutant(
        id="flies-agent-eval-t-bound",
        breaks="the agent qualifies on a paired mean with no allowance for its noise",
        package="flies",
        tests=("tests/test_intraday_eval.py::test_a_noisy_positive_mean_does_not_pass_the_one_sided_bound",),
        module="cherrypick.flies.intraday_eval",
        attr="t95",
        replacement="no_t",
    ),
    Mutant(
        id="flies-agent-eval-unscored-locks",
        breaks="a live agent mode unlocks on a criterion the suite cannot score yet",
        package="flies",
        tests=(
            "tests/test_intraday_eval.py::test_nothing_past_shadow_unlocks_while_a_criterion_cannot_be_scored",
        ),
        module="cherrypick.flies.intraday_eval",
        attr="_criterion",
        replacement="unscored_passes",
    ),
    Mutant(
        id="flies-live-agent-shadow-only-records",
        breaks="the live agent acts on its decision on a shadow day",
        package="flies",
        tests=(
            "tests/test_intraday_live.py::test_shadow_reads_the_decision_and_never_changes_a_param",
            "tests/test_live_scaffold.py::test_the_live_shadow_enters_as_always_and_stamps_what_the_agents_gate_would_have_done",
        ),
        module="cherrypick.flies.intraday_advice",
        attr="live_tick",
        replacement="shadow_acts",
    ),
    Mutant(
        id="flies-live-agent-mode-offered",
        breaks="/live-flies-start can choose an agent mode the evidence does not offer",
        package="flies",
        tests=(
            "tests/test_intraday_live.py::test_a_mode_the_evidence_does_not_offer_is_refused_and_nothing_is_written",
        ),
        module="cherrypick.flies.intraday_eval",
        attr="offered_live_modes",
        replacement="every_mode_offered",
    ),
    Mutant(
        id="flies-live-closes-unbuilt",
        breaks="a live agent mode with no live implementation (closes) is offered or put in force",
        package="flies",
        tests=(
            "tests/test_intraday_live.py::test_offered_modes_are_the_evidence_narrowed_by_config_and_by_what_live_can_do",
            "tests/test_intraday_live.py::test_config_caps_the_days_choice_and_an_unbuilt_mode_runs_as_gates",
        ),
        module="cherrypick.flies.intraday_advice",
        attr="built_mode",
        replacement="identity",
    ),
    Mutant(
        id="flies-replay-decision-lookahead",
        breaks="the agent replay lets an entry follow a decision made after it",
        package="flies",
        tests=(
            "tests/test_intraday_replay.py::test_a_decision_counts_only_after_it_was_made_and_while_it_is_fresh",
        ),
        module="cherrypick.flies.intraday_replay",
        attr="gate_at",
        replacement="gate_sees_ahead",
    ),
    Mutant(
        id="flies-replay-keeps-forward",
        breaks="a replayed session overwrites a forward one in the agent's qualification",
        package="flies",
        tests=("tests/test_intraday_replay.py::test_the_replay_never_overwrites_a_forward_session",),
        module="cherrypick.flies.intraday_eval",
        attr="merge_replay",
        replacement="replay_overwrites",
    ),
    Mutant(
        id="flies-pack-completeness",
        breaks="a pack missing recorded blocks is reported as complete",
        package="flies",
        tests=(
            "tests/test_intraday_pack.py::test_completeness_judges_recorded_fields_not_facts_about_the_session",
        ),
        module="cherrypick.flies.intraday_pack",
        attr="completeness",
        replacement="always_filled",
    ),
    Mutant(
        id="manage-cash-buying-power",
        breaks="a cash account or IRA is judged by the margin VIX table, not its own caps",
        package="manage",
        tests=("tests/test_portfolio.py::test_a_cash_account_is_held_to_its_parts_not_the_vix_table",),
        module="cherrypick.manage.portfolio",
        attr="_cash_on",
        replacement="always_false",
    ),
    Mutant(
        id="jobspec-standing-arm-ladder-only",
        breaks="a persists stamp makes any module's arm record stand across days, or an unstamped one stand",
        package="orchestrator",
        tests=(
            "tests/test_jobspec.py::test_a_persists_stamp_on_another_modules_record_is_ignored",
            "tests/test_watchdog_live_supervisor.py::test_a_previous_days_arm_record_is_removed_even_mid_morning",
            "tests/test_watchdog_live_supervisor.py::test_a_standing_arm_stamp_on_another_module_is_not_honoured",
        ),
        module="cherrypick.orchestrator.jobspec",
        attr="record_stands",
        replacement="always_true",
    ),
    Mutant(
        id="watchdog-standing-arm-module-off",
        breaks="a standing ladder arm outlives modules.ladder.enabled going false (no ladder tick sees it)",
        package="orchestrator",
        tests=(
            "tests/test_watchdog_live_supervisor.py::test_a_standing_ladder_arm_is_removed_when_ladder_is_disabled",
        ),
        module="cherrypick.orchestrator.watchdog",
        attr="_standing_arms_of_disabled_modules",
        replacement="nothing",
    ),
    Mutant(
        id="watchdog-standing-arm-login",
        breaks="a further ladder account's standing arm is removed each night as a stale per-day one",
        package="orchestrator",
        tests=(
            "tests/test_watchdog_live_supervisor.py::"
            "test_a_login_s_standing_arm_past_the_window_is_neither_removed_nor_halted",
        ),
        module="cherrypick.orchestrator.watchdog",
        attr="_arm_stands",
        replacement="main_arm_only",
    ),
    Mutant(
        id="watchdog-standing-arm-login-off",
        breaks="an account switched off while flat keeps its standing arm, live again without a fresh YES",
        package="orchestrator",
        tests=(
            "tests/test_watchdog_live_supervisor.py::"
            "test_a_flat_login_with_no_live_job_loses_its_standing_arm",
        ),
        module="cherrypick.orchestrator.watchdog",
        attr="_login_has_no_live_job",
        replacement="always_false",
    ),
    Mutant(
        id="watchdog-standing-arm-login-kept",
        breaks="an account that is on, holds, is mid-tick or has an unreadable config loses its arm",
        package="orchestrator",
        tests=(
            "tests/test_watchdog_live_supervisor.py::"
            "test_a_login_that_still_has_a_live_job_keeps_its_standing_arm",
        ),
        module="cherrypick.orchestrator.watchdog",
        attr="_login_has_no_live_job",
        replacement="always_true",
    ),
    Mutant(
        id="watchdog-standing-stuck-tick-halts",
        breaks="a standing ladder arm's tick stuck past the cutoff never trips the halt",
        package="orchestrator",
        tests=(
            "tests/test_watchdog_live_supervisor.py::"
            "test_a_standing_ladder_arm_with_a_tick_still_running_past_the_window_still_halts",
        ),
        module="cherrypick.orchestrator.watchdog",
        attr="_running_minutes",
        replacement="always_false",
    ),
    Mutant(
        id="jobspec-weekdays",
        breaks="a job's weekdays gate is never read, so the Sunday manage run fires every day",
        package="orchestrator",
        tests=("tests/test_jobspec.py::test_manage_runs_once_more_on_sunday_evening_after_the_futures_open",),
        module="cherrypick.orchestrator.jobspec",
        attr="_gates_pass",
        replacement="gates_ignore_weekdays",
    ),
    Mutant(
        id="manage-dispersion-apart",
        breaks="the dispersion line moves every name together by beta, so a hedge across names never loses",
        package="manage",
        tests=(
            "tests/test_portfolio.py::test_dispersion_reads_the_loss_a_cross_name_hedge_hides_from_the_stress_line",
        ),
        module="cherrypick.manage.portfolio",
        attr="dispersion",
        replacement="dispersion_moves_together",
    ),
    Mutant(
        id="marketprofile-value-area",
        breaks="the Market Profile value area grows one row at a time, not by the CBOT two-row expansion",
        package="core",
        tests=("tests/test_marketprofile.py::test_hand_worked_profile",),
        module="cherrypick.core.marketprofile",
        attr="value_area",
        replacement="one_row_value_area",
    ),
    Mutant(
        id="watchdog-profile-bars-short",
        breaks="the watchdog lets a symbol missing most of a session's profile bars pass as complete",
        package="orchestrator",
        tests=("tests/test_watchdog_profile_bars.py::test_a_short_or_missing_symbol_warns_once_per_symbol",),
        module="cherrypick.orchestrator.watchdog",
        attr="_PROFILE_BARS_SLACK_MIN",
        replacement="never_a_leftover",
    ),
    Mutant(
        id="signals-lookahead",
        breaks="a signal's state at a bar reads the next bar",
        package="core",
        tests=("tests/test_signals.py::test_no_firing_reads_a_later_bar",),
        module="cherrypick.core.signals",
        attr="_kind_series",
        replacement="signals_read_ahead",
    ),
    Mutant(
        id="signals-filter-forming",
        breaks="a filter on its own interval reads its bar still forming, not the last completed",
        package="core",
        tests=(
            "tests/test_signals.py::test_a_filter_on_its_own_interval_reads_only_its_last_completed_bar",
            "tests/test_signals.py::test_no_firing_reads_a_later_bar",
        ),
        module="cherrypick.core.signals",
        attr="_last_completed",
        replacement="signals_filter_forming",
    ),
    Mutant(
        id="library-declare-ungated",
        breaks="a signal entry is declared before it beats a random entry time",
        package="backtest",
        tests=(
            "tests/test_library.py::test_a_signal_entry_is_declared_only_once_it_beats_a_random_entry_time",
        ),
        module="cherrypick.backtest.library",
        attr="placebo.is_signal",
        replacement="always_false",
    ),
    Mutant(
        id="library-plan-unread",
        breaks="a result whose sealed plan cannot be read is declared as a fixed-time entry",
        package="backtest",
        tests=("tests/test_library.py::test_a_result_whose_plan_cannot_be_read_is_never_declared",),
        module="cherrypick.backtest.library",
        attr="plan_read",
        replacement="plan_reads_fixed_time",
    ),
    Mutant(
        id="library-reasons-other-trades",
        breaks="a result takes its reasons from a replay that gave other trades than its own",
        package="backtest",
        tests=("tests/test_library.py::test_reasons_from_a_replay_that_differs_are_refused[other-trades]",),
        module="cherrypick.backtest.library",
        attr="same_trades",
        replacement="always_true",
    ),
    Mutant(
        id="library-rescreen-readable",
        breaks="a candidate whose first result somebody could read is screened again on another window",
        package="backtest",
        tests=("tests/test_library.py::test_a_candidate_with_a_readable_point_is_never_rescreened",),
        module="cherrypick.backtest.library",
        attr="readable",
        replacement="always_false",
    ),
    Mutant(
        id="signals-confirm-ignored",
        breaks="a signal fires on the first bar of a run whatever its confirmation",
        package="core",
        tests=("tests/test_signals.py::test_confirmation_needs_the_state_to_hold_for_that_many_bars",),
        module="cherrypick.core.signals",
        attr="_candidates",
        replacement="signals_confirm_once",
    ),
    Mutant(
        id="chainmeasures-mixed-iv",
        breaks="a chain row with no IV of its own is filled from its mid, mixing two sources",
        package="core",
        tests=(
            "tests/test_chainmeasures.py::test_a_row_missing_the_chosen_source_is_skipped_never_filled_from_the_other",
        ),
        module="cherrypick.core.chainmeasures",
        attr="_row_iv",
        replacement="iv_falls_back_to_mid",
    ),
    Mutant(
        id="entrychecks-missing-passes",
        breaks="an entry check whose data is absent is run as if it were there",
        package="core",
        tests=("tests/test_entrychecks.py::test_missing_data_fails_by_name_and_never_passes",),
        module="cherrypick.core.entrychecks",
        attr="_missing",
        replacement="nothing_missing",
    ),
    Mutant(
        id="entrychecks-due-after-window",
        breaks="an entry stays due after its time to enter has passed",
        package="core",
        tests=(
            "tests/test_entrychecks.py::test_a_fixed_time_is_due_for_its_minutes_then_missed",
            "tests/test_entrychecks.py::test_a_signal_is_due_from_its_firing_inside_the_window",
        ),
        module="cherrypick.core.entrychecks",
        attr="_until",
        replacement="due_forever",
    ),
    Mutant(
        id="automations-gate-through-core-passes",
        breaks="an automations gate run through core passes whatever its own function says",
        package="automations",
        tests=("tests/test_core_checks.py::test_every_market_gate_through_core_equals_its_own_function",),
        module="cherrypick.automations.gates",
        attr="run",
        replacement="gate_always_passes",
    ),
    Mutant(
        id="signalstudy-control-reads-ahead",
        breaks="a signal study's control drops every session that fires later that day",
        package="backtest",
        tests=(
            "tests/test_signalstudy.py::test_the_control_matches_each_firing_minute_from_sessions_that_had_not_fired_by_then",
        ),
        module="cherrypick.backtest.signalstudy",
        attr="control_entries",
        replacement="control_reads_ahead",
    ),
    Mutant(
        id="signalstudy-em-reads-entry-close",
        breaks="a signal study's intraday expected move reads the vol index's close of its own session",
        package="backtest",
        tests=(
            "tests/test_signalstudy.py::test_an_intraday_entry_reads_the_vol_close_before_its_session_a_close_entry_its_own",
        ),
        module="cherrypick.backtest.signalstudy",
        attr="_vol_at",
        replacement="em_reads_entry_close",
    ),
    # MEIC's live loop and its manual door: the guards between an armed account and a new order, and
    # the one that keeps a close getting through.
    Mutant(
        id="meic-vix-bands-default",
        breaks="core's MEIC VIX bands move off MEIC's shipped config, so live strikes step elsewhere",
        package="meic",
        tests=(
            "tests/test_paper_engine.py::test_the_delta_target_steps_at_each_band_top",
            "tests/test_paper_engine.py::test_the_example_configs_band_tops_are_cores",
        ),
        module="cherrypick.core.volindex",
        attr="MEIC_BANDS",
        replacement="meic_bands_moved",
    ),
    Mutant(
        id="meic-live-master-switch",
        breaks="tt reads live trading as enabled whatever enable_live_trading says",
        package="meic",
        tests=(
            "tests/test_tt.py::test_live_trading_enabled_reads_config",
            "tests/test_tt.py::test_live_trading_is_never_armed_from_the_environment",
            "tests/test_live_tick_guards.py::test_the_master_switch_off_in_config_keeps_every_order_door_shut",
        ),
        module="cherrypick.meic.tt",
        attr="_live_trading_enabled",
        replacement="always_true",
    ),
    Mutant(
        id="meic-live-readiness",
        breaks="the live loop acts with an account gate unmet",
        package="meic",
        tests=(
            "tests/test_live_scaffold.py::test_readiness_names_each_unmet_gate",
            "tests/test_live_scaffold.py::test_readiness_blocks_live_before_run_once_would_even_be_reached",
        ),
        module="cherrypick.meic.live_loop",
        attr="readiness",
        replacement="no_blockers",
    ),
    Mutant(
        id="meic-live-arm-record",
        breaks="a live tick reaches the broker with no arm record for today",
        package="meic",
        tests=("tests/test_live_arming.py::test_a_live_tick_without_an_arm_never_reaches_the_broker",),
        module="cherrypick.meic.live_loop",
        attr="should_disarm",
        replacement="nothing",
    ),
    Mutant(
        id="core-live-arm-refuses-halted",
        breaks="an arm is written while the halt flag is up, so arming undoes a halt nobody cleared",
        package="core",
        tests=(
            "tests/test_live.py::test_arm_refuses_while_the_halt_flag_is_up_and_leaves_the_flag",
            "tests/test_live.py::test_a_refused_arm_leaves_a_standing_record_as_it_was",
        ),
        module="cherrypick.core.live",
        attr="halt_refusal",
        replacement="nothing",
    ),
    Mutant(
        id="meic-live-arm-refuses-halted",
        breaks="MEIC arms under the halt flag whenever its own verdict is clear",
        package="meic",
        tests=(
            "tests/test_meic_live_arm_cli.py::test_the_shared_refusal_holds_with_the_verdict_patched_clear",
        ),
        module="cherrypick.core.live",
        attr="halt_refusal",
        replacement="nothing",
    ),
    Mutant(
        id="ladder-live-arm-refuses-halted",
        breaks="the ladder arms, per day or standing, under the halt flag",
        package="ladder",
        tests=(
            "tests/test_live_loop.py::test_arm_refuses_while_halted_per_day_and_standing",
            "tests/test_live_loop.py::test_a_halt_raised_later_leaves_a_standing_arm_standing",
        ),
        module="cherrypick.core.live",
        attr="halt_refusal",
        replacement="nothing",
    ),
    Mutant(
        id="meic-live-entry-blockers",
        breaks="the tick applies no entry blocker, so neither the halt flag nor the breaker stops a new IC",
        package="meic",
        tests=(
            "tests/test_live_scaffold.py::test_the_halt_and_the_breaker_are_entry_blockers",
            "tests/test_live_tick_guards.py::test_a_tick_with_the_halt_flag_present_opens_nothing",
        ),
        module="cherrypick.meic.live_loop",
        attr="entry_blockers",
        replacement="no_blockers",
    ),
    Mutant(
        id="meic-live-halt-mid-tick",
        breaks="a halt raised while a tick runs is not seen, so that tick can still send its entry",
        package="meic",
        tests=(
            "tests/test_live_tick_guards.py::test_a_halt_raised_during_the_tick_stops_its_entry",
            "tests/test_live_tick_guards.py::test_a_tick_with_the_halt_flag_present_opens_nothing",
        ),
        module="cherrypick.meic.live_loop",
        attr="halt_raised",
        replacement="always_false",
    ),
    Mutant(
        id="meic-live-daily-loss-breaker",
        breaks="the daily-loss breaker never trips, even on an unreadable ledger",
        package="meic",
        tests=(
            "tests/test_live_scaffold.py::test_daily_loss_breaker",
            "tests/test_live_scaffold.py::test_the_daily_loss_breaker_fails_closed_on_an_unreadable_ledger",
            "tests/test_live_tick_guards.py::test_a_tick_past_the_daily_loss_breaker_opens_nothing",
        ),
        module="cherrypick.meic.live_loop",
        attr="daily_loss_tripped",
        replacement="always_false",
    ),
    Mutant(
        id="meic-live-kill-criteria",
        breaks="live enters with no written kill criteria, or past a latched kill",
        package="meic",
        tests=(
            "tests/test_live_scaffold.py::test_an_arm_without_written_kill_criteria_opens_nothing",
            "tests/test_live_scaffold.py::test_a_latched_kill_blocks_entries_until_cleared",
        ),
        module="cherrypick.meic.live_loop",
        attr="kill_verdict",
        replacement="kill_never_blocks",
    ),
    Mutant(
        id="meic-live-orphan-sweep",
        breaks="live enters beside a working order its ledger never recorded, or a sweep that could not look",
        package="meic",
        tests=(
            "tests/test_live_arming.py::test_an_unknown_working_order_blocks_entries_but_not_management",
            "tests/test_live_arming.py::test_a_sweep_that_cannot_look_blocks_entries",
        ),
        module="cherrypick.meic.live_loop",
        attr="_sweep_orphans",
        replacement="no_orphans",
    ),
    Mutant(
        id="meic-stop-skip-capped",
        breaks="a blown-out quote holds a stop tick after tick, so a market that stays wide never stops",
        package="meic",
        tests=("tests/test_stop_quote_blowout.py::test_a_stop_is_never_skipped_two_ticks_running",),
        module="cherrypick.meic.paper",
        attr="_blowout_reference",
        replacement="blowout_reference_uncapped",
    ),
    Mutant(
        id="meic-stop-skip-needs-fresh-reference",
        breaks="a stop is held against a quote reference from long ago",
        package="meic",
        tests=("tests/test_stop_quote_blowout.py::test_a_stale_or_missing_reference_checks_as_today",),
        module="cherrypick.meic.paper",
        attr="_blowout_reference",
        replacement="blowout_reference_never_stale",
    ),
    Mutant(
        id="meic-live-entries-per-day",
        breaks="live opens a second IC on a day capped at one",
        package="meic",
        tests=("tests/test_live_arming.py::test_the_cap_stops_a_second_entry_the_same_day",),
        module="cherrypick.meic.live_loop",
        attr="max_structures_per_day",
        replacement="nothing",
    ),
    Mutant(
        id="meic-live-dry-run-default",
        breaks="a live entry is sent when live.dry_run is missing or anything but a literal false",
        package="meic",
        tests=(
            "tests/test_live_dry_run.py::test_anything_but_a_literal_false_is_a_dry_run",
            "tests/test_live_dry_run.py::test_a_config_without_the_key_is_a_dry_run",
        ),
        module="cherrypick.meic.live_loop",
        attr="live_dry_run",
        replacement="always_false",
    ),
    Mutant(
        id="meic-manual-open-door",
        breaks="a hand-placed live open gets through while halted, unarmed or killed",
        package="meic",
        tests=(
            "tests/test_tt_manual_open_gate.py::test_a_halt_refuses_an_open_and_lets_a_close_through",
            "tests/test_tt_manual_open_gate.py::test_an_unarmed_day_refuses_an_open",
            "tests/test_tt_manual_open_gate.py::test_a_blocked_kill_verdict_refuses_an_open",
        ),
        module="cherrypick.meic.tt",
        attr="_manual_open_refusal",
        replacement="nothing",
    ),
    Mutant(
        id="meic-manual-close-gets-through",
        breaks="the manual door refuses a close like an open while halted",
        package="meic",
        tests=("tests/test_tt_manual_open_gate.py::test_a_halt_refuses_an_open_and_lets_a_close_through",),
        module="cherrypick.meic.tt",
        attr="_opens_position",
        replacement="always_true",
    ),
    Mutant(
        id="meic-deploy-limit-override-dry-run-only",
        breaks="execute_trade --live takes the smoke's --deploy_limit_pct and can loosen the configured cap",
        package="meic",
        tests=(
            "tests/test_tt_deploy_limit_override.py::test_live_with_the_override_refuses_before_any_broker_call",
        ),
        module="cherrypick.meic.tt",
        attr="_deploy_limit_refusal",
        replacement="nothing",
    ),
    # MEIC's remaining live guards (#1519): the account an order acts on, the quarter end, the manual
    # door's size cap, the one-contract limit and the account's own restrictions.
    Mutant(
        id="meic-designated-account",
        breaks="an order command acts on the login's first account, or on another than the designated one",
        package="meic",
        tests=(
            "tests/test_tt_designated_account.py::test_an_explicit_account_number_must_be_the_designated_one",
            "tests/test_tt_designated_account.py::"
            "test_a_mutating_command_refuses_without_a_designated_account[close_position]",
            "tests/test_tt_designated_account.py::"
            "test_a_mutating_command_refuses_without_a_designated_account[execute_trade dry run]",
            "tests/test_tt_designated_account.py::"
            "test_a_mutating_command_refuses_without_a_designated_account[execute_trade live]",
        ),
        module="cherrypick.meic.tt",
        attr="_trading_account",
        replacement="trading_account_first_listed",
    ),
    Mutant(
        id="meic-quarter-end",
        breaks="a live open goes out on the last trading day of a quarter, at the manual door or in the loop",
        package="meic",
        tests=(
            "tests/test_tt.py::test_cmd_execute_trade_refuses_a_live_open_on_a_quarter_end_session",
            "tests/test_live_scaffold.py::test_live_takes_no_entry_on_a_quarter_end_session",
        ),
        module="cherrypick.core.calendar",
        attr="is_quarterly_expiry",
        replacement="always_false",
    ),
    Mutant(
        id="meic-manual-size-cap",
        breaks="the manual door lets an order through wider than the loop would size to",
        package="meic",
        tests=(
            "tests/test_tt_manual_open_gate.py::test_a_reduced_verdict_refuses_an_order_wider_than_the_loop_would_enter",
            "tests/test_tt_manual_open_gate.py::test_a_hand_written_limit_caps_a_normal_verdict_at_one",
        ),
        module="cherrypick.meic.tt",
        attr="_manual_open_refusal",
        replacement="door_ignores_size",
    ),
    Mutant(
        id="meic-live-quantity-cap",
        breaks="live enters, or is armed, with more than one contract while partial fills are not modelled",
        package="meic",
        tests=(
            "tests/test_live_scaffold.py::test_live_entries_are_one_contract_until_partial_fills_are_modelled",
            "tests/test_live_scaffold.py::test_arming_refuses_a_live_quantity_over_one",
        ),
        module="cherrypick.meic.live_loop",
        attr="MAX_LIVE_QUANTITY",
        replacement="no_quantity_cap",
    ),
    Mutant(
        id="meic-held-condor-counts",
        breaks="live enters as if a condor holding or closing a side took no slot, buying power or strike",
        package="meic",
        tests=(
            "tests/test_both_sides_stopped.py::test_live_one_side_stopped_still_counts",
            "tests/test_both_sides_stopped.py::test_live_a_close_still_working_counts",
        ),
        module="cherrypick.meic.paper",
        attr="holds_a_leg",
        replacement="always_false",
    ),
    Mutant(
        id="meic-live-restrictions",
        breaks="a restricted or day-trade-starved account opens a new IC at the tick",
        package="meic",
        tests=(
            "tests/test_live_restrictions_tick.py::test_a_restricted_account_opens_nothing[closing_only]",
            "tests/test_live_restrictions_tick.py::test_a_restricted_account_opens_nothing[pdt_starved]",
            "tests/test_live_restrictions_tick.py::test_an_account_on_another_login_is_read_without_asking",
        ),
        module="cherrypick.meic.live_loop",
        attr="restriction_blockers",
        replacement="no_blockers",
    ),
    # MEIC's resting stops and the manage-only path (#1520): what keeps a held IC managed.
    Mutant(
        id="meic-resting-stops-placed",
        breaks="a confirmed live entry gets no resting stop at the broker",
        package="meic",
        tests=(
            "tests/test_live_resting_stop.py::test_a_confirmed_entry_gets_a_resting_stop_on_each_side",
            "tests/test_live_resting_stop.py::test_a_dead_resting_stop_is_placed_again",
        ),
        module="cherrypick.meic.live_loop",
        attr="_place_resting_stops",
        replacement="placed_nothing",
    ),
    Mutant(
        id="meic-resting-stops-polled",
        breaks="a resting stop the broker filled or killed is never read back",
        package="meic",
        tests=(
            "tests/test_live_resting_stop.py::test_a_resting_stop_the_broker_filled_is_booked_the_same_tick",
            "tests/test_live_resting_stop.py::test_a_dead_resting_stop_is_placed_again",
        ),
        module="cherrypick.meic.live_loop",
        attr="_poll_resting_stops",
        replacement="polled_nothing",
    ),
    Mutant(
        id="meic-resting-stop-cancelled-first",
        breaks="the loop closes or settles a side without cancelling its resting stop first",
        package="meic",
        tests=(
            "tests/test_live_resting_stop.py::test_the_loops_own_stop_cancels_the_resting_stop_before_its_close",
            "tests/test_live_resting_stop.py::test_a_resting_stop_that_will_not_cancel_blocks_the_loops_close",
            "tests/test_live_resting_stop.py::test_settlement_waits_for_a_resting_stop_that_filled_at_the_close",
        ),
        module="cherrypick.meic.live_loop",
        attr="_clear_resting_stop",
        replacement="always_true",
    ),
    Mutant(
        id="meic-resting-stop-cancel-confirmed",
        breaks="the loop closes a side after a cancel the broker refused, beside a stop that may still work",
        package="meic",
        tests=(
            "tests/test_live_resting_stop.py::test_a_resting_stop_that_will_not_cancel_blocks_the_loops_close",
            "tests/test_live_resting_stop.py::test_settlement_waits_for_a_resting_stop_that_filled_at_the_close",
            "tests/test_live_resting_stop.py::test_a_removed_resting_stop_frees_the_loops_close",
        ),
        module="cherrypick.meic.live_loop",
        attr="_clear_resting_stop",
        replacement="cancel_never_confirmed",
    ),
    Mutant(
        id="meic-manage-only-fallback",
        breaks="a tick whose entry snapshot fails manages nothing, so a held side runs past its stop",
        package="meic",
        tests=("tests/test_live_outage.py::test_a_tick_whose_entry_snapshot_fails_still_manages_a_held_ic",),
        module="cherrypick.meic.live_loop",
        attr="_manage_snapshot",
        replacement="no_manage_snapshot",
    ),
    Mutant(
        id="meic-manage-only-failure-reported",
        breaks="a manage-only tick that could not price a held leg reports success to the watchdog",
        package="meic",
        tests=(
            "tests/test_live_outage.py::test_a_manage_only_tick_that_cannot_price_a_held_leg_fails_loudly",
        ),
        module="cherrypick.meic.live_loop",
        attr="_manage_snapshot",
        replacement="manage_unpriced_is_fine",
    ),
    # The ladder's live path (#1337): its gates, its adapter's refusals and its order planner's limits.
    Mutant(
        id="ladder-live-dry-run-default",
        breaks="the ladder sends orders when live.dry_run is missing or anything but a literal false",
        package="ladder",
        tests=(
            "tests/test_live_tick.py::test_only_a_literal_false_leaves_dry_run",
            "tests/test_live_tick.py::test_dry_run_sends_nothing_and_journals_the_intended_orders",
        ),
        module="cherrypick.ladder.live_tick",
        attr="dry_run",
        replacement="always_false",
    ),
    Mutant(
        id="ladder-sell-check-dry",
        breaks="the ladder's sell check or intent validation submits live instead of the broker's dry run",
        package="ladder",
        tests=(
            "tests/test_live_tick.py::test_the_sell_check_places_nothing_and_writes_no_lot_or_order",
            "tests/test_live_tick.py::test_a_dry_run_intent_carries_the_brokers_validation",
        ),
        module="cherrypick.ladder.live_tick",
        attr="dry_run_place",
        replacement="places_live",
    ),
    Mutant(
        id="ladder-adapter-gates",
        breaks="the ladder's adapter places a live order with dry_run on or an all-blocking gate unmet",
        package="ladder",
        tests=(
            "tests/test_live_tick.py::test_the_adapter_refuses_a_live_placement_while_dry_run_is_on",
            "tests/test_live_tick.py::test_a_gate_flipped_mid_tick_blocks_the_next_placement",
            "tests/test_live_tick.py::test_a_sell_is_refused_once_the_arm_is_gone",
        ),
        module="cherrypick.ladder.live_tick",
        attr="BrokerAdapter._unmet_for_all",
        replacement="no_blockers",
    ),
    Mutant(
        id="ladder-pair-broker-resolution",
        breaks="the real ladder account is handed a paper pair's Alpaca adapter",
        package="ladder",
        tests=("tests/test_live_pairs.py::test_adapter_resolution",),
        module="cherrypick.ladder.live_account",
        attr="on_paper",
        replacement="always_true",
    ),
    Mutant(
        id="ladder-login-inherits-nothing",
        breaks="a second real account takes a cap it was not given from the main account's",
        package="ladder",
        tests=("tests/test_live_logins.py::test_a_limit_the_login_leaves_out_is_refused_not_filled_in",),
        module="cherrypick.ladder.live_account",
        attr="_shared",
        replacement="carries_everything",
    ),
    Mutant(
        id="ladder-login-not-paper",
        breaks="a second real account is taken for a paper pair, which trades with no arm",
        package="ladder",
        tests=("tests/test_live_logins.py::test_a_login_is_real_money_to_every_question",),
        module="cherrypick.ladder.live_account",
        attr="on_paper",
        replacement="always_true",
    ),
    Mutant(
        id="ladder-login-own-account",
        breaks="two of the ladder's live accounts trade one broker account and read each other's shares",
        package="ladder",
        tests=("tests/test_live_logins.py::test_two_real_accounts_on_one_broker_account_block_everything",),
        module="cherrypick.ladder.live_account",
        attr="same_account_problem",
        replacement="nothing",
    ),
    Mutant(
        id="ladder-login-own-arm-record",
        breaks="a second real account trades on, or ends, the main account's arm",
        package="ladder",
        tests=(
            "tests/test_live_login_tick.py::test_its_arm_ends_without_touching_main_s",
            "tests/test_live_login_tick.py::test_main_s_arm_is_not_its_own",
        ),
        module="cherrypick.ladder.live_account",
        attr="arm_key",
        replacement="main_arm_key",
    ),
    Mutant(
        id="ladder-login-arms-its-own-block",
        breaks="arming a second real account checks and stamps the main account's switches",
        package="ladder",
        tests=(
            "tests/test_live_login_tick.py::test_arming_it_writes_its_record_from_its_own_block",
            "tests/test_live_login_tick.py::test_main_s_switches_do_not_arm_it",
        ),
        module="cherrypick.ladder.live_loop",
        attr="_config_for",
        replacement="main_config_for",
    ),
    Mutant(
        id="ladder-own-cash-only",
        breaks="a second real account buys on margin",
        package="ladder",
        tests=("tests/test_live_login_tick.py::test_a_buy_its_own_cash_cannot_pay_for_waits",),
        module="cherrypick.ladder.live_tick",
        attr="cash_rule",
        replacement="settled_cash_rule",
    ),
    Mutant(
        id="ladder-margin-never-sells-short",
        breaks="a real margin account sells shares it does not hold, opening a short",
        package="ladder",
        tests=("tests/test_live_login_tick.py::test_a_margin_account_sells_nothing_it_may_not_hold",),
        module="cherrypick.ladder.live_tick",
        attr="short_funds",
        replacement="no_blockers",
    ),
    Mutant(
        id="ladder-pair-leaves-real-arm",
        breaks="a paper pair's tick reads the real ladder's arm record, and removes it",
        package="ladder",
        tests=("tests/test_live_paper_pair.py::test_the_real_arm_record_is_never_touched",),
        module="cherrypick.ladder.live_account",
        attr="arm_exempt",
        replacement="always_false",
    ),
    Mutant(
        id="ladder-arm-exempt-paper-only",
        breaks="the real ladder account trades with nobody having armed it",
        package="ladder",
        tests=("tests/test_live_paper_pair.py::test_only_a_pair_runs_unarmed",),
        module="cherrypick.ladder.live_account",
        attr="arm_exempt",
        replacement="always_true",
    ),
    Mutant(
        id="ladder-pair-dry-run-sends-nothing",
        breaks="a paper pair's dry_run stage sends an order when the loop asks it to",
        package="ladder",
        tests=(
            "tests/test_live_paper_pair.py::test_a_dry_run_ledger_sends_nothing_whatever_the_loop_decides",
        ),
        module="cherrypick.ladder.live_account",
        attr="sends",
        replacement="always_true",
    ),
    Mutant(
        id="ladder-pair-stage-adopts-own",
        breaks="a paper pair's ledger takes an order of another stage for its own",
        package="ladder",
        tests=("tests/test_live_paper_pair.py::test_check_names_an_order_no_ledger_knows",),
        module="cherrypick.ladder.live_tick",
        attr="own_order",
        replacement="always_true",
    ),
    Mutant(
        id="ladder-pair-waits-for-start",
        breaks="a paper pair's `on` stage buys before the date its trades count from",
        package="ladder",
        tests=("tests/test_live_paper_pair.py::test_what_stops_buys_leaves_the_sells",),
        module="cherrypick.ladder.paper_pair",
        attr="_start_problem",
        replacement="nothing",
    ),
    Mutant(
        id="ladder-pair-one-per-account",
        breaks="two paper pairs trade one Alpaca account and read each other's shares",
        package="ladder",
        tests=("tests/test_live_pairs.py::test_two_pairs_on_the_one_stored_account_both_refuse",),
        module="cherrypick.ladder.live_account",
        attr="shared_account_problem",
        replacement="nothing",
    ),
    Mutant(
        id="ladder-pair-never-sells-short",
        breaks="a paper pair sells shares Alpaca does not hold, opening a short",
        package="ladder",
        tests=("tests/test_live_paper_pair.py::test_no_sell_goes_out_that_could_open_a_short",),
        module="cherrypick.ladder.live_tick",
        attr="short_funds",
        replacement="no_blockers",
    ),
    Mutant(
        id="ladder-adapter-new-buys",
        breaks="the ladder's adapter places a live buy under the halt flag",
        package="ladder",
        tests=("tests/test_live_tick.py::test_a_sell_passes_the_halt_flag_a_buy_does_not",),
        module="cherrypick.ladder.live_tick",
        attr="BrokerAdapter.place",
        replacement="adapter_places_any_buy",
    ),
    Mutant(
        id="ladder-tick-gates-unmet",
        breaks="no gate reads as unmet (the tick and --status alike), so the tick reads the broker anyway",
        package="ladder",
        tests=(
            "tests/test_live_tick.py::test_gates_unmet_means_the_broker_is_not_even_built",
            "tests/test_live_loop.py::test_once_with_the_gates_unmet_reads_nothing_and_builds_no_broker",
        ),
        module="cherrypick.ladder.live_gates",
        attr="unmet",
        replacement="no_blockers",
    ),
    Mutant(
        id="ladder-arm-record",
        breaks="the ladder's arm.record gate holds with no record, a stale one or past disarm_at (the tick's "
        "own armed_for check is separate, pinned by the unarmed tick tests)",
        package="ladder",
        tests=(
            "tests/test_live_gates.py::test_arm_record_refuses_when_missing_stale_or_past_disarm",
            "tests/test_live_tick.py::test_a_sell_is_refused_once_the_arm_is_gone",
        ),
        module="cherrypick.core.live",
        attr="should_disarm",
        replacement="nothing",
    ),
    Mutant(
        id="ladder-arm-covers-symbol",
        breaks="a symbol added to an armed ladder account buys with no fresh YES",
        package="ladder",
        tests=(
            "tests/test_live_tick.py::test_a_symbol_the_arm_does_not_cover_takes_no_buy",
            "tests/test_live_tick.py::test_a_record_with_no_list_covers_the_symbols_its_ledger_has_traded_and_is_left_alone",
        ),
        module="cherrypick.ladder.live_tick",
        attr="uncovered",
        replacement="no_groups",
    ),
    Mutant(
        id="ladder-arm-persists-literal",
        breaks="an arm stands across days with live.arm_persists anything but a literal true",
        package="ladder",
        tests=(
            "tests/test_live_gates.py::test_arm_persists_is_true_only_for_a_literal_true",
            "tests/test_live_loop.py::test_arm_stamps_the_record_persists_only_while_arm_persists_is_true",
        ),
        module="cherrypick.ladder.live_gates",
        attr="arm_persists",
        replacement="always_true",
    ),
    Mutant(
        id="ladder-standing-needs-stamp",
        breaks="an arm record stands across days without its persists stamp or with arm_persists off",
        package="ladder",
        tests=(
            "tests/test_live_tick.py::test_a_stale_arm_record_is_removed_before_any_broker_read",
            "tests/test_live_tick.py::test_a_record_from_before_arm_persists_was_set_is_removed_as_stale",
            "tests/test_live_tick.py::test_switching_arm_persists_off_removes_a_standing_record_dated_another_day",
        ),
        module="cherrypick.ladder.live_gates",
        attr="standing_arm",
        replacement="always_true",
    ),
    Mutant(
        id="ladder-dry-run-stamp",
        breaks="a standing arm given in dry-run stands once live.dry_run goes false, with no fresh YES",
        package="ladder",
        tests=(
            "tests/test_live_tick.py::test_a_standing_arm_armed_in_dry_run_is_removed_when_dry_run_goes_live",
            "tests/test_live_gates.py::test_an_arm_stands_only_when_stamped_and_the_key_is_on",
        ),
        module="cherrypick.ladder.live_gates",
        attr="dry_run_went_live",
        replacement="always_false",
    ),
    Mutant(
        id="ladder-gate-off-ends-standing",
        breaks="a standing arm survives live.enabled, the attestation or the module being switched off",
        package="ladder",
        tests=("tests/test_live_tick.py::test_a_blocking_gate_off_ends_a_standing_arm",),
        module="cherrypick.ladder.live_tick",
        attr="end_standing_arm_on_gate_off",
        replacement="always_false",
    ),
    Mutant(
        id="ladder-disarm-mark",
        breaks="a disarm under way reads as armed: the ladder keeps buying and never ends the arm",
        package="ladder",
        tests=(
            "tests/test_live_tick.py::test_a_mark_left_by_a_dead_supervisor_buys_nothing_the_next_day",
            "tests/test_live_tick.py::test_the_adapter_refuses_a_buy_and_passes_a_sell_once_marked",
            "tests/test_live_tick.py::test_a_disarm_cancels_the_resting_buy_then_the_arm_ends",
        ),
        module="cherrypick.core.live",
        attr="disarming",
        replacement="nothing",
    ),
    Mutant(
        id="ladder-disarm-waits-for-broker",
        breaks="a disarm ends the arm with a buy still resting at the broker",
        package="ladder",
        tests=(
            "tests/test_live_tick.py::test_a_refused_cancel_keeps_the_disarm_going_and_is_alerted_after_five_minutes",
            "tests/test_live_tick.py::test_a_cancel_the_broker_has_only_accepted_is_waited_for",
        ),
        module="cherrypick.ladder.live_tick",
        attr="_buys_left",
        replacement="always_false",
    ),
    Mutant(
        id="ladder-switch-off-keeps-sells",
        breaks="the pass that runs with live switched off cancels a resting sell or a hand order",
        package="ladder",
        tests=(
            "tests/test_live_tick.py::test_live_switched_off_never_cancels_a_sell",
            "tests/test_live_tick.py::test_a_hand_order_is_never_cancelled_by_a_switch_off",
        ),
        module="cherrypick.ladder.orders",
        attr="cancel_buys",
        replacement="cancels_sells_too",
    ),
    Mutant(
        id="ladder-standing-read-failure-keeps-arm",
        breaks="a failed read (the keyring, a suite config caught mid-write) or a bad limit ends a "
        "standing arm",
        package="ladder",
        tests=(
            "tests/test_live_tick.py::test_an_unreadable_keyring_blocks_the_tick_but_keeps_a_standing_arm",
            "tests/test_live_tick.py::test_an_unreadable_suite_config_blocks_the_tick_but_keeps_a_standing_arm",
            "tests/test_live_tick.py::test_a_bad_limit_blocks_the_tick_but_keeps_a_standing_arm",
            "tests/test_live_tick.py::test_a_failed_read_at_disarm_at_keeps_a_standing_arm",
        ),
        module="cherrypick.ladder.live_gates",
        attr="switched_off",
        replacement="every_blocker_a_switch",
    ),
    Mutant(
        id="ladder-half-day-no-buys",
        breaks="the ladder buys on an early-close session",
        package="ladder",
        tests=(
            "tests/test_half_day.py::test_the_live_planner_places_no_buy_on_a_half_day_and_cancels_the_resting_ones",
            "tests/test_half_day.py::test_a_half_day_is_a_new_buys_gate_not_a_stop_on_everything",
        ),
        module="cherrypick.core.calendar",
        attr="is_early_close",
        replacement="always_false",
    ),
    Mutant(
        id="ladder-drawdown-breaker",
        breaks="the ladder's drawdown breaker never trips, even on a lot with no mark",
        package="ladder",
        tests=(
            "tests/test_orders.py::test_the_breaker_cancels_resting_buys_places_none_and_keeps_sells",
            "tests/test_orders.py::test_a_missing_mark_trips_the_breaker",
            "tests/test_live_tick.py::test_a_held_lot_with_no_bid_inside_the_overnight_age_still_trips_the_breaker",
        ),
        module="cherrypick.ladder.rules",
        attr="breaker_state",
        replacement="never_tripped",
    ),
    Mutant(
        id="ladder-caps",
        breaks="the ladder rests or holds more lots of a symbol than its own cap",
        package="ladder",
        tests=(
            "tests/test_orders.py::test_per_fund_cap_counts_open_lots_and_resting_buys",
            "tests/test_orders.py::test_a_ladder_has_its_own_size_and_depth",
        ),
        module="cherrypick.ladder.orders",
        attr="name_full",
        replacement="always_false",
    ),
    Mutant(
        id="ladder-over-cap-cancels",
        breaks="the ladder's buys rest on in an account with no room for another lot",
        package="ladder",
        tests=(
            "tests/test_orders.py::test_no_room_for_the_next_lot_cancels_every_buy_and_keeps_every_sell",
            "tests/test_orders.py::test_dollar_ceiling_counts_open_lots",
            "tests/test_live_tick.py::test_buys_filled_between_two_ticks_pass_the_cap_once_then_wait_for_a_sale",
        ),
        module="cherrypick.ladder.live_gates",
        attr="over_cap",
        replacement="nothing",
    ),
    Mutant(
        id="ladder-cap-on-fills",
        breaks="one symbol's resting buys fill the account's caps and starve the next symbol",
        package="ladder",
        tests=(
            "tests/test_orders.py::test_a_second_run_over_the_same_lots_plans_nothing_new_either_side_of_the_cap",
            "tests/test_orders.py::test_filled_shares_count_and_the_order_they_belong_to_may_still_fill",
        ),
        module="cherrypick.ladder.orders",
        attr="filled_so_far",
        replacement="every_resting_buy",
    ),
    Mutant(
        id="ladder-off-switch",
        breaks="a symbol's ladder switched off goes on buying, and an arm given meanwhile covers it",
        package="ladder",
        tests=(
            "tests/test_orders.py::test_a_ladder_switched_off_loses_its_buys_and_keeps_its_sells",
            "tests/test_live_loop.py::test_arming_does_not_cover_a_ladder_that_is_off",
        ),
        module="cherrypick.ladder.live_gates",
        attr="ladder",
        replacement="every_ladder_on",
    ),
    Mutant(
        id="ladder-own-settings-checked",
        breaks="a mistyped key under live.ladders passes, and the symbol trades the account's size",
        package="ladder",
        tests=("tests/test_live_gates.py::test_a_ladder_sets_three_things_and_anything_else_is_named",),
        module="cherrypick.ladder.live_gates",
        attr="_ladder_problems",
        replacement="no_blockers",
    ),
    Mutant(
        id="ladder-part-fill-must-fit",
        breaks="part-filled buys that would pass the account's caps rest on in a full account",
        package="ladder",
        tests=("tests/test_orders.py::test_two_part_filled_buys_that_do_not_both_fit_are_both_cancelled",),
        module="cherrypick.ladder.orders",
        attr="_holds",
        replacement="always_true",
    ),
    Mutant(
        id="ladder-orphan-sweep",
        breaks="a ladder orphan sweep that cannot read the broker reads as clean and the tick goes on",
        package="ladder",
        tests=(
            "tests/test_live_tick.py::test_an_orphan_sweep_that_cannot_look_is_unknown_and_stops_the_tick",
        ),
        module="cherrypick.ladder.live_tick",
        attr="sweep_orphans",
        replacement="no_orphans",
    ),
    Mutant(
        id="library-requeue-any-failure",
        breaks="the library requeue retries a screen that failed for any reason, not only coverage",
        package="orchestrator",
        tests=("tests/test_libraryqueue.py::test_only_a_coverage_refusal_is_ever_requeued",),
        module="cherrypick.orchestrator.libraryqueue",
        attr="NOT_COVERED_WORDS",
        replacement="no_words",
    ),
    Mutant(
        id="library-adapted-lineage",
        breaks="the library screen plans a copy from any derived batch, not only its parent's named change",
        package="backtest",
        tests=("tests/test_library.py::test_an_edited_adapted_batch_plans_nothing_and_counts_nothing",),
        module="cherrypick.backtest.library",
        attr="adapted_candidate",
        replacement="any_adapted_batch",
    ),
)

BY_ID = {m.id: m for m in MUTANTS}


def resolve(mutant: Mutant):
    """(owner, attribute name) for a mutant's target; raises if it no longer exists, so a rename
    turns into a loud error rather than a mutant quietly patching nothing."""
    owner = importlib.import_module(mutant.module)
    *path, name = mutant.attr.split(".")
    for part in path:
        owner = getattr(owner, part)
    if not hasattr(owner, name):
        raise AttributeError(f"{mutant.module}.{mutant.attr} no longer exists")
    return owner, name


def pytest_configure(config):  # noqa: ARG001 -- pytest hook signature
    mutant_id = os.environ.get(ENV)
    if not mutant_id:
        return
    mutant = BY_ID[mutant_id]
    owner, name = resolve(mutant)
    setattr(owner, name, REPLACEMENTS[mutant.replacement]())
