@echo off
setlocal
cd /d "%~dp0"

if exist "%~dp0GHANDOUR AUTO LOGIN.exe" (
    start "" "%~dp0GHANDOUR AUTO LOGIN.exe"
    goto :end
)

where py >nul 2>nul
if not errorlevel 1 (
    py -3 -c "import PySide6" >nul 2>nul
    if not errorlevel 1 (
        py -3 "%~dp0main.py"
        goto :end
    )
)

where python >nul 2>nul
if not errorlevel 1 (
    python -c "import PySide6" >nul 2>nul
    if not errorlevel 1 (
        python "%~dp0main.py"
        goto :end
    )
)

echo GHANDOUR AUTO LOGIN needs Python 3 and PySide6.
echo Install Python 3 from https://www.python.org/downloads/ and enable "Add Python to PATH".
echo Then open Command Prompt in this folder and run:
echo     py -3 -m pip install -r requirements.txt
echo Then run START.bat again.
echo.
pause

:end
endlocal
