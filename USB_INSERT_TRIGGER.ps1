$ErrorActionPreference = "Continue"

# Give Windows a few seconds to finish mounting and assigning the drive letter.
Start-Sleep -Seconds 4

$maxAttempts = 12
for ($attempt = 0; $attempt -lt $maxAttempts; $attempt++) {
    $drives = Get-CimInstance -ClassName Win32_LogicalDisk -Filter "DriveType=2"
    foreach ($drive in $drives) {
        if (-not $drive.DeviceID) {
            continue
        }
        $folder = Join-Path $drive.DeviceID "GHANDOUR_AUTO_LOGIN"
        $batch = Join-Path $folder "START.bat"
        if ((Test-Path $folder -PathType Container) -and
            (Test-Path $batch -PathType Leaf)) {
            Start-Process -FilePath $batch -WorkingDirectory $folder
            exit 0
        }
    }
    Start-Sleep -Seconds 2
}
