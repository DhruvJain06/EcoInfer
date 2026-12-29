@echo off
cd /d "%~dp0"
rem Starts (or repairs) LibreHardwareMonitor, switches its web server on and waits until it answers.
where py >nul 2>nul
if %errorlevel%==0 (set PYEXE=py -3) else (set PYEXE=python)
echo Power sensor: checking LibreHardwareMonitor...
%PYEXE% lhm_ctl.py start
if %errorlevel%==0 (echo. & echo Power sensor is ready. LHM keeps running in the tray - do not close it.) else (echo. & echo Power sensor is NOT ready - read the message above.)
pause
