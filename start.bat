@echo off
setlocal
cd /d "%~dp0"
call scripts\start_windows.bat %*
exit /b %errorlevel%
