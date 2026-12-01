from collections import deque
from datetime import datetime, timezone
import re
from typing import Any

from PySide6.QtCore import QProcess, QThread, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import system_manager


_COMPONENT_SOURCES = {
    "vc14x64": system_manager.ESSENTIAL_COMPONENT_CATALOG["vc14x64"]["source_url"],
    "vc14x86": system_manager.ESSENTIAL_COMPONENT_CATALOG["vc14x86"]["source_url"],
    "vc2013": "https://www.microsoft.com/en-us/download/details.aspx?id=40784",
    "vc2012": "https://www.microsoft.com/en-us/download/details.aspx?id=30679",
    "vc2010": "https://www.microsoft.com/en-us/download/details.aspx?id=26999",
    "directx": system_manager.ESSENTIAL_COMPONENT_CATALOG["directx"]["source_url"],
    "dotnet": "https://dotnet.microsoft.com/en-us/download/dotnet",
    "netframework": "https://dotnet.microsoft.com/en-us/download/dotnet-framework",
    "webview2": "https://developer.microsoft.com/en-us/microsoft-edge/webview2/",
    "xna": "https://www.microsoft.com/en-us/download/details.aspx?id=20914",
}


class _HardwareScanWorker(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def run(self) -> None:
        try:
            self.succeeded.emit(system_manager.scan_hardware())
        except (OSError, RuntimeError, ValueError) as error:
            self.failed.emit(str(error))


class _DownloadWorker(QThread):
    progress = Signal(int)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, component_key: str) -> None:
        super().__init__()
        self.component_key = component_key

    def run(self) -> None:
        try:
            result = system_manager.download_official_component(
                self.component_key,
                self.progress.emit,
            )
            self.succeeded.emit(result)
        except (OSError, RuntimeError, ValueError) as error:
            self.failed.emit(str(error))


class SystemManagerPage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.report: dict[str, Any] = {}
        self._hardware_scan_complete = False
        self._scan_worker: _HardwareScanWorker | None = None
        self._download_worker: _DownloadWorker | None = None
        self._download_queue: deque[str] = deque()
        self._download_had_failure = False
        self._install_queue: deque[tuple[str, dict[str, str]]] = deque()
        self._install_had_failure = False
        self._verified_downloads: dict[str, dict[str, str]] = {}
        self._active_install: tuple[str, dict[str, str]] | None = None
        self._installer_process = QProcess(self)
        self._installer_process.finished.connect(self._installer_finished)
        self._installer_process.errorOccurred.connect(self._installer_error)

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 22)
        root.setSpacing(12)
        heading = QLabel("GHANDOUR DRIVER & SYSTEM MANAGER")
        heading.setObjectName("pageTitle")
        subtitle = QLabel(
            "Hardware inventory, verified Microsoft runtimes, official driver sources, "
            "and reversible power-plan controls."
        )
        subtitle.setObjectName("subtitle")
        heading_row = QHBoxLayout()
        heading_column = QVBoxLayout()
        heading_column.addWidget(heading)
        heading_column.addWidget(subtitle)
        heading_row.addLayout(heading_column, 1)
        self.scan_button = QPushButton("Scan system")
        self.scan_button.setObjectName("primary")
        self.scan_button.clicked.connect(self.refresh)
        heading_row.addWidget(self.scan_button)
        root.addLayout(heading_row)

        self.status_label = QLabel("Opening this section will scan hardware.")
        self.status_label.setObjectName("muted")
        root.addWidget(self.status_label)
        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(True)
        root.addWidget(self.tabs, 1)

        self._build_hardware_tab()
        self._build_gpu_tab()
        self._build_chipset_tab()
        self._build_components_tab()
        self._build_power_tab()
        self._build_history_tab()
        self._build_installation_history_tab()

    def _table(self, headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.horizontalHeader().setStretchLastSection(True)
        return table

    def _build_hardware_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        summary = QLabel("CPU, graphics, motherboard, BIOS, Windows, and architecture")
        summary.setObjectName("sectionTitle")
        layout.addWidget(summary)
        self.hardware_table = self._table(
            ["Component", "Detected model / version", "Status"]
        )
        layout.addWidget(self.hardware_table, 1)
        problems_title = QLabel("DEVICE MANAGER ISSUES")
        problems_title.setObjectName("sectionTitle")
        layout.addWidget(problems_title)
        self.problem_table = self._table(
            ["Device", "Problem / code", "Device identifier"]
        )
        layout.addWidget(self.problem_table, 1)
        drivers_title = QLabel(
            "INSTALLED SIGNED DRIVERS — Windows does not provide a reliable "
            "cross-vendor latest-version comparison."
        )
        drivers_title.setObjectName("sectionTitle")
        layout.addWidget(drivers_title)
        self.driver_table = self._table(
            ["Device", "Provider", "Version", "Driver date", "Signed"]
        )
        layout.addWidget(self.driver_table, 2)
        self.tabs.addTab(page, "Hardware Detection")

    def _build_gpu_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel(
            "Detected GPU versions are shown below. Newer compatible versions are "
            "not guessed; use the official manufacturer portal to check the exact "
            "model and Windows build."
        )
        note.setWordWrap(True)
        note.setObjectName("muted")
        layout.addWidget(note)
        self.gpu_table = self._table(
            ["GPU", "Manufacturer", "Installed driver", "Driver date", "Status"]
        )
        layout.addWidget(self.gpu_table)
        internal_status = QLabel(
            "Use Download and Install only after the application identifies a "
            "compatible official package internally."
        )
        internal_status.setWordWrap(True)
        internal_status.setObjectName("muted")
        layout.addWidget(internal_status)
        self.tabs.addTab(page, "GPU Drivers")

    def _build_chipset_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.chipset_summary = QLabel(
            "Run a scan to identify your processor and motherboard."
        )
        self.chipset_summary.setWordWrap(True)
        layout.addWidget(self.chipset_summary)
        safety_note = QLabel(
            "Chipset, Management Engine, PSP, Serial IO, USB, and PCIe packages "
            "depend on the exact board revision and Windows version. This page "
            "opens official support sources only; it does not guess or install a "
            "board-specific driver."
        )
        safety_note.setWordWrap(True)
        safety_note.setObjectName("muted")
        layout.addWidget(safety_note)
        internal_status = QLabel(
            "Automatic chipset detection is complete. Automatic compatibility "
            "matching and signed package installation is shown when available."
        )
        internal_status.setWordWrap(True)
        internal_status.setObjectName("muted")
        layout.addWidget(internal_status)
        layout.addStretch(1)
        self.tabs.addTab(page, "Chipset & Motherboard Drivers")

    def _build_components_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel(
            "Required selection is limited to missing Visual C++ v14 runtimes. "
            "Legacy runtimes, DirectX side-by-side files, .NET, WebView2, and XNA "
            "are application-specific and are not installed just because they are absent."
        )
        note.setWordWrap(True)
        note.setObjectName("muted")
        layout.addWidget(note)
        self.component_table = self._table(
            [
                "Select",
                "Component",
                "Installed version",
                "Available",
                "Download size",
                "Status",
                "Actions",
            ]
        )
        self.component_table.setColumnWidth(0, 60)
        self.component_table.setColumnWidth(1, 205)
        self.component_table.setColumnWidth(2, 145)
        self.component_table.setColumnWidth(3, 135)
        self.component_table.setColumnWidth(4, 105)
        self.component_table.setColumnWidth(5, 135)
        layout.addWidget(self.component_table, 1)
        controls = QHBoxLayout()
        self.select_required_button = QPushButton("SELECT ALL")
        self.select_required_button.setEnabled(False)
        self.select_required_button.clicked.connect(self._select_required_components)
        controls.addWidget(self.select_required_button)
        self.download_selected_button = QPushButton("DOWNLOAD SELECTED")
        self.download_selected_button.setObjectName("primary")
        self.download_selected_button.setEnabled(False)
        self.download_selected_button.clicked.connect(self._download_selected)
        controls.addWidget(self.download_selected_button)
        self.install_selected_button = QPushButton("INSTALL SELECTED")
        self.install_selected_button.setEnabled(False)
        self.install_selected_button.clicked.connect(self._install_selected)
        controls.addWidget(self.install_selected_button)
        layout.addLayout(controls)
        self.tabs.addTab(page, "ESSENTIAL WINDOWS COMPONENTS")

    def _build_power_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        title = QLabel("ULTIMATE PERFORMANCE MODE")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)
        self.active_plan_label = QLabel("Current active plan: checking...")
        self.active_plan_label.setObjectName("cardValue")
        layout.addWidget(self.active_plan_label)
        safety_note = QLabel(
            "Plan changes are confirmed before activation. High and Ultimate "
            "Performance are blocked on laptops or systems with a battery. The "
            "original plan is saved for restoration. No FPS improvement is guaranteed."
        )
        safety_note.setWordWrap(True)
        safety_note.setObjectName("muted")
        layout.addWidget(safety_note)
        row = QHBoxLayout()
        self.plan_combo = QComboBox()
        self.plan_combo.setMinimumWidth(280)
        row.addWidget(self.plan_combo, 1)
        refresh_button = QPushButton("Refresh plans")
        refresh_button.clicked.connect(self.refresh_power_plans)
        row.addWidget(refresh_button)
        layout.addLayout(row)
        self.create_ultimate_button = QPushButton("Create Ultimate Performance if available")
        self.create_ultimate_button.clicked.connect(self._create_ultimate)
        layout.addWidget(self.create_ultimate_button)
        self.create_balanced_button = QPushButton("Add Balanced plan if missing")
        self.create_balanced_button.clicked.connect(
            lambda: self._create_standard_plan("Balanced")
        )
        layout.addWidget(self.create_balanced_button)
        self.create_high_performance_button = QPushButton(
            "Add High Performance plan if missing"
        )
        self.create_high_performance_button.clicked.connect(
            lambda: self._create_standard_plan("High Performance")
        )
        layout.addWidget(self.create_high_performance_button)
        self.activate_plan_button = QPushButton("Activate selected plan")
        self.activate_plan_button.setObjectName("primary")
        self.activate_plan_button.clicked.connect(self._activate_selected_plan)
        layout.addWidget(self.activate_plan_button)
        self.restore_plan_button = QPushButton("Restore Original Power Plan")
        self.restore_plan_button.clicked.connect(self._restore_original_plan)
        layout.addWidget(self.restore_plan_button)
        self.power_status_label = QLabel("")
        self.power_status_label.setWordWrap(True)
        self.power_status_label.setObjectName("muted")
        layout.addWidget(self.power_status_label)
        layout.addStretch(1)
        self.tabs.addTab(page, "ULTIMATE PERFORMANCE MODE")

    def _build_history_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.download_status_label = QLabel(
            "Downloads use allowlisted Microsoft HTTPS hosts. Files are signature-"
            "checked and SHA-256 recorded before installation. Windows installers "
            "remain interactive and control any UAC prompt."
        )
        self.download_status_label.setWordWrap(True)
        self.download_status_label.setObjectName("muted")
        layout.addWidget(self.download_status_label)
        self.download_progress = QLabel("No active download.")
        layout.addWidget(self.download_progress)
        layout.addStretch(1)
        self.tabs.addTab(page, "Download Manager")

    def _build_installation_history_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.history_table = self._table(["Time", "Action", "Details"])
        layout.addWidget(self.history_table, 1)
        refresh_button = QPushButton("Refresh history")
        refresh_button.clicked.connect(self._refresh_history)
        layout.addWidget(refresh_button)
        self.tabs.addTab(page, "Installation History")

    def refresh(self) -> None:
        if self._scan_worker and self._scan_worker.isRunning():
            return
        self._hardware_scan_complete = False
        self.scan_button.setEnabled(False)
        self.status_label.setText("Scanning hardware and installed components...")
        worker = _HardwareScanWorker(self)
        worker.succeeded.connect(self._scan_succeeded)
        worker.failed.connect(self._scan_failed)
        worker.finished.connect(lambda: self.scan_button.setEnabled(True))
        self._scan_worker = worker
        worker.start()

    def _scan_succeeded(self, report: object) -> None:
        if not isinstance(report, dict):
            self._scan_failed("The hardware scan returned invalid data.")
            return
        self.report = report
        self._hardware_scan_complete = True
        self.select_required_button.setEnabled(True)
        self.download_selected_button.setEnabled(True)
        self.install_selected_button.setEnabled(True)
        self.status_label.setText(
            f"Scan complete. {len(report.get('drivers') or [])} signed driver entries found."
        )
        self._populate_hardware()
        self._populate_gpu()
        self._populate_components()
        self._populate_chipset()
        self.refresh_power_plans()
        self._refresh_history()

    def _scan_failed(self, message: str) -> None:
        self.status_label.setText(f"Scan failed: {message}")

    @staticmethod
    def _format_cim_date(value: Any) -> str:
        match = re.fullmatch(r"/Date\((\d+)(?:[+-]\d+)?\)/", str(value or ""))
        if not match:
            return str(value or "Not reported")
        date = datetime.fromtimestamp(
            int(match.group(1)) / 1000,
            tz=timezone.utc,
        ).astimezone()
        return date.strftime("%Y-%m-%d")

    def _set_rows(self, table: QTableWidget, rows: list[list[str]]) -> None:
        table.setRowCount(len(rows))
        for row_number, values in enumerate(rows):
            for column, value in enumerate(values):
                table.setItem(row_number, column, QTableWidgetItem(value))

    def _populate_hardware(self) -> None:
        cpu = self.report.get("cpu") or {}
        board = self.report.get("motherboard") or {}
        bios = self.report.get("bios") or {}
        windows = self.report.get("windows") or {}
        architecture = self.report.get("architecture", "Not detected")
        rows = [
            ["CPU manufacturer / model", f"{cpu.get('Manufacturer', '')} {cpu.get('Name', '')}".strip(), "Detected" if cpu else "Unavailable"],
            ["GPU", "; ".join(str(item.get("Name", "")) for item in self.report.get("gpus", []) if isinstance(item, dict)) or "Not detected", "Detected" if self.report.get("gpus") else "Unavailable"],
            ["Motherboard", f"{board.get('Manufacturer', '')} {board.get('Product', '')}".strip(), "Detected" if board else "Unavailable"],
            ["BIOS", f"{bios.get('Manufacturer', '')} {bios.get('SMBIOSBIOSVersion', '')} ({self._format_cim_date(bios.get('ReleaseDate'))})".strip(), "Detected" if bios else "Unavailable"],
            ["Windows", f"{windows.get('Caption', '')} {windows.get('Version', '')} build {windows.get('BuildNumber', '')}".strip(), "Detected" if windows else "Unavailable"],
            ["Architecture", str(architecture), "Detected" if architecture else "Unavailable"],
            ["Power management", "Laptop / battery present" if self._is_laptop() else "Desktop / no battery detected", "Detected"],
        ]
        self._set_rows(self.hardware_table, rows)

        issues = self.report.get("problemDevices") or []
        issue_rows = [
            [
                str(item.get("Name") or "Unknown device"),
                self._problem_description(item.get("ConfigManagerErrorCode")),
                str(item.get("PNPDeviceID") or ""),
            ]
            for item in issues
            if isinstance(item, dict)
        ]
        self._set_rows(self.problem_table, issue_rows)
        if not issue_rows:
            self.problem_table.setRowCount(1)
            self.problem_table.setItem(
                0, 0, QTableWidgetItem("No reported Device Manager problem codes")
            )

        drivers = self.report.get("drivers") or []
        driver_rows = [
            [
                str(item.get("DeviceName") or ""),
                str(item.get("DriverProviderName") or item.get("Manufacturer") or ""),
                str(item.get("DriverVersion") or ""),
                self._format_cim_date(item.get("DriverDate")),
                "Signed" if item.get("IsSigned") else "Unsigned / unknown",
            ]
            for item in drivers
            if isinstance(item, dict)
        ]
        self._set_rows(self.driver_table, driver_rows)

    def _populate_gpu(self) -> None:
        rows = []
        for gpu in self.report.get("gpus") or []:
            if not isinstance(gpu, dict):
                continue
            rows.append(
                [
                    str(gpu.get("Name") or "Unknown"),
                    str(gpu.get("AdapterCompatibility") or "Unknown"),
                    str(gpu.get("DriverVersion") or "Not reported"),
                    self._format_cim_date(gpu.get("DriverDate")),
                    "Installed; update check is manufacturer-specific",
                ]
            )
        if not rows:
            rows = [["No GPU detected", "", "", "", "Unavailable"]]
        self._set_rows(self.gpu_table, rows)

    def _populate_chipset(self) -> None:
        cpu = self.report.get("cpu") or {}
        board = self.report.get("motherboard") or {}
        self.chipset_summary.setText(
            f"CPU: {cpu.get('Manufacturer', 'Unknown')} — {cpu.get('Name', 'Not detected')}\n"
            f"Motherboard: {board.get('Manufacturer', 'Unknown')} — "
            f"{board.get('Product', 'Not detected')}"
        )

    def _open_motherboard_source(self) -> None:
        QMessageBox.information(
            self,
            "Internal installation only",
            "External support pages are disabled. This build requires an internally "
            "verified official package before it can install a chipset package.",
        )

    def _populate_components(self) -> None:
        selected_keys = set(self._selected_component_keys())
        rows = system_manager.essential_component_rows(self.report)
        self.component_table.setRowCount(len(rows))
        for row_number, component in enumerate(rows):
            key = component["key"]
            selection = QTableWidgetItem()
            selection.setFlags(
                Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable
            )
            selection.setCheckState(
                Qt.Checked if key in selected_keys else Qt.Unchecked
            )
            selection.setData(Qt.UserRole, key)
            self.component_table.setItem(row_number, 0, selection)

            catalog = system_manager.ESSENTIAL_COMPONENT_CATALOG.get(key, {})
            available = catalog.get("version", "Latest version on official page")
            downloaded = self._verified_downloads.get(key)
            status = component["status"]
            if downloaded and status != "Installed":
                status = "Verified download ready"
            if downloaded:
                size = self._format_size(int(downloaded["size"]))
            else:
                size = "Shown during download" if catalog else "See official source"
            values = (
                component["name"],
                component["installed_version"] or "Not detected",
                available,
                size,
                status,
            )
            for column, value in enumerate(values, start=1):
                self.component_table.setItem(
                    row_number,
                    column,
                    QTableWidgetItem(str(value)),
                )

            actions = QWidget()
            action_layout = QHBoxLayout(actions)
            action_layout.setContentsMargins(2, 0, 2, 0)
            download_button = QPushButton("Download")
            download_button.setEnabled(component["status"] != "Installed")
            download_button.clicked.connect(
                lambda _=False, selected=key: self._download_component(selected)
            )
            action_layout.addWidget(download_button)
            install_button = QPushButton("Install")
            install_button.setEnabled(bool(downloaded) and component["status"] != "Installed")
            install_button.clicked.connect(
                lambda _=False, selected=key: self._install_component(selected)
            )
            action_layout.addWidget(install_button)
            self.component_table.setCellWidget(row_number, 6, actions)

    @staticmethod
    def _format_size(size: int) -> str:
        if size >= 1024 * 1024:
            return f"{size / (1024 * 1024):.1f} MB"
        return f"{size / 1024:.1f} KB"

    def _is_laptop(self) -> bool:
        if not self._hardware_scan_complete:
            return True
        return bool(self.report.get("isLaptop") or self.report.get("hasBattery"))

    @staticmethod
    def _problem_description(value: Any) -> str:
        descriptions = {
            22: "Disabled (Code 22)",
            28: "Driver missing (Code 28)",
            31: "Driver/device error (Code 31)",
            43: "Windows stopped device (Code 43)",
        }
        try:
            code = int(value)
        except (TypeError, ValueError):
            return "Unknown problem"
        return descriptions.get(code, f"Device Manager code {code}")

    def _open_component_source(self, key: str) -> None:
        QMessageBox.information(
            self,
            "Not internally downloadable",
            "This component has no verified direct package in this build. "
            "No external website will be opened.",
        )

    def _selected_component_keys(self) -> list[str]:
        keys = []
        for row in range(self.component_table.rowCount()):
            item = self.component_table.item(row, 0)
            if item and item.checkState() == Qt.Checked:
                keys.append(str(item.data(Qt.UserRole)))
        return keys

    def _select_required_components(self) -> None:
        required = {
            row["key"]
            for row in system_manager.essential_component_rows(self.report)
            if row["required"] == "Required" and row["status"] == "Missing"
        }
        for row in range(self.component_table.rowCount()):
            item = self.component_table.item(row, 0)
            if item:
                item.setCheckState(
                    Qt.Checked if item.data(Qt.UserRole) in required else Qt.Unchecked
                )

    def _download_selected(self) -> None:
        if self._download_worker and self._download_worker.isRunning():
            QMessageBox.information(
                self, "Download in progress", "Wait for the current download to finish."
            )
            return
        selected = self._selected_component_keys()
        if not selected:
            QMessageBox.information(
                self, "Nothing selected", "Select one or more missing components first."
            )
            return
        self._download_queue = deque(
            key
            for key in selected
            if key in system_manager.ESSENTIAL_COMPONENT_CATALOG
        )
        self._download_had_failure = False
        unsupported = [
            key for key in selected if key not in system_manager.ESSENTIAL_COMPONENT_CATALOG
        ]
        for key in unsupported:
            self._open_component_source(key)
        if not self._download_queue:
            self.download_status_label.setText(
                "These components use their official product pages; no direct package "
                "is configured for automated downloading."
            )
            return
        self.download_selected_button.setEnabled(False)
        self._start_next_download()

    def _download_component(self, key: str) -> None:
        if key not in system_manager.ESSENTIAL_COMPONENT_CATALOG:
            self._open_component_source(key)
            return
        if self._download_worker and self._download_worker.isRunning():
            QMessageBox.information(
                self, "Download in progress", "Wait for the current download to finish."
            )
            return
        for row in range(self.component_table.rowCount()):
            item = self.component_table.item(row, 0)
            if item and item.data(Qt.UserRole) == key:
                item.setCheckState(Qt.Checked)
                break
        self._download_queue = deque((key,))
        self._download_had_failure = False
        self.download_selected_button.setEnabled(False)
        self._start_next_download()

    def _install_component(self, key: str) -> None:
        for row in range(self.component_table.rowCount()):
            item = self.component_table.item(row, 0)
            if item and item.data(Qt.UserRole) == key:
                item.setCheckState(Qt.Checked)
                self._install_selected()
                return

    def _start_next_download(self) -> None:
        if not self._download_queue:
            self.download_selected_button.setEnabled(True)
            self.download_progress.setText(
                "Selected downloads finished with errors."
                if self._download_had_failure
                else "Selected downloads finished."
            )
            self._populate_components()
            return
        key = self._download_queue.popleft()
        name = system_manager.ESSENTIAL_COMPONENT_CATALOG[key]["name"]
        self.download_status_label.setText(f"Downloading and verifying {name}...")
        self.download_progress.setText(f"{name}: 0%")
        worker = _DownloadWorker(key)
        worker.progress.connect(
            lambda value, component=name: self.download_progress.setText(
                f"{component}: {value}%"
            )
        )
        worker.succeeded.connect(self._download_succeeded)
        worker.failed.connect(self._download_failed)
        worker.finished.connect(
            lambda: QTimer.singleShot(0, self._start_next_download)
        )
        self._download_worker = worker
        worker.start()

    def _download_succeeded(self, result: object) -> None:
        if not isinstance(result, dict):
            self._download_failed("The download returned invalid verification data.")
            return
        key = str(result.get("component", ""))
        if key:
            self._verified_downloads[key] = result
            self.download_status_label.setText(
                f"Downloaded {result.get('size')} bytes; publisher and SHA-256 verified."
            )
        self._refresh_history()
        self._populate_components()

    def _download_failed(self, message: str) -> None:
        self._download_had_failure = True
        self.download_status_label.setText(f"Download failed: {message}")
        try:
            system_manager.record_history("Download failed", message)
            self._refresh_history()
        except (OSError, ValueError) as error:
            self.download_status_label.setText(
                f"Download failed: {message}; history error: {error}"
            )

    def _install_selected(self) -> None:
        selected = self._selected_component_keys()
        jobs = []
        missing = []
        for key in selected:
            package = self._verified_downloads.get(key)
            if package:
                try:
                    verified = system_manager.verify_signed_installer(
                        package["path"],
                        expected_publishers=(
                            system_manager.ESSENTIAL_COMPONENT_CATALOG[key][
                                "publisher"
                            ],
                        ),
                    )
                except (OSError, RuntimeError, ValueError) as error:
                    QMessageBox.warning(self, "Installer verification failed", str(error))
                    return
                if verified["sha256"] != package["sha256"]:
                    QMessageBox.warning(
                        self,
                        "Installer changed",
                        "The verified installer changed after download. Download it again.",
                    )
                    return
                jobs.append((key, {**package, **verified}))
            else:
                missing.append(key)

        if missing:
            QMessageBox.warning(
                self,
                "Download required",
                "Download and verify the selected component package before installing it.",
            )
            return
        if not jobs:
            QMessageBox.information(
                self, "Nothing selected", "Select a verified component package to install."
            )
            return
        names = ", ".join(
            system_manager.ESSENTIAL_COMPONENT_CATALOG[key]["name"]
            for key, _ in jobs
        )
        answer = QMessageBox.question(
            self,
            "Confirm installation",
            f"Run these signed Microsoft installers interactively?\n\n{names}\n\n"
            "Windows may show its normal UAC prompt. This application will not "
            "suppress UAC or restart Windows.",
        )
        if answer != QMessageBox.Yes:
            return
        self._install_queue = deque(jobs)
        self._install_had_failure = False
        self.install_selected_button.setEnabled(False)
        self._start_next_installer()

    def _start_next_installer(self) -> None:
        if not self._install_queue:
            self._active_install = None
            self.install_selected_button.setEnabled(True)
            if self.download_status_label.text().startswith("Installer reports"):
                self.download_status_label.setText(
                    self.download_status_label.text()
                    + " Rescan to verify; no restart was started automatically."
                )
            elif self._install_had_failure:
                self.download_status_label.setText(
                    "One or more installers returned an error. Rescan to verify "
                    "component status."
                )
            else:
                self.download_status_label.setText(
                    "Installers finished. Rescan to verify component status; restart "
                    "Windows manually if an installer requested it."
                )
            self.refresh()
            return
        key, package = self._install_queue.popleft()
        self._active_install = (key, package)
        path = package["path"]
        self.download_status_label.setText(
            f"Running {system_manager.ESSENTIAL_COMPONENT_CATALOG[key]['name']} "
            "interactively..."
        )
        if path.casefold().endswith(".msi"):
            self._installer_process.start("msiexec.exe", ["/i", path])
        else:
            self._installer_process.start(path, [])

    def _installer_finished(self, exit_code: int, _exit_status) -> None:
        if self._active_install:
            key, package = self._active_install
            detail = (
                f"{system_manager.ESSENTIAL_COMPONENT_CATALOG[key]['name']}; "
                f"exit code {exit_code}; SHA-256 {package['sha256']}"
            )
            try:
                system_manager.record_history("Installer finished", detail)
                self._refresh_history()
            except (OSError, ValueError) as error:
                self.download_status_label.setText(f"Installation history error: {error}")
        if exit_code in (1641, 3010):
            self.download_status_label.setText(
                "Installer reports that Windows should be restarted. Restart was not "
                "started automatically."
            )
        elif exit_code != 0:
            self._install_had_failure = True
            self.download_status_label.setText(
                f"Installer exited with code {exit_code}; rescan to verify the component."
            )
        QTimer.singleShot(0, self._start_next_installer)

    def _installer_error(self, _error) -> None:
        if self._active_install:
            key, package = self._active_install
            detail = (
                f"{system_manager.ESSENTIAL_COMPONENT_CATALOG[key]['name']}; "
                f"{self._installer_process.errorString()}"
            )
            try:
                system_manager.record_history("Installer launch failed", detail)
                self._refresh_history()
            except (OSError, ValueError) as error:
                self.download_status_label.setText(
                    f"Installer failed and history could not be saved: {error}"
                )
        self._install_queue.clear()
        self._active_install = None
        self._install_had_failure = True
        self.install_selected_button.setEnabled(True)
        self.download_status_label.setText(
            f"Installer did not start: {self._installer_process.errorString()}"
        )

    def refresh_power_plans(self) -> None:
        try:
            plans = system_manager.get_power_plans()
            self.plan_combo.clear()
            active = next((plan for plan in plans if plan.active), None)
            for plan in plans:
                self.plan_combo.addItem(
                    f"{plan.name}{'  (Active)' if plan.active else ''}",
                    plan.guid,
                )
            self.active_plan_label.setText(
                f"Current active plan: {active.name if active else 'Unknown'}"
            )
            self.restore_plan_button.setEnabled(
                system_manager.has_saved_original_power_plan()
            )
            self.power_status_label.setText(
                f"{len(plans)} power plans detected. "
                + (
                    "Laptop protections are active."
                    if self._is_laptop()
                    else "Desktop power-plan controls are available."
                )
            )
        except (OSError, RuntimeError, ValueError) as error:
            self.active_plan_label.setText("Current active plan: unavailable")
            self.power_status_label.setText(f"Could not read power plans: {error}")

    def _create_ultimate(self) -> None:
        self._create_standard_plan("Ultimate Performance")

    def _create_standard_plan(self, name: str) -> None:
        if self._is_laptop() and name != "Balanced":
            QMessageBox.warning(
                self,
                "Not available on this device",
                f"{name} creation is blocked on battery-powered or laptop systems.",
            )
            return
        answer = QMessageBox.question(
            self,
            "Create power plan",
            f"Create a {name} plan using Windows powercfg? This does not activate it.",
        )
        if answer != QMessageBox.Yes:
            return
        try:
            if name == "Balanced":
                plan = system_manager.ensure_balanced_power_plan()
            elif name == "High Performance":
                plan = system_manager.ensure_high_performance_power_plan(
                    is_laptop=self._is_laptop()
                )
            else:
                plan = system_manager.ensure_ultimate_power_plan(
                    is_laptop=self._is_laptop()
                )
            self.power_status_label.setText(f"Available: {plan.name}")
            self.refresh_power_plans()
        except (OSError, RuntimeError, ValueError) as error:
            self.power_status_label.setText(f"Could not create the plan: {error}")
            QMessageBox.warning(self, "Power plan error", str(error))

    def _activate_selected_plan(self) -> None:
        guid = self.plan_combo.currentData()
        if not guid:
            QMessageBox.information(self, "No plan selected", "Refresh available plans first.")
            return
        plan_name = self.plan_combo.currentText().replace("  (Active)", "")
        answer = QMessageBox.question(
            self,
            "Confirm power-plan change",
            f"Switch Windows to {plan_name}? Your original plan will be saved for restoration.",
        )
        if answer != QMessageBox.Yes:
            return
        try:
            plan = system_manager.activate_power_plan(
                str(guid),
                is_laptop=self._is_laptop(),
            )
            self.power_status_label.setText(f"Active plan: {plan.name}")
            self.refresh_power_plans()
        except (OSError, RuntimeError, ValueError) as error:
            self.power_status_label.setText(f"Could not activate the plan: {error}")
            QMessageBox.warning(self, "Power plan error", str(error))

    def _restore_original_plan(self) -> None:
        answer = QMessageBox.question(
            self,
            "Restore original plan",
            "Restore the power plan saved before the first change?",
        )
        if answer != QMessageBox.Yes:
            return
        try:
            plan = system_manager.restore_original_power_plan()
            self.power_status_label.setText(f"Restored: {plan.name}")
            self.refresh_power_plans()
        except (OSError, RuntimeError, ValueError) as error:
            self.power_status_label.setText(f"Could not restore the plan: {error}")
            QMessageBox.warning(self, "Power plan error", str(error))

    def _refresh_history(self) -> None:
        try:
            history = system_manager.get_installation_history()
        except (OSError, ValueError) as error:
            self.download_status_label.setText(f"Could not read installation history: {error}")
            return
        history.reverse()
        self.history_table.setRowCount(len(history))
        for row, event in enumerate(history):
            values = (
                str(event.get("timestamp", "")),
                str(event.get("action", "")),
                str(event.get("details", "")),
            )
            for column, value in enumerate(values):
                self.history_table.setItem(row, column, QTableWidgetItem(value))

