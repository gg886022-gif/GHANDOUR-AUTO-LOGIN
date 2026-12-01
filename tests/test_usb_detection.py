import unittest
from unittest.mock import patch

import usb_detection
from interface.main_window import MainWindow


def _mask(*letters: str) -> int:
    return sum(1 << (ord(letter) - ord("A")) for letter in letters)


class _TextValue:
    def __init__(self) -> None:
        self.value = ""

    def setText(self, value: str) -> None:
        self.value = value


class _DashboardStub:
    def __init__(self, app_volume_root: str = "C:\\") -> None:
        self.usb_value = _TextValue()
        self.settings = {"auto_close_on_usb_removal": True}
        self._application_volume_root = app_volume_root
        self._application_volume_was_connected = False
        self.closed = False

    def close(self) -> None:
        self.closed = True


class UsbDetectionTests(unittest.TestCase):
    def test_startup_without_usb_is_disconnected(self) -> None:
        with patch.object(usb_detection, "_is_windows", return_value=True), patch.object(
            usb_detection, "_get_logical_drive_mask", return_value=_mask("C")
        ), patch.object(
            usb_detection, "_get_drive_type", return_value=3
        ):
            self.assertEqual(usb_detection.scan_configured_usb_drives(), ())

    def test_configured_usb_volume_is_detected(self) -> None:
        drive_types = {"C:\\": 3, "G:\\": usb_detection.DRIVE_REMOVABLE}
        with patch.object(usb_detection, "_is_windows", return_value=True), patch.object(
            usb_detection,
            "_get_logical_drive_mask",
            return_value=_mask("C", "G"),
        ), patch.object(
            usb_detection,
            "_get_drive_type",
            side_effect=lambda root: drive_types[root],
        ), patch.object(
            usb_detection, "_volume_is_accessible", return_value=True
        ), patch.object(
            usb_detection,
            "_has_project_launcher",
            side_effect=lambda root: root == "G:\\",
        ):
            self.assertEqual(
                usb_detection.scan_configured_usb_drives(),
                ("G:\\",),
            )

    def test_unrelated_removable_storage_does_not_count(self) -> None:
        with patch.object(usb_detection, "_is_windows", return_value=True), patch.object(
            usb_detection,
            "_get_logical_drive_mask",
            return_value=_mask("C", "E"),
        ), patch.object(
            usb_detection,
            "_get_drive_type",
            side_effect=lambda root: 3 if root == "C:\\" else 2,
        ), patch.object(
            usb_detection, "_volume_is_accessible", return_value=True
        ), patch.object(
            usb_detection, "_has_project_launcher", return_value=False
        ):
            self.assertEqual(usb_detection.scan_configured_usb_drives(), ())

    def test_multiple_configured_removable_volumes_are_all_reported(self) -> None:
        drive_types = {
            "C:\\": 3,
            "E:\\": usb_detection.DRIVE_REMOVABLE,
            "G:\\": usb_detection.DRIVE_REMOVABLE,
        }
        with patch.object(usb_detection, "_is_windows", return_value=True), patch.object(
            usb_detection,
            "_get_logical_drive_mask",
            return_value=_mask("C", "E", "G"),
        ), patch.object(
            usb_detection,
            "_get_drive_type",
            side_effect=lambda root: drive_types[root],
        ), patch.object(
            usb_detection, "_volume_is_accessible", return_value=True
        ), patch.object(
            usb_detection,
            "_has_project_launcher",
            side_effect=lambda root: root in ("E:\\", "G:\\"),
        ):
            self.assertEqual(
                usb_detection.scan_configured_usb_drives(),
                ("E:\\", "G:\\"),
            )

    def test_repeated_insertions_and_removals_are_scanned_fresh(self) -> None:
        masks = [
            _mask("C"),
            _mask("C", "G"),
            _mask("C"),
            _mask("C", "G"),
        ]
        drive_types = {"C:\\": 3, "G:\\": usb_detection.DRIVE_REMOVABLE}
        with patch.object(usb_detection, "_is_windows", return_value=True), patch.object(
            usb_detection,
            "_get_logical_drive_mask",
            side_effect=masks,
        ), patch.object(
            usb_detection,
            "_get_drive_type",
            side_effect=lambda root: drive_types[root],
        ), patch.object(
            usb_detection, "_volume_is_accessible", return_value=True
        ), patch.object(
            usb_detection,
            "_has_project_launcher",
            side_effect=lambda root: root == "G:\\",
        ):
            states = [
                usb_detection.scan_configured_usb_drives()
                for _ in range(len(masks))
            ]

        self.assertEqual(states, [(), ("G:\\",), (), ("G:\\",)])

    def test_volume_removed_during_scan_is_not_reported_connected(self) -> None:
        with patch.object(usb_detection, "_is_windows", return_value=True), patch.object(
            usb_detection,
            "_get_logical_drive_mask",
            return_value=_mask("G"),
        ), patch.object(
            usb_detection,
            "_get_drive_type",
            return_value=usb_detection.DRIVE_REMOVABLE,
        ), patch.object(
            usb_detection, "_volume_is_accessible", return_value=False
        ), patch.object(
            usb_detection, "_has_project_launcher", return_value=True
        ):
            self.assertEqual(usb_detection.scan_configured_usb_drives(), ())

    def test_removed_app_volume_is_detected_separately_from_marker(self) -> None:
        with patch.object(usb_detection, "_is_windows", return_value=True), patch.object(
            usb_detection,
            "_get_logical_drive_mask",
            return_value=_mask("C", "G"),
        ), patch.object(
            usb_detection,
            "_get_drive_type",
            side_effect=lambda root: 3 if root == "C:\\" else 2,
        ), patch.object(
            usb_detection, "_volume_is_accessible", return_value=True
        ):
            self.assertTrue(
                usb_detection.is_removable_volume_mounted("G:\\")
            )

        with patch.object(usb_detection, "_is_windows", return_value=True), patch.object(
            usb_detection,
            "_get_logical_drive_mask",
            return_value=_mask("C"),
        ):
            self.assertFalse(
                usb_detection.is_removable_volume_mounted("G:\\")
            )

    def test_temporary_detection_failure_returns_checking_state(self) -> None:
        with patch.object(usb_detection, "_is_windows", return_value=True), patch.object(
            usb_detection, "_get_logical_drive_mask", return_value=None
        ):
            self.assertIsNone(usb_detection.scan_configured_usb_drives())

    def test_dashboard_uses_fresh_state_and_shows_checking_when_unavailable(self) -> None:
        dashboard = _DashboardStub()
        with patch(
            "interface.main_window.usb_detection.scan_configured_usb_drives",
            side_effect=[None, (), ("G:\\",), ()],
        ):
            for expected in (
                "Checking...",
                "Disconnected",
                "Connected",
                "Disconnected",
            ):
                MainWindow._check_usb_state(dashboard)
                self.assertEqual(dashboard.usb_value.value, expected)

        self.assertFalse(dashboard.closed)

    def test_auto_close_only_applies_when_the_app_volume_is_removed(self) -> None:
        dashboard = _DashboardStub("G:\\")
        dashboard._application_volume_was_connected = True
        with patch(
            "interface.main_window.usb_detection.scan_configured_usb_drives",
            return_value=(),
        ), patch(
            "interface.main_window.usb_detection.is_removable_volume_mounted",
            return_value=False,
        ), patch("interface.main_window.activity.record") as record:
            MainWindow._check_usb_state(dashboard)

        self.assertEqual(dashboard.usb_value.value, "Disconnected")
        self.assertTrue(dashboard.closed)
        record.assert_called_once()

    def test_device_arrival_and_removal_messages_are_recognized(self) -> None:
        self.assertTrue(
            usb_detection.is_device_change_notification(
                usb_detection.WM_DEVICECHANGE,
                usb_detection.DBT_DEVICEARRIVAL,
            )
        )
        self.assertTrue(
            usb_detection.is_device_change_notification(
                usb_detection.WM_DEVICECHANGE,
                usb_detection.DBT_DEVICEREMOVECOMPLETE,
            )
        )
        self.assertFalse(
            usb_detection.is_device_change_notification(
                0,
                usb_detection.DBT_DEVICEARRIVAL,
            )
        )


if __name__ == "__main__":
    unittest.main()
