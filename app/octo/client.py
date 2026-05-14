"""Synchronous HTTP client for the Octo Browser local API.

The Octo desktop application exposes a localhost-only HTTP server (default
port 58888). All operations here are idempotent where the semantics allow:
starting an already-running profile or stopping a stopped one resolves
instead of raising.

Note: Octo's response shape varies slightly across versions. The client is
intentionally defensive about envelope formats (some endpoints wrap payloads
in ``{"data": …}``) and the README's "Path to production" section flags this
as something to harden once the exact production version is pinned.
"""

from __future__ import annotations

from typing import Any

import httpx
import structlog
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.config import Settings
from app.exceptions import (
    OctoAuthError,
    OctoError,
    OctoProfileError,
    OctoUnavailableError,
)
from app.octo.models import ProfileStartResponse, ProfileStatus

log = structlog.get_logger(__name__)


class OctoClient:
    """Thin, typed wrapper around the Octo local HTTP API."""

    _TRANSIENT_EXCEPTIONS = (
        httpx.ConnectError,
        httpx.ReadTimeout,
        httpx.RemoteProtocolError,
    )
    _TIMEOUT = httpx.Timeout(10.0, connect=5.0)

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self._settings = settings
        headers = {"Accept": "application/json"}
        if settings.octo_api_token:
            headers["X-Octo-Api-Token"] = settings.octo_api_token
        self._client = client or httpx.Client(
            base_url=settings.octo_api_url,
            headers=headers,
            timeout=self._TIMEOUT,
        )

    # -- lifecycle ----------------------------------------------------------
    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> OctoClient:
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    # -- low-level transport -----------------------------------------------
    @retry(
        retry=retry_if_exception_type(_TRANSIENT_EXCEPTIONS),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=0.5, min=0.5, max=4),
        reraise=True,
    )
    def _raw_request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        return self._client.request(method, path, **kwargs)

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        log.debug("octo_request", method=method, path=path)
        try:
            response = self._raw_request(method, path, **kwargs)
        except self._TRANSIENT_EXCEPTIONS as exc:
            raise OctoUnavailableError(f"Octo API unreachable: {exc}") from exc
        if response.status_code == 401:
            raise OctoAuthError("Octo API rejected the supplied token")
        return response

    # -- public API --------------------------------------------------------
    def ping(self) -> bool:
        """Cheap reachability check. Returns True if Octo answered without 5xx."""
        try:
            resp = self._request("GET", "/profiles")
            return resp.status_code < 500
        except OctoError:
            return False

    def start_profile(self, uuid: str) -> ProfileStartResponse:
        """Start the profile and return its CDP websocket endpoint.

        If the profile is already running, the existing endpoint is returned
        rather than raising — this keeps the caller's lifecycle code simple.
        """
        log.info("profile_start_requested", profile_uuid=uuid)
        resp = self._request(
            "POST",
            "/profiles/start",
            json={"uuid": uuid, "headless": False, "debug_port": True},
        )

        if resp.status_code == 409:
            log.info("profile_already_running", profile_uuid=uuid)
            status = self.get_profile_status(uuid)
            if status.ws_endpoint:
                return ProfileStartResponse(uuid=uuid, ws_endpoint=status.ws_endpoint)
            raise OctoProfileError(
                f"Profile {uuid} reported running but no ws_endpoint available"
            )

        if resp.status_code >= 400:
            raise OctoProfileError(
                f"Failed to start profile {uuid}: "
                f"{resp.status_code} {resp.text[:200]}"
            )

        return _parse_start(resp.json())

    def stop_profile(self, uuid: str) -> None:
        """Stop the profile. Idempotent — already-stopped is not an error."""
        log.info("profile_stop_requested", profile_uuid=uuid)
        resp = self._request("POST", "/profiles/stop", json={"uuid": uuid})
        if resp.status_code in (200, 204, 404, 409):
            return
        if resp.status_code >= 400:
            raise OctoProfileError(
                f"Failed to stop profile {uuid}: "
                f"{resp.status_code} {resp.text[:200]}"
            )

    def get_profile_status(self, uuid: str) -> ProfileStatus:
        """Return the current state of the profile, or ``state='missing'`` if unknown."""
        resp = self._request("GET", f"/profiles/{uuid}")
        if resp.status_code == 404:
            return ProfileStatus(uuid=uuid, state="missing")
        if resp.status_code >= 400:
            raise OctoProfileError(
                f"Failed to read status for {uuid}: "
                f"{resp.status_code} {resp.text[:200]}"
            )
        return _parse_status(resp.json())


def _unwrap_envelope(data: Any) -> Any:
    if isinstance(data, dict) and "data" in data and isinstance(data["data"], dict):
        return data["data"]
    return data


def _parse_start(data: Any) -> ProfileStartResponse:
    payload = _unwrap_envelope(data)
    try:
        return ProfileStartResponse.model_validate(payload)
    except Exception as exc:
        raise OctoProfileError(f"Unexpected Octo start response: {data!r}") from exc


def _parse_status(data: Any) -> ProfileStatus:
    payload = _unwrap_envelope(data)
    try:
        return ProfileStatus.model_validate(payload)
    except Exception as exc:
        raise OctoProfileError(f"Unexpected Octo status response: {data!r}") from exc
