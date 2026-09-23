@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo PHASE8_START_BLOCKED: Echo Music currently has an unresolved dirty baseline.
echo Do not start Phase 8 until the existing artwork, Dolby, navigation, and diagnostic changes are reconciled into one verified baseline commit.
exit /b 20
