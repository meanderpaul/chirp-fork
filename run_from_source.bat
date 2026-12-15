@echo off
cd /d "%~dp0"
echo Running CHIRP from source (errors show here)...
".venv\Scripts\python.exe" chirpwx.py
echo.
echo CHIRP exited with code %ERRORLEVEL%
pause
