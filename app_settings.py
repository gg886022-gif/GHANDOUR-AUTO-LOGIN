import json
from pathlib import Path
from typing import Dict, Any

import config


DEFAULTS: Dict[str, Any] = {
    "theme": "dark",
    "accent": "#8B5CF6",
    "auto_close_on_usb_removal": True,
    "usb_auto_start": True,
    "start_with_windows": False,
    "notifications": True,
    "startup_behavior": "open",
    "logging": "standard",
    "version": "1.2",
    "license_api_url": "",
    "license_website_url": "",
}


def load() -> Dict[str, Any]:
    config.ensure_data_directories()
    try:
        value = json.loads(config.SETTINGS_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return DEFAULTS.copy()
    if not isinstance(value, dict):
        return DEFAULTS.copy()
    result = DEFAULTS.copy()
    result.update(value)
    return result


def save(settings: Dict[str, Any]) -> None:
    config.ensure_data_directories()
    allowed = DEFAULTS.keys()
    sanitized = {key: settings[key] for key in allowed if key in settings}
    temporary = config.SETTINGS_FILE.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(sanitized, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(config.SETTINGS_FILE)
