@echo off
rem Trialog for Windows: double-click. Requires Python 3.9+ from python.org
cd /d "%~dp0"
where py >nul 2>&1 && (start "Trialog" /min py -3 trialog.py --open & exit /b)
where python >nul 2>&1 && (start "Trialog" /min python trialog.py --open & exit /b)
echo Python 3 is required: https://www.python.org/downloads/  (tick "Add python.exe to PATH")
pause
