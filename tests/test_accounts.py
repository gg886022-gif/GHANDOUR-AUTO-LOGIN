import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import accounts
import config


class AccountProfileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.accounts_path = Path(self.temp_dir.name) / "accounts.txt"
        self.settings_path = Path(self.temp_dir.name) / "settings.txt"
        with patch.object(config, "DATA_DIR", Path(self.temp_dir.name)), patch.object(
            config, "ACCOUNTS_FILE", self.accounts_path
        ), patch.object(config, "SETTINGS_FILE", self.settings_path):
            config.ensure_data_directories()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_add_and_remove_profile_label(self) -> None:
        with patch.object(config, "DATA_DIR", Path(self.temp_dir.name)), patch.object(
            config, "ACCOUNTS_FILE", self.accounts_path
        ), patch.object(config, "SETTINGS_FILE", self.settings_path):
            accounts.add_account("steam", "  Main  ")
            self.assertEqual(accounts.load_accounts()["steam"], ["Main"])
            accounts.remove_account("steam", "Main")
            self.assertEqual(accounts.load_accounts()["steam"], [])

    def test_duplicate_profile_name_is_rejected_case_insensitively(self) -> None:
        with patch.object(config, "DATA_DIR", Path(self.temp_dir.name)), patch.object(
            config, "ACCOUNTS_FILE", self.accounts_path
        ), patch.object(config, "SETTINGS_FILE", self.settings_path):
            accounts.add_account("epic", "Primary")
            with self.assertRaisesRegex(ValueError, "already exists"):
                accounts.add_account("epic", "primary")

    def test_corrupt_profile_file_is_reported(self) -> None:
        self.accounts_path.write_text("{", encoding="utf-8")
        with patch.object(config, "DATA_DIR", Path(self.temp_dir.name)), patch.object(
            config, "ACCOUNTS_FILE", self.accounts_path
        ), patch.object(config, "SETTINGS_FILE", self.settings_path):
            with self.assertRaisesRegex(ValueError, "Could not read"):
                accounts.load_accounts()

    def test_edit_profile_label(self) -> None:
        with patch.object(config, "DATA_DIR", Path(self.temp_dir.name)), patch.object(
            config, "ACCOUNTS_FILE", self.accounts_path
        ), patch.object(config, "SETTINGS_FILE", self.settings_path):
            accounts.add_account("epic", "Primary")
            accounts.edit_account("epic", "Primary", "Main Epic")
            self.assertEqual(accounts.load_accounts()["epic"], ["Main Epic"])

    def test_discord_profile_is_supported(self) -> None:
        with patch.object(config, "DATA_DIR", Path(self.temp_dir.name)), patch.object(
            config, "ACCOUNTS_FILE", self.accounts_path
        ), patch.object(config, "SETTINGS_FILE", self.settings_path):
            accounts.add_account("discord", "Nice")
            self.assertEqual(accounts.load_accounts()["discord"], ["Nice"])

    def test_missing_saved_credentials_are_reported(self) -> None:
        with patch.object(config, "DATA_DIR", Path(self.temp_dir.name)), patch.object(
            config, "ACCOUNTS_FILE", self.accounts_path
        ), patch.object(config, "CREDENTIALS_FILE", Path(self.temp_dir.name) / "credentials.json"):
            credential = accounts.load_account_credentials("rockstar", "nice")
            self.assertEqual(credential, {"username": "", "password": ""})

    def test_malformed_credential_structure_is_reported(self) -> None:
        credentials_path = Path(self.temp_dir.name) / "credentials.json"
        credentials_path.write_text('{"rockstar":"invalid"}\n', encoding="utf-8")
        with patch.object(config, "DATA_DIR", Path(self.temp_dir.name)), patch.object(
            config, "ACCOUNTS_FILE", self.accounts_path
        ), patch.object(config, "CREDENTIALS_FILE", credentials_path), patch.object(
            config,
            "CREDENTIALS_TEXT_FILE",
            Path(self.temp_dir.name) / "missing-credentials.txt",
        ):
            with self.assertRaisesRegex(ValueError, "invalid format"):
                accounts.load_account_credentials("rockstar", "nice")

    def test_text_credentials_source_is_used_as_fallback_case_insensitively(self) -> None:
        credentials_path = Path(self.temp_dir.name) / "credentials.json"
        text_path = Path(self.temp_dir.name) / "credentials.txt"
        text_path.write_text(
            "[ROCKSTAR:Nice]\nusername = player@example.test\npassword = test-pass\n",
            encoding="utf-8",
        )
        with patch.object(config, "DATA_DIR", Path(self.temp_dir.name)), patch.object(
            config, "ACCOUNTS_FILE", self.accounts_path
        ), patch.object(config, "CREDENTIALS_FILE", credentials_path), patch.object(
            config, "CREDENTIALS_TEXT_FILE", text_path
        ):
            credential = accounts.load_account_credentials("rockstar", "nice")
        self.assertEqual(
            credential,
            {"username": "player@example.test", "password": "test-pass"},
        )

    def test_json_credentials_match_profile_name_case_insensitively(self) -> None:
        credentials_path = Path(self.temp_dir.name) / "credentials.json"
        credentials_path.write_text(
            '{"rockstar":{"nice":{"username":"player@example.test","password":"encrypted"}}}\n',
            encoding="utf-8",
        )
        with patch.object(config, "DATA_DIR", Path(self.temp_dir.name)), patch.object(
            config, "ACCOUNTS_FILE", self.accounts_path
        ), patch.object(config, "CREDENTIALS_FILE", credentials_path), patch.object(
            config,
            "CREDENTIALS_TEXT_FILE",
            Path(self.temp_dir.name) / "missing-credentials.txt",
        ), patch.object(accounts, "_unprotect", return_value="test-pass"):
            credential = accounts.load_account_credentials("rockstar", "Nice")
        self.assertEqual(
            credential,
            {"username": "player@example.test", "password": "test-pass"},
        )



if __name__ == "__main__":
    unittest.main()
