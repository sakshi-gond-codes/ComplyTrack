@echo off
cd /d "%~dp0"
if exist venv\Scripts\python.exe goto ready
echo Creating the Python environment. This can take a few minutes...
py -3 -m venv venv || python -m venv venv || goto failed
venv\Scripts\python.exe -m pip install -r requirements.txt || goto failed
:ready
venv\Scripts\python.exe manage.py migrate || goto failed
venv\Scripts\python.exe manage.py seed_demo || goto failed
echo.
echo Setup is done. Now open start.bat
pause
exit /b 0
:failed
echo.
echo Setup stopped. Please read the message above.
pause
exit /b 1
