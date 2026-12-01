import os
from pathlib import Path
from typing import Optional, Tuple

from launchers.common import find_installed_executable, start


def find_executable() -> Optional[str]:
    program_files = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
    program_files_86 = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
    return find_installed_executable(
        "RiotClientServices.exe",
        (
            Path(r"C:\Riot Games") / "Riot Client/RiotClientServices.exe",
            program_files / "Riot Games/Riot Client/RiotClientServices.exe",
            program_files_86 / "Riot Games/Riot Client/RiotClientServices.exe",
        ),
    )


def launch() -> Tuple[bool, str]:
    return start(find_executable(), "Riot Games Client")
