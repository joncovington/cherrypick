"""A broker's status page: one reader, and a page it cannot read is never "all clear"."""

import pytest

from cherrypick.core.broker import statuspage


def test_group_rows_are_skipped_and_a_long_list_is_cut():
    parts = [{"name": f"API {i}", "status": "partial_outage"} for i in range(9)]
    doc = {"components": [{"name": "All", "status": "partial_outage", "group": True}, *parts]}
    out = statuspage.parse(doc)
    assert out["components"] == [f"API {i}" for i in range(6)] + ["3 more"]
    assert out["since"] is None and out["title"] == "a problem"


def test_the_earliest_start_is_kept_across_time_zones():
    rows = [
        {"id": "a", "status": "investigating", "created_at": "2026-12-27T19:00:00-05:00"},
        {"id": "b", "status": "monitoring", "created_at": "2026-12-27T23:26:24Z"},
    ]
    assert statuspage.parse({"components": [], "incidents": rows})["since"] == "2026-12-27T23:26:24+00:00"


@pytest.mark.parametrize("doc", [None, [], {}, {"components": None}])
def test_another_document_raises(doc):
    with pytest.raises(ValueError):
        statuspage.parse(doc)


def test_only_https_is_asked():
    with pytest.raises(ValueError):
        statuspage.fetch("http://status.example.com", opener=lambda *a, **k: pytest.fail("asked"))
    assert all(url.startswith("https://") for url in statuspage.PAGES.values())
