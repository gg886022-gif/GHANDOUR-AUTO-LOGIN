import sys
import types
import unittest
from unittest.mock import Mock, call, patch

import login_automation


class _FakeRect:
    def width(self) -> int:
        return 400

    def height(self) -> int:
        return 420


class _FakeControl:
    def __init__(
        self,
        control_type: str,
        name: str = "",
        automation_id: str = "",
        is_password: bool = False,
    ) -> None:
        self.element_info = types.SimpleNamespace(
            control_type=control_type,
            name=name,
            automation_id=automation_id,
            is_password=is_password,
        )

    def is_visible(self) -> bool:
        return True

    def is_enabled(self) -> bool:
        return True


class _FakePasteControl:
    def __init__(
        self,
        events: list[tuple],
        clipboard_state: dict[str, str] | None = None,
        apply_paste: bool = True,
    ) -> None:
        self.events = events
        self.clipboard_state = clipboard_state
        self.apply_paste = apply_paste
        self.value = ""

    def set_focus(self) -> None:
        self.events.append(("focus",))

    def click_input(self) -> None:
        self.events.append(("click",))

    def type_keys(self, keys: str, **kwargs) -> None:
        self.events.append(("type", keys, kwargs))
        if not self.apply_paste:
            return
        if keys == "^a":
            self.value = ""
        elif keys == "^v" and self.clipboard_state is not None:
            self.value = self.clipboard_state.get("text", "")

    def get_value(self) -> str:
        return self.value


class _FakeEditableControl(_FakeControl):
    def __init__(
        self,
        control_type: str,
        name: str = "",
        is_password: bool = False,
    ) -> None:
        super().__init__(control_type, name=name, is_password=is_password)
        self.value = ""

    def set_edit_text(self, text: str) -> None:
        self.value = text

    def get_value(self) -> str:
        return self.value


def _clipboard_stub(events: list[tuple]) -> types.SimpleNamespace:
    state: dict[str, str] = {}

    def set_clipboard_text(text: str, text_format: int) -> None:
        events.append(("clipboard", text, text_format))
        state["text"] = text

    return types.SimpleNamespace(
        win32clipboard=types.SimpleNamespace(
            OpenClipboard=lambda: events.append(("clipboard_open",)),
            EmptyClipboard=lambda: events.append(("clipboard_empty",)),
            SetClipboardText=set_clipboard_text,
            CloseClipboard=lambda: events.append(("clipboard_close",)),
            CF_UNICODETEXT=13,
            error=OSError,
        ),
        state=state,
    )


class _FakeWindow:
    def __init__(
        self,
        events: list[tuple],
        process_id: int = 123,
        class_name: str = "Chrome_WidgetWin_0",
        title: str = "Sign In",
        active: bool = False,
    ) -> None:
        self.events = events
        self.focused = False
        self.clicked_at = None
        self._process_id = process_id
        self._class_name = class_name
        self._title = title
        self._active = active
        self.handle = 456

    def is_visible(self) -> bool:
        return True

    def window_text(self) -> str:
        return self._title

    def class_name(self) -> str:
        return self._class_name

    def process_id(self) -> int:
        return self._process_id

    def is_active(self) -> bool:
        return self._active

    def set_focus(self) -> None:
        self.focused = True

    def client_rect(self) -> _FakeRect:
        return _FakeRect()

    def click_input(self, coords: tuple[int, int]) -> None:
        self.clicked_at = coords
        self.events.append(("click", coords))

    def descendants(self, **_kwargs) -> list[_FakeControl]:
        return []


class _FailingClickWindow(_FakeWindow):
    def click_input(self, coords: tuple[int, int]) -> None:
        raise OSError("simulated click failure")


class _FakeProcess:
    pid = 123
    info = {"name": "Launcher.exe"}


class RockstarLoginAutomationTests(unittest.TestCase):
    def test_fill_login_keeps_rockstar_window_wait(self) -> None:
        with patch.object(
            login_automation,
            "fill_rockstar_browser_login",
            return_value=(False, "not found"),
        ) as fill_rockstar:
            login_automation.fill_login("rockstar", "nice", timeout_seconds=15)

        fill_rockstar.assert_called_once_with("nice", 20)

    def test_paste_text_focuses_clicks_and_waits_for_field(self) -> None:
        events = []
        clipboard = _clipboard_stub(events)
        control = _FakePasteControl(events, clipboard.state)
        with patch.dict(
            sys.modules,
            {"pywinauto": types.SimpleNamespace(clipboard=clipboard)},
        ), patch.object(
            login_automation.time,
            "sleep",
            side_effect=lambda delay: events.append(("sleep", delay)),
        ):
            result = login_automation.paste_text(control, "test@example.test")

        self.assertTrue(result)
        self.assertEqual(
            events[:4],
            [
                ("clipboard_open",),
                ("clipboard_empty",),
                ("clipboard", "test@example.test", 13),
                ("clipboard_close",),
            ],
        )
        self.assertEqual(
            [event for event in events if event[0] == "sleep"],
            [("sleep", 0.08), ("sleep", 0.02), ("sleep", 0.08)],
        )
        self.assertIn(("type", "^v", {"pause": 0.04, "with_spaces": True}), events)
        self.assertEqual(control.get_value(), "test@example.test")

    def test_paste_text_fails_when_field_does_not_receive_text(self) -> None:
        events = []
        clipboard = _clipboard_stub(events)
        control = _FakePasteControl(events, clipboard.state, apply_paste=False)
        with patch.dict(
            sys.modules,
            {"pywinauto": types.SimpleNamespace(clipboard=clipboard)},
        ):
            result = login_automation.paste_text(control, "test@example.test")

        self.assertFalse(result)
        self.assertEqual(control.get_value(), "")

    def test_password_field_verifies_a_nonempty_masked_value(self) -> None:
        control = _FakeControl("Edit")
        control.get_value = lambda: "••••••"

        self.assertTrue(
            login_automation._field_value_matches(
                control,
                "saved-password",
                previous_value="",
                password_field=True,
            )
        )

    def test_rockstar_field_uses_uia_value_pattern_and_verifies_it(self) -> None:
        field = _FakeEditableControl("Edit", name="Email")

        with patch.object(login_automation.time, "sleep") as sleep:
            result = login_automation._set_rockstar_field(field, "saved-user")

        self.assertTrue(result)
        self.assertEqual(field.value, "saved-user")
        sleep.assert_called_once_with(0.08)

    def test_clipboard_is_closed_when_writing_fails(self) -> None:
        events = []
        clipboard = _clipboard_stub(events)

        def fail_write(text: str, text_format: int) -> None:
            events.append(("clipboard", text, text_format))
            raise OSError("clipboard is busy")

        clipboard.win32clipboard.SetClipboardText = fail_write
        with patch.dict(
            sys.modules,
            {"pywinauto": types.SimpleNamespace(clipboard=clipboard)},
        ), self.assertRaisesRegex(OSError, "Windows clipboard operation failed"):
            login_automation._set_clipboard_text("test text")

        self.assertIn(("clipboard_close",), events)

    def test_uia_login_fields_use_label_and_password_metadata(self) -> None:
        email = _FakeControl("Edit", name="Email")
        password = _FakeControl("Edit", name="Edit", is_password=True)
        window = types.SimpleNamespace(descendants=lambda: [email, password])

        username_field, password_field = login_automation._find_login_fields(window)

        self.assertIs(username_field, email)
        self.assertIs(password_field, password)

    def test_uia_login_fields_fall_back_to_ordered_edit_controls(self) -> None:
        username = _FakeControl("Edit")
        password = _FakeControl("Edit")
        window = types.SimpleNamespace(descendants=lambda: [username, password])

        username_field, password_field = login_automation._find_login_fields(window)

        self.assertIs(username_field, username)
        self.assertIs(password_field, password)

    def test_uia_uses_unlabelled_second_edit_as_password(self) -> None:
        email = _FakeControl("Edit", name="Email")
        password = _FakeControl("Edit")
        window = types.SimpleNamespace(descendants=lambda: [email, password])

        username_field, password_field = login_automation._find_login_fields(window)

        self.assertIs(username_field, email)
        self.assertIs(password_field, password)

    def test_rockstar_window_detection_accepts_generic_sign_in_title(self) -> None:
        window = _FakeWindow([])

        found = login_automation._find_rockstar_sign_in_window(
            [window],
            {123: "launcher.exe"},
        )

        self.assertIs(found, window)

    def test_rockstar_authentication_class_does_not_require_known_pid(self) -> None:
        window = _FakeWindow(
            [],
            process_id=999,
            class_name="Rockstar Games Authentication",
            title="",
        )

        found = login_automation._find_rockstar_sign_in_window([window], {})

        self.assertIs(found, window)

    def test_rockstar_window_detection_accepts_unique_untitled_webview(self) -> None:
        window = _FakeWindow([], class_name="Chrome_WidgetWin_0", title="")

        found = login_automation._find_rockstar_sign_in_window(
            [window],
            {123: "rockstargameslauncher.exe"},
        )

        self.assertIs(found, window)

    def test_rockstar_window_detection_prefers_active_candidate(self) -> None:
        inactive = _FakeWindow(
            [],
            process_id=123,
            class_name="Qt5QWindowIcon",
            title="Rockstar Games Launcher",
        )
        active = _FakeWindow(
            [],
            process_id=124,
            class_name="Qt5QWindowIcon",
            title="Rockstar Games Launcher",
            active=True,
        )

        found = login_automation._find_rockstar_sign_in_window(
            [inactive, active],
            {123: "launcher.exe", 124: "launcher.exe"},
        )

        self.assertIs(found, active)

    def test_specific_rockstar_sign_in_window_wins_multiple_active_candidates(self) -> None:
        target = _FakeWindow(
            [],
            process_id=123,
            class_name="Rockstar Games Authentication",
            title="Rockstar Games - Sign In",
            active=True,
        )
        generic_sign_in = _FakeWindow(
            [],
            process_id=124,
            class_name="Chrome_WidgetWin_0",
            title="Sign In",
            active=True,
        )
        generic_login = _FakeWindow(
            [],
            process_id=125,
            class_name="Qt5QWindowIcon",
            title="Login",
            active=True,
        )

        found = login_automation._find_rockstar_sign_in_window(
            [generic_sign_in, target, generic_login],
            {123: "socialclubhelper.exe", 124: "launcher.exe", 125: "launcher.exe"},
        )

        self.assertIs(found, target)

    def test_rockstar_process_detection_uses_install_directory(self) -> None:
        self.assertTrue(
            login_automation._is_rockstar_process(
                "RockstarGameService.exe",
                "C:/Program Files/Rockstar Games/Launcher/Service.exe",
            )
        )

    def test_window_snapshot_redacts_credentials_and_includes_window_metadata(self) -> None:
        window = _FakeWindow(
            [],
            process_id=987,
            class_name="Qt5QWindowIcon",
            title="Launcher - saved-user@example.test saved-password",
        )

        snapshot = login_automation._format_rockstar_window_snapshot(
            [window],
            {987: ("Launcher.exe", r"C:\Program Files\Rockstar Games\Launcher.exe")},
            ("saved-user@example.test", "saved-password"),
        )

        self.assertIn("pid=987", snapshot)
        self.assertIn("class=Qt5QWindowIcon", snapshot)
        self.assertIn("Launcher -", snapshot)
        self.assertNotIn("saved-user@example.test", snapshot)
        self.assertNotIn("saved-password", snapshot)

    def test_missing_rockstar_credentials_return_without_waiting(self) -> None:
        with patch.object(
            login_automation.accounts,
            "load_account_credentials",
            return_value={"username": "", "password": ""},
        ), patch.object(login_automation.time, "monotonic") as monotonic:
            success, message = login_automation.fill_rockstar_browser_login("Nice")

        self.assertFalse(success)
        self.assertIn("missing for this account", message)
        monotonic.assert_not_called()

    def test_rockstar_targets_and_verifies_uia_fields_before_submission(self) -> None:
        events = []
        window = _FakeWindow(events)
        clipboard = _clipboard_stub(events)
        send_keys = Mock()
        send_keys.side_effect = lambda keys, **kwargs: events.append(
            ("keys", keys, kwargs)
        )
        username = _FakeControl("Edit", name="Email")
        password = _FakeControl("Edit", name="Password", is_password=True)
        uia_window = types.SimpleNamespace()
        native_desktop = types.SimpleNamespace(windows=lambda: [window])
        uia_desktop = types.SimpleNamespace(
            window=Mock(return_value=uia_window)
        )

        def create_desktop(backend: str) -> types.SimpleNamespace:
            events.append(("backend", backend))
            return native_desktop if backend == "win32" else uia_desktop

        pywinauto = types.ModuleType("pywinauto")
        pywinauto.__path__ = []
        pywinauto.Desktop = create_desktop
        pywinauto.clipboard = clipboard
        keyboard = types.ModuleType("pywinauto.keyboard")
        keyboard.send_keys = send_keys
        psutil = types.ModuleType("psutil")
        psutil.Error = OSError
        psutil.process_iter = lambda _attrs: [_FakeProcess()]
        comtypes = types.ModuleType("comtypes")
        comtypes.COMError = type("COMError", (Exception,), {})

        with patch.dict(
            sys.modules,
            {
                "pywinauto": pywinauto,
                "pywinauto.keyboard": keyboard,
                "psutil": psutil,
                "comtypes": comtypes,
            },
        ), patch.object(login_automation.time, "sleep"), patch.object(
            login_automation.time,
            "monotonic",
            side_effect=[0, 0.1, 1],
        ), patch.object(
            login_automation.accounts,
            "load_account_credentials",
            side_effect=lambda platform, name: (
                events.append(("load", platform, name))
                or {"username": "saved-user", "password": "saved-password"}
            ),
        ), patch.object(
            login_automation,
            "_find_login_fields",
            return_value=(username, password),
        ) as find_fields, patch.object(
            login_automation,
            "paste_text",
            side_effect=[True, True],
        ) as paste:
            success, message = login_automation.fill_rockstar_browser_login(
                "Nice",
                timeout_seconds=0.5,
            )

        self.assertTrue(success)
        self.assertIn("fields were verified", message)
        self.assertEqual(
            [event for event in events if event[0] == "backend"],
            [("backend", "win32"), ("backend", "uia")],
        )
        find_fields.assert_called_once_with(uia_window)
        paste.assert_has_calls(
            [
                call(username, "saved-user", password_field=False),
                call(password, "saved-password", password_field=True),
            ]
        )
        self.assertLess(
            next(index for index, event in enumerate(events) if event[0] == "load"),
            next(index for index, event in enumerate(events) if event[0] == "backend"),
        )
        send_keys.assert_called_once_with("{ENTER}", pause=0.05)

    def test_rockstar_does_not_submit_when_password_entry_is_unverified(self) -> None:
        window = _FakeWindow([])
        uia_window = types.SimpleNamespace()
        native_desktop = types.SimpleNamespace(windows=lambda: [window])
        uia_desktop = types.SimpleNamespace(
            window=Mock(return_value=uia_window)
        )
        pywinauto = types.ModuleType("pywinauto")
        pywinauto.__path__ = []
        pywinauto.Desktop = lambda backend: (
            native_desktop if backend == "win32" else uia_desktop
        )
        pywinauto.clipboard = _clipboard_stub([])
        keyboard = types.ModuleType("pywinauto.keyboard")
        keyboard.send_keys = Mock()
        psutil = types.ModuleType("psutil")
        psutil.Error = OSError
        psutil.process_iter = lambda _attrs: [_FakeProcess()]
        comtypes = types.ModuleType("comtypes")
        comtypes.COMError = type("COMError", (Exception,), {})

        with patch.dict(
            sys.modules,
            {
                "pywinauto": pywinauto,
                "pywinauto.keyboard": keyboard,
                "psutil": psutil,
                "comtypes": comtypes,
            },
        ), patch.object(login_automation.time, "sleep"), patch.object(
            login_automation.time,
            "monotonic",
            side_effect=[0, 0.1, 1],
        ), patch.object(
            login_automation.accounts,
            "load_account_credentials",
            return_value={"username": "saved-user", "password": "saved-password"},
        ), patch.object(
            login_automation,
            "_find_login_fields",
            return_value=(
                _FakeControl("Edit", name="Email"),
                _FakeControl("Edit", name="Password", is_password=True),
            ),
        ), patch.object(
            login_automation,
            "paste_text",
            side_effect=[True, False],
        ), patch.object(keyboard, "send_keys") as send_keys:
            success, message = login_automation.fill_rockstar_browser_login(
                "Nice",
                timeout_seconds=0.5,
            )

        self.assertFalse(success)
        self.assertIn("password field did not accept the saved value", message)
        self.assertIn("no sign-in was submitted", message)
        send_keys.assert_not_called()

    def test_reports_if_sign_in_window_never_appears(self) -> None:
        pywinauto = types.ModuleType("pywinauto")
        pywinauto.__path__ = []
        pywinauto.Desktop = lambda backend: types.SimpleNamespace(windows=lambda: [])
        pywinauto.clipboard = _clipboard_stub([])
        keyboard = types.ModuleType("pywinauto.keyboard")
        keyboard.send_keys = Mock()
        psutil = types.ModuleType("psutil")
        psutil.Error = OSError
        psutil.process_iter = lambda _attrs: []

        with patch.dict(
            sys.modules,
            {
                "pywinauto": pywinauto,
                "pywinauto.keyboard": keyboard,
                "psutil": psutil,
            },
        ), patch.object(
            login_automation.accounts,
            "load_account_credentials",
            return_value={"username": "saved-user", "password": "saved-password"},
        ), patch.object(
            login_automation.time, "monotonic", side_effect=[0, 0, 46]
        ), patch.object(login_automation.time, "sleep") as sleep:
            success, message = login_automation.fill_rockstar_browser_login("Nice")

        self.assertFalse(success)
        self.assertIn("Rockstar launcher did not start", message)
        sleep.assert_called_once_with(0.2)

    def test_reports_window_snapshot_when_rockstar_process_has_no_matching_window(self) -> None:
        window = _FakeWindow(
            [],
            process_id=987,
            class_name="Qt5QWindowIcon",
            title="Launcher - saved-user@example.test",
        )
        pywinauto = types.ModuleType("pywinauto")
        pywinauto.__path__ = []
        pywinauto.Desktop = lambda backend: types.SimpleNamespace(windows=lambda: [window])
        pywinauto.clipboard = _clipboard_stub([])
        keyboard = types.ModuleType("pywinauto.keyboard")
        keyboard.send_keys = Mock()
        psutil = types.ModuleType("psutil")
        psutil.Error = OSError
        psutil.process_iter = lambda _attrs: [_FakeProcess()]

        with patch.dict(
            sys.modules,
            {
                "pywinauto": pywinauto,
                "pywinauto.keyboard": keyboard,
                "psutil": psutil,
            },
        ), patch.object(
            login_automation.accounts,
            "load_account_credentials",
            return_value={
                "username": "saved-user@example.test",
                "password": "saved-password",
            },
        ), patch.object(
            login_automation.time, "monotonic", side_effect=[0, 0, 46]
        ), patch.object(login_automation.time, "sleep"):
            success, message = login_automation.fill_rockstar_browser_login("Nice")

        self.assertFalse(success)
        self.assertIn("Window snapshot", message)
        self.assertIn("pid=987", message)
        self.assertNotIn("saved-user@example.test", message)
        self.assertNotIn("saved-password", message)

    def test_reports_field_failure_without_submitting_when_window_was_detected(self) -> None:
        window = _FailingClickWindow(
            [],
            process_id=123,
            class_name="Rockstar Games Authentication",
            title="Rockstar Games - Sign In",
        )
        uia_window = types.SimpleNamespace(descendants=lambda: [])
        pywinauto = types.ModuleType("pywinauto")
        pywinauto.__path__ = []
        pywinauto.Desktop = lambda backend: (
            types.SimpleNamespace(windows=lambda: [window])
            if backend == "win32"
            else types.SimpleNamespace(
                window=lambda handle: uia_window if handle == 456 else None
            )
        )
        pywinauto.clipboard = _clipboard_stub([])
        keyboard = types.ModuleType("pywinauto.keyboard")
        keyboard.send_keys = Mock()
        psutil = types.ModuleType("psutil")
        psutil.Error = OSError
        psutil.process_iter = lambda _attrs: [_FakeProcess()]

        with patch.dict(
            sys.modules,
            {
                "pywinauto": pywinauto,
                "pywinauto.keyboard": keyboard,
                "psutil": psutil,
            },
        ), patch.object(
            login_automation.accounts,
            "load_account_credentials",
            return_value={"username": "saved-user", "password": "saved-password"},
        ), patch.object(
            login_automation.time, "monotonic", side_effect=[0, 0, 46]
        ), patch.object(login_automation.time, "sleep"):
            success, message = login_automation.fill_rockstar_browser_login("Nice")

        self.assertFalse(success)
        self.assertIn("sign-in window was detected", message)
        self.assertIn("UIA fields missing (username=no, password=no)", message)
        self.assertIn("no sign-in was submitted", message)
        self.assertNotIn("saved-user", message)
        self.assertNotIn("saved-password", message)


class PlatformProcessDetectionTests(unittest.TestCase):
    def test_riot_client_window_process_is_recognized(self) -> None:
        self.assertTrue(
            login_automation._is_target_process("Riot Client.exe", "riot")
        )


if __name__ == "__main__":
    unittest.main()
