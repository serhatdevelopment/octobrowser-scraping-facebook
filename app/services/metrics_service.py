"""High-level orchestration of a full Ads Manager extraction run."""

from __future__ import annotations

import json
import uuid as uuid_lib
from datetime import datetime, timezone
from pathlib import Path


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)

import structlog
from playwright.sync_api import Error as PWError, Page
from structlog.contextvars import bind_contextvars, clear_contextvars

from app.config import Settings
from app.exceptions import (
    OctoError,
    PocError,
    ScraperError,
)
from app.models.db import session_scope
from app.models.entities import ExtractionRun, MetricSnapshot, RunStatus
from app.octo.client import OctoClient
from app.scraper.ads_manager import AdsManagerPage, CampaignMetrics
from app.scraper.auth import ensure_authenticated
from app.scraper.browser import cdp_page
from app.services.session_service import SessionService

log = structlog.get_logger(__name__)

ARTIFACTS_DIR = Path("./artifacts")


class ExtractionResult:
    """Plain value object the API layer can serialise.

    We deliberately keep this separate from the ORM entity so route handlers
    don't end up depending on the database session lifetime.
    """

    def __init__(
        self,
        run_id: str,
        status: RunStatus,
        metrics: list[CampaignMetrics],
        error_type: str | None = None,
        error_message: str | None = None,
        artifacts_path: str | None = None,
    ) -> None:
        self.run_id = run_id
        self.status = status
        self.metrics = metrics
        self.error_type = error_type
        self.error_message = error_message
        self.artifacts_path = artifacts_path


class MetricsService:
    """Coordinates: profile start → CDP attach → auth → scrape → persist.

    Owns the structured-logging context for the run (binds ``run_id`` and
    ``profile_uuid`` so every emitted log line carries them), the failure-time
    artifact capture, and the persistence to ``extraction_runs`` /
    ``metric_snapshots``.
    """

    def __init__(self, settings: Settings, octo_client: OctoClient) -> None:
        self._settings = settings
        self._octo = octo_client
        self._sessions = SessionService(settings, octo_client)

    def run_extraction(self) -> ExtractionResult:
        """Run a single extraction end-to-end and return its result."""
        run_id = str(uuid_lib.uuid4())
        clear_contextvars()
        bind_contextvars(run_id=run_id, profile_uuid=self._settings.octo_profile_uuid)
        log.info("extraction_run_start")

        with session_scope() as db:
            db.add(
                ExtractionRun(
                    id=run_id,
                    profile_uuid=self._settings.octo_profile_uuid,
                    started_at=_utcnow(),
                    status=RunStatus.PENDING,
                )
            )

        metrics: list[CampaignMetrics] = []
        status = RunStatus.PENDING
        error_type: str | None = None
        error_message: str | None = None
        artifacts_path: str | None = None

        try:
            with self._sessions.profile() as ws_endpoint:
                with cdp_page(ws_endpoint) as page:
                    try:
                        metrics = self._scrape(page)
                        status = RunStatus.SUCCESS if metrics else RunStatus.PARTIAL
                    except ScraperError as exc:
                        # Capture while we still have the page.
                        artifacts_path = self._capture_page_artifacts(run_id, page, exc)
                        raise
        except ScraperError as exc:
            status = RunStatus.FAILED
            error_type = type(exc).__name__
            error_message = str(exc)
            log.error("extraction_scraper_error", error=error_message, exc_info=True)
        except OctoError as exc:
            status = RunStatus.FAILED
            error_type = type(exc).__name__
            error_message = str(exc)
            log.error("extraction_octo_error", error=error_message)
        except PWError as exc:
            status = RunStatus.FAILED
            error_type = "PlaywrightError"
            error_message = str(exc)
            log.error("extraction_playwright_error", error=error_message)
        except PocError as exc:
            status = RunStatus.FAILED
            error_type = type(exc).__name__
            error_message = str(exc)
            log.error("extraction_unexpected_poc_error", error=error_message)
        finally:
            self._finalize(
                run_id, status, metrics, error_type, error_message, artifacts_path
            )
            log.info("extraction_run_end", status=status.value, rows=len(metrics))
            clear_contextvars()

        return ExtractionResult(
            run_id=run_id,
            status=status,
            metrics=metrics,
            error_type=error_type,
            error_message=error_message,
            artifacts_path=artifacts_path,
        )

    # ----------------------------------------------------------------- helpers
    def _scrape(self, page: Page) -> list[CampaignMetrics]:
        ensure_authenticated(page, self._settings)
        ads = AdsManagerPage(
            page, timeout_seconds=self._settings.extraction_timeout_seconds
        )
        ads.goto_campaigns()
        ads.wait_for_table()
        return ads.extract_metrics()

    def _finalize(
        self,
        run_id: str,
        status: RunStatus,
        metrics: list[CampaignMetrics],
        error_type: str | None,
        error_message: str | None,
        artifacts_path: str | None,
    ) -> None:
        with session_scope() as db:
            run = db.get(ExtractionRun, run_id)
            if run is None:
                return
            run.status = status
            run.error_type = error_type
            run.error_message = (error_message or None) and error_message[:2000]
            run.artifacts_path = artifacts_path
            run.finished_at = _utcnow()
            for m in metrics:
                db.add(
                    MetricSnapshot(
                        run_id=run_id,
                        campaign_name=m.campaign_name,
                        raw_json=m.model_dump(),
                    )
                )

    def _capture_page_artifacts(
        self, run_id: str, page: Page, exc: Exception
    ) -> str:
        """Best-effort screenshot + HTML dump + error report on scraper failure."""
        target = ARTIFACTS_DIR / run_id
        target.mkdir(parents=True, exist_ok=True)

        try:
            page.screenshot(path=str(target / "screenshot.png"), full_page=True)
        except Exception as screenshot_err:  # noqa: BLE001
            log.warning("artifact_screenshot_failed", error=str(screenshot_err))
        try:
            (target / "page.html").write_text(page.content())
        except Exception as html_err:  # noqa: BLE001
            log.warning("artifact_html_failed", error=str(html_err))

        (target / "error.json").write_text(
            json.dumps(
                {
                    "run_id": run_id,
                    "type": type(exc).__name__,
                    "message": str(exc),
                    "captured_at": _utcnow().isoformat(),
                },
                indent=2,
            )
        )
        log.info("artifacts_captured", path=str(target))
        return str(target)


__all__ = ["ExtractionResult", "MetricsService"]
