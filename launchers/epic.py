import os
import winreg
from pathlib import Path
from typing import Optional, Tuple

from launchers.common import find_installed_executable, start


def find_executable() -> Optional[str]:
    program_files = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
    program_files_64 = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    executable = find_installed_executable(
        "EpicGamesLauncher.exe",
        (
            program_files / "Epic Games/Launcher/Portal/Binaries/Win64/EpicGamesLauncher.exe",
            program_files_64 / "Epic Games/Launcher/Portal/Binaries/Win64/EpicGamesLauncher.exe",
            local / "Programs/Epic Games/Launcher/Portal/Binaries/Win64/EpicGamesLauncher.exe",
            local / "Epic Games/Launcher/EpicGamesLauncher.exe",
        ),
    )
    if executable:
        return executable

    return _find_from_uninstall_registry()


def _find_from_uninstall_registry() -> Optional[str]:
    if os.name != "nt":
        return None
    roots = (
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    )
    for hive, path in roots:
        try:
            with winreg.OpenKey(hive, path) as root:
                for index in range(winreg.QueryInfoKey(root)[0]):
                    try:
                        with winreg.OpenKey(root, winreg.EnumKey(root, index)) as key:
                            display_name, _ = winreg.QueryValueEx(key, "DisplayName")
                            if "Epic Games Launcher" not in str(display_name):
                                continue
                            try:
                                display_icon, _ = winreg.QueryValueEx(key, "DisplayIcon")
                                icon_path = str(display_icon).split(",")[0].strip('"')
                                candidate = Path(icon_path)
                                if candidate.is_file():
                                    return str(candidate)
                            except OSError:
                                pass
                            install_location, _ = winreg.QueryValueEx(key, "InstallLocation")
                            base = Path(str(install_location))
                            candidates = (
                                base / "EpicGamesLauncher.exe",
                                base / "Portal/Binaries/Win64/EpicGamesLauncher.exe",
                            )
                            for candidate in candidates:
                                if candidate.is_file():
                                    return str(candidate)
                    except (OSError, ValueError):
                        continue
        except OSError:
            continue
    return None


def launch() -> Tuple[bool, str]:
    return start(find_executable(), "Epic Games Launcher")
