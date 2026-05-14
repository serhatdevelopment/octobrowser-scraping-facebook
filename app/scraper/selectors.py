"""Centralised DOM selectors for Facebook + Ads Manager.

Single source of truth. When Facebook ships a UI change, only this module
should need to be updated; the rest of the scraper consumes named constants.

Each column accessor is a *tuple* of selectors, tried in order. This lets us
ride out small DOM tweaks (renamed test-id, swapped tag) without redeploying.
"""

from __future__ import annotations

# --- Auth / session indicators ----------------------------------------------
LOGGED_IN_USER_MENU = '[aria-label="Your profile"], [data-pagelet="LeftRail"]'
LOGIN_EMAIL_INPUT = 'input[name="email"]'
LOGIN_PASSWORD_INPUT = 'input[name="pass"]'
LOGIN_SUBMIT_BUTTON = 'button[name="login"]'

CHECKPOINT_MARKER = 'form[action*="checkpoint"], div:has-text("We need to confirm")'
TWO_FACTOR_MARKER = 'input[name="approvals_code"], div:has-text("two-factor")'

# --- Ads Manager ------------------------------------------------------------
ADS_MANAGER_URL = "https://www.facebook.com/adsmanager/manage/campaigns"

CAMPAIGNS_TABLE = '[data-testid="ads-manager-table"], [role="grid"]'
CAMPAIGN_ROW = '[role="row"][data-testid*="campaign"], [role="row"][data-row-index]'

# Column-level selectors. Keys MUST match the field names on
# ``app.scraper.ads_manager.CampaignMetrics`` minus the ``raw`` field —
# tests/test_selectors.py enforces that alignment.
COLUMN_SELECTORS: dict[str, tuple[str, ...]] = {
    "campaign_name": (
        '[data-testid="campaign-name"]',
        '[data-testid*="name"] a',
        'a[role="link"]',
    ),
    "status": (
        '[data-testid="campaign-status"]',
        '[aria-label*="status" i]',
    ),
    "results": (
        '[data-testid="results"]',
        '[aria-label*="results" i]',
    ),
    "reach": (
        '[data-testid="reach"]',
        '[aria-label*="reach" i]',
    ),
    "impressions": (
        '[data-testid="impressions"]',
        '[aria-label*="impressions" i]',
    ),
    "cost_per_result": (
        '[data-testid="cost-per-result"]',
        '[aria-label*="cost per result" i]',
    ),
    "amount_spent": (
        '[data-testid="amount-spent"]',
        '[aria-label*="amount spent" i]',
    ),
    "ends": (
        '[data-testid="ends"]',
        '[aria-label*="ends" i]',
    ),
}
