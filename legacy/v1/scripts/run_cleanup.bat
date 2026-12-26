@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem Windows double-click entry point. MUST run outside the AI agent session.
rem Usage:
rem   run_cleanup.bat                     -> dry-run with .\delete_list.csv
rem   run_cleanup.bat "D:\work\delete_list.csv"          -> dry-run
rem   run_cleanup.bat "D:\work\delete_list.csv" verify   -> read-only audit
rem   run_cleanup.bat "D:\work\delete_list.csv" apply    -> really delete
rem Set PYTHON_EXE to a full interpreter path if `python` hits the
rem WindowsApps placeholder ("Python was not found").

set "CSV=%~1"
if "%CSV%"=="" set "CSV=%~dp0delete_list.csv"
if not exist "%CSV%" (
  echo [ERROR] CSV not found: %CSV%
  echo Place delete_list.csv next to this bat, or pass it as the first argument.
  pause
  exit /b 1
)

set "PY=%PYTHON_EXE%"
if "%PY%"=="" set "PY=python"
"%PY%" --version >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python not usable: %PY%
  echo Set PYTHON_EXE to the full path of python.exe and retry.
  pause
  exit /b 1
)

set "MODE=--dry-run"
if /i "%~2"=="verify" set "MODE=--verify-only"
if /i "%~2"=="apply" set "MODE=--apply"

echo ============================================================
echo   Safe duplicate cleanup  ^(out-of-session^)
echo   CSV : %CSV%
echo   MODE: %MODE%
echo   Every row is verified against its kept copy before deletion.
echo ============================================================
"%PY%" "%~dp0cleanup_outside.py" "%CSV%" %MODE%
echo.
echo Finished. Press any key to close.
pause >nul
