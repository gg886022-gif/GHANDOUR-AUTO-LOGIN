import os
from pathlib import Path
from typing import Optional, Tuple

from launchers.common import find_installed_executable, start


def find_executable() -> Optional[str]:
    program_files = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
    program_files_64 = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
    return find_installed_executable(
        "steam.exe",
        (program_files / "Steam/steam.exe", program_files_64 / "Steam/steam.exe"),
    )


def launch() -> Tuple[bool, str]:
    return start(find_executable(), "Steam")
