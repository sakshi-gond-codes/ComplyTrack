@echo off
setlocal
cd /d "%~dp0"
call "venv\Scripts\activate.bat" 2>nul
echo ============================================================
echo   Reset demo data
echo   This deletes the DEMO companies and their activities,
echo   notes and documents, then creates them again with fresh
echo   dates. Your own companies and all users are NOT touched.
echo ============================================================
set /p CONFIRM=Type YES to continue: 
if /I not "%CONFIRM%"=="YES" (
    echo Cancelled - nothing was changed.
    pause
    exit /b 0
)
python manage.py seed_demo --reset
pause
