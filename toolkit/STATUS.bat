@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (py -3 ecoinfer.py status) else (python ecoinfer.py status)
pause
