@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "ECHO_ROOT=C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main"
python main.py --project "%ECHO_ROOT%" --request-file "examples\PHASE8_READ_ONLY_ANALYSIS_REQUEST.txt"
set "CODE=%ERRORLEVEL%"
echo.
if "%CODE%"=="0" (
  echo READ-ONLY ANALYSIS FINISHED. Upload the printed ANALYSIS-PACKAGE ZIP.
  echo DO NOT run an immutable contract yet.
) else (
  echo READ-ONLY ANALYSIS FAILED. Preserve the exact output and logs.
)
pause
exit /b %CODE%
