"""Sanity checks for the centralised selector module.

These tests don't validate that selectors *match* on a live page — they only
make sure the selector registry is structurally consistent with the data
model, so a typo or missing key trips CI rather than a 2am failed run.
"""

from __future__ import annotations

import inspect

from app.scraper import selectors
from app.scraper.ads_manager import CampaignMetrics


def test_all_top_level_string_constants_are_non_empty() -> None:
    for name, value in inspect.getmembers(selectors):
        if name.startswith("_") or not name.isupper():
            continue
        if isinstance(value, str):
            assert value, f"{name} is empty"


def test_column_selectors_are_tuples_of_strings() -> None:
    for key, value in selectors.COLUMN_SELECTORS.items():
        assert isinstance(value, tuple), f"{key} must be a tuple of selectors"
        assert value, f"{key} selector tuple is empty"
        for s in value:
            assert isinstance(s, str) and s, f"{key} has an empty/non-string selector"


def test_column_selectors_cover_all_metric_fields() -> None:
    """Every non-`raw` field on CampaignMetrics must have a selector."""
    fields = set(CampaignMetrics.model_fields) - {"raw"}
    keys = set(selectors.COLUMN_SELECTORS)
    missing = fields - keys
    assert not missing, f"Missing selectors for: {sorted(missing)}"


def test_ads_manager_url_points_to_facebook() -> None:
    assert selectors.ADS_MANAGER_URL.startswith("https://www.facebook.com/")
