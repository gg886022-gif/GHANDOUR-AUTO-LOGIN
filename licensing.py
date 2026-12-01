import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import config


APP_USERNAME = "GHANDOUR"
LICENSE_API_VERSION = "v1"


@dataclass(frozen=True)
class LicenseResult:
    valid: bool
    status: str
    message: str
    expires_at: str | None = None
    remaining_seconds: int = 0
    lifetime: bool = False


def _license_state_path() -> Path:
    return config.DATA_DIR / "license_session.json"


def get_license_api_base() -> str:
    try:
        import app_settings

        settings = app_settings.load()
        value = str(settings.get("license_api_url", "")).strip().rstrip("/")
        if value:
            return value
    except (ImportError, OSError, ValueError):
        pass
    return os.environ.get(
        "GHANDOUR_LICENSE_API_URL",
        "http://127.0.0.1:8095/api/v1",
    )


def validate_api_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https" and parsed.hostname:
        return True
    if parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost", "::1"):
        return True
    return False


def ensure_local_backend() -> bool:
    parsed = urllib.parse.urlparse(get_license_api_base())
    if parsed.scheme != "http" or parsed.hostname not in (
        "127.0.0.1",
        "localhost",
        "::1",
    ):
        return False
    try:
        import licensing_server

        port = parsed.port or 80
        if port != 8095:
            return False
        return licensing_server.start_local_server(
            "127.0.0.1",
            port,
        )
    except (ImportError, OSError, RuntimeError):
        return False


def get_license_website_url() -> str:
    try:
        import app_settings

        settings = app_settings.load()
        value = str(settings.get("license_website_url", "")).strip().rstrip("/")
        if value:
            return value
    except (ImportError, OSError, ValueError):
        pass
    return os.environ.get(
        "GHANDOUR_LICENSE_WEBSITE_URL",
        "http://127.0.0.1:8095",
    )


def _request_json(method: str, path: str, payload: dict[str, Any] | None = None, timeout: int = 12) -> dict[str, Any]:
    base = get_license_api_base()
    if not validate_api_url(base):
        return {
            "status": "network_error",
            "message": "The licensing endpoint must use HTTPS, except for local development.",
        }
    url = base + "/" + path.lstrip("/")
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "GHANDOUR-AUTO-LOGIN/1.2",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        try:
            data = json.loads(error.read().decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            data = {"status": "server_error", "message": "The licensing server returned an invalid response."}
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        return {
            "status": "network_error",
            "message": f"Could not reach the licensing server: {error}",
        }
    if not isinstance(data, dict):
        return {"status": "server_error", "message": "The licensing server returned invalid data."}
    return data


def validate_license(key: str) -> LicenseResult:
    normalized = normalize_key(key)
    if not normalized:
        return LicenseResult(False, "invalid", "Enter the activation key.")
    data = _request_json(
        "POST",
        "licenses/validate",
        {
            "username": APP_USERNAME,
            "key": normalized,
            "application_version": config.APP_VERSION,
        },
    )
    status = str(data.get("status", ""))
    if status == "active":
        lifetime = data.get("license_type") == "lifetime"
        expires_at = str(data.get("expires_at") or "")
        remaining = int(data.get("remaining_seconds") or 0)
        if not lifetime and (not expires_at or remaining <= 0):
            return LicenseResult(False, "invalid", "The server did not return a valid license expiration.")
        save_license_session(normalized, expires_at, lifetime=lifetime)
        return LicenseResult(
            True,
            "active",
            "Lifetime developer license verified." if lifetime else "License verified successfully.",
            expires_at or None,
            remaining,
            lifetime,
        )
    if status == "expired":
        clear_license_session()
        return LicenseResult(False, "expired", "This activation key has expired.")
    if status == "revoked":
        clear_license_session()
        return LicenseResult(False, "revoked", "This activation key has been revoked.")
    if status == "network_error":
        return LicenseResult(False, "network_error", str(data.get("message") or "Network unavailable."))
    clear_license_session()
    return LicenseResult(
        False,
        status or "invalid",
        str(data.get("message") or "The activation key is invalid."),
    )


def normalize_key(key: str) -> str:
    return "".join(ch for ch in str(key).upper() if ch.isalnum())


def save_license_session(key: str, expires_at: str, lifetime: bool = False) -> None:
    config.ensure_data_directories()
    state = {
        "key": normalize_key(key),
        "expires_at": expires_at,
        "license_type": "lifetime" if lifetime else "24h",
        "verified_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    path = _license_state_path()
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def read_license_session() -> dict[str, Any] | None:
    path = _license_state_path()
    if not path.exists():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(value, dict) or not value.get("key"):
        return None
    return value


def clear_license_session() -> None:
    try:
        _license_state_path().unlink(missing_ok=True)
    except OSError:
        pass


def verify_saved_session() -> LicenseResult:
    session = read_license_session()
    if not session:
        return LicenseResult(False, "missing", "No saved activation session.")
    return validate_license(str(session["key"]))

