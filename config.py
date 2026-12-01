import ctypes
import os
import sys
from pathlib import Path

APP_NAME = "GHANDOUR AUTO LOGIN"
APP_VERSION = "1.2"


def _application_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


APP_ROOT = _application_root()
RESOURCE_ROOT = Path(
    getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)
)
DATA_DIR = APP_ROOT / "data"
LOG_DIR = APP_ROOT / "logs"
ACCOUNTS_FILE = DATA_DIR / "accounts.txt"
CREDENTIALS_FILE = DATA_DIR / "credentials.json"
CREDENTIALS_TEXT_FILE = Path(
    os.environ.get(
        "GHANDOUR_CREDENTIALS_TEXT_FILE",
        str(DATA_DIR / "credentials.txt"),
    )
)
SETTINGS_FILE = DATA_DIR / "settings.txt"
ACTIVITY_FILE = LOG_DIR / "activity.json"
BACKUP_DIR = DATA_DIR / "backups"


def ensure_data_directories() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if not ACCOUNTS_FILE.exists():
        ACCOUNTS_FILE.write_text(
            '{\n  "epic": [],\n  "steam": [],\n  "rockstar": [],\n  "riot": [],\n  "discord": []\n}\n',
            encoding="utf-8",
        )
    if not SETTINGS_FILE.exists():
        SETTINGS_FILE.write_text("{}\n", encoding="utf-8")


def usb_location_status() -> str:
    """Report the app drive and the removable-drive classification Windows gives it."""
    root = os.path.splitdrive(str(APP_ROOT))[0]
    if root:
        drive_root = f"{root}\\"
        if os.name == "nt":
            try:
                drive_type = ctypes.windll.kernel32.GetDriveTypeW(drive_root)
            except (AttributeError, OSError):
                drive_type = 0
            if drive_type == 2:
                return f"USB/removable drive detected: {drive_root}"
            return f"App drive: {drive_root} (not identified as removable by Windows)"
    return f"Application location: {APP_ROOT}"
