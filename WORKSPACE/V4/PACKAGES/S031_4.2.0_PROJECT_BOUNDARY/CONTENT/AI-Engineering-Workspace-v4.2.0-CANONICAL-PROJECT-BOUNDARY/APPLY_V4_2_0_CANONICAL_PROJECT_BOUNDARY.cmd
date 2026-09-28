@echo off
setlocal
cd /d "%~dp0"
echo ====================================================
echo AI Engineering Workspace v4.2.0 Canonical Project Boundary
echo ====================================================
echo Evidence-first transactional installation
echo.
python install_v4_2_0_canonical_project_boundary.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo v4.2.0 DID NOT COMMIT.
  echo Read the exact BLOCKED or FAILED evidence above.
) else (
  echo v4.2.0 COMMITTED.
)
echo.
pause
exit /b %RC%
