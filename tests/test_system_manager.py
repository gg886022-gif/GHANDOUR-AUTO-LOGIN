import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import system_manager


class _DownloadResponse:
    def __init__(self, content: bytes, url: str) -> None:
        self.content = content
        self.url = url
        self.headers = {"Content-Length": str(len(content))}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def geturl(self) -> str:
        return self.url

    def read(self, size: int) -> bytes:
        chunk, self.content = self.content[:size], self.content[size:]
        return chunk


class SystemManagerTests(unittest.TestCase):
    def test_motherboard_vendor_is_mapped_to_supported_official_sources(self) -> None:
        self.assertEqual(
            system_manager.motherboard_support_vendor("ASUSTeK COMPUTER INC."),
            "ASUS",
        )
        self.assertEqual(
            system_manager.motherboard_support_vendor("Micro-Star International"),
            "MSI",
        )
        self.assertIsNone(
            system_manager.motherboard_support_vendor("Unknown Board Vendor")
        )

    def test_power_plan_parser_identifies_active_and_custom_plans(self) -> None:
        plans = system_manager.parse_power_plans(
            "Existing Power Schemes\n"
            "Power Scheme GUID: 381b4222-f694-41f0-9685-ff5bb260df2e  (Balanced)\n"
            "Power Scheme GUID: df68757d-28b4-4b3a-ad10-cd54b0210a53  "
            "(Ultimate Performance) *\n"
        )

        self.assertEqual(len(plans), 2)
        self.assertEqual(plans[0].name, "Balanced")
        self.assertFalse(plans[0].active)
        self.assertTrue(plans[1].active)

    def test_component_detection_marks_baseline_missing_and_optional_present(self) -> None:
        rows = system_manager.essential_component_rows(
            {
                "architecture": "64-bit",
                "components": {
                    "vc14x64": "",
                    "vc14x86": "14.40.33810",
                    "legacyVC": [
                        {
                            "DisplayName": "Microsoft Visual C++ 2013 Redistributable (x64)",
                            "DisplayVersion": "12.0.40664",
                        }
                    ],
                    "directXLegacyPresent": True,
                    "dotnetRuntimes": [
                        "Microsoft.NETCore.App 10.0.1",
                        "Microsoft.WindowsDesktop.App 10.0.1",
                    ],
                    "netFrameworkRelease": 533320,
                    "webViewVersion": "145.0.3800.1",
                    "xnaVersion": "",
                },
            }
        )
        by_key = {row["key"]: row for row in rows}

        self.assertEqual(by_key["vc14x64"]["required"], "Required")
        self.assertEqual(by_key["vc14x64"]["status"], "Missing")
        self.assertEqual(by_key["vc14x86"]["status"], "Installed")
        self.assertEqual(by_key["vc2013"]["installed_version"], "12.0.40664")
        self.assertEqual(by_key["dotnet"]["status"], "Installed")
        self.assertIn("WindowsDesktop.App", by_key["dotnet"]["installed_version"])
        self.assertIn("4.8.1", by_key["netframework"]["installed_version"])
        self.assertEqual(by_key["xna"]["status"], "Missing")

    def test_x64_runtime_is_not_required_on_32_bit_windows(self) -> None:
        rows = system_manager.essential_component_rows(
            {"architecture": "32-bit", "components": {}}
        )
        x64 = next(row for row in rows if row["key"] == "vc14x64")

        self.assertEqual(x64["status"], "Not applicable")
        self.assertEqual(x64["required"], "Not required")

    def test_laptop_cannot_create_ultimate_plan(self) -> None:
        with patch.object(system_manager, "get_power_plans", return_value=()):
            with self.assertRaisesRegex(ValueError, "laptop systems"):
                system_manager.ensure_ultimate_power_plan(is_laptop=True)

    def test_missing_ultimate_plan_is_duplicated_and_verified(self) -> None:
        created_guid = "aaaa1111-bbbb-2222-cccc-333333333333"
        created = system_manager.PowerPlan(created_guid, "Ultimate Performance", False)
        with patch.object(
            system_manager,
            "get_power_plans",
            side_effect=[(), (created,)],
        ), patch.object(
            system_manager,
            "_run_powercfg",
            side_effect=[
                f"Power Scheme GUID: {{{created_guid}}} (Ultimate Performance)",
                "",
            ],
        ) as run_powercfg, patch.object(
            system_manager, "record_history"
        ):
            result = system_manager.ensure_ultimate_power_plan(is_laptop=False)

        self.assertEqual(result.guid, created_guid)
        self.assertEqual(run_powercfg.call_count, 2)

    def test_laptop_cannot_activate_high_performance_plan(self) -> None:
        plans = (
            system_manager.PowerPlan(
                guid=system_manager.HIGH_PERFORMANCE_GUID,
                name="High Performance",
                active=False,
            ),
        )
        with patch.object(system_manager, "get_power_plans", return_value=plans):
            with self.assertRaisesRegex(ValueError, "laptop systems"):
                system_manager.activate_power_plan(
                    system_manager.HIGH_PERFORMANCE_GUID,
                    is_laptop=True,
                )

    def test_oem_power_plan_is_detected_but_not_activated(self) -> None:
        oem_plan = system_manager.PowerPlan(
            "df68757d-28b4-4b3a-ad10-cd54b0210a53",
            "EXM Free Power Plan V5",
            False,
        )
        with patch.object(system_manager, "get_power_plans", return_value=(oem_plan,)):
            with self.assertRaisesRegex(ValueError, "OEM/custom plans"):
                system_manager.activate_power_plan(
                    oem_plan.guid,
                    is_laptop=False,
                )

    def test_activation_saves_original_plan_before_switching(self) -> None:
        original = system_manager.PowerPlan(
            system_manager.BALANCED_GUID, "Balanced", True
        )
        target = system_manager.PowerPlan(
            system_manager.HIGH_PERFORMANCE_GUID, "High Performance", False
        )
        activated = system_manager.PowerPlan(
            system_manager.HIGH_PERFORMANCE_GUID, "High Performance", True
        )
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "power-state.json"
            with patch.object(
                system_manager,
                "_state_path",
                return_value=state_path,
            ), patch.object(
                system_manager,
                "get_power_plans",
                side_effect=[(original, target), (original, activated)],
            ), patch.object(
                system_manager, "_run_powercfg", return_value=""
            ), patch.object(
                system_manager, "record_history"
            ):
                result = system_manager.activate_power_plan(
                    target.guid,
                    is_laptop=False,
                )

            saved = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(result.guid, target.guid)
            self.assertEqual(saved["original_guid"], original.guid)

    def test_restore_original_plan_switches_back_and_clears_saved_state(self) -> None:
        original = system_manager.PowerPlan(
            system_manager.BALANCED_GUID, "Balanced", False
        )
        active = system_manager.PowerPlan(
            system_manager.HIGH_PERFORMANCE_GUID, "High Performance", True
        )
        restored = system_manager.PowerPlan(
            system_manager.BALANCED_GUID, "Balanced", True
        )
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "power-state.json"
            state_path.write_text(
                json.dumps({"original_guid": original.guid}),
                encoding="utf-8",
            )
            with patch.object(
                system_manager,
                "_state_path",
                return_value=state_path,
            ), patch.object(
                system_manager,
                "get_power_plans",
                side_effect=[(original, active), (restored, active)],
            ), patch.object(
                system_manager, "_run_powercfg", return_value=""
            ), patch.object(
                system_manager, "record_history"
            ):
                result = system_manager.restore_original_power_plan()

            self.assertEqual(result.guid, original.guid)
            self.assertFalse(state_path.exists())

    def test_invalid_installer_signature_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            installer = Path(directory) / "installer.exe"
            installer.write_bytes(b"test installer")
            with patch.object(
                system_manager,
                "_run_powershell",
                return_value=json.dumps(
                    {"status": "NotSigned", "subject": ""}
                ),
            ):
                with self.assertRaisesRegex(ValueError, "signature is not valid"):
                    system_manager.verify_signed_installer(installer)

    def test_valid_signature_returns_sha256(self) -> None:
        content = b"official signed installer test"
        with tempfile.TemporaryDirectory() as directory:
            installer = Path(directory) / "installer.exe"
            installer.write_bytes(content)
            with patch.object(
                system_manager,
                "_run_powershell",
                return_value=json.dumps(
                    {
                        "status": "Valid",
                        "subject": "CN=Microsoft Corporation, O=Microsoft Corporation",
                    }
                ),
            ):
                result = system_manager.verify_signed_installer(installer)

        self.assertEqual(result["sha256"], hashlib.sha256(content).hexdigest())

    def test_unexpected_signer_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            installer = Path(directory) / "installer.msi"
            installer.write_bytes(b"installer")
            with patch.object(
                system_manager,
                "_run_powershell",
                return_value=json.dumps(
                    {"status": "Valid", "subject": "CN=Unknown Publisher"}
                ),
            ):
                with self.assertRaisesRegex(ValueError, "expected publisher"):
                    system_manager.verify_signed_installer(installer)

    def test_download_uses_official_catalog_and_verifies_before_publishing_file(self) -> None:
        content = b"official Microsoft installer sample"
        progress = []
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory) / "data"
            response = _DownloadResponse(
                content,
                "https://download.visualstudio.microsoft.com/package.exe",
            )
            with patch.object(system_manager.config, "DATA_DIR", data_dir), patch.object(
                system_manager.config, "ensure_data_directories"
            ), patch.object(
                system_manager, "urlopen", return_value=response
            ), patch.object(
                system_manager,
                "verify_signed_installer",
                return_value={
                    "path": "staging.exe",
                    "publisher": "CN=Microsoft Corporation",
                    "sha256": hashlib.sha256(content).hexdigest(),
                },
            ), patch.object(
                system_manager, "record_history"
            ):
                result = system_manager.download_official_component(
                    "vc14x86",
                    progress.append,
                )

            downloaded = Path(result["path"])
            self.assertTrue(downloaded.is_file())
            self.assertEqual(downloaded.read_bytes(), content)
            self.assertEqual(result["size"], str(len(content)))
            self.assertEqual(progress[-1], 100)

    def test_download_refuses_redirects_to_unapproved_hosts(self) -> None:
        content = b"not an accepted download"
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(system_manager.config, "DATA_DIR", Path(directory)), patch.object(
                system_manager.config, "ensure_data_directories"
            ), patch.object(
                system_manager,
                "urlopen",
                return_value=_DownloadResponse(content, "https://example.invalid/file.exe"),
            ):
                with self.assertRaisesRegex(ValueError, "redirected away"):
                    system_manager.download_official_component("vc14x86")


if __name__ == "__main__":
    unittest.main()
