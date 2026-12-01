from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QProgressBar,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import windows_manager


class _Worker(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, operation: Callable[[], Any]) -> None:
        super().__init__()
        self.operation = operation

    def run(self) -> None:
        try:
            self.succeeded.emit(self.operation())
        except Exception as error:
            self.failed.emit(f"{type(error).__name__}: {error}")


class WindowsOptimizerPage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._worker: _Worker | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 22)
        root.setSpacing(12)
        title = QLabel("WINDOWS OPTIMIZER")
        title.setObjectName("pageTitle")
        root.addWidget(title)
        subtitle = QLabel(
            "User-selected Windows cleanup, application removal, safe tweaks, "
            "hardware monitoring, repairs, and update controls."
        )
        subtitle.setWordWrap(True)
        subtitle.setObjectName("muted")
        root.addWidget(subtitle)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        root.addWidget(self.progress)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.catalog_tables: dict[str, QTableWidget] = {}

        self._build_appx_tab()
        self._build_cleanup_tab()
        self._build_tweaks_tab()
        self._build_catalog_tab("essential", "Essential Tweaks")
        self._build_catalog_tab("advanced", "Advanced Tweaks")
        self._build_catalog_tab("preferences", "Customize Preferences")
        self._build_profiles_tab()
        self._build_dns_tab()
        self._build_power_plans_tab()
        self._build_hardware_tab()
        self._build_repairs_tab()
        self._build_updates_tab()

    def _table(self, headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.horizontalHeader().setStretchLastSection(True)
        return table

    def _run(self, operation: Callable[[], Any], callback: Callable[[Any], None]) -> None:
        if self._worker and self._worker.isRunning():
            return
        self.progress.show()
        worker = _Worker(operation)
        worker.succeeded.connect(callback)
        worker.failed.connect(self._operation_failed)
        worker.finished.connect(self.progress.hide)
        self._worker = worker
        worker.start()

    def _operation_failed(self, message: str) -> None:
        QMessageBox.warning(self, "Windows operation failed", message)

    def _build_appx_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        warning = QLabel(
            "Only selected applications are changed. Critical Windows components "
            "are protected. Provisioned-package removal affects future users."
        )
        warning.setWordWrap(True)
        warning.setObjectName("muted")
        layout.addWidget(warning)
        self.appx_table = self._table(
            ["Select", "Application", "Status", "Package", "Scope", "Safety"]
        )
        self.appx_table.setColumnWidth(0, 55)
        layout.addWidget(self.appx_table, 1)
        controls = QHBoxLayout()
        for text, callback in (
            ("Select All", self._appx_select_all),
            ("Deselect All", self._appx_deselect_all),
            ("Remove Selected", self._appx_remove_selected),
            ("Restore Provisioned/Registered", self._appx_restore_selected),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            controls.addWidget(button)
        layout.addLayout(controls)
        self.appx_summary = QLabel("")
        layout.addWidget(self.appx_summary)
        self.tabs.addTab(page, "Windows Debloat")

    def _appx_select_all(self) -> None:
        for row in range(self.appx_table.rowCount()):
            item = self.appx_table.item(row, 0)
            if item and item.data(Qt.UserRole + 1) is not True:
                item.setCheckState(Qt.Checked)

    def _appx_deselect_all(self) -> None:
        for row in range(self.appx_table.rowCount()):
            item = self.appx_table.item(row, 0)
            if item:
                item.setCheckState(Qt.Unchecked)

    def _selected_appx(self) -> list[str]:
        selected = []
        for row in range(self.appx_table.rowCount()):
            item = self.appx_table.item(row, 0)
            if item and item.checkState() == Qt.Checked:
                selected.append(str(item.data(Qt.UserRole)))
        return selected

    def _appx_remove_selected(self) -> None:
        selected = self._selected_appx()
        if not selected:
            QMessageBox.information(self, "No applications selected", "Select at least one application.")
            return
        confirm = QMessageBox.question(
            self,
            "Remove selected applications?",
            "Remove only the selected applications from the current user?",
        )
        if confirm != QMessageBox.Yes:
            return

        def operation() -> dict[str, Any]:
            results = []
            for package in selected:
                try:
                    results.append(windows_manager.remove_appx(package, "current"))
                except Exception as error:
                    results.append({"package": package, "status": "Failed", "error": str(error)})
            return {"results": results}

        self._run(operation, lambda result: self._show_appx_result(result))

    def _appx_restore_selected(self) -> None:
        selected = self._selected_appx()
        if not selected:
            QMessageBox.information(self, "No applications selected", "Select at least one application.")
            return
        self._run(
            lambda: {"results": [
                windows_manager.reinstall_appx(package)
                if not package.lower().startswith("microsoft.windows.")
                else {"package": package, "status": "Skipped", "error": "Protected component"}
                for package in selected
            ]},
            lambda result: self._show_appx_result(result),
        )

    def _show_appx_result(self, result: dict[str, Any]) -> None:
        results = result.get("results", [])
        success = sum(1 for item in results if item.get("status") in ("Successfully Removed", "Restoration attempted"))
        failed = sum(1 for item in results if item.get("status") in ("Failed", "Skipped"))
        self.appx_summary.setText(f"Completed: {success} successful, {failed} failed or skipped.")
        self.refresh_appx()

    def refresh_appx(self) -> None:
        self._run(windows_manager.scan_appx, self._populate_appx)

    def _populate_appx(self, apps: list[dict[str, Any]]) -> None:
        previous = self._selected_appx()
        self.appx_table.setRowCount(len(apps))
        for row, app in enumerate(apps):
            removable = app.get("removable") is not False
            critical = app.get("critical") is True
            item = QTableWidgetItem()
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if str(app.get("name")) in previous else Qt.Unchecked)
            item.setData(Qt.UserRole, app.get("package") or app.get("name"))
            item.setData(Qt.UserRole + 1, not removable)
            self.appx_table.setItem(row, 0, item)
            values = (
                str(app.get("name") or ""),
                str(app.get("status") or ""),
                str(app.get("package") or ""),
                str(app.get("scope") or ""),
                "Protected" if critical else ("Removable" if removable else "Warning"),
            )
            for column, value in enumerate(values, 1):
                cell = QTableWidgetItem(value)
                if critical:
                    cell.setForeground(Qt.red)
                self.appx_table.setItem(row, column, cell)
        self.appx_summary.setText(f"{len(apps)} applications and provisioned packages found.")

    def _build_cleanup_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.cleanup_table = self._table(["Select", "Cleanup category", "Estimated size", "Path"])
        layout.addWidget(self.cleanup_table, 1)
        controls = QHBoxLayout()
        for text, callback in (
            ("Scan", self.refresh_cleanup),
            ("Select All", lambda: self._set_cleanup_selection(True)),
            ("Deselect All", lambda: self._set_cleanup_selection(False)),
            ("Clean Selected", self._clean_selected),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            controls.addWidget(button)
        layout.addLayout(controls)
        self.cleanup_summary = QLabel("")
        layout.addWidget(self.cleanup_summary)
        self.tabs.addTab(page, "Windows Cleanup")

    def refresh_cleanup(self) -> None:
        self._run(windows_manager.scan_cleanup, self._populate_cleanup)

    def _populate_cleanup(self, data: dict[str, dict[str, Any]]) -> None:
        self.cleanup_table.setRowCount(len(data))
        total = 0
        for row, (name, info) in enumerate(data.items()):
            item = QTableWidgetItem()
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
            item.setData(Qt.UserRole, name)
            self.cleanup_table.setItem(row, 0, item)
            size = int(info.get("bytes", 0))
            total += size
            values = (name, self._size(size), str(info.get("path", "")))
            for column, value in enumerate(values, 1):
                self.cleanup_table.setItem(row, column, QTableWidgetItem(value))
        self.cleanup_summary.setText(f"Estimated recoverable storage: {self._size(total)}")

    @staticmethod
    def _size(size: int) -> str:
        return f"{size / (1024 ** 3):.2f} GB" if size >= 1024 ** 3 else f"{size / (1024 ** 2):.1f} MB"

    def _set_cleanup_selection(self, checked: bool) -> None:
        state = Qt.Checked if checked else Qt.Unchecked
        for row in range(self.cleanup_table.rowCount()):
            item = self.cleanup_table.item(row, 0)
            if item:
                item.setCheckState(state)

    def _clean_selected(self) -> None:
        selected = []
        for row in range(self.cleanup_table.rowCount()):
            item = self.cleanup_table.item(row, 0)
            if item and item.checkState() == Qt.Checked:
                selected.append(str(item.data(Qt.UserRole)))
        if not selected:
            QMessageBox.information(self, "No cleanup selected", "Select at least one cleanup category.")
            return
        confirm = QMessageBox.question(
            self,
            "Clean selected categories?",
            "Delete only files inside the selected verified temporary categories?",
        )
        if confirm != QMessageBox.Yes:
            return
        self._run(
            lambda: windows_manager.clean_selected(selected),
            lambda result: self.cleanup_summary.setText(
                f"Cleaned: {len(result['success'])} categories; "
                f"failed: {len(result['failed'])}; removed: {self._size(result['bytes_removed'])}"
            ),
        )

    def _build_tweaks_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        warning = QLabel(
            "Only explicitly selected settings are changed. Registry backups and "
            "undo operations are recorded by the application."
        )
        warning.setWordWrap(True)
        warning.setObjectName("muted")
        layout.addWidget(warning)
        self.tweak_table = self._table(
            ["Select", "Name", "Description", "Benefit", "Risk", "Current status"]
        )
        layout.addWidget(self.tweak_table, 1)
        controls = QHBoxLayout()
        for text, callback in (
            ("Scan", self.refresh_tweaks),
            ("Select All", lambda: self._set_tweak_selection(True)),
            ("Deselect All", lambda: self._set_tweak_selection(False)),
            ("Apply Selected", self._apply_selected_tweaks),
            ("Undo Selected", self._undo_selected_tweaks),
            ("Create Restore Point", self._create_restore_point),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            controls.addWidget(button)
        layout.addLayout(controls)
        self.tweak_summary = QLabel("")
        layout.addWidget(self.tweak_summary)
        self.tabs.addTab(page, "Performance Tweaks")

    def refresh_tweaks(self) -> None:
        self._run(windows_manager.get_tweak_status, self._populate_tweaks)

    def _populate_tweaks(self, data: dict[str, dict[str, Any]]) -> None:
        self.tweak_table.setRowCount(len(data))
        for row, (key, tweak) in enumerate(data.items()):
            item = QTableWidgetItem()
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
            item.setData(Qt.UserRole, key)
            self.tweak_table.setItem(row, 0, item)
            values = (
                str(tweak["name"]),
                str(tweak["description"]),
                str(tweak["benefit"]),
                str(tweak["risk"]),
                str(tweak["current"]),
            )
            for column, value in enumerate(values, 1):
                self.tweak_table.setItem(row, column, QTableWidgetItem(value))
        self.tweak_summary.setText(f"{len(data)} reviewed performance tweaks.")

    def _set_tweak_selection(self, checked: bool) -> None:
        state = Qt.Checked if checked else Qt.Unchecked
        for row in range(self.tweak_table.rowCount()):
            item = self.tweak_table.item(row, 0)
            if item:
                item.setCheckState(state)

    def _selected_tweaks(self) -> list[str]:
        selected = []
        for row in range(self.tweak_table.rowCount()):
            item = self.tweak_table.item(row, 0)
            if item and item.checkState() == Qt.Checked:
                selected.append(str(item.data(Qt.UserRole)))
        return selected

    def _apply_selected_tweaks(self) -> None:
        selected = self._selected_tweaks()
        if not selected:
            QMessageBox.information(self, "No tweaks selected", "Select at least one tweak.")
            return
        confirm = QMessageBox.question(
            self,
            "Apply selected tweaks?",
            "Apply only the selected registry settings and record them for rollback?",
        )
        if confirm != QMessageBox.Yes:
            return
        self._run(
            lambda: [windows_manager.apply_tweak(key) for key in selected],
            lambda result: (
                self.tweak_summary.setText(f"{len(result)} selected tweaks applied."),
                self.refresh_tweaks(),
            ),
        )

    def _undo_selected_tweaks(self) -> None:
        selected = self._selected_tweaks()
        if not selected:
            QMessageBox.information(self, "No tweaks selected", "Select at least one tweak.")
            return
        self._run(
            lambda: [windows_manager.undo_tweak(key) for key in selected],
            lambda result: (
                self.tweak_summary.setText(f"{len(result)} selected tweaks restored."),
                self.refresh_tweaks(),
            ),
        )

    def _create_restore_point(self) -> None:
        confirm = QMessageBox.question(
            self,
            "Create restore point?",
            "Request a Windows restore point before applying system changes?",
        )
        if confirm != QMessageBox.Yes:
            return
        self._run(
            lambda: windows_manager.create_restore_point(),
            lambda result: self.tweak_summary.setText(str(result)),
        )

    def _build_catalog_tab(self, category: str, title: str) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        warning = QLabel(
            "Each switch is shown with its real Windows status. Applying a selected "
            "option changes only the listed setting and requires confirmation."
        )
        warning.setWordWrap(True)
        warning.setObjectName("muted")
        layout.addWidget(warning)
        table = self._table(
            ["Select", "Name", "Description", "Benefit", "Risk", "Current status"]
        )
        table.setColumnWidth(0, 55)
        layout.addWidget(table, 1)
        self.catalog_tables[category] = table
        controls = QHBoxLayout()
        scan = QPushButton("Scan")
        scan.clicked.connect(lambda: self.refresh_catalog(category))
        select_all = QPushButton("Select All")
        select_all.clicked.connect(lambda: self._set_catalog_selection(category, True))
        clear = QPushButton("Deselect All")
        clear.clicked.connect(lambda: self._set_catalog_selection(category, False))
        apply = QPushButton("Apply Selected")
        apply.clicked.connect(lambda: self._apply_catalog(category))
        undo = QPushButton("Undo Selected")
        undo.clicked.connect(lambda: self._undo_catalog(category))
        for button in (scan, select_all, clear, apply, undo):
            controls.addWidget(button)
        layout.addLayout(controls)
        summary = QLabel("")
        summary.setObjectName("muted")
        layout.addWidget(summary)
        setattr(self, f"{category}_summary", summary)
        self.tabs.addTab(page, title)

    def refresh_catalog(self, category: str) -> None:
        self._run(
            lambda: windows_manager.get_catalog_status(category),
            lambda data: self._populate_catalog(category, data),
        )

    def _populate_catalog(
        self,
        category: str,
        data: dict[str, dict[str, Any]],
    ) -> None:
        table = self.catalog_tables[category]
        table.setRowCount(len(data))
        for row, (key, tweak) in enumerate(data.items()):
            item = QTableWidgetItem()
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
            item.setData(Qt.UserRole, key)
            table.setItem(row, 0, item)
            values = (
                str(tweak["name"]),
                str(tweak["description"]),
                str(tweak["benefit"]),
                str(tweak["risk"]),
                str(tweak["current"]),
            )
            for column, value in enumerate(values, 1):
                table.setItem(row, column, QTableWidgetItem(value))
        getattr(self, f"{category}_summary").setText(
            f"{len(data)} supported options detected."
        )

    def _set_catalog_selection(self, category: str, checked: bool) -> None:
        state = Qt.Checked if checked else Qt.Unchecked
        for row in range(self.catalog_tables[category].rowCount()):
            item = self.catalog_tables[category].item(row, 0)
            if item:
                item.setCheckState(state)

    def _selected_catalog_keys(self, category: str) -> list[str]:
        selected = []
        table = self.catalog_tables[category]
        for row in range(table.rowCount()):
            item = table.item(row, 0)
            if item and item.checkState() == Qt.Checked:
                selected.append(str(item.data(Qt.UserRole)))
        return selected

    def _apply_catalog(self, category: str) -> None:
        selected = self._selected_catalog_keys(category)
        if not selected:
            QMessageBox.information(self, "No options selected", "Select at least one option.")
            return
        confirm = QMessageBox.question(
            self,
            "Apply selected Windows options?",
            "Apply only the selected options and record the results?",
        )
        if confirm != QMessageBox.Yes:
            return
        self._run(
            lambda: [
                windows_manager.apply_catalog_tweak(category, key)
                for key in selected
            ],
            lambda result: (
                getattr(self, f"{category}_summary").setText(
                    f"{len(result)} selected options completed."
                ),
                self.refresh_catalog(category),
            ),
        )

    def _undo_catalog(self, category: str) -> None:
        selected = self._selected_catalog_keys(category)
        if not selected:
            QMessageBox.information(self, "No options selected", "Select at least one option.")
            return
        confirm = QMessageBox.question(
            self,
            "Undo selected Windows options?",
            "Restore only the selected options where a supported reversal exists?",
        )
        if confirm != QMessageBox.Yes:
            return
        self._run(
            lambda: [
                windows_manager.undo_catalog_tweak(category, key)
                for key in selected
            ],
            lambda result: (
                getattr(self, f"{category}_summary").setText(
                    f"{len(result)} selected options processed for rollback."
                ),
                self.refresh_catalog(category),
            ),
        )

    def _build_profiles_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        warning = QLabel(
            "Profiles only select supported options. They never apply changes "
            "automatically. Review the selection, then use Apply Selected."
        )
        warning.setWordWrap(True)
        warning.setObjectName("muted")
        layout.addWidget(warning)
        self.profile_combo = QComboBox()
        self.profile_combo.addItems(("Standard", "Minimal", "Advanced", "Clear"))
        layout.addWidget(self.profile_combo)
        apply_profile = QPushButton("Apply Profile Selection")
        apply_profile.clicked.connect(self._apply_profile_selection)
        layout.addWidget(apply_profile)
        self.profile_summary = QLabel("No profile applied.")
        layout.addWidget(self.profile_summary)
        layout.addStretch(1)
        self.tabs.addTab(page, "Recommended Selections")

    def _apply_profile_selection(self) -> None:
        profile = self.profile_combo.currentText()
        keys = windows_manager.get_profile_keys(profile)
        for category, table in self.catalog_tables.items():
            for row in range(table.rowCount()):
                item = table.item(row, 0)
                if item:
                    item.setCheckState(
                        Qt.Checked
                        if str(item.data(Qt.UserRole)) in keys
                        else Qt.Unchecked
                    )
        self.profile_summary.setText(
            f"{profile} profile selected {len(keys)} options. Review before applying."
        )

    def _build_dns_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.dns_status = QLabel("DNS status has not been checked.")
        self.dns_status.setWordWrap(True)
        layout.addWidget(self.dns_status)
        controls = QHBoxLayout()
        self.dns_combo = QComboBox()
        self.dns_combo.addItems(("Default", "Cloudflare", "Google", "Quad9"))
        controls.addWidget(self.dns_combo, 1)
        check = QPushButton("Detect DNS")
        check.clicked.connect(self.refresh_dns)
        apply = QPushButton("Apply and Verify")
        apply.clicked.connect(self._apply_dns)
        controls.addWidget(check)
        controls.addWidget(apply)
        layout.addLayout(controls)
        layout.addStretch(1)
        self.tabs.addTab(page, "DNS Settings")

    def refresh_dns(self) -> None:
        self._run(windows_manager.get_dns_status, self._populate_dns)

    def _populate_dns(self, data: dict[str, Any]) -> None:
        dns = ", ".join(str(item) for item in data.get("dns", [])) or "Not configured"
        adapter = str(data.get("adapter") or data.get("interfaceAlias") or "No active adapter")
        self.dns_status.setText(f"Active adapter: {adapter}\nCurrent DNS: {dns}")

    def _apply_dns(self) -> None:
        provider = self.dns_combo.currentText()
        confirm = QMessageBox.question(
            self,
            "Change active adapter DNS?",
            f"Change IPv4 DNS on the currently active adapter to {provider}, then verify Windows?",
        )
        if confirm != QMessageBox.Yes:
            return
        self._run(
            lambda: windows_manager.apply_dns(provider),
            lambda result: self.dns_status.setText(
                f"{result['status']}: {result['provider']} - "
                + (", ".join(str(item) for item in result.get("dns", [])) or "Default DHCP")
            ),
        )

    def _build_power_plans_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.performance_status = QLabel("Power plan status has not been checked.")
        layout.addWidget(self.performance_status)
        enable = QPushButton("Enable Ultimate Performance")
        enable.clicked.connect(lambda: self._change_performance_plan(True))
        disable = QPushButton("Disable / Restore")
        disable.clicked.connect(lambda: self._change_performance_plan(False))
        layout.addWidget(enable)
        layout.addWidget(disable)
        layout.addStretch(1)
        self.tabs.addTab(page, "Performance Plans")

    def _change_performance_plan(self, enable: bool) -> None:
        action = "enable" if enable else "disable"
        confirm = QMessageBox.question(
            self,
            f"{action.title()} Ultimate Performance?",
            f"Windows will be asked to {action} and verify the active power plan.",
        )
        if confirm != QMessageBox.Yes:
            return
        operation = (
            windows_manager.enable_ultimate_performance
            if enable
            else windows_manager.disable_ultimate_performance
        )
        self._run(
            operation,
            lambda result: self.performance_status.setText(
                f"{result['status']}: {result['plan']} ({result['guid']})"
            ),
        )

    def _build_hardware_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.hardware_table = self._table(
            ["Component", "Details", "Current status"]
        )
        layout.addWidget(self.hardware_table, 1)
        controls = QHBoxLayout()
        scan = QPushButton("Analyze System")
        scan.clicked.connect(self.refresh_hardware)
        controls.addWidget(scan)
        controls.addStretch(1)
        layout.addLayout(controls)
        self.tabs.addTab(page, "Gaming / CPU / GPU")

    def refresh_hardware(self) -> None:
        self._run(windows_manager.analyze_system, self._populate_hardware)

    def _populate_hardware(self, data: dict[str, Any]) -> None:
        cpu = data.get("cpu") or {}
        gpu = data.get("gpu") or []
        os_data = data.get("os") or {}
        ram = data.get("ram") or {}
        storage = data.get("storage") or {}
        rows = [
            ("CPU", str(cpu.get("Name") or "Not detected"), f"{data.get('cpu_usage', 'Unavailable')}% utilization"),
            ("GPU", "; ".join(str(item.get("Name") or "") for item in gpu if isinstance(item, dict)) or "Not detected", "Safe graphics settings only"),
            ("RAM", f"{ram.get('total_gb', 'Unknown')} GB", f"{ram.get('available_gb', 'Unknown')} GB available"),
            ("Storage", f"{storage.get('total_gb', 'Unknown')} GB", f"{storage.get('free_gb', 'Unknown')} GB free"),
            ("Windows", str(os_data.get("Caption") or ""), f"Build {os_data.get('BuildNumber', 'Unknown')}"),
            ("Processes", str(data.get("running_processes", 0)), "Current process count"),
            ("GPU scheduling / Game Mode", "Hardware-supported settings may vary", "No unsupported setting forced"),
        ]
        self.hardware_table.setRowCount(len(rows))
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                self.hardware_table.setItem(row, column, QTableWidgetItem(str(value)))

    def _build_repairs_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel(
            "Windows repair tools run with elevated Windows prompts only where "
            "required. Network reset requires a separate confirmed restart workflow."
        )
        note.setWordWrap(True)
        note.setObjectName("muted")
        layout.addWidget(note)
        self.repair_table = self._table(["Operation", "Status", "Output"])
        operations = ("SFC", "DISM", "DNS", "Network", "Windows Update")
        self.repair_table.setRowCount(len(operations))
        for row, operation in enumerate(operations):
            self.repair_table.setItem(row, 0, QTableWidgetItem(operation))
            self.repair_table.setItem(row, 1, QTableWidgetItem("Ready"))
            run = QPushButton("Run")
            run.clicked.connect(lambda _=False, name=operation: self._run_repair(name))
            container = QWidget()
            container_layout = QHBoxLayout(container)
            container_layout.setContentsMargins(2, 0, 2, 0)
            container_layout.addWidget(run)
            self.repair_table.setCellWidget(row, 2, container)
        layout.addWidget(self.repair_table, 1)
        self.tabs.addTab(page, "Windows Fixes & Repair")

    def _run_repair(self, operation: str) -> None:
        row = next(
            (
                row
                for row in range(self.repair_table.rowCount())
                if self.repair_table.item(row, 0).text() == operation
            ),
            None,
        )
        if row is not None:
            self.repair_table.setItem(row, 1, QTableWidgetItem("Running"))
        self._run(
            lambda: windows_manager.run_windows_repair(operation),
            lambda result: self._repair_result(operation, result),
        )

    def _repair_result(self, operation: str, result: dict[str, Any]) -> None:
        for row in range(self.repair_table.rowCount()):
            item = self.repair_table.item(row, 0)
            if item and item.text() == operation:
                self.repair_table.setItem(row, 1, QTableWidgetItem(str(result.get("status", ""))))
                break
        if operation == "Network":
            QMessageBox.information(
                self,
                "Network reset unsupported",
                "A network reset can disrupt connectivity and is not applied automatically.",
            )

    def _build_updates_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel(
            "Windows Update detection starts the supported Windows update agent. "
            "Security updates are never disabled by this application."
        )
        note.setWordWrap(True)
        note.setObjectName("muted")
        layout.addWidget(note)
        self.update_status = QLabel("Update status has not been checked.")
        layout.addWidget(self.update_status)
        check = QPushButton("Check Windows Updates")
        check.clicked.connect(lambda: self._run(
            lambda: windows_manager.run_windows_repair("Windows Update"),
            lambda result: self.update_status.setText(
                f"{result.get('status', 'Completed')}: Windows Update scan requested."
            ),
        ))
        layout.addWidget(check)
        layout.addStretch(1)
        self.tabs.addTab(page, "Windows Update")

    def refresh(self) -> None:
        if not self.appx_table.rowCount():
            self.refresh_appx()
        if not self.cleanup_table.rowCount():
            self.refresh_cleanup()
        if not self.tweak_table.rowCount():
            self.refresh_tweaks()
        for category in ("essential", "advanced", "preferences"):
            if not self.catalog_tables[category].rowCount():
                self.refresh_catalog(category)
        self.refresh_dns()
