import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from interface.main_window import MainWindow
from interface.system_manager_page import SystemManagerPage


class SystemManagerUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def test_manager_has_all_requested_sections(self) -> None:
        page = SystemManagerPage()
        names = [page.tabs.tabText(index) for index in range(page.tabs.count())]

        self.assertIn("Hardware Detection", names)
        self.assertIn("GPU Drivers", names)
        self.assertIn("Chipset & Motherboard Drivers", names)
        self.assertIn("ESSENTIAL WINDOWS COMPONENTS", names)
        self.assertIn("ULTIMATE PERFORMANCE MODE", names)
        self.assertIn("Download Manager", names)
        self.assertIn("Installation History", names)
        page.deleteLater()

    def test_sidebar_item_is_below_auto_sign_in_and_opens_manager(self) -> None:
        empty_profiles = {
            "epic": [],
            "steam": [],
            "rockstar": [],
            "riot": [],
            "discord": [],
        }
        with patch(
            "interface.main_window.app_settings.load",
            return_value={"theme": "dark", "accent": "#8B5CF6"},
        ), patch(
            "interface.main_window.accounts.load_accounts",
            return_value=empty_profiles,
        ), patch(
            "interface.main_window.launcher.detect_all",
            return_value={
                "epic": None,
                "steam": None,
                "rockstar": None,
                "riot": None,
                "discord": None,
            },
        ), patch(
            "interface.main_window.activity.record"
        ), patch(
            "interface.main_window.activity.list_events",
            return_value=[],
        ), patch(
            "interface.main_window.usb_detection.scan_configured_usb_drives",
            return_value=(),
        ), patch.object(
            MainWindow, "_process_is_running", return_value=False
        ), patch.object(
            MainWindow, "_refresh_license"
        ), patch.object(
            SystemManagerPage, "refresh"
        ):
            window = MainWindow()
            nav_text = [
                button.toolTip() or button.text().replace("\n", " ")
                for button in window.nav_buttons
            ]
            self.assertEqual(nav_text[6], "Auto Sign In")
            self.assertEqual(
                window.nav_buttons[7].toolTip(),
                "GHANDOUR DRIVER & SYSTEM MANAGER",
            )
            window.nav_buttons[7].click()
            self.assertEqual(window.pages.currentIndex(), 7)
            self.assertTrue(window.nav_buttons[7].isChecked())
            self.assertEqual(window.nav_buttons[8].text(), "🧹 WINDOWS OPTIMIZER")
            window.nav_buttons[8].click()
            self.assertEqual(window.pages.currentIndex(), 8)
            window.close()


if __name__ == "__main__":
    unittest.main()
