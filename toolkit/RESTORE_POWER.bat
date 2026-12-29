@echo off
cd /d "%~dp0"
rem Puts the laptop's original power settings (turbo, processor state) back. Autopilot does this by itself at the
rem end of every measurement; use this only if the laptop was switched off or crashed during a measurement.
where py >nul 2>nul
if %errorlevel%==0 (set PYEXE=py -3) else (set PYEXE=python)
%PYEXE% powerlock.py restore
pause
