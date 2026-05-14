"""Page object for the Facebook Ads Manager campaigns view.

Encapsulates navigation, table-ready waits, and row-level extraction. The
extractor stores both parsed fields *and* the raw text dictionary so that
adding a new metric to the schema later does not require re-scraping.
"""

from __future__ import annotations

from typing import Any

import structlog
from playwright.sync_api import Locator, Page, TimeoutError as PWTimeout
from pydantic import BaseModel, Field

from app.exceptions import ExtractionTimeoutError, PageStructureChangedError
from app.scraper import selectors

log = structlog.get_logger(__name__)


class CampaignMetrics(BaseModel):
    """Structured snapshot of one Ads Manager row."""

    campaign_name: str
    status: str | None = None
    results: str | None = None
    reach: str | None = None
    impressions: str | None = None
    cost_per_result: str | None = None
    amount_spent: str | None = None
    ends: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class AdsManagerPage:
    """Navigates Ads Manager and extracts the campaign table."""

    def __init__(self, page: Page, timeout_seconds: int = 30) -> None:
        self._page = page
        self._timeout_ms = timeout_seconds * 1_000
        # Make Playwright's default timeouts match the caller's intent.
        page.set_default_timeout(self._timeout_ms)
        page.set_default_navigation_timeout(self._timeout_ms)

    def goto_campaigns(self) -> None:
        """Navigate to the campaigns view and wait for the network to settle."""
        log.info("ads_manager_navigate", url=selectors.ADS_MANAGER_URL)
        self._page.goto(selectors.ADS_MANAGER_URL, wait_until="domcontentloaded")

    def wait_for_table(self) -> None:
        """Block until the campaigns grid renders, else raise a timeout error."""
        try:
            self._page.wait_for_selector(
                selectors.CAMPAIGNS_TABLE, timeout=self._timeout_ms
            )
        except PWTimeout as exc:
            raise ExtractionTimeoutError(
                "Ads Manager campaigns table did not appear in time"
            ) from exc

    def extract_metrics(self) -> list[CampaignMetrics]:
        """Return one :class:`CampaignMetrics` per visible campaign row."""
        log.info("extraction_start")
        rows = self._page.locator(selectors.CAMPAIGN_ROW)
        try:
            count = rows.count()
        except Exception as exc:  # noqa: BLE001
            raise PageStructureChangedError(
                f"Could not enumerate campaign rows: {exc}"
            ) from exc

        if count == 0:
            log.warning("extraction_no_rows")
            return []

        results: list[CampaignMetrics] = []
        for i in range(count):
            row = rows.nth(i)
            raw: dict[str, Any] = {
                field: _first_text(row, candidates)
                for field, candidates in selectors.COLUMN_SELECTORS.items()
            }

            name = raw.get("campaign_name") or ""
            if not name:
                log.warning("extraction_row_missing_name", index=i)
                continue

            results.append(
                CampaignMetrics(
                    campaign_name=name,
                    status=raw.get("status"),
                    results=raw.get("results"),
                    reach=raw.get("reach"),
                    impressions=raw.get("impressions"),
                    cost_per_result=raw.get("cost_per_result"),
                    amount_spent=raw.get("amount_spent"),
                    ends=raw.get("ends"),
                    raw=raw,
                )
            )

        log.info("extraction_complete", rows=len(results))
        return results


def _first_text(scope: Locator, candidates: tuple[str, ...]) -> str | None:
    """Return the first non-empty text from any matching selector in ``candidates``."""
    for sel in candidates:
        locator = scope.locator(sel).first
        try:
            if locator.count() == 0:
                continue
            text = locator.inner_text(timeout=1_000).strip()
            if text:
                return text
        except Exception:  # noqa: BLE001
            continue
    return None
