import hashlib
import json
import os
import secrets
import sqlite3
import sys
import threading
import urllib.parse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import config

SERVER_HOST = os.environ.get("GHANDOUR_HOST", "127.0.0.1")
SERVER_PORT = int(os.environ.get("GHANDOUR_PORT", "8095"))
ROOT = config.APP_ROOT
RESOURCE_ROOT = Path(getattr(sys, "_MEIPASS", ROOT))
WEBSITE_ROOT = (
    RESOURCE_ROOT / "licensing_website"
    if (RESOURCE_ROOT / "licensing_website").exists()
    else ROOT / "licensing_website"
)
DATABASE_PATH = ROOT / "data" / "ghandour_license.sqlite3"
REWARD_CALLBACK_SECRET = os.environ.get("GHANDOUR_REWARD_CALLBACK_SECRET", "")
ADMIN_USERNAME = os.environ.get("GHANDOUR_ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("GHANDOUR_ADMIN_PASSWORD", "")
ADMIN_SESSION_SECRET = os.environ.get(
    "GHANDOUR_ADMIN_SESSION_SECRET",
    secrets.token_hex(32),
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def database() -> sqlite3.Connection:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database() -> None:
    with database() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS licenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key_value TEXT UNIQUE NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                license_type TEXT NOT NULL DEFAULT '24h',
                revoked_at TEXT,
                activation_count INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS reward_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transaction_id TEXT UNIQUE NOT NULL,
                provider TEXT NOT NULL,
                status TEXT NOT NULL,
                reward_granted INTEGER NOT NULL DEFAULT 0,
                license_key TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS promotional_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                destination_url TEXT NOT NULL,
                task_type TEXT NOT NULL,
                verification_method TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS admin_sessions (
                token_hash TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                details TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS license_activations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key_value TEXT NOT NULL,
                application_version TEXT,
                username TEXT,
                activated_at TEXT NOT NULL
            );
            """
        )
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(licenses)")
        }
        if "license_type" not in columns:
            connection.execute(
                "ALTER TABLE licenses ADD COLUMN license_type TEXT NOT NULL DEFAULT '24h'"
            )


def generate_key() -> str:
    while True:
        raw = secrets.token_hex(12).upper()
        key = "-".join(raw[index:index + 4] for index in range(0, 24, 4))
        with database() as connection:
            exists = connection.execute(
                "SELECT 1 FROM licenses WHERE key_value=?",
                (key,),
            ).fetchone()
        if not exists:
            return key


def normalize_key(key: str) -> str:
    return "".join(ch for ch in str(key).upper() if ch.isalnum())


def formatted_key(key: str) -> str:
    normalized = normalize_key(key)
    return "-".join(normalized[index:index + 4] for index in range(0, len(normalized), 4))


def parse_iso(value: str) -> datetime | None:
    try:
        if value.endswith("Z"):
            value = value[:-1] + "+00:00"
        return datetime.fromisoformat(value).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def grant_verified_license(transaction_id: str) -> dict[str, Any]:
    normalized = normalize_key(transaction_id)
    if len(normalized) < 8:
        return {"status": "verification_failed", "message": "Invalid verification transaction."}
    with database() as connection:
        existing = connection.execute(
            "SELECT * FROM reward_transactions WHERE transaction_id=?",
            (transaction_id,),
        ).fetchone()
        if existing:
            if existing["reward_granted"]:
                return {
                    "status": "duplicate",
                    "message": "This reward transaction was already processed.",
                }
            return {"status": "verification_failed", "message": "The reward callback was not verified."}

        key = generate_key()
        created = utc_now()
        expires = created + timedelta(hours=24)
        connection.execute(
            "INSERT INTO licenses(key_value,status,created_at,expires_at) VALUES(?,?,?,?)",
            (key, "active", iso(created), iso(expires)),
        )
        connection.execute(
            "INSERT INTO reward_transactions(transaction_id,provider,status,reward_granted,license_key,created_at) "
            "VALUES(?,?,?,?,?,?)",
            (transaction_id, "reward_provider", "verified", 1, key, iso(created)),
        )
        connection.execute(
            "INSERT INTO audit_logs(action,details,created_at) VALUES(?,?,?)",
            ("license_issued", f"Key issued for verified transaction {transaction_id}", iso(created)),
        )
    return {
        "status": "active",
        "license_type": "24h",
        "key": key,
        "created_at": iso(created),
        "expires_at": iso(expires),
        "remaining_seconds": 86400,
    }


def issue_lifetime_developer_license() -> dict[str, Any]:
    with database() as connection:
        existing = connection.execute(
            "SELECT key_value,created_at FROM licenses "
            "WHERE license_type='lifetime' AND status='active' ORDER BY id LIMIT 1"
        ).fetchone()
        if existing:
            return {
                "status": "active",
                "license_type": "lifetime",
                "key": existing["key_value"],
                "created_at": existing["created_at"],
            }

    key = generate_key()
    created = utc_now()
    # Legacy schemas require expires_at; lifetime policy ignores this sentinel.
    expires = "9999-12-31T23:59:59Z"
    with database() as connection:
        connection.execute(
            "INSERT INTO licenses(key_value,status,created_at,expires_at,license_type) "
            "VALUES(?,?,?,?,?)",
            (key, "active", iso(created), expires, "lifetime"),
        )
        connection.execute(
            "INSERT INTO audit_logs(action,details,created_at) VALUES(?,?,?)",
            ("developer_license_issued", "Lifetime developer license generated", iso(created)),
        )
    return {
        "status": "active",
        "license_type": "lifetime",
        "key": key,
        "created_at": iso(created),
    }


def expire_old_licenses() -> None:
    now = iso(utc_now())
    with database() as connection:
        connection.execute(
            "UPDATE licenses SET status='expired' "
            "WHERE status='active' AND license_type!='lifetime' AND expires_at<=?",
            (now,),
        )


def validate_license(payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    expire_old_licenses()
    key = formatted_key(str(payload.get("key") or ""))
    if len(normalize_key(key)) != 24:
        return {"status": "invalid", "message": "The activation key is invalid."}, 400
    with database() as connection:
        license_row = connection.execute(
            "SELECT * FROM licenses WHERE key_value=?",
            (key,),
        ).fetchone()
    if not license_row:
        return {"status": "invalid", "message": "The activation key is invalid."}, 404
    if license_row["status"] == "revoked":
        return {"status": "revoked", "message": "The activation key has been revoked."}, 403
    if license_row["license_type"] == "lifetime":
        with database() as connection:
            connection.execute(
                "UPDATE licenses SET activation_count=activation_count+1 WHERE key_value=?",
                (key,),
            )
            connection.execute(
                "INSERT INTO license_activations(key_value,application_version,username,activated_at) "
                "VALUES(?,?,?,?)",
                (
                    key,
                    str(payload.get("application_version") or ""),
                    str(payload.get("username") or ""),
                    iso(utc_now()),
                ),
            )
        return {
            "status": "active",
            "license_type": "lifetime",
            "expires_at": None,
            "remaining_seconds": 0,
        }, 200
    expires = parse_iso(license_row["expires_at"])
    if not expires:
        return {"status": "invalid", "message": "The license expiration is invalid."}, 400
    remaining = int((expires - utc_now()).total_seconds())
    if license_row["status"] == "expired" or remaining <= 0:
        with database() as connection:
            connection.execute(
                "UPDATE licenses SET status='expired' WHERE key_value=?",
                (key,),
            )
        return {"status": "expired", "message": "This activation key has expired."}, 410
    with database() as connection:
        connection.execute(
            "UPDATE licenses SET activation_count=activation_count+1 WHERE key_value=?",
            (key,),
        )
        connection.execute(
            "INSERT INTO license_activations(key_value,application_version,username,activated_at) "
            "VALUES(?,?,?,?)",
            (
                key,
                str(payload.get("application_version") or ""),
                str(payload.get("username") or ""),
                iso(utc_now()),
            ),
        )
    return {
        "status": "active",
        "expires_at": license_row["expires_at"],
        "remaining_seconds": remaining,
    }, 200


def admin_login(password: str) -> str | None:
    if not ADMIN_PASSWORD or not secrets.compare_digest(password, ADMIN_PASSWORD):
        return None
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    now = utc_now()
    expires = now + timedelta(hours=8)
    with database() as connection:
        connection.execute(
            "INSERT INTO admin_sessions(token_hash,created_at,expires_at) VALUES(?,?,?)",
            (token_hash, iso(now), iso(expires)),
        )
    return token


def admin_authorized(headers: dict[str, str]) -> bool:
    cookie = headers.get("Cookie", "")
    token = ""
    for item in cookie.split(";"):
        name, separator, value = item.strip().partition("=")
        if separator and name == "ghandour_admin":
            token = value
            break
    if not token:
        return False
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    with database() as connection:
        row = connection.execute(
            "SELECT expires_at FROM admin_sessions WHERE token_hash=?",
            (token_hash,),
        ).fetchone()
    if not row:
        return False
    expires = parse_iso(row["expires_at"])
    return bool(expires and expires > utc_now())


def revoke_license(key: str) -> bool:
    formatted = formatted_key(key)
    with database() as connection:
        cursor = connection.execute(
            "UPDATE licenses SET status='revoked',revoked_at=? WHERE key_value=?",
            (iso(utc_now()), formatted),
        )
        connection.execute(
            "INSERT INTO audit_logs(action,details,created_at) VALUES(?,?,?)",
            ("license_revoked", f"Key {formatted} revoked", iso(utc_now())),
        )
    return cursor.rowcount > 0


def read_json(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    try:
        length = int(handler.headers.get("Content-Length", "0"))
        data = handler.rfile.read(length).decode("utf-8")
        value = json.loads(data or "{}")
        return value if isinstance(value, dict) else {}
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return {}


class LicensingServerHandler(BaseHTTPRequestHandler):
    server_version = "GhandourLicensing/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        with (ROOT / "logs").joinpath("licensing_server.log").open("a", encoding="utf-8") as log:
            log.write((format % args) + "\n")

    def send_json(self, status: int, payload: dict[str, Any], extra_headers: list[tuple[str, str]] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for name, value in extra_headers:
                self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def send_html(self, status: int, body: str, extra_headers: list[tuple[str, str]] | None = None) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for name, value in extra_headers:
                self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/language.js":
            script_path = WEBSITE_ROOT / "language.js"
            if not script_path.exists():
                self.send_json(404, {"status": "not_found"})
                return
            data = script_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)
        elif path in ("/logo.png", "/assets/logo.png"):
            logo_path = ROOT / "logo.png"
            if not logo_path.exists():
                self.send_json(404, {"status": "not_found"})
                return
            data = logo_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Cache-Control", "public, max-age=3600")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif path in ("/", "/faq", "/support"):
            file_name = "index.html" if path == "/" else "faq.html"
            file_path = WEBSITE_ROOT / file_name
            if file_path.exists():
                self.send_html(200, file_path.read_text(encoding="utf-8"))
            else:
                self.send_html(404, "<h1>Page unavailable</h1>")
        elif path in ("/get-key", "/activation"):
            file_path = WEBSITE_ROOT / "get-key.html"
            if file_path.exists():
                self.send_html(200, file_path.read_text(encoding="utf-8"))
            else:
                self.send_html(404, "<h1>Page unavailable</h1>")
        elif path == "/follow-confirmation":
            file_path = WEBSITE_ROOT / "follow-confirmation.html"
            if file_path.exists():
                self.send_html(200, file_path.read_text(encoding="utf-8"))
            else:
                self.send_html(404, "<h1>Page unavailable</h1>")
        elif path == "/admin":
            if not admin_authorized(dict(self.headers.items())):
                file_path = WEBSITE_ROOT / "admin-login.html"
                body = file_path.read_text(encoding="utf-8") if file_path.exists() else "<h1>Admin login unavailable</h1>"
                self.send_html(200, body)
            else:
                file_path = WEBSITE_ROOT / "admin.html"
                body = file_path.read_text(encoding="utf-8") if file_path.exists() else "<h1>Admin unavailable</h1>"
                self.send_html(200, body)
        elif path == "/api/v1/admin/licenses":
            if not admin_authorized(dict(self.headers.items())):
                self.send_json(401, {"status": "unauthorized", "message": "Administrator authentication required."})
                return
            expire_old_licenses()
            with database() as connection:
                licenses = [dict(row) for row in connection.execute("SELECT * FROM licenses ORDER BY id DESC LIMIT 500")]
                transactions = [dict(row) for row in connection.execute("SELECT * FROM reward_transactions ORDER BY id DESC LIMIT 100")]
            self.send_json(200, {"licenses": licenses, "transactions": transactions})
        elif path == "/api/v1/admin/stats":
            if not admin_authorized(dict(self.headers.items())):
                self.send_json(401, {"status": "unauthorized", "message": "Administrator authentication required."})
                return
            expire_old_licenses()
            with database() as connection:
                stats = {
                    "total": connection.execute("SELECT COUNT(*) FROM licenses").fetchone()[0],
                    "active": connection.execute("SELECT COUNT(*) FROM licenses WHERE status='active'").fetchone()[0],
                    "expired": connection.execute("SELECT COUNT(*) FROM licenses WHERE status='expired'").fetchone()[0],
                    "revoked": connection.execute("SELECT COUNT(*) FROM licenses WHERE status='revoked'").fetchone()[0],
                    "rewards": connection.execute("SELECT COUNT(*) FROM reward_transactions WHERE reward_granted=1").fetchone()[0],
                }
            self.send_json(200, stats)
        elif path == "/health":
            self.send_json(200, {"status": "ok", "server_time": iso(utc_now())})
        else:
            self.send_json(404, {"status": "not_found", "message": "Endpoint not found."})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        payload = read_json(self)
        if path == "/api/v1/licenses/validate":
            result, status = validate_license(payload)
            self.send_json(status, result)
        elif path == "/api/v1/rewards/verified":
            if not REWARD_CALLBACK_SECRET:
                self.send_json(
                    503,
                    {
                        "status": "reward_provider_unavailable",
                        "message": "No verified reward provider is configured.",
                    },
                )
                return
            supplied_secret = self.headers.get("X-Ghandour-Reward-Token", "")
            if not secrets.compare_digest(
                supplied_secret,
                REWARD_CALLBACK_SECRET,
            ):
                self.send_json(
                    401,
                    {"status": "unauthorized", "message": "Reward callback authentication failed."},
                )
                return
            transaction_id = str(payload.get("transaction_id") or "")
            result = grant_verified_license(transaction_id)
            status = 200 if result["status"] in ("active",) else (409 if result["status"] == "duplicate" else 400)
            self.send_json(status, result)
        elif path == "/api/v1/admin/login":
            token = admin_login(str(payload.get("password") or ""))
            if not token:
                self.send_json(401, {"status": "unauthorized", "message": "Invalid administrator credentials."})
                return
            self.send_json(
                200,
                {"status": "authorized"},
                [("Set-Cookie", f"ghandour_admin={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800")],
            )
        elif path == "/api/v1/admin/licenses/revoke":
            if not admin_authorized(dict(self.headers.items())):
                self.send_json(401, {"status": "unauthorized", "message": "Administrator authentication required."})
                return
            revoked = revoke_license(str(payload.get("key") or ""))
            self.send_json(
                200 if revoked else 404,
                {"status": "revoked" if revoked else "not_found", "key": str(payload.get("key") or "")},
            )
        else:
            self.send_json(404, {"status": "not_found", "message": "Endpoint not found."})


def main() -> None:
    initialize_database()
    (ROOT / "logs").mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((SERVER_HOST, SERVER_PORT), LicensingServerHandler)
    print(f"GHANDOUR licensing server listening on http://{SERVER_HOST}:{SERVER_PORT}")
    server.serve_forever()


_LOCAL_SERVER: ThreadingHTTPServer | None = None


def start_local_server(host: str = "127.0.0.1", port: int = 8095) -> bool:
    global _LOCAL_SERVER
    if _LOCAL_SERVER is not None:
        return True
    initialize_database()
    (ROOT / "logs").mkdir(parents=True, exist_ok=True)
    try:
        server = ThreadingHTTPServer((host, port), LicensingServerHandler)
    except OSError:
        return False
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, name="GhandourLicensing", daemon=True)
    thread.start()
    _LOCAL_SERVER = server
    return True


if __name__ == "__main__":
    main()
