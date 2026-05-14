"""Pydantic models for the subset of Octo Browser responses we consume."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ProfileStartResponse(BaseModel):
    """Response from starting a profile.

    Octo returns slightly different envelopes across versions; the only fields
    we depend on are ``uuid`` and ``ws_endpoint`` (the CDP websocket).
    """

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    uuid: str
    ws_endpoint: str = Field(alias="ws_endpoint")
    debug_port: int | None = None


class ProfileStatus(BaseModel):
    """Current state of a profile as reported by Octo."""

    model_config = ConfigDict(extra="ignore")

    uuid: str
    state: str
    ws_endpoint: str | None = None
