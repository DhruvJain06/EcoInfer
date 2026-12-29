@echo off
cd /d "%~dp0"
rem ---- ask for administrator rights once (needed for the power lock, the power sensor and auto-resume) ----
net session >nul 2>&1
if not %errorlevel%==0 (
  echo Asking Windows for administrator rights - click YES...
  if "%~1"=="" (powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs") else (powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%~1' -Verb RunAs")
  exit /b
)
cd /d "%~dp0"
title EcoInfer revision - Laptop 5 (Intel Core i5-12450HX)
echo ================================================================
echo  EcoInfer revision measurements on LAPTOP 5 (Intel Core i5-12450HX, 4 P-cores + 4 E-cores, 16 GB RAM)
echo  - Charger in, all apps closed, Wi-Fi ON at the start.
echo  - When downloads finish, this window beeps and asks you to turn Wi-Fi OFF.
echo    If nobody does it within 3 minutes, the toolkit turns it off itself.
echo  - If the laptop restarts or loses power: turn it on and sign in.
echo    The measurement continues by itself after about a minute.
echo  - Accept the PawnIO driver when LibreHardwareMonitor asks.
echo  - Lenovo Vantage: set Balanced mode (not Performance), then close Vantage.
echo ================================================================
echo.
set "PYEXE="
where py >nul 2>nul && set "PYEXE=py -3"
if not defined PYEXE where python >nul 2>nul && python --version >nul 2>nul && set "PYEXE=python"
if not defined PYEXE if exist "%LocalAppData%\Programs\Python\Python312\python.exe" set PYEXE="%LocalAppData%\Programs\Python\Python312\python.exe"
if not defined PYEXE (
  echo Python is not installed. Installing Python 3.12 now - accept any prompts...
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  if exist "%LocalAppData%\Programs\Python\Python312\python.exe" set PYEXE="%LocalAppData%\Programs\Python\Python312\python.exe"
)
if not defined PYEXE (
  echo.
  echo Could not install Python automatically.
  echo Install Python 3.12 from python.org - tick "Add python.exe to PATH" -
  echo then double-click this file again.
  pause
  exit /b 1
)
%PYEXE% revision.py laptop5 %1
pause
