@echo off
setlocal
cd /d "%~dp0"
echo WARNING: This overrides the 24 GiB production-headroom gate for gpt-oss:20b.
echo It may cause severe paging on a 16 GiB machine.
echo This is NOT the normal Round-1 path.
choice /M "Force the heavy candidate anyway"
if errorlevel 2 exit /b 0
python self_test.py || exit /b 10
python run_round1.py --output-root "%~dp0runs-heavy" --force-heavy
endlocal
