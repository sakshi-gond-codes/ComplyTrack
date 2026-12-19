@echo off
cd /d "%~dp0"
if not exist venv\Scripts\python.exe (
  echo Please run setup.bat first.
  pause
  exit /b 1
)
echo ComplyTrack opens at http://127.0.0.1:8090
echo Keep this window open. Press Ctrl+C to stop.
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8090"
venv\Scripts\python.exe manage.py runserver 127.0.0.1:8090
pause
