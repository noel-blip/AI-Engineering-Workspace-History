@echo off
setlocal
cd /d "%~dp0"
echo ====================================================
echo AI Engineering Workspace v4.1.3 Semantic Coverage Alignment
echo ====================================================
echo Evidence-first transactional installation
echo.
python install_v4_1_3_semantic_coverage_alignment.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo v4.1.3 DID NOT COMMIT.
  echo Read the exact BLOCKED or FAILED evidence above.
) else (
  echo v4.1.3 COMMITTED.
)
echo.
pause
exit /b %RC%
