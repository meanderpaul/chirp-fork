@echo off
cd /d "%~dp0"
echo Building CHIRP EXE...
".venv\Scripts\python.exe" build_exe.py --no-pause
echo.
echo Build finished with exit code %ERRORLEVEL%. Log: build_exe.log
pause
