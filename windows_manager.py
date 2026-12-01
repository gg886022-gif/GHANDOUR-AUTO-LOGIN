import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

import config


CRITICAL_APPX = (
    "microsoft.windows.startmenuexperiencehost",
    "microsoft.windows.shellexperiencehost",
    "microsoft.windows.search",
    "microsoft.accountscontrol",
    "microsoft.credentialdialog",
    "microsoft.lockapp",
    "microsoft.screensketch",
    "microsoft.sechealthui",
    "microsoft.windows.securitycenter",
)


def _run_powershell(script: str, timeout: int = 120) -> str:
    if os.name != "nt":
        raise OSError("Windows PowerShell is required.")
    import base64

    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    result = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-EncodedCommand",
            encoded,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        shell=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "PowerShell operation failed.")
    return result.stdout.strip()


def scan_appx() -> list[dict[str, Any]]:
    script = r"""
$ErrorActionPreference = 'SilentlyContinue'
$critical = @(
 'microsoft.windows.startmenuexperiencehost','microsoft.windows.shellexperiencehost',
 'microsoft.windows.search','microsoft.accountscontrol','microsoft.credentialdialog',
 'microsoft.lockapp','microsoft.screensketch','microsoft.sechealthui',
 'microsoft.windows.securitycenter'
)
$packages = @()
$installed = @(Get-AppxPackage | Select-Object Name, PackageFullName, Version, Status, InstallLocation)
foreach ($p in $installed) {
 $provisioned = @(Get-AppxProvisionedPackage -Online | Where-Object { $_.DisplayName -eq $p.Name })
 $packages += [ordered]@{
  name=$p.Name; package=$p.PackageFullName; version=([string]$p.Version);
  status='Installed'; removable=($p.Name -notin $critical); critical=($p.Name -in $critical);
  provisioned=($provisioned.Count -gt 0); scope='Current user / All users'; installLocation=$p.InstallLocation
 }
}
$known = @($packages | ForEach-Object { $_.name })
foreach ($p in @(Get-AppxProvisionedPackage -Online)) {
 if ($p.DisplayName -notin $known) {
  $packages += [ordered]@{
   name=$p.DisplayName; package=$p.PackageName; version='Provisioned';
   status='Provisioned (not installed)'; removable=($p.DisplayName -notin $critical);
   critical=($p.DisplayName -in $critical); provisioned=$true; scope='Provisioned for new users'; installLocation=''
  }
 }
}
$packages | ConvertTo-Json -Depth 5 -Compress
"""
    output = _run_powershell(script, 180)
    if not output:
        return []
    data = json.loads(output)
    if isinstance(data, dict):
        data = [data]
    return data if isinstance(data, list) else []


def remove_appx(package: str, scope: str = "current") -> dict[str, Any]:
    if not package or "\n" in package or "\r" in package:
        raise ValueError("Invalid AppX package name.")
    lower = package.casefold()
    if any(lower == name or lower.startswith(name + "_") for name in CRITICAL_APPX):
        raise PermissionError("Critical Windows package is protected.")
    if scope not in ("current", "all", "provisioned"):
        raise ValueError("Unsupported AppX removal scope.")
    quoted = package.replace("'", "''")
    if scope == "current":
        script = f"$p=Get-AppxPackage | Where-Object PackageFullName -eq '{quoted}' -ErrorAction Stop; if($p){{ $p | Remove-AppxPackage -ErrorAction Stop }}"
    elif scope == "all":
        script = f"$p=Get-AppxPackage -AllUsers -Name '{quoted}' -ErrorAction Stop; if($p){{ $p | Remove-AppxPackage -AllUsers -ErrorAction Stop }}"
    else:
        script = f"$p=Get-AppxProvisionedPackage -Online | Where-Object DisplayName -eq '{quoted}'; if($p){{ $p | Remove-AppxProvisionedPackage -Online -AllUsers -ErrorAction Stop }}"
    _run_powershell(script, 180)
    return {"package": package, "scope": scope, "status": "Successfully Removed"}


def reinstall_appx(package: str) -> dict[str, Any]:
    if not package:
        raise ValueError("Invalid AppX package name.")
    quoted = package.replace("'", "''")
    script = f"""
$p = Get-AppxProvisionedPackage -Online | Where-Object {{ $_.DisplayName -eq '{quoted}' }}
if (-not $p) {{ throw 'No supported provisioned package registration was found.' }}
Add-AppxPackage -Register -DisableDevelopmentMode -Path (Join-Path $p.InstallLocation 'AppxManifest.xml') -ErrorAction Stop
"""
    _run_powershell(script, 180)
    return {"package": package, "status": "Restoration attempted"}


CLEANUP_LOCATIONS = {
    "Windows temporary files": (r"$env:SystemRoot\Temp", "directory"),
    "User temporary files": (r"$env:TEMP", "directory"),
    "Old temporary installation files": (r"$env:ProgramData\Microsoft\Windows\Caches", "directory"),
}


def scan_cleanup() -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    candidates = {
        "Windows temporary files": Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Temp",
        "User temporary files": Path(os.environ.get("TEMP", str(Path.home() / "AppData" / "Local" / "Temp"))),
        "Recycle Bin": None,
        "Safe application caches": Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Temp",
        "Old temporary installation files": Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Caches",
    }
    for name, path in candidates.items():
        size = 0
        if path and path.exists():
            try:
                for root, dirs, files in os.walk(path):
                    for filename in files:
                        try:
                            size += (Path(root) / filename).stat().st_size
                        except OSError:
                            pass
            except OSError:
                pass
        result[name] = {"path": str(path) if path else "Recycle Bin", "bytes": size}
    return result


def clean_selected(items: Iterable[str], progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    scan = scan_cleanup()
    success = []
    failed = []
    bytes_removed = 0
    for name in items:
        if progress:
            progress(name)
        try:
            if name == "Recycle Bin":
                _run_powershell("Clear-RecycleBin -Force -ErrorAction SilentlyContinue")
            elif name in scan:
                path_text = scan[name]["path"]
                if not path_text or path_text == "Recycle Bin":
                    raise ValueError("Cleanup path is unavailable.")
                path = Path(path_text)
                if not path.exists():
                    continue
                before = scan[name]["bytes"]
                if name == "Safe application caches":
                    for child in path.iterdir():
                        if child.is_dir():
                            shutil.rmtree(child, ignore_errors=True)
                        elif child.is_file():
                            child.unlink(missing_ok=True)
                else:
                    for child in path.iterdir():
                        if child.is_dir():
                            shutil.rmtree(child, ignore_errors=True)
                        elif child.is_file():
                            child.unlink(missing_ok=True)
                bytes_removed += before
            else:
                raise ValueError("Unknown cleanup category.")
            success.append(name)
        except (OSError, RuntimeError, ValueError) as error:
            failed.append({"name": name, "error": str(error)})
    return {"success": success, "failed": failed, "bytes_removed": bytes_removed}


TWEAK_CATALOG = {
    "response_standbyclear": {
        "name": "Clear Standing Memory on Shutdown",
        "description": "Configures the existing Windows memory-standby policy.",
        "benefit": "Can improve memory availability after shutdown.",
        "risk": "Low",
        "path": r"HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management",
        "property": "ClearPageFileAtShutdown",
        "value": 0,
        "undo": 0,
        "kind": "DWORD",
    },
    "game_dvr": {
        "name": "Disable Game DVR and Broadcast",
        "description": "Disables the Windows GameDVR user setting.",
        "benefit": "May reduce background capture activity.",
        "risk": "Low",
        "path": r"HKCU:\System\GameConfigStore",
        "property": "GameDVR_Enabled",
        "value": 0,
        "undo": 1,
        "kind": "DWORD",
    },
    "visual_effects": {
        "name": "Use Best Appearance Visual Effects",
        "description": "Changes visual-effects preferences only; no protected system files.",
        "benefit": "Preserves visual responsiveness.",
        "risk": "Low",
        "path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects",
        "property": "VisualFXSetting",
        "value": 1,
        "undo": 2,
        "kind": "DWORD",
    },
}


ESSENTIAL_TWEAK_CATALOG = {
    "activity_history": {
        "name": "Activity History",
        "description": "Controls Windows activity-history collection.",
        "benefit": "Reduces local activity timeline data.",
        "risk": "Low",
        "path": r"HKLM:\SOFTWARE\Policies\Microsoft\Windows\System",
        "property": "PublishUserActivities",
        "value": 0,
        "undo": 1,
        "kind": "DWORD",
    },
    "delivery_optimization": {
        "name": "Delivery Optimization",
        "description": "Disables peer-to-peer update downloads.",
        "benefit": "May reduce background network activity.",
        "risk": "Low",
        "path": r"HKLM:\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization",
        "property": "DODownloadMode",
        "value": 0,
        "undo": 1,
        "kind": "DWORD",
    },
    "end_task_menu": {
        "name": "End Task Context Menu",
        "description": "Shows End Task directly in the taskbar context menu.",
        "benefit": "Provides quicker access to running applications.",
        "risk": "Low",
        "path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
        "property": "TaskbarEndTask",
        "value": 1,
        "undo": 0,
        "kind": "DWORD",
    },
    "location_tracking": {
        "name": "Location Tracking",
        "description": "Disables the policy-level location-tracking toggle.",
        "benefit": "Reduces location access.",
        "risk": "Medium",
        "path": r"HKLM:\SOFTWARE\Policies\Microsoft\Windows\LocationAndSensors",
        "property": "DisableLocation",
        "value": 1,
        "undo": 0,
        "kind": "DWORD",
    },
    "consumer_features": {
        "name": "Consumer Features",
        "description": "Blocks optional consumer suggestions and promoted experiences.",
        "benefit": "Reduces automatic promotion and suggestions.",
        "risk": "Low",
        "path": r"HKLM:\SOFTWARE\Policies\Microsoft\Windows\CloudContent",
        "property": "DisableWindowsConsumerFeatures",
        "value": 1,
        "undo": 0,
        "kind": "DWORD",
    },
    "widgets": {
        "name": "Widgets",
        "description": "Disables the Windows widgets experience.",
        "benefit": "Reduces taskbar widgets and background activity.",
        "risk": "Low",
        "path": r"HKLM:\SOFTWARE\Policies\Microsoft\Dsh",
        "property": "AllowNewsAndInterests",
        "value": 0,
        "undo": 1,
        "kind": "DWORD",
    },
    "telemetry": {
        "name": "Diagnostic Telemetry",
        "description": "Limits policy-controlled optional diagnostic telemetry.",
        "benefit": "Reduces optional telemetry collection.",
        "risk": "Low",
        "path": r"HKLM:\SOFTWARE\Policies\Microsoft\Windows\DataCollection",
        "property": "AllowTelemetry",
        "value": 1,
        "undo": 3,
        "kind": "DWORD",
    },
    "restore_point": {
        "name": "Restore Point Creation",
        "description": "Verifies whether System Restore is enabled and can request a restore point.",
        "benefit": "Improves recovery options before changes.",
        "risk": "Low",
        "path": r"",
        "property": "",
        "value": 1,
        "undo": 0,
        "kind": "DWORD",
    },
}


ADVANCED_TWEAK_CATALOG = {
    "background_apps": {
        "name": "Background Apps",
        "description": "Blocks policy-managed background app activity.",
        "benefit": "May reduce background resource use.",
        "risk": "Medium",
        "path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications",
        "property": "GlobalUserDisabled",
        "value": 1,
        "undo": 0,
        "kind": "DWORD",
    },
    "ipv6": {
        "name": "IPv6",
        "description": "Sets an informational IPv6 policy status; binding changes require adapter administration.",
        "benefit": "Allows review before network configuration changes.",
        "risk": "Medium",
        "path": r"HKLM:\SYSTEM\CurrentControlSet\Services\Tcpip6\Parameters",
        "property": "DisabledComponents",
        "value": 32,
        "undo": 0,
        "kind": "DWORD",
    },
    "right_click_menu": {
        "name": "Classic Right-Click Context Menu",
        "description": "Restores the Windows 10-style context menu.",
        "benefit": "Returns the previous right-click menu layout.",
        "risk": "Low",
        "path": r"HKCU:\Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-3bf66b4e3c3}",
        "property": "Inactive",
        "value": 0,
        "undo": 0,
        "kind": "STRING",
    },
    "storage_sense": {
        "name": "Storage Sense",
        "description": "Enables Storage Sense using Windows-supported settings.",
        "benefit": "Can remove temporary files automatically.",
        "risk": "Medium",
        "path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\StorageSense\Parameters\StoragePolicy",
        "property": "01",
        "value": 1,
        "undo": 0,
        "kind": "DWORD",
    },
    "teredo": {
        "name": "Teredo",
        "description": "Configures policy fallback only; the network provider decides actual connectivity.",
        "benefit": "Provides explicit policy review.",
        "risk": "Medium",
        "path": r"HKLM:\SOFTWARE\Policies\Microsoft\Windows\TCPIP\v6Transition",
        "property": "Teredo_State",
        "value": 0,
        "undo": 1,
        "kind": "DWORD",
    },
    "visual_effects": {
        "name": "Visual Effects",
        "description": "Uses Windows' visual-effects setting for appearance or performance.",
        "benefit": "Reduces optional visual effects where supported.",
        "risk": "Low",
        "path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects",
        "property": "VisualFXSetting",
        "value": 2,
        "undo": 1,
        "kind": "DWORD",
    },
    "windows_search": {
        "name": "Windows Search Indexing",
        "description": "Stops Windows Search until the service is started again.",
        "benefit": "May reduce background indexing.",
        "risk": "Medium",
        "path": r"",
        "property": "",
        "value": 0,
        "undo": 1,
        "kind": "DWORD",
    },
}


PREFERENCE_TWEAK_CATALOG = {
    "dark_theme": {
        "name": "Dark Theme for Windows",
        "description": "Uses the system dark theme preference.",
        "benefit": "Consistent dark Windows appearance.",
        "risk": "Low",
        "path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        "property": "AppsUseLightTheme",
        "value": 0,
        "undo": 1,
        "kind": "DWORD",
    },
    "file_extensions": {
        "name": "File Explorer File Extensions",
        "description": "Shows known file extensions in File Explorer.",
        "benefit": "Makes file types easier to verify.",
        "risk": "Low",
        "path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
        "property": "HideFileExt",
        "value": 0,
        "undo": 1,
        "kind": "DWORD",
    },
    "hidden_files": {
        "name": "File Explorer Hidden Files",
        "description": "Shows hidden files in File Explorer.",
        "benefit": "Improves visibility of hidden files.",
        "risk": "Medium",
        "path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
        "property": "Hidden",
        "value": 1,
        "undo": 2,
        "kind": "DWORD",
    },
    "game_mode": {
        "name": "Game Mode",
        "description": "Enables the supported Windows Game Mode preference.",
        "benefit": "Uses Windows game scheduling behavior.",
        "risk": "Low",
        "path": r"HKCU:\Software\Microsoft\GameBar",
        "property": "AutoGameModeEnabled",
        "value": 1,
        "undo": 0,
        "kind": "DWORD",
    },
    "numlock": {
        "name": "Num Lock on Startup",
        "description": "Requests Num Lock as enabled after sign-in.",
        "benefit": "Restores Num Lock preference.",
        "risk": "Low",
        "path": r"HKCU:\Control Panel\Keyboard",
        "property": "InitialKeyboardIndicators",
        "value": 2,
        "undo": 0,
        "kind": "STRING",
    },
    "mouse_acceleration": {
        "name": "Mouse Acceleration",
        "description": "Controls the Enhance Pointer Precision setting through Windows preferences.",
        "benefit": "Provides direct pointer-control preferences.",
        "risk": "Low",
        "path": r"HKCU:\Control Panel\Mouse",
        "property": "MouseSpeed",
        "value": 0,
        "undo": 1,
        "kind": "STRING",
    },
    "taskbar_center": {
        "name": "Taskbar Centered Icons",
        "description": "Centers taskbar icons on supported Windows 11 builds.",
        "benefit": "Changes taskbar icon alignment.",
        "risk": "Low",
        "path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
        "property": "TaskbarAl",
        "value": 1,
        "undo": 0,
        "kind": "DWORD",
    },
    "sticky_keys": {
        "name": "Sticky Keys",
        "description": "Turns off the Sticky Keys shortcut.",
        "benefit": "Prevents accidental Sticky Keys activation.",
        "risk": "Low",
        "path": r"HKCU:\Control Panel\Accessibility\StickyKeys",
        "property": "Flags",
        "value": 506,
        "undo": 510,
        "kind": "STRING",
    },
    "window_snapping": {
        "name": "Window Snapping",
        "description": "Enables Windows window snapping.",
        "benefit": "Improves window arrangement.",
        "risk": "Low",
        "path": r"HKCU:\Control Panel\Desktop",
        "property": "IsTabletMode",
        "value": 0,
        "undo": 0,
        "kind": "DWORD",
    },
}


PROFILE_CATALOG = {
    "Standard": {
        "activity_history", "delivery_optimization", "consumer_features",
        "telemetry", "game_mode",
    },
    "Minimal": {
        "delivery_optimization", "consumer_features", "telemetry",
    },
    "Advanced": {
        "activity_history", "delivery_optimization", "consumer_features",
        "telemetry", "background_apps", "visual_effects", "game_mode",
        "windows_search",
    },
    "Clear": set(),
}


def _tweak_state_path() -> Path:
    return config.DATA_DIR / "windows_manager_tweaks.json"


def get_tweak_status() -> dict[str, dict[str, Any]]:
    result = {}
    for key, tweak in TWEAK_CATALOG.items():
        script = (
            "$p=Get-ItemProperty -Path '" + tweak["path"] + "' "
            "-Name '" + tweak["property"] + "' -ErrorAction SilentlyContinue;"
            " if($p){$p.'" + tweak["property"] + "'} else {''}"
        )
        try:
            value = _run_powershell(script, 30).strip()
        except (OSError, RuntimeError):
            value = "Unavailable"
        result[key] = {**tweak, "current": value or "Not configured", "key": key}
    return result


def apply_tweak(key: str) -> dict[str, Any]:
    if key not in TWEAK_CATALOG:
        raise ValueError("Unknown Windows tweak.")
    tweak = TWEAK_CATALOG[key]
    state = {}
    state_path = _tweak_state_path()
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
    state.setdefault(key, {"previous": get_tweak_status()[key]["current"]})
    script = (
        "New-Item -Path '" + tweak["path"] + "' -Force -ErrorAction Stop | Out-Null;"
        "New-ItemProperty -Path '" + tweak["path"] + "' -Name '" + tweak["property"] +
        "' -PropertyType " + tweak["kind"] + " -Value " + str(tweak["value"]) +
        " -Force -ErrorAction Stop | Out-Null"
    )
    _run_powershell(script, 60)
    config.ensure_data_directories()
    temporary = state_path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(state_path)
    return {"key": key, "status": "Applied"}


def undo_tweak(key: str) -> dict[str, Any]:
    if key not in TWEAK_CATALOG:
        raise ValueError("Unknown Windows tweak.")
    tweak = TWEAK_CATALOG[key]
    script = (
        "New-Item -Path '" + tweak["path"] + "' -Force -ErrorAction Stop | Out-Null;"
        "New-ItemProperty -Path '" + tweak["path"] + "' -Name '" + tweak["property"] +
        "' -PropertyType " + tweak["kind"] + " -Value " + str(tweak["undo"]) +
        " -Force -ErrorAction Stop | Out-Null"
    )
    _run_powershell(script, 60)
    state_path = _tweak_state_path()
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state.pop(key, None)
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"key": key, "status": "Restored"}


ALL_TWEAK_CATALOGS = {
    "essential": ESSENTIAL_TWEAK_CATALOG,
    "advanced": ADVANCED_TWEAK_CATALOG,
    "preferences": PREFERENCE_TWEAK_CATALOG,
}


def get_catalog_status(category: str) -> dict[str, dict[str, Any]]:
    if category not in ALL_TWEAK_CATALOGS:
        raise ValueError("Unknown tweak category.")
    result = {}
    for key, tweak in ALL_TWEAK_CATALOGS[category].items():
        if not tweak.get("path"):
            current = "Use Windows action"
        else:
            script = (
                "$p=Get-ItemProperty -Path '" + tweak["path"] + "' "
                "-Name '" + tweak["property"] + "' -ErrorAction SilentlyContinue;"
                " if($p){$p.'" + tweak["property"] + "'} else {''}"
            )
            try:
                value = _run_powershell(script, 30).strip()
            except (OSError, RuntimeError):
                value = "Unavailable"
            current = value or "Not configured"
        result[key] = {**tweak, "current": current, "key": key}
    return result


def apply_catalog_tweak(category: str, key: str) -> dict[str, Any]:
    if category not in ALL_TWEAK_CATALOGS or key not in ALL_TWEAK_CATALOGS[category]:
        raise ValueError("Unknown Windows tweak.")
    tweak = ALL_TWEAK_CATALOGS[category][key]
    if key == "restore_point":
        return {"key": key, "status": create_restore_point("GHANDOUR Essential tweak restore point")}
    if key == "windows_search":
        _run_powershell("Stop-Service WSearch -Force -ErrorAction Stop")
        return {"key": key, "status": "Applied"}
    if key == "right_click_menu":
        _run_powershell(
            "New-Item -Path '" + tweak["path"] + "' -Force -ErrorAction Stop | Out-Null"
        )
        return {"key": key, "status": "Applied"}
    if not tweak.get("path"):
        raise ValueError("This tweak does not provide a safe direct operation.")
    script = (
        "New-Item -Path '" + tweak["path"] + "' -Force -ErrorAction Stop | Out-Null;"
        "New-ItemProperty -Path '" + tweak["path"] + "' -Name '" + tweak["property"] +
        "' -PropertyType " + tweak["kind"] + " -Value " + str(tweak["value"]) +
        " -Force -ErrorAction Stop | Out-Null"
    )
    _run_powershell(script, 60)
    return {"key": key, "status": "Applied"}


def undo_catalog_tweak(category: str, key: str) -> dict[str, Any]:
    if category not in ALL_TWEAK_CATALOGS or key not in ALL_TWEAK_CATALOGS[category]:
        raise ValueError("Unknown Windows tweak.")
    tweak = ALL_TWEAK_CATALOGS[category][key]
    if key == "restore_point":
        return {"key": key, "status": "Restore-point creation is not reversible"}
    if key == "windows_search":
        _run_powershell("Start-Service WSearch -ErrorAction Stop")
        return {"key": key, "status": "Restored"}
    if key == "right_click_menu":
        _run_powershell(
            "Remove-Item -Path '" + tweak["path"] + "' -Recurse -Force -ErrorAction SilentlyContinue"
        )
        return {"key": key, "status": "Restored"}
    if not tweak.get("path"):
        raise ValueError("This tweak does not provide a reversible direct operation.")
    script = (
        "New-Item -Path '" + tweak["path"] + "' -Force -ErrorAction Stop | Out-Null;"
        "New-ItemProperty -Path '" + tweak["path"] + "' -Name '" + tweak["property"] +
        "' -PropertyType " + tweak["kind"] + " -Value " + str(tweak["undo"]) +
        " -Force -ErrorAction Stop | Out-Null"
    )
    _run_powershell(script, 60)
    return {"key": key, "status": "Restored"}


def get_profile_keys(profile: str) -> set[str]:
    if profile not in PROFILE_CATALOG:
        raise ValueError("Unknown Windows tweak profile.")
    return set(PROFILE_CATALOG[profile])


DNS_PROVIDERS = {
    "Default": None,
    "Cloudflare": ("1.1.1.1", "1.0.0.1"),
    "Google": ("8.8.8.8", "8.8.4.4"),
    "Quad9": ("9.9.9.9", "149.112.112.112"),
}


def get_dns_status() -> dict[str, Any]:
    script = r"""
$active=$null
$physical=@(Get-NetAdapter | Where-Object {
 $_.Status -eq 'Up' -and $_.Virtual -eq $false -and $_.Name -notmatch '^(vEthernet|Loopback|Bluetooth)'
})
$gateway=@(Get-NetIPConfiguration | Where-Object {
 $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up'
} | Sort-Object InterfaceMetric)
if($gateway.Count -gt 0){
$active=$gateway[0].NetAdapter
}
elseif($physical.Count -gt 0){
$active=$physical | Sort-Object InterfaceMetric | Select-Object -First 1
}
$result=[ordered]@{adapter=''; interfaceAlias=''; interfaceIndex=$null; dns=@()}
if($active){
$dns=@()
foreach($item in @(Get-DnsClientServerAddress -InterfaceIndex $active.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue)){
$dns=@($item.ServerAddresses)
}
$result=[ordered]@{adapter=$active.Name; interfaceAlias=$active.InterfaceAlias; interfaceIndex=$active.ifIndex; dns=$dns}
}
$result|ConvertTo-Json -Depth 4 -Compress
"""
    try:
        data = json.loads(_run_powershell(script, 60))
    except (RuntimeError, json.JSONDecodeError):
        return {"adapter": "", "interfaceIndex": None, "dns": [], "error": "No active adapter could be detected"}
    return data if isinstance(data, dict) else {}


def apply_dns(provider: str) -> dict[str, Any]:
    if provider not in DNS_PROVIDERS:
        raise ValueError("Unknown DNS provider.")
    status = get_dns_status()
    interface_index = status.get("interfaceIndex")
    if not interface_index:
        raise RuntimeError("No active network adapter with a usable interface index was found.")
    if provider == "Default":
        _run_powershell(
            f"Set-DnsClientServerAddress -InterfaceIndex {int(interface_index)} -ResetServerAddresses -ErrorAction Stop"
        )
    else:
        primary, secondary = DNS_PROVIDERS[provider]
        _run_powershell(
            f"Set-DnsClientServerAddress -InterfaceIndex {int(interface_index)} "
            f"-ServerAddresses @('{primary}','{secondary}') -ErrorAction Stop"
        )
    verified = get_dns_status()
    if provider == "Default":
        return {"provider": provider, "status": "Applied", "dns": verified.get("dns", [])}
    expected = set(DNS_PROVIDERS[provider])
    actual = set(str(item) for item in verified.get("dns", []))
    if not expected.intersection(actual):
        raise RuntimeError("Windows did not report the requested DNS servers after application.")
    return {"provider": provider, "status": "Verified", "dns": verified.get("dns", [])}


def enable_ultimate_performance() -> dict[str, Any]:
    import system_manager

    hardware = analyze_system()
    is_laptop = bool(hardware.get("hasBattery"))
    plan = system_manager.ensure_ultimate_power_plan(is_laptop)
    activated = system_manager.activate_power_plan(plan.guid, is_laptop)
    return {"status": "Verified", "plan": activated.name, "guid": activated.guid}


def disable_ultimate_performance() -> dict[str, Any]:
    import system_manager

    plans = system_manager.get_power_plans()
    active = next((plan for plan in plans if plan.active), None)
    if active and active.name.casefold() == "ultimate performance":
        if system_manager.has_saved_original_power_plan():
            restored = system_manager.restore_original_power_plan()
            return {"status": "Verified", "plan": restored.name, "guid": restored.guid}
    balanced = next(
        (
            plan
            for plan in plans
            if plan.guid == system_manager.BALANCED_GUID
            or "balanced" in plan.name.casefold()
        ),
        None,
    )
    if not balanced:
        hardware = analyze_system()
        balanced = system_manager.ensure_balanced_power_plan()
    activated = system_manager.activate_power_plan(
        balanced.guid,
        bool(hardware.get("hasBattery")) if "hardware" in locals() else False,
    )
    return {"status": "Verified", "plan": activated.name, "guid": activated.guid}


def create_restore_point(description: str = "GHANDOUR AUTO LOGIN system change") -> str:
    script = (
        "Enable-ComputerRestore -Drive \"$env:SystemDrive\\\" -ErrorAction SilentlyContinue;"
        "Checkpoint-Computer -Description '" + description.replace("'", "''") +
        "' -RestorePointType 'MODIFY_SETTINGS' -ErrorAction Stop;"
        "Write-Output 'Restore point requested'"
    )
    return _run_powershell(script, 180)


def analyze_system() -> dict[str, Any]:
    try:
        import psutil
        ram = psutil.virtual_memory()
        disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:\\"))
        processes = len(psutil.pids())
        memory = {"total_gb": round(ram.total / (1024 ** 3), 1), "available_gb": round(ram.available / (1024 ** 3), 1)}
        storage = {"total_gb": round(disk.total / (1024 ** 3), 1), "free_gb": round(disk.free / (1024 ** 3), 1)}
        cpu_usage = psutil.cpu_percent(interval=0.5)
    except (ImportError, OSError, RuntimeError):
        memory = {}
        storage = {}
        processes = 0
        cpu_usage = None
    script = r"""
$cpu=Get-CimInstance Win32_Processor | Select-Object -First 1 Name, Manufacturer, NumberOfCores, NumberOfLogicalProcessors
$gpu=@(Get-CimInstance Win32_VideoController | Select-Object Name, AdapterCompatibility, DriverVersion)
$os=Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version, BuildNumber, OSArchitecture
$battery=Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue
[ordered]@{cpu=$cpu; gpu=$gpu; os=$os; hasBattery=$([bool]$battery)} | ConvertTo-Json -Depth 5 -Compress
"""
    try:
        hardware = json.loads(_run_powershell(script, 60))
    except (OSError, RuntimeError, json.JSONDecodeError):
        hardware = {}
    return {
        **hardware,
        "ram": memory,
        "storage": storage,
        "running_processes": processes,
        "cpu_usage": cpu_usage,
    }


def run_windows_repair(operation: str) -> dict[str, Any]:
    if operation == "SFC":
        command = ["sfc.exe", "/SCANNOW"]
    elif operation == "DISM":
        command = ["dism.exe", "/Online", "/Cleanup-Image", "/RestoreHealth"]
    elif operation == "DNS":
        _run_powershell("Clear-DnsClientCache -ErrorAction Stop")
        return {"operation": operation, "status": "Completed"}
    elif operation == "Network":
        raise PermissionError("Network reset requires an explicit Windows restart confirmation.")
    elif operation == "Windows Update":
        _run_powershell("Start-Service wuauserv -ErrorAction SilentlyContinue")
        _run_powershell("$null = (New-Object -ComObject Microsoft.Update.AutoUpdate).DetectNow()")
        return {"operation": operation, "status": "Update scan started"}
    else:
        raise ValueError("Unknown repair operation.")
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800, check=False)
    return {"operation": operation, "status": "Succeeded" if result.returncode == 0 else "Failed", "exit_code": result.returncode, "output": (result.stdout + "\n" + result.stderr).strip()[-12000:]}
