"""Pydantic request/response models for the REST API."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    status: str
    octo_reachable: bool
    profile_uuid: str | None = None


class CampaignMetricsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    campaign_name: str
    status: str | None = None
    results: str | None = None
    reach: str | None = None
    impressions: str | None = None
    cost_per_result: str | None = None
    amount_spent: str | None = None
    ends: str | None = None


class ExtractionRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    profile_uuid: str
    started_at: datetime
    finished_at: datetime | None = None
    status: str
    error_type: str | None = None
    error_message: str | None = None
    artifacts_path: str | None = None
    metrics: list[CampaignMetricsOut] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    error_type: str
    detail: str
