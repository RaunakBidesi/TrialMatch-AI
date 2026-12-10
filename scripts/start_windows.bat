@echo off
setlocal
cd /d "%~dp0\.."
where py >nul 2>nul
if errorlevel 1 (echo Python 3.10+ is required. & exit /b 1)
py -3 -c "import sys; assert sys.version_info >= (3,10)"
if errorlevel 1 exit /b 1
if not exist .venv py -3 -m venv .venv
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -m pip install pip==26.2
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 exit /b 1
if not exist .env copy .env.example .env >nul
.venv\Scripts\python.exe scripts\launch.py %*
exit /b %errorlevel%
