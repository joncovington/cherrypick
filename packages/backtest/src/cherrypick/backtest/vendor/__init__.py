"""Vendor clients. Each is the ONLY place its library is imported and the network reached
(tests/test_fence.py). Everything else in the package works on the plain rows they return, so a run
and its tests never need the vendor, the network or a key.

The interface every client provides (rows are plain dicts, dates ISO strings, `ts` epoch seconds):

- ``expirations(root) -> list[str]``
- ``greeks(root, day, *, interval, strike_range, start_time, end_time) -> list[dict]`` with keys
  ``strike, right ("CALL"/"PUT"), ts, bid, ask, delta, iv, underlying``
- ``open_interest(root, day) -> dict[(right, strike), int]``
- ``index_closes(symbol, start, end) -> dict[day, float]``
- ``trades(root, day) -> list[dict]`` with keys ``expiration, strike, right, ts_ms, size, price,
  bid, ask, condition``: every print of every expiry, with the quote standing at it (the flow fetch)
- ``open_interest_all(root, day) -> dict[(expiration, right, strike), int]``: every expiry
- ``eod_chain(root, day, expiration) -> list[dict]`` with keys ``strike, right ("CALL"/"PUT"),
  bid, ask, close, volume, bid_size, ask_size``: one expiry's whole chain at the session's end
  (the end-of-day chain fetch, `chainfetch.py`)
- ``chain_window(root, day, expiration, start, end, *, interval, strike_range) -> list[dict]`` with
  keys ``bar ("HH:MM" ET), strike, right ("CALL"/"PUT"), bid, ask, delta, iv, underlying``: one
  expiry's chain at each bar of a window of one session (the intraday chain fetch,
  `intradayfetch.py`)

- ``minute_span(root, expiration, first, last, *, right, start_time, end_time, strike_range) ->
  list[dict]`` with keys ``day, ts, strike, right ("P"/"C"), bid, ask, delta, iv, underlying``: one
  expiry's minute greeks for one side over several sessions (the add-on weeklies fetch,
  `addonfetch.py`)
- ``stock_quotes(symbol, day) -> list[dict]`` with keys ``ts, bid, ask, bid_size, ask_size``: a
  stock's quote each minute, 04:00 to 20:00 ET, as served (the stock minute fetch, `stockfetch.py`)
- ``stock_closes(symbol, start, end) -> dict[day, float]``: a stock's end-of-day close per session

A request the vendor refuses raises `VendorRefusal` with a short, stable reason.
"""

from __future__ import annotations

#: Refusals that say nothing about the session asked for, only that no further request can succeed
#: (the account's one session was taken by another login). A fetch stops on these instead of
#: recording every remaining session as refused.
FATAL = ("unauthenticated",)

#: What the vendor's own error says when it holds a request's data but cannot serve it whole: the
#: reply is cut off or its rows are the wrong width. It does this for the same few requests every
#: time (2026-11: six XSP windows), so the reason `corrupt_data` is a fixed answer, not a failure to
#: retry. Read from the error text in `thetadata._classify` and from a recorded `vendor_error`
#: detail in `chainfetch.prior_refusals`, so a request refused before the reason existed counts.
CORRUPT_MARKERS = ("Corrupt FIT data", "Wrong number of data fields")


def is_corrupt(text: str) -> bool:
    return any(m in text for m in CORRUPT_MARKERS)


class VendorRefusal(Exception):
    """The vendor said no, or there is nothing to ask with. `reason` is stable and short; `detail`
    is the vendor's own words, kept for the coverage table."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


def client_for(settings: dict, *, env: str = "PROD"):
    """The configured vendor's client. Imported lazily, so nothing but a fetch loads the library.

    ``env="STAGE"`` is for checks run by hand only: a second login that leaves the fetch's session
    alive (see `vendor/thetadata.py`). Nothing in the package or its scripts may ask for it
    (tests/test_fence.py), so every store is built from the production environment."""
    name = settings["vendor"]["name"]
    if name == "thetadata":
        from .thetadata import ThetaDataClient

        return ThetaDataClient(settings, env=env)
    raise VendorRefusal("unknown_vendor", name)
