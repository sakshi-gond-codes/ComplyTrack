@echo off
setlocal
cd /d "%~dp0"
title ComplyTrack - Server

if not exist "venv\Scripts\activate.bat" (
    echo Virtual environment not found. Please run setup.bat first.
    pause
    exit /b 1
)
if not exist ".env" (
    echo Database settings ^(.env^) not found. Please run setup.bat first.
    pause
    exit /b 1
)

call "venv\Scripts\activate.bat"

rem Apply any new migrations (safe - never deletes data)
python manage.py migrate --noinput
if errorlevel 1 (
    echo.
    echo Could not connect to MySQL. Is the MySQL service running?
    echo Open "Services" and start "MySQL80" ^(or your MySQL service^), then try again.
    pause
    exit /b 1
)

echo ============================================================
echo   ComplyTrack is running at http://127.0.0.1:8000/
echo   Login: admin / Admin@12345
echo   Press CTRL+C in this window to stop the server.
echo   Reminder emails appear in this window (console email backend).
echo ============================================================
start "" "http://127.0.0.1:8000/"
python manage.py runserver 127.0.0.1:8000
pause
