import os
import ctypes.wintypes
import json
import time
from datetime import datetime
from typing import Dict, Optional

from PySide6.QtCore import QObject, QThread, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
import psutil

import accounts
import activity
import app_settings
import backup
import config
import launcher
import license
import login_automation
import usb_detection
from interface.styles import APPLICATION_STYLE, LIGHT_STYLE
from interface.system_manager_page import SystemManagerPage
from interface.windows_optimizer_page import WindowsOptimizerPage

PLATFORMS = (
    ("epic", "Epic Games", "EG"),
    ("steam", "Steam", "ST"),
    ("rockstar", "Rockstar", "RG"),
    ("riot", "Riot Games", "RI"),
    ("discord", "Discord", "DC"),
)

PROCESS_NAMES = {
    "epic": ("EpicGamesLauncher.exe", "EpicGamesLauncher"),
    "steam": ("steam.exe", "Steam"),
    "rockstar": ("Launcher.exe", "Rockstar", "SocialClubHelper.exe"),
    "riot": ("RiotClientServices.exe", "Riot"),
    "discord": ("Discord.exe",),
}


class _LoginAutomationWorker(QObject):
    completed = Signal(str, str, bool, str)

    def __init__(self, platform: str, profile_name: str) -> None:
        super().__init__()
        self.platform = platform
        self.profile_name = profile_name

    @Slot()
    def run(self) -> None:
        try:
            import pythoncom
            import pywintypes
            from comtypes import COMError
        except ImportError as error:
            success = False
            message = f"Login automation dependencies unavailable ({type(error).__name__})."
            self.completed.emit(self.platform, self.profile_name, success, message)
            return

        try:
            pythoncom.CoInitialize()
        except pywintypes.error as error:
            success = False
            message = f"Windows automation could not initialize ({type(error).__name__})."
            self.completed.emit(self.platform, self.profile_name, success, message)
            return

        try:
            try:
                success, message = login_automation.fill_login(
                    self.platform,
                    self.profile_name,
                    timeout_seconds=15,
                )
            except (
                AttributeError,
                OSError,
                RuntimeError,
                ValueError,
                pywintypes.error,
                COMError,
            ) as error:
                success = False
                message = f"Windows login automation failed ({type(error).__name__})."
            self.completed.emit(self.platform, self.profile_name, success, message)
        finally:
            pythoncom.CoUninitialize()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self._login_thread: Optional[QThread] = None
        self._login_worker: Optional[_LoginAutomationWorker] = None
        self.setWindowTitle(f"{config.APP_NAME}  v{config.APP_VERSION}")
        self.setWindowIcon(QIcon(str(config.RESOURCE_ROOT / "logo.png")))
        self.resize(1180, 760)
        self.setMinimumSize(980, 680)
        self.settings = app_settings.load()
        self._apply_theme()
        self.profiles = accounts.load_accounts()
        self.installations: Dict[str, Optional[str]] = launcher.detect_all()
        self._running_processes: set[str] = set()
        self._running_processes_checked_at = 0.0
        self._application_volume_root = usb_detection.volume_root_for_path(
            config.APP_ROOT
        )
        self._application_volume_was_connected = False
        self._build_ui()
        self.usb_timer = QTimer(self)
        self.usb_timer.timeout.connect(self._check_usb_state)
        self.usb_timer.start(1000)
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self._refresh_live_status)
        self.refresh_timer.start(15000)
        self._refresh_all()
        activity.record("startup", "Application interface opened")

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(18, 22, 18, 18)
        sidebar_layout.setSpacing(8)

        brand_header = QHBoxLayout()
        brand_header.setSpacing(10)
        brand_mark = QLabel()
        brand_mark.setObjectName("brandMark")
        brand_mark.setFixedSize(42, 42)
        brand_mark.setPixmap(
            QPixmap(str(config.RESOURCE_ROOT / "logo.png")).scaled(
                42, 42, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
        )
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        brand = QLabel("GHANDOUR")
        brand.setObjectName("brand")
        product = QLabel("AUTO LOGIN")
        product.setObjectName("brandSmall")
        brand_text.addWidget(brand)
        brand_text.addWidget(product)
        brand_header.addWidget(brand_mark)
        brand_header.addLayout(brand_text)
        sidebar_layout.addLayout(brand_header)
        sidebar_layout.addSpacing(18)

        self.nav_buttons = []
        for label, page in (
            ("Dashboard", 0),
            ("Account Manager", 1),
            ("Platform Manager", 2),
            ("Activity Monitor", 3),
            ("Settings", 4),
            ("Backup & Restore", 5),
            ("Auto Sign In", 6),
            ("⚙ GHANDOUR DRIVER &\nSYSTEM MANAGER", 7),
            ("🧹 WINDOWS OPTIMIZER", 8),
        ):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setObjectName("nav")
            if page == 7:
                button.setMinimumHeight(48)
                button.setToolTip("GHANDOUR DRIVER & SYSTEM MANAGER")
            button.clicked.connect(lambda _=False, p=page: self._show_page(p))
            sidebar_layout.addWidget(button)
            self.nav_buttons.append(button)
        sidebar_layout.addStretch(1)

        version = QLabel(f"VERSION {config.APP_VERSION}")
        version.setObjectName("version")
        sidebar_layout.addWidget(version)

        exit_button = QPushButton("Exit")
        exit_button.setObjectName("navDanger")
        exit_button.clicked.connect(self.close)
        sidebar_layout.addWidget(exit_button)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._dashboard_page())
        self.pages.addWidget(self._accounts_page())
        self.pages.addWidget(self._platform_page())
        self.pages.addWidget(self._activity_page())
        self.pages.addWidget(self._settings_page())
        self.pages.addWidget(self._backup_page())
        self.pages.addWidget(self._auto_sign_in_page())
        self.system_manager_page = SystemManagerPage(self)
        self.pages.addWidget(self.system_manager_page)
        self.windows_optimizer_page = WindowsOptimizerPage(self)
        self.pages.addWidget(self.windows_optimizer_page)

        outer.addWidget(sidebar)
        outer.addWidget(self.pages, 1)
        self._show_page(0)

    def _show_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        for number, button in enumerate(self.nav_buttons):
            button.setChecked(number == index)
        if index == 1:
            self._refresh_accounts()
        elif index == 2:
            self._refresh_platforms()
        elif index == 3:
            self._refresh_activity()
        elif index == 4:
            self._refresh_settings()
        elif index == 5:
            self._refresh_license()
        elif index == 7:
            self.system_manager_page.refresh()
        elif index == 8:
            self.windows_optimizer_page.refresh()

    def _card(self, title: str, value: str = "") -> tuple[QFrame, QLabel, QLabel]:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        title_label = QLabel(title)
        title_label.setObjectName("cardTitle")
        value_label = QLabel(value)
        value_label.setObjectName("cardValue")
        layout.addWidget(title_label)
        layout.addWidget(value_label)
        return card, title_label, value_label

    def _dashboard_page(self) -> QWidget:
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(32, 28, 32, 28)
        page_layout.setSpacing(18)
        welcome = QLabel("Welcome back")
        welcome.setObjectName("pageTitle")
        subtitle = QLabel("Portable launcher management workspace")
        subtitle.setObjectName("subtitle")
        page_layout.addWidget(welcome)
        page_layout.addWidget(subtitle)

        cards = QHBoxLayout()
        self.usb_card, _, self.usb_value = self._card("USB STATUS", "Checking...")
        self.running_card, _, self.running_value = self._card("APPLICATION", "Running")
        self.profile_card, _, self.profile_value = self._card("PROFILE COUNT", "0")
        self.platform_card, _, self.platform_value = self._card("PLATFORMS", "0")
        cards.addWidget(self.usb_card)
        cards.addWidget(self.running_card)
        cards.addWidget(self.profile_card)
        cards.addWidget(self.platform_card)
        page_layout.addLayout(cards)

        bottom = QHBoxLayout()
        quick = QFrame()
        quick.setObjectName("card")
        quick_layout = QVBoxLayout(quick)
        quick_layout.setContentsMargins(18, 18, 18, 18)
        quick_title = QLabel("QUICK ACTIONS")
        quick_title.setObjectName("sectionTitle")
        quick_layout.addWidget(quick_title)
        for text, platform in (
            ("Open Steam", "steam"),
            ("Open Epic", "epic"),
            ("Open Rockstar", "rockstar"),
            ("Open Riot", "riot"),
            ("Open Discord", "discord"),
        ):
            button = QPushButton(text)
            button.setObjectName("primary")
            button.clicked.connect(lambda _=False, p=platform: self._launch_platform(p))
            quick_layout.addWidget(button)
        quick_layout.addStretch(1)

        activity_card = QFrame()
        activity_card.setObjectName("card")
        activity_layout = QVBoxLayout(activity_card)
        activity_layout.setContentsMargins(18, 18, 18, 18)
        activity_title = QLabel("RECENT ACTIVITY")
        activity_title.setObjectName("sectionTitle")
        activity_layout.addWidget(activity_title)
        self.recent_activity = QLabel("No recent activity.")
        self.recent_activity.setObjectName("muted")
        self.recent_activity.setWordWrap(True)
        activity_layout.addWidget(self.recent_activity)
        activity_layout.addStretch(1)

        bottom.addWidget(quick, 1)
        bottom.addWidget(activity_card, 2)
        page_layout.addLayout(bottom)
        page_layout.addStretch(1)
        return page

    def _accounts_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(14)
        title = QLabel("Account Manager")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        controls = QHBoxLayout()
        self.profile_search = QLineEdit()
        self.profile_search.setPlaceholderText("Search profile names")
        self.profile_search.textChanged.connect(self._refresh_accounts)
        controls.addWidget(self.profile_search)
        self.platform_filter = QComboBox()
        self.platform_filter.addItem("All platforms", "")
        for key, name, _ in PLATFORMS:
            self.platform_filter.addItem(name, key)
        self.platform_filter.currentIndexChanged.connect(self._refresh_accounts)
        controls.addWidget(self.platform_filter)
        add_button = QPushButton("Add profile")
        add_button.setObjectName("primary")
        add_button.clicked.connect(self._add_profile_dialog)
        controls.addWidget(add_button)
        layout.addLayout(controls)

        self.account_table = QTableWidget(0, 5)
        self.account_table.setHorizontalHeaderLabels(
            ("Platform", "Profile", "Username", "Status", "Actions")
        )
        self.account_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.account_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.account_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.account_table)
        return page

    def _platform_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(14)
        title = QLabel("Platform Manager")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        self.platform_table = QTableWidget(0, 6)
        self.platform_table.setHorizontalHeaderLabels(
            ("Platform", "Detection", "Installation path", "Running", "Profiles", "Actions")
        )
        self.platform_table.horizontalHeader().setStretchLastSection(True)
        self.platform_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        layout.addWidget(self.platform_table)
        return page

    def _activity_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(14)
        title = QLabel("Activity Monitor")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        controls = QHBoxLayout()
        self.activity_search = QLineEdit()
        self.activity_search.setPlaceholderText("Search activity")
        self.activity_search.textChanged.connect(self._refresh_activity)
        controls.addWidget(self.activity_search)
        self.activity_filter = QComboBox()
        self.activity_filter.addItems(("All events", "startup", "shutdown", "usb", "launcher", "warning", "error"))
        self.activity_filter.currentIndexChanged.connect(self._refresh_activity)
        controls.addWidget(self.activity_filter)
        clear_button = QPushButton("Clear logs")
        clear_button.clicked.connect(self._clear_activity)
        controls.addWidget(clear_button)
        export_button = QPushButton("Export logs")
        export_button.clicked.connect(self._export_activity)
        controls.addWidget(export_button)
        layout.addLayout(controls)
        self.activity_table = QTableWidget(0, 4)
        self.activity_table.setHorizontalHeaderLabels(("Date / time", "Type", "Event", "Details"))
        self.activity_table.horizontalHeader().setStretchLastSection(True)
        self.activity_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        layout.addWidget(self.activity_table)
        return page

    def _settings_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(14)
        title = QLabel("Settings")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        theme_card = QFrame()
        theme_card.setObjectName("card")
        theme_layout = QVBoxLayout(theme_card)
        theme_layout.setContentsMargins(18, 18, 18, 18)
        theme_layout.addWidget(QLabel("Appearance"))
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(("dark", "light"))
        theme_layout.addWidget(self.theme_combo)
        self.accent_combo = QComboBox()
        self.accent_combo.addItems(("Purple", "Blue", "Green", "Red"))
        theme_layout.addWidget(self.accent_combo)
        layout.addWidget(theme_card)

        behavior_card = QFrame()
        behavior_card.setObjectName("card")
        behavior_layout = QVBoxLayout(behavior_card)
        behavior_layout.setContentsMargins(18, 18, 18, 18)
        behavior_layout.addWidget(QLabel("USB & startup behavior"))
        self.auto_close_check = QComboBox()
        self.auto_close_check.addItems(("Auto-close enabled", "Auto-close disabled"))
        behavior_layout.addWidget(self.auto_close_check)
        self.notifications_check = QComboBox()
        self.notifications_check.addItems(("Notifications enabled", "Notifications disabled"))
        behavior_layout.addWidget(self.notifications_check)
        layout.addWidget(behavior_card)

        licensing_card = QFrame()
        licensing_card.setObjectName("card")
        licensing_layout = QVBoxLayout(licensing_card)
        licensing_layout.setContentsMargins(18, 18, 18, 18)
        licensing_layout.addWidget(QLabel("Licensing configuration"))
        licensing_layout.addWidget(QLabel("License API HTTPS URL"))
        self.license_api_url_input = QLineEdit()
        licensing_layout.addWidget(self.license_api_url_input)
        licensing_layout.addWidget(QLabel("Official licensing website"))
        self.license_website_url_input = QLineEdit()
        licensing_layout.addWidget(self.license_website_url_input)
        layout.addWidget(licensing_card)

        license_status = license.get_status()
        license_card = QFrame()
        license_card.setObjectName("card")
        license_layout = QVBoxLayout(license_card)
        license_layout.setContentsMargins(18, 18, 18, 18)
        license_layout.addWidget(QLabel("License"))
        self.license_label = QLabel()
        license_layout.addWidget(self.license_label)
        layout.addWidget(license_card)

        buttons = QHBoxLayout()
        save_button = QPushButton("Save settings")
        save_button.setObjectName("primary")
        save_button.clicked.connect(self._save_settings)
        buttons.addWidget(save_button)
        restore_button = QPushButton("Restore defaults")
        restore_button.clicked.connect(self._restore_settings)
        buttons.addWidget(restore_button)
        layout.addLayout(buttons)
        layout.addStretch(1)
        return page

    def _backup_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(14)
        title = QLabel("Backup & Restore")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 18, 18, 18)
        card_layout.addWidget(QLabel(
            "Backups contain profile labels and application settings only."
        ))
        export_button = QPushButton("Export backup")
        export_button.setObjectName("primary")
        export_button.clicked.connect(self._export_backup)
        card_layout.addWidget(export_button)
        restore_button = QPushButton("Restore backup")
        restore_button.clicked.connect(self._restore_backup)
        card_layout.addWidget(restore_button)
        layout.addWidget(card)
        layout.addStretch(1)
        return page

    def _auto_sign_in_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(14)
        title = QLabel("Auto Sign In")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 18, 18, 18)

        card_layout.addWidget(QLabel("Platform"))
        self.auto_sign_platform = QComboBox()
        for key, name, _ in PLATFORMS:
            self.auto_sign_platform.addItem(name, key)
        card_layout.addWidget(self.auto_sign_platform)

        card_layout.addWidget(QLabel("Account"))
        self.auto_sign_account = QComboBox()
        card_layout.addWidget(self.auto_sign_account)

        login_button = QPushButton("Sign In")
        login_button.setObjectName("primary")
        login_button.clicked.connect(self._sign_in_from_dedicated_page)
        self.auto_sign_in_button = login_button
        card_layout.addWidget(login_button)

        layout.addWidget(card)
        layout.addStretch(1)

        self.auto_sign_platform.currentIndexChanged.connect(
            self._refresh_auto_sign_accounts
        )
        self._refresh_auto_sign_accounts()
        return page

    def _refresh_auto_sign_accounts(self) -> None:
        if not hasattr(self, "auto_sign_platform"):
            return
        platform = self.auto_sign_platform.currentData()
        self.auto_sign_account.clear()
        for profile in self.profiles.get(platform, []):
            status = "No login data"
            try:
                credential = accounts.load_account_credentials(platform, profile)
                if credential["username"] and credential["password"]:
                    status = "Ready"
            except (OSError, ValueError):
                status = "Storage error"
            self.auto_sign_account.addItem(f"{profile} - {status}", profile)

    def _sign_in_from_dedicated_page(self) -> None:
        platform = self.auto_sign_platform.currentData()
        profile = self.auto_sign_account.currentData()
        if not profile:
            QMessageBox.information(
                self,
                "Auto Sign In",
                "Add a saved account for this platform before signing in.",
            )
            return
        self._launch_platform(platform, str(profile), True)

    def _start_login_automation(self, platform: str, profile_name: str) -> None:
        if self._login_thread is not None and self._login_thread.isRunning():
            QMessageBox.information(
                self,
                "Sign in in progress",
                "Please wait for the current sign-in attempt to finish.",
            )
            return

        thread = QThread(self)
        worker = _LoginAutomationWorker(platform, profile_name)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.completed.connect(self._finish_login_automation)
        worker.completed.connect(thread.quit)
        worker.completed.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._clear_login_thread)
        self._login_thread = thread
        self._login_worker = worker
        self.auto_sign_in_button.setEnabled(False)
        self.auto_sign_in_button.setText("Signing in...")
        activity.record("launcher", f"Login automation started: {platform}")
        thread.start()

    def _finish_login_automation(
        self,
        platform: str,
        profile_name: str,
        filled: bool,
        automation_message: str,
    ) -> None:
        activity.record(
            "launcher",
            "Login input sent" if filled else "Login fields not prepared",
            automation_message,
        )
        self.auto_sign_in_button.setEnabled(True)
        self.auto_sign_in_button.setText("Sign In")
        title = "Account profile" if filled else "Launcher"
        QMessageBox.information(
            self,
            title,
            f"Sign-in attempt for {profile_name} ({platform}) finished.\n\n"
            f"{automation_message}",
        )

    def _clear_login_thread(self) -> None:
        self._login_thread = None
        self._login_worker = None

    def _check_usb_state(self) -> None:
        usb_drives = usb_detection.scan_configured_usb_drives()
        if usb_drives is None:
            self.usb_value.setText("Checking...")
            return

        connected = bool(usb_drives)
        self.usb_value.setText(
            "Connected" if connected else "Disconnected"
        )
        application_volume_connected = (
            self._application_volume_root in usb_drives
        )
        if application_volume_connected:
            self._application_volume_was_connected = True
        elif self._application_volume_was_connected:
            volume_mounted = usb_detection.is_removable_volume_mounted(
                self._application_volume_root
            )
            if volume_mounted is False:
                self._application_volume_was_connected = False
                if bool(self.settings.get("auto_close_on_usb_removal", True)):
                    activity.record(
                        "usb", "USB disconnected", "Application closing"
                    )
                    self.close()

    def nativeEvent(self, event_type, message):
        if os.name == "nt" and bytes(event_type) == b"windows_generic_MSG":
            native_message = ctypes.wintypes.MSG.from_address(int(message))
            if usb_detection.is_device_change_notification(
                native_message.message,
                native_message.wParam,
            ):
                if hasattr(self, "usb_value"):
                    self.usb_value.setText("Checking...")
                QTimer.singleShot(0, self._check_usb_state)
        return super().nativeEvent(event_type, message)

    def _process_is_running(self, platform: str) -> bool:
        self._refresh_running_processes()
        wanted = {name.casefold() for name in PROCESS_NAMES[platform]}
        return bool(wanted.intersection(self._running_processes))

    def _refresh_running_processes(self) -> None:
        now = time.monotonic()
        if now - self._running_processes_checked_at < 10:
            return
        self._running_processes_checked_at = now
        processes = set()
        try:
            for process in psutil.process_iter(["name"]):
                try:
                    name = str(process.info.get("name") or "").casefold()
                except (psutil.Error, OSError):
                    continue
                if name:
                    processes.add(name)
        except (psutil.Error, OSError):
            return
        self._running_processes = processes

    def _refresh_live_status(self) -> None:
        self._refresh_running_processes()
        if self.pages.currentIndex() == 1:
            self._refresh_accounts()
        elif self.pages.currentIndex() == 2:
            self._refresh_platforms()
        self.profile_value.setText(str(sum(len(v) for v in self.profiles.values())))
        detected = sum(1 for path in self.installations.values() if path)
        self.platform_value.setText(str(detected))

    def _refresh_all(self) -> None:
        self.installations = launcher.detect_all()
        self.profiles = accounts.load_accounts()
        self.profile_value.setText(str(sum(len(v) for v in self.profiles.values())))
        self.platform_value.setText(
            str(sum(1 for path in self.installations.values() if path))
        )
        self._check_usb_state()
        events = activity.list_events()
        if events:
            latest = events[-1]
            self.recent_activity.setText(
                f"{latest.get('timestamp', '')}\n"
                f"{latest.get('message', '')}"
            )
        self._refresh_accounts()
        self._refresh_platforms()
        self._refresh_activity()
        self._refresh_settings()
        self._refresh_license()

    def _refresh_accounts(self) -> None:
        self.profiles = accounts.load_accounts()
        search = getattr(self, "profile_search", None)
        search_text = search.text().strip().casefold() if search else ""
        filter_widget = getattr(self, "platform_filter", None)
        platform_filter = filter_widget.currentData() if filter_widget else ""
        rows = []
        for key, name, _ in PLATFORMS:
            if platform_filter and platform_filter != key:
                continue
            for profile in self.profiles[key]:
                if not search_text or search_text in profile.casefold():
                    rows.append((key, name, profile))
        self.account_table.setRowCount(len(rows))
        for row, (key, platform_name, profile) in enumerate(rows):
            self.account_table.setItem(row, 0, QTableWidgetItem(platform_name))
            self.account_table.setItem(row, 1, QTableWidgetItem(profile))
            try:
                credential = accounts.load_account_credentials(key, profile)
                username = credential["username"]
            except (OSError, ValueError):
                username = ""
            self.account_table.setItem(row, 2, QTableWidgetItem(username or "Not set"))
            self.account_table.setItem(row, 3, QTableWidgetItem(
                "Running" if self._process_is_running(key) else "Available"
            ))
            actions = QWidget()
            action_layout = QHBoxLayout(actions)
            action_layout.setContentsMargins(4, 2, 4, 2)
            edit = QPushButton("Edit")
            edit.clicked.connect(
                lambda _=False, p=key, n=profile: self._edit_profile(p, n)
            )
            delete = QPushButton("Delete")
            delete.clicked.connect(
                lambda _=False, p=key, n=profile: self._delete_profile(p, n)
            )
            login = QPushButton("Login")
            login.setObjectName("primary")
            login.clicked.connect(
                lambda _=False, p=key, n=profile: self._launch_platform(p, n, True)
            )
            action_layout.addWidget(edit)
            action_layout.addWidget(delete)
            action_layout.addWidget(login)
            self.account_table.setCellWidget(row, 4, actions)

    def _refresh_platforms(self) -> None:
        self.platform_table.setRowCount(len(PLATFORMS))
        for row, (key, name, badge) in enumerate(PLATFORMS):
            path = self.installations.get(key)
            self.platform_table.setItem(row, 0, QTableWidgetItem(f"{badge}  {name}"))
            self.platform_table.setItem(row, 1, QTableWidgetItem(
                "Detected" if path else "Not detected"
            ))
            self.platform_table.setItem(row, 2, QTableWidgetItem(path or "Not installed"))
            self.platform_table.setItem(row, 3, QTableWidgetItem(
                "Running" if self._process_is_running(key) else "Stopped"
            ))
            profile_count = len(self.profiles.get(key, []))
            self.platform_table.setItem(row, 4, QTableWidgetItem(str(profile_count)))

            actions = QWidget()
            action_layout = QHBoxLayout(actions)
            action_layout.setContentsMargins(4, 2, 4, 2)
            add_profile = QPushButton("+")
            add_profile.setToolTip(f"Add account profile for {name}")
            add_profile.setObjectName("primary")
            add_profile.clicked.connect(
                lambda _=False, p=key: self._add_profile_for_platform(p)
            )
            manage = QPushButton("Manage")
            manage.clicked.connect(
                lambda _=False, p=key: self._show_platform_accounts(p)
            )
            auto_login_button = QPushButton("Auto Login")
            auto_login_button.setObjectName("primary")
            auto_login_button.clicked.connect(
                lambda _=False, p=key: self._auto_login_dialog(p)
            )
            action_layout.addWidget(add_profile)
            action_layout.addWidget(manage)
            action_layout.addWidget(auto_login_button)
            self.platform_table.setCellWidget(row, 5, actions)

    def _refresh_activity(self) -> None:
        search = getattr(self, "activity_search", None)
        search_text = search.text().strip().casefold() if search else ""
        filter_widget = getattr(self, "activity_filter", None)
        event_filter = filter_widget.currentText().lower() if filter_widget else "all events"
        events = activity.list_events()
        filtered = [
            event for event in events
            if (event_filter == "all events" or event.get("type", "") == event_filter)
            and (not search_text or search_text in str(event).casefold())
        ]
        filtered.reverse()
        self.activity_table.setRowCount(len(filtered))
        for row, event in enumerate(filtered):
            self.activity_table.setItem(row, 0, QTableWidgetItem(event.get("timestamp", "")))
            self.activity_table.setItem(row, 1, QTableWidgetItem(event.get("type", "")))
            self.activity_table.setItem(row, 2, QTableWidgetItem(event.get("message", "")))
            self.activity_table.setItem(row, 3, QTableWidgetItem(event.get("details", "")))

    def _refresh_settings(self) -> None:
        self.settings = app_settings.load()
        theme = str(self.settings.get("theme", "dark"))
        index = self.theme_combo.findText(theme)
        if index >= 0:
            self.theme_combo.setCurrentIndex(index)
        accent = str(self.settings.get("accent", "#8B5CF6"))
        accent_names = {"#8B5CF6": "Purple", "#3B82F6": "Blue", "#22C55E": "Green", "#EF4444": "Red"}
        accent_index = self.accent_combo.findText(accent_names.get(accent, "Purple"))
        if accent_index >= 0:
            self.accent_combo.setCurrentIndex(accent_index)
        self.auto_close_check.setCurrentIndex(
            0 if bool(self.settings.get("auto_close_on_usb_removal", True)) else 1
        )
        self.notifications_check.setCurrentIndex(
            0 if bool(self.settings.get("notifications", True)) else 1
        )
        self.license_api_url_input.setText(
            str(self.settings.get("license_api_url", ""))
        )
        self.license_website_url_input.setText(
            str(self.settings.get("license_website_url", ""))
        )

    def _refresh_license(self) -> None:
        status = license.get_status()
        self.license_label.setText(status.message)

    def _apply_theme(self) -> None:
        app = QApplication.instance()
        if not app:
            return
        theme = str(self.settings.get("theme", "dark"))
        accent = str(self.settings.get("accent", "#8B5CF6"))
        style = LIGHT_STYLE if theme == "light" else APPLICATION_STYLE
        style = style.replace("#8B5CF6", accent)
        app.setStyleSheet(style)

    def _launch_platform(
        self,
        platform: str,
        profile_name: str = "",
        force_login: bool = False,
    ) -> None:
        if profile_name and force_login:
            try:
                credential = accounts.load_account_credentials(platform, profile_name)
            except (OSError, ValueError) as error:
                message = f"Could not read saved account data: {error}"
                QMessageBox.warning(self, "Cannot sign in", message)
                activity.record("error", f"Account data unavailable: {platform}", message)
                return
            if not credential["username"] or not credential["password"]:
                QMessageBox.warning(
                    self,
                    "Cannot sign in",
                    "Username or password is missing. Open Account Manager, edit this account, save both fields, then try again.",
                )
                return
        try:
            success, message = launcher.launch(platform)
        except (OSError, ValueError) as error:
            success, message = False, str(error)
        event_type = "launcher"
        if success:
            activity.record(event_type, f"Launcher started: {platform}")
            if profile_name and force_login:
                self._start_login_automation(platform, profile_name)
                self.installations = launcher.detect_all()
                self._running_processes_checked_at = 0.0
                self._refresh_platforms()
                return
            else:
                QMessageBox.information(self, "Launcher", message)
        else:
            QMessageBox.warning(self, "Launcher unavailable", message)
            activity.record("error", f"Launcher failed: {platform}", message)
        self.installations = launcher.detect_all()
        self._running_processes_checked_at = 0.0
        self._refresh_platforms()

    def _profile_name_dialog(
        self,
        title: str,
        value: str = "",
        allow_platform: bool = False,
        platform: str = "epic",
        username: str = "",
        password: str = "",
    ) -> Optional[tuple[str, str, str, str]]:
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        platform_combo = None
        if allow_platform:
            platform_combo = QComboBox()
            for key, name, _ in PLATFORMS:
                platform_combo.addItem(name, key)
            platform_index = platform_combo.findData(platform)
            if platform_index >= 0:
                platform_combo.setCurrentIndex(platform_index)
            layout.addWidget(platform_combo)
        input_value = QLineEdit(value)
        input_value.setPlaceholderText("Profile label")
        layout.addWidget(input_value)
        username_value = QLineEdit(username)
        username_value.setPlaceholderText("Username or email")
        layout.addWidget(username_value)
        password_value = QLineEdit(password)
        password_value.setPlaceholderText("Password")
        password_value.setEchoMode(QLineEdit.Password)
        layout.addWidget(password_value)
        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.Accepted:
            return None
        selected_platform = (
            str(platform_combo.currentData()) if platform_combo else platform
        )
        return (
            selected_platform,
            input_value.text().strip(),
            username_value.text().strip(),
            password_value.text(),
        )

    def _add_profile_dialog(self) -> None:
        platform_filter = self.platform_filter.currentData()
        selected = self._profile_name_dialog(
            "Add account profile",
            allow_platform=True,
            platform=platform_filter or "epic",
        )
        if not selected:
            return
        platform, name, username, password = selected
        if not name:
            return
        try:
            accounts.add_account(platform, name)
            accounts.save_account_credentials(
                platform,
                name,
                username,
                password,
            )
            activity.record("profile", f"Profile added: {name}", platform)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Could not add profile", str(error))
            return
        self._refresh_all()

    def _add_profile_for_platform(self, platform: str) -> None:
        selected = self._profile_name_dialog(
            "Add account profile",
            allow_platform=False,
            platform=platform,
        )
        if not selected:
            return
        selected_platform, name, username, password = selected
        if not name:
            return
        try:
            accounts.add_account(selected_platform, name)
            accounts.save_account_credentials(
                selected_platform,
                name,
                username,
                password,
            )
            activity.record("profile", f"Profile added: {name}", selected_platform)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Could not add profile", str(error))
            return
        self._refresh_all()

    def _show_platform_accounts(self, platform: str) -> None:
        index = self.platform_filter.findData(platform)
        if index >= 0:
            self.platform_filter.setCurrentIndex(index)
        self._show_page(1)

    def _auto_login_dialog(self, platform: str) -> None:
        platform_name = next(
            (name for key, name, _ in PLATFORMS if key == platform),
            platform,
        )
        profiles = self.profiles.get(platform, [])
        if not profiles:
            QMessageBox.information(
                self,
                "Auto Login",
                f"No saved accounts for {platform_name}. Add an account first.",
            )
            return

        dialog = QDialog(self)
        dialog.setWindowTitle(f"{platform_name} - Auto Login")
        layout = QVBoxLayout(dialog)
        label = QLabel("Select account")
        layout.addWidget(label)
        account_list = QListWidget()
        for profile in profiles:
            credential_status = "No login data"
            try:
                credential = accounts.load_account_credentials(platform, profile)
                if credential["username"] and credential["password"]:
                    credential_status = "Ready"
            except (OSError, ValueError):
                credential_status = "Storage error"
            item = QListWidgetItem(
                f"{profile} - {credential_status}"
            )
            item.setData(Qt.UserRole, profile)
            item.setToolTip(credential_status)
            account_list.addItem(item)
        account_list.setCurrentRow(0)
        layout.addWidget(account_list)
        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.button(QDialogButtonBox.Ok).setText("Login")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        if dialog.exec() != QDialog.Accepted:
            return
        current_item = account_list.currentItem()
        if current_item:
            self._launch_platform(
                platform,
                str(current_item.data(Qt.UserRole)),
                True,
            )

    def _edit_profile(self, platform: str, old_name: str) -> None:
        credential = accounts.load_account_credentials(platform, old_name)
        selected = self._profile_name_dialog(
            "Edit account profile",
            old_name,
            platform=platform,
            username=credential["username"],
            password=credential["password"],
        )
        if not selected:
            return
        _platform, name, username, password = selected
        try:
            accounts.edit_account(platform, old_name, name)
            accounts.save_account_credentials(
                platform,
                name,
                username,
                password,
            )
            activity.record("profile", f"Profile renamed: {old_name}", f"{platform}: {name}")
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Could not edit profile", str(error))
            return
        self._refresh_all()

    def _delete_profile(self, platform: str, name: str) -> None:
        answer = QMessageBox.question(
            self,
            "Delete profile",
            f"Delete the profile label '{name}'?",
        )
        if answer != QMessageBox.Yes:
            return
        try:
            accounts.remove_account(platform, name)
            activity.record("profile", f"Profile deleted: {name}", platform)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Could not delete profile", str(error))
            return
        self._refresh_all()

    def _clear_activity(self) -> None:
        answer = QMessageBox.question(
            self,
            "Clear activity",
            "Clear all stored application activity?",
        )
        if answer == QMessageBox.Yes:
            activity.clear()
            self._refresh_activity()

    def _export_activity(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export activity", "GHANDOUR_ACTIVITY.json", "JSON (*.json)"
        )
        if not path:
            return
        try:
            from pathlib import Path
            import json
            Path(path).write_text(
                json.dumps(activity.list_events(), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            activity.record("export", "Activity log exported")
        except OSError as error:
            QMessageBox.warning(self, "Export failed", str(error))

    def _save_settings(self) -> None:
        accent_map = {"Purple": "#8B5CF6", "Blue": "#3B82F6", "Green": "#22C55E", "Red": "#EF4444"}
        self.settings.update({
            "theme": self.theme_combo.currentText(),
            "accent": accent_map[self.accent_combo.currentText()],
            "auto_close_on_usb_removal": self.auto_close_check.currentIndex() == 0,
            "notifications": self.notifications_check.currentIndex() == 0,
            "license_api_url": self.license_api_url_input.text().strip(),
            "license_website_url": self.license_website_url_input.text().strip(),
        })
        try:
            app_settings.save(self.settings)
            self._apply_theme()
            activity.record("settings", "Settings saved")
        except OSError as error:
            QMessageBox.warning(self, "Could not save settings", str(error))
            return
        QMessageBox.information(self, "Settings", "Settings saved.")

    def _restore_settings(self) -> None:
        answer = QMessageBox.question(
            self,
            "Restore defaults",
            "Restore all application settings to defaults?",
        )
        if answer != QMessageBox.Yes:
            return
        try:
            app_settings.save(app_settings.DEFAULTS)
            self.settings = app_settings.load()
            self._apply_theme()
            activity.record("settings", "Default settings restored")
            self._refresh_settings()
        except OSError as error:
            QMessageBox.warning(self, "Could not restore settings", str(error))

    def _export_backup(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export backup",
            "GHANDOUR_BACKUP_v1.2.json",
            "GHANDOUR backup (*.json)",
        )
        if not path:
            return
        try:
            created = backup.create_backup(path)
            activity.record("backup", "Backup exported", created)
            QMessageBox.information(self, "Backup exported", created)
        except (OSError, ValueError, json.JSONDecodeError) as error:
            QMessageBox.warning(self, "Backup failed", str(error))

    def _restore_backup(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Restore backup",
            "",
            "GHANDOUR backup (*.json)",
        )
        if not path:
            return
        answer = QMessageBox.question(
            self,
            "Restore backup",
            "Replace current profiles and settings with this backup?",
        )
        if answer != QMessageBox.Yes:
            return
        try:
            backup.restore_backup(path)
            activity.record("backup", "Backup restored", path)
            self._refresh_all()
            QMessageBox.information(self, "Backup restored", "Backup restored successfully.")
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Restore failed", str(error))

    def closeEvent(self, event) -> None:
        if self._login_thread is not None and self._login_thread.isRunning():
            event.ignore()
            QMessageBox.information(
                self,
                "Sign in in progress",
                "Please wait for the current sign-in attempt to finish before closing.",
            )
            return
        activity.record("shutdown", "Application closed")
        self.usb_timer.stop()
        self.refresh_timer.stop()
        super().closeEvent(event)
