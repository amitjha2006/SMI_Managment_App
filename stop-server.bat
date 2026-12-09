@echo off
rem =====================================================================
rem  Shresth Masala Industry - Management System : Stop launcher
rem
rem  Usage:  stop-server.bat
rem
rem  What it does:
rem    * Kills any running ShresthMasalaIndustry.exe (desktop app)
rem    * Kills any running uvicorn server on port 8000-8005
rem
rem  Run this BEFORE rebuilding/deploying so the build can overwrite
rem  locked files (especially _internal\ and data\).
rem =====================================================================

if "%1"=="--help" goto :help
if "%1"=="-h" goto :help
if "%1"=="/?" goto :help

cd /d "%~dp0"

echo Stopping Shresth Masala Industry...

rem Kill the desktop app
taskkill /F /IM ShresthMasalaIndustry.exe >nul 2>&1

rem Kill any uvicorn dev server on port 8000-8005
for /L %%P in (8000,1,8005) do (
  for /f "tokens=5" %%A in ('netstat -ano ^| findstr :%%P') do (
    taskkill /PID %%A /F >nul 2>&1
  )
)

echo Done. All Shresth Masala Industry processes stopped.
echo You can now rebuild or redeploy safely.
goto :eof

:help
echo Shresth Masala Industry - stop launcher
echo.
echo   stop-server.bat        stop all running app/server processes
echo.
echo   Run before rebuilding or redeploying so files are not locked.
