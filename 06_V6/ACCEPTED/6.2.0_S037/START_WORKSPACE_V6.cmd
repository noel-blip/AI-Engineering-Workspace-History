@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
python main.py
set "CODE=%ERRORLEVEL%"
echo.
echo Workspace exited with code %CODE%.
pause
exit /b %CODE%
