"""FastAPI application entrypoint.

Wires up logging, the database, the exception-to-HTTP mapping, and registers
a SIGTERM/SIGINT handler that asks Octo to stop the configured profile on
shutdown so we do not leak browser processes.
"""

from __future__ import annotations

import signal
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.config import get_settings
from app.exceptions import (
    AuthenticationRequiredError,
    ConfigError,
    ExtractionTimeoutError,
    OctoAuthError,
    OctoProfileError,
    OctoUnavailableError,
    PageStructureChangedError,
    PocError,
    ScraperError,
)
from app.logging_config import configure_logging
from app.models.db import init_db
from app.octo.client import OctoClient

log = structlog.get_logger(__name__)


# Order matters: more specific subclasses come first. The lookup walks the
# MRO of the raised exception, so subclasses inherit a parent's status if no
# more specific mapping is set.
_EXC_TO_STATUS: dict[type[PocError], int] = {
    ConfigError: 500,
    OctoUnavailableError: 503,
    OctoAuthError: 401,
    OctoProfileError: 502,
    AuthenticationRequiredError: 409,  # interactive credential required
    PageStructureChangedError: 502,    # upstream UI changed
    ExtractionTimeoutError: 504,
    ScraperError: 500,
    PocError: 500,
}


def _status_for(exc: PocError) -> int:
    for cls in type(exc).__mro__:
        if cls in _EXC_TO_STATUS:
            return _EXC_TO_STATUS[cls]
    return 500


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    init_db()
    settings = get_settings()
    log.info(
        "app_startup",
        octo_api_url=settings.octo_api_url,
        profile_uuid=settings.octo_profile_uuid,
    )

    _install_signal_handlers()

    try:
        yield
    finally:
        log.info("app_shutdown")
        _stop_profile_best_effort()


def _install_signal_handlers() -> None:
    """Install handlers that stop the configured profile on SIGTERM/SIGINT.

    Signals can only be wired on the main thread. When Uvicorn runs us under
    its reloader, we may not be on the main thread — in that case the install
    silently no-ops and uvicorn's own shutdown will trigger the lifespan exit.
    """
    def _on_signal(*_: Any) -> None:
        log.warning("signal_received_stopping_profile")
        _stop_profile_best_effort()
        # Re-raise default behaviour so uvicorn can also tear down cleanly.
        raise SystemExit(0)

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _on_signal)
        except ValueError:
            pass


def _stop_profile_best_effort() -> None:
    settings = get_settings()
    if not settings.octo_profile_uuid:
        return
    try:
        with OctoClient(settings) as octo:
            octo.stop_profile(settings.octo_profile_uuid)
    except Exception as exc:  # noqa: BLE001
        log.warning("graceful_profile_stop_failed", error=str(exc))


def create_app() -> FastAPI:
    app = FastAPI(
        title="Facebook Ads Manager Extraction PoC",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.include_router(router)

    @app.exception_handler(PocError)
    async def _poc_handler(_: Request, exc: PocError) -> JSONResponse:
        return JSONResponse(
            status_code=_status_for(exc),
            content={"error_type": type(exc).__name__, "detail": str(exc)},
        )

    return app


app = create_app()
