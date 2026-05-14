"""Structlog configuration with contextvar binding and secret scrubbing.

Every log line in an extraction run carries ``run_id`` and ``profile_uuid``
because :func:`app.services.metrics_service.MetricsService.run_extraction`
binds them via :mod:`structlog.contextvars` at the start of the run.
"""

from __future__ import annotations

import logging
import sys

import structlog
from structlog.contextvars import merge_contextvars
from structlog.types import EventDict, Processor

from app.config import get_settings

# Keys whose values must never reach a log sink.
SENSITIVE_KEYS = {
    "password",
    "fb_password",
    "token",
    "octo_api_token",
    "api_token",
    "secret",
    "authorization",
}


def _scrub_secrets(
    _logger: object, _method: str, event_dict: EventDict
) -> EventDict:
    """structlog processor that redacts sensitive values in-place."""
    for key in list(event_dict.keys()):
        if key.lower() in SENSITIVE_KEYS:
            event_dict[key] = "***REDACTED***"
    return event_dict


def configure_logging() -> None:
    """Wire up structlog. Idempotent — safe to call multiple times."""
    settings = get_settings()

    shared_processors: list[Processor] = [
        merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        _scrub_secrets,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    renderer: Processor = (
        structlog.processors.JSONRenderer()
        if settings.log_format == "json"
        else structlog.dev.ConsoleRenderer()
    )

    structlog.configure(
        processors=[*shared_processors, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, settings.log_level.upper(), logging.INFO)
        ),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=True,
    )
