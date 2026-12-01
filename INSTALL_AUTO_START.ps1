param(
    [switch]$Uninstall
)

$taskName = "GHANDOUR_AUTO_LOGIN_USB_AUTO_START"
$programFolder = Join-Path $env:ProgramData "GHANDOUR_AUTO_LOGIN"
$watchdogScript = Join-Path $programFolder "USB_WATCHDOG.ps1"

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $argumentList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    if ($Uninstall) {
        $argumentList += " -Uninstall"
    }
    Start-Process -FilePath "powershell.exe" -Verb RunAs -ArgumentList $argumentList
    exit
}

$legacyNamespace = "root\subscription"
Get-CimInstance -Namespace $legacyNamespace -ClassName __FilterToConsumerBinding -ErrorAction SilentlyContinue |
    Where-Object { $_.Filter -match "GHANDOUR_AUTO_LOGIN_USB_Filter" -or
                   $_.Consumer -match "GHANDOUR_AUTO_LOGIN_USB_Consumer" } |
    Remove-CimInstance -ErrorAction SilentlyContinue
Get-CimInstance -Namespace $legacyNamespace -ClassName CommandLineEventConsumer `
    -Filter "Name='GHANDOUR_AUTO_LOGIN_USB_Consumer'" -ErrorAction SilentlyContinue |
    Remove-CimInstance -ErrorAction SilentlyContinue
Get-CimInstance -Namespace $legacyNamespace -ClassName __EventFilter `
    -Filter "Name='GHANDOUR_AUTO_LOGIN_USB_Filter'" -ErrorAction SilentlyContinue |
    Remove-CimInstance -ErrorAction SilentlyContinue

if ($Uninstall) {
    Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue |
        Unregister-ScheduledTask -Confirm:$false
    Get-ScheduledTask -TaskName "GHANDOUR_AUTO_LOGIN_USB_INSERT" -ErrorAction SilentlyContinue |
        Unregister-ScheduledTask -Confirm:$false
    if (Test-Path $programFolder) {
        Remove-Item -LiteralPath $programFolder -Recurse -Force
    }
    Write-Host "GHANDOUR AUTO LOGIN USB auto-start was removed."
    Read-Host "Press Enter to close"
    exit
}

$sourceWatchdog = Join-Path $PSScriptRoot "USB_WATCHDOG.ps1"
if (-not (Test-Path $sourceWatchdog)) {
    throw "USB_WATCHDOG.ps1 is missing beside INSTALL_AUTO_START.bat."
}
New-Item -ItemType Directory -Path $programFolder -Force | Out-Null
Copy-Item -LiteralPath $sourceWatchdog -Destination $watchdogScript -Force

Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue |
    Unregister-ScheduledTask -Confirm:$false

$action = New-ScheduledTaskAction `
    -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$watchdogScript`""
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1)
$principalTask = New-ScheduledTaskPrincipal `
    -UserId $identity.Name `
    -LogonType Interactive `
    -RunLevel Highest

Register-ScheduledTask `
    -TaskName $taskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principalTask `
    -Force | Out-Null

Start-ScheduledTask -TaskName $taskName
Write-Host "GHANDOUR AUTO LOGIN USB auto-start is installed."
Read-Host "Press Enter to close"
