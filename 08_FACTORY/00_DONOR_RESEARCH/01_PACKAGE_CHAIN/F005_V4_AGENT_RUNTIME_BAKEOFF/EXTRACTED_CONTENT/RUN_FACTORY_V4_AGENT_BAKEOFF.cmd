@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 factory_v4_agent_bakeoff.py
  goto :done
)
where python >nul 2>nul
if %errorlevel%==0 (
  python factory_v4_agent_bakeoff.py
  goto :done
)
echo Python 3 was not found.
exit /b 40
:done
set RC=%errorlevel%
echo.
echo Factory V4 launcher exit code: %RC%
pause
exit /b %RC%
