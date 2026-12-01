import base64
import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import config


BALANCED_GUID = "381b4222-f694-41f0-9685-ff5bb260df2e"
HIGH_PERFORMANCE_GUID = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
ULTIMATE_PERFORMANCE_GUID = "e9a42b02-d5df-448d-aa00-03f14749eb61"

OFFICIAL_DRIVER_SOURCES = {
    "NVIDIA": "https://www.nvidia.com/en-us/drivers/",
    "AMD": "https://www.amd.com/en/support/download/drivers.html",
    "Intel": "https://www.intel.com/content/www/us/en/download-center/home.html",
    "ASUS": "https://www.asus.com/support/download-center/",
    "MSI": "https://www.msi.com/support",
    "GIGABYTE": "https://www.gigabyte.com/Support",
    "ASRock": "https://www.asrock.com/support/",
    "Dell": "https://www.dell.com/support/home/en-us?app=drivers",
    "Lenovo": "https://pcsupport.lenovo.com/us/en/",
    "HP": "https://support.hp.com/us-en/drivers",
}

ESSENTIAL_COMPONENT_CATALOG = {
    "vc14x64": {
        "name": "Visual C++ 2015-2022 x64",
        "source_url": "https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170",
        "download_url": "https://aka.ms/vc14/vc_redist.x64.exe",
        "filename": "vc_redist.x64.exe",
        "version": "Latest supported v14",
        "publisher": "Microsoft Corporation",
    },
    "vc14x86": {
        "name": "Visual C++ 2015-2022 x86",
        "source_url": "https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170",
        "download_url": "https://aka.ms/vc14/vc_redist.x86.exe",
        "filename": "vc_redist.x86.exe",
        "version": "Latest supported v14",
        "publisher": "Microsoft Corporation",
    },
    "directx": {
        "name": "DirectX End-User Runtime",
        "source_url": "https://www.microsoft.com/en-us/download/details.aspx?id=35",
        "download_url": "https://download.microsoft.com/download/1/7/1/1718ccc4-6315-4d8e-9543-8e28a4e18c4c/dxwebsetup.exe",
        "filename": "dxwebsetup.exe",
        "version": "9.29.1974.1",
        "publisher": "Microsoft Corporation",
    },
}

_OFFICIAL_DOWNLOAD_HOSTS = {
    "aka.ms",
    "download.microsoft.com",
    "download.visualstudio.microsoft.com",
    "go.microsoft.com",
}

_SCAN_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
function Get-VCVersion($path) {
    $item = Get-ItemProperty -LiteralPath $path -ErrorAction SilentlyContinue
    if ($item -and $item.Installed -eq 1) { return [string]$item.Version }
    return ''
}
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1 Manufacturer, Name
$gpus = @(Get-CimInstance Win32_VideoController | Select-Object Name, AdapterCompatibility, DriverVersion, DriverDate)
$board = Get-CimInstance Win32_BaseBoard | Select-Object -First 1 Manufacturer, Product
$bios = Get-CimInstance Win32_BIOS | Select-Object -First 1 Manufacturer, SMBIOSBIOSVersion, ReleaseDate
$os = Get-CimInstance Win32_OperatingSystem | Select-Object -First 1 Caption, Version, BuildNumber, OSArchitecture
$drivers = @(Get-CimInstance Win32_PnPSignedDriver | Select-Object DeviceName, Manufacturer, DriverProviderName, DriverVersion, DriverDate, DeviceClass, IsSigned)
$problems = @(Get-CimInstance Win32_PnPEntity | Where-Object { $_.ConfigManagerErrorCode -in 22, 28, 31, 43 } | Select-Object Name, PNPDeviceID, ConfigManagerErrorCode)
$legacy = @(Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*' -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -match 'Microsoft Visual C\+\+ (2010|2012|2013) Redistributable' } | Select-Object DisplayName, DisplayVersion)
$xna = @(Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*' -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -match 'XNA Framework' } | Select-Object -First 1 -ExpandProperty DisplayVersion)
$webView = @(Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients\*', 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\*' -ErrorAction SilentlyContinue | Where-Object { $_.name -match 'WebView2 Runtime' } | Select-Object -First 1 -ExpandProperty pv)
$netFramework = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full' -ErrorAction SilentlyContinue).Release
$vc14x86Path = 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x86'
if ($os.OSArchitecture -eq '64-bit') { $vc14x86Path = 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x86' }
$dotnet = @()
if (Get-Command dotnet.exe -ErrorAction SilentlyContinue) { $dotnet = @(& dotnet.exe --list-runtimes 2>$null) }
$dxNames = @('d3dx9_43.dll', 'xinput1_3.dll', 'XAudio2_7.dll')
$dxSystem32 = @($dxNames | Where-Object { Test-Path -LiteralPath (Join-Path "$env:WINDIR\System32" $_) }).Count -eq $dxNames.Count
$dxSysWow64 = @($dxNames | Where-Object { Test-Path -LiteralPath (Join-Path "$env:WINDIR\SysWOW64" $_) }).Count -eq $dxNames.Count
$dxLegacy = $dxSystem32 -and (($os.OSArchitecture -ne '64-bit') -or $dxSysWow64)
$battery = [bool](Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue)
$chassis = @(Get-CimInstance Win32_SystemEnclosure -ErrorAction SilentlyContinue | ForEach-Object { $_.ChassisTypes } | Where-Object { $_ -in 8, 9, 10, 14, 30, 31, 32 })
$result = [ordered]@{
    cpu = $cpu
    gpus = $gpus
    motherboard = $board
    bios = $bios
    windows = $os
    architecture = $os.OSArchitecture
    drivers = $drivers
    problemDevices = $problems
    hasBattery = $battery
    isLaptop = ($battery -or ($chassis.Count -gt 0))
    components = [ordered]@{
        vc14x64 = Get-VCVersion 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64'
        vc14x86 = Get-VCVersion $vc14x86Path
        legacyVC = $legacy
        xnaVersion = ($xna | Select-Object -First 1)
        webViewVersion = ($webView | Select-Object -First 1)
        netFrameworkRelease = $netFramework
        dotnetRuntimes = $dotnet
        directXLegacyPresent = $dxLegacy
    }
}
$result | ConvertTo-Json -Depth 6 -Compress
"""

_GUID_PATTERN = re.compile(
    r"(?P<guid>[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
)
_PLAN_LINE_PATTERN = re.compile(
    r"(?P<guid>[0-9a-fA-F-]{36})\s+\((?P<name>.*?)\)\s*(?P<active>\*)?$"
)


@dataclass(frozen=True)
class PowerPlan:
    guid: str
    name: str
    active: bool


def _run_powershell(script: str, timeout: int = 45) -> str:
    if os.name != "nt":
        raise OSError("Windows PowerShell is required for hardware detection.")
    utf8_output = (
        "[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)\n"
    )
    encoded = base64.b64encode((utf8_output + script).encode("utf-16le")).decode(
        "ascii"
    )
    try:
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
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
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("The Windows PowerShell operation timed out.") from error
    if result.returncode:
        message = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(message or "PowerShell hardware scan failed.")
    return result.stdout.strip()


def scan_hardware() -> dict[str, Any]:
    output = _run_powershell(_SCAN_SCRIPT)
    if not output:
        raise RuntimeError("The Windows hardware scan returned no data.")
    data = json.loads(output)
    if not isinstance(data, dict):
        raise ValueError("The Windows hardware scan returned an invalid result.")
    return data


def motherboard_support_vendor(manufacturer: str) -> Optional[str]:
    name = manufacturer.casefold()
    if "asus" in name:
        return "ASUS"
    if "micro-star" in name or "msi" in name:
        return "MSI"
    if "gigabyte" in name:
        return "GIGABYTE"
    if "asrock" in name:
        return "ASRock"
    if "dell" in name:
        return "Dell"
    if "lenovo" in name:
        return "Lenovo"
    if "hewlett" in name or name.strip().startswith("hp"):
        return "HP"
    return None


def parse_power_plans(output: str) -> tuple[PowerPlan, ...]:
    plans = []
    for line in output.splitlines():
        match = _PLAN_LINE_PATTERN.search(line.strip())
        if match:
            plans.append(
                PowerPlan(
                    guid=match.group("guid").lower(),
                    name=match.group("name").strip(),
                    active=bool(match.group("active")),
                )
            )
    return tuple(plans)


def _run_powercfg(*arguments: str) -> str:
    if os.name != "nt":
        raise OSError("Windows power management is only available on Windows.")
    try:
        result = subprocess.run(
            ["powercfg.exe", *arguments],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("The Windows powercfg operation timed out.") from error
    if result.returncode:
        message = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(message or "powercfg could not complete the request.")
    return result.stdout.strip()


def get_power_plans() -> tuple[PowerPlan, ...]:
    return parse_power_plans(_run_powercfg("/list"))


def _state_path() -> Path:
    return config.DATA_DIR / "system_manager_power_state.json"


def _read_power_state() -> dict[str, Any]:
    path = _state_path()
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Saved power-plan recovery data is invalid.")
    return value


def _write_power_state(value: dict[str, Any]) -> None:
    config.ensure_data_directories()
    path = _state_path()
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def has_saved_original_power_plan() -> bool:
    return bool(_read_power_state().get("original_guid"))


def _ensure_standard_power_plan(
    guid: str,
    name: str,
    is_laptop: bool,
) -> PowerPlan:
    plans = get_power_plans()
    existing = next(
        (
            plan
            for plan in plans
            if plan.guid == guid or plan.name.casefold() == name.casefold()
        ),
        None,
    )
    if existing:
        return existing
    if is_laptop and name.casefold() != "balanced":
        raise ValueError(
            f"{name} is not created on battery-powered or laptop systems."
        )

    output = _run_powercfg("/duplicatescheme", guid)
    match = _GUID_PATTERN.search(output)
    if not match:
        raise RuntimeError(
            f"Windows did not return the new {name} plan identifier."
        )
    new_guid = match.group("guid").lower()
    _run_powercfg("/changename", new_guid, name)
    plans = get_power_plans()
    created = next((plan for plan in plans if plan.guid == new_guid), None)
    if not created:
        raise RuntimeError("The new power plan was not found after creation.")
    record_history("Standard power plan created", created.name)
    return created


def ensure_ultimate_power_plan(is_laptop: bool) -> PowerPlan:
    return _ensure_standard_power_plan(
        ULTIMATE_PERFORMANCE_GUID,
        "Ultimate Performance",
        is_laptop,
    )


def ensure_balanced_power_plan() -> PowerPlan:
    return _ensure_standard_power_plan(BALANCED_GUID, "Balanced", False)


def ensure_high_performance_power_plan(is_laptop: bool) -> PowerPlan:
    return _ensure_standard_power_plan(
        HIGH_PERFORMANCE_GUID,
        "High Performance",
        is_laptop,
    )


def activate_power_plan(guid: str, is_laptop: bool) -> PowerPlan:
    normalized_guid = guid.lower()
    plans = get_power_plans()
    selected = next((plan for plan in plans if plan.guid == normalized_guid), None)
    if not selected:
        raise ValueError("The selected power plan is not currently available.")
    normalized_name = selected.name.casefold()
    if normalized_guid not in (
        BALANCED_GUID,
        HIGH_PERFORMANCE_GUID,
        ULTIMATE_PERFORMANCE_GUID,
    ) and normalized_name not in (
        "balanced",
        "high performance",
        "ultimate performance",
    ):
        raise ValueError(
            "Only Windows Balanced, High Performance, and Ultimate Performance "
            "plans can be activated here; OEM/custom plans are left unchanged."
        )
    if is_laptop and normalized_name in ("high performance", "ultimate performance"):
        raise ValueError(
            "High Performance plans are disabled on battery-powered or laptop systems."
        )

    original = next((plan for plan in plans if plan.active), None)
    if not original:
        raise RuntimeError("Windows did not report an active power plan.")
    saved_state = _read_power_state()
    if not saved_state.get("original_guid"):
        _write_power_state(
            {
                "original_guid": original.guid,
                "original_name": original.name,
                "saved_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            }
        )

    _run_powercfg("/setactive", normalized_guid)
    updated = next(
        (plan for plan in get_power_plans() if plan.guid == normalized_guid),
        None,
    )
    if not updated or not updated.active:
        raise RuntimeError("Windows did not confirm the requested power plan.")
    record_history("Power plan activated", updated.name)
    return updated


def restore_original_power_plan() -> PowerPlan:
    saved_state = _read_power_state()
    original_guid = str(saved_state.get("original_guid", "")).lower()
    if not original_guid:
        raise ValueError("No original power plan has been saved.")
    plan = next(
        (plan for plan in get_power_plans() if plan.guid == original_guid),
        None,
    )
    if not plan:
        raise RuntimeError(
            "The saved original plan is no longer available; it was not changed."
        )
    _run_powercfg("/setactive", original_guid)
    restored = next(
        (item for item in get_power_plans() if item.guid == original_guid),
        None,
    )
    if not restored or not restored.active:
        raise RuntimeError("Windows did not confirm restoration of the original plan.")
    _state_path().unlink(missing_ok=True)
    record_history("Original power plan restored", restored.name)
    return restored


def record_history(action: str, details: str) -> None:
    config.ensure_data_directories()
    path = config.DATA_DIR / "system_manager_history.json"
    if path.exists():
        events = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(events, list):
            raise ValueError("System manager history is invalid.")
    else:
        events = []
    events.append(
        {
            "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
            "action": action,
            "details": details,
        }
    )
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(events[-500:], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def essential_component_rows(report: dict[str, Any]) -> list[dict[str, str]]:
    component_data = report.get("components") or {}
    if not isinstance(component_data, dict):
        component_data = {}

    installed_legacy = [
        item
        for item in component_data.get("legacyVC", [])
        if isinstance(item, dict)
    ]
    runtime_text = "\n".join(
        str(item) for item in component_data.get("dotnetRuntimes", [])
    )
    framework_release = component_data.get("netFrameworkRelease")
    xna_version = str(component_data.get("xnaVersion") or "")
    webview_version = str(component_data.get("webViewVersion") or "")

    definitions = (
        ("Visual C++ 2015-2022 x64", "vc14x64", component_data.get("vc14x64"), True),
        ("Visual C++ 2015-2022 x86", "vc14x86", component_data.get("vc14x86"), True),
        ("Visual C++ 2013", "vc2013", installed_legacy, False),
        ("Visual C++ 2012", "vc2012", installed_legacy, False),
        ("Visual C++ 2010", "vc2010", installed_legacy, False),
        ("DirectX legacy runtime", "directx", component_data.get("directXLegacyPresent"), False),
        (".NET Desktop Runtime", "dotnet", runtime_text, False),
        (".NET Framework", "netframework", framework_release, False),
        ("Microsoft Edge WebView2 Runtime", "webview2", webview_version, False),
        ("Microsoft XNA Framework", "xna", xna_version, False),
    )

    rows = []
    for name, key, value, baseline_required in definitions:
        if key in ("vc2013", "vc2012", "vc2010"):
            year = key[2:]
            version_entry = next(
                (
                    item
                    for item in installed_legacy
                    if re.search(
                        rf"Visual C\+\+ {year} Redistributable",
                        str(item.get("DisplayName", "")),
                        re.IGNORECASE,
                    )
                ),
                None,
            )
            installed = version_entry is not None
            version = (
                str(version_entry.get("DisplayVersion") or "")
                if version_entry
                else ""
            )
        elif key == "directx":
            installed = value is True
            version = "Legacy files present" if installed else ""
        elif key == "dotnet":
            desktop_runtimes = [
                line
                for line in runtime_text.splitlines()
                if "Microsoft.WindowsDesktop.App" in line
            ]
            installed = bool(desktop_runtimes)
            version = "; ".join(desktop_runtimes)
        elif key == "netframework":
            installed = bool(value)
            version = net_framework_version(value)
        elif key == "webview2":
            installed = bool(value)
            version = webview_version
        elif key == "xna":
            installed = bool(value)
            version = xna_version
        else:
            installed = bool(value)
            version = str(value or "")
        architecture = str(report.get("architecture", "")).casefold()
        if key == "vc14x64" and architecture not in ("64-bit", "x64"):
            status = "Not applicable"
            required = "Not required"
        else:
            status = "Installed" if installed else "Missing"
            required = "Required" if baseline_required and not installed else "Optional"
        rows.append(
            {
                "name": name,
                "key": key,
                "installed_version": version,
                "status": status,
                "required": required,
            }
        )
    return rows


def net_framework_version(release: Any) -> str:
    if not release:
        return ""
    try:
        release_number = int(release)
    except (TypeError, ValueError):
        return str(release)

    versions = (
        (533320, "4.8.1 or later"),
        (528040, "4.8"),
        (461808, "4.7.2"),
        (461308, "4.7.1"),
        (460798, "4.7"),
        (394802, "4.6.2"),
        (394254, "4.6.1"),
        (393295, "4.6"),
        (379893, "4.5.2"),
        (378675, "4.5.1"),
        (378389, "4.5"),
    )
    version = next(
        (name for threshold, name in versions if release_number >= threshold),
        "Earlier than 4.5",
    )
    return f"{version} (Release {release_number})"


def get_installation_history() -> list[dict[str, str]]:
    path = config.DATA_DIR / "system_manager_history.json"
    if not path.exists():
        return []
    events = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(events, list):
        raise ValueError("System manager history is invalid.")
    return [event for event in events if isinstance(event, dict)]


def verify_signed_installer(
    installer_path: str | os.PathLike[str],
    expected_publishers: tuple[str, ...] = ("Microsoft Corporation",),
) -> dict[str, str]:
    path = Path(installer_path).resolve()
    if path.suffix.casefold() not in (".exe", ".msi") or not path.is_file():
        raise ValueError("Choose an existing .exe or .msi installer file.")

    escaped_path = str(path).replace("'", "''")
    signature_script = (
        f"$signature = Get-AuthenticodeSignature -LiteralPath '{escaped_path}'\n"
        "[ordered]@{ status = [string]$signature.Status; "
        "subject = [string]$signature.SignerCertificate.Subject } | "
        "ConvertTo-Json -Compress"
    )
    signature_output = _run_powershell(signature_script)
    signature = json.loads(signature_output)
    status = str(signature.get("status", ""))
    subject = str(signature.get("subject", ""))
    if status != "Valid" or not subject:
        raise ValueError(f"Installer signature is not valid (status: {status or 'unknown'}).")
    if not any(
        publisher.casefold() in subject.casefold()
        for publisher in expected_publishers
    ):
        raise ValueError("Installer signer does not match the expected publisher.")

    digest = hashlib.sha256()
    with path.open("rb") as installer:
        for block in iter(lambda: installer.read(1024 * 1024), b""):
            digest.update(block)
    return {
        "path": str(path),
        "publisher": subject,
        "sha256": digest.hexdigest(),
    }


def download_official_component(
    component_key: str,
    progress_callback: Optional[Callable[[int], None]] = None,
) -> dict[str, str]:
    component = ESSENTIAL_COMPONENT_CATALOG.get(component_key)
    if not component:
        raise ValueError("This component does not have a supported direct download.")
    download_url = component["download_url"]
    if urlparse(download_url).scheme != "https" or (
        urlparse(download_url).hostname or ""
    ).casefold() not in _OFFICIAL_DOWNLOAD_HOSTS:
        raise ValueError("The configured download is not from an approved Microsoft host.")

    config.ensure_data_directories()
    download_dir = config.DATA_DIR / "system_manager_downloads"
    download_dir.mkdir(parents=True, exist_ok=True)
    destination = download_dir / component["filename"]
    temporary = download_dir / (
        f"{destination.stem}.download{destination.suffix}"
    )
    last_error: Optional[Exception] = None

    for attempt in range(3):
        temporary.unlink(missing_ok=True)
        try:
            request = Request(
                download_url,
                headers={"User-Agent": "GHANDOUR Driver and System Manager"},
            )
            with urlopen(request, timeout=45) as response:
                final_url = urlparse(response.geturl())
                if (
                    final_url.scheme != "https"
                    or (final_url.hostname or "").casefold()
                    not in _OFFICIAL_DOWNLOAD_HOSTS
                ):
                    raise ValueError(
                        "The download redirected away from an approved Microsoft host."
                    )
                content_length = int(response.headers.get("Content-Length", "0"))
                if content_length > 1024 * 1024 * 1024:
                    raise ValueError("The downloaded file exceeds the 1 GiB safety limit.")
                downloaded = 0
                with temporary.open("wb") as output:
                    while True:
                        chunk = response.read(256 * 1024)
                        if not chunk:
                            break
                        downloaded += len(chunk)
                        if downloaded > 1024 * 1024 * 1024:
                            raise ValueError(
                                "The download exceeded the 1 GiB safety limit."
                            )
                        output.write(chunk)
                        if content_length and progress_callback:
                            progress_callback(
                                min(100, int(downloaded * 100 / content_length))
                            )
                if not downloaded or (
                    content_length and downloaded != content_length
                ):
                    raise OSError("The downloaded file is incomplete.")

            verified = verify_signed_installer(
                temporary,
                expected_publishers=(component["publisher"],),
            )
            temporary.replace(destination)
            verified["path"] = str(destination)
            size = destination.stat().st_size
            result = {
                **verified,
                "size": str(size),
                "component": component_key,
                "version": component["version"],
            }
            record_history(
                "Official component downloaded and signature verified",
                f"{component['name']}; {size} bytes; SHA-256 {verified['sha256']}",
            )
            if progress_callback:
                progress_callback(100)
            return result
        except ValueError:
            temporary.unlink(missing_ok=True)
            raise
        except (OSError, URLError, TimeoutError, RuntimeError) as error:
            last_error = error
            temporary.unlink(missing_ok=True)
            if attempt == 2:
                break

    raise RuntimeError(
        f"Download failed after three attempts: {last_error or 'unknown error'}"
    ) from last_error
