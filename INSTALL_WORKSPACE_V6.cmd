@echo off
setlocal
chcp 65001 >nul
echo Starting validated Workspace v6 installer...
echo.
python "%~dp0support\install_entrypoint.py"
set "CODE=%ERRORLEVEL%"
echo.
if not "%CODE%"=="0" (
  echo INSTALL FAILED OR WAS BLOCKED. Read the exact message above.
) else (
  echo INSTALL PASSED. The active Agent has already passed post-install validation.
)
pause
exit /b %CODE%
