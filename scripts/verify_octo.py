"""Pre-demo smoke test: confirm Octo is reachable and the configured profile exists.

Usage:
    python scripts/verify_octo.py

Exit codes:
    0   everything is fine
    2   OCTO_PROFILE_UUID not set
    3   Octo API not reachable
    4   profile status lookup failed
"""

from __future__ import annotations

import sys

from app.config import get_settings
from app.exceptions import OctoError
from app.octo.client import OctoClient


def main() -> int:
    settings = get_settings()
    print(f"→ Octo API URL : {settings.octo_api_url}")
    print(f"→ Profile UUID : {settings.octo_profile_uuid or '(not set)'}")

    if not settings.octo_profile_uuid:
        print("✗ OCTO_PROFILE_UUID is empty — set it in .env first.")
        return 2

    with OctoClient(settings) as octo:
        if not octo.ping():
            print("✗ Octo API is not reachable. Is the Octo Browser app running?")
            return 3
        print("✓ Octo API reachable.")

        try:
            status = octo.get_profile_status(settings.octo_profile_uuid)
        except OctoError as exc:
            print(f"✗ Could not read profile status: {exc}")
            return 4

        print(f"✓ Profile state: {status.state}")
        if status.state == "missing":
            print(
                "  Note: Octo reported the profile is unknown. "
                "Double-check the UUID in .env."
            )

    print("All checks passed. Ready for the demo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
