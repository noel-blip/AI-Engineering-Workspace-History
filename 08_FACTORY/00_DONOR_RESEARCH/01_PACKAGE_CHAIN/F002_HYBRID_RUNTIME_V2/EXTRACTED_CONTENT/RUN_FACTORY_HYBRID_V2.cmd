@echo off
setlocal EnableExtensions
title Echo Engineering Factory - Hybrid Runtime V2
set "SCRIPT=%~dp0factory_hybrid_runtime_v2.py"
set "RC=9009"
where py.exe >nul 2>&1
if errorlevel 1 goto try_python
py.exe -3 "%SCRIPT%"
set "RC=%ERRORLEVEL%"
goto done
:try_python
where python.exe >nul 2>&1
if errorlevel 1 goto no_python
python.exe "%SCRIPT%"
set "RC=%ERRORLEVEL%"
goto done
:no_python
echo.
echo FACTORY_HYBRID_V2_BLOCKED
echo Python 3 was not found on PATH.
set "RC=20"
:done
echo.
echo Runner exit code: %RC%
echo.
pause
exit /b %RC%
