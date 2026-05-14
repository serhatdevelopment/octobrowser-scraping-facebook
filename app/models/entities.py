"""ORM entities for extraction runs and their metric snapshots.

Two tables: one row per run, one row per campaign captured in that run. The
raw extracted dict is preserved alongside the parsed fields so future field
additions to :class:`CampaignMetrics` do not require re-scraping.
"""

from __future__ import annotations

import enum
from datetime import datetime, timezone
from typing import Any


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)

from sqlalchemy import JSON, DateTime, Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.db import Base


class RunStatus(str, enum.Enum):
    PENDING = "pending"
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"


class ExtractionRun(Base):
    __tablename__ = "extraction_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[RunStatus] = mapped_column(
        Enum(RunStatus), default=RunStatus.PENDING, nullable=False
    )
    error_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    profile_uuid: Mapped[str] = mapped_column(String(64), nullable=False)
    artifacts_path: Mapped[str | None] = mapped_column(String(500), nullable=True)

    snapshots: Mapped[list[MetricSnapshot]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class MetricSnapshot(Base):
    __tablename__ = "metric_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("extraction_runs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    campaign_name: Mapped[str] = mapped_column(String(500), nullable=False)
    raw_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False
    )

    run: Mapped[ExtractionRun] = relationship(back_populates="snapshots")
