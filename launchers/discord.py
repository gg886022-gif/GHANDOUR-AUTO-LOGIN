import os
from pathlib import Path
from typing import Optional, Tuple

from launchers.common import find_installed_executable, start


def find_executable() -> Optional[str]:
    local_app_data = Path(os.environ.get("LOCALAPPDATA", ""))
    candidates = []
    app_dir = local_app_data / "Discord"
    if app_dir.is_dir():
        candidates.extend(sorted(app_dir.glob("app-*/Discord.exe"), reverse=True))
    executable = find_installed_executable("Discord.exe", candidates)
    if executable:
        return executable
    return find_installed_executable(
        "Update.exe",
        (app_dir / "Update.exe",),
    )


def launch() -> Tuple[bool, str]:
    executable = find_executable()
    if executable and executable.casefold().endswith("update.exe"):
        try:
            import subprocess
            subprocess.Popen([executable, "--processStart", "Discord.exe"], cwd=str(executable.parent))
            return True, "Started Discord."
        except OSError as error:
            return False, f"Could not start Discord: {error}"
    return start(executable, "Discord")
