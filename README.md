# GHANDOUR AUTO LOGIN — Portable USB Edition
**Version 1.2**

## What this app does

The app keeps profile **labels** on the drive, checks common Windows install
locations for the supported launchers, and opens an installed official launcher.
It can store separate usernames and passwords for Epic, Steam, Rockstar, Riot,
and Discord profiles using Windows DPAPI. The supported login helper fills fields
in compatible official launcher windows and leaves CAPTCHA/MFA/manual verification
to the user.

The optional `data/credentials.txt` fallback uses INI sections named
`[platform:profile]` with `username` and `password` entries. You can point to
another file with the `GHANDOUR_CREDENTIALS_TEXT_FILE` environment variable.
Unlike the normal DPAPI-protected store, this optional text file is plaintext;
use it only if you accept that risk. The app does not create this file.

The app does not retrieve Gmail verification codes, copy launcher sessions,
bypass CAPTCHA/MFA, or modify platform authentication databases. Complete
verification manually inside the official launcher or browser.

## Run it

1. Copy the complete `GHANDOUR_AUTO_LOGIN` folder to the USB drive.
2. Install Python 3 for Windows from <https://www.python.org/downloads/> and
   select **Add Python to PATH** during setup.
3. If `GHANDOUR AUTO LOGIN.exe` is present, double-click it (or `START.bat`);
   otherwise double-click `START.bat` to run the Python source.
4. If PySide6 is missing, open Command Prompt in this folder and run:

   ```text
   py -3 -m pip install -r requirements.txt
   ```

5. Run `START.bat` again. The app data folder is created beside the program.

The drive letter is not fixed; `START.bat` changes to the folder containing
itself before starting the available executable or Python source. Windows may
classify some USB drives as fixed drives, so the status shown by Windows is
informational rather than a guarantee that a drive is or is not physically USB.
The dashboard reports USB Connected only for a currently mounted removable
volume containing `GHANDOUR_AUTO_LOGIN\START.bat`; unrelated USB peripherals
and removable drives without the app folder do not count.

## Build a Windows executable

From the project folder, install PyInstaller and build a single-file GUI
executable:

```text
py -3 -m pip install PyInstaller
py -3 -m PyInstaller --noconfirm --clean --onefile --windowed --name "GHANDOUR AUTO LOGIN" --icon "%CD%\logo.ico" --add-data "%CD%\logo.png;." --add-data "%CD%\licensing_website;licensing_website" --distpath . --workpath "%TEMP%\ghandour-auto-login-build" --specpath "%TEMP%\ghandour-auto-login-spec" main.py
```

The executable is created beside `START.bat`; the licensing portal pages are
bundled with it, while the `data` and `logs` folders remain beside it. The site
has an Arabic/English toggle, and the selected language is remembered in the
browser.

## GHANDOUR DRIVER & SYSTEM MANAGER

The new sidebar section performs a Windows hardware scan for the CPU, graphics
adapters, motherboard, BIOS, Windows build, signed PnP drivers, and devices
reporting Device Manager problem codes. It also checks installed runtime
registrations and displays the installed driver inventory. Windows does not
provide a reliable cross-vendor "latest driver" check, so the GPU and chipset
buttons open only official NVIDIA, AMD, Intel, or detected motherboard-vendor
support sources; the app does not guess a compatible driver package.

The component manager can download the catalogued Microsoft Visual C++ v14
packages and DirectX End-User Runtime over HTTPS. It checks the final download
host, Authenticode publisher, and SHA-256 before making a package installable.
Installers run interactively and retain Windows UAC behavior. Other optional
legacy and app-specific runtimes link to their official product pages and are
not selected merely because they are absent. No installer can restart Windows
through an automatic manager action; an interactive installer may request a
restart, which the user must handle.

Power plans are listed with the active plan. The manager can create missing
Windows Balanced, High Performance, and Ultimate Performance plans using
`powercfg`, save the original active plan before switching, and restore it later.
High and Ultimate Performance changes are blocked on laptops or battery-powered
systems, and OEM/custom plans are detected but not activated. No FPS improvement
is guaranteed. Switching or creating a plan always requires user confirmation.

Driver version comparison and unattended model-specific GPU/chipset installation
are intentionally not automated: manufacturer catalog APIs, board revisions,
and package compatibility must be verified before an installer can be safely
selected.

## Profiles and portability

Add simple names such as `Primary` or `Secondary` using the app. Names are stored
in `data/accounts.txt`; they are not account credentials. Authentication sessions
belong to each computer and are never copied to the USB drive. Disconnect the
drive only after closing the application and waiting for any file activity to
finish.

Launcher detection uses common installation locations and Windows App Paths
registry entries. If a launcher is installed somewhere nonstandard and isn't
detected, install or start it manually from its official location.

## Optional automatic USB start

Windows does not allow `autorun.inf` to launch desktop applications for
security reasons. If you choose optional system integration, run
`INSTALL_AUTO_START.bat` as an administrator and approve the Windows User
Account Control prompt.

The installer creates a WMI subscription that starts
`GHANDOUR_AUTO_LOGIN\START.bat` when a removable drive is inserted. It does not
launch the app for every removable drive; it requires the folder name
`GHANDOUR_AUTO_LOGIN` and `START.bat` on that drive.

This is a computer-specific system change. Remove it with
`UNINSTALL_AUTO_START.bat`. Automatic start works only on computers where the
installer has been approved and installed.

