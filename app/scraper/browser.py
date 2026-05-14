"""Playwright CDP attach helper.

Octo Browser owns the actual browser process. We connect over CDP, pick up
the existing context (which already holds cookies, fingerprint, and proxy
configuration), do our work on a page, then detach. We never call ``close()``
on the browser itself — that would kill the profile out from under Octo.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import structlog
from playwright.sync_api import Page, sync_playwright

from app.exceptions import ScraperError

log = structlog.get_logger(__name__)


@contextmanager
def cdp_page(ws_endpoint: str) -> Iterator[Page]:
    """Attach to a running browser via CDP and yield its primary page.

    On exit the Playwright client disconnects from CDP; the browser process
    keeps running under Octo's control.
    """
    with sync_playwright() as pw:
        log.info("cdp_connect_attempt", ws_endpoint=_redact_ws(ws_endpoint))
        browser = pw.chromium.connect_over_cdp(ws_endpoint)
        try:
            if not browser.contexts:
                raise ScraperError("Connected to browser but no contexts present")

            context = browser.contexts[0]
            page = context.pages[0] if context.pages else context.new_page()
            log.info(
                "cdp_connected",
                contexts=len(browser.contexts),
                pages=len(context.pages) or 1,
            )
            yield page
        finally:
            # Playwright's browser.close() over a CDP-attached connection
            # detaches the client; it does not terminate the remote browser.
            try:
                browser.close()
            except Exception as exc:  # noqa: BLE001
                log.warning("cdp_disconnect_warning", error=str(exc))


def _redact_ws(ws: str) -> str:
    """ws_endpoints embed a per-session token; log only the host:port."""
    if "://" not in ws:
        return "<invalid-ws>"
    scheme, rest = ws.split("://", 1)
    host = rest.split("/", 1)[0]
    return f"{scheme}://{host}/<redacted>"
