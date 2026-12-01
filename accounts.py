import json
import base64
import configparser
import os
import ctypes
from ctypes import wintypes
from typing import Any, Dict, List

import config

PLATFORM_KEYS = ("epic", "steam", "rockstar", "riot", "discord")


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


def _protect(value: str) -> str:
    if os.name != "nt":
        raise OSError("Encrypted account credentials require Windows DPAPI.")
    raw = value.encode("utf-8")
    source = ctypes.create_string_buffer(raw)
    source_blob = _DataBlob(len(raw), ctypes.cast(source, ctypes.POINTER(ctypes.c_byte)))
    output = _DataBlob()
    crypt32 = ctypes.windll.crypt32
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        wintypes.LPCWSTR,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    if not crypt32.CryptProtectData(
        ctypes.byref(source_blob),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(output),
    ):
        raise OSError("Could not encrypt account credentials.")
    try:
        encrypted = ctypes.string_at(output.pbData, output.cbData)
        return base64.b64encode(encrypted).decode("ascii")
    finally:
        ctypes.windll.kernel32.LocalFree(output.pbData)


def _unprotect(value: str) -> str:
    if os.name != "nt":
        raise OSError("Encrypted account credentials require Windows DPAPI.")
    encrypted = base64.b64decode(value.encode("ascii"))
    source = ctypes.create_string_buffer(encrypted)
    source_blob = _DataBlob(len(encrypted), ctypes.cast(source, ctypes.POINTER(ctypes.c_byte)))
    output = _DataBlob()
    crypt32 = ctypes.windll.crypt32
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    if not crypt32.CryptUnprotectData(
        ctypes.byref(source_blob),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(output),
    ):
        raise OSError("Could not decrypt account credentials.")
    try:
        return ctypes.string_at(output.pbData, output.cbData).decode("utf-8")
    finally:
        ctypes.windll.kernel32.LocalFree(output.pbData)


def _load_credentials() -> Dict[str, Dict[str, Dict[str, str]]]:
    config.ensure_data_directories()
    if not config.CREDENTIALS_FILE.exists():
        return {key: {} for key in PLATFORM_KEYS}
    try:
        value: Any = json.loads(config.CREDENTIALS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not read account credentials: {error}") from error
    if not isinstance(value, dict):
        raise ValueError("Account credentials must be a JSON object.")

    normalized: Dict[str, Dict[str, Dict[str, str]]] = {}
    for platform, profiles in value.items():
        if not isinstance(platform, str) or not isinstance(profiles, dict):
            raise ValueError("Account credential entries have an invalid format.")
        normalized_profiles: Dict[str, Dict[str, str]] = {}
        for profile, credential in profiles.items():
            if not isinstance(profile, str) or not isinstance(credential, dict):
                raise ValueError("Account credential entries have an invalid format.")
            username = credential.get("username", "")
            encrypted_password = credential.get("password", "")
            if not isinstance(username, str) or not isinstance(encrypted_password, str):
                raise ValueError("Account credential fields must be text.")
            normalized_profiles[profile] = {
                "username": username,
                "password": encrypted_password,
            }
        normalized[platform] = normalized_profiles
    return normalized


def _save_credentials(data: Dict[str, Dict[str, Dict[str, str]]]) -> None:
    config.ensure_data_directories()
    temporary = config.CREDENTIALS_FILE.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(config.CREDENTIALS_FILE)


def save_account_credentials(
    platform: str,
    display_name: str,
    username: str,
    password: str,
) -> None:
    if platform not in PLATFORM_KEYS:
        raise ValueError(f"Unsupported platform: {platform}")
    name = display_name.strip()
    if not name:
        raise ValueError("Enter a profile name.")
    data = _load_credentials()
    platform_data = data.setdefault(platform, {})
    platform_data[name] = {
        "username": username.strip(),
        "password": _protect(password) if password else "",
    }
    _save_credentials(data)


def load_account_credentials(
    platform: str,
    display_name: str,
) -> Dict[str, str]:
    data = _load_credentials()
    platform_data = data.get(platform, {})
    credential = next(
        (
            value
            for name, value in platform_data.items()
            if name.casefold() == display_name.casefold()
        ),
        None,
    )
    result = {"username": "", "password": ""}
    if credential is not None:
        encrypted = credential["password"]
        result = {
            "username": credential["username"],
            "password": _unprotect(encrypted) if encrypted else "",
        }
    if result["username"] and result["password"]:
        return result
    text_credential = _load_text_account_credentials(platform, display_name)
    if text_credential["username"] and text_credential["password"]:
        return text_credential
    return result


def _load_text_account_credentials(
    platform: str,
    display_name: str,
) -> Dict[str, str]:
    path = config.CREDENTIALS_TEXT_FILE
    if not path.is_file():
        return {"username": "", "password": ""}
    parser = configparser.ConfigParser(interpolation=None)
    try:
        with path.open(encoding="utf-8") as source:
            parser.read_file(source)
    except (OSError, configparser.Error) as error:
        raise ValueError(f"Could not read text account credentials: {error}") from error
    section_name = f"{platform}:{display_name}".casefold()
    section = next(
        (name for name in parser.sections() if name.casefold() == section_name),
        None,
    )
    if section is None:
        return {"username": "", "password": ""}
    return {
        "username": parser.get(section, "username", fallback="").strip(),
        "password": parser.get(section, "password", fallback=""),
    }


def remove_account_credentials(platform: str, display_name: str) -> None:
    data = _load_credentials()
    platform_data = data.get(platform)
    if isinstance(platform_data, dict):
        platform_data.pop(display_name, None)
        _save_credentials(data)


def load_accounts() -> Dict[str, List[str]]:
    config.ensure_data_directories()
    try:
        raw: Any = json.loads(config.ACCOUNTS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not read account profiles: {error}") from error
    if not isinstance(raw, dict):
        raise ValueError("Account profiles must be a JSON object.")

    profiles: Dict[str, List[str]] = {}
    for key in PLATFORM_KEYS:
        values = raw.get(key, [])
        if not isinstance(values, list) or not all(
            isinstance(value, str) for value in values
        ):
            raise ValueError(f"Profiles for {key} must be a list of names.")
        profiles[key] = values
    return profiles


def add_account(platform: str, display_name: str) -> None:
    if platform not in PLATFORM_KEYS:
        raise ValueError(f"Unsupported platform: {platform}")
    name = display_name.strip()
    if not name:
        raise ValueError("Enter a non-empty profile name.")
    profiles = load_accounts()
    if name.casefold() in (item.casefold() for item in profiles[platform]):
        raise ValueError("That profile name already exists for this platform.")
    profiles[platform].append(name)
    _save(profiles)


def remove_account(platform: str, display_name: str) -> None:
    if platform not in PLATFORM_KEYS:
        raise ValueError(f"Unsupported platform: {platform}")
    profiles = load_accounts()
    profiles[platform] = [
        item for item in profiles[platform] if item != display_name
    ]
    _save(profiles)
    remove_account_credentials(platform, display_name)


def edit_account(platform: str, old_name: str, new_name: str) -> None:
    if platform not in PLATFORM_KEYS:
        raise ValueError(f"Unsupported platform: {platform}")
    old_name = old_name.strip()
    name = new_name.strip()
    if not name:
        raise ValueError("Enter a non-empty profile name.")
    profiles = load_accounts()
    if name.casefold() != old_name.casefold() and name.casefold() in (
        item.casefold() for item in profiles[platform]
    ):
        raise ValueError("That profile name already exists for this platform.")
    if old_name not in profiles[platform]:
        raise ValueError("The profile to edit was not found.")
    index = profiles[platform].index(old_name)
    profiles[platform][index] = name
    _save(profiles)
    if name != old_name:
        data = _load_credentials()
        platform_data = data.get(platform)
        if isinstance(platform_data, dict) and old_name in platform_data:
            platform_data[name] = platform_data.pop(old_name)
            _save_credentials(data)


def _save(profiles: Dict[str, List[str]]) -> None:
    config.ensure_data_directories()
    temporary = config.ACCOUNTS_FILE.with_suffix(".tmp")
    try:
        temporary.write_text(
            json.dumps(profiles, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(config.ACCOUNTS_FILE)
    except OSError as error:
        raise OSError(f"Could not save account profiles: {error}") from error
