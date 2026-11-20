@echo off
title TradeLoom UCP-600 — Pure Python Native Desktop Application
color 0A
echo =====================================================================
echo  TradeLoom UCP-600 — Standalone Native Desktop Application
echo  100%% Offline Deterministic Banking Rule Engine
echo =====================================================================

cd /d "%~dp0"

:: Check for virtual environment python
if exist "backend\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=backend\.venv\Scripts\python.exe"
) else (
    set "PYTHON_EXE=python"
)

echo Using Python: %PYTHON_EXE%
echo Starting TradeLoom Native GUI...

"%PYTHON_EXE%" desktop\tradeloom_native_gui.py

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Application exited with error code %ERRORLEVEL%.
    pause
)
