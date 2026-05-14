"""Facebook authentication helper.

The strongly preferred path is *reuse* of an existing session stored inside
the Octo profile (cookies, localStorage, fingerprint). Credentialed login is
a fallback for first-time use only — once a profile is signed in, subsequent
runs should never touch the password.

Interactive challenges (2FA, suspicious-login checkpoints) are detected and
surfaced as :class:`AuthenticationRequiredError` rather than being auto-solved.
"""

from __future__ import annotations

import structlog
from playwright.sync_api import Page, TimeoutError as PWTimeout

from app.config import Settings
from app.exceptions import AuthenticationRequiredError
from app.scraper import selectors

log = structlog.get_logger(__name__)

FB_HOME = "https://www.facebook.com/"


def ensure_authenticated(page: Page, settings: Settings) -> None:
    """Guarantee an authenticated Facebook session on ``page``.

    Steps:
      1. Navigate to facebook.com — if the user shell renders, we are done.
      2. Detect checkpoint / 2FA screens and raise.
      3. Fall back to credentialed login *only* if credentials are configured.
    """
    log.info("auth_check_start")
    page.goto(FB_HOME, wait_until="domcontentloaded")

    if _is_logged_in(page):
        log.info("auth_check_passed", method="existing_session")
        return

    if _hits_checkpoint(page):
        raise AuthenticationRequiredError(
            "Facebook is showing a checkpoint / 2FA screen — manual intervention required"
        )

    if not (settings.fb_email and settings.fb_password):
        raise AuthenticationRequiredError(
            "No active session and no FB credentials configured — "
            "log in once interactively via the Octo profile."
        )

    log.info("auth_fallback_login_start")
    page.fill(selectors.LOGIN_EMAIL_INPUT, settings.fb_email)
    page.fill(selectors.LOGIN_PASSWORD_INPUT, settings.fb_password)
    page.click(selectors.LOGIN_SUBMIT_BUTTON)

    try:
        page.wait_for_selector(selectors.LOGGED_IN_USER_MENU, timeout=15_000)
    except PWTimeout as exc:
        if _hits_checkpoint(page):
            raise AuthenticationRequiredError(
                "Facebook triggered a checkpoint after login"
            ) from exc
        raise AuthenticationRequiredError(
            "Login did not land on a logged-in shell within 15s"
        ) from exc

    log.info("auth_completed", method="credentials")


def _is_logged_in(page: Page) -> bool:
    try:
        page.wait_for_selector(selectors.LOGGED_IN_USER_MENU, timeout=3_000)
        return True
    except PWTimeout:
        return False


def _hits_checkpoint(page: Page) -> bool:
    for sel in (selectors.CHECKPOINT_MARKER, selectors.TWO_FACTOR_MARKER):
        try:
            if page.locator(sel).first.is_visible(timeout=1_000):
                return True
        except Exception:  # noqa: BLE001
            continue
    return False
