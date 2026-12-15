@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\dublaj.exe" goto setup
if not exist ".venv\.dublaj-installed" goto setup
goto run
:setup
python install.py
if errorlevel 1 goto fail
:run
".venv\Scripts\python.exe" -m dublaj studio --open
if not errorlevel 1 exit /b
:fail
pause
exit /b 1
