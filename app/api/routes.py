"""REST + dashboard routes.

Route handlers stay thin: they validate input, delegate to a service, and
serialise results. All domain exceptions bubble up to the global handler
registered in :mod:`app.main`.
"""

from __future__ import annotations

from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import desc
from sqlalchemy.orm import selectinload

from app.api.schemas import (
    CampaignMetricsOut,
    ExtractionRunOut,
    HealthResponse,
)
from app.config import Settings, get_settings
from app.models.db import session_scope
from app.models.entities import ExtractionRun
from app.octo.client import OctoClient
from app.services.metrics_service import MetricsService

log = structlog.get_logger(__name__)

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _settings_dep() -> Settings:
    return get_settings()


def _metrics_service(
    settings: Annotated[Settings, Depends(_settings_dep)],
) -> MetricsService:
    return MetricsService(settings, OctoClient(settings))


# --- JSON API ---------------------------------------------------------------
@router.get("/health", response_model=HealthResponse, tags=["meta"])
def health(settings: Annotated[Settings, Depends(_settings_dep)]) -> HealthResponse:
    """Liveness + Octo reachability probe."""
    with OctoClient(settings) as octo:
        reachable = octo.ping()
    return HealthResponse(
        status="ok",
        octo_reachable=reachable,
        profile_uuid=settings.octo_profile_uuid or None,
    )


@router.post("/extract", response_model=ExtractionRunOut, tags=["extraction"])
def extract(
    service: Annotated[MetricsService, Depends(_metrics_service)],
) -> ExtractionRunOut:
    """Trigger one synchronous extraction run and return its result."""
    result = service.run_extraction()
    return _load_run(result.run_id)


@router.get("/runs", response_model=list[ExtractionRunOut], tags=["extraction"])
def list_runs(limit: int = 20) -> list[ExtractionRunOut]:
    """Most recent runs, newest first."""
    with session_scope() as db:
        rows = (
            db.query(ExtractionRun)
            .options(selectinload(ExtractionRun.snapshots))
            .order_by(desc(ExtractionRun.started_at))
            .limit(limit)
            .all()
        )
        return [_serialise(r) for r in rows]


@router.get("/runs/{run_id}", response_model=ExtractionRunOut, tags=["extraction"])
def run_detail(run_id: str) -> ExtractionRunOut:
    """Single run with its captured metrics."""
    with session_scope() as db:
        run = (
            db.query(ExtractionRun)
            .options(selectinload(ExtractionRun.snapshots))
            .filter(ExtractionRun.id == run_id)
            .one_or_none()
        )
        if run is None:
            raise HTTPException(status_code=404, detail="run not found")
        return _serialise(run)


# --- Dashboard --------------------------------------------------------------
@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def dashboard(request: Request) -> HTMLResponse:
    """Single-page Jinja2 dashboard: trigger button, recent runs, last metrics."""
    with session_scope() as db:
        runs = (
            db.query(ExtractionRun)
            .options(selectinload(ExtractionRun.snapshots))
            .order_by(desc(ExtractionRun.started_at))
            .limit(10)
            .all()
        )
        last_success = next(
            (r for r in runs if r.status.value == "success"),
            None,
        )
        return templates.TemplateResponse(
            request=request,
            name="dashboard.html",
            context={
                "runs": [_serialise(r) for r in runs],
                "last_success": _serialise(last_success) if last_success else None,
            },
        )


# --- Serialisation helpers --------------------------------------------------
def _load_run(run_id: str) -> ExtractionRunOut:
    with session_scope() as db:
        run = (
            db.query(ExtractionRun)
            .options(selectinload(ExtractionRun.snapshots))
            .filter(ExtractionRun.id == run_id)
            .one()
        )
        return _serialise(run)


def _serialise(run: ExtractionRun) -> ExtractionRunOut:
    return ExtractionRunOut(
        id=run.id,
        profile_uuid=run.profile_uuid,
        started_at=run.started_at,
        finished_at=run.finished_at,
        status=run.status.value if hasattr(run.status, "value") else str(run.status),
        error_type=run.error_type,
        error_message=run.error_message,
        artifacts_path=run.artifacts_path,
        metrics=[
            CampaignMetricsOut(
                campaign_name=s.campaign_name,
                status=s.raw_json.get("status"),
                results=s.raw_json.get("results"),
                reach=s.raw_json.get("reach"),
                impressions=s.raw_json.get("impressions"),
                cost_per_result=s.raw_json.get("cost_per_result"),
                amount_spent=s.raw_json.get("amount_spent"),
                ends=s.raw_json.get("ends"),
            )
            for s in run.snapshots
        ],
    )
