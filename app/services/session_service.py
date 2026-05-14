"""Octo profile lifecycle, scoped to a single extraction run."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import structlog

from app.config import Settings
from app.exceptions import OctoProfileError
from app.octo.client import OctoClient

log = structlog.get_logger(__name__)


class SessionService:
    """Start a profile, yield its CDP websocket, guarantee stop on exit.

    Used as a context manager:

        with session_service.profile() as ws_endpoint:
            ...

    Both ends are idempotent — see :class:`OctoClient`.
    """

    def __init__(self, settings: Settings, octo_client: OctoClient) -> None:
        self._settings = settings
        self._octo = octo_client

    @contextmanager
    def profile(self) -> Iterator[str]:
        """Yield the ``ws_endpoint`` for the configured profile."""
        uuid = self._settings.octo_profile_uuid
        if not uuid:
            raise OctoProfileError("OCTO_PROFILE_UUID is not configured")

        log.info("session_start", profile_uuid=uuid)
        started = self._octo.start_profile(uuid)
        try:
            yield started.ws_endpoint
        finally:
            log.info("session_stop", profile_uuid=uuid)
            try:
                self._octo.stop_profile(uuid)
            except OctoProfileError as exc:
                # Never mask the inner exception path — just record the stop failure.
                log.warning("session_stop_failed", error=str(exc))
