"""A test that moves the process onto the market clock does not leave it there for the next one
(`restore_process_zone` in conftest). The two tests run in file order: the first leaks on purpose."""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.unit

_STARTED_WITH = os.environ.get("TZ")


def test_a_test_may_set_the_zone():
    os.environ["TZ"] = "Pacific/Kiritimati" if _STARTED_WITH != "Pacific/Kiritimati" else "UTC"


def test_the_next_test_starts_on_the_zone_the_run_began_with():
    assert os.environ.get("TZ") == _STARTED_WITH
