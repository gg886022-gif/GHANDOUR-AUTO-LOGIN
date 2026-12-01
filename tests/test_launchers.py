import unittest
from pathlib import Path
from unittest.mock import patch

import launcher
from launchers import discord, riot


class LauncherTests(unittest.TestCase):
    def test_discord_is_supported(self) -> None:
        self.assertIn("discord", launcher.INTEGRATIONS)

    def test_discord_launch_reports_missing_installation(self) -> None:
        with patch.object(discord, "find_executable", return_value=None):
            success, message = discord.launch()
        self.assertFalse(success)
        self.assertIn("Discord", message)

    def test_riot_detection_includes_custom_install_location(self) -> None:
        expected = Path(r"C:\Riot Games") / "Riot Client/RiotClientServices.exe"
        with patch.object(
            riot,
            "find_installed_executable",
            side_effect=lambda _name, paths: str(expected) if expected in paths else None,
        ):
            self.assertEqual(riot.find_executable(), str(expected))


if __name__ == "__main__":
    unittest.main()
