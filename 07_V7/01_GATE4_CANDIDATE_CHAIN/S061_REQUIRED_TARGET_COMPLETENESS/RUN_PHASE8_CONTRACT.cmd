@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "ECHO_ROOT=C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main"
if not exist "%ECHO_ROOT%\.git" (
  echo PHASE8_START_BLOCKED: Echo Music repository was not found at the configured path.
  exit /b 20
)
set "DIRTY="
for /f "delims=" %%L in ('git -C "%ECHO_ROOT%" status --porcelain=v1 --untracked-files=all') do set "DIRTY=1"
if defined DIRTY (
  echo PHASE8_START_BLOCKED: Echo Music working tree is not clean.
  echo Complete the verified baseline reconciliation first.
  exit /b 20
)
python main.py run-task --config "examples\config\workspace.local-ollama.json" --profile "examples\projects\echo-music.json" --request "examples\requests\echo-phase8-technical-metadata.json"
exit /b %ERRORLEVEL%
