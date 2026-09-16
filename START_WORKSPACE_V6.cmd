@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0"
python main.py
set "CODE=%ERRORLEVEL%"
popd
echo.
echo Workspace exited with code %CODE%.
pause
exit /b %CODE%
