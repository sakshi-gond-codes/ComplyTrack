@echo off
setlocal
cd /d "%~dp0"
title ComplyTrack - Setup

echo ============================================================
echo   ComplyTrack - setup (safe to run again)
echo ============================================================
echo.

rem ---- 1. Check Python -------------------------------------------------
where python >nul 2>nul
if errorlevel 1 goto :no_python
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
if errorlevel 1 goto :old_python
python -c "import sys; sys.exit(0 if sys.version_info < (3, 14) else 1)"
for /f "delims=" %%v in ('python --version') do echo [1/8] %%v found.

rem ---- 2. Virtual environment ------------------------------------------
if exist "venv\Scripts\python.exe" (
    echo [2/8] Virtual environment already exists.
) else (
    echo [2/8] Creating virtual environment in .\venv ...
    python -m venv venv
    if errorlevel 1 goto :error
)
call "venv\Scripts\activate.bat"

rem ---- 3. Packages ------------------------------------------------------
echo [3/8] Installing Python packages ...
python -m pip install --upgrade pip >nul
pip install -r requirements.txt
if errorlevel 1 goto :pip_error

rem ---- 4-6. MySQL settings + database ---------------------------------
echo [4/8] MySQL connection details (saved to .env, never committed) ...
python scripts\configure.py
if errorlevel 1 goto :db_error
echo [5/8] Database connection OK.
echo [6/8] Database is ready.

rem ---- 7. Migrations (safe: never deletes data) ------------------------
echo [7/8] Applying database migrations ...
python manage.py migrate --noinput
if errorlevel 1 goto :error

rem ---- 8. Demo data (only added once; existing data is kept) ----------
echo [8/8] Loading demo data ...
python manage.py seed_demo
if errorlevel 1 goto :error

echo.
echo ============================================================
echo   Setup complete!  Double-click start.bat to run ComplyTrack.
echo.
echo   Login credentials (demo):
echo     Admin      : admin    / Admin@12345
echo     Analyst    : analyst1 / Analyst@12345  (also analyst2, analyst3)
echo     Viewer     : viewer   / Viewer@12345
echo.
echo   Running setup again keeps your data. To rebuild ONLY the demo
echo   records, use reset_demo.bat.
echo ============================================================
pause
exit /b 0

:no_python
echo ERROR: Python was not found. Install Python 3.12 or 3.13 from https://www.python.org/downloads/
echo and tick "Add python.exe to PATH" during installation.
pause
exit /b 1

:old_python
echo ERROR: ComplyTrack needs Python 3.12 or newer.
python --version
pause
exit /b 1

:pip_error
echo.
echo ERROR: Package installation failed.
echo  - Check your internet connection.
echo  - Make sure the virtual environment was created with Python 3.12 or newer.
pause
exit /b 1

:db_error
echo.
echo ERROR: Could not configure MySQL. Make sure the MySQL 8 server is running
echo and the username/password are correct, then run setup.bat again.
pause
exit /b 1

:error
echo.
echo ERROR: Setup failed. Read the messages above.
pause
exit /b 1
