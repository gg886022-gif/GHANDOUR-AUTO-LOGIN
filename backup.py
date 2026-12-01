import json
import hashlib
import hmac
import shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, Any

import config


def create_backup(destination: str) -> str:
    destination_path = Path(destination).expanduser()
    if destination_path.exists() and destination_path.is_dir():
        raise ValueError("Choose a file name for the backup.")
    destination_path.parent.mkdir(parents=True, exist_ok=True)

    config.ensure_data_directories()
    account_data = json.loads(config.ACCOUNTS_FILE.read_text(encoding="utf-8"))
    credentials_data = (
        json.loads(config.CREDENTIALS_FILE.read_text(encoding="utf-8"))
        if config.CREDENTIALS_FILE.exists()
        else {}
    )
    settings_data = json.loads(config.SETTINGS_FILE.read_text(encoding="utf-8"))
    payload: Dict[str, Any] = {
        "format": "GHANDOUR_AUTO_LOGIN_BACKUP",
        "version": 1,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "accounts": account_data,
        "credentials": credentials_data,
        "settings": settings_data,
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    payload["sha256"] = hashlib.sha256(canonical).hexdigest()
    temporary = destination_path.with_suffix(destination_path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(destination_path)
    return str(destination_path)


def restore_backup(source: str) -> None:
    source_path = Path(source).expanduser()
    if not source_path.is_file():
        raise ValueError("The backup file was not found.")
    try:
        payload = json.loads(source_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as error:
        raise ValueError(f"The backup is not valid JSON: {error}") from error
    if not isinstance(payload, dict):
        raise ValueError("The backup content is invalid.")
    if payload.get("format") != "GHANDOUR_AUTO_LOGIN_BACKUP":
        raise ValueError("This is not a GHANDOUR AUTO LOGIN backup.")
    saved_hash = payload.pop("sha256", None)
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    expected_hash = hashlib.sha256(canonical).hexdigest()
    if not isinstance(saved_hash, str) or not hmac.compare_digest(saved_hash, expected_hash):
        raise ValueError("Backup integrity check failed.")
    accounts = payload.get("accounts")
    credentials = payload.get("credentials", {})
    settings = payload.get("settings")
    if not isinstance(accounts, dict) or not isinstance(settings, dict):
        raise ValueError("The backup does not contain valid configuration.")
    if not isinstance(credentials, dict):
        raise ValueError("The backup contains invalid credential data.")

    accounts_temp = config.ACCOUNTS_FILE.with_suffix(".restore.tmp")
    credentials_temp = config.CREDENTIALS_FILE.with_suffix(".restore.tmp")
    settings_temp = config.SETTINGS_FILE.with_suffix(".restore.tmp")
    accounts_temp.write_text(
        json.dumps(accounts, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    settings_temp.write_text(
        json.dumps(settings, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    accounts_temp.replace(config.ACCOUNTS_FILE)
    credentials_temp.write_text(
        json.dumps(credentials, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    credentials_temp.replace(config.CREDENTIALS_FILE)
    settings_temp.replace(config.SETTINGS_FILE)
