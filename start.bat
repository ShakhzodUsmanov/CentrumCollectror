@echo off
cd /d "%~dp0"
title CentrumAir Price Tracker

echo ============================================
echo   CentrumAir - Price Tracker
echo ============================================
echo.

rem -- 1. Is Python installed? --
python --version >nul 2>&1
if errorlevel 1 goto no_python

rem -- 2. Are Python packages installed? --
python -c "import flask, playwright, openpyxl, httpx, apscheduler, requests" >nul 2>&1
if errorlevel 1 (
    echo [Setup] Installing Python packages - first run only...
    python -m pip install -r requirements.txt
    if errorlevel 1 goto pip_fail
    echo [Setup] Packages installed.
    echo.
)

rem -- 3. Is Chromium browser installed? --
set CHROMIUM_FOUND=
for /d %%D in ("%LOCALAPPDATA%\ms-playwright\chromium-*") do set CHROMIUM_FOUND=1
if not defined CHROMIUM_FOUND (
    echo [Setup] Downloading Chromium browser, ~150 MB - first run only...
    python -m playwright install chromium
    if errorlevel 1 goto pw_fail
    echo [Setup] Chromium installed.
    echo.
)

rem -- 4. Start the server (it opens the browser itself) --
echo Starting server...
echo The site will open in your browser: http://localhost:5000
echo.
echo To stop: close this window or press Ctrl+C
echo.
python app.py
pause
exit /b

:no_python
echo [ERROR] Python is not installed on this computer.
echo.
echo 1. The download page will open now: https://www.python.org/downloads/
echo 2. Download and install Python.
echo    IMPORTANT: on the first installer screen check the box
echo    "Add Python to PATH"!
echo 3. After installing, run start.bat again.
echo.
start "" https://www.python.org/downloads/
pause
exit /b 1

:pip_fail
echo [ERROR] Failed to install packages.
echo Check your internet connection and run start.bat again.
pause
exit /b 1

:pw_fail
echo [ERROR] Failed to download Chromium.
echo Check your internet connection and run start.bat again.
pause
exit /b 1
