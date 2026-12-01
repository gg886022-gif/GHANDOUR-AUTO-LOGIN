import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import windows_manager


class WindowsManagerTests(unittest.TestCase):
    def test_cleanup_scan_has_safe_categories(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"TEMP": directory, "LOCALAPPDATA": directory}):
                result = windows_manager.scan_cleanup()
        self.assertIn("Windows temporary files", result)
        self.assertIn("User temporary files", result)
        self.assertIn("Recycle Bin", result)
        self.assertIn("Safe application caches", result)

    def test_critical_appx_is_rejected(self) -> None:
        with self.assertRaises(PermissionError):
            windows_manager.remove_appx(
                "microsoft.windows.startmenuexperiencehost",
                "current",
            )

    def test_tweak_catalog_has_only_explicit_safe_keys(self) -> None:
        self.assertIn("game_dvr", windows_manager.TWEAK_CATALOG)
        self.assertIn("visual_effects", windows_manager.TWEAK_CATALOG)
        for tweak in windows_manager.TWEAK_CATALOG.values():
            self.assertIn(tweak["risk"], ("Low", "Medium", "High"))

    def test_phase_one_catalog_profiles_and_dns_are_structured(self) -> None:
        self.assertGreater(len(windows_manager.ESSENTIAL_TWEAK_CATALOG), 5)
        self.assertGreater(len(windows_manager.ADVANCED_TWEAK_CATALOG), 5)
        self.assertGreater(len(windows_manager.PREFERENCE_TWEAK_CATALOG), 5)
        self.assertEqual(windows_manager.get_profile_keys("Clear"), set())
        self.assertGreater(len(windows_manager.get_profile_keys("Standard")), 0)
        self.assertIn("Cloudflare", windows_manager.DNS_PROVIDERS)

    def test_dns_status_requires_real_adapter_result(self) -> None:
        with patch.object(windows_manager, "_run_powershell", return_value='{"adapter":"","interfaceIndex":null,"dns":[]}'):
            result = windows_manager.get_dns_status()
        self.assertIsNone(result.get("interfaceIndex"))


class WindowsOptimizerUITests(unittest.TestCase):
    def test_optimizer_tabs_exist(self) -> None:
        from PySide6.QtWidgets import QApplication
        from interface.windows_optimizer_page import WindowsOptimizerPage

        application = QApplication.instance() or QApplication([])
        page = WindowsOptimizerPage()
        names = [page.tabs.tabText(index) for index in range(page.tabs.count())]
        self.assertIn("Windows Debloat", names)
        self.assertIn("Windows Cleanup", names)
        self.assertIn("Performance Tweaks", names)
        self.assertIn("Gaming / CPU / GPU", names)
        self.assertIn("Windows Fixes & Repair", names)
        self.assertIn("Windows Update", names)
        self.assertIn("Essential Tweaks", names)
        self.assertIn("Advanced Tweaks", names)
        self.assertIn("Customize Preferences", names)
        self.assertIn("Recommended Selections", names)
        self.assertIn("DNS Settings", names)
        self.assertIn("Performance Plans", names)
        page.deleteLater()


if __name__ == "__main__":
    unittest.main()
