import sys
import os

from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import QIcon

import config
import activity
import licensing
from interface.main_window import MainWindow
from interface.styles import APPLICATION_STYLE
from interface.license_window import LicenseWindow


APP_USER_MODEL_ID = "Ghandour.AutoLogin"


def configure_windows_identity(app: QApplication) -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            APP_USER_MODEL_ID
        )
    except (AttributeError, OSError):
        pass

    ico_path = os.path.join(config.RESOURCE_ROOT, "logo.ico")
    png_path = os.path.join(config.RESOURCE_ROOT, "logo.png")
    icon_path = ico_path if os.path.isfile(ico_path) else png_path
    icon = QIcon(icon_path)
    app.setWindowIcon(icon)
    if getattr(sys, "frozen", False):
        try:
            import win32com.client

            desktop = os.path.join(os.environ["USERPROFILE"], "Desktop")
            shortcut_path = os.path.join(desktop, "GHANDOUR AUTO LOGIN.lnk")
            shell = win32com.client.Dispatch("WScript.Shell")
            shortcut = shell.CreateShortCut(shortcut_path)
            shortcut.TargetPath = sys.executable
            shortcut.WorkingDirectory = os.path.dirname(sys.executable)
            shortcut.IconLocation = (
                f"{sys.executable},0" if os.path.isfile(ico_path) else icon_path
            )
            shortcut.Description = "GHANDOUR AUTO LOGIN"
            shortcut.Save()
        except (ImportError, OSError, KeyError, AttributeError):
            pass


def main() -> int:
    config.ensure_data_directories()
    app = QApplication(sys.argv)
    app.setApplicationName(config.APP_NAME)
    configure_windows_identity(app)
    app.setStyleSheet(APPLICATION_STYLE)

    socket = QLocalSocket()
    socket.connectToServer("GHANDOUR_AUTO_LOGIN_PORTABLE")
    if socket.waitForConnected(500):
        return 0

    server = QLocalServer()
    QLocalServer.removeServer("GHANDOUR_AUTO_LOGIN_PORTABLE")
    if not server.listen("GHANDOUR_AUTO_LOGIN_PORTABLE"):
        QMessageBox.critical(
            None,
            "Already running",
            "GHANDOUR AUTO LOGIN is already running.",
        )
        return 0
    app._single_instance_server = server

    licensing.ensure_local_backend()
    license_window = LicenseWindow()
    license_window.verify_saved_session()
    if license_window.exec() != license_window.Accepted:
        return 0
    app._license_window = license_window

    try:
        window = MainWindow()
        activity.record("startup", "Application started", f"Version {config.APP_VERSION}")
    except (OSError, ValueError) as error:
        QMessageBox.critical(None, "Startup error", str(error))
        return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
