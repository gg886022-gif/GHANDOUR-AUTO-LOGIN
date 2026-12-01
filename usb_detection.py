import ctypes
import os
from ctypes import wintypes
from typing import Optional


PROJECT_FOLDER_NAME = "GHANDOUR_AUTO_LOGIN"
PROJECT_START_MARKER = "START.bat"
DRIVE_UNKNOWN = 0
DRIVE_REMOVABLE = 2

WM_DEVICECHANGE = 0x0219
DBT_DEVNODES_CHANGED = 0x0007
DBT_DEVICEARRIVAL = 0x8000
DBT_DEVICEREMOVECOMPLETE = 0x8004


def _is_windows() -> bool:
    return os.name == "nt"


def _get_logical_drive_mask() -> Optional[int]:
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get_logical_drives = kernel32.GetLogicalDrives
        get_logical_drives.restype = wintypes.DWORD
        mask = int(get_logical_drives())
    except (AttributeError, OSError):
        return None
    return mask or None


def _get_drive_type(root: str) -> int:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_drive_type = kernel32.GetDriveTypeW
    get_drive_type.argtypes = [wintypes.LPCWSTR]
    get_drive_type.restype = wintypes.UINT
    return int(get_drive_type(root))


def _volume_is_accessible(root: str) -> bool:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_volume_information = kernel32.GetVolumeInformationW
    get_volume_information.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    get_volume_information.restype = wintypes.BOOL

    volume_name = ctypes.create_unicode_buffer(261)
    file_system_name = ctypes.create_unicode_buffer(261)
    serial_number = wintypes.DWORD()
    max_component_length = wintypes.DWORD()
    file_system_flags = wintypes.DWORD()
    if get_volume_information(
        root,
        volume_name,
        len(volume_name),
        ctypes.byref(serial_number),
        ctypes.byref(max_component_length),
        ctypes.byref(file_system_flags),
        file_system_name,
        len(file_system_name),
    ):
        return True

    error = ctypes.get_last_error()
    if error in (3, 15, 21, 1112, 1167):
        return False
    raise OSError(error, ctypes.FormatError(error), root)


def is_removable_volume_mounted(root: Optional[str]) -> Optional[bool]:
    if not root or not _is_windows():
        return None

    drive_mask = _get_logical_drive_mask()
    if drive_mask is None:
        return None
    drive, _ = os.path.splitdrive(root)
    if len(drive) != 2 or not drive[0].isalpha():
        return None
    if not drive_mask & (1 << (ord(drive[0].upper()) - ord("A"))):
        return False

    try:
        drive_type = _get_drive_type(root)
        if drive_type == DRIVE_UNKNOWN:
            return None
        if drive_type != DRIVE_REMOVABLE:
            return False
        return _volume_is_accessible(root)
    except (OSError, ValueError):
        return None


def _has_project_launcher(root: str) -> bool:
    project_folder = os.path.join(root, PROJECT_FOLDER_NAME)
    marker = os.path.join(project_folder, PROJECT_START_MARKER)
    return os.path.isdir(project_folder) and os.path.isfile(marker)


def volume_root_for_path(path: str | os.PathLike[str]) -> Optional[str]:
    drive, _ = os.path.splitdrive(os.path.abspath(os.fspath(path)))
    return f"{drive.upper()}{os.sep}" if drive else None


def scan_configured_usb_drives() -> Optional[tuple[str, ...]]:
    """Return mounted removable volumes containing the app's USB start marker."""
    if not _is_windows():
        return None

    drive_mask = _get_logical_drive_mask()
    if drive_mask is None:
        return None

    matches: list[str] = []
    detection_unavailable = False
    for drive_number in range(26):
        if not drive_mask & (1 << drive_number):
            continue

        root = f"{chr(ord('A') + drive_number)}:{os.sep}"
        try:
            drive_type = _get_drive_type(root)
            if drive_type == DRIVE_UNKNOWN:
                detection_unavailable = True
                continue
            if drive_type != DRIVE_REMOVABLE:
                continue
            if not _volume_is_accessible(root):
                continue
            if _has_project_launcher(root):
                matches.append(root)
        except (OSError, ValueError):
            detection_unavailable = True

    if detection_unavailable and not matches:
        return None
    return tuple(matches)


def is_device_change_notification(message: int, event_code: int) -> bool:
    return message == WM_DEVICECHANGE and event_code in (
        DBT_DEVNODES_CHANGED,
        DBT_DEVICEARRIVAL,
        DBT_DEVICEREMOVECOMPLETE,
    )
