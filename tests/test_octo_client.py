"""Unit tests for the Octo Browser HTTP client.

All network calls are mocked with respx; nothing actually contacts Octo.
"""

from __future__ import annotations

import httpx
import pytest
import respx

from app.config import Settings
from app.exceptions import OctoAuthError, OctoProfileError, OctoUnavailableError
from app.octo.client import OctoClient


def _settings() -> Settings:
    return Settings(
        octo_api_url="http://localhost:58888/api",
        octo_api_token="test-token",
        octo_profile_uuid="abc-123",
        _env_file=None,  # type: ignore[arg-type]
    )


@respx.mock
def test_start_profile_returns_ws_endpoint() -> None:
    respx.post("http://localhost:58888/api/profiles/start").mock(
        return_value=httpx.Response(
            200,
            json={
                "uuid": "abc-123",
                "ws_endpoint": "ws://127.0.0.1:9222/devtools/browser/x",
            },
        )
    )
    with OctoClient(_settings()) as octo:
        result = octo.start_profile("abc-123")
    assert result.ws_endpoint.startswith("ws://")
    assert result.uuid == "abc-123"


@respx.mock
def test_start_profile_handles_already_running() -> None:
    respx.post("http://localhost:58888/api/profiles/start").mock(
        return_value=httpx.Response(409, json={"error": "already_running"})
    )
    respx.get("http://localhost:58888/api/profiles/abc-123").mock(
        return_value=httpx.Response(
            200,
            json={
                "uuid": "abc-123",
                "state": "running",
                "ws_endpoint": "ws://127.0.0.1:9222/devtools/browser/y",
            },
        )
    )
    with OctoClient(_settings()) as octo:
        result = octo.start_profile("abc-123")
    assert result.ws_endpoint.endswith("/devtools/browser/y")


@respx.mock
def test_start_profile_invalid_response_raises_profile_error() -> None:
    respx.post("http://localhost:58888/api/profiles/start").mock(
        return_value=httpx.Response(200, json={"unexpected": "shape"})
    )
    with OctoClient(_settings()) as octo, pytest.raises(OctoProfileError):
        octo.start_profile("abc-123")


@respx.mock
def test_stop_profile_is_idempotent_on_404() -> None:
    respx.post("http://localhost:58888/api/profiles/stop").mock(
        return_value=httpx.Response(404)
    )
    with OctoClient(_settings()) as octo:
        octo.stop_profile("abc-123")  # must not raise


@respx.mock
def test_stop_profile_propagates_server_error() -> None:
    respx.post("http://localhost:58888/api/profiles/stop").mock(
        return_value=httpx.Response(500, text="boom")
    )
    with OctoClient(_settings()) as octo, pytest.raises(OctoProfileError):
        octo.stop_profile("abc-123")


@respx.mock
def test_unauthorised_raises_auth_error() -> None:
    respx.post("http://localhost:58888/api/profiles/start").mock(
        return_value=httpx.Response(401)
    )
    with OctoClient(_settings()) as octo, pytest.raises(OctoAuthError):
        octo.start_profile("abc-123")


@respx.mock
def test_connection_error_raises_unavailable() -> None:
    respx.post("http://localhost:58888/api/profiles/start").mock(
        side_effect=httpx.ConnectError("connection refused")
    )
    with OctoClient(_settings()) as octo, pytest.raises(OctoUnavailableError):
        octo.start_profile("abc-123")


@respx.mock
def test_ping_returns_false_when_unreachable() -> None:
    respx.get("http://localhost:58888/api/profiles").mock(
        side_effect=httpx.ConnectError("nope")
    )
    with OctoClient(_settings()) as octo:
        assert octo.ping() is False


@respx.mock
def test_ping_returns_true_on_success() -> None:
    respx.get("http://localhost:58888/api/profiles").mock(
        return_value=httpx.Response(200, json=[])
    )
    with OctoClient(_settings()) as octo:
        assert octo.ping() is True


@respx.mock
def test_token_header_is_sent_when_configured() -> None:
    route = respx.get("http://localhost:58888/api/profiles").mock(
        return_value=httpx.Response(200, json=[])
    )
    with OctoClient(_settings()) as octo:
        octo.ping()
    assert route.calls.last.request.headers.get("X-Octo-Api-Token") == "test-token"
