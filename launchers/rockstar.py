import os
from pathlib import Path
from typing import Optional, Tuple

from launchers.common import find_installed_executable, start


def find_executable() -> Optional[str]:
    program_files = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
    program_files_86 = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    return find_installed_executable(
        "Launcher.exe",
        (
            program_files / "Rockstar Games/Launcher/Launcher.exe",
            program_files_86 / "Rockstar Games/Launcher/Launcher.exe",
            local / "Rockstar Games/Launcher/Launcher.exe",
        ),
    )


def launch() -> Tuple[bool, str]:
    return start(find_executable(), "Rockstar Games Launcher")
