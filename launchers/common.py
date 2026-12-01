import os
import subprocess
import winreg
from pathlib import Path
from typing import Iterable, Optional, Tuple


def find_installed_executable(
    executable_name: str, default_paths: Iterable[Path]
) -> Optional[str]:
    for candidate in default_paths:
        if candidate.is_file():
            return str(candidate)
    return _find_in_app_paths(executable_name)


def _find_in_app_paths(executable_name: str) -> Optional[str]:
    if os.name != "nt":
        return None
    registry_locations = (
        (winreg.HKEY_CURRENT_USER, 0),
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
    )
    key_path = (
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
        + "\\"
        + executable_name
    )
    for hive, view in registry_locations:
        try:
            with winreg.OpenKey(hive, key_path, 0, winreg.KEY_READ | view) as key:
                executable, _ = winreg.QueryValueEx(key, None)
            path = Path(os.path.expandvars(executable.strip('"')))
            if path.is_file():
                return str(path)
        except OSError:
            continue
    return None


def start(executable: Optional[str], display_name: str) -> Tuple[bool, str]:
    if not executable:
        return False, f"{display_name} was not detected on this computer."
    try:
        subprocess.Popen([executable], cwd=str(Path(executable).parent))
    except OSError as error:
        return False, f"Could not start {display_name}: {error}"
    return True, f"Started {display_name}. Complete sign-in in its official window."
