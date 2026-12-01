$ErrorActionPreference = "Continue"
$logFile = Join-Path $env:ProgramData "GHANDOUR_AUTO_LOGIN\usb-watchdog.log"
$launchedLog = @()
try {
    "Watchdog started $(Get-Date -Format o)" | Out-File $logFile -Append
} catch {}
$launchedFolders = [System.Collections.Generic.HashSet[string]]::new(
    [System.StringComparer]::OrdinalIgnoreCase
)
while ($true) {
    Start-Sleep -Seconds 2
    foreach ($launchedFolder in @($launchedFolders)) {
        if (-not (Test-Path $launchedFolder -PathType Container)) {
            $launchedFolders.Remove($launchedFolder) | Out-Null
            try {
                "Closing GHANDOUR on USB disconnect: $launchedFolder" |
                    Out-File $logFile -Append
                $escapedFolder = [Regex]::Escape($launchedFolder)
                $pythonProcesses = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
                    Where-Object { $_.CommandLine -match $escapedFolder }
                foreach ($pythonProcess in $pythonProcesses) {
                    Stop-Process -Id $pythonProcess.ProcessId -Force -ErrorAction SilentlyContinue
                }
                $batchProcesses = Get-CimInstance Win32_Process -Filter "Name='cmd.exe'" |
                    Where-Object {
                        $_.CommandLine -match [Regex]::Escape($launchedFolder) -or
                        $_.CommandLine -match 'START\.bat'
                    }
                foreach ($batchProcess in $batchProcesses) {
                    Stop-Process -Id $batchProcess.ProcessId -Force -ErrorAction SilentlyContinue
                }
            } catch {}
            try {
                "Removed disconnected folder $launchedFolder" | Out-File $logFile -Append
            } catch {}
        }
    }
    $drives = Get-CimInstance -ClassName Win32_LogicalDisk -Filter "DriveType=2"
    foreach ($drive in $drives) {
        if (-not $drive.DeviceID) {
            continue
        }
        $folder = Join-Path $drive.DeviceID "GHANDOUR_AUTO_LOGIN"
        $batch = Join-Path $folder "START.bat"
        try {
            "Checking $($drive.DeviceID): folder=$((Test-Path $folder)) start=$((Test-Path $batch))" |
                Out-File $logFile -Append
        } catch {}
        if ((Test-Path $folder -PathType Container) -and
            (Test-Path $batch -PathType Leaf) -and
            (-not $launchedFolders.Contains($folder))) {
            $launchedFolders.Add($folder) | Out-Null
            try {
                "Launching $batch" | Out-File $logFile -Append
                $existingProcesses = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
                    Where-Object { $_.CommandLine -match [Regex]::Escape($folder) }
                if (-not $existingProcesses) {
                    $launchedProcess = Start-Process `
                        -FilePath $batch `
                        -WorkingDirectory $folder `
                        -PassThru
                }
                "Launch command returned $(Get-Date -Format o)" | Out-File $logFile -Append
            } catch {
                "Launch error: $($_.Exception.Message)" | Out-File $logFile -Append
            }
        }
    }
    Start-Sleep -Seconds 2
}
