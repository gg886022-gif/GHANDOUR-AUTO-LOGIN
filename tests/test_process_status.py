import types
import unittest
from unittest.mock import patch

from interface.main_window import MainWindow


class _ProcessStatus:
    _running_processes_checked_at = 0.0
    _running_processes: set[str] = set()


class ProcessStatusTests(unittest.TestCase):
    def test_running_process_refresh_uses_process_names(self) -> None:
        status = _ProcessStatus()
        processes = [
            types.SimpleNamespace(info={"name": "Riot Client.exe"}),
            types.SimpleNamespace(info={"name": "Launcher.exe"}),
        ]
        with patch("interface.main_window.time.monotonic", return_value=20), patch(
            "interface.main_window.psutil.process_iter",
            return_value=processes,
        ) as process_iter:
            MainWindow._refresh_running_processes(status)

        process_iter.assert_called_once_with(["name"])
        self.assertEqual(
            status._running_processes,
            {"riot client.exe", "launcher.exe"},
        )


if __name__ == "__main__":
    unittest.main()
