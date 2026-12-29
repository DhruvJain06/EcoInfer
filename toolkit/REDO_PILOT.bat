@echo off
cd /d "%~dp0"
echo This archives the old pilot results and measures the pilot again (about 3-4 hours).
echo Before continuing: plug in the charger and close ALL other programs (AI agents, code editors, browsers, Teams, OneDrive, Ollama).
pause
where py >nul 2>nul
if %errorlevel%==0 (set PYEXE=py -3) else (set PYEXE=python)
%PYEXE% ecoinfer.py reset pilot
%PYEXE% ecoinfer.py autopilot
pause
