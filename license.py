from dataclasses import dataclass

import licensing


@dataclass(frozen=True)
class LicenseStatus:
    configured: bool
    active: bool
    message: str


def get_status() -> LicenseStatus:
    session = licensing.read_license_session()
    if not session:
        return LicenseStatus(
            configured=True,
            active=False,
            message="No verified activation session. Login required.",
        )
    return LicenseStatus(
        configured=True,
        active=True,
        message=(
            "Verified lifetime developer license."
            if session.get("license_type") == "lifetime"
            else f"Verified session; expires {session.get('expires_at', 'unknown')}."
        ),
    )
