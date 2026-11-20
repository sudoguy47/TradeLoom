@echo off
title TradeLoom UCP-600 Desktop Launcher
color 0B
echo =====================================================================
echo  TradeLoom UCP-600 — Trade Finance Document Examination
echo  Starting Modern Windows Desktop Shell (WebView2)...
echo =====================================================================

cd /d "%~dp0"

:: If standalone EXE exists, launch it directly if requested
if exist "dist\TradeLoom-UCP600.exe" (
    echo Found pre-built standalone executable. Launching...
    start "" "dist\TradeLoom-UCP600.exe"
    exit /b 0
)

:: Check for virtual environment python
if exist "backend\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=backend\.venv\Scripts\python.exe"
) else (
    set "PYTHON_EXE=python"
)

echo Using Python: %PYTHON_EXE%
echo Launching desktop application...

"%PYTHON_EXE%" desktop\desktop_webview.py

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Could not start the desktop application.
    echo Falling back to TradeLoom Native Desktop GUI...
    pause
    "%PYTHON_EXE%" desktop\tradeloom_native_gui.py
)
