@echo off
setlocal
cd /d "%~dp0"
where py.exe >nul 2>nul
if not errorlevel 1 goto use_py
where python.exe >nul 2>nul
if not errorlevel 1 goto use_python
echo Python 3 was not found on PATH.
echo.
pause
exit /b 2

:use_py
py -3 "%~dp0factory_hybrid_v3.py"
goto finished

:use_python
python "%~dp0factory_hybrid_v3.py"

:finished
echo.
echo The run has finished. See the path printed above for the return ZIP.
pause
endlocal
