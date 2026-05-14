"""Typed exception hierarchy.

The API layer maps these to HTTP status codes in a single handler so route
functions can raise domain errors directly instead of plumbing status codes.
"""

from __future__ import annotations


class PocError(Exception):
    """Base for every custom error this package raises."""


# --- Configuration -----------------------------------------------------------
class ConfigError(PocError):
    """Configuration is missing or invalid."""


# --- Octo Browser ------------------------------------------------------------
class OctoError(PocError):
    """Base for failures interacting with the Octo Browser local API."""


class OctoUnavailableError(OctoError):
    """Octo Browser local API cannot be reached (process down, wrong port)."""


class OctoProfileError(OctoError):
    """Octo accepted the request but failed to start/stop/inspect the profile."""


class OctoAuthError(OctoError):
    """Octo rejected the supplied API token."""


# --- Scraping ----------------------------------------------------------------
class ScraperError(PocError):
    """Base for scraping / automation failures."""


class AuthenticationRequiredError(ScraperError):
    """Facebook needs an interactive credential — 2FA, checkpoint, etc."""


class PageStructureChangedError(ScraperError):
    """A selector did not match — Facebook likely changed the DOM."""


class ExtractionTimeoutError(ScraperError):
    """The extraction exceeded the configured hard timeout."""
