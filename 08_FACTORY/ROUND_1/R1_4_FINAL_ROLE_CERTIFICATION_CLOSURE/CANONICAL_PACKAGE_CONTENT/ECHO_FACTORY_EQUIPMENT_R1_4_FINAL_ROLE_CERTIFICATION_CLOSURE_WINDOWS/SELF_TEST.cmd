@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONUNBUFFERED=1
python tools\package_self_check.py || goto :fail
python -m unittest discover -s tests -v || goto :fail
echo.
echo R1.4 OFFLINE ACCEPTANCE: PASS
pause
exit /b 0
:fail
echo.
echo R1.4 OFFLINE ACCEPTANCE: FAIL
pause
exit /b 1
