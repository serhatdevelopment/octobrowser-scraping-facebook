"""Unit tests for the orchestration service.

External collaborators (Octo client, Playwright CDP, auth, ads-manager page)
are all mocked. We verify lifecycle ordering, persistence, and that scraper
failures get classified and recorded — without touching a real browser.
"""

from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest

from app.config import Settings
from app.exceptions import AuthenticationRequiredError
from app.models.entities import RunStatus
from app.scraper.ads_manager import CampaignMetrics


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    """Give each test its own SQLite file."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    from app import config
    from app.models import db

    config.get_settings.cache_clear()
    db.reset_engine()
    db.init_db()
    yield
    db.reset_engine()


def _settings() -> Settings:
    return Settings(
        octo_api_url="http://localhost:58888/api",
        octo_profile_uuid="abc-123",
        _env_file=None,  # type: ignore[arg-type]
    )


def _fake_metrics() -> list[CampaignMetrics]:
    return [
        CampaignMetrics(
            campaign_name="Spring Sale",
            status="Active",
            results="123",
            reach="10,000",
            impressions="42,000",
            cost_per_result="$1.20",
            amount_spent="$150.00",
            ends="Ongoing",
        )
    ]


@contextmanager
def _ws_cm():
    yield "ws://127.0.0.1:9222/devtools/browser/x"


@contextmanager
def _page_cm():
    yield MagicMock(name="Page")


def test_happy_path_returns_success_and_persists(monkeypatch) -> None:
    from app.services.metrics_service import MetricsService

    settings = _settings()
    octo = MagicMock(name="OctoClient")
    service = MetricsService(settings, octo)

    monkeypatch.setattr(service._sessions, "profile", _ws_cm)

    with (
        patch("app.services.metrics_service.cdp_page", return_value=_page_cm()),
        patch("app.services.metrics_service.ensure_authenticated"),
        patch("app.services.metrics_service.AdsManagerPage") as ams_cls,
    ):
        ams_cls.return_value.extract_metrics.return_value = _fake_metrics()
        result = service.run_extraction()

    assert result.status == RunStatus.SUCCESS
    assert len(result.metrics) == 1
    assert result.metrics[0].campaign_name == "Spring Sale"

    # Round-trip through persistence layer.
    from app.models.db import session_scope
    from app.models.entities import ExtractionRun

    with session_scope() as db:
        row = db.get(ExtractionRun, result.run_id)
        assert row is not None
        assert row.status == RunStatus.SUCCESS
        assert len(row.snapshots) == 1


def test_no_metrics_marks_run_as_partial(monkeypatch) -> None:
    from app.services.metrics_service import MetricsService

    service = MetricsService(_settings(), MagicMock())
    monkeypatch.setattr(service._sessions, "profile", _ws_cm)

    with (
        patch("app.services.metrics_service.cdp_page", return_value=_page_cm()),
        patch("app.services.metrics_service.ensure_authenticated"),
        patch("app.services.metrics_service.AdsManagerPage") as ams_cls,
    ):
        ams_cls.return_value.extract_metrics.return_value = []
        result = service.run_extraction()

    assert result.status == RunStatus.PARTIAL
    assert result.metrics == []


def test_scraper_error_is_recorded_with_failure_status(monkeypatch) -> None:
    from app.services.metrics_service import MetricsService

    service = MetricsService(_settings(), MagicMock())
    monkeypatch.setattr(service._sessions, "profile", _ws_cm)

    with (
        patch("app.services.metrics_service.cdp_page", return_value=_page_cm()),
        patch(
            "app.services.metrics_service.ensure_authenticated",
            side_effect=AuthenticationRequiredError("checkpoint"),
        ),
        patch("app.services.metrics_service.AdsManagerPage"),
    ):
        result = service.run_extraction()

    assert result.status == RunStatus.FAILED
    assert result.error_type == "AuthenticationRequiredError"
    assert "checkpoint" in (result.error_message or "")
    # artifacts directory should have been written
    assert result.artifacts_path and result.artifacts_path.endswith(result.run_id)


def test_session_lifecycle_invoked(monkeypatch) -> None:
    """Ensure start_profile and stop_profile are both called exactly once."""
    from app.octo.models import ProfileStartResponse
    from app.services.metrics_service import MetricsService

    octo = MagicMock(name="OctoClient")
    octo.start_profile.return_value = ProfileStartResponse(
        uuid="abc-123", ws_endpoint="ws://127.0.0.1:9222/devtools/browser/x"
    )

    service = MetricsService(_settings(), octo)

    with (
        patch("app.services.metrics_service.cdp_page", return_value=_page_cm()),
        patch("app.services.metrics_service.ensure_authenticated"),
        patch("app.services.metrics_service.AdsManagerPage") as ams_cls,
    ):
        ams_cls.return_value.extract_metrics.return_value = _fake_metrics()
        service.run_extraction()

    octo.start_profile.assert_called_once_with("abc-123")
    octo.stop_profile.assert_called_once_with("abc-123")
