import json
from datetime import datetime
from typing import Iterable, Dict, Any

import config


def record(event_type: str, message: str, details: str = "") -> None:
    config.ensure_data_directories()
    events = list_events()
    events.append({
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
        "type": str(event_type).strip().lower(),
        "message": str(message).strip(),
        "details": str(details).strip(),
    })
    events = events[-1000:]
    temporary = config.ACTIVITY_FILE.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(events, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(config.ACTIVITY_FILE)


def list_events() -> list[Dict[str, str]]:
    config.ensure_data_directories()
    if not config.ACTIVITY_FILE.exists():
        return []
    try:
        value = json.loads(config.ACTIVITY_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    return value if isinstance(value, list) else []


def clear() -> None:
    config.ensure_data_directories()
    temporary = config.ACTIVITY_FILE.with_suffix(".tmp")
    temporary.write_text("[]\n", encoding="utf-8")
    temporary.replace(config.ACTIVITY_FILE)
