import re
import time
from typing import Any, Mapping, Optional, Sequence

import accounts


def _prepare_pywinauto_import() -> None:
    import sys
    import warnings

    sys.coinit_flags = 2
    warnings.filterwarnings(
        "ignore",
        message="Apply externally defined coinit_flags: 2",
        category=UserWarning,
        module="pywinauto",
    )


PROCESS_NAMES: dict[str, tuple[str, ...]] = {
    "epic": ("EpicGamesLauncher.exe", "EpicGamesLauncher"),
    "steam": ("steam.exe", "Steam"),
    "rockstar": (
        "Launcher.exe",
        "Rockstar",
        "RockstarGamesLauncher.exe",
        "SocialClubHelper.exe",
    ),
    "riot": (
        "RiotClientServices.exe",
        "RiotClientUx.exe",
        "RiotClientUxRender.exe",
        "Riot Client.exe",
        "Riot",
    ),
    "discord": ("Discord.exe",),
}

RIOT_FORM_DELAY_SECONDS = 2.5  # raise this if Riot types before its login form is ready
RIOT_TRY_UIA = False  # UIA scanning of Riot's Chromium UI is very slow; click+type is faster

RIOT_PROCESSES = {
    "riotclientux.exe",
    "riotclientuxrender.exe",
    "riotclientservices.exe",
    "riot client.exe",
}


def _is_target_process(process_name: str, platform: str) -> bool:
    target_names: set[str] = {
        name.casefold() for name in PROCESS_NAMES[platform]
    }
    return process_name.casefold() in target_names


def _is_rockstar_process(process_name: str, executable_path: str = "") -> bool:
    if _is_target_process(process_name, "rockstar"):
        return True
    normalized_path = executable_path.replace("/", "\\").casefold()
    return "\\rockstar games\\" in normalized_path or "\\social club\\" in normalized_path


def is_platform_running(platform: str) -> bool:
    try:
        import psutil
    except ImportError:
        return False
    wanted: set[str] = {
        name.casefold() for name in PROCESS_NAMES[platform]
    }
    for process in psutil.process_iter(["name"]):
        try:
            name = str(process.info.get("name") or "").casefold()
        except (psutil.Error, OSError):
            continue
        if name in wanted:
            return True
    return False


def _set_clipboard_text(text: str) -> None:
    from pywinauto import clipboard

    clipboard_api = clipboard.win32clipboard
    try:
        clipboard_api.OpenClipboard()
        try:
            clipboard_api.EmptyClipboard()
            clipboard_api.SetClipboardText(text, clipboard_api.CF_UNICODETEXT)
        finally:
            clipboard_api.CloseClipboard()
    except clipboard_api.error as error:
        raise OSError("Windows clipboard operation failed.") from error


def _read_field_value(element: Any) -> Optional[str]:
    try:
        value = element.get_value()
    except (AttributeError, RuntimeError, OSError, ValueError):
        return None
    return value if isinstance(value, str) else None


def _field_value_matches(
    element: Any,
    text: str,
    previous_value: Optional[str] = None,
    password_field: bool = False,
) -> bool:
    value = _read_field_value(element)
    if value == text:
        return True
    _, _, _, is_password = _control_metadata(element)
    return (password_field or is_password) and bool(value) and value != previous_value


def paste_text(element: Any, text: str, *, password_field: bool = False) -> bool:
    if not text:
        return False
    try:
        _set_clipboard_text(text)
        element.set_focus()
        try:
            element.click_input()
        except (AttributeError, RuntimeError, OSError):
            pass
        time.sleep(0.08)
        element.type_keys("^a", pause=0.04, with_spaces=True)
        time.sleep(0.02)
        previous_value = _read_field_value(element)
        element.type_keys("^v", pause=0.04, with_spaces=True)
        time.sleep(0.08)
        return _field_value_matches(
            element,
            text,
            previous_value,
            password_field=password_field,
        )
    except (AttributeError, RuntimeError, OSError, ValueError):
        return False


def _set_rockstar_field(
    element: Any,
    text: str,
    *,
    password_field: bool = False,
) -> bool:
    try:
        element.set_edit_text(text)
        time.sleep(0.08)
        if _field_value_matches(element, text, password_field=password_field):
            return True
    except (AttributeError, RuntimeError, OSError, ValueError):
        pass
    return paste_text(element, text, password_field=password_field)


def _control_metadata(element: Any) -> tuple[str, str, str, bool]:
    try:
        info = element.element_info
        control_type = str(getattr(info, "control_type", "") or "").casefold()
        name = str(getattr(info, "name", "") or "").casefold()
        automation_id = str(getattr(info, "automation_id", "") or "").casefold()
        is_password = bool(getattr(info, "is_password", False))
    except (AttributeError, RuntimeError, OSError):
        return "", "", "", False
    return control_type, name, automation_id, is_password


def _find_login_fields(window: Any) -> tuple[Optional[Any], Optional[Any]]:
    # Fast path: only look at Edit controls (a full scan of a Chromium UI is very slow).
    try:
        quick_elements = window.descendants(control_type="Edit")
    except (AttributeError, RuntimeError, OSError):
        quick_elements = []
    if quick_elements:
        result = _scan_login_fields(quick_elements)
        if result[0] is not None and result[1] is not None:
            return result
    return _scan_login_fields(window.descendants())


def _scan_login_fields(elements: Sequence[Any]) -> tuple[Optional[Any], Optional[Any]]:
    candidates: list[Any] = []
    password_field: Optional[Any] = None
    username_field: Optional[Any] = None
    for element in elements:
        try:
            if not element.is_visible() or not element.is_enabled():
                continue
        except (AttributeError, RuntimeError, OSError):
            continue
        control_type, name, automation_id, is_password = _control_metadata(element)
        if control_type not in ("edit", "combobox", "document", "custom"):
            continue
        label = f"{name} {automation_id}"
        if is_password or any(word in label for word in ("password", "passwd", "pwd")):
            password_field = password_field or element
        elif any(word in label for word in ("email", "e-mail", "username", "user name", "login")):
            username_field = username_field or element
        elif control_type in ("edit", "combobox"):
            candidates.append(element)

    if username_field is None and candidates:
        username_field = candidates[0]
    if password_field is None:
        password_field = next(
            (element for element in candidates if element is not username_field),
            None,
        )
    return username_field, password_field


def _submit_login(window: Any, password_field: Any) -> None:
    for button in window.descendants(control_type="Button"):
        try:
            title = " ".join(button.texts()).strip().casefold()
            if any(label in title for label in ("log in", "login", "sign in", "signin")):
                if button.is_visible() and button.is_enabled():
                    button.click_input()
                    return
        except (AttributeError, RuntimeError, OSError):
            continue
    password_field.set_focus()
    password_field.type_keys("{ENTER}", pause=0.05)


def _find_rockstar_sign_in_window(
    windows: Sequence[Any],
    process_names: Mapping[int, str],
) -> Optional[Any]:
    sign_in_windows: list[Any] = []
    specific_sign_in_windows: list[Any] = []
    webview_windows: list[Any] = []
    helper_windows: list[Any] = []
    active_windows: list[Any] = []
    candidates: list[Any] = []
    for window in windows:
        try:
            process_name = process_names.get(window.process_id())
            if not window.is_visible():
                continue
            class_name = window.class_name().casefold()
            title = window.window_text().casefold()
            client_area = window.client_rect()
            if client_area.width() < 320 or client_area.height() < 300:
                continue
        except (AttributeError, OSError, RuntimeError):
            continue

        sign_in_title = any(
            phrase in title
            for phrase in ("sign in", "signin", "log in", "login", "authentication")
        )
        rockstar_auth_class = (
            class_name == "rockstar games authentication"
            or (
                "rockstar" in class_name
                and any(word in class_name for word in ("auth", "sign", "login"))
            )
        )
        rockstar_auth_title = "rockstar" in title and sign_in_title
        if process_name is None and not (rockstar_auth_class or rockstar_auth_title):
            continue
        if rockstar_auth_class or rockstar_auth_title:
            specific_sign_in_windows.append(window)
        if rockstar_auth_class or rockstar_auth_title or (
            process_name is not None and sign_in_title
        ):
            sign_in_windows.append(window)
        else:
            candidates.append(window)
            try:
                if window.is_active():
                    active_windows.append(window)
            except (AttributeError, OSError, RuntimeError):
                pass
            if any(
                class_name.startswith(prefix)
                for prefix in ("chrome_widgetwin", "cef", "webview")
            ):
                webview_windows.append(window)
            if process_name == "socialclubhelper.exe":
                helper_windows.append(window)

    if len(specific_sign_in_windows) == 1:
        return specific_sign_in_windows[0]
    if len(specific_sign_in_windows) > 1:
        active_specific_windows = [
            window
            for window in specific_sign_in_windows
            if _window_is_active(window)
        ]
        if len(active_specific_windows) == 1:
            return active_specific_windows[0]
    if len(sign_in_windows) == 1:
        return sign_in_windows[0]
    if len(sign_in_windows) > 1:
        active_sign_in_windows = [
            window
            for window in sign_in_windows
            if _window_is_active(window)
        ]
        if len(active_sign_in_windows) == 1:
            return active_sign_in_windows[0]
    if len(active_windows) == 1:
        return active_windows[0]
    if len(webview_windows) == 1:
        return webview_windows[0]
    if len(helper_windows) == 1:
        return helper_windows[0]
    if len(candidates) == 1:
        return candidates[0]
    return None


def _window_is_active(window: Any) -> bool:
    try:
        return bool(window.is_active())
    except (AttributeError, OSError, RuntimeError):
        return False


def _sanitize_diagnostic_text(value: str, secrets: Sequence[str]) -> str:
    sanitized = " ".join(value.split())
    for secret in secrets:
        if secret:
            sanitized = re.sub(
                re.escape(secret),
                "<redacted>",
                sanitized,
                flags=re.IGNORECASE,
            )
    sanitized = re.sub(
        r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}",
        "<email>",
        sanitized,
    )
    return sanitized[:80] or "?"


def _format_rockstar_window_snapshot(
    windows: Sequence[Any],
    process_metadata: Mapping[int, tuple[str, str]],
    secrets: Sequence[str],
) -> str:
    entries: list[tuple[int, str]] = []
    for window in windows:
        try:
            if not window.is_visible():
                continue
            process_id = window.process_id()
            class_name = window.class_name()
            title = window.window_text()
            client_area = window.client_rect()
            size = f"{client_area.width()}x{client_area.height()}"
            active = _window_is_active(window)
        except (AttributeError, OSError, RuntimeError) as error:
            entries.append((3, f"window metadata unavailable ({type(error).__name__})"))
            continue

        process_name, executable_path = process_metadata.get(
            process_id,
            ("unknown", ""),
        )
        path_parts = [
            part
            for part in executable_path.replace("/", "\\").split("\\")
            if part
        ]
        path_hint = "\\".join(path_parts[-3:]) if path_parts else "unknown"
        safe_process = _sanitize_diagnostic_text(process_name, secrets)
        safe_path = _sanitize_diagnostic_text(path_hint, secrets)
        safe_class = _sanitize_diagnostic_text(class_name, secrets)
        safe_title = _sanitize_diagnostic_text(title, secrets)
        priority = (
            0
            if "rockstar" in process_name.casefold()
            or "rockstar" in executable_path.casefold()
            else 1
            if active
            else 2
            if any(
                marker in class_name.casefold()
                for marker in ("webview", "cef", "chrome_widget")
            )
            else 3
        )
        entries.append(
            (
                priority,
                f"pid={process_id} process={safe_process} path={safe_path} "
                f"class={safe_class} title={safe_title} size={size} "
                f"visible=yes active={'yes' if active else 'no'}",
            )
        )

    if not entries:
        return "Window snapshot: no visible windows were enumerated."
    entries.sort(key=lambda entry: entry[0])
    visible_count = len(entries)
    rendered = "; ".join(entry for _, entry in entries[:8])
    if visible_count > 8:
        rendered += f"; ... {visible_count - 8} more visible windows"
    return f"Window snapshot (credentials redacted): {rendered}"


def fill_rockstar_browser_login(
    profile_name: str,
    timeout_seconds: float = 20,
) -> tuple[bool, str]:
    credentials = accounts.load_account_credentials("rockstar", profile_name)
    username = credentials["username"]
    password = credentials["password"]
    if not username or not password:
        return False, "Username or password is missing for this account."

    try:
        _prepare_pywinauto_import()
        import psutil
        from comtypes import COMError
        from pywinauto import Desktop
        from pywinauto.keyboard import send_keys
    except ImportError:
        return False, "Login automation requires pywinauto, psutil, and comtypes."

    deadline = time.monotonic() + timeout_seconds
    rockstar_process_seen = False
    sign_in_window_seen = False
    last_automation_failure = ""
    last_windows: Sequence[Any] = []
    last_process_metadata: dict[int, tuple[str, str]] = {}
    window_enumeration_error = ""
    metadata_cache: dict[int, tuple[str, str]] = {}
    started_at = time.monotonic()
    window_found_at: Optional[float] = None
    while time.monotonic() < deadline:
        process_names: dict[int, str] = {}
        process_metadata: dict[int, tuple[str, str]] = {}
        for process in psutil.process_iter(["name"]):
            try:
                process_id = process.pid
                cached = metadata_cache.get(process_id)
                if cached is None:
                    cached_name = str(process.info.get("name") or "").casefold()
                    try:
                        cached_path = str(process.exe() or "")
                    except (psutil.Error, OSError):
                        cached_path = ""
                    cached = (cached_name, cached_path)
                    metadata_cache[process_id] = cached
                process_name, executable_path = cached
            except (psutil.Error, OSError):
                continue
            process_metadata[process_id] = (process_name, executable_path)
            if not _is_rockstar_process(process_name, executable_path):
                continue
            rockstar_process_seen = True
            process_names[process_id] = process_name

        try:
            windows = Desktop(backend="win32").windows()
            window_enumeration_error = ""
        except (OSError, RuntimeError) as error:
            windows = []
            window_enumeration_error = type(error).__name__
        last_windows = windows
        last_process_metadata = process_metadata

        sign_in_window = _find_rockstar_sign_in_window(windows, process_names)

        if sign_in_window is None:
            time.sleep(0.2)
            continue

        sign_in_window_seen = True
        if window_found_at is None:
            window_found_at = time.monotonic()
        automation_stage = "UIA field detection"
        try:
            uia_window = Desktop(backend="uia").window(
                handle=sign_in_window.handle
            )
            username_field, password_field = _find_login_fields(uia_window)
            if username_field is None or password_field is None:
                last_automation_failure = (
                    "UIA fields missing "
                    f"(username={'yes' if username_field is not None else 'no'}, "
                    f"password={'yes' if password_field is not None else 'no'})"
                )
                time.sleep(0.2)
                continue
            automation_stage = "username entry"
            if not _set_rockstar_field(username_field, username):
                return False, (
                    "Rockstar email field did not accept the saved value; "
                    "no sign-in was submitted."
                )
            automation_stage = "password entry"
            if not _set_rockstar_field(
                password_field,
                password,
                password_field=True,
            ):
                return False, (
                    "Rockstar password field did not accept the saved value; "
                    "no sign-in was submitted."
                )
            automation_stage = "submit with Enter"
            send_keys("{ENTER}", pause=0.05)
            return True, (
                "Rockstar email and password fields were verified and sign-in was "
                "submitted. Complete CAPTCHA/MFA manually if requested. "
                f"Timing: window {(window_found_at or started_at) - started_at:.1f}s, "
                f"done {time.monotonic() - started_at:.1f}s."
            )
        except COMError as error:
            return False, (
                f"Rockstar sign-in form was detected, but UI Automation failed "
                f"during {automation_stage} ({type(error).__name__}); no sign-in "
                "was submitted."
            )
        except (AttributeError, RuntimeError, OSError, ValueError) as error:
            last_automation_failure = (
                f"{automation_stage} failed ({type(error).__name__})"
            )
            time.sleep(0.2)
    if rockstar_process_seen:
        snapshot = _format_rockstar_window_snapshot(
            last_windows,
            last_process_metadata,
            (username, password),
        )
        if window_enumeration_error:
            snapshot += f" Window enumeration error: {window_enumeration_error}."
        if sign_in_window_seen:
            failure = (
                f"Rockstar sign-in window was detected, but credential entry failed "
                f"within {timeout_seconds:g} seconds; no sign-in was submitted. "
                f"Last attempt: "
                f"{last_automation_failure or 'no automation status available'}. "
                f"{snapshot}"
            )
        else:
            failure = (
                f"A Rockstar launcher process was running, but its sign-in window "
                f"was not found within {timeout_seconds:g} seconds. {snapshot}"
            )
        return (
            False,
            failure,
        )
    return (
        False,
        f"The Rockstar launcher did not start within {timeout_seconds:g} seconds.",
    )


def _riot_needs_admin() -> bool:
    """True when Riot runs elevated while this app does not (Windows blocks our input)."""
    import ctypes

    try:
        if ctypes.windll.shell32.IsUserAnAdmin():
            return False
    except (AttributeError, OSError):
        return False
    try:
        import psutil
    except ImportError:
        return False
    for process in psutil.process_iter(["name"]):
        try:
            if str(process.info.get("name") or "").casefold() not in RIOT_PROCESSES:
                continue
            process.cmdline()
        except psutil.AccessDenied:
            return True
        except (psutil.Error, OSError):
            continue
    return False


def _click_window_point(window: Any, x: int, y: int) -> None:
    """Left-click at (x, y) measured from the window's top-left on an 863px-high window."""
    import ctypes

    from ctypes import wintypes

    rect = window.rectangle()
    scale = rect.height() / 863
    px = rect.left + int(x * scale)
    py = rect.top + int(y * scale)
    user32 = ctypes.windll.user32
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    hit = user32.WindowFromPoint(wintypes.POINT(px, py))
    hit_root = user32.GetAncestor(hit, 2) if hit else None  # 2 = GA_ROOT
    own_root = user32.GetAncestor(window.handle, 2)
    if not hit_root or hit_root != own_root:
        raise RuntimeError(
            "another window covers the Riot login box; move it away from Riot"
        )
    user32.SetCursorPos(px, py)
    time.sleep(0.08)
    ctypes.windll.user32.mouse_event(0x0002, 0, 0, 0, 0)  # left down
    ctypes.windll.user32.mouse_event(0x0004, 0, 0, 0, 0)  # left up
    time.sleep(0.1)


def _keyboard_fill_riot(window: Any, username: str, password: str) -> str:
    """Return an empty string on success, otherwise a short error description."""
    try:
        from pywinauto.keyboard import send_keys

        try:
            window.restore()
        except (AttributeError, RuntimeError, OSError):
            pass
        window.set_focus()
        time.sleep(0.15)
        def type_text(value: str) -> None:
            escaped = "".join(
                "{" + char + "}" if char in "{}()+^%~" else char for char in value
            )
            send_keys(escaped, pause=0.01, with_spaces=True)

        _click_window_point(window, 90, 261)  # USERNAME box (left part)
        send_keys("^a", pause=0.02)
        time.sleep(0.05)
        type_text(username)
        time.sleep(0.1)
        _click_window_point(window, 90, 325)  # PASSWORD box (left part)
        send_keys("^a", pause=0.02)
        time.sleep(0.05)
        type_text(password)
        time.sleep(0.15)
        send_keys("{ENTER}", pause=0.02)
        return ""
    except Exception as error:  # diagnostic: report the reason in the dialog
        return f"{type(error).__name__}: {error}"[:120]
    finally:
        try:
            _set_clipboard_text(" ")
        except (OSError, AttributeError, RuntimeError, ValueError):
            pass


def fill_riot_login(
    profile_name: str,
    timeout_seconds: float = 30,
) -> tuple[bool, str]:
    credentials = accounts.load_account_credentials("riot", profile_name)
    username = credentials["username"]
    password = credentials["password"]
    if not username or not password:
        return False, "Username or password is missing for this account."

    try:
        _prepare_pywinauto_import()
        import psutil
        from pywinauto import Desktop
    except ImportError:
        return False, "Login automation requires pywinauto and psutil."

    deadline = time.monotonic() + timeout_seconds
    process_seen = False
    last_failure = ""
    window_first_seen: Optional[float] = None
    process_seen_at: Optional[float] = None
    started_at = time.monotonic()
    while time.monotonic() < deadline:
        pids: set[int] = set()
        for process in psutil.process_iter(["name"]):
            try:
                name = str(process.info.get("name") or "").casefold()
            except (psutil.Error, OSError):
                continue
            if name in RIOT_PROCESSES:
                pids.add(process.pid)
        process_seen = process_seen or bool(pids)
        if pids and process_seen_at is None:
            process_seen_at = time.monotonic()

        try:
            windows = Desktop(backend="win32").windows()
        except (OSError, RuntimeError):
            windows = []

        candidates: list[Any] = []
        for window in windows:
            try:
                if window.process_id() not in pids or not window.is_visible():
                    continue
                area = window.client_rect()
                if area.width() < 320 or area.height() < 300:
                    continue
                title = window.window_text().casefold()
                class_name = window.class_name().casefold()
                if "riot client" in title or class_name == "rclient":
                    candidates.insert(0, window)
                else:
                    candidates.append(window)
            except (AttributeError, OSError, RuntimeError):
                continue

        if candidates and window_first_seen is None:
            window_first_seen = time.monotonic()

        for window in (candidates if RIOT_TRY_UIA else []):
            try:
                uia_window = Desktop(backend="uia").window(handle=window.handle)
                username_field, password_field = _find_login_fields(uia_window)
                if username_field is None or password_field is None:
                    last_failure = "login fields not found yet"
                    continue
                if not _set_rockstar_field(username_field, username):
                    return False, (
                        "Riot username field did not accept the saved value; "
                        "nothing was submitted."
                    )
                if not _set_rockstar_field(
                    password_field,
                    password,
                    password_field=True,
                ):
                    return False, (
                        "Riot password field did not accept the saved value; "
                        "nothing was submitted."
                    )
                _submit_login(uia_window, password_field)
                return True, "Riot login submitted. Complete CAPTCHA/MFA manually."
            except (AttributeError, RuntimeError, OSError, ValueError) as error:
                last_failure = type(error).__name__
        if (
            candidates
            and window_first_seen is not None
            and time.monotonic() - window_first_seen >= RIOT_FORM_DELAY_SECONDS
        ):
            if _riot_needs_admin():
                return False, (
                    "Riot is running as administrator, so Windows blocks input from "
                    "this app. Close Riot and this app, then start START.bat with "
                    "'Run as administrator'."
                )
            target = candidates[0]
            try:
                rect = target.rectangle()
                info = (
                    f"class={target.class_name()} title={target.window_text()!r} "
                    f"size={rect.width()}x{rect.height()}"
                )
            except (AttributeError, OSError, RuntimeError):
                info = "window info unavailable"
            fallback_error = _keyboard_fill_riot(target, username, password)
            if not fallback_error:
                return True, (
                    "Riot login was typed with the click+keyboard fallback (fields "
                    f"could not be verified). Target window: {info}. "
                    f"Timing: process {(process_seen_at or started_at) - started_at:.1f}s, "
                    f"window {(window_first_seen or started_at) - started_at:.1f}s, "
                    f"done {time.monotonic() - started_at:.1f}s. "
                    "Complete CAPTCHA/MFA manually."
                )
            last_failure = f"keyboard fallback failed: {fallback_error}"
        time.sleep(0.3)

    if process_seen:
        return False, (
            f"Riot process found but the login form was not ready within "
            f"{timeout_seconds:g}s. Last: {last_failure or 'n/a'}"
        )
    return False, f"The Riot client did not start within {timeout_seconds:g} seconds."


def fill_login(
    platform: str,
    profile_name: str,
    timeout_seconds: float = 15,
) -> tuple[bool, str]:
    if platform == "rockstar":
        return fill_rockstar_browser_login(
            profile_name,
            max(timeout_seconds, 20),
        )
    if platform == "riot":
        return fill_riot_login(profile_name, max(timeout_seconds, 30))

    credentials = accounts.load_account_credentials(platform, profile_name)
    username = credentials["username"]
    password = credentials["password"]
    if not username or not password:
        return False, "Username or password is missing for this account. Edit the profile and save both."

    if platform == "discord":
        try:
            import psutil

            _prepare_pywinauto_import()
            from pywinauto import Desktop
            from pywinauto.findwindows import ElementNotFoundError
            from pywinauto.keyboard import send_keys
        except ImportError:
            return False, "Login automation requires pywinauto."
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            try:
                windows = Desktop(backend="win32").windows()
                window = next(
                    (
                        item for item in windows
                        if item.is_visible()
                        and item.process_id()
                        and psutil.Process(item.process_id()).name().casefold() == "discord.exe"
                    ),
                    None,
                )
                if window is None:
                    time.sleep(0.5)
                    continue
                uia_window = Desktop(backend="uia").window(handle=window.handle)
                username_field, password_field = _find_login_fields(uia_window)
                if username_field is not None and password_field is not None:
                    if not paste_text(username_field, username):
                        continue
                    if not paste_text(password_field, password, password_field=True):
                        continue
                    _submit_login(uia_window, password_field)
                    return True, "Discord login input submitted. Complete CAPTCHA/MFA manually."

                window.set_focus()
                width = window.client_rect().width()
                height = window.client_rect().height()
                window.click_input(coords=(width // 2, int(height * 0.45)))
                time.sleep(0.15)
                _set_clipboard_text(username)
                send_keys("^a", pause=0.04)
                send_keys("^v", pause=0.04)
                time.sleep(0.2)
                send_keys("{TAB}")
                time.sleep(0.15)
                _set_clipboard_text(password)
                send_keys("^a", pause=0.04)
                send_keys("^v", pause=0.04)
                time.sleep(0.2)
                send_keys("{ENTER}", pause=0.05)
                return True, "Discord login submitted. Complete CAPTCHA/MFA manually."
            except (
                AttributeError,
                ElementNotFoundError,
                RuntimeError,
                OSError,
                psutil.Error,
            ):
                time.sleep(0.5)
        return False, "Discord login screen was not detected."

    try:
        import psutil
        _prepare_pywinauto_import()
        from pywinauto import Desktop
        from pywinauto.findwindows import ElementNotFoundError
    except ImportError:
        return False, "Login automation requires pywinauto."

    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            desktop = Desktop(backend="uia")
            windows = desktop.windows()
        except (OSError, RuntimeError):
            windows = []
        for window in windows:
            if not window.is_visible():
                continue
            try:
                process_name = psutil.Process(window.process_id()).name()
            except (psutil.Error, OSError):
                continue
            if not _is_target_process(process_name, platform):
                continue

            try:
                username_field, password_field = _find_login_fields(window)
            except (ElementNotFoundError, RuntimeError, OSError):
                continue
            if username_field is None or password_field is None:
                continue
            if not paste_text(username_field, username):
                continue
            if not paste_text(password_field, password, password_field=True):
                continue
            _submit_login(window, password_field)
            return True, "Login input submitted. Complete CAPTCHA/MFA manually."
        time.sleep(0.5)
    return False, "The launcher login window was not detected."