@echo off
rem Double-click this file to start ProjectToolAgent. The first start installs what it needs.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo First start: preparing ProjectToolAgent. This can take a few minutes.
    py -3 -m venv .venv || python -m venv .venv
    if errorlevel 1 goto nopython
)
".venv\Scripts\python.exe" -c "import sys; sys.exit(sys.version_info < (3, 11))"
if errorlevel 1 goto oldpython
rem Install again whenever requirements.txt has changed since the last start.
fc /b requirements.txt ".venv\installed.txt" >nul 2>&1
if errorlevel 1 (
    echo Installing what ProjectToolAgent needs. This can take a few minutes.
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
    if errorlevel 1 goto noinstall
    copy /y requirements.txt ".venv\installed.txt" >nul
)
".venv\Scripts\python.exe" -m app
pause
exit /b

:nopython
echo.
echo Python was not found. Install Python 3.11 or newer from https://www.python.org/downloads/
echo During installation, tick "Add python.exe to PATH". Then double-click start.bat again.
pause
exit /b 1

:oldpython
echo.
echo Your Python is too old. Install Python 3.11 or newer from https://www.python.org/downloads/
echo Then delete the folder .venv in this folder and double-click start.bat again.
pause
exit /b 1

:noinstall
echo.
echo The installation did not finish. Check your internet connection, then double-click start.bat again.
pause
exit /b 1
