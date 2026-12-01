import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import licensing
import licensing_server


class LicensingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        patcher = patch.object(
            licensing_server,
            "DATABASE_PATH",
            Path(self.temp.name) / "license.sqlite3",
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.temp.cleanup)
        licensing_server.initialize_database()

    def test_key_is_24_characters_before_formatting(self) -> None:
        key = licensing_server.generate_key()
        self.assertEqual(len(licensing_server.normalize_key(key)), 24)
        self.assertEqual(key.count("-"), 5)

    def test_verified_reward_issues_exactly_one_key(self) -> None:
        first = licensing_server.grant_verified_license("reward-transaction-123456")
        duplicate = licensing_server.grant_verified_license("reward-transaction-123456")
        self.assertEqual(first["status"], "active")
        self.assertEqual(duplicate["status"], "duplicate")
        self.assertEqual(
            len(licensing_server.normalize_key(first["key"])),
            24,
        )

    def test_validate_expiration_and_revocation(self) -> None:
        issued = licensing_server.grant_verified_license("verified-transaction-987654")
        key = issued["key"]
        result, status = licensing_server.validate_license({
            "key": key,
            "username": "GHANDOUR",
            "application_version": "1.2",
        })
        self.assertEqual(status, 200)
        self.assertEqual(result["status"], "active")
        self.assertTrue(licensing_server.revoke_license(key))
        revoked, revoked_status = licensing_server.validate_license({
            "key": key,
            "username": "GHANDOUR",
        })
        self.assertEqual(revoked_status, 403)
        self.assertEqual(revoked["status"], "revoked")

    def test_lifetime_developer_license_stays_active(self) -> None:
        issued = licensing_server.issue_lifetime_developer_license()
        self.assertEqual(issued["license_type"], "lifetime")
        licensing_server.expire_old_licenses()
        result, status = licensing_server.validate_license({
            "key": issued["key"],
            "username": "GHANDOUR",
        })
        self.assertEqual(status, 200)
        self.assertEqual(result["license_type"], "lifetime")
        self.assertIsNone(result["expires_at"])

    def test_api_url_requires_https_in_production(self) -> None:
        self.assertTrue(licensing.validate_api_url("https://licenses.example.com/api/v1"))
        self.assertTrue(licensing.validate_api_url("http://127.0.0.1:8095/api/v1"))
        self.assertFalse(licensing.validate_api_url("http://licenses.example.com/api/v1"))

    def test_client_accepts_server_verified_lifetime_license(self) -> None:
        payload = {
            "status": "active",
            "license_type": "lifetime",
            "expires_at": None,
            "remaining_seconds": 0,
        }
        with patch.object(licensing, "_request_json", return_value=payload), patch.object(
            licensing, "save_license_session"
        ) as save:
            result = licensing.validate_license("ABCD-EFGH-1234-IJKL-5678-MNOP")
        self.assertTrue(result.valid)
        self.assertTrue(result.lifetime)
        save.assert_called_once()

    def test_normalize_key_is_fixed_and_uppercase(self) -> None:
        self.assertEqual(
            licensing.normalize_key(" ab12-cd34-ef56 "),
            "AB12CD34EF56",
        )


if __name__ == "__main__":
    unittest.main()
