@echo off
setlocal
cd /d "%~dp0"
if not exist "venv\Scripts\activate.bat" (
    echo Virtual environment not found. Please run setup.bat first.
    pause
    exit /b 1
)
call "venv\Scripts\activate.bat"
echo Running ComplyTrack tests (Django creates a temporary test_ database in MySQL) ...
python manage.py test --noinput
pause
