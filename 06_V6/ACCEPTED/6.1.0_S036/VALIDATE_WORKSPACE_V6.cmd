@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
echo [1/3] Compiling every Python file...
python -m compileall -q . || goto :failed
echo [2/3] Running generic offline acceptance...
python workspace_v6_acceptance_test.py || goto :failed
echo [3/3] Verifying release manifest...
python verify_release.py || goto :failed
echo.
echo WORKSPACE V6 VALIDATION: PASS
pause
exit /b 0
:failed
echo.
echo WORKSPACE V6 VALIDATION: FAIL
pause
exit /b 1
