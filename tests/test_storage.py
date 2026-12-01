import tempfile
import unittest
import json
from pathlib import Path
from unittest.mock import patch

import app_settings
import backup
import config


class StorageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.accounts_path = root / "accounts.txt"
        self.settings_path = root / "settings.txt"
        self.accounts_path.write_text(
            '{"epic":["Primary"],"steam":[],"rockstar":[],"riot":[]}\n',
            encoding="utf-8",
        )
        self.settings_path.write_text("{}\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_frozen_app_data_root_uses_executable_directory(self) -> None:
        executable = Path(self.temp_dir.name) / "GHANDOUR AUTO LOGIN.exe"
        with patch.object(config.sys, "frozen", True, create=True), patch.object(
            config.sys, "executable", str(executable)
        ):
            self.assertEqual(config._application_root(), executable.parent.resolve())

    def test_settings_round_trip(self) -> None:
        with patch.object(config, "ACCOUNTS_FILE", self.accounts_path), patch.object(
            config, "SETTINGS_FILE", self.settings_path
        ):
            settings = app_settings.load()
            settings["theme"] = "light"
            app_settings.save(settings)
            self.assertEqual(app_settings.load()["theme"], "light")

    def test_backup_and_restore(self) -> None:
        root = Path(self.temp_dir.name)
        backup_path = root / "backup.json"
        with patch.object(config, "ACCOUNTS_FILE", self.accounts_path), patch.object(
            config, "SETTINGS_FILE", self.settings_path
        ):
            backup.create_backup(str(backup_path))
            self.settings_path.write_text('{"theme":"light"}\n', encoding="utf-8")
            backup.restore_backup(str(backup_path))
            self.assertIn("epic", json.loads(
                self.accounts_path.read_text(encoding="utf-8")
            ))


if __name__ == "__main__":
    unittest.main()
