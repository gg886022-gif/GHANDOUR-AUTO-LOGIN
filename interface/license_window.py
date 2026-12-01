import os
import webbrowser
from typing import Optional

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

import config
import licensing


class _LicenseWorker(QThread):
    succeeded = Signal(object)

    def __init__(self, key: str) -> None:
        super().__init__()
        self.key = key

    def run(self) -> None:
        self.succeeded.emit(licensing.validate_license(self.key))


class _SavedSessionWorker(QThread):
    succeeded = Signal(object)

    def run(self) -> None:
        self.succeeded.emit(licensing.verify_saved_session())


class LicenseWindow(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("GHANDOUR AUTO LOGIN - Activation")
        self.setWindowIcon(QIcon(str(config.RESOURCE_ROOT / "logo.png")))
        self.setModal(True)
        self.resize(620, 520)
        self.setMinimumSize(520, 460)
        self._license_result: Optional[licensing.LicenseResult] = None
        self._worker: Optional[QThread] = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        panel = QFrame()
        panel.setObjectName("card")
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(42, 34, 42, 34)
        panel_layout.setSpacing(14)

        logo = QLabel()
        logo.setAlignment(Qt.AlignCenter)
        logo.setPixmap(
            QPixmap(str(config.RESOURCE_ROOT / "logo.png")).scaled(
                82, 82, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
        )
        panel_layout.addWidget(logo)

        title = QLabel("GHANDOUR")
        title.setObjectName("pageTitle")
        title.setAlignment(Qt.AlignCenter)
        panel_layout.addWidget(title)

        subtitle = QLabel("AUTO LOGIN ACTIVATION")
        subtitle.setObjectName("subtitle")
        subtitle.setAlignment(Qt.AlignCenter)
        panel_layout.addWidget(subtitle)

        panel_layout.addSpacing(10)
        panel_layout.addWidget(QLabel("Username"))
        self.username = QLineEdit("GHANDOUR")
        self.username.setReadOnly(True)
        panel_layout.addWidget(self.username)

        panel_layout.addWidget(QLabel("24-Hour Activation Key"))
        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("Enter your verified activation key")
        self.key_input.setClearButtonEnabled(True)
        panel_layout.addWidget(self.key_input)

        self.status = QLabel("Verify your activation key to continue.")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        panel_layout.addWidget(self.status)

        actions = QHBoxLayout()
        self.login_button = QPushButton("Activate")
        self.login_button.setObjectName("primary")
        self.login_button.clicked.connect(self._activate)
        actions.addWidget(self.login_button)
        get_key = QPushButton("Get Key")
        get_key.clicked.connect(self._get_key)
        actions.addWidget(get_key)
        panel_layout.addLayout(actions)

        self._session_worker = _SavedSessionWorker(self)
        self._session_worker.succeeded.connect(self._session_checked)
        root.addWidget(panel)

    def verify_saved_session(self) -> None:
        self.status.setText("Checking saved license with the server...")
        self.login_button.setEnabled(False)
        self._session_worker.start()

    def _session_checked(self, result: object) -> None:
        if not isinstance(result, licensing.LicenseResult):
            self.status.setText("License verification returned invalid data.")
            self.login_button.setEnabled(True)
            return
        if result.valid:
            self._license_result = result
            if result.lifetime:
                self.status.setText(result.message)
            self.accept()
        else:
            self.status.setText(result.message)
            self.login_button.setEnabled(True)

    def _activate(self) -> None:
        key = licensing.normalize_key(self.key_input.text())
        if not key:
            self.status.setText("Enter the activation key.")
            return
        self.status.setText("Verifying activation with the GHANDOUR server...")
        self.login_button.setEnabled(False)
        self.login_button.setText("Verifying...")
        worker = _LicenseWorker(key)
        worker.succeeded.connect(self._activation_checked)
        worker.finished.connect(lambda: self._clear_worker())
        self._worker = worker
        worker.start()

    def _activation_checked(self, result: object) -> None:
        self.login_button.setEnabled(True)
        self.login_button.setText("Activate")
        if not isinstance(result, licensing.LicenseResult):
            self.status.setText("License verification returned invalid data.")
            return
        if result.valid:
            self._license_result = result
            if result.lifetime:
                self.status.setText(result.message)
            else:
                self.status.setText(
                    f"{result.message} {result.remaining_seconds // 3600}h remaining."
                )
            self.accept()
        else:
            self.status.setText(result.message)

    def _clear_worker(self) -> None:
        self._worker = None

    def _get_key(self) -> None:
        website = licensing.get_license_website_url().rstrip("/")
        url = website + "/get-key"
        if not webbrowser.open(url):
            QMessageBox.warning(
                self,
                "Could not open browser",
                f"Open this address manually:\n{url}",
            )
